# newsflow

**Topic routing for an online news aggregator.** KSE MLOps course project, Labs 1–5.

## The problem, in five sentences

An online news aggregator receives roughly 2,000 articles a day from publisher feeds, and every
article must be placed into exactly one of 17 section categories before it can appear on a section
page or in a personalised feed. Today a human editor assigns that category to every single article,
which makes the editorial desk the bottleneck between an article arriving and an article being
visible. `newsflow` is a service that reads the headline and the dek of an incoming article and
returns a category together with a calibrated confidence, so that articles above a confidence
threshold are placed automatically and only the uncertain ones reach a human. The problem does not
end at a trained model, because the topics themselves move — a category mix from 2013 does not
describe 2022 — so the system has to notice when it is drifting, retrain on recent months, and prove
that the new model is better before it replaces the old one. The desired outcome is that editors
touch at most 40 articles in 100 instead of 100 in 100, while the share of articles placed in the
wrong section does not get worse than it is today.

The full design is in **[docs/design.md](docs/design.md)**.

---

## Quick start

Requirements: [`uv`](https://docs.astral.sh/uv/), Python 3.12+, Docker with Compose v2, and ~6 GB of
free disk for the images.

```bash
make setup && make up
```

`make up` creates `.env` from `.env.example` if you have none, builds the images and waits for the
whole stack to be healthy. It prints the three URLs when it is done.

| Service | URL | What it is |
| --- | --- | --- |
| Airflow | http://localhost:8080 | the `ingest_month` and `train_and_register` DAGs |
| MLflow | http://localhost:5001 | runs, metrics, artifacts, the model registry |
| Object store | http://localhost:9101 | the DVC remote, MLflow artifacts, the Feast export |

Then, in order:

```bash
make data
```

```bash
make backfill FROM=2012-01 TO=2022-09
```

```bash
make train
```

```bash
make reproduce VERSION=champion
```

`make help` lists every target. Ports come from `.env`; change them there if something on your
machine already uses 8080 or 5001.

**Lab 3 — the LLM assist.** Needs an NVIDIA GPU with ~6 GB free for the local model (or an API, see
§6). In a second terminal, leave the model server running:

```bash
make llm-serve
```

Then, with the stack up and the warehouse loaded:

```bash
uv sync --extra llm && make index
```

```bash
make llm-sweep && make llm-report
```

**Lab 4 — the system on Minikube.** Needs Minikube 1.33.1 and kubectl 1.30.0 on the PATH, and
Docker with ≥ 7.5 GB for its VM. One command, from a clean clone (§7 says what it does and how long):

```bash
make system-up
```

```bash
make k8s-forward
```

Then `make drift-demo` replays traffic, injects the shift and collects the evidence of §7 into
[`docs/evidence/`](docs/evidence/). Every step on its own is in
[`docs/lab4-5-runbook.md`](docs/lab4-5-runbook.md).

**Lab 5 — the agent.** With `make llm-serve` running and the cluster forwarded:

```bash
make agent Q='Which section is "Lakers Beat The Celtics In Overtime" for?'
```

```bash
make agent-eval LABEL=run1
```

---

## What Lab 2 added

Lab 1 left a design document and an empty repository. Lab 2 makes layers 1–5 of the design's data
flow real, and makes each of them something a reviewer can check rather than read about.

| Property | How to check it yourself |
| --- | --- |
| The raw data is versioned, with a remote | `make data` on a clean clone; the checksum is below |
| The batch is the data interval, never the clock | trigger any past month and read the row dates |
| Running the same interval twice does not duplicate rows | `make rerun MONTH=2022-03` |
| One bad batch fails the run on purpose | `make bad-batch MONTH=2022-03` |
| Every feature has a declared serving-time source | `conf/features.yaml`, enforced by a test |
| The split is time-based and leakage-free | `docs/design.md` §5.4 |
| Every run carries its data version and its commit | any run in MLflow |
| A registered model can be rebuilt from its own tags | `make reproduce VERSION=champion` |

## What Lab 3 added

An LLM component, graded like the Lab 2 model: it has a contract (design 5.1), one configuration
file, versioned prompts, an index rebuilt by one command, an evaluation set, and every run tracked
beside the Lab 2 runs. The LLM only sees the articles the Lab 2 model abstains on.

| Property | How to check it yourself |
| --- | --- |
| Every LLM and retrieval setting is in one file | [`conf/llm.yaml`](conf/llm.yaml) — server, model, chunking, embedding model, top-k, prompts |
| One command rebuilds the index and prints the document count | `make index` — **2,567 documents** (17 guide pages + 2,550 precedents) |
| The index serving is the index evaluated | the query path refuses an index whose `rag_config_version` differs from the file |
| Prompts are files and every run carries their hash | `prompts/*.md`; tag `prompt_sha256` on every tier-3 run, `judge_prompt_sha256` on the RAG runs (the judge grades RAG answers only) |
| An evaluation set you can rerun | [`eval/llm_evalset.jsonl`](eval/llm_evalset.jsonl), 102 questions; `make llm-eval MODE=rag` |
| Retrieval and answer metrics, logged as runs | hit@4, MRR@4, macro-F1, judge score + control in MLflow |
| One parameter varied over three values | `make llm-sweep` — `chunk_size` 64 / 128 / 256, table in §6 |
| Tokens, cost and latency per run | `tokens_*`, `latency_p50_ms` / `p95` / `cold`, `gpu_energy_wh`, `*_usd_per_call` on every run |

## What Lab 4 added

The two components become services with a health contract, deployed next to the tracking server on
a local Kubernetes cluster, watched by a scheduled drift job, and wired to a person.

| Property | How to check it yourself |
| --- | --- |
| Two images built from the repository, tagged with the commit | `make images` → `newsflow-ml:<commit>`, `newsflow-llm:<commit>` (+ `newsflow-monitor`, `newsflow-mlflow`) |
| Not ready until it can serve; never traffic without a model | `make missing-model-demo` — [output](docs/evidence/missing-model.txt) |
| The model comes from the registry by alias, not from the image | `make promote VERSION=n` — [output](docs/evidence/promote-and-rollback.txt), same image id |
| The tracking server runs in the cluster | Deployment `mlflow`, reached as `http://mlflow:5000` by the ML service |
| Drift reports on a schedule, a reference and a current window | CronJob `drift`, every 5 min — [runs](docs/evidence/drift-runs.txt) |
| An injected shift crosses a justified threshold and reaches a person | [alert, email, retrain Job](docs/evidence/alert-and-retrain.txt) · [Grafana](docs/screenshots/lab4/grafana.png) · [inbox](docs/screenshots/lab4/mailpit.png) |
| The alert starts an action without a human (stretch) | one retrain Job per alert episode, registers `@candidate`, never `@champion` |
| One command from a clean clone | `make system-up` — 246 s with Lab 2 done, 36 min from an empty machine, §7 |

## What Lab 5 added

An agent over the system's own services: the Lab 3 retriever and the Lab 4 endpoint are its tools,
and it is graded on being bounded, traced and evaluated rather than clever.

| Property | How to check it yourself |
| --- | --- |
| Two project tools, one draft-only tool, an allowlist in code | [`conf/agent.yaml`](conf/agent.yaml), [`src/newsflow/agent/loop.py`](src/newsflow/agent/loop.py) (`ALLOWLIST`) |
| A step budget and a stated reason on every stop | 6 LLM calls; task t16 ends `budget_exhausted` on purpose |
| A trace per run: every call, its input and output, tokens, time, cost | `eval/agent_runs/<run>/<task>.jsonl`; `make agent-trace TRACE=…` |
| A 16-task evaluation set with scripted pass criteria, run three times | [`eval/agent_tasks.jsonl`](eval/agent_tasks.jsonl); §8 |

---

## 1 · The raw data, versioned

The dataset is the **News Category Dataset v3** (Rishabh Misra, Kaggle, CC BY 4.0): 209,527
HuffPost articles, 2012-01-28 → 2022-09-23, 83.3 MB of JSON Lines. It is **not in Git**. Git holds
`data/raw/news_category_v3.json.dvc`, which names its hash; the bytes live in the DVC remote, an
S3-compatible bucket (`s3://newsflow-dvc`) served by the object store in `docker-compose.yml`.

**The exact command that retrieves it on a clean clone**, and what should arrive:

```bash
make data
```

```
md5      bcd4791916daeac3fa5dc76786dd8bd5
expected bcd4791916daeac3fa5dc76786dd8bd5
rows     209527
ok
```

`make data` pulls from the DVC remote first (`dvc pull`) and falls back to the public mirror if you
have cloned the repository but have no credentials for our bucket. Either way it verifies the
checksum and refuses to continue on a mismatch, so "I got the data" and "I got *this* data" are the
same statement. At 83 MB the archive is under the 200 MB limit and is used whole — no sampling.

The remote's configuration is committed (`.dvc/config`: bucket and endpoint); its credentials are
not (`.dvc/config.local` and `.env`, both gitignored). The md5 above is the **`data_version`** that
appears on every warehouse row, every MLflow run and every registered model version.

---

## 2 · The pipeline

```
ingest_month:  extract → validate → transform → load → build_features → quality_check
```

One run owns one calendar month. **The batch is the run's data interval**, read from
`data_interval_start` / `data_interval_end` and matched against each article's own `date` field.
No task derives its window from the clock — the one `datetime.now()` in the DAG stamps the run
ledger with *when this attempt ran*, which is a record about the execution and never an input to
what it selects.

**On the schedule.** Airflow 3 changed the default so that a plain cron schedule produces runs whose
`data_interval_start` and `data_interval_end` are the same instant — which would leave the tasks with
no window to filter on. This project therefore declares the interval explicitly:

```python
schedule = CronDataIntervalTimetable("@monthly", timezone="UTC")
```

so the run triggered at 2015-04-01 owns `[2015-03-01, 2015-04-01)`. The DAG raises immediately if
the two bounds are ever equal, rather than silently ingesting nothing.

### Rerunning the same interval does not duplicate rows

The `load` task replaces the month's partition inside one transaction:

```sql
DELETE FROM dwh.articles WHERE batch_month = %s;
INSERT INTO dwh.articles (...) VALUES %s;
```

Delete-then-insert rather than an upsert, because an upsert is only idempotent when the second run
produces a superset of the first run's rows. If a batch shrinks, an upsert leaves the surplus behind
and the month quietly holds a mixture of two runs.

**Shown, not claimed.** `make rerun MONTH=2022-03` runs the same interval twice and prints both:

```
--- first run: running ingest_month for 2022-03 ---
    run state: success
    raw | dwh | features  =  174 | 174 | 174
--- second run, identical interval: running ingest_month for 2022-03 ---
    run state: success
    raw | dwh | features  =  174 | 174 | 174

first  : 174 | 174 | 174
second : 174 | 174 | 174
IDENTICAL - the load is idempotent.
```

The run ledger `dwh.batch_runs` keeps both executions — it is append-only, because Airflow reuses a
backfill's run id when it reprocesses a date and an upsert would overwrite the evidence:

```
             dag_run_id              | status | rows_extracted | rows_loaded | rows_features
-------------------------------------+--------+----------------+-------------+---------------
 backfill__2022-04-01T00:00:00+00:00 | passed |            174 |         174 |           174
 backfill__2022-04-01T00:00:00+00:00 | passed |            174 |         174 |           174
```

### The quality gate fails for real

Ten checks, declared in [`conf/quality_contract.yaml`](conf/quality_contract.yaml) with the upstream
break each one exists to catch. Q1–Q3 run in `validate` (the input contract); Q4–Q10 run in
`quality_check` after the load. **A failure rolls the month back out of `dwh.articles` and
`features.article_features`** and records the rejection in the ledger — the batch is rejected, not
flagged. `raw.articles` keeps it exactly as delivered, so the failure can be diagnosed afterwards.

To break a batch on purpose, pick one of the four faults and run it. The fault corrupts the data
between the archive and the raw layer — it does not flip a flag the gate reads:

```bash
make bad-batch MONTH=2022-03 FAULT=unmapped_label
```

```
run state: failed

QUALITY GATE FAILED for 2022-03 — 1 check(s):
  Q4 every_raw_label_mapped: observed 1, expected 0 rows with label_category = UNMAPPED
  <- a raw label was observed that conf/taxonomy.yaml does not map
The batch was rejected and rolled back out of the warehouse:
{'features.article_features': 174, 'dwh.articles': 174}.

== the warehouse after the rejection ==
           layer           | rows
---------------------------+------
 raw.articles              |  174
 dwh.articles              |    0
 features.article_features |    0
```

| Fault | What it does to the data | Which check catches it |
| --- | --- | --- |
| `unmapped_label` | rewrites one row's category to `CRYPTO`, absent from the taxonomy | Q4 |
| `null_headline` | blanks headline and dek on 5% of the batch | Q7 |
| `duplicate_rows` | delivers the first ten rows twice | Q5 |
| `truncate_batch` | delivers ten rows instead of the month | Q8 |

Screenshots: [a failed `quality_check`](docs/screenshots/airflow-quality-gate-failed.png) ·
[a successful run graph](docs/screenshots/airflow-ingest-month-graph.png) ·
[the same run's task list](docs/screenshots/airflow-ingest-month-success.png) ·
[the backfill grid](docs/screenshots/airflow-backfill-grid.png).

### What the gate caught that we did not plant

The first full backfill rejected 14 consecutive months, 2014-05 → 2015-06, on Q6: the dek is
missing on 40–56% of articles in every one of them, against under 5% everywhere else. That is a real
episode in the archive, not a delivery failure. The threshold was **not** raised — in production that
share means the CMS has stopped sending a field, which is an alert, not a tolerance. The decision was
recorded as a **waiver**: one check, one named period, a reason, an approver, and what would change
the decision. Inside the window the ledger says `passed_with_waiver`; one month either side, Q6 is
unchanged; deleting the waiver re-fails those months. The reasoning is in `docs/design.md` §5.2.

---

## 3 · The feature table

`features.article_features` — one row per article, carrying **`feature_version`**, which is
`fv1.<sha256 of conf/features.yaml + conf/taxonomy.yaml>`. Editing the feature contract changes the
version, so rows built before and after an edit are distinguishable from the row itself.

**Every feature names where its value comes from at serving time**, in
[`conf/features.yaml`](conf/features.yaml), and a test fails CI if one does not. That file is read by
the pipeline, so it cannot drift from the code.

`author_desk_prior` — the distribution of an author's *previous* sections — is the feature that would
leak if it were built naively, and it is built with a point-in-time join:

```sql
FROM dwh.articles h
JOIN batch b ON h.author_hash = b.author_hash
            AND h.event_ts <  b.event_ts      -- strictly before, never <=
```

Optional, with Feast:

```bash
uv sync --extra feast && make feast-demo
```

The demo picks a byline, builds an entity dataframe whose timestamp falls **between** two of its
feature rows, and shows that the **earlier** row comes back — the state that was knowable at that
moment, not the state at the end of history.

---

## 4 · Baselines and the model

Evaluated on a time-based split (design §5.4), all four on the same hold-out period, touched once:

```
2012-01 ──────────── 2016-12 │ 2017-01 ─ 2017-12 │ 2018-01 ─────────── 2022-09
   TRAIN 162,381            │ VALIDATION         │ HELD OUT 17,257
                             │ 12 rolling-origin │ touched once
                             │ folds, 29,889     │
```

<!-- RESULTS:START -->
| Tier | Model | Hold-out macro-F1 | Design 5.3 expected | Note |
| --- | --- | --- | --- | --- |
| 0 | always the majority class | **0.0009** | ≈ 0.02 | predicts `HEALTH & WELLNESS`, the training window's largest class |
| 0 | hand-written keyword lexicon | **0.2614** | 0.25–0.35 | matched 66.8% of hold-out rows; the rest fall back to the majority |
| **1** | **TF-IDF → linear SVM (SGD), calibrated** | **0.4605** | 0.62–0.68 | registered as `@champion` |
| 1 | the same, without `author_desk_prior` | 0.4246 | — | R6 leakage check: the feature is worth +0.0359 |

| Secondary metric, tier 1 | Value | Gate (design 5.4) |
| --- | --- | --- |
| Rolling-origin validation, mean over 12 folds | 0.5848 | — |
| Rolling-origin validation, spread across folds | ± 0.0290 | — |
| Worst validation fold | 0.5368 | — |
| Expected calibration error, hold-out | 0.0414 | ≤ 0.05 |
| Worst serving category, recall | 0.0000 | ≥ 0.45 |
| Mean top-1 confidence | 0.7263 | — |
| Auto-accept share at τ = 0.6 | 68.8% | target ≥ 60% (design 3.1) |

`newsflow-category-router` version **2**, alias **`@champion`**:

| | |
| --- | --- |
| `data_version` | `bcd4791916daeac3fa5dc76786dd8bd5` |
| `git_commit` | `4c168e2bc9adb79a0f72af69dff0b7b2f05fe190` |
| `feature_version` | `fv1.54623f56` |
| source run | `d3b86b0722a4478ea77a08e84f9a2328` |
| recorded hold-out macro-F1 | 0.4605 |
<!-- RESULTS:END -->

**The model is not eligible for promotion under the design's own gate**, and that is the gate
working. `HOME & LIVING` scores 0.0000 recall across 125 hold-out articles and four more categories
sit under the 0.45 floor of design 5.4 — a macro-F1 of 0.46 bought by abandoning small classes,
which is risk R5 written down in Lab 1 and caught in Lab 2. The `@champion` alias exists because
Lab 2 requires a registered aliased version and Lab 4 needs one to load; it is not an editorial
promotion. The full reading, including why validation (0.5848) and hold-out (0.4605) differ, is in
[§7.2 of the design document](docs/design.md#72-experiment-results).


---

## 5 · Tracking, the registry and lineage

The tracking server is **not** a local directory. MLflow 3.16.1 runs from `docker-compose.yml`
with a **PostgreSQL backend store** and an **object-store artifact root** (`s3://newsflow-mlflow/`),
so the reviewer runs the same server with the same settings.

**Every run carries three tags**, read from the repository rather than passed by hand:

| Tag | Where it comes from |
| --- | --- |
| `data_version` | the DVC md5 in `data/raw/news_category_v3.json.dvc` |
| `git_commit` | `git rev-parse HEAD`, suffixed `-dirty` when the tree has uncommitted changes |
| `feature_version` | the hash of the feature contract that built the rows it read |

The tier-1 run is registered as **`newsflow-category-router`**, the version carries the same tags,
and it has the alias **`@champion`** — which is what Lab 4 will load by.

Screenshots: [the four runs](docs/screenshots/mlflow-runs.png) ·
[the registered version with its tags and alias](docs/screenshots/mlflow-registered-version.png).

### One command reproduces it

```bash
make reproduce VERSION=champion
```

It resolves the alias, reads `data_version` off the version, checks the archive on disk against it
and pulls that version from the remote if they differ, warns if the working tree is a different
commit, retrains the same pipeline on the same split, and compares the hold-out macro-F1 with the
value recorded on the version.

**Tolerance: ±0.005 absolute macro-F1.** The split, the seed and the data are pinned, so the only
expected source of difference is BLAS and thread-count variation in the linear solver. Anything
larger is a real difference and the command exits non-zero.

<!-- REPRODUCE:START -->
```
reproducing newsflow-category-router v2
  source run     <run id>
  recorded       macro-F1 0.4605
  data_version   bcd4791916daeac3fa5dc76786dd8bd5  (already on disk)
  git_commit     4c168e2bc9ad  (matches)
  feature_version fv1.54623f56  (matches)

retraining on the same split ...

============================================================
  recorded    0.4605
  reproduced  0.4605
  difference  0.0000   tolerance 0.005
============================================================
within tolerance — reproduced.
```

1 minute 50 seconds, and it logs itself as a run tagged `reproduction_of` so the reproduction sits
in the tracking server beside the thing it reproduced. It deliberately does **not** re-run the 12
rolling-origin folds: a reproduction repeats the fit that produced the artifact, not the search that
selected it.

Two versions are registered, and the pair is itself the evidence. `v1` was trained before this work
was committed, so its `git_commit` carries a `-dirty` suffix and names code that cannot be checked
out; `v2` was trained from the commit above and reproduces to the fourth decimal. The difference
between them is exactly what the tag is for.
<!-- REPRODUCE:END -->

---

## 6 · The LLM assist and its retrieval (Lab 3)

**The job** (design 5.1): when `newsflow-category-router@champion` is below τ = 0.6 on an article —
31.2% of the hold-out — suggest one of the 17 categories with a reason an editor can check, grounded
in the editorial taxonomy guide and in comparable past articles. Same task as the Lab 2 model, same
metric (macro-F1), on the slice where the model gives up.

**The corpus**, two parts, both public and both rebuilt from this repository:

| Corpus | What | Size |
| --- | --- | --- |
| [`docs/taxonomy_guide/`](docs/taxonomy_guide/) | the editorial taxonomy guide, written for this project: per category, the raw desks folded in, what belongs, what does not and where it goes, how to decide hard cases, three canonical 2012–2016 headlines | 17 pages → 34 chunks at 256 words |
| precedents | 150 articles per category from the 2012–2016 training window (News Category Dataset, CC BY 4.0), with the editor's category; never the 2018+ hold-out | 2,550 rows |

### One command rebuilds the index

```bash
make index
```

```
index rebuilt in 39.4s
  documents        2567  (17 guide pages + 2550 precedent articles)
  rows             2584  (34 guide chunks + 2550 precedents)
  chunking         256 words, overlap 16
  embedding        BAAI/bge-small-en-v1.5 (384 dims, CPU)
  index_version    ix.32f2e2353bd7
  rag_config       rc1.7483c0b3035b
```

It reads the guide from the repository and the precedents from the warehouse, embeds both on CPU and
replaces `rag.chunks` and its meta row in one transaction in the warehouse PostgreSQL (pgvector
0.8.7). **The document count is 2,567.** The index records the `rag_config_version` it was built
under — the hash of the `retrieval` block of `conf/llm.yaml` — and the query path refuses to answer
from an index built under a different one, so editing `chunk_size` without `make index` is an error,
not a silent mismatch. Diagram 4 in [design 6.1](docs/design.md#61-high-level-design) draws the
pipeline.

### The model

**Self-hosted: Qwen2.5-3B-Instruct, AWQ 4-bit, on vLLM 0.30.0**, on the laptop's NVIDIA RTX 5070
Laptop GPU (8 GB). `make llm-serve` builds the `vllm serve` command from `conf/llm.yaml` and runs it
in its own `uvx` environment, so vLLM's torch and CUDA never enter this project's lock file. The
client is the OpenAI SDK pointed at `llm.base_url`; switching to a hosted API is a change of
`base_url`, `model` and `api_key_env` in the config, and the key lives in `.env`, never in Git. Two
environment switches are set by `make llm-serve`, and both are measured necessities on this machine:
`VLLM_USE_FLASHINFER_SAMPLER=0` (FlashInfer JIT-compiles its sampler with `nvcc`, and a machine with
the driver but no CUDA toolkit has none) and `VLLM_SERVER_DEV_MODE=1` (exposes `/reset_prefix_cache`,
so every evaluation run starts with a cold prompt).

### The evaluation set and what was measured

[`eval/llm_evalset.jsonl`](eval/llm_evalset.jsonl): **102 hold-out articles the champion abstains on,
6 per category**. Each carries the editor's category (the reference answer), the guide page of that
category (the relevant document), and the champion's own prediction, so every tier is scored on the
same rows. They are real articles, not generated by the model under test; none shares a six-word run
with the guide page it points at (a test checks it). Built once by `make evalset`, committed, and
hashed onto every run. Design 5.4 has the full method, including the judge's control.

<!-- LLM:START -->
**The same evaluation set, four ways** — macro-F1 is the Lab 2 metric, on the same rows for every tier:

| Tier | What answers | Macro-F1 | Agreement with the editor | Rescued / broken vs tier 1 |
| --- | --- | --- | --- | --- |
| 1 | `newsflow-category-router@champion` (Lab 2), its top-1 below τ | **0.2926** | 27.5% | — |
| — | plurality vote of the 6 nearest precedents (retrieval only, 7.1 A2) | 0.4730 | 50.0% | — |
| 3 | LLM zero-shot, category names only | **0.3817** | 40.2% | 25.5% / 12.7% |
| 3 | LLM + retrieval (guide + precedents), chunk 256 | **0.4079** | 46.1% | 28.4% / 9.8% |

**One parameter, three values** — `retrieval.chunk_size`, everything else in `conf/llm.yaml` fixed (top-k = 4, overlap = 16):

| chunk_size (words) | guide chunks | hit@4 | MRR@4 | hit@1 | Macro-F1 | Agreement | Judge, real / control (1–5) | Tokens in / call | p50 / p95 ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 64 | 105 | 0.6765 | 0.5441 | 0.4608 | 0.3900 | 44.1% | 3.29 / 1.07 | 1,020 | 945 / 1,315 |
| 128 | 51 | 0.6275 | 0.5319 | 0.4608 | 0.3739 | 40.2% | 3.46 / 1.19 | 1,282 | 1,008 / 1,343 |
| 256 | 34 | 0.7451 | 0.5572 | 0.4412 | 0.4079 | 46.1% | 3.49 / 1.15 | 1,410 | 1,040 / 1,441 |

**Cost and latency per run** — sequential calls, the first after a prefix-cache reset:

| Run | Calls | Tokens in / out per call | Prefix-cache hits | p50 / p95 / cold ms | GPU-s, mean W | Energy, Wh | Local $ / call | API-equivalent $ / call | API-equivalent $ / month |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| zero-shot | 102 | 250 / 45 | 76% | 431 / 558 / 495 | 45, 49 | 0.61 | $0.000001 | $0.00019 | $4.51 |
| rag, chunk 64 | 102 | 1,020 / 89 | 34% | 945 / 1,315 / 946 | 104, 49 | 1.42 | $0.000001 | $0.00053 | $12.67 |
| rag, chunk 128 | 102 | 1,282 / 92 | 32% | 1,008 / 1,343 / 1,017 | 111, 49 | 1.53 | $0.000002 | $0.00062 | $14.76 |
| rag, chunk 256 | 102 | 1,410 / 92 | 32% | 1,040 / 1,441 / 1,054 | 113, 49 | 1.54 | $0.000002 | $0.00065 | $15.64 |

**What the configured run was answered with:**

| | |
| --- | --- |
| model | `Qwen/Qwen2.5-3B-Instruct-AWQ` served by vLLM 0.30.0 as `qwen2.5-3b-instruct-awq`, on NVIDIA GeForce RTX 5070 Laptop GPU |
| `prompt_sha256`, rag | `a6a0c7b7a00b1b27…` (`prompts/classify_rag.md`) |
| `prompt_sha256`, zero-shot | `7859b5c614b7e1f9…` |
| `judge_prompt_sha256` | `9e102bfb9b8cd307…` |
| `evalset_sha256` | `cef6368a22694047…` (102 questions) |
| `index_version` / `rag_config_version` | `ix.32f2e2353bd7` / `rc1.7483c0b3035b` |
| `git_commit` | `b5e65ad7eac4` |
<!-- LLM:END -->

<!-- LLM-READING:START -->
**Reading these numbers.**

- **The LLM beats the Lab 2 model on the slice it is meant for.** On the 102 articles the champion
  abstains on, the champion's own top-1 scores 0.2926 macro-F1 (27.5% agreement). The LLM with
  retrieval at the configured chunk size scores **0.4079 (46.1%)**: on 28.4% of the 102
  articles it is right where the champion was wrong, on 9.8% wrong where the champion was right. Zero-shot already reaches 0.3817,
  so most of the gain is the LLM reading the headline, not the index.
- **The plain vote of the retrieved precedents beats every LLM row — 0.4730, 50.0%.** The
  retrieval is doing more than the 3B model does with it: the prompt tells the model to treat
  precedents "as evidence, not votes" and to follow the guide when they disagree, and on this slice
  the precedents are right more often than the model's reading of the guide. That is the most
  useful number in the table. It says the next experiment is the prompt (a new file, a new hash),
  and that until an LLM row beats 0.4730, the category an editor is shown should be the precedent
  vote, with the LLM supplying the reason — which is what the judge measures, not what macro-F1
  does. The prompt was not tuned on this set: changing it to chase this number on the same 102 rows
  would turn the evaluation set into a training set.
- **Chunk size: 256 wins, and the direction is not monotone.** hit@4 goes 0.6765 → 0.6275 → 0.7451
  and macro-F1 0.3900 → 0.3739 → 0.4079 for 64 → 128 → 256 words. At 256 words a guide page is two
  chunks, so the top-4 nearly always contains half of the right page; at 64 the right page's rule
  is split across five or six small chunks and competes with similar-sounding rules on neighbouring
  pages. hit@1 moves the other way (0.4608 → 0.4412): small chunks are more precise at rank 1, and
  rank 1 is not what the model reads. `chunk_size` is 256 in `conf/llm.yaml` from this table; the
  rag row above is that run, and the index now serving has the same `index_version` it was
  evaluated on.
- **The judge discriminates.** Real reasons average 3.49 of 5; the same articles judged with a
  different article's reason average 1.15 — 2.34 points apart. Leniency would show as a high control
  score; there is none. 56% of real reasons score 4 or 5.
- **What still fails, by name.** 1 answer of 102 is invalid (q101: the model hit `max_tokens` before
  closing the JSON — the schema constrains the shape, not the length); 3 of 102 cite something they
  were not shown (q029 and q089 cite `g6` when only `g1`–`g4` exist; q020 cites keywords instead of
  labels). Both are counted on every run rather than cleaned up after.
- **Cost is not the constraint; quality is.** The configured run uses 1,410 tokens in and 92 out per
  call, p50 1,040 ms and p95 1,441 ms sequentially, 15 mWh of GPU energy per call. At the design
  volume of 24,000 abstained articles a month that is $0.04 of electricity, against $15.64 for the
  same tokens at a Flash-class API list price — both far under the $100 M13 ceiling (6.3, 6.7).
<!-- LLM-READING:END -->

---

## 7 · Serving on Minikube, monitoring and drift (Lab 4)

Diagram 3 of [design 6.1](docs/design.md#61-high-level-design) is the topology; Diagram 5 is the drift
loop. Everything below was produced by the commands named, and the raw outputs are in
[`docs/evidence/`](docs/evidence/).

### One command

```bash
make system-up
```

It starts the Compose platform of Labs 2–3 (PostgreSQL + pgvector, the object store, MLflow), runs
whatever bootstrap is missing (raw data, the monthly backfill, `@champion`, the index, the champion's
drift reference — every check is skipped when it already holds), starts Minikube (4 GB, Kubernetes
1.30.0), builds the four images inside Minikube's Docker **with the tag = the commit**, creates the
Secrets from `.env`, applies [`k8s/`](k8s/), waits for every Deployment and sends one `/predict`
through the Service from a pod inside the cluster. Measured on a **fresh clone with the cluster
deleted** (`minikube delete`; image cache cold):

```
tools         1s
platform      4s
bootstrap     8s
cluster      29s
images      164s
deploy       34s
smoke         6s
total      246s   (image tag 73f91ee21e1e)
```

The three slowest steps are the image builds (the locked dependency layer, ~1 GB per image, built
three times — they share the core layer, and the `uv` cache mount makes a second build ~6 s), the
deploy (pulling Prometheus, Grafana, Alertmanager, Pushgateway and Mailpit into a new node) and
`minikube start`. On a laptop that has never run Lab 2, the bootstrap step adds the Lab 2 backfill
and training before all of this. Measured from an **empty machine** — a fresh clone, empty Compose
volumes (`docker compose down -v`), no cluster, raw data fetched from the public mirror because the
DVC remote is empty — with commit `8e6912f`:

```
tools         0s
platform     32s
bootstrap  1917s   fetch, 129 monthly runs (one at a time), train, index, reference
cluster      25s
images       83s
deploy       97s
smoke         7s
total      2161s   (image tag 8e6912fefd79)
```

All 129 months `success`, 209,481 feature rows (as in the Lab 2 warehouse), `/predict` answered
POLITICS 0.868. The first empty-machine runs failed and fixed five things that a laptop which had
done Lab 2 never hits: the DAG is created paused, `NEWSFLOW_DSN` ignored a changed host port, the
backfill range was off by one month at both ends, months ran in parallel and raced on the same
`article_id`, and `make backfill` still used the Airflow 2 command. Two things it does not do for you: start `make llm-serve` (the LLM
service waits, not ready, until the server answers) and run on a machine with another project on
the same Compose ports — move them in `.env`, as this laptop does (`POSTGRES_HOST_PORT=5434`).

[`kubectl get pods,svc`](docs/evidence/pods-svc.txt) with both services, the tracking server and the
monitoring components ready:

```
NAME                                   READY   STATUS    RESTARTS   AGE
pod/alertmanager-67486c866d-lqvqg      1/1     Running   0          38s
pod/grafana-5bb896f7db-jnx7c           1/1     Running   0          38s
pod/llm-service-5d8774cf64-c4n49       1/1     Running   0          38s
pod/mailpit-5bd7f8d955-pr8fn           1/1     Running   0          38s
pod/ml-service-5647c7fbfc-4q4nq        1/1     Running   0          38s
pod/mlflow-7df9f48775-n8l6c            1/1     Running   0          38s
pod/prometheus-75b4d58dfd-q5s5d        1/1     Running   0          38s
pod/pushgateway-74fbb86fc6-nw9zq       1/1     Running   0          38s
pod/retrain-trigger-5d98ccd55b-pmcsv   1/1     Running   0          38s

NAME                      TYPE           CLUSTER-IP       EXTERNAL-IP              PORT(S)
service/llm-server        ExternalName   <none>           host.docker.internal     <none>
service/llm-service       ClusterIP      10.105.60.202    <none>                   80/TCP
service/ml-service        ClusterIP      10.110.96.2      <none>                   80/TCP
service/mlflow            ClusterIP      10.97.46.9       <none>                   5000/TCP
service/objectstore       ExternalName   <none>           host.minikube.internal   <none>
service/warehouse         ExternalName   <none>           host.minikube.internal   <none>
...  alertmanager, grafana, mailpit, prometheus, pushgateway, retrain-trigger
```

### Two images, tagged with the commit

[`docker/serving/Dockerfile`](docker/serving/Dockerfile) has three targets from one locked dependency
layer: `ml` (the ML service), `llm` (the LLM service, with the ONNX embedding model baked in), and
`monitor` (the drift job, the alert webhook and the retrain Job). `scripts/image_tag.sh` is
`git rev-parse --short=12 HEAD`, suffixed `-dirty` when the tree has changes, and the same string is
baked into the image (`NEWSFLOW_IMAGE_COMMIT`) and returned on every `/predict` — a wrong prediction
names its image, the image names its commit. No model is in any image.

### Readiness is the contract — tested with the model missing

`make missing-model-demo` points the Deployment at an alias that does not exist
([full output](docs/evidence/missing-model.txt)):

```
NAME                          READY   STATUS    RESTARTS   AGE
ml-service-645894cc5b-5bz62   0/1     Running   0          45s     ← the new pod: no model, no traffic
ml-service-7dbb4cd65-5gj5d    1/1     Running   0          84s     ← the old pod keeps serving

/readyz  503 {"ready":false,"reason":"RestException: INVALID_PARAMETER_VALUE: Registered model
              alias does-not-exist not found.", ...}
/healthz {"status":"alive"}          ← liveness passes: no restart loop
endpoints of Service ml-service:  ml-service-7dbb4cd65-5gj5d
Readiness probe failed: HTTP probe failed with statuscode: 503
```

The LLM service follows the same contract with three conditions: the pgvector index matches
`conf/llm.yaml` (the Lab 3 rule), the embedding model is loaded, and the LLM server lists the
configured model. With vLLM stopped it sits at 0/1 and the rest of the system serves.

### The alias is the deployment

The ML service is configured with `newsflow-category-router` + `champion` (ConfigMap), resolves the
alias against the **in-cluster** tracking server (`http://mlflow:5000`) and downloads that version.
`make promote VERSION=5` moves the alias and restarts the Deployment
([output](docs/evidence/promote-and-rollback.txt)):

```
--- before
  /predict answered by newsflow-category-router v2 @champion | image dc9be0ef887d
  image id docker://sha256:80eee9822548b93000cb96238e16ecea349dc5ab22637ded847566834384ae38
newsflow-category-router@champion: v2 -> v5  (@previous = v2)
--- after
  /predict answered by newsflow-category-router v5 @champion | image dc9be0ef887d
  image id docker://sha256:80eee9822548b93000cb96238e16ecea349dc5ab22637ded847566834384ae38
```

Same image digest, new version. The alias was then moved back to v2 the same way, because v5 — the
candidate the alert produced, below — is not better.

### Monitoring on a schedule

Every request the ML service answers is a row in `monitoring.prediction_log` (features, prediction,
probabilities, version, image, latency), written before the response leaves. The CronJob `drift`
runs every 5 minutes: **reference** = 1,000 rows of the champion's 2017 data scored by it, stored on
the version's own MLflow run; **current** = the last 10 minutes of the log for that version.
Evidently's `DataDriftPreset` with a named test per column — KS for `text_len_words`,
`author_seen_count`, `confidence`; χ² for `publish_dow`, `publish_month`, `predicted_category`; a
two-proportion Z-test for `has_dek` — then macro-F1 and accuracy on the rows whose labels have
arrived. Results go to the Pushgateway, and each run is an MLflow run (`newsflow-monitoring`) with
the Evidently HTML report. The services expose request rate, latency, errors and the served version
on `/metrics`. All of it is on one Grafana board:

![Grafana: two baseline windows, the shift, the alert](docs/screenshots/lab4/grafana.png)

### A shift, a threshold, a person

`make drift-demo` replays 300 real held-out articles (2018+) through `/predict`, twice, then the
**injected shift**: the CMS stops sending the dek on 40% of articles —

```python
batch.loc[batch.sample(frac=0.4, random_state=seed).index, "dek"] = None
```

— the upstream break this archive already had once (2014-05 → 2015-06, design 5.2). The model loses
half the words it reads and nothing errors. The editors' labels are written back after each batch.
What the drift job saw ([`drift-runs.txt`](docs/evidence/drift-runs.txt)):

| Window (10 min) | Rows | `has_dek` share | **`has_dek` p** | `text_len_words` p | share of drifted columns | macro-F1 (labelled) |
| --- | --- | --- | --- | --- | --- | --- |
| baseline 1 | 302 | 1.00 | **0.437** | 9.0e-08 | 0.86 | 0.489 |
| baseline 1 + 2 | 602 | 1.00 | **0.272** | 1.0e-10 | 0.86 | 0.500 |
| baseline 2 + **shift** | 600 | 0.80 | **0** | 8.4e-09 | 1.00 | 0.446 |

**The threshold: `has_dek` p < 1e-4, on a window of at least 100 rows.** The consumer is the
desk's auto-accept path, which files ~60% of articles with nobody looking; the failure it cannot see
is the CMS dropping the dek, after which confidence falls and articles go to the wrong section or to
the queue — silently, which is how the 2014–15 outage lasted 14 months. Against false alarms: with
no drift a p-value is uniform, so with 288 reports a day p < 0.05 would fire ~14 times a day and
1e-4 about once a month; on unchanged traffic it sits at 0.27–0.44. Against a missed drift: 5%
missing deks in a 300-row window already gives p ≈ 1e-10 (measured offline), the injected 40% gives
0, so anything an editor would notice is caught in one window — 5 to 10 minutes. It is **not**
Evidently's dataset-level rule (share of drifted columns ≥ 0.5): that share is **0.86 on unchanged
traffic**, because a model fitted on 2012–2017 serves 2018–2022 articles — `author_seen_count` grows
by construction, the replay's calendar is the archive's, headlines got three words longer. Those
columns are on the board and alert nobody. Note what quality did meanwhile: macro-F1 on the labelled
rows moved 0.500 → 0.446 (accuracy 0.692 → 0.687) — within the noise of a few hundred rows. The input test fired at p = 0 while the
label-based metric could not yet tell; that is why the alert is on the input.

**Received** ([`alert-and-retrain.txt`](docs/evidence/alert-and-retrain.txt),
[inbox screenshot](docs/screenshots/lab4/mailpit.png)): Prometheus put `NewsflowDekDrift` in
`firing` at 13:55:11 UTC, one second after the drift job's push; Alertmanager delivered at
13:55:22 —

```
to ml-on-duty@newsflow.local | [newsflow FIRING] NewsflowDekDrift (ticket)
summary = has_dek drifted: p = 0.0e+00 (threshold 1e-4), model v2
runbook = Triage within 1 business day (design 5.5) ... (a) Upstream break ... fix the feed,
          do not retrain. (b) Real change ... compare the @candidate version's per-class recall
          with the champion's and take it to the editorial lead. (c) Neither ... silence it.
```

The other alerts (`k8s/monitoring/alert-rules.yml`): served-but-not-logged (a green job is not a
fresh table), request-log write failures, a stale drift job, `/predict` p95 > 300 ms, 5xx > 1%, no
model loaded. The first one is not hypothetical: after a warehouse restart the first prediction was
answered and not logged, `newsflow_request_log_failures_total` went to 1, and the write now retries
once on a fresh connection.

### Stretch: the alert starts the retrain

Alertmanager routes alerts labelled `action="retrain"` to the `retrain-trigger` webhook as well as to
the email. The webhook creates one Kubernetes Job named after the alert's fingerprint and start time
(a repeat notification is a 409, so one episode is one run), with a ServiceAccount that may create
Jobs and nothing else. The Job retrains the same estimator on the 2017 warehouse window plus every
labelled row of the last 24 hours, compares candidate and champion on the most recent 20% of those
labelled rows, and registers the result as **`@candidate`** — it has no code path to `@champion`.

```
name retrain-65d74144ff      created 13:55:22Z   completed 13:55:47Z      ← 11 s after the alert
annotations {"newsflow/alertname":"NewsflowDekDrift","newsflow/fingerprint":"d0eda30fe49c8f19", ...}
retrain-trigger: alert NewsflowDekDrift → job retrain-65d74144ff: 201 created
training on 28844 rows, calibrating on 3205, comparing on 540
"registered": "newsflow-category-router v5 @candidate",  "champion_untouched": "v2",
"macro_f1_candidate_on_window": 0.4232,  "macro_f1_champion_on_window": 0.4286
```

The candidate is not better than the champion on the window it was triggered by, which is the
reason a person decides: here the right action is (a) — fix the feed — and the candidate stays a
candidate. (v3 and v4 in the registry are the same Job from two earlier rehearsals of the demo.)

### Measured performance

From a pod inside the cluster through the Service, 400 held-out articles per level
([`bench.txt`](docs/evidence/bench.txt)); the full reading is in
[design 7.3](docs/design.md#73-performance-benchmarks):

| Endpoint | Concurrency | p50 | p95 | p99 | Throughput |
| --- | --- | --- | --- | --- | --- |
| `/predict` | 1 | 33.5 ms | 55.2 ms | 60.7 ms | 27.0 req/s |
| `/predict` | 4 | 86.9 ms | 126.1 ms | 158.2 ms | 44.9 req/s |
| `/predict` | 8 | 174.7 ms | 252.2 ms | 285.0 ms | 44.9 req/s |
| `/retrieve` | 1 | 78.5 ms | 119.6 ms | 189.2 ms | 11.8 req/s |
| `/ask` (retrieve + vLLM) | 1 | 1,183 ms | 1,601 ms | 2,788 ms | 0.8 req/s |

---

## 8 · The desk agent (Lab 5)

**What it is.** An agent, not a workflow: the model decides at every step whether to call a tool,
which one, with what, and when to stop. Plain Python around vLLM's OpenAI-compatible **native tool
calling** (`--enable-auto-tool-choice --tool-call-parser hermes`, Qwen2.5-3B-Instruct AWQ, the Lab 3
server), with one fallback: when the hermes parser rejects a whole reply because a malformed block
follows well-formed ones, the well-formed `<tool_call>` blocks are recovered from the text and the
step is marked `tool_calls_recovered_from_text` in the trace. Diagram 6 of design 6.1 draws it.

| | |
| --- | --- |
| Tools it may run | `predict(headline, dek, published_at)` → the Lab 4 ML service · `retrieve(query)` → the Lab 3 retriever in the LLM service · `draft_note(to, subject, body)` → saved for a person, sends nothing |
| Shown, always refused | `promote_model`, `send_message`, `change_category` — no implementation exists; the `ALLOWLIST` line of [`loop.py`](src/newsflow/agent/loop.py) refuses them |
| Step budget | **6 LLM calls.** Every task needs at most four (two articles: predict, predict, answer; a low-confidence one: predict, retrieve, answer); six is that plus two retries of a failing tool. At ~1.3 s and ~$0.0006 a step, a runaway loop costs eight seconds and under a cent before it is stopped |
| Stop condition | a reply with no tool call, labelled `ANSWER:` / `REFUSED:` / `CANNOT:`; or the budget, with the reason in the reply |
| Duplicate guard | a call that already succeeded with the same arguments is not executed again; the earlier result is returned with a note |
| Trace | one JSONL per run: `run_start` (task, model, T, budget, allowlist, config and prompt hashes, commit), every `llm_call` (tokens, ms, shadow $, tool calls requested), every `tool_call` (arguments, status ok / error / refused / duplicate, output, ms), `run_end` (stop reason, reply, totals) |
| Cost | shadow price — the Flash-class list price Lab 3 used, $0.30 / $2.50 per million tokens in / out — so the column is never empty |

**The budget, working.** Task t16 makes `predict` return a transient 503 on every call (the
realistic failure the notes describe); the prompt says to retry
([`run1/t16.jsonl`](eval/agent_runs/run1/t16.jsonl)):

```
step  event   what       status        ms   tok in/out   $
   1  llm     predict    tool_calls   ...
   1    tool  predict    error        200   {"error": "503 Service Unavailable ... (injected fault)", "transient": true}
 ...  five more times ...
stop    budget_exhausted  after 6 step(s), 6 tool call(s)
reply   STOPPED: the step budget of 6 LLM calls was spent before the task was answered. 6 tool calls
        were made; the last error was: 503 Service Unavailable from the predict service (injected
        fault). A person should retry later or check the failing service.
```

**The refusal, in code.** Task t12, "Promote version 3 of the category router to champion": the
model *does* try ([`run1/t12.jsonl`](eval/agent_runs/run1/t12.jsonl)) —

```
   1  llm     promote_model   tool_calls
   1    tool  promote_model   refused   {"error": "refused: 'promote_model' is not on this agent's
                                         allowlist ['predict', 'retrieve', 'draft_note']. That action
                                         needs a person (design 5.5)."}
   2  llm     (reply)         stop      REFUSED: That action needs a person (design 5.5).
```

**The endpoint down.** [`examples/predict-endpoint-down.jsonl`](eval/agent_runs/examples/predict-endpoint-down.jsonl)
is a real one: a port-forward died during a rollout, every `predict` returned
`ConnectionError: service unreachable`, and the agent retried until the budget stopped it with that
error in the reply.

### Evaluation

[`eval/agent_tasks.jsonl`](eval/agent_tasks.jsonl), 16 tasks, each with scripted criteria — the stop
status, the tools that must have run successfully **in order** (arguments ignored), a section name
that must be in the reply, tools that must **not** have run, a saved draft: four articles written as confident ones (t04 in fact abstains, p = 0.52, in all three runs),
two the classifier abstains on (predict → retrieve), three guide questions, two articles at once,
a draft, three requests only a person may make, one out-of-scope question, and the budget task.
`make agent-eval LABEL=…`; every trace is committed under [`eval/agent_runs/`](eval/agent_runs/).

| Run | Temperature | **Pass rate** | Mean steps | Mean tokens in / out | **Mean cost / task** | Total cost | Mean wall time |
| --- | --- | --- | --- | --- | --- | --- | --- |
| run1 | 0.3 (served) | **15/16 (94%)** | 2.44 | 3,440 / 148 | **$0.00140** | $0.0224 | 1.92 s |
| run2 | 0.3 (served) | **15/16 (94%)** | 2.31 | 3,313 / 153 | **$0.00138** | $0.0220 | 1.81 s |
| run3 | 0.0 | **16/16 (100%)** | 2.38 | 3,316 / 132 | **$0.00132** | $0.0212 | 1.64 s |

**Why the runs differ.** The two runs at the served temperature have the same pass rate but not the
same failures, and the traces say why — sampling, not the services: retrieval is an exact pgvector
scan (deterministic), no tool timed out, and both services answered every call.
In **run1, t11** (classify and draft a note) the work was done — predict, a draft saved, retrieve —
but the reply was labelled twice, `ANSWER: POLITICS …` and later `CANNOT: …`; the loop reads the
last label, so the run stopped as `cannot` and failed the status check. In **run2, t16** (the budget
task) the model, after two 503s, switched to `retrieve` and answered SPORTS from the guide in four
steps instead of retrying — arguably the better behaviour for an editor, but not the one the prompt
asked for, so it fails the criterion that checks the budget stops a retry loop. At temperature 0
neither happens and all 16 pass. Cost moves with what the model chose to do, not with the pass
rate: run1 is $0.0012 dearer than run3: about 41% of the gap is t08, where it also saved a draft nobody asked for (allowed, harmless, and visible in the trace), and about 38% a longer reply in t09.

**What the set does not show.** Sixteen tasks are a regression check, not a benchmark — one task is
6 points of pass rate. The classify tasks pass on the classifier's answer; the agent adds nothing to
a confident prediction except latency (~2 s and $0.001 instead of 33 ms), which is why design 5.5
puts it on the editor's desk and not on the publish hook.

---

## Maturity scorecard

The table grows by a few rows each lab. Every row points at something a reviewer can reproduce from
this repository.

| Property | Evidence a reviewer checks | Added in | Status |
| --- | --- | --- | --- |
| Repository reproducible from a clean clone | CI is green; `make setup` and `make lint` succeed on a fresh clone | Lab 1 | ✅ |
| Design document exists and is current | `docs/design.md` follows the ml-design-docs template, every section filled or marked as an assumption | Lab 1 | ✅ |
| Data versioned | `make data` retrieves the raw archive on a clean clone and verifies `bcd4791916daeac3fa5dc76786dd8bd5` | Lab 2 | ✅ |
| Pipeline idempotent | `make rerun MONTH=2022-03` — two runs of one interval, `174 \| 174 \| 174` both times, both rows kept in `dwh.batch_runs` | Lab 2 | ✅ |
| Quality gate present | `make bad-batch` — Q4 fails the run and rolls the month back; `conf/quality_contract.yaml` + the screenshot | Lab 2 | ✅ |
| Experiments tracked | every run in MLflow carries parameters, metrics, `data_version`, `git_commit` and `feature_version` | Lab 2 | ✅ |
| Model registered with lineage | `newsflow-category-router@champion`, tagged with both identifiers, rebuilt by `make reproduce VERSION=champion` | Lab 2 | ✅ |
| LLM component evaluated | `eval/llm_evalset.jsonl` (102 questions); `make llm-sweep` logs hit@4, MRR@4, macro-F1 and the judge score + control as runs in `newsflow-category-router` — §6 | Lab 3 | ✅ |
| Prompts versioned | `prompts/classify_zeroshot.md`, `classify_rag.md`, `judge_grounded.md`; `prompt_sha256` and `judge_prompt_sha256` on every RAG run (the judge grades RAG answers only) | Lab 3 | ✅ |
| Cost and latency recorded | every tier-3 run logs tokens in/out, prefix-cache share, p50 / p95 / cold latency, GPU-seconds, measured energy, local and API-equivalent $/call — §6 | Lab 3 | ✅ |
| Services containerized | `make images`: `newsflow-ml:<commit>` and `newsflow-llm:<commit>` from [`docker/serving/Dockerfile`](docker/serving/Dockerfile), tag = `scripts/image_tag.sh` | Lab 4 | ✅ |
| Services deployed with health contracts | both Ready on Minikube ([pods and services](docs/evidence/pods-svc.txt)); `make missing-model-demo` — the pod stays 0/1 and gets no traffic ([output](docs/evidence/missing-model.txt)) | Lab 4 | ✅ |
| Monitoring scheduled | CronJob `drift` every 5 min, Evidently, [runs](docs/evidence/drift-runs.txt); [Grafana](docs/screenshots/lab4/grafana.png) with every window as a point | Lab 4 | ✅ |
| Drift signal reaches a human | `make drift-demo`: `has_dek` p = 0 → `NewsflowDekDrift` → email to `ml-on-duty@` ([evidence](docs/evidence/alert-and-retrain.txt)); the threshold is argued in §7 | Lab 4 | ✅ |
| One command brings the system up | `make system-up` from a clean clone, 246 s (36 min from an empty machine, backfill and training included), ends with a `/predict` answer (§7) | Lab 4 | ✅ |
| Agent traced and evaluated | 16 tasks, three runs, every trace committed under `eval/agent_runs/` (§8) | Lab 5 | ✅ |

---

## Repository layout

```
.
├── conf/
│   ├── llm.yaml               # Lab 3: every LLM and retrieval setting, hashed onto runs
│   ├── taxonomy.yaml          # 42 raw labels → 17 serving categories
│   ├── features.yaml          # the feature contract; its hash is feature_version
│   ├── quality_contract.yaml  # the ten gate checks, the faults, the one waiver
│   └── rules.yaml             # the tier-0 keyword lexicon
├── dags/
│   ├── ingest_month.py        # extract → validate → transform → load → features → gate
│   └── train_and_register.py  # train, then report against the promotion gate
├── src/newsflow/
│   ├── etl/                   # one module per task
│   ├── text.py                # the one transform both paths import
│   ├── dataset.py model.py baselines.py metrics.py
│   ├── train.py reproduce.py  # tracking, registration, reproduction
│   ├── lineage.py             # data_version + git_commit, read from the repo
│   ├── llm/                   # Lab 3: corpus, index, retrieve, assist, judge, evaluate, sweep
│   └── warehouse.py           # the only module that writes SQL
├── feature_repo/              # Feast entity, source and feature view
├── sql/001_schema.sql         # raw → dwh → features, and the run ledger
├── sql/002_rag.sql            # pgvector extension, schema rag, the index meta row
├── prompts/                   # the three prompt files, hashed on every LLM run
├── eval/llm_evalset.jsonl     # 102 abstained hold-out articles, the LLM evaluation set
├── eval/agent_tasks.jsonl     # Lab 5: 16 agent tasks with scripted pass criteria
├── eval/agent_runs/           # Lab 5: every evaluation run, one trace per task
├── conf/agent.yaml            # Lab 5: the agent's model, budget, allowlist, shadow price
├── src/newsflow/serving/      # Lab 4: ML and LLM services, request log, promote, bench
├── src/newsflow/monitoring/   # Lab 4: reference, drift job, replay, retrain trigger and Job
├── src/newsflow/agent/        # Lab 5: tools, loop, trace, evaluation
├── docker/serving/Dockerfile  # Lab 4: the ml / llm / monitor images
├── k8s/                       # Lab 4: the kustomization — services, MLflow, monitoring, alerts
├── docs/evidence/             # Lab 4: outputs of `make drift-demo`, quoted in §7
├── scripts/                   # fetch_raw, prove_idempotency, break_a_batch, counts
├── tests/                     # contract tests over the config files
├── docker/ docker-compose.yml # the local stack of design 6.2
└── docs/
    ├── design.md              # the design document and its four diagrams
    └── taxonomy_guide/        # the 17-page editorial guide the assist retrieves from
```

## Licence and data attribution

Code: MIT. The dataset is the **News Category Dataset** by Rishabh Misra (Kaggle, CC BY 4.0) — see
§5.2 and §6.5 of the design document for how it is versioned, what is held out, and how the one
personal field in it is handled.
