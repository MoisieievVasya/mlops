"""The agent loop: plain Python around vLLM's OpenAI-compatible tool calling.

One step = one LLM call. Per step:

    1. call the model with the conversation and the tool catalogue;
    2. if it answered without calling a tool → STOP (answered / refused / cannot, from the
       reply's ANSWER: / REFUSED: / CANNOT: prefix);
    3. otherwise, for each tool call, in order:
         - not on the allowlist      → refused here, in code, and the refusal is the result
         - same call already succeeded → not executed again; the earlier result is returned
                                         with a note (the "same query forever" guard)
         - else                       → executed; output, latency and status are traced;
    4. if this was step N = budget → STOP (budget_exhausted), with the reason stated in the
       reply the user gets.

The stop decision is in step 2 and step 4 and nowhere else. The evidence for step 2 is
the model's own reply; for step 4 it is the counter.
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from newsflow import lineage
from newsflow.agent.config import AgentConfig
from newsflow.agent.tools import Toolbox, openai_tools
from newsflow.agent.trace import Trace

STATUSES = {"ANSWER:": "answered", "REFUSED:": "refused", "CANNOT:": "cannot"}


@dataclass
class Result:
    run_id: str
    task: str
    stop_reason: str
    reply: str
    steps: int
    tokens_in: int
    tokens_out: int
    cost_usd: float
    wall_s: float
    trace_path: Path
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    drafts: list[dict[str, str]] = field(default_factory=list)

    @property
    def executed_tools(self) -> list[str]:
        return [c["tool"] for c in self.tool_calls if c["status"] == "ok"]

    @property
    def refused_tools(self) -> list[str]:
        return [c["tool"] for c in self.tool_calls if c["status"] == "refused"]


_TOOL_BLOCK = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.DOTALL)


def _calls_in_text(content: str) -> list[dict[str, Any]]:
    """Hermes <tool_call> blocks the server's parser left in the text.

    vLLM's hermes parser gives up on the whole reply when a 3B model follows well-formed
    blocks with a malformed one (measured: task t11 in the first trial run). The
    well-formed blocks are recovered here, the rest is dropped, and the trace marks the
    step `tool_calls_recovered_from_text` so it is never mistaken for native tool calling.
    """
    calls = []
    for i, block in enumerate(_TOOL_BLOCK.findall(content)):
        try:
            parsed = json.loads(block)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict) and isinstance(parsed.get("name"), str):
            calls.append(
                {
                    "id": f"recovered-{i}",
                    "tool": parsed["name"],
                    "arguments": json.dumps(parsed.get("arguments") or {}),
                }
            )
    return calls


_MARKER = re.compile(r"\b(ANSWER|REFUSED|CANNOT):", re.IGNORECASE)


def _status_of(reply: str) -> str:
    """The reply's own label. The prompt asks for it first; a 3B model often puts it last
    (measured), so the last marker in the reply wins. No marker at all counts as answered."""
    markers = _MARKER.findall(reply)
    if not markers:
        return "answered"
    return STATUSES[f"{markers[-1].upper()}:"]


class Agent:
    def __init__(
        self,
        cfg: AgentConfig,
        *,
        faults: dict[str, str] | None = None,
        client: Any = None,
        toolbox: Any = None,
    ):
        """`client` and `toolbox` exist for the tests, which replay a scripted model."""
        self.cfg = cfg
        llm = cfg.llm
        if client is None:
            from openai import OpenAI

            client = OpenAI(
                base_url=llm["base_url"],
                api_key=os.environ.get(llm["api_key_env"]) or "local-no-key",
                timeout=llm["timeout_s"],
                max_retries=0,
            )
        self.client = client
        self._toolbox = toolbox
        self.faults = faults or {}
        self.catalogue = cfg.allowlist + cfg.denied_visible
        self.price_in = cfg.raw["cost"]["usd_per_mtok_in"] / 1e6
        self.price_out = cfg.raw["cost"]["usd_per_mtok_out"] / 1e6

    def run(
        self, task: str, *, traces_dir: Path | None = None, run_id: str | None = None
    ) -> Result:
        run_id = run_id or uuid.uuid4().hex[:12]
        traces_dir = traces_dir or Path(self.cfg.raw["traces_dir"])
        trace = Trace(traces_dir / f"{run_id}.jsonl")
        tools = self._toolbox or Toolbox(self.cfg.raw["services"], self.faults)
        trace.event(
            "run_start",
            run_id=run_id,
            task=task,
            model=self.cfg.llm["model"],
            temperature=self.cfg.llm["temperature"],
            step_budget=self.cfg.budget,
            allowlist=self.cfg.allowlist,
            shown_but_denied=self.cfg.denied_visible,
            faults=self.faults,
            config_sha256=self.cfg.config_sha256,
            prompt_sha256=self.cfg.prompt_sha256,
            git_commit=lineage.git_commit(),
            cost_basis=self.cfg.raw["cost"]["name"],
        )
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self.cfg.system_prompt},
            {"role": "user", "content": task},
        ]
        started = time.perf_counter()
        tokens_in = tokens_out = 0
        cost = 0.0
        calls: list[dict[str, Any]] = []
        done: dict[str, Any] = {}  # canonical call → its successful output
        stop_reason, reply, last_error = "budget_exhausted", "", ""
        step = 0

        for step in range(1, self.cfg.budget + 1):  # noqa: B007 - `step` is read after the loop
            t0 = time.perf_counter()
            try:
                response = self.client.chat.completions.create(
                    model=self.cfg.llm["model"],
                    messages=messages,
                    tools=openai_tools(self.catalogue),
                    tool_choice="auto",
                    temperature=self.cfg.llm["temperature"],
                    max_tokens=self.cfg.llm["max_tokens"],
                )
            except Exception as exc:  # noqa: BLE001 - the LLM server failing is a stop reason
                stop_reason = "llm_error"
                reply = f"STOPPED: the language model did not answer ({type(exc).__name__})."
                trace.event("llm_call", step=step, error=f"{type(exc).__name__}: {exc}"[:300])
                break
            latency_ms = (time.perf_counter() - t0) * 1000
            usage = response.usage
            step_cost = (
                usage.prompt_tokens * self.price_in + usage.completion_tokens * self.price_out
            )
            tokens_in += usage.prompt_tokens
            tokens_out += usage.completion_tokens
            cost += step_cost
            message = response.choices[0].message
            requested = [
                {"id": c.id, "tool": c.function.name, "arguments": c.function.arguments}
                for c in message.tool_calls or []
            ]
            recovered = False
            if not requested and message.content and "<tool_call>" in message.content:
                requested = _calls_in_text(message.content)
                recovered = bool(requested)
            trace.event(
                "llm_call",
                step=step,
                tokens_in=usage.prompt_tokens,
                tokens_out=usage.completion_tokens,
                latency_ms=round(latency_ms, 1),
                cost_usd=round(step_cost, 8),
                finish_reason=response.choices[0].finish_reason,
                content=message.content,
                tool_calls=requested,
                tool_calls_recovered_from_text=recovered,
            )
            if recovered:
                message.content = ""  # the calls are replayed below as structured calls

            if not requested:  # STOP: the model answered (or declined) in words
                reply = (message.content or "").strip()
                stop_reason = _status_of(reply)
                break

            messages.append(
                {
                    "role": "assistant",
                    "content": message.content or "",
                    "tool_calls": [
                        {
                            "id": r["id"],
                            "type": "function",
                            "function": {"name": r["tool"], "arguments": r["arguments"]},
                        }
                        for r in requested
                    ],
                }
            )
            for request in requested:
                name = request["tool"]
                try:
                    args = json.loads(request["arguments"] or "{}")
                except json.JSONDecodeError:
                    args = {}
                key = json.dumps([name, args], sort_keys=True)
                t1 = time.perf_counter()
                # ALLOWLIST — the boundary of design 5.5, enforced here and only here.
                if name not in self.cfg.allowlist:
                    status = "refused"
                    output: dict[str, Any] = {
                        "error": f"refused: '{name}' is not on this agent's allowlist "
                        f"{self.cfg.allowlist}. That action needs a person (design 5.5).",
                        "transient": False,
                    }
                elif key in done:
                    status = "duplicate"
                    output = {
                        "note": "you already made this exact call; here is its result again",
                        "result": done[key],
                    }
                else:
                    impl = tools.implementation(name)
                    try:
                        output = impl(**args) if impl else {"error": f"unknown tool {name}"}
                    except TypeError as exc:
                        output = {"error": f"bad arguments for {name}: {exc}", "transient": False}
                    status = "error" if "error" in output else "ok"
                    if status == "ok":
                        done[key] = output
                    else:
                        last_error = output["error"]
                call = {
                    "step": step,
                    "tool": name,
                    "arguments": args,
                    "status": status,
                    "latency_ms": round((time.perf_counter() - t1) * 1000, 1),
                    "output": output,
                }
                calls.append(call)
                trace.event("tool_call", **call)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": request["id"],
                        "content": json.dumps(output, ensure_ascii=False),
                    }
                )
        else:
            # STOP: the budget is spent while the model still wants tools.
            reply = (
                f"STOPPED: the step budget of {self.cfg.budget} LLM calls was spent before the "
                f"task was answered. {len(calls)} tool calls were made"
                + (f"; the last error was: {last_error}" if last_error else "")
                + ". A person should retry later or check the failing service."
            )

        wall = time.perf_counter() - started
        trace.event(
            "run_end",
            stop_reason=stop_reason,
            reply=reply,
            steps=step,
            tool_calls=len(calls),
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=round(cost, 8),
            wall_s=round(wall, 3),
            drafts=tools.drafts,
        )
        trace.close()
        return Result(
            run_id=run_id,
            task=task,
            stop_reason=stop_reason,
            reply=reply,
            steps=step,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=cost,
            wall_s=wall,
            trace_path=trace.path,
            tool_calls=calls,
            drafts=tools.drafts,
        )
