#!/usr/bin/env bash
# `make system-up` — one command, from a clean clone to a /predict answer on Minikube.
#
#   1. tools       docker, minikube, kubectl, uv are on PATH; .env exists
#   2. platform    the Lab 2-3 data platform in Docker Compose: PostgreSQL (warehouse,
#                  pgvector, MLflow backend), the object store, the tracking server
#   3. bootstrap   only what is missing: raw data, the monthly backfill, a registered
#                  @champion, the retrieval index, the champion's drift reference.
#                  On a machine that has done Labs 2-3 every check passes in seconds.
#   4. cluster     minikube start (4 GB, Kubernetes 1.30.0) unless it is running
#   5. images      the ML, LLM, monitoring and MLflow images, built inside Minikube's
#                  Docker, tagged with the commit (scripts/image_tag.sh)
#   6. deploy      Secrets from .env, then the kustomization with that tag; wait for
#                  every Deployment except the LLM service (it waits for the LLM server)
#   7. smoke       POST /predict from inside the cluster, through the Service
#
# Every step is idempotent: running it twice deploys nothing new the second time.
set -euo pipefail
cd "$(dirname "$0")/.."

NS=newsflow
T0=$(date +%s)
declare -a TIMES=()
step() { STEP_NAME="$1"; STEP_T0=$(date +%s); echo; echo "==> $1"; }
done_step() { local d=$(( $(date +%s) - STEP_T0 )); TIMES+=("$(printf '%-10s %4ds' "$STEP_NAME" "$d")"); }

# --- 1 ---------------------------------------------------------------------------------
step tools
for tool in docker minikube kubectl uv; do
  command -v "$tool" >/dev/null || { echo "missing: $tool (README, Lab 4 prerequisites)"; exit 1; }
done
[[ -f .env ]] || { cp .env.example .env; echo "created .env from .env.example"; }
set -a; . ./.env; set +a
uv sync --frozen --extra serve --extra monitor --extra llm >/dev/null
PY="uv run --frozen --extra serve --extra monitor --extra llm python"
export MLFLOW_DISABLE_AGENT_HINT=1
done_step

# --- 2 ---------------------------------------------------------------------------------
step platform
docker compose up -d --wait postgres minio mlflow
# The bucket job runs once and exits; `up --wait` sometimes reports an exited one-shot
# container as a failure, so it is run, not waited for. Creating a bucket twice is a no-op.
docker compose run --rm minio-init >/dev/null
done_step

# --- 3 ---------------------------------------------------------------------------------
step bootstrap
q() { docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "${2:-newsflow}" -tAq -c "$1" 2>/dev/null || true; }
rows=$(q "SELECT count(*) FROM features.article_features")
if [[ -z "$rows" || "$rows" == "0" ]]; then
  echo "warehouse empty: running the Lab 2 pipeline (first run on this machine only)"
  # Not a bare `up --wait`: it reports the exited one-shot bucket job as a failure on a
  # fresh project (found by running this from an empty machine). Readiness is the DAG
  # being parsed, checked below.
  docker compose up -d airflow-apiserver airflow-scheduler airflow-dag-processor
  ./scripts/fetch_raw.sh
  # A fresh Airflow knows no DAG until the dag-processor has parsed the folder.
  for _ in $(seq 1 120); do
    docker compose exec -T airflow-scheduler airflow dags details ingest_month >/dev/null 2>&1 && break
    sleep 5
  done
  # Compose sets DAGS_ARE_PAUSED_AT_CREATION; a paused DAG queues the backfill forever
  # (found by running this from an empty machine).
  docker compose exec -T airflow-scheduler airflow dags unpause ingest_month >/dev/null
  docker compose exec -T airflow-scheduler airflow backfill create --dag-id ingest_month \
    --from-date 2012-01-01 --to-date 2022-09-01 --reprocess-behavior completed \
    --max-active-runs 1 >/dev/null
  # One month at a time, in order: the features of a month read the earlier months, and
  # two loads in parallel race on the same article_id (both found by a from-scratch run;
  # the archive spans 2012-01 .. 2022-09).
  echo -n "backfill running"
  for _ in $(seq 1 1440); do
    sleep 10
    pending=$(q "SELECT count(*) FROM dag_run WHERE dag_id='ingest_month' AND state NOT IN ('success','failed')" airflow)
    total=$(q "SELECT count(*) FROM dag_run WHERE dag_id='ingest_month'" airflow)
    echo -n "."
    [[ "${total:-0}" -gt 0 && "${pending:-1}" == "0" ]] && break
  done
  if [[ "${pending:-1}" != "0" ]]; then
    echo; echo "backfill not finished after 4 h: ${pending} of ${total} runs pending (Airflow UI)"; exit 1
  fi
  echo " $(q "SELECT count(*) FROM features.article_features") feature rows"
fi
if ! $PY - <<'EOF'
from mlflow.tracking import MlflowClient
from newsflow.config import REGISTERED_MODEL
MlflowClient().get_model_version_by_alias(REGISTERED_MODEL, "champion")
EOF
then
  echo "no @champion in the registry: make train"
  $PY -m newsflow.train
fi
if [[ -z "$(q "SELECT index_version FROM rag.index_meta")" ]]; then
  echo "no retrieval index: make index"
  $PY -m newsflow.llm.index
fi
$PY -m newsflow.monitoring.reference
# Airflow is not needed while serving, and Minikube needs the memory (design 6.7).
docker compose stop airflow-apiserver airflow-scheduler airflow-dag-processor >/dev/null 2>&1 || true
done_step

# --- 4 ---------------------------------------------------------------------------------
step cluster
if ! minikube status >/dev/null 2>&1; then
  minikube start --driver=docker --kubernetes-version=v1.30.0 --memory=4096 --cpus=4
fi
kubectl config use-context minikube >/dev/null
done_step

# --- 5 ---------------------------------------------------------------------------------
step images
TAG=$(./scripts/image_tag.sh)
echo "image tag: $TAG"
(
  eval "$(minikube docker-env)"
  export DOCKER_BUILDKIT=1
  for target in ml llm monitor; do
    docker build -q --target "$target" --build-arg GIT_COMMIT="$TAG" \
      -t "newsflow-$target:$TAG" -f docker/serving/Dockerfile . >/dev/null
    echo "  newsflow-$target:$TAG"
  done
  docker build -q -t "newsflow-mlflow:$TAG" docker/mlflow >/dev/null
  echo "  newsflow-mlflow:$TAG"
)
done_step

# --- 6 ---------------------------------------------------------------------------------
step deploy
./scripts/k8s_secrets.sh
CONFIG_SHA=$(cat k8s/config.env conf/llm.yaml | sha256sum | cut -c1-12)
kubectl kustomize --load-restrictor LoadRestrictionsNone k8s \
  | sed -e "s/:COMMIT\b/:${TAG}/g" -e "s/CONFIG_SHA/${CONFIG_SHA}/g" \
  | kubectl apply -f - >/dev/null
for d in mlflow ml-service pushgateway prometheus alertmanager grafana mailpit retrain-trigger; do
  kubectl -n "$NS" rollout status "deployment/$d" --timeout=420s >/dev/null
  echo "  ready: $d"
done
done_step

# --- 7 ---------------------------------------------------------------------------------
step smoke
kubectl -n "$NS" delete pod smoke --ignore-not-found >/dev/null
kubectl -n "$NS" run smoke --rm -i --restart=Never --quiet --image=curlimages/curl:8.11.1 -- \
  curl -sS -f --max-time 20 -X POST http://ml-service/predict -H 'content-type: application/json' \
  -d '{"headline":"Senate passes the budget bill after an all-night session","dek":"The vote was 51-49.","published_at":"2022-03-01"}'
echo
done_step

echo
kubectl -n "$NS" get pods,svc
echo
llm=$(kubectl -n "$NS" get deploy llm-service -o jsonpath='{.status.readyReplicas}' 2>/dev/null || true)
[[ "${llm:-0}" == "1" ]] || echo "llm-service is not ready yet: it waits for the LLM server (make llm-serve)."
echo
printf '%s\n' "${TIMES[@]}"
echo "total      $(( $(date +%s) - T0 ))s   (image tag ${TAG})"
