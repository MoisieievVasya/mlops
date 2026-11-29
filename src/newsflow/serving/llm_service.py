"""The LLM service: the Lab 3 assist behind /ask, its retriever behind /retrieve.

    uvicorn newsflow.serving.llm_service:app --port 8080

A thin container. The model is not in it: generation goes over HTTP to the vLLM server
on the host GPU (or to an API), exactly as the Lab 3 evaluation called it, through the
same `newsflow.llm.assist.Assist`. Every setting — model name, prompt files, top-k,
the embedding model — comes from the same `conf/llm.yaml`, mounted from a ConfigMap.
The one thing that differs inside the cluster is the address of the server, and that
is a declared override (`NEWSFLOW_LLM_OVERRIDES`), applied the way the Lab 3 sweep
applies its overrides, so the effective configuration is still the file plus a
visible diff.

Ready means all three of: the retrieval index in the warehouse was built under this
configuration (the Lab 3 rule), the embedding model is in memory, and the LLM server
lists the configured model. Without the last one /ask cannot answer, so the pod takes
no traffic — the agent of Lab 5 sees a clean 503 rather than a timeout.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.request
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from pydantic import BaseModel, Field

from newsflow.llm import settings

log = logging.getLogger("newsflow.llm_service")

IMAGE_COMMIT = os.environ.get("NEWSFLOW_IMAGE_COMMIT", "unknown")
OVERRIDES = [o for o in os.environ.get("NEWSFLOW_LLM_OVERRIDES", "").split(";") if o.strip()]
LOAD_RETRY_S = float(os.environ.get("NEWSFLOW_LOAD_RETRY_S", "15"))
UPSTREAM_CHECK_S = 10.0

REQUESTS = Counter(
    "newsflow_http_requests_total", "Requests served", ["service", "endpoint", "status"]
)
LATENCY = Histogram(
    "newsflow_http_request_duration_seconds",
    "Request latency, end to end inside the service",
    ["service", "endpoint"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 10.0),
)
TOKENS = Counter("newsflow_llm_tokens_total", "Tokens reported by the LLM server", ["direction"])
UPSTREAM_ERRORS = Counter("newsflow_llm_upstream_errors_total", "Failed calls to the LLM server")
READY = Gauge("newsflow_llm_ready", "1 when index, embedder and LLM server are all usable")


class State:
    def __init__(self) -> None:
        self.cfg: dict[str, Any] | None = None
        self.assist: Any = None
        self.reason = "loading"
        self.upstream_ok = False
        self.upstream_checked = 0.0
        self.lock = threading.Lock()


state = State()


def _upstream_lists_model(cfg: dict[str, Any]) -> tuple[bool, str]:
    base = cfg["llm"]["base_url"].rstrip("/")
    try:
        with urllib.request.urlopen(f"{base}/models", timeout=3) as reply:  # noqa: S310 - config URL
            served = [m.get("id") for m in json.load(reply).get("data", [])]
    except OSError as exc:
        return False, f"LLM server {base} unreachable: {exc}"
    if cfg["llm"]["model"] not in served:
        return False, f"LLM server serves {served}, not {cfg['llm']['model']}"
    return True, "ready"


def _upstream_ready() -> bool:
    """Checked at most every 10 s, so a probe never waits on the LLM server twice."""
    if state.cfg is None:
        return False
    now = time.monotonic()
    if now - state.upstream_checked > UPSTREAM_CHECK_S:
        ok, reason = _upstream_lists_model(state.cfg)
        state.upstream_ok, state.upstream_checked = ok, now
        if state.assist is not None:
            state.reason = reason
    return state.upstream_ok


def _loader() -> None:
    from newsflow.llm import index
    from newsflow.llm.assist import Assist

    while state.assist is None:
        try:
            cfg = settings.load(OVERRIDES)
            assist = Assist(cfg, "rag")  # refuses an index built under another config
            index.embed_query(cfg, "warm up")  # the ONNX model, from the image's cache
        except Exception as exc:  # noqa: BLE001 - "not ready", with the reason
            state.reason = f"{type(exc).__name__}: {exc}"[:500]
            log.warning("not ready (%s); retrying in %.0fs", state.reason, LOAD_RETRY_S)
            time.sleep(LOAD_RETRY_S)
            continue
        state.cfg, state.assist = cfg, assist
        state.upstream_checked = 0.0
        log.info("retriever ready: index %s", assist.retriever.meta["index_version"])


@asynccontextmanager
async def _lifespan(_: FastAPI):
    READY.set(0)
    threading.Thread(target=_loader, name="assist-loader", daemon=True).start()
    yield


app = FastAPI(title="newsflow LLM service", version=IMAGE_COMMIT, lifespan=_lifespan)


@app.middleware("http")
async def _measure(request: Request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    endpoint = request.url.path
    if endpoint not in {"/healthz", "/readyz", "/metrics"}:
        LATENCY.labels("llm", endpoint).observe(time.perf_counter() - started)
        REQUESTS.labels("llm", endpoint, str(response.status_code)).inc()
    return response


def _info() -> dict[str, Any]:
    cfg, assist = state.cfg, state.assist
    if cfg is None or assist is None:
        return {"image_commit": IMAGE_COMMIT, "overrides": OVERRIDES}
    return {
        "image_commit": IMAGE_COMMIT,
        "model": cfg["llm"]["model"],
        "base_url": cfg["llm"]["base_url"],
        "overrides": OVERRIDES,
        "prompt_sha256": assist.prompt.sha256,
        "index_version": assist.retriever.meta["index_version"],
        "rag_config_version": settings.rag_config_version(cfg),
        "top_k": cfg["retrieval"]["top_k"],
    }


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "alive"}


@app.get("/readyz")
def readyz() -> JSONResponse:
    ready = state.assist is not None and _upstream_ready()
    READY.set(1 if ready else 0)
    return JSONResponse(
        {"ready": ready, "reason": state.reason, **_info()}, status_code=200 if ready else 503
    )


@app.get("/version")
def version() -> dict[str, Any]:
    return _info()


class AskBody(BaseModel):
    headline: str = Field(min_length=1, max_length=1000)
    dek: str | None = Field(default=None, max_length=4000)


@app.post("/ask")
def ask(body: AskBody) -> dict[str, Any]:
    """A category suggestion with a reason an editor can check (design 5.1)."""
    if state.assist is None:
        raise HTTPException(status_code=503, detail=f"not ready: {state.reason}")
    try:
        suggestion = state.assist.suggest(body.headline, body.dek)
    except Exception as exc:  # noqa: BLE001 - an upstream failure is a 502, not a crash
        UPSTREAM_ERRORS.inc()
        state.upstream_checked = 0.0
        raise HTTPException(status_code=502, detail=f"LLM server: {type(exc).__name__}") from exc
    completion = suggestion.completion
    TOKENS.labels("in").inc(completion.prompt_tokens)
    TOKENS.labels("out").inc(completion.completion_tokens)
    return {
        "category": suggestion.category,
        "valid": suggestion.valid,
        "reason": suggestion.reason,
        "cited": suggestion.cited,
        "tokens_in": completion.prompt_tokens,
        "tokens_out": completion.completion_tokens,
        "llm_latency_ms": round(completion.latency_s * 1000, 1),
        **_info(),
    }


class RetrieveBody(BaseModel):
    query: str = Field(min_length=1, max_length=2000)


@app.post("/retrieve")
def retrieve(body: RetrieveBody) -> dict[str, Any]:
    """The Lab 3 retriever on its own: top-k guide chunks and the nearest precedents."""
    if state.assist is None:
        raise HTTPException(status_code=503, detail=f"not ready: {state.reason}")
    guide, precedents = state.assist.retriever.search(body.query)

    def rows(hits: list) -> list[dict[str, Any]]:
        return [
            {
                "chunk_id": h.chunk_id,
                "doc_id": h.doc_id,
                "category": h.category,
                "text": h.text,
                "score": round(float(h.score), 4),
            }
            for h in hits
        ]

    return {"guide": rows(guide), "precedents": rows(precedents), **_info()}


@app.get("/metrics")
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
