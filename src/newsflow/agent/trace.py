"""One JSON-lines file per agent run — what a reviewer opens after the fact.

Events, in the order they happened:

    run_start   task, model, temperature, budget, allowlist, config and prompt hashes, commit
    llm_call    step, tokens in/out, latency, shadow cost, finish reason, tool calls requested
    tool_call   step, tool, arguments, status (ok | error | refused | duplicate), output, latency
    run_end     stop reason, final reply, steps, total tokens, total cost, wall time

Nothing is summarised away: the tool output is the output the model was given. A log
says "predict was called"; the trace says what it was called with, what came back, what
the model did next, and what it cost.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class Trace:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = path.open("w", encoding="utf-8")
        self._t0 = time.perf_counter()

    def event(self, kind: str, **fields: Any) -> None:
        record = {
            "event": kind,
            "t_ms": round((time.perf_counter() - self._t0) * 1000, 1),
            "at": datetime.now(UTC).isoformat(timespec="milliseconds"),
            **fields,
        }
        self._handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        self._handle.flush()

    def close(self) -> None:
        self._handle.close()


def read(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
