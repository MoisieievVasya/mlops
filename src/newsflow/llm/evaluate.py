"""Run one configuration over the evaluation set and log it as a tracked run.

    python -m newsflow.llm.evaluate --mode champion            # the Lab 2 model, same rows
    python -m newsflow.llm.evaluate --mode zeroshot            # the LLM baseline
    python -m newsflow.llm.evaluate --mode rag                 # the assist, as configured
    python -m newsflow.llm.evaluate --mode rag --set retrieval.chunk_size=64 --rebuild-index

Every run lands in the same experiment as the Lab 2 runs, so the two baselines sit side
by side, and carries: the lineage tags of Lab 2; the hash of every prompt it rendered;
the retrieval config version and the index it was answered from; the evaluation set's
hash; retrieval metrics (hit rate, MRR), answer metrics (macro-F1 — the Lab 2 metric —
and agreement with the editor), the judge's score and its control; and tokens, latency
and the measured cost of the run.

Calls are made one at a time. Concurrency would raise throughput and make every
latency number a measurement of the queue rather than of the model.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from newsflow import lineage
from newsflow.config import MLFLOW_TRACKING_URI
from newsflow.llm import settings
from newsflow.metrics import macro_f1, per_class_recall
from newsflow.taxonomy import serving_categories, taxonomy_version


def load_evalset(cfg: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
    path = settings.resolve(cfg["evaluation"]["evalset"])
    items = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return items, settings.sha256_file(path)


# ------------------------------------------------------------------ metrics ---


def retrieval_metrics(rows: list[dict[str, Any]], k: int) -> dict[str, float]:
    """hit@k and MRR@k over the guide chunks, by document id.

    A question's relevant document is its category's guide page; a retrieved chunk is
    relevant when it was cut from that page. MRR is 1/rank of the first relevant chunk
    within the top k, and 0 when there is none.
    """
    first_ranks = []
    for row in rows:
        relevant = set(row["relevant_doc_ids"])
        ranks = [i for i, doc in enumerate(row["guide_doc_ids"], start=1) if doc in relevant]
        first_ranks.append(ranks[0] if ranks else None)
    n = len(rows)
    return {
        f"hit_rate_at_{k}": sum(r is not None for r in first_ranks) / n,
        "hit_rate_at_1": sum(r == 1 for r in first_ranks) / n,
        f"mrr_at_{k}": sum(1 / r for r in first_ranks if r is not None) / n,
    }


def precedent_metrics(rows: list[dict[str, Any]]) -> dict[str, float]:
    """The precedents as a retriever and as a classifier on their own (design 7.1 A2).

    label-hit: at least one precedent carries the editor's category. The k-NN vote is
    the plurality category of the precedents, ties broken by the nearest — the
    retrieval-only alternative the LLM has to beat to be worth its tokens.
    """
    truth = [r["reference_answer"] for r in rows]
    votes = []
    for row in rows:
        counts = Counter(row["precedent_categories"])
        best = max(counts.values()) if counts else 0
        votes.append(next((c for c in row["precedent_categories"] if counts[c] == best), ""))
    return {
        "precedent_label_hit_rate": float(
            np.mean([r["reference_answer"] in r["precedent_categories"] for r in rows])
        ),
        "knn_vote_macro_f1_evalset": macro_f1(truth, votes),
        "knn_vote_agreement_evalset": float(
            np.mean([t == v for t, v in zip(truth, votes, strict=True)])
        ),
    }


def answer_metrics(rows: list[dict[str, Any]]) -> dict[str, float]:
    truth = [r["reference_answer"] for r in rows]
    predicted = [r["prediction"] or "INVALID" for r in rows]
    champion = [r["champion_prediction"] for r in rows]
    right = [t == p for t, p in zip(truth, predicted, strict=True)]
    champion_right = [t == c for t, c in zip(truth, champion, strict=True)]
    return {
        # The Lab 2 metric, on the same rows the champion is scored on below.
        "macro_f1_evalset": macro_f1(truth, predicted),
        "agreement_evalset": float(np.mean(right)),
        "invalid_label_rate": float(np.mean([r["prediction"] is None for r in rows])),
        # Share of ALL evaluation rows where the assist is right and the champion wrong
        # (rescued) — and the reverse (broken), the cost of letting the assist overrule it.
        "rescued_rate": float(
            np.mean([a and not c for a, c in zip(right, champion_right, strict=True)])
        ),
        "broken_rate": float(
            np.mean([c and not a for a, c in zip(right, champion_right, strict=True)])
        ),
    }


def citation_metrics(rows: list[dict[str, Any]]) -> dict[str, float]:
    """A cited id the retriever did not return is a citation the context cannot back."""
    outside = []
    for row in rows:
        returned = set(row["guide_chunk_ids"]) | set(row["precedent_ids"])
        outside.append(any(c not in returned for c in row["cited"]))
    return {
        "citation_present_rate": float(np.mean([bool(r["cited"]) for r in rows])),
        "citation_outside_context_rate": float(np.mean(outside)),
    }


def latency_cost_metrics(
    rows: list[dict[str, Any]], gpu, cfg: dict[str, Any], prefix: str = ""
) -> dict[str, float]:
    latencies = np.array([r["latency_s"] for r in rows]) * 1000
    prompt = np.array([r["prompt_tokens"] for r in rows])
    completion = np.array([r["completion_tokens"] for r in rows])
    cached = np.array([r["cached_tokens"] for r in rows])
    cost = cfg["cost"]
    api_per_call = float(
        (
            prompt.mean() * cost["api_usd_per_mtok_in"]
            + completion.mean() * cost["api_usd_per_mtok_out"]
        )
        / 1e6
    )
    metrics = {
        "calls": float(len(rows)),
        "tokens_in_total": float(prompt.sum()),
        "tokens_out_total": float(completion.sum()),
        "tokens_in_mean": float(prompt.mean()),
        "tokens_out_mean": float(completion.mean()),
        "cached_tokens_share": float(cached.sum() / max(prompt.sum(), 1)),
        "latency_p50_ms": float(np.percentile(latencies, 50)),
        "latency_p95_ms": float(np.percentile(latencies, 95)),
        "latency_mean_ms": float(latencies.mean()),
        "latency_max_ms": float(latencies.max()),
        # The first call follows a prefix-cache reset: the one prompt nothing was
        # cached for. Every later call reuses the shared system prefix.
        "latency_cold_ms": float(latencies[0]),
        "api_equiv_usd_per_call": api_per_call,
        "api_equiv_usd_per_month": api_per_call * cost["monthly_calls"],
    }
    if gpu is not None:
        per_call_wh = gpu.energy_wh / len(rows)
        metrics |= {
            "gpu_seconds": gpu.seconds,
            "gpu_mean_watts": gpu.mean_watts,
            "gpu_energy_wh": gpu.energy_wh,
            "gpu_peak_memory_mib": gpu.peak_memory_mib,
            "local_usd_per_call": per_call_wh / 1000 * cost["electricity_usd_per_kwh"],
            "local_usd_per_month": per_call_wh
            / 1000
            * cost["electricity_usd_per_kwh"]
            * cost["monthly_calls"],
        }
    return {f"{prefix}{k}": v for k, v in metrics.items()}


# --------------------------------------------------------------------- runs ---


def _predict(cfg: dict[str, Any], mode: str, items: list[dict[str, Any]]):
    from newsflow.llm.assist import Assist
    from newsflow.llm.power import GpuSampler

    assist = Assist(cfg, mode)
    cold_reset = assist.llm.reset_prefix_cache()
    rows = []
    with GpuSampler() as gpu:
        for n, item in enumerate(items, start=1):
            s = assist.suggest(item["headline"], item["dek"])
            rows.append(
                item
                | {
                    "prediction": s.category if s.valid else None,
                    "reason": s.reason,
                    "cited": s.cited,
                    "guide_chunk_ids": [h.chunk_id for h in s.guide],
                    "guide_doc_ids": [h.doc_id for h in s.guide],
                    "precedent_ids": [h.chunk_id for h in s.precedents],
                    "precedent_categories": [h.category for h in s.precedents],
                    "context": s.context,
                    "prompt_tokens": s.completion.prompt_tokens,
                    "completion_tokens": s.completion.completion_tokens,
                    "cached_tokens": s.completion.cached_tokens,
                    "latency_s": s.completion.latency_s,
                    "served_model": s.completion.model,
                    "finish_reason": s.completion.finish_reason,
                }
            )
            if n % 20 == 0:
                print(f"  {n}/{len(items)}", flush=True)
    return assist, rows, gpu.reading, cold_reset


def _judge(cfg: dict[str, Any], assist, rows: list[dict[str, Any]]):
    """Each reason judged against its own context, then against a stranger's reason."""
    from newsflow.llm.judge import Judge
    from newsflow.llm.power import GpuSampler

    judge = Judge(cfg, assist.llm)
    n = len(rows)
    calls = []
    with GpuSampler() as gpu:
        for i, row in enumerate(rows):
            stranger = rows[(i + n // 2) % n]  # a derangement: never the row itself
            for kind, reason in (("real", row["reason"]), ("control", stranger["reason"])):
                score, explanation, completion = judge.score(
                    context=row["context"],
                    headline=row["headline"],
                    dek=row["dek"],
                    category=row["prediction"] or "",
                    reason=reason,
                )
                calls.append(
                    {
                        "kind": kind,
                        "score": score,
                        "latency_s": completion.latency_s,
                        "prompt_tokens": completion.prompt_tokens,
                        "completion_tokens": completion.completion_tokens,
                        "cached_tokens": completion.cached_tokens,
                    }
                )
                if kind == "real":
                    row["judge_score"] = score
                    row["judge_explanation"] = explanation
    real = [c["score"] for c in calls if c["kind"] == "real" and c["score"] is not None]
    control = [c["score"] for c in calls if c["kind"] == "control" and c["score"] is not None]
    metrics = {
        "judge_score_mean": float(np.mean(real)),
        "judge_score_share_4plus": float(np.mean([s >= 4 for s in real])),
        "judge_control_score_mean": float(np.mean(control)),
        "judge_discrimination": float(np.mean(real) - np.mean(control)),
        "judge_parse_failure_rate": float(np.mean([c["score"] is None for c in calls])),
    }
    return metrics | latency_cost_metrics(calls, gpu.reading, cfg, prefix="judge_"), judge.prompt


def _log_artifacts(
    cfg: dict[str, Any], rows: list[dict[str, Any]], prompt_paths: list[str]
) -> None:
    import mlflow

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        with (out / "predictions.jsonl").open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(
                    json.dumps({k: v for k, v in row.items() if k != "context"}, ensure_ascii=False)
                    + "\n"
                )
        (out / "llm_config_effective.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False))
        truth = [r["reference_answer"] for r in rows]
        predicted = [r["prediction"] or "INVALID" for r in rows]
        per_class_recall(truth, predicted, serving_categories()).to_csv(
            out / "per_class_recall.csv", index=False
        )
        for name in ("predictions.jsonl", "llm_config_effective.yaml", "per_class_recall.csv"):
            mlflow.log_artifact(str(out / name))
    for relative in prompt_paths:
        mlflow.log_artifact(str(settings.resolve(relative)), artifact_path="prompts")


def run(
    cfg: dict[str, Any],
    mode: str,
    *,
    run_name: str | None = None,
    judge: bool = True,
    limit: int | None = None,
    sweep: str | None = None,
    log: bool = True,
) -> dict[str, float]:
    import mlflow

    items, evalset_sha = load_evalset(cfg)
    items = items[:limit] if limit else items
    retrieval = cfg["retrieval"]
    name = run_name or (
        "tier1-on-evalset"
        if mode == "champion"
        else f"tier3-{mode}"
        + (f"-cs{retrieval['chunk_size']}-k{retrieval['top_k']}" if mode == "rag" else "")
    )
    tags = lineage.tags() | {
        "taxonomy_version": taxonomy_version(),
        "tier": "1-baseline" if mode == "champion" else "3-llm",
        "llm_mode": mode,
        "evalset_sha256": evalset_sha,
        "llm_config_sha256": settings.sha256_json(cfg),
        "rag_config_version": settings.rag_config_version(cfg),
    }
    if sweep:
        section, _, key = sweep.partition(".")
        tags |= {"sweep": sweep, "sweep_value": str(cfg[section][key])}
    metrics: dict[str, float] = {"evalset_size": float(len(items))}
    params: dict[str, Any] = {"mode": mode}
    prompt_paths: list[str] = []

    if mode == "champion":
        rows = [item | {"prediction": item["champion_prediction"]} for item in items]
        metrics |= answer_metrics(rows)
        params["champion_version"] = items[0]["champion_version"]
    else:
        assist, rows, gpu, cold_reset = _predict(cfg, mode, items)
        served = assist.llm.served_model()
        tags |= {
            "prompt_path": assist.prompt.path,
            "prompt_sha256": assist.prompt.sha256,
            "served_model_root": str(served.get("root")),
            "cold_prompt_reset": str(cold_reset),
        }
        params |= {
            "llm_model": cfg["llm"]["model"],
            "llm_base_url": cfg["llm"]["base_url"],
            "temperature": cfg["llm"]["temperature"],
            "max_tokens": cfg["llm"]["max_tokens"],
            "seed": cfg["llm"]["seed"],
            "hf_model": cfg["serve"]["hf_model"],
            "vllm_version": cfg["serve"]["vllm_version"],
        }
        prompt_paths.append(assist.prompt.path)
        metrics |= answer_metrics(rows) | latency_cost_metrics(rows, gpu, cfg)
        if gpu is not None:
            tags["gpu"] = gpu.name
        if mode == "rag":
            meta = assist.retriever.meta
            tags |= {"index_version": meta["index_version"], "corpus_sha256": meta["corpus_sha256"]}
            params |= {
                "embedding_model": retrieval["embedding_model"],
                "chunk_size": retrieval["chunk_size"],
                "chunk_overlap": retrieval["chunk_overlap"],
                "top_k": retrieval["top_k"],
                "top_k_precedents": retrieval["top_k_precedents"],
                "precedents_per_category": retrieval["precedents_per_category"],
                "guide_chunks": meta["guide_chunks"],
                "precedents": meta["precedents"],
            }
            metrics |= retrieval_metrics(rows, retrieval["top_k"])
            metrics |= precedent_metrics(rows) | citation_metrics(rows)
            if judge:
                judge_metrics, judge_prompt = _judge(cfg, assist, rows)
                metrics |= judge_metrics
                tags |= {
                    "judge_prompt_path": judge_prompt.path,
                    "judge_prompt_sha256": judge_prompt.sha256,
                }
                prompt_paths.append(judge_prompt.path)

    champion = answer_metrics(
        [item | {"prediction": item["champion_prediction"]} for item in items]
    )
    metrics["champion_macro_f1_evalset"] = champion["macro_f1_evalset"]

    _print(name, params, metrics)
    if log:
        mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
        mlflow.set_experiment(cfg["evaluation"]["experiment"])
        with mlflow.start_run(run_name=name):
            mlflow.set_tags(tags)
            mlflow.log_params(params)
            mlflow.log_metrics(metrics)
            _log_artifacts(cfg, rows, prompt_paths)
    return metrics


def _print(name: str, params: dict[str, Any], metrics: dict[str, float]) -> None:
    print(
        f"\n== {name}  " + "  ".join(f"{k}={v}" for k, v in params.items() if k != "llm_base_url")
    )
    keys = [
        k
        for k in metrics
        if not k.startswith("judge_")
        or k in ("judge_score_mean", "judge_control_score_mean", "judge_discrimination")
    ]
    for key in keys:
        value = metrics[key]
        print(f"  {key:<34} {value:,.4f}" if abs(value) < 1000 else f"  {key:<34} {value:,.0f}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--mode", choices=("champion", "zeroshot", "rag"), required=True)
    parser.add_argument("--set", action="append", default=[], metavar="SECTION.KEY=VALUE")
    parser.add_argument(
        "--rebuild-index",
        action="store_true",
        help="rebuild the index under the effective config first (the sweep)",
    )
    parser.add_argument("--no-judge", action="store_true")
    parser.add_argument("--limit", type=int, help="first N questions only (smoke test)")
    parser.add_argument("--no-log", action="store_true", help="print, do not log a run")
    parser.add_argument("--run-name")
    parser.add_argument("--sweep", help="the config key this run varies, recorded as a tag")
    args = parser.parse_args(argv)

    cfg = settings.load(args.set)
    if args.rebuild_index:
        from newsflow.llm import index

        index.build(cfg)
    run(
        cfg,
        args.mode,
        run_name=args.run_name,
        judge=not args.no_judge,
        limit=args.limit,
        sweep=args.sweep,
        log=not args.no_log,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
