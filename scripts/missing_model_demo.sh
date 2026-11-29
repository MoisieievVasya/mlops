#!/usr/bin/env bash
# "Readiness is the contract" — tested on purpose.
#
# Point the ML service at an alias that does not exist in the registry. The new pod
# starts, stays alive (liveness passes), never becomes ready (readiness 503), and so
# receives no traffic: the old pod keeps serving because the rollout has maxUnavailable 0.
# Then roll back. Everything printed here is what the README quotes.
set -euo pipefail
NS=newsflow
echo "--- 1. point the Deployment at @does-not-exist (the 'model artifact absent' case)"
kubectl -n "$NS" set env deployment/ml-service NEWSFLOW_MODEL_ALIAS=does-not-exist >/dev/null
sleep 45
echo; echo "--- 2. pods: the new one is Running but 0/1 READY; the old one still serves"
kubectl -n "$NS" get pods -l app=ml-service
new=$(kubectl -n "$NS" get pods -l app=ml-service --sort-by=.metadata.creationTimestamp -o name | tail -1)
echo; echo "--- 3. what the new pod's /readyz says (from inside the pod)"
kubectl -n "$NS" exec "$new" -- python -c "import urllib.request as u
try: u.urlopen('http://localhost:8080/readyz')
except Exception as e: print(e.code, e.read().decode())"
echo; echo "--- 4. its liveness is fine, so Kubernetes does not restart it in a loop"
kubectl -n "$NS" exec "$new" -- python -c "import urllib.request as u; print(u.urlopen('http://localhost:8080/healthz').read().decode())"
echo; echo "--- 5. the Service routes only to ready pods"
kubectl -n "$NS" get endpoints ml-service -o jsonpath='{range .subsets[*].addresses[*]}{.targetRef.name}{"\n"}{end}'
kubectl -n "$NS" get events --field-selector "involvedObject.name=${new#pod/}" --sort-by=.lastTimestamp | grep -i readiness | tail -2 || true
echo; echo "--- 6. roll back"
kubectl -n "$NS" rollout undo deployment/ml-service >/dev/null
kubectl -n "$NS" rollout status deployment/ml-service --timeout=180s
