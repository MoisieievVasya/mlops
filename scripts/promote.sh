#!/usr/bin/env bash
# `make promote VERSION=n` — move @champion in the registry, restart the ML service, and
# show that the pod now serves version n from the SAME image (no rebuild).
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION="${1:?usage: promote.sh VERSION}"
NS=newsflow
set -a; . ./.env; set +a
export MLFLOW_DISABLE_AGENT_HINT=1

ask() {
  kubectl -n "$NS" run "probe-$RANDOM" --rm -i --restart=Never --quiet --image=curlimages/curl:8.11.1 -- \
    curl -sS -X POST http://ml-service/predict -H 'content-type: application/json' \
    -d '{"headline":"Senate passes the budget bill after an all-night session"}' \
    | python3 -c "import json,sys; d=json.load(sys.stdin); print('  /predict answered by', d['model']['name'], 'v'+d['model']['version'], '@'+d['model']['alias'], '| image', d['image_commit'])"
}
image() {
  kubectl -n "$NS" get pods -l app=ml-service -o jsonpath='{range .items[*]}{.status.containerStatuses[0].imageID}{"\n"}{end}' | sort -u | sed 's/^/  image id /'
}

echo "--- before"; ask; image
echo "--- registry: move the alias"
uv run --frozen --extra serve --extra monitor --extra llm python -m newsflow.serving.promote --version "$VERSION" 2>/dev/null
echo "--- restart the Deployment (no build, no manifest change)"
kubectl -n "$NS" rollout restart deployment/ml-service >/dev/null
kubectl -n "$NS" rollout status deployment/ml-service --timeout=180s
echo "--- after"; ask; image
