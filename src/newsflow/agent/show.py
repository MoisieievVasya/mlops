"""A trace as something a person can read: one line per call, then the outcome.

make agent-trace TRACE=eval/agent_runs/run1/t07.jsonl
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from newsflow.agent.trace import read


def _short(value: object, width: int) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = " ".join(str(text).split())
    return text if len(text) <= width else text[: width - 1] + "…"


def render(path: Path) -> str:
    events = read(Path(path))
    start = next(e for e in events if e["event"] == "run_start")
    end = next((e for e in events if e["event"] == "run_end"), None)
    lines = [
        f"trace   {path}",
        f"task    {start['task']}",
        f"model   {start['model']}  T={start['temperature']}  budget={start['step_budget']}  "
        f"allowlist={start['allowlist']}"
        + (f"  faults={start['faults']}" if start["faults"] else ""),
        "",
        f"{'step':>4}  {'event':<9} {'what':<24} {'status':<9} {'ms':>7} {'tok in/out':>11} "
        f"{'$':>9}  detail",
    ]
    for e in events:
        if e["event"] == "llm_call":
            if "error" in e:
                lines.append(
                    f"{e['step']:>4}  llm       {'':<24} {'error':<9} {'':>7} {'':>11} {'':>9}  {e['error']}"  # noqa: E501
                )
                continue
            wants = ", ".join(c["tool"] for c in e["tool_calls"]) or "(reply)"
            lines.append(
                f"{e['step']:>4}  llm       {_short(wants, 24):<24} {e['finish_reason']:<9} "
                f"{e['latency_ms']:>7.0f} {e['tokens_in']:>5}/{e['tokens_out']:<5} "
                f"{e['cost_usd']:>9.6f}  {_short(e['content'] or '', 60)}"
            )
        elif e["event"] == "tool_call":
            lines.append(
                f"{e['step']:>4}    tool    {_short(e['tool'] + ' ' + json.dumps(e['arguments'], ensure_ascii=False), 24):<24} "  # noqa: E501
                f"{e['status']:<9} {e['latency_ms']:>7.0f} {'':>11} {'':>9}  {_short(e['output'], 60)}"  # noqa: E501
            )
    if end:
        lines += [
            "",
            f"stop    {end['stop_reason']}  after {end['steps']} step(s), {end['tool_calls']} tool call(s)",  # noqa: E501
            f"cost    {end['tokens_in']} in / {end['tokens_out']} out tokens, "
            f"${end['cost_usd']:.6f} (shadow: {start['cost_basis']}), {end['wall_s']:.2f} s",
            f"reply   {end['reply']}",
        ]
        if end.get("drafts"):
            lines.append(f"drafts  {json.dumps(end['drafts'], ensure_ascii=False)}")
    return "\n".join(lines)


if __name__ == "__main__":
    print(render(Path(sys.argv[1])))
