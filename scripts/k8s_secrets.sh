#!/usr/bin/env bash
# Create the cluster's Secrets from .env — the only place credentials live (design 6.4).
# Nothing here is written to disk or to Git; `kubectl apply` makes it idempotent.
#
#   newsflow-warehouse     NEWSFLOW_DSN — ML service, LLM service, drift job, retrain job
#   newsflow-mlflow-store  backend store URI + object-store keys — the tracking server only
#   newsflow-llm           NEWSFLOW_LLM_API_KEY — empty for the local vLLM
#   grafana-admin          the Grafana admin password
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
NS=newsflow
PG_PORT="${POSTGRES_HOST_PORT:-5433}"
S3_PORT="${MINIO_API_PORT:-9100}"

apply() { kubectl -n "$NS" create secret generic "$@" --dry-run=client -o yaml | kubectl apply -f - >/dev/null; }

kubectl apply -f k8s/namespace.yaml >/dev/null
apply newsflow-warehouse \
  --from-literal=NEWSFLOW_DSN="postgresql://${POSTGRES_USER}:${POSTGRES_PASSWORD}@warehouse:${PG_PORT}/newsflow"
apply newsflow-mlflow-store \
  --from-literal=MLFLOW_BACKEND_STORE_URI="postgresql://${POSTGRES_USER}:${POSTGRES_PASSWORD}@warehouse:${PG_PORT}/mlflow" \
  --from-literal=MLFLOW_S3_ENDPOINT_URL="http://objectstore:${S3_PORT}" \
  --from-literal=AWS_ACCESS_KEY_ID="${MINIO_ROOT_USER}" \
  --from-literal=AWS_SECRET_ACCESS_KEY="${MINIO_ROOT_PASSWORD}"
apply newsflow-llm --from-literal=NEWSFLOW_LLM_API_KEY="${NEWSFLOW_LLM_API_KEY:-}"
apply grafana-admin --from-literal=password="${GRAFANA_ADMIN_PASSWORD:-newsflow-local-dev}"
echo "secrets: newsflow-warehouse newsflow-mlflow-store newsflow-llm grafana-admin"
