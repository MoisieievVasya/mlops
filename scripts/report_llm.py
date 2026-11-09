"""Generate the Lab 3 tables from the tracking server, not from memory.

    uv run python scripts/report_llm.py --write

Reads the latest tier-3 runs and the champion's run on the same evaluation set and
emits three tables — the baselines side by side, the one-parameter sweep, and cost and
latency per run. With `--write` it replaces the block between the `<!-- LLM:START -->`
markers in the README and in design 7.2, the same mechanism as `make report` for Lab 2.
"""

from __future__ import annotations

import argparse
import re
import sys

import mlflow
from mlflow.tracking import MlflowClient

from newsflow.config import MLFLOW_TRACKING_URI, PROJECT_ROOT
from newsflow.llm import settings

TARGETS = (PROJECT_ROOT / "README.md", PROJECT_ROOT / "docs" / "design.md")
SWEEP = "retrieval.chunk_size"


def latest(client: MlflowClient, experiment: str) -> tuple[dict, dict]:
    exp = client.get_experiment_by_name(experiment)
    if exp is None:
        raise SystemExit(f"no experiment named {experiment}")
    runs = client.search_runs(
        [exp.experiment_id],
        filter_string="tags.evalset_sha256 != ''",
        order_by=["attributes.start_time DESC"],
    )
    by_name: dict[str, object] = {}
    sweep: dict[int, object] = {}
    for run in runs:
        tags = run.data.tags
        if tags.get("sweep") == SWEEP:
            sweep.setdefault(int(tags["sweep_value"]), run)
        else:
            by_name.setdefault(tags.get("mlflow.runName", ""), run)
    return by_name, dict(sorted(sweep.items()))


def m(run, key: str, fmt: str = "{:.4f}") -> str:
    value = run.data.metrics.get(key) if run is not None else None
    return "—" if value is None else fmt.format(value)


def baselines(champion, zeroshot, rag) -> str:
    rows = [
        "| Tier | What answers | Macro-F1 | Agreement with the editor "
        "| Rescued / broken vs tier 1 |",
        "| --- | --- | --- | --- | --- |",
        f"| 1 | `newsflow-category-router@champion` (Lab 2), its top-1 below τ | "
        f"**{m(champion, 'macro_f1_evalset')}** | "
        f"{m(champion, 'agreement_evalset', '{:.1%}')} | — |",
        f"| — | plurality vote of the {rag.data.params.get('top_k_precedents', '?')} nearest "
        f"precedents (retrieval only, 7.1 A2) | {m(rag, 'knn_vote_macro_f1_evalset')} | "
        f"{m(rag, 'knn_vote_agreement_evalset', '{:.1%}')} | — |",
        f"| 3 | LLM zero-shot, category names only | **{m(zeroshot, 'macro_f1_evalset')}** | "
        f"{m(zeroshot, 'agreement_evalset', '{:.1%}')} | "
        f"{m(zeroshot, 'rescued_rate', '{:.1%}')} / {m(zeroshot, 'broken_rate', '{:.1%}')} |",
        f"| 3 | LLM + retrieval (guide + precedents), chunk {rag.data.params.get('chunk_size')} | "
        f"**{m(rag, 'macro_f1_evalset')}** | {m(rag, 'agreement_evalset', '{:.1%}')} | "
        f"{m(rag, 'rescued_rate', '{:.1%}')} / {m(rag, 'broken_rate', '{:.1%}')} |",
    ]
    return "\n".join(rows)


def sweep_table(sweep: dict[int, object], k: int) -> str:
    rows = [
        f"| chunk_size (words) | guide chunks | hit@{k} | MRR@{k} | hit@1 | Macro-F1 | Agreement | "
        "Judge, real / control (1–5) | Tokens in / call | p50 / p95 ms |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for value, run in sweep.items():
        rows.append(
            f"| {value} | {run.data.params.get('guide_chunks', '—')} | "
            f"{m(run, f'hit_rate_at_{k}')} | {m(run, f'mrr_at_{k}')} | {m(run, 'hit_rate_at_1')} | "
            f"{m(run, 'macro_f1_evalset')} | {m(run, 'agreement_evalset', '{:.1%}')} | "
            f"{m(run, 'judge_score_mean', '{:.2f}')} / "
            f"{m(run, 'judge_control_score_mean', '{:.2f}')} | "
            f"{m(run, 'tokens_in_mean', '{:,.0f}')} | "
            f"{m(run, 'latency_p50_ms', '{:,.0f}')} / {m(run, 'latency_p95_ms', '{:,.0f}')} |"
        )
    return "\n".join(rows)


def cost_table(runs: list[tuple[str, object]]) -> str:
    rows = [
        "| Run | Calls | Tokens in / out per call | Prefix-cache hits | p50 / p95 / cold ms | "
        "GPU-s, mean W | Energy, Wh | Local $ / call | API-equivalent $ / call | "
        "API-equivalent $ / month |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for label, run in runs:
        rows.append(
            f"| {label} | {m(run, 'calls', '{:.0f}')} | "
            f"{m(run, 'tokens_in_mean', '{:,.0f}')} / {m(run, 'tokens_out_mean', '{:,.0f}')} | "
            f"{m(run, 'cached_tokens_share', '{:.0%}')} | "
            f"{m(run, 'latency_p50_ms', '{:,.0f}')} / {m(run, 'latency_p95_ms', '{:,.0f}')} / "
            f"{m(run, 'latency_cold_ms', '{:,.0f}')} | "
            f"{m(run, 'gpu_seconds', '{:.0f}')}, {m(run, 'gpu_mean_watts', '{:.0f}')} | "
            f"{m(run, 'gpu_energy_wh', '{:.2f}')} | {m(run, 'local_usd_per_call', '${:.6f}')} | "
            f"{m(run, 'api_equiv_usd_per_call', '${:.5f}')} | "
            f"{m(run, 'api_equiv_usd_per_month', '${:,.2f}')} |"
        )
    return "\n".join(rows)


def lineage(rag, zeroshot) -> str:
    t = rag.data.tags
    return "\n".join(
        [
            "| | |",
            "| --- | --- |",
            f"| model | `{rag.data.params.get('hf_model')}` served by vLLM "
            f"{rag.data.params.get('vllm_version')} as `{rag.data.params.get('llm_model')}`, "
            f"on {t.get('gpu', '—')} |",
            f"| `prompt_sha256`, rag | `{t.get('prompt_sha256', '')[:16]}…` "
            f"(`{t.get('prompt_path')}`) |",
            f"| `prompt_sha256`, zero-shot | "
            f"`{zeroshot.data.tags.get('prompt_sha256', '')[:16]}…` |",
            f"| `judge_prompt_sha256` | `{t.get('judge_prompt_sha256', '')[:16]}…` |",
            f"| `evalset_sha256` | `{t.get('evalset_sha256', '')[:16]}…` "
            f"({m(rag, 'evalset_size', '{:.0f}')} questions) |",
            f"| `index_version` / `rag_config_version` | `{t.get('index_version')}` / "
            f"`{t.get('rag_config_version')}` |",
            f"| `git_commit` | `{t.get('git_commit', '')[:12]}` |",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)

    cfg = settings.load()
    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    by_name, sweep = latest(MlflowClient(), cfg["evaluation"]["experiment"])
    champion = by_name.get("tier1-on-evalset")
    zeroshot = by_name.get("tier3-zeroshot")
    rag = sweep.get(cfg["retrieval"]["chunk_size"])
    if not (champion and zeroshot and rag):
        raise SystemExit("missing runs — run `make llm-sweep` first")

    k = cfg["retrieval"]["top_k"]
    block = "\n\n".join(
        [
            "**The same evaluation set, four ways** — macro-F1 is the Lab 2 metric, on the same "
            "rows for every tier:",
            baselines(champion, zeroshot, rag),
            f"**One parameter, three values** — `retrieval.chunk_size`, everything else in "
            f"`conf/llm.yaml` fixed (top-k = {k}, "
            f"overlap = {rag.data.params.get('chunk_overlap')}):",
            sweep_table(sweep, k),
            "**Cost and latency per run** — sequential calls, the first after a prefix-cache "
            "reset:",
            cost_table(
                [("zero-shot", zeroshot)] + [(f"rag, chunk {v}", r) for v, r in sweep.items()]
            ),
            "**What the configured run was answered with:**",
            lineage(rag, zeroshot),
        ]
    )
    print(block)
    if args.write:
        for target in TARGETS:
            text = target.read_text(encoding="utf-8")
            patched = re.sub(
                # `.*?` may be empty: a fresh pair of markers has nothing between them.
                r"(<!-- LLM:START -->\n).*?(<!-- LLM:END -->)",
                lambda match: match.group(1) + block + "\n" + match.group(2),
                text,
                flags=re.DOTALL,
            )
            if patched == text:
                print(f"\n(no LLM markers in {target.name} — nothing written)", file=sys.stderr)
            else:
                target.write_text(patched, encoding="utf-8")
                print(f"wrote the block into {target.relative_to(PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
