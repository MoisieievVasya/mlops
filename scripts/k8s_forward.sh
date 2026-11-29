#!/usr/bin/env bash
# Port-forward the cluster's services to the laptop. Minikube on Docker Desktop puts the
# node's IP inside Docker's VM, so NodePorts are not reachable from the host; kubectl
# port-forward is. PIDs are kept in .k8s-forward.pids (gitignored).
#
#   8081 ML service   8082 LLM service   5002 MLflow (in-cluster)   3000 Grafana
#   9090 Prometheus   9093 Alertmanager  9091 Pushgateway           8025 Mailpit (the inbox)
#
# A port-forward is attached to one pod and does not notice when a rollout replaces it
# (measured: the agent then saw "service unreachable" on every call). So each forward
# targets a ready pod by name, and a watchdog re-attaches when that pod goes away.
set -euo pipefail
cd "$(dirname "$0")/.."
PIDS=.k8s-forward.pids
NS=newsflow

stop() {
  [[ -f $PIDS ]] || return 0
  while read -r pid; do kill "$pid" 2>/dev/null || true; done < "$PIDS"
  : > "$PIDS"
  pkill -f "kubectl -n $NS port-forward" 2>/dev/null || true
}

ready_pod() {
  kubectl -n "$NS" get pods -l "app=$1" \
    -o jsonpath='{range .items[*]}{.metadata.name}{" "}{.status.conditions[?(@.type=="Ready")].status}{" "}{.metadata.deletionTimestamp}{"\n"}{end}' \
    2>/dev/null | awk '$2=="True" && NF==2 {print $1; exit}'
}

forward() {  # app local remote
  local app=$1 local=$2 remote=$3 pod pid
  while true; do
    pod=$(ready_pod "$app")
    if [[ -z "$pod" ]]; then sleep 3; continue; fi
    kubectl -n "$NS" port-forward "pod/$pod" "$local:$remote" >/dev/null 2>&1 &
    pid=$!
    while kill -0 "$pid" 2>/dev/null; do
      sleep 3
      kubectl -n "$NS" get pod "$pod" -o jsonpath='{.metadata.deletionTimestamp}' 2>/dev/null \
        | grep -q . && break
      kubectl -n "$NS" get pod "$pod" >/dev/null 2>&1 || break
    done
    kill "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
  done
}

start() {
  stop
  for spec in ml-service:8081:8080 llm-service:8082:8080 mlflow:5002:5000 grafana:3000:3000 \
              prometheus:9090:9090 alertmanager:9093:9093 pushgateway:9091:9091 mailpit:8025:8025; do
    IFS=: read -r app local remote <<< "$spec"
    forward "$app" "$local" "$remote" &
    echo $! >> "$PIDS"
    printf '  %-13s http://localhost:%s\n' "$app" "$local"
  done
  sleep 3
}

case "${1:-start}" in
  start) start ;;
  stop) stop ;;
  *) echo "usage: $0 start|stop"; exit 2 ;;
esac
