"""The ML service: the Lab 2 model behind /predict, loaded from the registry by alias.

    uvicorn newsflow.serving.ml_service:app --port 8080

**The alias is the deployment.** The service is configured with a registered model
name and an alias (`newsflow-category-router@champion`), never a version number or a
path, and nothing about the model is baked into the image. Promoting a version is a
registry operation followed by a restart; the image does not change (README, Lab 4).

**Readiness is the contract.** The model loads in a background thread. Until it has
loaded *and* its signature matches the columns this service builds, /readyz answers
503 and Kubernetes routes no traffic here. A missing alias, an unreachable tracking
server or a model trained on other columns all leave the pod alive and not ready —
the state a reviewer can see with `kubectl get pods` (README, "the missing-model
case"). /healthz only says the process answers, so a slow registry never gets the
pod restarted in a loop.
"""

from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from pydantic import BaseModel

from newsflow.config import MLFLOW_TRACKING_URI, REGISTERED_MODEL
from newsflow.dataset import PRIOR_COLUMNS
from newsflow.serving.features import Article, assert_matches_signature, to_frame
from newsflow.serving.request_log import RequestLog
from newsflow.taxonomy import serving_categories

log = logging.getLogger("newsflow.ml_service")

MODEL_NAME = os.environ.get("NEWSFLOW_MODEL_NAME", REGISTERED_MODEL)
MODEL_ALIAS = os.environ.get("NEWSFLOW_MODEL_ALIAS", "champion")
TAU = float(os.environ.get("NEWSFLOW_TAU", "0.6"))
IMAGE_COMMIT = os.environ.get("NEWSFLOW_IMAGE_COMMIT", "unknown")
LOAD_RETRY_S = float(os.environ.get("NEWSFLOW_LOAD_RETRY_S", "15"))

# --- metrics ------------------------------------------------------------------------
REQUESTS = Counter(
    "newsflow_http_requests_total", "Requests served", ["service", "endpoint", "status"]
)
LATENCY = Histogram(
    "newsflow_http_request_duration_seconds",
    "Request latency, end to end inside the service",
    ["service", "endpoint"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 1.0, 2.5, 5.0),
)
PREDICTIONS = Counter(
    "newsflow_predictions_total", "Predictions by category and decision", ["category", "abstain"]
)
CONFIDENCE = Histogram(
    "newsflow_prediction_confidence",
    "Top-1 calibrated probability",
    buckets=(0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0),
)
LOG_FAILURES = Counter("newsflow_request_log_failures_total", "Prediction rows not written")
MODEL_READY = Gauge("newsflow_model_ready", "1 when the model is loaded and serving")
MODEL_VERSION = Gauge(
    "newsflow_model_version",
    "The registered version number this pod serves (a promotion is a step in this series)",
    ["model_alias", "image_commit"],
)
MODEL_INFO = Gauge(
    "newsflow_model_info",
    "The registered version this pod serves",
    ["model_name", "model_alias", "model_version", "run_id", "image_commit"],
)


@dataclass
class Loaded:
    model: Any
    version: str
    run_id: str
    tags: dict[str, str]
    loaded_at: float


class State:
    def __init__(self) -> None:
        self.loaded: Loaded | None = None
        self.reason = "loading"
        self.request_log = RequestLog()


state = State()


def _load_once() -> Loaded:
    import mlflow
    from mlflow.models import get_model_info
    from mlflow.tracking import MlflowClient

    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    client = MlflowClient()
    # Resolve the alias once and load *that version*, so the version reported on every
    # response is the one actually in memory even if the alias moves meanwhile.
    version = client.get_model_version_by_alias(MODEL_NAME, MODEL_ALIAS)
    uri = f"models:/{MODEL_NAME}/{version.version}"
    info = get_model_info(uri)
    assert_matches_signature([c.name for c in info.signature.inputs.inputs])
    model = mlflow.sklearn.load_model(uri)
    unknown = set(model.classes_) - set(serving_categories())
    if unknown:
        raise RuntimeError(f"the model predicts categories outside the taxonomy: {unknown}")
    # Warm-up: the first predict_proba pays for lazy initialisation; a user should not.
    model.predict_proba(to_frame(Article(headline="warm up", dek="warm up")))
    return Loaded(model, str(version.version), version.run_id, dict(version.tags), time.time())


def _loader() -> None:
    while state.loaded is None:
        try:
            state.request_log.apply_schema()
            loaded = _load_once()
        except Exception as exc:  # noqa: BLE001 - every failure means "not ready", with a reason
            state.reason = f"{type(exc).__name__}: {exc}"[:500]
            log.warning("model not loaded (%s); retrying in %.0fs", state.reason, LOAD_RETRY_S)
            time.sleep(LOAD_RETRY_S)
            continue
        state.loaded = loaded
        state.reason = "ready"
        MODEL_READY.set(1)
        MODEL_VERSION.labels(MODEL_ALIAS, IMAGE_COMMIT).set(float(loaded.version))
        MODEL_INFO.labels(MODEL_NAME, MODEL_ALIAS, loaded.version, loaded.run_id, IMAGE_COMMIT).set(
            1
        )
        log.info("serving %s v%s (@%s)", MODEL_NAME, loaded.version, MODEL_ALIAS)


@asynccontextmanager
async def _lifespan(_: FastAPI):
    MODEL_READY.set(0)
    threading.Thread(target=_loader, name="model-loader", daemon=True).start()
    yield


app = FastAPI(title="newsflow ML service", version=IMAGE_COMMIT, lifespan=_lifespan)


@app.middleware("http")
async def _measure(request: Request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    endpoint = request.url.path
    if endpoint not in {"/healthz", "/readyz", "/metrics"}:
        LATENCY.labels("ml", endpoint).observe(time.perf_counter() - started)
        REQUESTS.labels("ml", endpoint, str(response.status_code)).inc()
    return response


def _model_block() -> dict[str, Any]:
    loaded = state.loaded
    return {
        "name": MODEL_NAME,
        "alias": MODEL_ALIAS,
        "version": loaded.version if loaded else None,
        "run_id": loaded.run_id if loaded else None,
        "data_version": loaded.tags.get("data_version") if loaded else None,
        "git_commit": loaded.tags.get("git_commit") if loaded else None,
    }


@app.get("/healthz")
def healthz() -> dict[str, str]:
    """Liveness: the process answers. Never depends on the registry."""
    return {"status": "alive"}


@app.get("/readyz")
def readyz() -> JSONResponse:
    """Readiness: the model is in memory and matches the request schema."""
    ready = state.loaded is not None
    body = {"ready": ready, "reason": state.reason, "model": _model_block()}
    return JSONResponse(body, status_code=200 if ready else 503)


@app.get("/version")
def version() -> dict[str, Any]:
    return {"image_commit": IMAGE_COMMIT, "tau": TAU, "model": _model_block()}


@app.post("/predict")
def predict(article: Article) -> dict[str, Any]:
    loaded = state.loaded
    if loaded is None:
        raise HTTPException(status_code=503, detail=f"model not ready: {state.reason}")
    started = time.perf_counter()
    frame = to_frame(article)
    proba = loaded.model.predict_proba(frame)[0]
    order = proba.argsort()[::-1]
    classes = loaded.model.classes_
    category, confidence = str(classes[order[0]]), float(proba[order[0]])
    abstain = confidence < TAU
    latency_ms = (time.perf_counter() - started) * 1000
    request_id = uuid.uuid4()

    PREDICTIONS.labels(category, str(abstain).lower()).inc()
    CONFIDENCE.observe(confidence)
    row = frame.iloc[0]
    try:
        state.request_log.write(
            {
                "request_id": str(request_id),
                "model_name": MODEL_NAME,
                "model_version": loaded.version,
                "model_alias": MODEL_ALIAS,
                "image_commit": IMAGE_COMMIT,
                "article_id": article.article_id,
                "model_text": row["model_text"],
                "text_len_words": int(row["text_len_words"]),
                "has_dek": bool(row["has_dek"]),
                "publish_dow": int(row["publish_dow"]),
                "publish_month": int(row["publish_month"]),
                "author_seen_count": int(row["author_seen_count"]),
                "author_desk_prior": [float(row[c]) for c in PRIOR_COLUMNS],
                "predicted_category": category,
                "confidence": confidence,
                "probabilities": [float(p) for p in proba],
                "abstain": abstain,
                "tau": TAU,
                "latency_ms": latency_ms,
            }
        )
    except Exception:  # noqa: BLE001 - the article still gets its category
        LOG_FAILURES.inc()
        log.exception("request log write failed")

    return {
        "request_id": str(request_id),
        "category": category,
        "confidence": round(confidence, 4),
        "abstain": abstain,
        "tau": TAU,
        "top3": [
            {"category": str(classes[i]), "probability": round(float(proba[i]), 4)}
            for i in order[:3]
        ],
        "model": _model_block(),
        "image_commit": IMAGE_COMMIT,
    }


class Label(BaseModel):
    request_id: uuid.UUID
    label_category: str


@app.post("/label")
def label(body: Label) -> dict[str, Any]:
    """The editor's category for a served article (F3). Feeds the quality metrics."""
    if body.label_category not in serving_categories():
        raise HTTPException(status_code=422, detail="not a serving category")
    if not state.request_log.label(body.request_id, body.label_category):
        raise HTTPException(status_code=404, detail="no such request_id")
    return {"request_id": str(body.request_id), "labelled": True}


@app.get("/metrics")
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
