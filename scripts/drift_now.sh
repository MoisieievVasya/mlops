#!/usr/bin/env bash
# Run the drift CronJob once, now, instead of waiting for the next 5-minute tick.
set -euo pipefail
NS=newsflow
job="drift-manual-$(date +%s)"
kubectl -n "$NS" create job "$job" --from=cronjob/drift >/dev/null
kubectl -n "$NS" wait --for=condition=complete --timeout=240s "job/$job" >/dev/null \
  || { kubectl -n "$NS" logs "job/$job" --tail=30; exit 1; }
kubectl -n "$NS" logs "job/$job" --tail=2
