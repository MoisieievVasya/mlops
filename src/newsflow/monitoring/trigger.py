"""The Alertmanager webhook that turns an alert into a retrain Job (Lab 4 stretch).

    uvicorn newsflow.monitoring.trigger:app --port 8080

Alertmanager routes every alert labelled `action="retrain"` here (and, in parallel, to
the on-call email — the human is told either way). For each *firing* alert this creates
one Kubernetes Job running `newsflow.monitoring.retrain`, named after the alert's
fingerprint and start time. That name is the idempotency key: Alertmanager re-sends a
group every `group_interval`, and the second create of the same Job name is refused by
the API server (409), so one alert episode starts exactly one retrain.

The pod talks to the API server with its own ServiceAccount, whose Role allows creating
Jobs in this namespace and nothing else (k8s/actions/retrain-trigger.yaml).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import ssl
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest

log = logging.getLogger("newsflow.trigger")

SA = Path("/var/run/secrets/kubernetes.io/serviceaccount")
API = os.environ.get("KUBERNETES_API", "https://kubernetes.default.svc")
IMAGE = os.environ.get("NEWSFLOW_RETRAIN_IMAGE", "newsflow-monitor:unknown")
ACTION_LABEL = "retrain"

TRIGGERS = Counter("newsflow_retrain_triggers_total", "Alert → Job decisions", ["result"])

app = FastAPI(title="newsflow retrain trigger")


def job_name(alert: dict[str, Any]) -> str:
    key = f"{alert.get('fingerprint', '')}:{alert.get('startsAt', '')}"
    return f"retrain-{hashlib.sha256(key.encode()).hexdigest()[:10]}"


def job_manifest(alert: dict[str, Any], namespace: str) -> dict[str, Any]:
    labels = alert.get("labels", {})
    name = job_name(alert)
    env_from = [
        {"configMapRef": {"name": os.environ.get("NEWSFLOW_CONFIGMAP", "newsflow-config")}},
        {"secretRef": {"name": os.environ.get("NEWSFLOW_WAREHOUSE_SECRET", "newsflow-warehouse")}},
    ]
    return {
        "apiVersion": "batch/v1",
        "kind": "Job",
        "metadata": {
            "name": name,
            "namespace": namespace,
            "labels": {"app": "retrain", "newsflow/trigger": "alert"},
            "annotations": {
                "newsflow/alertname": labels.get("alertname", ""),
                "newsflow/fingerprint": alert.get("fingerprint", ""),
                "newsflow/startsAt": alert.get("startsAt", ""),
                "newsflow/summary": alert.get("annotations", {}).get("summary", ""),
            },
        },
        "spec": {
            "backoffLimit": 0,
            "ttlSecondsAfterFinished": 86400,
            "activeDeadlineSeconds": 1200,
            "template": {
                "metadata": {"labels": {"app": "retrain"}},
                "spec": {
                    "restartPolicy": "Never",
                    "containers": [
                        {
                            "name": "retrain",
                            "image": IMAGE,
                            "imagePullPolicy": "Never",
                            "command": [
                                "python",
                                "-m",
                                "newsflow.monitoring.retrain",
                                "--alert",
                                labels.get("alertname", "unknown"),
                                "--fingerprint",
                                alert.get("fingerprint", "unknown"),
                            ],
                            "envFrom": env_from,
                            "resources": {
                                "requests": {"cpu": "500m", "memory": "768Mi"},
                                "limits": {"memory": "2Gi"},
                            },
                        }
                    ],
                },
            },
        },
    }


def create_job(manifest: dict[str, Any]) -> tuple[int, str]:
    namespace = manifest["metadata"]["namespace"]
    token = (SA / "token").read_text()
    context = ssl.create_default_context(cafile=str(SA / "ca.crt"))
    request = urllib.request.Request(
        f"{API}/apis/batch/v1/namespaces/{namespace}/jobs",
        data=json.dumps(manifest).encode(),
        method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, context=context, timeout=10) as reply:  # noqa: S310
            return reply.status, "created"
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode(errors="replace")[:300]


@app.post("/alertmanager")
async def alertmanager(request: Request) -> dict[str, Any]:
    body = await request.json()
    namespace = (SA / "namespace").read_text().strip() if SA.exists() else "newsflow"
    results = []
    for alert in body.get("alerts", []):
        if alert.get("status") != "firing" or alert.get("labels", {}).get("action") != ACTION_LABEL:
            TRIGGERS.labels("ignored").inc()
            continue
        status, detail = create_job(job_manifest(alert, namespace))
        result = {201: "created", 409: "duplicate"}.get(status, "failed")
        TRIGGERS.labels(result).inc()
        log.warning(
            "alert %s → job %s: %s %s",
            alert["labels"].get("alertname"),
            job_name(alert),
            status,
            detail[:120],
        )
        results.append({"job": job_name(alert), "result": result, "status": status})
    return {"results": results}


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "alive"}


@app.get("/metrics")
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
