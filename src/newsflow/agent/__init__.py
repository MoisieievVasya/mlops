"""The Lab 5 agent: the editors' desk assistant over the Lab 3 retriever and the Lab 4 endpoint.

config    — conf/agent.yaml and the system prompt, read once and hashed onto every trace
tools     — the tool catalogue: three the agent may run, three it is shown and refused
trace     — one JSON-lines file per run: every LLM call and tool call, tokens, time, cost
loop      — the loop: budget, allowlist, duplicate guard, stop condition, stated reason
cli       — `make agent Q="..."` — one task, one trace
evaluate  — `make agent-eval` — the task set, twice, pass rate / steps / cost per run
show      — `make agent-trace TRACE=...` — a trace as a table a reviewer can read
"""
