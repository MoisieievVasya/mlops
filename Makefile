# newsflow - KSE MLOps course project
# Lab 1 needs only `setup` and `lint`; Lab 2 adds the stack, the data and the model;
# Lab 3 adds the LLM assist and the retrieval index it answers from.
# Lab 4 serves both on Minikube with monitoring; Lab 5 adds the agent.

.DEFAULT_GOAL := help
SHELL := /bin/bash

# Everything that talks to the stack reads .env, so a port change is a one-file edit.
ifneq (,$(wildcard .env))
include .env
export
endif

COMPOSE := docker compose
AIRFLOW := $(COMPOSE) exec -T airflow-scheduler airflow

.PHONY: help setup lint format hooks clean \
        up down nuke logs ps init-stack \
        data data-push data-pull \
        backfill ingest rerun bad-batch counts \
        train reproduce feast-demo report \
        llm-serve index evalset llm-eval llm-sweep llm-report \
        system-up system-down images k8s-deploy k8s-status k8s-forward k8s-unforward \
        reference replay drift-now promote missing-model-demo drift-demo bench agent agent-eval agent-trace \
        test

help: ## Show the available targets
	@grep -hE "^[a-zA-Z_-]+:.*?## .*$$" $(MAKEFILE_LIST) | awk -F":.*?## " "{printf \"  %-14s %s\\n\", \$$1, \$$2}"

# ----------------------------------------------------------------- environment ---

setup: ## Create the pinned environment from pyproject.toml + uv.lock
	uv sync --frozen

lint: ## Run the linter and the format check
	uv run ruff check .
	uv run ruff format --check .

format: ## Apply the linter fixes and the formatter
	uv run ruff check --fix .
	uv run ruff format .

hooks: ## Install the pre-commit hooks into .git/hooks
	uv run pre-commit install

test: ## Run the test suite (contract tests over the config and the transforms)
	uv run pytest -q

clean: ## Remove caches and the virtualenv
	rm -rf .venv .ruff_cache .pytest_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +

# ----------------------------------------------------------------------- stack ---

up: .env ## Start the whole local stack and wait for it to be healthy
	$(COMPOSE) up -d --wait
	@echo
	@echo "  Airflow  http://localhost:$${AIRFLOW_PORT:-8080}"
	@echo "  MLflow   http://localhost:$${MLFLOW_PORT:-5001}"
	@echo "  MinIO    http://localhost:$${MINIO_CONSOLE_PORT:-9101}  ($${MINIO_ROOT_USER})"

down: ## Stop the stack, keeping the volumes
	$(COMPOSE) down

nuke: ## Stop the stack and delete every volume (warehouse, artifacts, DVC remote)
	$(COMPOSE) down -v

ps: ## Show what is running
	$(COMPOSE) ps

logs: ## Tail the logs of every service
	$(COMPOSE) logs -f --tail=100

.env:
	cp .env.example .env
	@echo "created .env from .env.example - review the credentials before anything public"

# ------------------------------------------------------------------------ data ---

data: ## Fetch the raw archive on a clean clone (DVC remote first, source second)
	./scripts/fetch_raw.sh

data-push: ## Push the tracked raw data to the DVC remote on MinIO
	uv run dvc push

data-pull: ## Pull the tracked raw data from the DVC remote on MinIO
	uv run dvc pull

# -------------------------------------------------------------------- pipeline ---

# One month. Usage:  make ingest MONTH=2022-03
MONTH ?= 2022-03
FROM  ?= 2021-01
TO    ?= 2022-09

ingest: ## Run ingest_month for one interval: make ingest MONTH=2022-03
	$(AIRFLOW) backfill create --dag-id ingest_month --from-date $(MONTH)-01 --to-date $(MONTH)-01 \
	  --reprocess-behavior completed

backfill: ## Replay a range of months: make backfill FROM=2021-01 TO=2022-09
	$(AIRFLOW) backfill create --dag-id ingest_month --from-date $(FROM)-01 --to-date $(TO)-01 \
	  --reprocess-behavior completed --max-active-runs 1
	@echo "queued; months run one at a time, in order (features read earlier months) - watch the Airflow grid"

rerun: ## Run the SAME interval a second time and print both row counts (idempotency)
	./scripts/prove_idempotency.sh $(MONTH)

bad-batch: ## Break one batch on purpose and watch the gate reject it
	./scripts/break_a_batch.sh $(MONTH) $${FAULT:-unmapped_label}

counts: ## Row counts per layer and the run ledger
	./scripts/counts.sh $(MONTH)

# -------------------------------------------------------------------- modelling ---

train: ## Train the baselines + the model, log to MLflow, register with lineage
	uv run python -m newsflow.train

# make reproduce VERSION=1   (or VERSION=champion)
VERSION ?= champion

reproduce: ## Rebuild a registered model version from its own lineage tags
	uv run python -m newsflow.reproduce --version $(VERSION)

feast-demo: ## Point-in-time retrieval: an entity timestamp between two feature rows
	NEWSFLOW_PG_HOST=localhost NEWSFLOW_PG_PORT=$${POSTGRES_HOST_PORT:-5433} \
	  uv run --extra feast python -m newsflow.feast_demo

report: ## Regenerate the results tables in the README from the tracking server
	uv run python scripts/report_results.py --write

# ------------------------------------------------------------------ LLM (Lab 3) ---
# Everything below reads conf/llm.yaml. `uv run --extra llm` adds the embedding model
# and the OpenAI-compatible client to the environment; vLLM runs in its own.
LLM := uv run --extra llm python -m newsflow.llm

llm-serve: ## Start vLLM (OpenAI-compatible) from conf/llm.yaml; foreground, needs an NVIDIA GPU
	$(LLM).serve

index: ## Rebuild the retrieval index (guide + precedents → pgvector) and print the document count
	$(LLM).index

evalset: ## Rebuild eval/llm_evalset.jsonl from the champion's abstained hold-out slice
	$(LLM).evalset

# make llm-eval MODE=rag   (or zeroshot, or champion)
MODE ?= rag

llm-eval: ## Evaluate one mode over the evaluation set and log a run: make llm-eval MODE=rag
	$(LLM).evaluate --mode $(MODE)

llm-sweep: ## The references, then chunk_size 64/128/256 — one tracked run per value
	$(LLM).sweep

llm-report: ## Regenerate the Lab 3 tables in the README and design 7.2 from MLflow
	uv run --extra llm python scripts/report_llm.py --write

# ------------------------------------------------------------- Minikube (Lab 4) ---
# `make system-up` is the one command: data platform, bootstrap of whatever is
# missing, cluster, images tagged with the commit, deployment, smoke request.
NS    := newsflow
TAG    = $(shell ./scripts/image_tag.sh)
SERVE := uv run --extra serve --extra monitor --extra llm python

system-up: ## ONE COMMAND: platform + cluster + images + deploy + smoke /predict (Lab 4)
	./scripts/system_up.sh

system-down: ## Stop the port-forwards and Minikube (the Compose volumes are kept)
	-./scripts/k8s_forward.sh stop
	minikube stop

images: ## Build the four images inside Minikube's Docker, tagged with the commit
	eval "$$(minikube docker-env)" && export DOCKER_BUILDKIT=1 && \
	for t in ml llm monitor; do \
	  docker build --target $$t --build-arg GIT_COMMIT=$(TAG) -t newsflow-$$t:$(TAG) -f docker/serving/Dockerfile . || exit 1; \
	done && docker build -t newsflow-mlflow:$(TAG) docker/mlflow
	@echo "built with tag $(TAG)"

k8s-deploy: ## Apply Secrets + the kustomization with the current tag (no rebuild)
	./scripts/k8s_secrets.sh
	kubectl kustomize --load-restrictor LoadRestrictionsNone k8s \
	  | sed -e "s/:COMMIT\b/:$(TAG)/g" -e "s/CONFIG_SHA/$$(cat k8s/config.env conf/llm.yaml | sha256sum | cut -c1-12)/g" \
	  | kubectl apply -f -

k8s-status: ## Pods, Services, the CronJob and its Jobs in the newsflow namespace
	kubectl -n $(NS) get pods,svc,cronjob,jobs

k8s-forward: ## Port-forward the services to localhost (8081 ML, 8082 LLM, 3000 Grafana, ...)
	./scripts/k8s_forward.sh start

k8s-unforward: ## Stop the port-forwards
	./scripts/k8s_forward.sh stop

reference: ## Build the drift reference window for a version: make reference VERSION=champion
	$(SERVE) -m newsflow.monitoring.reference --version $(VERSION)

# make replay N=300                                  baseline window
# make replay N=300 SHIFT=dek_outage FRACTION=0.4    the injected shift
N        ?= 300
SHIFT    ?= none
FRACTION ?= 0.4
replay: ## Send held-out rows through /predict (needs k8s-forward): make replay SHIFT=dek_outage
	$(SERVE) -m newsflow.monitoring.replay --url http://localhost:8081 --n $(N) --shift $(SHIFT) --fraction $(FRACTION)

drift-now: ## Run the drift CronJob once, now, and print its log
	./scripts/drift_now.sh

promote: ## Move @champion to VERSION and restart the ML service, no rebuild: make promote VERSION=3
	./scripts/promote.sh $(VERSION)

missing-model-demo: ## Point the ML service at an alias that does not exist; it never gets ready
	./scripts/missing_model_demo.sh

# ------------------------------------------------------------------ agent (Lab 5) ---
# Needs `make llm-serve` (vLLM with tool calling) and `make k8s-forward` (the two tools).
# make agent Q="Which section is 'Lakers beat the Celtics' for?"   [FAULT=predict]
Q     ?= Which section does "Lakers Beat The Celtics In Overtime" belong in?
LABEL ?= run1
agent: ## Run the agent on one task and print its trace: make agent Q="..."
	$(SERVE) -m newsflow.agent.cli "$(Q)" $(if $(FAULT),--fault $(FAULT),)

agent-eval: ## The task set, one labelled run: make agent-eval LABEL=run1 [TEMPERATURE=0.0]
	$(SERVE) -m newsflow.agent.evaluate --label $(LABEL) $(if $(TEMPERATURE),--temperature $(TEMPERATURE),)

agent-trace: ## Print a trace as a table: make agent-trace TRACE=eval/agent_runs/run1/t16.jsonl
	$(SERVE) -m newsflow.agent.show $(TRACE)

bench: ## Latency/throughput of both services from inside the cluster (design 7.3)
	kubectl -n $(NS) run bench --rm -i --restart=Never --quiet --image=newsflow-monitor:$(TAG) \
	  --overrides='{"spec":{"containers":[{"name":"bench","image":"newsflow-monitor:$(TAG)","imagePullPolicy":"Never","command":["python","-m","newsflow.serving.bench"],"envFrom":[{"secretRef":{"name":"newsflow-warehouse"}}]}]}}'
	kubectl top pods -n $(NS)

drift-demo: ## The whole Lab 4 demonstration, unattended (~25 min); outputs in docs/evidence/
	./scripts/drift_demo.sh
