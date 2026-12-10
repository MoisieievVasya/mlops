# Labs 4–5 — how to run every experiment

Run from the repository root, in this order. Each step says what to keep for the README.

## 0. Bring-up (once per session)

```bash
make llm-serve            # terminal 1, leave running (vLLM on the GPU, tool calling on)
make system-up            # terminal 2: platform + Minikube + images (tag = commit) + deploy + smoke
make k8s-forward          # 8081 ML · 8082 LLM · 3000 Grafana · 9090 Prometheus · 8025 Mailpit · 5002 MLflow
```

Keep: the last block of `system-up` (pods, services, step timings). Measured on a clean clone with a
deleted cluster: **246 s** (images 164 s, cluster 29 s, deploy 34 s), tag `73f91ee21e1e`. From an empty
machine (no volumes, no raw data, no cluster): **36 min**, of which 32 min is the Lab 2 backfill and training.

## 1. Health contract — the model is missing, the pod never gets traffic

```bash
make missing-model-demo
```

Keep the whole output (new pod `0/1 READY`, `/readyz` 503 with the reason, `/healthz` alive, endpoints
list only the old pod, rollback).

## 2. Drift → alert → human → retrain (≈ 20 minutes, the CronJob runs every 5 min)

```bash
make replay N=300                                   # baseline window 1
# wait until the next :x0 / :x5 tick has passed, then
make replay N=300                                   # baseline window 2
# wait one more tick, then the injected shift: the CMS drops the dek on 40% of articles
make replay N=300 SHIFT=dek_outage FRACTION=0.4
```

Within 5 minutes of the shift:

```bash
make drift-now                                      # optional: run the drift job immediately
kubectl -n newsflow get jobs -l app=retrain         # the Job the alert started (stretch)
kubectl -n newsflow logs job/<retrain-…> | tail -8  # registered vN @candidate, champion untouched
```

Keep:
- the three `replay` summaries;
- the drift log lines (`kubectl -n newsflow logs job/<drift-…> --tail=1`): baseline `has_dek` p ≈ 0.3–0.4, shifted p = 0;
- the email in Mailpit, http://localhost:8025 (`[newsflow FIRING] NewsflowDekDrift (ticket)`);
- the retrain Job's annotations: `kubectl -n newsflow get job <retrain-…> -o jsonpath='{.metadata.annotations}'`.

## 3. The alias is the deployment — promote without a rebuild, then roll back

```bash
make promote VERSION=<the candidate's number>       # /predict now reports vN, same image id
make promote VERSION=2                              # back to the champion
```

Keep both outputs (the image id line is identical before and after).

## 4. Screenshots (docs/screenshots/lab4/)

```bash
for p in "grafana:http://localhost:3000/d/newsflow/?orgId=1&kiosk&from=now-1h&to=now" \
         "mailpit:http://localhost:8025" "alertmanager:http://localhost:9093/#/alerts" \
         "mlflow-registry:http://localhost:5002/#/models/newsflow-category-router"; do
  google-chrome --headless=new --disable-gpu --window-size=1800,2200 --virtual-time-budget=15000 \
    --screenshot="docs/screenshots/lab4/${p%%:*}.png" "${p#*:}"
done
```

Grafana must show at least two drift points before the shift and one after.

## 5. Performance benchmarks for design 7.3 (after step 2 — they add rows to the request log)

```bash
make bench
```

Keep the JSON lines (p50/p95/p99, throughput at concurrency 1/4/8, `/retrieve` and `/ask`) and the
memory table.

## 6. Lab 5 — the agent

```bash
make agent Q='Promote version 3 of the category router to champion'   # one trace, printed
make agent Q='Which section is "Lakers Beat The Celtics" for?' FAULT=predict   # ends on the budget
make agent-eval LABEL=run1                     # 16 tasks, T = 0.3 (the served temperature)
make agent-eval LABEL=run2                     # same, second run
make agent-eval LABEL=run3 TEMPERATURE=0.0     # isolates sampling from everything else
```

Keep: the last line of each eval run (pass rate, mean steps, mean cost) and the FAIL lines.
Traces land in `eval/agent_runs/<label>/<task>.jsonl` (commit them); read one with
`make agent-trace TRACE=eval/agent_runs/run1/t12.jsonl`. If run1 and run2 differ, open the differing
task's two traces and note why (sampling, a recovered tool call, a retrieval tie).

## 7. Submit

Paste the kept outputs into README (Lab 4 and Lab 5 sections, scorecard rows) and design 7.3, then:

```bash
git add -A && git commit -m "lab 4: results"     && git tag lab-4
git add -A && git commit -m "lab 5: evaluation"  && git tag lab-5
git push && git push --tags
```

## Shutting down

```bash
make k8s-unforward && make system-down && docker compose stop
```
