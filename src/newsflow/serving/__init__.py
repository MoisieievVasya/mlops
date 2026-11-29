"""The two HTTP services of Lab 4, and what they share.

features     — a CMS draft (the request body) → the frame the model was trained on
request_log  — every served prediction, written to monitoring.prediction_log
metrics      — the Prometheus series both services expose on /metrics
ml_service   — the Lab 2 model behind /predict, loaded from the registry by alias
llm_service  — the Lab 3 assist behind /ask and its retriever behind /retrieve

Both follow one health contract: /healthz says the process is alive (liveness),
/readyz says it can answer (readiness). A service that cannot answer is not ready, and
Kubernetes sends it no traffic.
"""
