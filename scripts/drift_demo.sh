#!/usr/bin/env bash
# `make drift-demo` — the whole Lab 4 demonstration, unattended (~25 minutes), with every
# output written to docs/evidence/ so the README quotes files, not memory:
#
#   1. two baseline windows of held-out articles, each seen by its own drift run
#   2. the injected shift (the CMS drops the dek on 40% of articles)
#   3. the alert, the email in the on-call inbox, the retrain Job the alert started
#   4. promotion of that @candidate by alias (same image), then rollback to the champion
#   5. benchmarks from inside the cluster, and Grafana / Mailpit / registry screenshots
#
# Needs: make system-up, make k8s-forward. Rows this sends are real requests and are logged.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
export MLFLOW_DISABLE_AGENT_HINT=1
NS=newsflow
OUT=docs/evidence
SHOTS=docs/screenshots/lab4
mkdir -p "$OUT" "$SHOTS"
PY="uv run --frozen --extra serve --extra monitor --extra llm python"
TAG=$(kubectl -n $NS get deploy ml-service -o jsonpath='{.spec.template.spec.containers[0].image}' | cut -d: -f2)

next_tick() {  # wait until the drift CronJob has run after now (every 5 min) and finished
  local before; before=$(kubectl -n $NS get jobs -l app=drift -o name | sort | tail -1)
  until [[ "$(kubectl -n $NS get jobs -l app=drift -o name | sort | tail -1)" != "$before" ]]; do sleep 10; done
  local job; job=$(kubectl -n $NS get jobs -l app=drift -o name | sort | tail -1)
  kubectl -n $NS wait --for=condition=complete "$job" --timeout=240s >/dev/null
  echo "$(date +%T) $job: $(kubectl -n $NS logs "$job" --tail=1)" | tee -a "$OUT/drift-runs.txt"
}

: > "$OUT/drift-runs.txt"
echo "image tag $TAG, started $(date -Is)" | tee "$OUT/replays.txt"
for label in "baseline 1" "baseline 2"; do
  echo "--- $(date +%T) $label" | tee -a "$OUT/replays.txt"
  $PY -m newsflow.monitoring.replay --n 300 2>/dev/null | tee -a "$OUT/replays.txt"
  next_tick
done
echo "--- $(date +%T) injected shift" | tee -a "$OUT/replays.txt"
$PY -m newsflow.monitoring.replay --n 300 --shift dek_outage --fraction 0.4 2>/dev/null | tee -a "$OUT/replays.txt"
before_jobs=$(kubectl -n $NS get jobs -l app=retrain -o name | sort)
next_tick

# --- the alert, the email, the Job -------------------------------------------------
until [[ "$(kubectl -n $NS get jobs -l app=retrain -o name | sort)" != "$before_jobs" ]]; do sleep 5; done
rjob=$(comm -13 <(echo "$before_jobs") <(kubectl -n $NS get jobs -l app=retrain -o name | sort) | tail -1)
kubectl -n $NS wait --for=condition=complete "$rjob" --timeout=600s >/dev/null
{
  echo "== Prometheus alerts"
  curl -s localhost:9090/api/v1/alerts | python3 -c "import json,sys; [print(a['labels']['alertname'], a['state'], 'active since', a['activeAt'], '|', a['annotations']['summary']) for a in json.load(sys.stdin)['data']['alerts']]"
  echo; echo "== The on-call inbox (Mailpit)"
  curl -s localhost:8025/api/v1/messages | python3 -c "import json,sys; [print(m['Created'], 'to', m['To'][0]['Address'], '|', m['Subject']) for m in json.load(sys.stdin)['messages']]"
  id=$(curl -s localhost:8025/api/v1/messages | python3 -c "import json,sys; print(json.load(sys.stdin)['messages'][-1]['ID'])")
  echo; echo "== The email body"; curl -s "localhost:8025/api/v1/message/$id" | python3 -c "import json,sys; print(json.load(sys.stdin)['Text'])"
  echo "== The Job the alert started (no human ran it)"
  kubectl -n $NS get "$rjob" -o jsonpath='name {.metadata.name}{"\n"}created {.metadata.creationTimestamp}{"\n"}completed {.status.completionTime}{"\n"}annotations {.metadata.annotations}{"\n"}'
  kubectl -n $NS logs deploy/retrain-trigger | grep 'job retrain' | tail -3
  echo; echo "== Its output"
  kubectl -n $NS logs "$rjob" | grep -A6 -E 'training on|"registered"'
} > "$OUT/alert-and-retrain.txt" 2>&1
candidate=$($PY -c "
from mlflow.tracking import MlflowClient; from newsflow.config import REGISTERED_MODEL
print(MlflowClient().get_model_version_by_alias(REGISTERED_MODEL,'candidate').version)" 2>/dev/null)

# --- the alias is the deployment ---------------------------------------------------------
{ echo "== promote the alert's @candidate v$candidate"; ./scripts/promote.sh "$candidate";
  echo; echo "== roll back to v2 (the candidate is not better; design 5.5)"; ./scripts/promote.sh 2; } \
  > "$OUT/promote-and-rollback.txt" 2>&1

# --- the missing-model case ----------------------------------------------------------------
./scripts/missing_model_demo.sh > "$OUT/missing-model.txt" 2>&1

# --- screenshots, while the shift is still inside the dashboard's hour ----------------------
shot() { google-chrome --headless=new --disable-gpu --no-first-run --user-data-dir="$(mktemp -d)" \
  --window-size="$3" --virtual-time-budget=20000 --screenshot="$SHOTS/$1.png" "$2" >/dev/null 2>&1 || true; }
shot grafana "http://localhost:3000/d/newsflow/?orgId=1&kiosk&from=now-45m&to=now" 1800,2050
shot mailpit "http://localhost:8025/view/latest" 1400,1300
shot mlflow-registry "http://localhost:5002/#/models/newsflow-category-router" 1600,900

# --- benchmarks ---------------------------------------------------------------------------
{ kubectl -n $NS run bench --rm -i --restart=Never --quiet --image="newsflow-monitor:$TAG" \
    --overrides='{"spec":{"containers":[{"name":"bench","image":"newsflow-monitor:'"$TAG"'","imagePullPolicy":"Never","command":["python","-m","newsflow.serving.bench"],"envFrom":[{"secretRef":{"name":"newsflow-warehouse"}}]}]}}'
  echo; kubectl top pods -n $NS; } > "$OUT/bench.txt" 2>&1
kubectl -n $NS get pods,svc > "$OUT/pods-svc.txt"
echo "done $(date -Is)" | tee -a "$OUT/replays.txt"
