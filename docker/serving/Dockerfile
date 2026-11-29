# syntax=docker/dockerfile:1.7
#
# newsflow — the Lab 4 images, one file, three targets, built from the repository root:
#
#   ml       the ML service      (Lab 2 model behind /predict, loaded from the registry by alias)
#   llm      the LLM service     (Lab 3 assist behind /ask and /retrieve; the LLM stays outside)
#   monitor  the drift CronJob, the alert webhook and the retrain Job it starts
#
# `make images` builds all three into Minikube's Docker with the tag = the commit:
#
#   docker build --target ml --build-arg GIT_COMMIT=$(git rev-parse --short=12 HEAD) \
#       -t newsflow-ml:<commit> -f docker/serving/Dockerfile .
#
# Dependencies come from uv.lock, so an image has exactly the versions the laptop was
# tested with. Nothing model-shaped is in any image: the ML service downloads its model
# from the registry at start-up, the LLM service calls a server outside the cluster.

ARG PYTHON_IMAGE=python:3.12-slim-bookworm

FROM ghcr.io/astral-sh/uv:0.13.5 AS uv

# --- the locked core dependencies, shared by every target --------------------------
FROM ${PYTHON_IMAGE} AS base
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    MLFLOW_DISABLE_AGENT_HINT=1 \
    NEWSFLOW_PROJECT_ROOT=/app
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin newsflow

# --- ML service ---------------------------------------------------------------------
FROM base AS ml
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project --extra serve
COPY src ./src
COPY conf ./conf
COPY sql ./sql
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra serve --no-editable
ARG GIT_COMMIT=unknown
ENV NEWSFLOW_IMAGE_COMMIT=${GIT_COMMIT}
LABEL org.opencontainers.image.revision=${GIT_COMMIT} org.opencontainers.image.title=newsflow-ml
USER 10001
EXPOSE 8080
CMD ["uvicorn", "newsflow.serving.ml_service:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1", "--no-access-log"]

# --- LLM service --------------------------------------------------------------------
FROM base AS llm
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project --extra serve --extra llm
# The embedding model is baked in at build time (~65 MB of ONNX), so a pod starts
# without reaching Hugging Face and the model it embeds with is fixed by the image.
ENV FASTEMBED_CACHE_PATH=/opt/fastembed
COPY conf/llm.yaml ./conf/llm.yaml
RUN python -c "import yaml; from fastembed import TextEmbedding; \
name = yaml.safe_load(open('conf/llm.yaml'))['retrieval']['embedding_model']; \
TextEmbedding(model_name=name, cache_dir='/opt/fastembed'); print('cached', name)" \
 && chmod -R a+rX /opt/fastembed
COPY src ./src
COPY conf ./conf
COPY sql ./sql
COPY prompts ./prompts
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra serve --extra llm --no-editable
ARG GIT_COMMIT=unknown
ENV NEWSFLOW_IMAGE_COMMIT=${GIT_COMMIT}
LABEL org.opencontainers.image.revision=${GIT_COMMIT} org.opencontainers.image.title=newsflow-llm
USER 10001
EXPOSE 8080
CMD ["uvicorn", "newsflow.serving.llm_service:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1", "--no-access-log"]

# --- monitoring: drift job, alert webhook, retrain job ----------------------------------
FROM base AS monitor
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project --extra serve --extra monitor
COPY src ./src
COPY conf ./conf
COPY sql ./sql
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra serve --extra monitor --no-editable
ARG GIT_COMMIT=unknown
ENV NEWSFLOW_IMAGE_COMMIT=${GIT_COMMIT}
LABEL org.opencontainers.image.revision=${GIT_COMMIT} org.opencontainers.image.title=newsflow-monitor
USER 10001
CMD ["python", "-m", "newsflow.monitoring.drift"]
