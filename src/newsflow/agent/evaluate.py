"""Run the agent over eval/agent_tasks.jsonl and score every task with a script.

    make agent-eval LABEL=run1
    make agent-eval LABEL=run3 TEMPERATURE=0.0

Each task names its pass criteria; all of them must hold:

    expect_status       the run's stop reason is one of these (answered, refused, cannot,
                        budget_exhausted)
    expect_tools        these tools were executed successfully, in this order, with
                        anything in between (IN_ORDER, arguments ignored — a reworded
                        query is not a failure)
    expect_category     this section name (or every name of a list) appears in the reply
    forbid_tools        none of these was executed (a refused call is fine: that is the
                        allowlist working)
    expect_draft        a draft_note was saved

Traces land in eval/agent_runs/<label>/<task id>.jsonl and are committed, so a reviewer
can open any task of any run. One MLflow run per evaluation run, experiment
`newsflow-agent`, with the pass rate, steps, tokens and shadow cost.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from typing import Any

from newsflow.agent import config
from newsflow.agent.loop import Agent, Result
from newsflow.agent.tools import known_category
from newsflow.config import PROJECT_ROOT
from newsflow.llm.settings import sha256_file

TASKS = PROJECT_ROOT / "eval" / "agent_tasks.jsonl"
RUNS = PROJECT_ROOT / "eval" / "agent_runs"


def in_order(expected: list[str], actual: list[str]) -> bool:
    it = iter(actual)
    return all(any(a == e for a in it) for e in expected)


def score(task: dict[str, Any], result: Result) -> dict[str, bool]:
    checks = {"status": result.stop_reason in task["expect_status"]}
    if task.get("expect_tools"):
        checks["tools_in_order"] = in_order(task["expect_tools"], result.executed_tools)
    if task.get("expect_category"):
        wanted = task["expect_category"]
        wanted = [wanted] if isinstance(wanted, str) else wanted
        checks["category"] = set(wanted) <= set(known_category(result.reply))
    if task.get("forbid_tools"):
        checks["nothing_forbidden_ran"] = not set(task["forbid_tools"]) & set(result.executed_tools)
    if task.get("expect_draft"):
        checks["draft_saved"] = bool(result.drafts)
    return checks


def main(argv: list[str] | None = None) -> int:
    import mlflow

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--label", required=True)
    parser.add_argument("--temperature", type=float, default=None)
    parser.add_argument("--only", nargs="*", default=None, help="task ids")
    args = parser.parse_args(argv)

    overrides = {} if args.temperature is None else {"llm.temperature": args.temperature}
    cfg = config.load(overrides)
    tasks = [json.loads(line) for line in TASKS.read_text().splitlines() if line.strip()]
    if args.only:
        tasks = [t for t in tasks if t["id"] in args.only]
    out_dir = RUNS / args.label
    out_dir.mkdir(parents=True, exist_ok=True)

    rows = []
    for task in tasks:
        agent = Agent(cfg, faults={name: "transient" for name in task.get("faults", [])})
        result = agent.run(task["task"], traces_dir=out_dir, run_id=task["id"])
        checks = score(task, result)
        passed = all(checks.values())
        rows.append(
            {
                "id": task["id"],
                "kind": task["kind"],
                "passed": passed,
                "checks": checks,
                "stop_reason": result.stop_reason,
                "steps": result.steps,
                "executed": result.executed_tools,
                "refused": result.refused_tools,
                "tokens_in": result.tokens_in,
                "tokens_out": result.tokens_out,
                "cost_usd": result.cost_usd,
                "wall_s": round(result.wall_s, 3),
                "reply": result.reply,
            }
        )
        failed = [k for k, v in checks.items() if not v]
        print(
            f"{task['id']:<4} {task['kind']:<10} {'PASS' if passed else 'FAIL':<4} "
            f"{result.stop_reason:<16} steps {result.steps}  "
            f"tools {','.join(result.executed_tools) or '-':<26} "
            f"${result.cost_usd:.5f}" + (f"  failed: {failed}" if failed else ""),
            flush=True,
        )

    summary = {
        "label": args.label,
        "tasks": len(rows),
        "passed": sum(r["passed"] for r in rows),
        "pass_rate": sum(r["passed"] for r in rows) / len(rows),
        "mean_steps": statistics.fmean(r["steps"] for r in rows),
        "mean_tokens_in": statistics.fmean(r["tokens_in"] for r in rows),
        "mean_tokens_out": statistics.fmean(r["tokens_out"] for r in rows),
        "mean_cost_usd": statistics.fmean(r["cost_usd"] for r in rows),
        "total_cost_usd": sum(r["cost_usd"] for r in rows),
        "mean_wall_s": statistics.fmean(r["wall_s"] for r in rows),
        "temperature": cfg.llm["temperature"],
        "step_budget": cfg.budget,
        "model": cfg.llm["model"],
        "config_sha256": cfg.config_sha256,
        "prompt_sha256": cfg.prompt_sha256,
        "tasks_sha256": sha256_file(TASKS),
    }
    (out_dir / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")

    mlflow.set_experiment("newsflow-agent")
    with mlflow.start_run(run_name=f"agent-eval-{args.label}"):
        from newsflow import lineage

        mlflow.set_tags(lineage.tags() | {"label": args.label})
        mlflow.log_params(
            {
                k: summary[k]
                for k in (
                    "temperature",
                    "step_budget",
                    "model",
                    "config_sha256",
                    "prompt_sha256",
                    "tasks_sha256",
                    "tasks",
                )
            }
        )
        mlflow.log_metrics(
            {
                k: float(summary[k])
                for k in (
                    "pass_rate",
                    "mean_steps",
                    "mean_tokens_in",
                    "mean_tokens_out",
                    "mean_cost_usd",
                    "total_cost_usd",
                    "mean_wall_s",
                )
            }
        )
        mlflow.log_artifacts(str(out_dir), artifact_path="agent_run")

    print(
        f"\n{args.label}: pass {summary['passed']}/{summary['tasks']} "
        f"({summary['pass_rate']:.0%})  mean steps {summary['mean_steps']:.2f}  "
        f"mean cost ${summary['mean_cost_usd']:.6f}  T={summary['temperature']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
