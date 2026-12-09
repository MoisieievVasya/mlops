# newsflow — Design Document

**Project:** topic routing for an online news aggregator
**Use case variant:** Dynamic news classification (Appendix 1, variant 1)
**Author:** V. Moisieiev · KSE MLOps
**Status:** Lab 2 — layers 1–5 of 6.1 are running code. Serving and monitoring are still design.
**Template:** [eugeneyan/ml-design-docs](https://github.com/eugeneyan/ml-design-docs). Section numbers
are stable: later labs revise sections by number and never renumber them.

**Revision log**

| Lab | What changed |
| --- | --- |
| Lab 1 | First version. Sections 1–7.4 filled; 7.2 and 7.3 are placeholders. |
| Lab 2 | **5.2** real bounds, the measured batch grain, the data version identifier in use, and the dek outage the gate found. **5.3** the features as built, with the serving source of each. **5.4** the split with real row counts. **6.1** diagram 2 redrawn with the component names that exist. **6.2** what is actually pinned and running. **6.4** the secret scanner, now a hook. **6.5** the byline hash, now code. **6.8** the gate's behaviour as implemented. **7.2** filled with measured numbers. |

Every statement that is not yet verifiable is written as **Assumption:** with the number it is
assumed to be and how it will be checked. Nothing in this document is left empty.

---

## 1 Overview

An online news aggregator ingests roughly 2,000 articles a day from publisher feeds, and each one
has to be placed into exactly one of 17 section categories before it can appear on a section page or
in a reader's personalised feed. That assignment is made by hand today, which puts the editorial
desk between an article arriving and an article being visible, and the cost of that queue grows with
volume while the quality of it does not. `newsflow` is a service that reads an article's headline and
dek at publish time and returns a category with a calibrated confidence, so that articles above a
confidence threshold are placed automatically and only the uncertain remainder reaches an editor.
Because the topic mix of the news itself moves — the categories that dominated 2013 do not describe
2022 — the system is built to detect that movement, retrain on recent months, and prove a candidate
is better before it replaces the model in production. The outcome we are buying is editorial
capacity: at most 40 editor touches per 100 published articles instead of 100, with no increase in
wrong-section placements.

*This section is the anchor of the document and is not revised in later labs.*

---

## 2 Motivation

**Why a system and not a notebook.** A notebook can produce a classifier for the 42 labels in the
archive; it cannot hold the promise this product makes, which is that *every article published today*
gets a category *within the publishing flow* and that the quality of those categories does not quietly
decay. Three properties force a system: the predictions are consumed by another service
synchronously, the ground truth arrives later and from humans, and the input distribution changes
continuously. None of those three has anywhere to live in a notebook.

**Who consumes the predictions.**

| Consumer | Kind | How often | What it does with the prediction |
| --- | --- | --- | --- |
| Feed Placement Service | machine, synchronous | once per article at publish, ~2,000/day | writes the section on the article record; the article appears on that section page and enters the personalisation index |
| Editorial review queue | human, asynchronous | the abstained slice, ~40% of articles | an editor sees the top-3 candidates and confirms or overrides |
| Newsroom analytics dashboard | human, daily | 1 read/day | daily volumes per category, accuracy on the audited sample |

**How fresh the predictions must be.** The prediction is needed *at the moment of publication* — it
gates placement. A prediction that arrives an hour later is worth almost nothing, because the article
has already been placed in the default `LATEST` bucket and a human has already been paged. This is
why the serving path is online and not batch (section 6.3).

**What happens when they are wrong.** A wrong category is not symmetric with a missing one:

- *Wrong and auto-accepted.* The article is live on the wrong section page. Readers of that section
  see irrelevant content, the personalisation index learns a wrong association for that article's
  audience, and the correction has to happen after publication, which costs more editor time than
  tagging it would have. This is the expensive failure and it is what the confidence threshold exists
  to bound.
- *Wrong and abstained.* Costs nothing beyond one editor touch — the same touch as today. This
  asymmetry is why the system is allowed to abstain and why the business metric is editor touches
  rather than raw accuracy.
- *Service unavailable.* The Feed Placement Service falls back to `LATEST` and the article goes to the
  editorial queue. The product degrades to today's behaviour instead of blocking publication
  (section 4, availability row).

---

## 3 Success metrics

Three layers, kept apart. Each has a target or a stated assumption.

### 3.1 Business / decision metric

| Metric | Baseline today | Target | Measured how |
| --- | --- | --- | --- |
| **Editor touches per 100 published articles** (primary) | 100 | **≤ 40** within one quarter after launch | count of articles that enter the editorial review queue ÷ articles published, daily |
| Wrong-section corrections raised after publication, per 100 articles | **Assumption: 3.0** — manual tagging is not perfect either; measured from CMS correction events during the first month of shadow running | ≤ 3.0 (do not get worse) | CMS `correction` events joined to the serving log |
| Median time from article arrival to placement | **Assumption: 45 min**, dominated by queue wait; confirmed from CMS timestamps in Lab 2 | ≤ 5 min for the auto-accepted slice | CMS timestamps |

The primary metric is a **satisficing-and-optimising pair**: maximise auto-accept rate *subject to*
the correction rate not exceeding 3.0 per 100. Auto-accept rate is the optimisation metric; the
correction rate is the satisficing constraint.

### 3.2 Model metric

Evaluated on the 17 serving categories (section 5.2), on a held-out time period (section 5.4).

| Metric | Target | Why this one |
| --- | --- | --- |
| **macro-F1** | **≥ 0.70** | the head class is ~17% of rows; micro-F1 would let the model abandon the small categories and still look good |
| per-class recall, every category | **≥ 0.45**, no exceptions | a section page that never receives articles is a product outage for that section, invisible to any aggregate metric |
| expected calibration error (ECE) on top-1 probability | **≤ 0.05** | the auto-accept gate *is* a threshold on this number; an uncalibrated 0.9 makes the business metric meaningless |
| auto-accept rate at the operating threshold | ≥ 0.60 | the model-side mirror of the business metric |

**Assumption:** the Lab 2 baseline (TF-IDF → calibrated linear model) reaches **macro-F1 ≈ 0.62–0.68**
on the 2022 hold-out. This is an estimate from published results on this dataset at 42 labels
(typically 0.5–0.6 macro-F1) adjusted upward for the collapse to 17 categories. It is confirmed or
corrected by the first run in Lab 2, and section 7.2 records the real number.

### 3.3 System metric

| Metric | Target |
| --- | --- |
| **Freshness** — age of the deployed model's training data | p95 ≤ 35 days; retrain scheduled monthly |
| **Latency** — single-article `POST /v1/categorize` | **p95 ≤ 300 ms**, p99 ≤ 800 ms, measured server-side |
| **Throughput** | 2,000 articles/day sustained; **10 req/s** burst absorbed without queueing |
| **Availability** of the inference API | 99.5% monthly (≈ 3.6 h/month budget), fallback defined in section 4 |
| **Pipeline success rate** | ≥ 95% of scheduled monthly ingest+train runs succeed without manual intervention |

A design that lists only §3.2 is incomplete: §3.2 can improve while §3.1 gets worse (the model gets
better on the common categories and more confident on the rare ones it is wrong about), and §3.3 can
fail while both look perfect (the batch is stale and we are scoring last month's world).

---

## 4 Requirements and constraints

What the system must do, and the numbers it must hold while doing it. The functional list is what a
caller may ask for; the non-functional list is one row per category, and every row carries a number
or an explicit assumption.

### 4.1 Functional requirements

| # | Requirement |
| --- | --- |
| F1 | **Categorise one article.** Input: `{article_id, headline, dek, byline, source_feed_id, scheduled_publish_ts}`. Caller: the CMS publish hook, synchronously. Returns: `{category, confidence, top3[], abstain, model_version, data_version, request_id}`. |
| F2 | **Abstain.** When the calibrated top-1 probability is below the operating threshold τ (initially **Assumption: τ = 0.70**, tuned in Lab 2 against the §3.1 constraint), `abstain = true` and the caller routes the article to the editorial queue. |
| F3 | **Accept ground truth.** Input: `{article_id, final_category, decided_by, decided_at}` from the Editorial Desk. Stored as the label stream; this is the only source of ground truth. |
| F4 | **Re-score a range.** After a model is promoted, re-score the trailing 7 days of articles as a batch so section pages are consistent with one model version. |
| F5 | **Ingest a period.** One command / one scheduled run ingests the next unconsumed calendar month, versions it, and fails loudly if it does not pass the quality gate. |
| F6 | **Train and register.** One command trains on a declared window, logs parameters, metrics, data version and commit to the tracking server, and registers the model with that lineage. |
| F7 | **Report quality.** Compute, on a schedule, drift and accuracy reports over the serving log and the audited sample, and emit the alerts of section 6.6. |
| F8 | **Explain for the editor** *(Lab 3)*. For an abstained article, return a short justification grounded in retrieved comparable articles and the editorial taxonomy definitions. |

### 4.2 Non-functional requirements

One row per category. Every row carries a number or an explicit assumption.

| Category | Requirement |
| --- | --- |
| **Freshness** | The serving model is trained on data no older than **35 days (p95)**. New raw data lands as one **calendar-month** partition; the daily feature view is at most **24 h** stale. The prediction itself is produced **synchronously**, so a prediction is never stale — only the model behind it can be. |
| **Latency and throughput** | **p95 ≤ 300 ms**, p99 ≤ 800 ms per article, server-side, measured at the API boundary. Sustained **2,000 articles/day**; burst **10 req/s**. Batch re-scoring of 7 days (~14,000 articles) completes in **≤ 15 min**. |
| **Availability and fallback** | **99.5%** monthly for `POST /v1/categorize`. On timeout (> 1 s) or 5xx the caller applies the documented fallback: section `LATEST` + editorial queue, logged as `fallback_used`. **Fallback budget: ≤ 2% of daily articles**; crossing it pages. The system must never block publication. |
| **Reproducibility** | Any registered model can be rebuilt from `(git commit, DVC data version, params.yaml)` by one command, and the resulting metrics must match the logged ones within **±0.005 macro-F1** (tolerance for non-deterministic thread scheduling; seeds are pinned). Environment pinned by `uv.lock`; `make setup` + `make lint` succeed on a clean clone. |
| **Adaptability** | New data: a new month is absorbed by a scheduled run, no code change. New model: promoted behind an alias, with a one-command rollback to the previous version, **rollback ≤ 10 min**. New *category*: requires a change to the versioned `taxonomy.yaml` and a retrain — **Assumption: at most 2 taxonomy changes per year**; it is a deliberate, reviewed event, not an automatic one. |
| **Observability without ground truth** | **Assumption: only ~45% of articles ever receive a confirmed label** (the abstained ~40% plus a forced 5% random audit). For the unlabelled remainder the system must compute, without labels: predicted-category distribution PSI, mean and distribution of top-1 confidence, input text drift, share of missing deks, and out-of-vocabulary rate. Every alert in section 6.6 must be reachable from this set alone. |
| **Cost and resource ceilings** | Local: must run on **16 GB RAM, 4 CPU, no GPU** (Minikube given 4 GB, per Appendix 3). Cloud design estimate: **≤ $900/month** (section 6.7). Lab 3 LLM spend ceiling: **$100/month**; a run that would exceed the month's token budget fails rather than silently billing. *Lab 3:* the core system still needs no GPU; the LLM assist alone uses one (8 GB, local vLLM) or, without it, an API by a change to `conf/llm.yaml` (7.1 A7). |

### 4.3 Scope

**In scope.** Single-label categorisation of English-language text articles from the publisher feed;
the ingest → preprocess → feature → train → register → serve → monitor → retrain loop; abstention and
the editorial feedback path; an LLM assist on the abstained slice (Lab 3); local deployment on
Minikube with named cloud equivalents (Lab 4); an agent over the system's own artifacts (Lab 5).

**Out of scope.** Multi-label / multi-section articles. Non-English articles. Article *body* text —
only headline and dek, because the dek is what exists at the moment the publish hook fires
(see 5.2). Images and video. Personalisation and ranking — we hand the section to the Feed Placement
Service and that service owns what happens next. Paywall, SEO tagging, entity extraction. Multiple
publishers — the archive is one publisher and the house-style limitation is named as a risk (6.9),
not solved.

---

## 5 Methodology

How the problem is framed, what data supports that framing, what gets built first, and how a
candidate model earns its way into production.

### 5.1 Problem statement

**Single-label multi-class text classification with an abstain option**, over 17 serving categories,
where the input is short text (headline + dek, **Assumption: ≈ 30 words median**, confirmed at first
ingest) plus light metadata, and the output is one category with a calibrated probability.

Framing it as classification rather than anything else follows from the consumer contract: the CMS
article record has exactly one `section` field, and the Feed Placement Service writes exactly one
section page. The abstain option is not a modelling detail — it is the mechanism that converts a
statistical system into a safe operational one, because it lets the business metric (editor touches)
be traded against the constraint (wrong-section corrections) by moving a single threshold.

**Rejected framing: multi-label classification.** A news article genuinely can belong to several
sections — a story about a climate bill is both `ENVIRONMENT` and `POLITICS`. Rejected anyway,
for two reasons that are independent of how attractive the framing is. First, the downstream schema
has one slot; a set of labels has nowhere to be written, so we would be optimising something no
consumer can consume. Second, the training labels are single-label — the archive records exactly one
editor-chosen category per article — so a multi-label model would be trained on labels that are
*silently incomplete*, and its recall could never be measured: an article predicted `ENVIRONMENT` +
`POLITICS` with gold label `POLITICS` is indistinguishable from a false positive. We would be unable
to tell a good multi-label model from a bad one. If the product later grows a second section slot,
this is the first thing to revisit.

#### The LLM component's job (Lab 3)

**Shape: the same task, done by an LLM — on the slice where the model gives up.** The LLM does not
replace the classifier and does not see the articles the classifier is confident about. When the
Lab 2 model's top-1 probability is below τ (0.6), the article is abstained — 31.2% of the 2018+
hold-out, 5,382 of 17,257 — and today it lands in an editor's queue with nothing attached. The LLM
component's job is to turn that abstention into a **reviewed suggestion**: one of the 17 serving
categories, a one- or two-sentence reason, and the ids of the passages the reason relies on. The
editor still decides; the assist shortens the decision (F8).

| | The contract |
| --- | --- |
| **Input** | the article's headline and dek — never the byline (6.5) |
| **Output** | `{"category": one of the 17, "reason": text, "cited": [chunk ids]}`, enforced by a JSON schema whose `category` is an enum, so an out-of-taxonomy label cannot be returned |
| **Corpus it answers from** | (a) the **editorial taxonomy guide** — 17 pages written for this project, one per serving category, public, in [`docs/taxonomy_guide/`](taxonomy_guide/); (b) **2,550 precedents** — 150 per category from the 2012–2016 training window of the News Category Dataset (public, CC BY 4.0), each with the category an editor chose. Both are in the repository or rebuilt from it; nothing is private |
| **Metric** | **macro-F1 on the evaluation set** — the Lab 2 metric, computed on the same 102 rows the Lab 2 model is scored on, so the two baselines sit side by side; plus agreement with the editor and an LLM-as-judge score for the reason (5.4) |
| **Budget** | the editor's queue, not the publish hook: p95 of a few seconds is acceptable (6.3); spend under the M13 ceiling of $100/month (4.2) |

Why this shape rather than "an auxiliary job over a corpus": the project *is* a text-classification
project, so the LLM can be asked the identical question and graded with the identical metric. That
comparison is the useful one — it says whether an LLM on the abstained slice is worth its tokens
against the model that already runs there.

### 5.2 Data

#### Source

*Measured in Lab 2; the Lab 1 assumptions are kept in the right-hand column.*

| | | Lab 1 said |
| --- | --- | --- |
| **Dataset** | News Category Dataset (v3), Rishabh Misra — HuffPost headlines and deks | — |
| **Where** | `data/raw/news_category_v3.json`, tracked by DVC, remote on the project's own object store. A clean clone retrieves it with `make data`, which pulls from the remote and falls back to the public mirror. | "mirrored at first ingest" |
| **Licence** | CC BY 4.0 — attribution in the README and in 6.5 | — |
| **Size** | **209,527 records**, one JSON object per line, **83.3 MB** | ≈ 209,500, ~90 MB |
| **Period** | **2012-01-28 → 2022-09-23**, **129 calendar months** | 2012-01 → 2022-09 |
| **Fields** | `category`, `headline`, `short_description`, `authors`, `link`, `date` — all six present on all 209,527 rows | as listed |
| **Raw labels** | **exactly 42**, collapsed to **17** serving categories (below) | 42 → 17 |
| **Data version identifier** | the DVC md5 of that file: **`bcd4791916daeac3fa5dc76786dd8bd5`**. This string is the `data_version` tag on every MLflow run, on every registered model version and on every row of `raw.articles` and `dwh.articles`. | "DVC hash" |

#### Arrival pattern and the batch plan

The archive is a frozen file, so "new data arriving" has to be manufactured honestly and the plan
stated. **The batch unit is one calendar month, keyed on the real `date` field.** As built, the
batch is the Airflow run's **data interval**, not a pointer the pipeline advances: a run owns
`[data_interval_start, data_interval_end)` and extracts the archive rows whose own `date` falls in
it. Nothing in the DAG reads the clock, which is why a 2015-03 run ingests March 2015 whether it is
triggered today, backfilled next year, or run twice. The `last_consumed_month` pointer of Lab 1 was
replaced by this: a pointer is mutable state that a rerun has to reason about, and the interval is
not.

**Measured volumes, replacing the Lab 1 assumption.** The archive holds **127 to 2,953 articles per
month**, median **2,549** — not the ≈ 1,600 assumed in Lab 1, and not uniform. Volume sits at
~2,500/month from 2012 through 2018-05 and then **collapses inside one month**: 1,411 articles in
2018-05, 143 in 2018-06, and ~160/month from there to the end. That is a property of the archive's
coverage, not of the newsroom, and it has two consequences the rest of this document had to absorb:

* it sets the Q8 row-count band of the quality gate at **50–6,000**, wide because the real spread
  is wide, and makes a 3σ band meaningless across the break;
* it moved the train/validation/hold-out cut. The Lab 1 split would have held out 1,398 articles.
  **5.4 carries the revised split and the reasoning.**

This costs us realism in exactly one respect — within-month arrival order is not preserved — and
nothing else, because the month boundaries, the volumes per month and the topic mix per month are
real. In production this source is replaced by the CMS article stream with no change to the contract
of section 6.8.

#### Labels and their arrival delay

| Slice | Share | When ground truth arrives |
| --- | --- | --- |
| Abstained articles (editor reviews before publish) | **Assumption: 40%** | **Immediately** — within the publishing flow, p50 ≈ 15 min |
| Auto-accepted, later corrected by an editor or a reader report | **Assumption: 3%** | **Delayed and biased** — p50 ≈ 2 days, and only wrong predictions generate it, so it is a precision signal only |
| Forced random audit sample | **5%, by design** | Within 1 business day; this is the only *unbiased* labelled sample |
| Auto-accepted and never looked at | **Assumption: 52%** | **Never** |

This table is the single most consequential fact in the document. It means:

1. Accuracy-style metrics on "all labelled data" are computed on a sample that over-represents hard
   articles, so they are **pessimistic and not comparable over time** as the threshold moves. The
   **5% forced audit** exists specifically so that §3.2 has an unbiased estimator; without it the
   metric moves whenever τ moves and we could not tell drift from a threshold change.
2. In the window before labels arrive, monitoring runs on label-free signals only (4.2,
   observability row; 6.6).
3. The archive's labels are all "immediate" — the editor tagged at publish — so Labs 2 and 3 see the
   optimistic case and **Lab 4 must simulate the delay** rather than inherit it. Stated here so that
   the Lab 4 monitoring design is not accidentally built on labels it would not have.

#### Serving taxonomy — 42 raw labels → 17 serving categories

The raw taxonomy is not stable and not disjoint: `WORLDPOST`, `THE WORLDPOST` and `WORLD NEWS`
coexist as the same desk renamed over time; `ARTS`, `ARTS & CULTURE` and `CULTURE & ARTS` are three
spellings; `PARENTING`/`PARENTS`, `STYLE`/`STYLE & BEAUTY`, `WELLNESS`/`HEALTHY LIVING`,
`TASTE`/`FOOD & DRINK`, `GREEN`/`ENVIRONMENT` are pairs. Training on the raw 42 would teach the model
to predict *which year it is* as much as what the article is about.

The system therefore serves a frozen list of 17, with the mapping held in a versioned `taxonomy.yaml`:

| # | Serving category | Raw labels folded in |
| --- | --- | --- |
| 1 | POLITICS | POLITICS, U.S. NEWS |
| 2 | WORLD NEWS | WORLD NEWS, THE WORLDPOST, WORLDPOST |
| 3 | BUSINESS & MONEY | BUSINESS, MONEY |
| 4 | SCIENCE & TECH | SCIENCE, TECH |
| 5 | ENVIRONMENT | GREEN, ENVIRONMENT |
| 6 | HEALTH & WELLNESS | WELLNESS, HEALTHY LIVING |
| 7 | FOOD & DRINK | FOOD & DRINK, TASTE |
| 8 | TRAVEL | TRAVEL |
| 9 | STYLE & BEAUTY | STYLE & BEAUTY, STYLE |
| 10 | HOME & LIVING | HOME & LIVING |
| 11 | FAMILY & RELATIONSHIPS | PARENTING, PARENTS, WEDDINGS, DIVORCE |
| 12 | ENTERTAINMENT | ENTERTAINMENT, COMEDY, MEDIA, WEIRD NEWS |
| 13 | ARTS & CULTURE | ARTS, ARTS & CULTURE, CULTURE & ARTS |
| 14 | SPORTS | SPORTS |
| 15 | CRIME & JUSTICE | CRIME |
| 16 | EDUCATION | EDUCATION, COLLEGE |
| 17 | SOCIETY & IDENTITY | QUEER VOICES, BLACK VOICES, LATINO VOICES, WOMEN, RELIGION, IMPACT, GOOD NEWS, FIFTY |

**The quality gate fails the batch if any observed raw label is absent from the map.** That is the
mechanism by which a silent upstream schema change (Appendix 2's question) becomes a loud failure
instead of a quietly mis-labelled month.

#### The dek outage of 2014-05 → 2015-06 — what the gate found

*Added in Lab 2. This section exists because the gate found something, which is the only reason a
gate is worth having.*

The first full backfill rejected 14 consecutive months. The failing check was Q6, the missing-dek
bound: `short_description` is absent on **40–56%** of the articles in every month from 2014-05 to
2015-06, against **under 5%** in all 115 months outside that window and 9.4% over the archive as a
whole. The episode is contiguous, it starts and ends abruptly, and it covers ~36,000 articles.

**The bound was not wrong; it was derived from the wrong number.** 25% was set in Lab 1 from the
archive-wide average, and an average over a decade in which a field's availability changed
structurally does not describe any month in it.

**What was done, and what was deliberately not done.** The threshold was *not* raised. Raising it
would trade a finding for silence everywhere and forever, and in production this share genuinely
does mean the CMS has stopped sending the field — which is M11, an alert, not a tolerance. Instead
the decision was recorded as a **waiver** in `conf/quality_contract.yaml`: one check, one named
period, a reason, an approver, and a statement of what would change the decision. Inside the window
the batch loads and the ledger records `passed_with_waiver` with the observed value; one month
either side, Q6 is unchanged. Deleting the waiver re-fails those months, which is the property that
distinguishes a recorded decision from a loosened rule.

**Why ingest them rather than drop them.** An absent dek is already a modelled state — 5.3 encodes
it as `<no_dek>` and never imputes it — so the rows are usable. Dropping 36,000 real articles,
including a US midterm cycle, would bias the training set considerably more than a missing secondary
field does. 7.2 reports what the model's per-class recall looks like across that window.

#### What exists at serving time versus training time

| Field | In the archive | At serving time | Decision |
| --- | --- | --- | --- |
| `headline` | yes | yes — CMS draft `title` | **use**, primary signal |
| `short_description` | yes, sometimes empty | yes — CMS draft `dek` | **use**; empty is a real state, encoded as an explicit `<no_dek>` token, never imputed |
| `authors` | yes, free text | yes — CMS byline | **use, but only through a point-in-time aggregate** (below) |
| `date` | yes | yes — scheduled publish timestamp | **use** derived calendar features only |
| `link` | yes | **no** | **drop.** The URL is minted by the CMS *after* the section is chosen. Training on it is leakage with a perfect offline score and nothing at serving time — the textbook training-serving skew, and the reason it is listed here rather than discovered in Lab 2. |
| `category` | yes | — | the label |
| article body | no | partially | **out of scope**: at publish-hook time the body may still be edited; headline + dek are final. |

#### Checklist justification (step 1 of the assignment)

| Checklist item | Verdict | Justification |
| --- | --- | --- |
| **A time axis** | ✅ pass | A real `date` field spanning 2012-01-28 → 2022-09-23, 129 months. The batch is the Airflow run's data interval keyed on that field, never the clock; Lab 4 emulates drift by replaying months whose topic mix genuinely differs (2019 vs 2020 is a natural shock, not a synthetic one). No manufactured timestamps. |
| **Enough history to hold out a period** | ✅ pass *(dates revised in Lab 2)* | 129 months. Train 2012-01 → 2016-12 (60 months, 162,381 articles), validate across 12 monthly rolling-origin folds over 2017 (29,889), hold out **2018-01 → 2022-09 (57 months, 17,257 articles)** and touch it once. The Lab 1 dates assumed a flat arrival rate the archive does not have — see 5.4. |
| **Labels with a known arrival delay** | ⚠️ pass with a plan | In the archive, labels are immediate (editor tagged at publish), so the archive alone would let us pretend the problem away. The production delay structure is declared in the table above, and **Lab 4 simulates it**: the serving log holds predictions back from the metric job for a sampled delay, and 52% of rows never get a label at all. The compensating plan — the 5% forced audit and the label-free alert set — is the design artefact, not the dataset. |
| **A text surface or documented corpus** | ✅ pass *(revised in Lab 3)* | The data *is* text. Lab 3 retrieves over two corpora we control: (a) **precedents** — historical articles from before the hold-out with their confirmed categories, embedded and stored in pgvector; (b) an authored **editorial taxonomy guide** — one page per serving category with inclusion and exclusion rules and three canonical examples — versioned in `docs/taxonomy_guide/`. (b) is written by us in Lab 3 and is the "documented corpus" the checklist asks for. **What changed in Lab 3:** (a) is a stratified sample, 150 per category from 2012–2016 (2,550 articles), not all ~195k. Equal counts per category give the small categories the same chance to be retrieved as `POLITICS` (R5); the training window keeps every precedent strictly before the 2018+ hold-out the evaluation set comes from; and 2.6k rows keep the index and the CPU embedding model well under 1 GB for Lab 4. The sample size is `retrieval.precedents_per_category` in `conf/llm.yaml`. |

### 5.3 Techniques

**Baselines first.** Nothing is promoted until it beats these, and the trivial one exists so that a
reported number can be read.

| Tier | Model | Expected macro-F1 | Role |
| --- | --- | --- | --- |
| 0 — trivial | always predict `POLITICS` (largest class, **Assumption: ≈ 20%** of rows after the collapse) | ≈ 0.02 | the floor that makes any other number meaningful |
| 0 — rule | hand-written keyword lexicon, ~20 terms per category, first match wins | **Assumption: 0.25–0.35** | the honest "do we need ML at all" check; also the fallback if the model service is down for a long outage |
| **1 — baseline (Lab 2 production model)** | TF-IDF (word 1–2 grams + char 3–5 grams, min_df=3) → **linear SVM, hinge loss, L2, trained by SGD**; probabilities via Platt calibration on a held-out slice | **Assumption: 0.62–0.68** | CPU-only, trains in minutes, deterministic under a pinned seed, inspectable per-feature. This is a real production model for this problem, not a stand-in. |
| 2 — candidate | fine-tuned `distilroberta-base`, or frozen sentence embeddings → calibrated logistic head | **Assumption: +0.04–0.08 macro-F1** | must clear the promotion gate of 5.4 *including the latency budget*, or the baseline keeps serving |
| 3 — assist (Lab 3) | retrieval-augmented LLM over the article archive + taxonomy guide, run **only on the abstained slice** | *Revised in Lab 3:* macro-F1 and editor agreement on the abstained evaluation set, against tier 1 on the same rows (7.2) | turns an abstention into a reviewed suggestion with a reason; cost-bounded by the slice |

**As built (Lab 3) — tier 3.** Everything below is a value in [`conf/llm.yaml`](../conf/llm.yaml),
not in code.

| Part | Choice | Why |
| --- | --- | --- |
| LLM | **Qwen2.5-3B-Instruct, AWQ 4-bit** (`Qwen/Qwen2.5-3B-Instruct-AWQ`, 3.1B parameters, 1.95 GiB of weights) | the largest instruct model that leaves room for a KV cache on an 8 GB laptop GPU; 4-bit is what makes it fit (7.1 A7) |
| Serving | **vLLM 0.30.0**, OpenAI-compatible, `temperature 0`, fixed seed, `max_tokens 256`, `max_model_len 4096` | the course reference; the client is the OpenAI SDK, so an API is a config change |
| Output | JSON schema with `category` as an enum of the 17 names | an invalid label is impossible rather than a post-processing problem |
| Embeddings | **BAAI/bge-small-en-v1.5**, 384 dims, ONNX on CPU through fastembed | small enough for a CPU pod in Lab 4; no torch in the project environment |
| Vector store | **pgvector 0.8.7** inside the warehouse PostgreSQL, exact cosine search | 2.6k rows: a sequential scan is milliseconds and exact, so the evaluated ranking is the served one (7.1 A8) |
| Chunking | guide pages cut into **256-word windows, 16 words overlap**, each prefixed with its category; precedents are one row per article | the sweep in 7.2 chose 256 from 64 / 128 / 256 (128 was the starting value) |
| Retrieval | **top-k = 4** guide chunks and **6** nearest precedents per question | — |
| Prompts | [`prompts/classify_zeroshot.md`](../prompts/classify_zeroshot.md), [`prompts/classify_rag.md`](../prompts/classify_rag.md), judge [`prompts/judge_grounded.md`](../prompts/judge_grounded.md) — files, hashed on every run | a prompt edited is a new run with a new hash; the old run stays reproducible |

**Why SGD and not liblinear (Lab 2).** The Lab 1 text said `LinearSVC`, which is liblinear's
coordinate descent. Measured on one rolling-origin fold — 162,335 rows, 466,804 features after
vectorisation — liblinear did not converge inside 13 minutes, single-threaded, which puts 12 folds
beyond a laptop. `SGDClassifier(loss="hinge")` is the same linear SVM objective solved differently:
the same fold fits in **13 seconds** and scores **0.6117** macro-F1, inside the band this table
assumed. The model class did not change; the solver did, and it is named here because "TF-IDF →
linear SVM" without the solver is not enough to reproduce the runtime.

**When is the rule baseline the right production model?** When the categories are defined by
vocabulary that is genuinely closed and auditable, and when an explanation is a hard requirement.
Here it is not: `SOCIETY & IDENTITY` and `POLITICS` share almost all their vocabulary, and the tier-0
rule system is expected to lose ~30 macro-F1 points. It is kept as a documented fallback, not as a
candidate.

**Features, with the serving-time source of every value.**

| Feature | Type | Training-time source | **Serving-time source** | Note |
| --- | --- | --- | --- | --- |
| `headline_norm` | text | `headline`, unicode-normalised, lowercased | CMS draft `title`, same transform from the same shared module | the transform lives in one place and is imported by both paths — this is the only structural defence against skew |
| `dek_norm` | text | `short_description` or `<no_dek>` | CMS draft `dek` or `<no_dek>` | missingness is a signal, not noise |
| `text_len_words` | int | derived | derived | cheap, weakly predictive |
| `has_dek` | bool | derived | derived | |
| `publish_dow`, `publish_month` | categorical | `date` | scheduled publish timestamp | captures the weekly and seasonal rhythm of the desk |
| `author_desk_prior` | 17-vector | **point-in-time aggregate** over labels *strictly before* the article's date, computed in the offline store | **Feast online store**, keyed by hashed author id, refreshed nightly | **the leaky one.** Computed naively over the whole training set it encodes the answer. It is in the feature store precisely because a point-in-time join is the only correct way to build it, and because its serving-time source (a nightly-refreshed online table) is *not* the same as its training-time source (a historical as-of join) — a declared, deliberate asymmetry rather than an accident |
| `author_seen_count` | int | same as above | same as above | guards the prior: below 5 articles the prior is replaced by the global prior |
| `source_feed_id` | categorical | **constant** in the archive (one publisher) | CMS feed id | **Assumption:** constant through Lab 4; becomes real only if a second publisher is added, which is out of scope |

**As built (Lab 2).** The table above is not prose any more — it is
[`conf/features.yaml`](../conf/features.yaml), which the pipeline reads and a test asserts against.
Three things follow from that:

* **the contract is the version.** `feature_version` is `fv1.<sha256 of conf/features.yaml +
  conf/taxonomy.yaml>`, stamped on every row of `features.article_features` and on every MLflow run.
  Editing the feature contract changes the version, so rows built before and after an edit are
  distinguishable without reading a changelog;
* **"every feature has a serving-time source" is a test**, not an intention
  (`tests/test_contracts.py::test_every_feature_declares_a_serving_time_source`). A feature added
  without one fails CI;
* **the leakage field is dropped structurally.** `dwh.articles` has no `link` column at all, so
  "don't use the URL" is enforced by the schema rather than by whoever writes the next model.

Two decisions were made while building `author_desk_prior` that the Lab 1 table did not anticipate:

| Decision | Why |
| --- | --- |
| **An absent byline (`author_hash = 'anon'`) gets the zero vector and is excluded from the as-of join.** 17.9% of the archive has no byline. | Treating "no byline" as one prolific author would pool 37,000 unrelated articles into a single identity, leaking the desk mix of the whole newsroom into every anonymous row — the exact failure the point-in-time join exists to prevent. It is a bucket, not an author. |
| **The join is `event_ts <` strictly, so same-day articles by one author do not see each other.** | The archive has day granularity, not timestamps. A prior that is slightly too empty cannot leak; one that is slightly too full can. The conservative direction is the only safe one when the resolution is coarser than the decision. |

### 5.4 Experimentation and validation

**Split strategy, justified by the time axis.** *Revised in Lab 2 — the dates moved, the
structure did not.*

```
2012-01 ──────────────── 2016-12 │ 2017-01 ─── 2017-12 │ 2018-01 ─────────── 2022-09
       TRAIN, 60 months          │   VALIDATION        │   HELD-OUT PERIOD
       162,381 articles          │   12 rolling-origin │   57 months, 17,257 articles
                                 │   monthly folds     │   touched once, at the end
                                 │   29,889 articles   │
```

**Why the cut moved.** Lab 1 placed it at 2021-01 / 2022-01 on the assumption of a roughly flat
≈ 1,600 articles a month. The measured archive is not flat: it holds ~2,500 a month from 2012 to
2018-05 and then **drops tenfold inside a single month** — 1,411 articles in 2018-05, 143 in
2018-06 — and stays at ~160 a month to the end. The Lab 1 split would therefore have validated on
172 articles a month and held out 1,398 articles across 17 categories, roughly 80 per class and
single digits for the small ones. A macro-F1 computed on that has a confidence interval wider than
the ±0.03 promotion gate of this section, which would make the gate decorative.

The revised cut keeps every property the Lab 1 cut was chosen for — ordered in time, monthly
rolling-origin folds, the most recent period held out and touched once — and adds one the original
could not have: the hold-out now **contains the structural break**. A model selected on 2012–2017
and scored on 2018–2022 is scored across a real change in the source, which is the honest version of
the question this system exists to answer.

Validation is **rolling-origin**: for each month *m* in 2017, train on everything strictly before *m*
and score *m*. The reported validation metric is the mean over the 12 folds, and the *variance across
folds* is reported with it — a model with a good mean and a bad worst month is a model that will
generate an incident.

**Why not a random split.** Two distinct failures, both fatal here. (1) *Leakage*: news arrives in
bursts — a single event produces many near-duplicate headlines on the same day — so a random split
puts near-duplicates of a test article in the training set, and the score measures memorisation of a
news cycle. (2) *Wrong question*: the model will be asked about *future* articles, and a random split
answers "can it classify articles from a distribution it has already seen", which is not the question.
The time split prevents both and its number is the one that will actually be reproduced in
production.

**Offline metric.** macro-F1 on the next unseen month (primary); per-class recall table and ECE
(secondary, both gating).

**Comparing a new model with the current one.**

1. **Offline gate** on the hold-out: macro-F1 improves by **≥ 0.03 absolute**, *and* no serving
   category loses more than **0.05 recall**, *and* ECE ≤ 0.05, *and* measured p95 latency ≤ 300 ms.
2. **Shadow run**, 14 days: the candidate scores live traffic in parallel without affecting
   placement. Compare agreement with the champion, and accuracy on the 5% audit sample.
3. **Promotion** behind a registry alias, with the editorial lead's sign-off on the per-class recall
   table (5.5).
4. **Watch window**, 7 days, with automatic rollback if the fallback budget or the correction rate is
   breached.

A single aggregate improvement is never sufficient — the per-class floor exists because the easiest
way to raise macro-F1 is to sacrifice a small category, and that is a product regression.

#### Evaluating the LLM component (Lab 3)

**The evaluation set** — [`eval/llm_evalset.jsonl`](../eval/llm_evalset.jsonl), 102 questions,
built once by `make evalset` and committed; its sha256 is a tag on every run.

- **Where the questions come from.** Hold-out articles (2018-01 → 2022-09) on which
  `newsflow-category-router@champion` abstains, 6 per serving category, picked by a seeded hash. They
  are real articles, so no model wrote them and there is no self-preference bias in *what* is
  asked; the bias that remains is in *which* articles — the ones the Lab 2 model finds hard —
  which is the slice the assist serves, so it is the right bias.
- **Reference answer**: the editor's category. **Relevant document**: the guide page of that
  category (`guide/<slug>`); a retrieved chunk is relevant when it was cut from that page, so the
  relevance judgement does not change when the chunk size does.
- **No question quotes the document it points at.** The guide's examples are 2012–2016 headlines,
  the questions are 2018+, and a test fails if any question shares a run of six words with its page.
  Precedents stop at 2017-01-01, so no question can retrieve itself.

**Metrics, all computed by `newsflow.llm.evaluate` and logged as one run per configuration:**

| Metric | What it measures | Gating? |
| --- | --- | --- |
| hit rate @ k, hit rate @ 1, MRR @ k | whether the guide page of the right category is among the top-k chunks, and how high | retrieval quality; read with the answer metric, never alone |
| precedent label hit rate, k-NN vote macro-F1 | whether the precedents carry the right category, and how well a plain plurality vote of them does | the retrieval-only baseline the LLM must beat (7.1 A2) |
| **macro-F1 on the evaluation set** | the Lab 2 metric, on the same 102 rows as tier 1 | **primary** |
| agreement with the editor; rescued / broken rate vs tier 1 | accuracy, and how often the assist fixes or breaks the champion's top-1 | secondary |
| judge score (1–5) and its control | whether the reason is supported by the retrieved context (`prompts/judge_grounded.md`); the control re-judges every item with a *different article's* reason | the judge is trusted only while `judge_discrimination` (real − control) stays large |
| citation-outside-context rate, invalid-label rate | the answer cites something it was not shown; the answer is not one of the 17 | must be 0 |
| tokens in / out, prefix-cache share, p50 / p95 / cold latency, GPU energy, $/call | cost and latency (6.3, 6.7) | M13 |

**The judge is a model too, and is checked like one.** It sees the article, the context and the
assistant's answer but **not** the editor's category — correctness is exact match and needs no
model. It can be wrong in two ways that matter: lenient (everything scores 4–5) or fooled by fluency
(a well-written reason for a different article scores high). The control measures both on this set,
on every run: if a stranger's reason scores nearly as well as the real one, the judge column in 7.2
means nothing. The judge is the same 3B model as the assistant, which invites self-preference; the
control and the fact that correctness never depends on the judge are what contain it.

**One parameter at a time.** `make llm-sweep` runs the two references (tier 1 on these rows, the LLM
zero-shot), then rebuilds the index and evaluates for each of `chunk_size` ∈ {64, 128, 256} with
everything else in `conf/llm.yaml` fixed, then rebuilds the index under the committed file.

```mermaid
flowchart LR
    E["Evaluation set<br/>eval/llm_evalset.jsonl<br/>102 abstained hold-out articles,<br/>editor category + guide page"]
    R["Retrieval + answer<br/>newsflow.llm.assist<br/>conf/llm.yaml + one override"]
    M["Metrics<br/>hit@4 · MRR@4 · macro-F1 · agreement<br/>judge: prompts/judge_grounded.md + control"]
    F["MLflow run, experiment newsflow-category-router<br/>params · metrics · prompt_sha256 · judge_prompt_sha256<br/>evalset_sha256 · index_version · git_commit"]
    C["Change one parameter<br/>retrieval.chunk_size: 64, 128, 256<br/>make llm-sweep"]
    E --> R --> M --> F
    F -->|"compare with the previous run, pick the next value"| C
    C -->|"rebuild the index, run again"| R
```

### 5.5 Human in the loop

| Event | Who | What they do | Escalation |
| --- | --- | --- | --- |
| **An article is abstained** | duty editor | picks from top-3 or types a category; decision becomes ground truth (F3) | none — this is the normal path |
| **A drift alert fires** | ML engineer on duty (the project owner) | triage within **1 business day**: distinguish (a) real topic shift → trigger retrain, (b) upstream data break → fix the pipeline, (c) threshold artefact → tune τ. The triage decision is written on the alert. | > 3 days unresolved, or two alerts of the same class in a week → raise with the editorial lead |
| **A model promotion is proposed** | **editorial lead approves**, ML engineer prepares | the approval artefact is the **per-class recall table**, champion vs challenger, not the aggregate metric. Which categories may lose recall is an editorial decision about the product, not a modelling decision. | lead unavailable > 5 days → promotion does not happen; the champion keeps serving |
| **An override** | any editor | changes the category on a live article in the CMS. Writes a `correction` event carrying the previous prediction, the model version and the reason. | a feed accumulating > 10 corrections/week → the lead may **pin** that feed to a fixed category, bypassing the model; pinned articles are logged and excluded from §3.2 so the metric does not silently improve |

**Lab 4 — the alert, as built.** A drift alert is an email from Alertmanager to the ML engineer on
duty (`ml-on-duty@newsflow.local`; in the local cluster the inbox is Mailpit). Its body carries the
p-value, the model version, and the runbook above: (a) upstream break → fix the feed, (b) real shift →
take the `@candidate` to the editorial lead, (c) neither → write the reason on the alert and silence it.
The same alert starts **one retrain Job** automatically (6.6, stretch); that Job registers a version
with alias `@candidate` and **cannot move `@champion`** — the code has no path to it. A promotion is
still `make promote VERSION=n`, run by the ML engineer after the editorial lead signs the per-class
recall table that the retrain run logs (`per_class_recall_candidate_vs_champion.csv`).

**Lab 5 — what the desk agent may do without a human, and what it may not.** The agent
(`src/newsflow/agent/`, 6.1 Diagram 6) helps an editor place an article and read the taxonomy guide.
Its boundary is a list in `conf/agent.yaml`, enforced by one line of the loop
(`src/newsflow/agent/loop.py`, marked `ALLOWLIST`):

| May, without a human | May not — a person does it | Who |
| --- | --- | --- |
| answer a question from the taxonomy guide (`retrieve`) | promote, roll back or retrain a model (`promote_model`) | the editorial lead approves, the ML engineer runs `make promote` |
| fetch a prediction for an article (`predict`) | change the section of a live article (`change_category`) | an editor, in the CMS, so the override is logged as theirs |
| draft a note for a person to review and send (`draft_note`) | send a message to anyone (`send_message`) | the person the draft is for |

The three refused tools are *shown* to the model on purpose, with no implementation anywhere in the
repository: when the model tries one, the allowlist line refuses it and the refusal is in the trace
(README §8, task t12). Everything the agent may do is read-only towards the product — a prediction
it fetches is logged like any other request and changes nothing. The step budget (6) is the second
boundary: no task, however phrased, costs more than six LLM calls.

**What an override must not be:** silent. Every bypass of the model is an event in the same log as
the predictions, with the same request id, so that "the metric looks fine" can always be checked
against "how much of the traffic did the model actually decide".

---

## 6 Implementation

What runs where, what it costs, who may call it and how it is watched. The three diagrams of 6.1 and
the component table of 6.2 name the same things: a component that appears in one and not the other
is a defect in this document, not a detail.

### 6.1 High-level design

#### Diagram 1 — System context

One box is `newsflow`; everything outside it belongs to someone else.

```mermaid
flowchart LR
    S1["Publisher archive<br/>News Category Dataset<br/>replayed one month per run"]
    S2["CMS draft store<br/>title, dek, byline,<br/>scheduled publish time"]
    L1["Editorial Desk<br/>confirmations, corrections,<br/>5% forced audit"]

    SYS["newsflow<br/><br/>ingests, versions, trains,<br/>serves a category with a<br/>calibrated confidence,<br/>monitors and retrains"]

    C1["Feed Placement Service<br/>section pages and<br/>personalised feeds"]
    C2["Editorial review queue<br/>abstained articles"]
    C3["Newsroom analytics<br/>dashboard"]
    A1["ML engineer on duty"]
    A2["Editorial lead"]

    S1 -->|"raw articles, monthly batch"| SYS
    S2 -->|"article to categorise, at publish time"| SYS
    L1 -->|"final category = ground truth"| SYS
    SYS -->|"category, confidence, model version"| C1
    SYS -->|"abstained article, top-3 candidates, reason"| C2
    SYS -->|"daily volumes, accuracy on audited sample"| C3
    SYS -->|"drift, staleness, latency and fallback-budget alerts"| A1
    SYS -->|"per-class recall table before a promotion"| A2
```

#### Diagram 2 — Data flow on the seven layers

Three things are marked explicitly: **where a data version is taken**, **where the quality check
runs**, and **where the training path and the serving path diverge** (the two sides of the feature
store).

*Redrawn in Lab 2: every box below is a thing that exists, named as it is named in the repository.
Layers 1–5 run; layers 6–7 are still design and are drawn with the names Lab 4 will build.*

```mermaid
flowchart TB
    I["1 · Data ingestion — RUNS<br/>DAG ingest_month, Airflow 3.3.1 LocalExecutor<br/>extract · validate · transform · load · build_features · quality_check<br/>batch = data_interval, CronDataIntervalTimetable monthly<br/>raw.articles in PostgreSQL 16"]

    MARK1(["MARK 1 — VERSION POINT<br/>DVC 3.67.1 + dvc-s3 on bucket newsflow-dvc<br/>data/raw/news_category_v3.json.dvc committed to Git<br/>md5 bcd47919… stamped on every row and every MLflow run"])

    P["2 · Preprocessing — RUNS<br/>newsflow.text.normalise · byline salted-hashed · link column dropped<br/>duplicate article_id and text-less rows dropped<br/>42 raw labels mapped to 17 via conf/taxonomy.yaml<br/>dwh.articles in PostgreSQL 16"]

    MARK2(["MARK 2 — QUALITY GATE — RUNS<br/>Q1–Q10 of conf/quality_contract.yaml<br/>unmapped label · duplicate ids · missing-dek share · dropped share<br/>row count 50–6000 · feature parity · feature_version<br/>FAIL = partition rolled back out of dwh and features, run fails"])

    subgraph FS["3 · Features — RUNS"]
      direction LR
      FSO["offline — features.article_features in PostgreSQL 16<br/>author_desk_prior by as-of join, event_ts strictly earlier<br/>exported to Parquet for Feast 0.66.0"]
      FSN["online — Feast on PostgreSQL 16<br/>refreshed nightly, keyed by author_hash<br/>read budget 25 ms (Lab 4)"]
    end

    MARK3(["MARK 3 — THE TWO PATHS DIVERGE HERE<br/>offline feeds training, online feeds inference<br/>training-serving skew, if it enters, enters at this split"])

    T["4 · Training — RUNS<br/>newsflow.train, also DAG train_and_register<br/>tier-0 majority · tier-0 rule lexicon · tier-1 TF-IDF → linear SVM<br/>12 rolling-origin folds over 2017 · CPU only · seed 20261026"]

    R["5 · Registry — RUNS<br/>MLflow 3.16.1, PostgreSQL backend, bucket newsflow-mlflow<br/>registered model newsflow-category-router, alias @champion<br/>version tagged data_version + git_commit + feature_version<br/>make reproduce VERSION=champion rebuilds it"]

    subgraph INF["6 · Inference — LAB 4"]
      direction LR
      INFR["real-time — FastAPI model service<br/>POST /v1/categorize at the publish hook<br/>p95 300 ms · abstain below tau · fallback LATEST"]
      INFB["batch — re-score the trailing 7 days<br/>after every promotion, 15 min budget"]
    end

    CONS["Consumers<br/>Feed Placement Service · Editorial review queue"]

    M["7 · Monitoring and retraining loop — LAB 4 — Evidently · Prometheus · Grafana<br/>label-free: category PSI, confidence, text drift, missing-dek, OOV<br/>labelled: macro-F1 and per-class recall on the 5% unbiased audit<br/>operational: latency, errors, fallback budget, staleness, model age<br/>thresholds M1–M13 and recipients in section 6.6"]

    A1["ML engineer on duty"]

    I --> MARK1 --> P --> MARK2 --> FS
    FS -.- MARK3
    FSO -->|"training path — offline store"| T
    FSN -->|"serving path — online store"| INFR
    T -->|"evaluate, then register"| R
    R -->|"by alias @champion"| INF
    INFR --> CONS
    INFB --> CONS
    INFR -->|"inputs, predictions, confidences"| M
    CONS -->|"editor decisions = labels, delayed and partial"| M
    M -->|"threshold crossed, trigger retraining"| T
    M -->|"alert"| A1
```

**Nothing in this design is skipped.** All seven layers are present. If a layer had no component it
would be marked "not needed" with a reason here; none is.

#### Diagram 3 — Deployment on Minikube (Lab 4, replaces the first draft)

What `make system-up` builds and runs. Every box inside the cluster is a Kubernetes object in
[`k8s/`](../k8s); the platform of Labs 2–3 stays in Docker Compose beside it and is reached by
in-cluster names (`ExternalName` Services), the way Cloud SQL and Cloud Storage sit beside GKE.

```mermaid
flowchart TB
    CLIENT["Clients on the laptop<br/>replay script · Lab 5 agent · curl<br/>(kubectl port-forward, make k8s-forward)"]
    REG["Image registry: Minikube's own Docker<br/>newsflow-ml / -llm / -monitor / -mlflow : #lt;commit#gt;<br/>↳ GCP: Artifact Registry"]

    subgraph MK["Minikube 1.33.1 · Kubernetes 1.30.0 · docker driver · 4 GB · namespace newsflow"]
      direction TB
      subgraph SERVE["serving"]
        direction LR
        ML["ml-service<br/>Deployment + Service :80<br/>POST /predict · /label · /version<br/>readiness /readyz · liveness /healthz<br/>loads models:/newsflow-category-router@champion"]
        LLMS["llm-service<br/>Deployment + Service :80<br/>POST /ask · /retrieve<br/>readiness: index ✓ embedder ✓ LLM server ✓"]
        MLF["mlflow<br/>Deployment + Service :5000<br/>tracking server + model registry<br/>--workers 1 · job runner off"]
      end
      subgraph MON["monitoring"]
        direction LR
        CJ["drift CronJob */5 min<br/>Evidently DataDriftPreset<br/>10-minute current window"]
        PGW["Pushgateway"]
        PROM["Prometheus<br/>scrapes /metrics · rules"]
        AM["Alertmanager"]
        GRAF["Grafana<br/>newsflow dashboard"]
        MAIL["Mailpit<br/>the on-call inbox"]
        TRIG["retrain-trigger<br/>webhook → Job"]
        RJ["retrain Job<br/>registers @candidate"]
      end
      CFG["ConfigMaps: newsflow-config (alias, τ, URLs),<br/>newsflow-llm-conf (= conf/llm.yaml)<br/>Secrets (from .env): newsflow-warehouse,<br/>newsflow-mlflow-store, newsflow-llm, grafana-admin"]
      EXT["ExternalName Services<br/>warehouse · objectstore → host.minikube.internal<br/>llm-server → host.docker.internal"]
    end

    subgraph COMPOSE["Docker Compose (Labs 2–3 platform)"]
      direction LR
      PG["PostgreSQL 16 + pgvector<br/>warehouse · monitoring.prediction_log<br/>rag.chunks · mlflow backend"]
      S3["Object store (pgsty/silo)<br/>s3://newsflow-mlflow artifacts"]
      AF["Airflow 3.3.1 (stopped while serving)"]
    end
    VLLM["vLLM 0.30.0 on the host GPU<br/>Qwen2.5-3B-Instruct AWQ<br/>tool calling: hermes"]

    CLIENT -->|"/predict"| ML
    CLIENT -->|"/ask, /retrieve"| LLMS
    REG -->|"imagePullPolicy: Never, tag = commit"| ML & LLMS & CJ
    ML -->|"load by alias"| MLF
    ML -->|"one row per request"| EXT
    LLMS -->|"pgvector search"| EXT
    LLMS -->|"chat completions"| EXT
    MLF --> EXT
    EXT --> PG & S3
    EXT --> VLLM
    CJ -->|"reads the current window"| EXT
    CJ -->|"reference by alias"| MLF
    CJ --> PGW
    PROM -->|"scrape"| ML & LLMS & PGW & TRIG
    PROM --> AM
    AM -->|"email"| MAIL
    AM -->|"webhook, action=retrain"| TRIG
    TRIG -->|"creates"| RJ
    RJ -->|"new version, @candidate"| MLF
    GRAF --> PROM
    CFG -.-> ML & LLMS & CJ & MLF
```

The ML service's model is **not** in its image: the pod resolves `@champion` against the in-cluster
tracking server and downloads that version, so promotion is a registry operation followed by
`kubectl rollout restart` (README §7, "the alias is the deployment"). Two settings were measured
rather than chosen: MLflow 3.16's default job runner starts seven ~220 MB processes and was
OOMKilled at 1 GiB, so `MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false`; and Airflow is stopped while the
cluster runs, because the Docker Desktop VM has 7.5 GB and Minikube takes 4 of them (6.7, R9).

**Consistency rule.** Every component in the three diagrams appears in section 6.2 and nowhere else
is a component introduced. The components are: MinIO-compatible object store, DVC, PostgreSQL 16,
Airflow, MLflow, Feast, the `newsflow` model service, vLLM, Evidently, Prometheus + Grafana, and the
image registry. That is the complete list, in both directions. *Lab 3:* Diagram 4 adds no
component — pgvector is an extension inside the PostgreSQL above and vLLM is already listed; the
embedding model is a library inside the processes that call it.
*Lab 4* adds, inside the cluster, the components the course reference names for serving and
monitoring — the two services, the tracking server as a Deployment, the drift CronJob (Evidently),
Prometheus with its Pushgateway and Alertmanager, Grafana — plus two that 6.2 now lists: **Mailpit**,
the SMTP inbox standing in for the team's mail, and the **retrain trigger**, a webhook that turns an
alert into one Job. *Lab 5* adds the **desk agent**, a process on the laptop that calls the two
services and vLLM; it is a client of the system, not a new server.

#### Diagram 4 — The retrieval pipeline (Lab 3)

Ingestion on top, the query path underneath, one configuration file holding every setting of both.
Every name is the name in the repository.

```mermaid
flowchart LR
    CFG(["conf/llm.yaml<br/>chunk_size 256 · overlap 16<br/>bge-small-en-v1.5 · top_k 4 + 6 precedents<br/>hash → rag_config_version"])

    subgraph ING["Ingestion — make index"]
      direction LR
      C1["Corpus<br/>docs/taxonomy_guide/ — 17 pages<br/>+ 2,550 precedents from dwh/raw,<br/>150 per category, 2012–2016"]
      C2["Chunk<br/>guide: 256-word windows,<br/>16 overlap, category-prefixed<br/>precedent: one row per article"]
      C3["Embed<br/>BAAI/bge-small-en-v1.5<br/>fastembed, ONNX, CPU"]
      C4["Index — pgvector 0.8.7<br/>rag.chunks + rag.index_meta<br/>rebuilt whole by make index,<br/>prints the document count"]
      C1 --> C2 --> C3 --> C4
    end

    subgraph QRY["Query path — newsflow.llm.assist"]
      direction LR
      Q1["Question<br/>an article the champion<br/>abstained on (eval set,<br/>Lab 4: the review queue)"]
      Q2["Retrieve top-k<br/>4 guide chunks + 6 precedents,<br/>exact cosine; refuses an index<br/>built under another config"]
      Q3["LLM — vLLM 0.30.0<br/>Qwen2.5-3B-Instruct-AWQ<br/>prompts/classify_rag.md (hashed)<br/>JSON schema, category ∈ 17"]
      Q4["Answer<br/>category · reason · cited ids<br/>tokens, latency, GPU energy<br/>logged to MLflow"]
      Q1 --> Q2 --> Q3 --> Q4
    end

    CFG -.-> C2
    CFG -.-> C3
    CFG -.-> Q2
    C4 -->|"nearest chunks"| Q2
```

*Corpus in, answer out, every setting in one file.* The index records the `rag_config_version` it
was built under; the query path compares it with the file and stops if they differ, so the index an
evaluation measured cannot silently stop being the index that serves.

#### Diagram 5 — The drift-to-action loop (Lab 4)

A shift you make, a score that crosses, a person who hears — and the one action an alert may start
on its own.

```mermaid
flowchart LR
    SH["Shifted batch<br/>300 held-out 2018+ rows<br/>dek removed on 40%"] -->|"replay"| MLS["ml-service<br/>/predict logs every request<br/>(features, prediction, time)"]
    MLS -->|"log"| CUR["Current window<br/>monitoring.prediction_log<br/>last 10 minutes, served version"]
    REF["Reference window<br/>1,000 rows of the champion's 2017 data<br/>stored on the version's own run"] --> DJ
    CUR --> DJ["Drift job<br/>Evidently, CronJob */5<br/>KS · χ² · Z per column"]
    DJ -->|"push"| PR["Prometheus<br/>newsflow_drift_pvalue{has_dek}<br/>threshold p #lt; 1e-4"]
    PR --> AMG["Alertmanager<br/>routes on action=retrain"]
    AMG -->|"email"| HUM["ML engineer on duty<br/>Mailpit inbox"]
    AMG -.->|"webhook"| RT["Retrain Job<br/>2017 + labelled window<br/>→ @candidate"]
    RT -.->|"new version, never @champion"| MR["Model registry"]
    HUM -->|"editorial lead approves → make promote"| MR
    MR -->|"load by alias"| MLS
```

#### Diagram 6 — The agent loop (Lab 5)

```mermaid
flowchart LR
    T["Task from an editor<br/>or eval/agent_tasks.jsonl"] --> A
    subgraph A["Desk agent — src/newsflow/agent/loop.py"]
      direction TB
      B["step budget = 6 LLM calls"]
      S["stop: a reply with no tool call<br/>(ANSWER / REFUSED / CANNOT)<br/>or the budget is spent"]
      L["allowlist: predict, retrieve, draft_note<br/>shown but refused: promote_model,<br/>send_message, change_category"]
    end
    A <-->|"chat + tools (hermes)"| V["vLLM, Qwen2.5-3B<br/>on the host GPU"]
    A <-->|"predict(headline, dek)"| P["ml-service /predict<br/>(Lab 4, Minikube)"]
    A <-->|"retrieve(query)"| R["llm-service /retrieve<br/>(Lab 3 retriever, Minikube)"]
    A -->|"answer, or a stated stop"| O["Reply to the editor"]
    A -.->|"every LLM call and tool call"| TR(("traces/agent/*.jsonl<br/>eval/agent_runs/*/<br/>tokens, ms, shadow $"))
```

### 6.2 Infra

Local stack, pinned to the course reference stack, with the managed **Google Cloud** service for the
same job. Naming them is required; running on them is not — Labs 2–4 run entirely on the local
column, and the cloud column states where each component would go in production.

**Why GCP.** The alternatives were priced before this was settled; the comparison is in
**[`infra-variants.md`](infra-variants.md)**. GCP is *not* the cheapest option, so the choice is made
on fit rather than price: Vertex AI keeps the model registry free and bills only for deployed
endpoints, GKE's control plane is covered by a standing monthly credit where other managed
Kubernetes services charge for it, and the Vertex AI surface maps one-to-one onto the components of
6.1 without collapsing any of them — which matters because the version point, the quality gate and
the point-in-time join are the things Labs 2 and 4 exist to demonstrate. Where this platform is
expensive it is expensive in two specific, avoidable lines, and both are taken as explicit
divergences below rather than paid.

**Why the stack is assembled from components rather than bought as a platform.** The alternative —
one ML platform covering orchestration, tracking, registry, feature store and compute — is argued
and rejected in **7.1 A6 (Databricks)** and **7.1 A3 (AutoML)**. The short version: Spark-scale
tooling solves a problem a 90 MB monthly batch does not have, and a managed platform has no laptop
equivalent, which Labs 2–4 require.

**What is actually running (Lab 2).** The table below is no longer a plan for the first five rows —
`docker-compose.yml` starts them and `make up` waits for them to be healthy. The ✅ column says which
are built. The host ports come from `.env` so that a laptop already using 5000 or 8080 moves them
without editing the compose file.

| Component | Built | Where it runs locally | Host port |
| --- | --- | --- | --- |
| Object store | ✅ | `pgsty/silo`, buckets `newsflow-dvc`, `newsflow-mlflow`, `newsflow-features` | 9100 / 9101 |
| Warehouse | ✅ | PostgreSQL 16, databases `newsflow` (raw/dwh/features), `mlflow`, `airflow`, `feast` | 5433 |
| Orchestrator | ✅ | Airflow 3.3.1, LocalExecutor, api-server + scheduler + dag-processor | 8080 |
| Tracking + registry | ✅ | MLflow 3.16.1, PostgreSQL backend, object-store artifacts, `--serve-artifacts` | 5001 |
| Data versioning | ✅ | DVC 3.67.1 + dvc-s3 3.3.0, remote `minio` → `s3://newsflow-dvc` | — |
| Feature store | ✅ offline, online registered | Feast 0.66.0, Parquet offline, PostgreSQL online and registry | — |
| Vector store | ✅ Lab 3 | pgvector 0.8.7 in the warehouse PostgreSQL (image `pgvector/pgvector:0.8.7-pg16-trixie`), schema `rag` | 5433 |
| LLM inference | ✅ Lab 3 | vLLM 0.30.0 on the host GPU, outside compose (`make llm-serve`): a GPU is not reachable from Docker Desktop's VM | 8000 |
| Kubernetes cluster | ✅ Lab 4 | Minikube 1.33.1, Kubernetes 1.30.0, docker driver, 4 GB, 4 CPUs, namespace `newsflow` (`k8s/`) | — |
| ML service | ✅ Lab 4 | Deployment `ml-service`, image `newsflow-ml:<commit>`, model by alias from the in-cluster registry | 8081 (port-forward) |
| LLM service | ✅ Lab 4 | Deployment `llm-service`, image `newsflow-llm:<commit>`, `conf/llm.yaml` from a ConfigMap; calls vLLM on the host | 8082 (port-forward) |
| Tracking server in the cluster | ✅ Lab 4 | Deployment `mlflow` (same image as Compose's, `--workers 1`), backend and artifacts on the Compose platform — one registry | 5002 (port-forward) |
| Model and data monitoring | ✅ Lab 4 | Evidently 0.7.23 in CronJob `drift`, every 5 minutes; image `newsflow-monitor:<commit>` | — |
| Metrics and dashboards | ✅ Lab 4 | Prometheus 3.1.0, Pushgateway 1.11.0, Alertmanager 0.28.0, Grafana 11.4.0 | 9090 / 9091 / 9093 / 3000 |
| Alert channel | ✅ Lab 4 | Mailpit 1.21.8: SMTP inbox for Alertmanager's email (stands in for the team's mail server) | 8025 |
| Alert-triggered retrain | ✅ Lab 4 | Deployment `retrain-trigger` (webhook) → one Job per alert episode → `@candidate` | — |
| Desk agent | ✅ Lab 5 | `src/newsflow/agent/`, on the laptop: vLLM tool calling + the two services as tools | — |

One deviation from the Appendix-3 reference worth recording: MLflow runs with `--serve-artifacts`
and clients set `MLFLOW_ENABLE_PROXY_MULTIPART_DOWNLOAD=false`. Without it the server hands the
client presigned URLs naming the object store as *the server* sees it (`http://minio:9000`), which
does not resolve from the laptop, and `load_model` hangs in retries rather than failing.

| Component (6.1) | Local reference, pinned | Managed equivalent on GCP |
| --- | --- | --- |
| Object storage / data lake | MinIO-compatible, `pgsty/silo:RELEASE.2026-09-16T00-00-00Z` | [Cloud Storage](https://cloud.google.com/storage/docs) |
| Data versioning remote | DVC `3.67.1` with `dvc-s3 3.3.0` — the S3 *protocol*, which MinIO speaks | [GCS remote](https://dvc.org/doc/user-guide/data-management/remote-storage/google-cloud-storage) via `dvc-gs` |
| Warehouse / serving database | PostgreSQL `16` | [Cloud SQL for PostgreSQL](https://cloud.google.com/sql/docs/postgres) |
| Orchestrator | Apache Airflow `3.3.1`, LocalExecutor | [Cloud Composer 3](https://cloud.google.com/composer/docs) |
| Experiment tracking and model registry | MLflow `3.16.1`, PostgreSQL backend, MinIO artifacts | [Vertex AI Experiments](https://cloud.google.com/vertex-ai/docs/experiments/intro-vertex-ai-experiments) + [Model Registry](https://cloud.google.com/vertex-ai/docs/model-registry/introduction) |
| Feature store | Feast `0.66.0` | [Vertex AI Feature Store](https://cloud.google.com/vertex-ai/docs/featurestore) |
| Container registry | Minikube built-in registry / Docker Hub | [Artifact Registry](https://cloud.google.com/artifact-registry/docs) |
| Kubernetes cluster | Minikube `1.33.1` (Kubernetes `1.30.0`, docker driver, 4 GB) | [GKE Standard](https://cloud.google.com/kubernetes-engine/docs) |
| Model and data monitoring | Evidently | [Vertex AI Model Monitoring](https://cloud.google.com/vertex-ai/docs/model-monitoring/overview) |
| Metrics store and dashboards | Prometheus + Grafana | [Cloud Monitoring](https://cloud.google.com/monitoring/docs) |
| Vector store (Lab 3) | `pgvector 0.8.7` in the same PostgreSQL | [Vertex AI Vector Search](https://cloud.google.com/vertex-ai/docs/vector-search/overview) |
| LLM inference (Lab 3) | vLLM `0.30.0` on an NVIDIA GPU, `Qwen/Qwen2.5-3B-Instruct-AWQ` *(Lab 1 said the CPU image; the reference laptop turned out to have an 8 GB GPU, see 7.1 A7)* | [Vertex AI generative AI](https://cloud.google.com/vertex-ai/generative-ai/docs) |
| Alert channel (Lab 4) | Alertmanager `0.28.0` → SMTP (Mailpit `1.21.8` locally) | [Cloud Monitoring notification channels](https://cloud.google.com/monitoring/support/notification-options) (email, Pub/Sub → ticketing) |
| Alert-triggered retrain (Lab 4) | webhook → Kubernetes Job in the same cluster | Pub/Sub → [Vertex AI Pipelines](https://cloud.google.com/vertex-ai/docs/pipelines/introduction) run |
| Agent runtime (Lab 5) | a Python loop on the laptop, vLLM tool calling | [Vertex AI Agent Engine](https://cloud.google.com/vertex-ai/generative-ai/docs/agent-engine/overview) |

**Two deliberate divergences.** Both rows are named above, priced in 6.7, and then *not* used —
which is a different thing from not knowing about them.

1. **Vector store.** `pgvector` lives inside the Cloud SQL instance that already exists. Vertex AI
   Vector Search keeps an always-on index serving node, buying approximate-nearest-neighbour scale
   we do not need at ~200k short documents and billing for it around the clock.
2. **Feature store.** Feast runs against that same Cloud SQL instance. Vertex AI Feature Store
   charges roughly **$219/month for one always-on optimized online serving node** (6.7) to serve a
   single 17-element vector per author at ~60k lookups a month. It is priced for a feature platform;
   we have one online feature.

Together the two divergences are ~$219/month of the 6.7 estimate and cost nothing in capability at
this scale. If either assumption breaks — a second feature group, or a corpus past a few million
documents — the managed service is the named upgrade path, not a redesign.

### 6.3 Performance

**Batch versus online — the decision and the reason.** **Both, with different jobs.**

- **Online for the publish hook.** The prediction gates placement at the moment of publication; a
  batch interval of even 15 minutes would mean every article is first placed in `LATEST` and then
  moved, which is the exact editor work the product exists to remove. At 2,000 articles/day the
  online path is cheap anyway — this is a latency decision, not a volume one.
- **Batch for re-scoring and backfill.** When a model is promoted, the trailing 7 days are re-scored
  so section pages are not a mixture of two model versions. Running that online would be 14,000
  pointless HTTP calls.

**Latency budget**, p95 = 300 ms, allocated:

| Stage | Budget |
| --- | --- |
| network, CMS hook → service (same VPC / same host) | 20 ms |
| Feast online lookup (`author_desk_prior`, PostgreSQL) | 25 ms |
| text normalisation | 10 ms |
| TF-IDF vectorisation (word 1–2 grams + char 3–5 grams) | 35 ms |
| linear model + calibration | 5 ms |
| prediction logging (async, bounded queue, never blocks the response) | 5 ms |
| **headroom reserved for the transformer candidate** (**Assumption: ≈ 120 ms** CPU at batch size 1) | 200 ms |

The headroom row is why the latency measurement is part of the *promotion gate* in 5.4 and not an
afterthought: the candidate is allowed to exist only inside a budget that was reserved for it.

**Throughput budget.** 2,000 articles/day ≈ 0.023 req/s mean; the real shape is bursty, up to
**10 req/s** when a feed syncs. **Assumption: one replica sustains ≈ 50 req/s** of the baseline model
on 1 CPU (to be measured in Lab 4 and written into 7.3). Two replicas give ~10× headroom over the
burst, sized for the failure of one. Batch re-scoring: 14,000 articles ÷ 50/s ≈ 5 min, inside the
15-minute budget.

**The LLM assist (Lab 3) — measured, not budgeted.** The assist is not on the publish hook: it
runs on an article the classifier already abstained on, and its answer is read by an editor in the
review queue minutes later. Its budget is therefore **p95 ≤ 5 s per suggestion**, not 300 ms. Measured
on the configured run, 102 sequential calls on the RTX 5070 Laptop GPU: **p50 1,040 ms, p95
1,441 ms**, the first (cold, after a prefix-cache reset) 1,054 ms; zero-shot is 431 / 558 ms. The
retrieval half — embedding the question on CPU and an exact pgvector scan over 2,584 rows — is a
few tens of milliseconds of that; the rest is the 3B model's prefill of ~1,400 tokens and decode of
~90. The tail stays close to the median because calls are sequential (no queueing) and
`max_tokens` caps the output. Under Lab 4's load several editors' requests share one GPU; vLLM
batches them, so throughput rises and p95 grows with queue depth — that, not the model, is what the
Lab 4 dashboard has to watch.

**Measured in Lab 4 — the budget against the deployed service.** From a pod inside the cluster,
through the Service, one replica with one uvicorn worker (7.3 has the table): `/predict` **p50 33.5 ms,
p95 55 ms** one request at a time — the whole 300 ms budget minus the 200 ms of transformer headroom
is 100 ms, and the baseline uses half of it, Feast lookup excluded (the request carries the prior).
The replica saturates at **≈ 45 req/s** (4 and 8 concurrent callers give the same throughput; p95
grows to 126 and 252 ms as requests queue), against the 50 req/s assumed: close enough that the
two-replica sizing of the throughput paragraph stands, and a reason to add replicas rather than
workers when the burst grows, since the work is CPU-bound in one process. The LLM path, measured the
same way: `/retrieve` p50 79 ms, `/ask` (retrieval + vLLM) **p50 1.18 s, p95 1.60 s** — inside its
5 s budget and within 15% of the Lab 3 numbers measured outside the cluster, so the HTTP hop from a
pod to the host GPU costs little.

**Local inference or an API — what each costs (Lab 3).** We self-host: **Qwen2.5-3B-Instruct, AWQ
4-bit (1.95 GiB of weights), on vLLM 0.30.0, on an 8 GB RTX 5070 Laptop GPU, 6.1 GiB peak GPU
memory with the KV cache, p50 1.0 s / p95 1.4 s.** The money is electricity — 15 mWh per call, $0.04
a month at the design volume — and the GPU we already have; the corpus and every article stay on the
machine (6.5); weights, server version, temperature 0 and seed are pinned, so a run can be repeated.
What it costs us is quality and reach: a 3B model reads the guide less well than a frontier model
would, and the GPU is outside the Minikube cluster, so Lab 4 calls it over HTTP from a thin pod. An
API would cost ~$15.64 a month for the same measured tokens at a Flash-class list price, answer with
a stronger model at similar or better latency, need no GPU — and send every article to a third
party and let the provider change the model behind the name. 7.1 A7 records the decision.

### 6.4 Security

- **Secrets.** Locally in a `.env` that is in `.gitignore`; a committed `.env.example` lists every
  key with a local-development value. Nothing — no object-store root credentials, no Postgres
  password, no byline salt, no LLM API key — is ever committed. In the cloud design: Google Secret
  Manager, injected as environment variables at pod start, rotated **Assumption: every 90 days**.
  **Done in Lab 2:** the secret scanner the Lab 1 text listed as a task is now a pre-commit hook
  (`gitleaks`), running on every commit alongside ruff and a 512 KB file-size cap. Two specific
  things it exists to stop: a `.env` committed by hand despite the ignore rule, and the 83 MB
  archive or a model artifact being committed instead of being pushed to the DVC remote. The DVC
  remote's credentials live in `.dvc/config.local`, which is gitignored; `.dvc/config`, which names
  the bucket and the endpoint but holds no credentials, is committed.
- **Who may call the service.** `POST /v1/categorize` is **not** publicly reachable. Two callers
  only: the CMS publish hook and the batch re-score job, both authenticated with a service token;
  in the cloud, an internal ALB inside the VPC with a security group that admits only those two
  security groups. `/healthz` and `/readyz` are unauthenticated and return no data. Locally the
  service is cluster-internal and reached by `kubectl port-forward` — no `NodePort`, no LoadBalancer.
- **Who may write.** Only the Airflow service account writes to the `raw/` and `features/` prefixes
  and only the training DAG registers models. The model service has read-only credentials to the
  object store and write access to exactly one table, the serving log.
- **Promotion is an authenticated action.** The registry alias move requires the editorial lead's
  recorded approval (5.5); it is not something a green pipeline does by itself.

### 6.5 Data privacy

- **What the dataset contains.** Published news articles — headlines, deks, bylines, URLs, dates.
  Public content under CC BY 4.0. **No reader-level data, no behavioural data, no special-category
  data** enters the system in Labs 1–4.
- **The one personal field is `authors`.** A journalist's byline is a name of an identifiable natural
  person, so it is personal data even though it is published. Handling: the raw layer keeps it as
  received (it is part of the attributed source); everything downstream uses a **salted hash**, and
  the only derived value is `author_desk_prior`, an aggregate. The salt is a secret (6.4). No model
  input, log line or LLM prompt contains a plaintext author name.
  **As built:** `newsflow.text.hash_author` — salted SHA-256, truncated to 16 hex characters, salt
  from `NEWSFLOW_AUTHOR_SALT`. `raw.articles.authors` is the only column in the warehouse that holds
  a name; `dwh.articles` and `features.article_features` carry `author_hash` and no byline column at
  all, so the boundary is in the schema rather than in a query convention. An empty byline hashes to
  the literal `anon` rather than to a hash of the empty string — it is a bucket, not a person, and
  5.3 explains why it is excluded from the point-in-time join. Changing the salt changes the join
  key, so it is pinned per environment and is not rotated on the 90-day schedule the other secrets
  follow; rotating it would require rebuilding the feature table, which is the cost of the choice.
- **Retention.** Raw archive: kept for the life of the project (it is a public, licensed, citable
  dataset). Serving log with predictions and features: **Assumption: 13 months**, long enough for a
  year-over-year seasonal comparison and no longer. Hashed author aggregates: 24 months. Lab 5 agent
  traces, which may name the editor who acted: **90 days**.
- **What leaves the machine.** In Labs 1–2, nothing. In Lab 3, article text is sent to the LLM
  endpoint; with the local vLLM it stays on the machine, and the cloud design names Vertex AI, where
  the article text — public content, no personal data beyond the byline, which is stripped before the
  prompt is built — is sent to a managed model. This is stated because "where does the text go" is
  the question a reviewer should be able to answer from this document.
- **Attribution obligation.** CC BY 4.0 requires attribution; it is in the README and in this section.

### 6.6 Monitoring and alarms

#### As built in Lab 4

**What is computed, on what schedule.** The CronJob `drift` runs **every 5 minutes** and compares a
**reference window** with a **current window**:

- *reference* — 1,000 rows sampled (seed 20261026) from the 2017 data of the version being served,
  scored by that version, stored on the version's own MLflow run (`monitoring/reference.parquet`,
  tag `drift_reference`). 2017 rather than all of 2012–2017: it is the last year before serving,
  the year the champion's numbers were selected on, and it is clear of the 2014–15 dek outage (5.2),
  which would make 12% of articles without a dek look normal;
- *current* — every request the served version answered in the **last 10 minutes**, read from
  `monitoring.prediction_log` (one row per request, written by the ML service before it answers).
  10-minute windows every 5 minutes: each request is in two consecutive reports, so a batch is never
  split across two half-windows.

Evidently 0.7.23 `DataDriftPreset`, one named test per column so every score is a p-value:

| Column | Kind | Test | Why this test |
| --- | --- | --- | --- |
| `has_dek` | input | two-proportion Z | a binary column; **the alert** |
| `text_len_words`, `author_seen_count` | input | Kolmogorov–Smirnov | numeric |
| `publish_dow`, `publish_month` | input | χ² | categorical |
| `predicted_category` | prediction | χ² | prediction drift |
| `confidence` | prediction | Kolmogorov–Smirnov | prediction drift |

Plus **quality once labels arrive**: macro-F1 and accuracy over the window's rows whose editor
label has been written back (`POST /label`), when at least 50 are labelled. Every run pushes to the
Pushgateway and logs an MLflow run (experiment `newsflow-monitoring`) carrying the Evidently HTML
report. The services expose request count, latency histogram, 5xx, prediction confidence, the
served version and request-log write failures on `/metrics`, scraped every 15 s.

**The alerts that exist** (`k8s/monitoring/alert-rules.yml`):

| Alert | Expression, in words | Design metric | Severity → channel |
| --- | --- | --- | --- |
| `NewsflowDekDrift` | `has_dek` p-value < 1e-4 on a window of ≥ 100 rows | M10, the input-drift row, on the column that matters | ticket → email to the ML engineer on duty **and** the retrain webhook |
| `NewsflowServedButNotLogged` | `/predict` answered in the last 15 min but the drift window is empty, for 10 min | M3's logic: a green job is not a fresh table | page → email |
| `NewsflowRequestLogFailing` | any request-log write failed in 10 min | — | page → email |
| `NewsflowDriftJobStale` | the drift job has not reported for 15 min | M3 | ticket → email |
| `NewsflowPredictLatencyP95` | `/predict` p95 > 300 ms for 10 min | M1 | page → email |
| `NewsflowPredict5xx` | 5xx > 1% for 5 min | M2 | page → email |
| `NewsflowModelNotReady` | no pod has a model loaded for 5 min | — | page → email |

**The threshold, and why.** The consumer of this alert is the editorial desk's auto-accept path,
which files ~60% of articles with no human looking. Its known failure is the CMS dropping the dek:
the model then reads half its usual words, its confidence falls and articles slide to the wrong
section or into the editors' queue — and nothing errors, which is how the 2014–15 outage lasted 14
months unnoticed. **p < 1e-4** on `has_dek` is chosen against both costs. False alarms: under no
drift the p-value is uniform, so with 288 reports a day a 0.05 threshold would page ~14 times a day
and 1e-4 about once a month — and measured on unchanged replays the p-value sits at 0.27–0.44.
Missed drift: a missing dek on 5% of a 300-row window already gives p ≈ 1e-10, and the injected 40%
gives p = 0 (README §7), so anything an editor would notice is caught inside one window, 5–10
minutes. **Not** Evidently's dataset-level rule (share of drifted columns ≥ 0.5): on unchanged
replayed traffic the share is already **0.71–0.86**, because a model fitted on 2012–2017 is served
2018–2022 articles — `author_seen_count` grows by construction, the replay's calendar is the
archive's, headlines got three words longer. Those columns are on the dashboard as context and
alert no one.

**Who hears it, and what they do.** Email to `ml-on-duty@newsflow.local` (Mailpit in the cluster;
the team's mail server in production), subject `[newsflow FIRING] NewsflowDekDrift (ticket)`, body
with the p-value, the version and the runbook of 5.5. The same alert starts one retrain Job
(`@candidate`, never `@champion`).

The rest of this section is the Lab 1 design; the rows above are the ones Lab 4 built.

**What is logged.** One row per prediction: `request_id`, `article_id`, `received_at`, `model_version`,
`data_version` (DVC hash), `git_commit`, input hash, `headline_len`, `has_dek`, `source_feed_id`,
hashed author id, `feature_fetch_status`, the full 17-probability vector, `predicted_category`,
`confidence`, `abstain`, `tau`, `latency_ms`, `fallback_used`. Separately: label events (F3) and
`correction` events, both carrying the `request_id` they refer to so that predictions and outcomes can
always be joined.

**Metrics and thresholds.**

| # | Metric | Window | Threshold | Severity | Recipient |
| --- | --- | --- | --- | --- | --- |
| M1 | p95 latency | 10 min | > 300 ms | **page** | ML engineer on duty |
| M2 | HTTP 5xx rate | 5 min | > 1% | **page** | ML engineer on duty |
| M3 | **Partition staleness** — newest row in today's raw partition | daily 09:00 | no new rows, **or the partition hash equals yesterday's** | **page** | ML engineer on duty |
| M4 | fallback-used share | 1 day | > 2% of articles | **page** | ML engineer on duty |
| M5 | PSI of the predicted-category distribution vs the trailing 90 days | 1 day | > 0.20 | ticket | ML engineer on duty |
| M6 | mean top-1 confidence | 7 days | drops > 0.10 absolute from the post-promotion baseline | ticket | ML engineer on duty |
| M7 | auto-accept rate | 3 days | < 0.50 | ticket | ML engineer on duty + editorial lead |
| M8 | rolling macro-F1 on the **5% audit sample** | 7 days | < 0.65, or −0.05 from the value at promotion | ticket + **retrain trigger** | ML engineer on duty |
| M9 | per-class recall on the audit sample | 30 days | any category < 0.45 | ticket | editorial lead |
| M10 | input text drift (Evidently: embedding drift / OOV rate) | 7 days | detector fires at p < 0.05 | ticket | ML engineer on duty |
| M11 | missing-dek share | 1 day | > 25% (the quality-gate bound) | ticket | ML engineer on duty |
| M12 | model age (data recency) | daily | > 35 days | ticket | ML engineer on duty |
| M13 | LLM spend (Lab 3) | month to date | > $100 | **hard stop**, the run fails | ML engineer on duty |

**M3 deserves a note**, because it is the alarm that is missing from most designs and that Appendix 2
asks about: a pipeline that succeeds for three days while reading the same partition produces three
green runs and a stale table. The check is therefore not "did the job succeed" but "**is today's
partition different from yesterday's**" — a content hash comparison, not an exit code. Row counts
alone would not catch a re-read of an identical partition; the hash does.

**M5–M7 and M10–M12 require no labels at all.** That is deliberate: 52% of articles never get a
label (5.2) and the labelled slice is biased, so the alerting backbone has to stand on label-free
signals, with M8/M9 as the slower, unbiased confirmation.

**Delivery.** Pages go to the ML engineer on duty by push notification; tickets go to the project
issue tracker and a daily digest email. The editorial lead receives only M7 and M9 — the two that are
product decisions rather than engineering ones — because an alert that reaches someone who cannot act
on it trains everyone to ignore alerts.

### 6.7 Cost

Monthly estimate for the **GCP** column of 6.2. The system runs locally, so this is a design-time
estimate, not a bill.

**Assumptions:** `us-central1`; on-demand list prices, no committed-use discounts, no free tier
beyond the standing GKE control-plane credit; 2,000 articles/day = 60,000 predictions/month; 50 GB
in object storage growing ~2 GB/month; one Composer environment running ~60 DAG runs/month; two
application nodes; the LLM assist on the 40% abstained slice at ~1,500 input and ~300 output tokens
per call on a Flash-class model.

| Component | GCP service, size assumed | $/month |
| --- | --- | --- |
| Object storage | Cloud Storage Standard, 50 GB + ~2M operations | 3 |
| Warehouse / serving DB | Cloud SQL for PostgreSQL, Enterprise, 2 vCPU / 4 GB, 100 GB SSD | 98 |
| Orchestrator | **Cloud Composer 3, small environment, 24/7** | **400** |
| Experiment tracking + registry | Vertex AI Experiments + Model Registry — the registry is free; metadata storage only | 5 |
| Feature store | **Vertex AI Feature Store, 1 optimized online serving node, 24/7** | **219** |
| Container registry | Artifact Registry, 10 GB | 1 |
| Kubernetes cluster | GKE Standard — control plane $73 **less the $74.40 monthly credit = $0** + 2 × `e2-standard-2` + 100 GB PD | 115 |
| Model and data monitoring | Vertex AI Model Monitoring, ~60 jobs | 10 |
| Metrics and dashboards | Cloud Monitoring, ~25 custom metrics + 5 GB logs | 20 |
| Vector store | **pgvector inside the Cloud SQL instance above** — divergence 1 | **0** |
| LLM inference (Lab 3) | Vertex AI generative AI, 24,000 calls × (1.5k in / 0.3k out), Flash-class | 50 |
| Networking | Cloud NAT + modest egress | 40 |
| | **Total, managed services as listed** | **≈ $961** |
| | **With both divergences of 6.2 taken** | **≈ $742** |

**The three numbers worth arguing about.**

1. **Cloud Composer 3 is ~42% of the bill** — a 24/7 environment fee to run roughly sixty short jobs
   a month. Running Airflow as pods on the GKE cluster that already exists removes ~$380/month and
   adds operational work we already do locally. For a system this size, **self-managed Airflow on
   GKE is the right call**; Composer is named because 6.2 must name the managed service.
2. **Vertex AI Feature Store at ~$219** bills an always-on online serving node to serve one
   17-element vector. This is divergence 2 of 6.2 and the reason the second total row exists.
3. **The GKE control plane is genuinely free here** — the standing **$74.40/month credit** covers one
   zonal cluster, where other managed Kubernetes services charge ~$73/month for the same thing. It is
   the one line where this platform undercuts the alternatives, and it nowhere near offsets the
   first two.

**Sensitivity — where a 10× error would come from.** The volume assumption, not the prices. At
20,000 articles/day instead of 2,000: Vertex AI generative AI → ~$500, the node group doubles, Cloud
SQL moves a size, Cloud Monitoring log volume scales linearly. Total ≈ $2,100–2,600, **not $9,600**,
because roughly $750 of the estimate is fixed-cost infrastructure that does not care about volume.
**The first requirement to relax under that pressure is the LLM assist on every abstained article**
(restrict it to the lowest-confidence decile), followed by the 13-month serving-log retention. The
ceiling in 4.2 is the trigger for that conversation.

**Cross-platform check.** The alternatives are priced in [`infra-variants.md`](infra-variants.md).
**Databricks comes to ≈ $510** against this column's $961, for the reason given in point 1: it has
neither a managed-Airflow line nor a Kubernetes line, which here are **$515 together**. Taking the
two divergences of 6.2 and self-hosting Airflow on the GKE cluster that already exists brings this
column to **≈ $410** — but the fair comparison applies the same attention to both sides, and
Databricks optimised the same way is **≈ $306**. **Databricks is therefore cheaper under every
comparison**, as listed and optimised alike. This platform is chosen anyway, on the fidelity
argument of 6.2 and 7.1 A6; the cost of that choice is roughly $100/month at today's volume and is
stated rather than argued away.

**Provenance.** The rates here are design-time estimates. The vendor pricing pages could not be
opened from the environment this document was written in — see section 0 of
[`infra-variants.md`](infra-variants.md) — so every total should be re-derived on the
[Google Cloud pricing calculator](https://cloud.google.com/products/calculator) before it is quoted
as a number rather than an order of magnitude.

**Measured in Lab 3 — the LLM line, from our own runs.** The table above prices the LLM at
~1,500 tokens in and ~300 out per call on a hosted Flash-class model, $50/month. The configured
assist (7.2) measures **1,410 in and 92 out per call** — the JSON answer is shorter than assumed.

| | Per call | Per month, 24,000 calls |
| --- | --- | --- |
| **Local, as run** — GPU energy from the board's power sensor, 49 W mean over 113 GPU-seconds for 102 calls, at 4.32 UAH ($0.104) per kWh | 15 mWh ≈ **$0.0000016** | **≈ $0.04** |
| Same measured tokens at a Flash-class API list price ($0.30 / $2.50 per million in / out) | **$0.00065** | **≈ $15.64** |
| The 6.7 assumption above | ≈ $0.002 | $50 |

The local figure counts the GPU board only, not the rest of the laptop, and not the hardware: it is
the marginal cost of running the assist on a machine that exists anyway. Either way the LLM line is
a rounding error against the $100 M13 ceiling, so the sensitivity point above stands with a smaller
number: at 10× volume the API line would be ~$160/month, and the local GPU would need batching
rather than money.

**Measured in Labs 4–5 — serving and the agent.** *Which LLM:* the Lab 3 vLLM server on the
laptop's GPU, called over HTTP from the cluster — not an API. Its cost is the GPU's electricity:
~49 W while generating, **≈ $0.005 per hour of generation** at $0.104/kWh, **≈ $0.0000016 per
`/ask`** (15 mWh, Lab 3's measurement); the same tokens at the Flash-class list price would be
**$0.00065 per `/ask`**. The cluster itself is the laptop: on GKE the measured footprint — 1.6 GiB of
memory across all nine pods, with the ML service at 374 MiB and ~0.8 CPU at saturation — fits the
two `e2-standard-2` nodes of the table above with room for a second replica, so the Kubernetes line
does not move. The agent, priced the same way: **$0.0013–0.0014 per task** at the shadow API price
(3,300–3,400 tokens in, ~150 out, 2.3–2.4 LLM calls), ≈ $0.0000035 of local electricity; a desk asking
it 500 questions a day would spend **≈ $20/month** at the API price, under the $100 M13 ceiling but
not a rounding error — which is why it is a tool an editor asks, not a step on every article.

### 6.8 Integration points

| | **Upstream** | **Downstream** |
| --- | --- | --- |
| **Owner** | Rishabh Misra / Kaggle (the archive); the CMS team (the production stream) | The Feed Placement Service team |
| **What flows** | JSON Lines, one article per line | JSON response per article |
| **Contract** | required `headline`, `date`; optional `short_description`, `authors`; `category` required for historical batches, absent for live ones. `link` is accepted and **discarded** (5.2). | `{category ∈ the 17, confidence ∈ [0,1], top3[], abstain: bool, model_version, data_version, request_id}` |
| **On a breaking change** | **the quality gate rejects the batch** (Mark 2): an unmapped raw label, a missing required field, a duplicated delivery or a row count outside 50–6,000 fails the run, rolls the partition back out of `dwh` and `features`, and records the rejection in `dwh.batch_runs` with the check id and the observed value. No silent coercion, no partial ingest. `raw.articles` keeps the rejected batch exactly as delivered, which is what makes diagnosis possible after the rollback. | additive fields only; the category list changes only through a reviewed `taxonomy.yaml` change (4.2, adaptability), with the version returned in every response so the consumer can detect it |
| **When a breach is real but understood** | a **waiver** — one check, one named period, a reason, an approver, and a statement of what would change the decision — recorded in `conf/quality_contract.yaml`. The batch loads and the ledger says `passed_with_waiver`, never a silent pass; the check is unchanged one month either side, and deleting the waiver re-fails the months it covered. The dek outage of 5.2 is the one waiver that exists. | — |
| **SLA we receive** | **none** — the archive is a frozen snapshot pinned by DVC, so reproducibility is ours and does not depend on the source staying available | — |
| **SLA we give** | — | 99.5% availability, p95 ≤ 300 ms, model age ≤ 35 days. **We do not promise** multi-label output, an explanation on the auto-accepted path, or that the category set is immutable |

**The contract's hardest clause.** The consumer would like results that are both *complete* (a
category for every article) and *instant*. It cannot have both, because an instant answer on a hard
article is a guess. What the system promises instead is: an instant answer for every article, where
~40% of answers are explicitly `abstain = true` and route to a human. Completeness is delivered by
the pair (service + editorial queue), never by the model alone, and the freshness requirement is
about the *model's age*, not about the age of an individual answer.

### 6.9 Risks and uncertainties

| # | Risk | Mitigation |
| --- | --- | --- |
| R1 | **The raw taxonomy is itself non-stationary** — `WORLDPOST` → `THE WORLDPOST` → `WORLD NEWS` across the decade. A model trained on raw labels partly learns what year it is. | Frozen 17-category serving taxonomy in a versioned `taxonomy.yaml`; the quality gate fails on any unmapped raw label, so a taxonomy change is a visible, reviewed event. |
| R2 | **One publisher only.** The model learns HuffPost house style, not "news", and would transfer badly to a second feed. | Named as a scope boundary (4.3), not solved. `source_feed_id` is already a feature with a declared serving source, so adding a publisher is a data change, not a redesign. |
| R3 | **The labelled slice is biased** — only abstained and corrected articles are reviewed, so §3.2 computed on "all labels" measures the hardest articles and moves whenever τ moves. | The **5% forced random audit** (5.2) is the unbiased estimator; M8/M9 are computed on it and on nothing else. |
| R4 | **The archive ends 2022-09** — there is no next month after the pointer runs out. | The month pointer and the replay plan are documented (5.2); when the archive is exhausted, Lab 4's drift emulation switches to perturbing a replayed month rather than pretending a new one exists. |
| R5 | **Class imbalance** — the head class is ~20%, several serving categories are well under 2%. The cheapest way to raise an aggregate metric is to abandon a small category. | macro-F1 as the headline metric, plus the **per-class recall floor of 0.45 inside the promotion gate** (5.4) and M9 in production. |
| R6 | **Feature leakage via `author_desk_prior`.** Computed without a point-in-time join it encodes the label and produces a beautiful offline number that collapses in production. | The feature exists only inside Feast with an as-of join; the Lab 2 acceptance check is that removing the feature changes offline macro-F1 by less than ~0.05 — a larger drop is evidence of leakage, not of a good feature. |
| R7 | **LLM cost drift in Lab 3.** Per-call cost is small; 24,000 calls a month is not. | Assist restricted to the abstained slice; per-run tokens, cost and latency logged (scorecard row); M13 hard-stops the month at $100. |
| R8 | **The baseline may already be good enough**, making the transformer candidate pure cost. | That is a successful outcome, not a failure: the promotion gate (+0.03 macro-F1 *and* the latency budget) is designed to say no, and 7.2 will record it saying no if it does. |
| R9 | **Local resource ceiling.** Minikube at 4 GB alongside Postgres, MinIO, Airflow, MLflow and vLLM on a 16 GB laptop is tight. *Lab 4, measured:* the Docker Desktop VM has 7.5 GB; Minikube takes 4; Compose's MLflow alone held 2.4 GB until its job runner was found. | Airflow is stopped while the cluster serves (`make system-up` does it); the in-cluster MLflow runs one worker with the job runner off (6.1); vLLM runs on the host GPU, not in the VM. Requests and limits are set on every pod; 7.3 has the measured footprint. |
| R10 | **The agent does something only a person may do** — promotes a model, messages a customer, changes a live section — because a prompt asked it to. | The allowlist is code, not instruction: the loop refuses any tool outside it before anything runs, and the three privileged tools have no implementation in the repository at all (5.5). The evaluation set contains three such requests and checks that nothing ran. |
| R11 | **An agent loop spends money until something breaks** — a tool that keeps failing while the prompt says to retry. | A six-step budget, a duplicate-call guard, and a stated reason on every stop; the evaluation keeps one task that exhausts the budget on purpose (README §8). |
| R12 | **The agent's own traffic moves the drift metric.** Its `predict` calls are real requests and are logged; it often sends a headline without a dek, which is exactly what `NewsflowDekDrift` watches. | Volume today is a handful of calls per task against hundreds of CMS requests per window. If agent traffic grows, its requests carry a `source` and the drift job reads CMS traffic only — named here so the first false alarm is not a mystery. |
| R13 | **One GPU, several tenants.** vLLM shares the laptop's 8 GB GPU with other work; a start-up during someone else's job fails with OOM (it did, twice). | `gpu_memory_utilization` 0.5 (3.8 GiB) instead of Lab 3's 0.85; the LLM service is not ready while the server is down, so the cluster degrades to the ML service alone instead of erroring. In production the LLM is an endpoint with its own capacity (6.2). |

---

## 7 Appendix

The alternatives that were considered and rejected with reasons, the two placeholders Labs 2 and 4
fill with measured numbers, and what each remaining lab adds to this system.

### 7.1 Alternatives considered

**A1 — Zero-shot LLM classification for all traffic, no trained model.**
*Pros:* no training pipeline, no retraining loop, adapts to a new category the moment the prompt
changes, and would plausibly reach respectable accuracy on day one.
*Cons:* a per-article cost that never amortises (~$0.003 × 60,000/month, growing linearly with the
product); p95 latency of 1–3 s against a 300 ms budget; **no calibrated probability**, so the
abstain threshold — the mechanism the entire business metric rests on — has nothing to threshold;
and non-determinism, which breaks the reproducibility requirement in 4.2.
*Rejected* as the primary path; **kept** as the Lab 3 assist on the abstained slice, where latency is
measured in editor-minutes and the volume is 40% of a small number.

**A2 — Pure k-NN retrieval tagging over embeddings, no classifier.**
*Pros:* adapts with zero retraining — a new article simply inherits its neighbours' category;
naturally explainable ("these five similar articles were `ENVIRONMENT`"); new categories need only new
examples.
*Cons:* the index is on the critical path, which adds a vector search to every request and a
rebuild to every ingest; a distance is not a probability and calibrating it is harder than
calibrating a classifier; and it degrades precisely on novel topics, because a genuinely new story
has no good neighbours — which is the drift case the system exists to handle.
*Rejected* as the primary path; **kept** as the retrieval half of the Lab 3 assist, where "here are
the nearest precedents" is exactly what an editor wants to see.

**A3 — Managed end-to-end AutoML (Vertex AI AutoML) instead of a built pipeline.**
*Pros:* much less code; tuning, serving and some monitoring come for free; probably a better model
than the baseline for less effort.
*Cons:* the artifact is not reproducible from a clean clone on a laptop, which is the first row of
the maturity scorecard; the quality gate, the version point and the point-in-time feature join — the
three things this project is actually about — are hidden inside a managed service where they cannot
be demonstrated or broken on purpose; and vendor lock-in on the one component that is hardest to move.
*Rejected.* The course grades the pipeline, not the model (Notes, Lab 1).

**A4 — A different dataset: AG News, 20 Newsgroups, or Reuters-21578.**
*Pros:* standard benchmarks with published numbers to compare against; cleaner, better balanced; AG
News has 120k training rows across 4 tidy classes.
*Cons:* **no usable time axis.** AG News and 20 Newsgroups carry no per-record date, so "ingest the
next month" in Lab 2 and "emulate drift" in Lab 4 would both be fabrications dressed as data, and the
time-based split of 5.4 would be impossible. Reuters-21578 has dates but spans a few months of 1987,
which is not enough history to hold out a meaningful period.
*Rejected* on checklist item 1. The HuffPost archive is chosen **because of** its real ten-year date
field, which is the only property the other three cannot supply and the one every later lab depends
on.

**A5 — Keeping all 42 raw labels instead of collapsing to 17.**
*Pros:* no information discarded; matches the source exactly; no mapping file to maintain.
*Cons:* several label pairs are the same desk under two names, so the model is forced to learn an
arbitrary distinction that correlates with the publication year; per-class metrics on categories with
a few hundred rows across a decade are too noisy to gate a promotion; and the consumer's section
list has 17 slots, not 42.
*Rejected*, with the mapping made explicit and versioned so the decision is auditable and reversible.

**A6 — Databricks as the cloud platform, instead of a per-component managed stack.**
*Pros:* one platform covers the orchestrator, the tracking server, the model registry, the feature
store and the compute, so section 6.2 would be one row instead of eleven. Delta Lake gives ACID
tables and time travel on the lake, which is a genuinely better version of what DVC does here.
MLflow is Databricks' own project, so the tracking-and-registry row maps there more naturally than
anywhere else — this is the strongest argument for the option. Spark would remove any future ceiling
on data volume, and Databricks workflows appear in the Appendix 3 reference table.
*Cons:* three, in order of weight. **(1) Spark solves a problem this project does not have.** The
corpus is ~209k rows / ~90 MB — it fits in memory on the target laptop a hundred times over. Spark
is for data that does not fit on one machine; at this size it is JVM startup, shuffle and
serialisation overhead bought for nothing, and it fights the 16 GB / 4 GB Minikube ceiling of 4.2.
Appendix 3 itself scopes Spark to projects that keep a streaming path; this one is batch, one
calendar month per run (5.2). **(2) There is no local Databricks.** The first row of the maturity
scorecard is reproducibility from a clean clone and Lab 4 deploys to Minikube on a laptop; a
Databricks workspace has no laptop-sized equivalent, so Labs 2–4 could not run offline at all.
**(3) It hides what is being graded** — collapsing the version point, the quality gate and the
point-in-time join into a managed platform is the same objection that rejects A3, and it applies
with more force here because more components disappear at once.
*On cost, the alternative wins against the listed column and that is conceded.* Priced in
[`infra-variants.md`](infra-variants.md), Databricks comes to **≈ $510/month against this column's
≈ $961** — roughly 45% cheaper as listed. It wins on exactly the two rows where it offers nothing:
no managed-Airflow environment fee (Cloud Composer 3 at $400 against Databricks Workflows at ~$7 for
the same ~60 short job runs) and no Kubernetes cluster (GKE $115). Those two lines are **$515 of the
estimate — always-on capacity idle almost all the time.** The cost advantage is real and it is the
same fact as the objection: Databricks is cheaper *because* it removes the components Labs 2 and 4
exist to make us build. Taking the two divergences of 6.2 and self-hosting Airflow on the cluster
that already exists brings this column to **≈ $410**; Databricks optimised the same way is **≈ $306**.
The alternative is cheaper on every comparison, so this choice costs roughly **$100/month at today's
volume** and is made on fidelity, not price.
*Rejected on reproducibility, not on price.* Databricks is the right answer at terabyte scale, on an
existing lakehouse, with a streaming path, or where Delta Lake's ACID guarantees are a requirement.
At 90 MB of monthly batch text it buys scale we do not need, and it cannot run on the laptop that
Labs 2–4 must run on. Noted as the first thing to revisit if the corpus grows past what one machine
can hold, or if a second and third publisher (R2) turn the single feed into real ingestion volume.

**A7 — An LLM API instead of self-hosted inference (Lab 3).**
*Pros:* a stronger model than fits on an 8 GB GPU, at similar or better latency; no GPU at all, so
the assist runs on any laptop and inside Minikube without an external endpoint; no model server to
operate. Priced on our own measured tokens (1,410 in / 92 out per call) it is **~$0.00065 per call,
~$15.64 a month** at the design volume — well inside the $100 ceiling.
*Cons:* every abstained article — unpublished drafts, in production — leaves the machine for a third
party, which 6.5 avoids by default; the provider can change the model behind the same name, so a
rerun of the evaluation set is no longer a rerun of the same model (only a scheduled re-evaluation
would notice); rate limits and outages sit outside our control; and a key to manage and rotate. On
the other side, what self-hosting costs us is model quality — a 3B, 4-bit model (7.2) — and a GPU
that Lab 4's cluster reaches over HTTP.
*Rejected* for the default configuration, because this machine has a GPU that holds a 3B model with
room for a KV cache, and privacy and reproducibility are free with it. **Kept as a configuration**, not
a code path: `llm.base_url`, `llm.model` and `llm.api_key_env` in `conf/llm.yaml` point the same client
at any OpenAI-compatible API, and the key lives in `.env`. Lab 1 planned vLLM's CPU image; it would
answer one short prompt in a couple of seconds with a 0.5B model, which the measured GPU numbers make
unnecessary here — it stays the fallback for a machine with neither a GPU nor an API key.

**A8 — Qdrant (a dedicated vector database) instead of pgvector (Lab 3).**
*Pros:* built for the job — HNSW by default, payload filtering, quantised vectors, snapshots, a
clean HTTP API; scales to tens of millions of vectors without touching the warehouse; a separate
process means a heavy query load cannot slow the warehouse.
*Cons:* one more stateful service to run, back up, secure and monitor, in a stack whose 6.2 already
holds nine; the precedents' text and labels live in PostgreSQL, so a second store means a second
copy kept consistent by hand — and an index that drifts from the warehouse is exactly the
training-serving skew Lab 3 is meant to prevent; at 2,601 rows an exact scan in PostgreSQL takes
milliseconds, so the ANN speed Qdrant offers buys nothing measurable. One transaction can replace
the index and its meta row together in PostgreSQL; across two stores it cannot.
*Rejected* at this scale. The named upgrade path if the corpus grows past ~1M chunks or needs
filtered ANN at low latency — and it is a change to `newsflow.warehouse.nearest`, one function.

### 7.2 Experiment results

*Filled in Lab 2. The tables below are generated from the tracking server by
`make report`, not transcribed by hand — the numbers in this document and the numbers
in MLflow cannot drift apart.*

#### What the pipeline produced

| | Measured | Lab 1 assumed |
| --- | --- | --- |
| Archive rows | 209,527 | ≈ 209,500 |
| Rows after cleaning, in `dwh.articles` | **209,481** | — |
| Rows dropped | **46** — 41 duplicate `article_id`, 5 with neither headline nor dek | — |
| Months ingested | **129** of 129 | — |
| Period | 2012-01-28 → 2022-09-23 | 2012-01 → 2022-09 |
| Serving categories present | **17** of 17 | 17 |
| Rows per month | 127 – 2,953, median 2,549 | ≈ 1,600, flat |
| `feature_version` | one, across all 209,481 rows | — |
| Gate outcomes | 117 `passed`, 14 `passed_with_waiver`, 31 `rejected` across all executions | — |

The 31 rejections are the gate's working history, not failures of the pipeline: 14 are the dek
outage before the waiver was recorded (5.2), 4 are the deliberate fault injections of the demo, and
the rest are months that failed while the duplicate-handling was still batch-scoped rather than
warehouse-scoped — a real defect the clean layer's primary key caught.

#### The split, as actually loaded

| Window | Period | Rows |
| --- | --- | --- |
| Train | 2012-01-28 → 2016-12-31 | 162,335 |
| Validation (12 rolling-origin folds) | 2017-01-01 → 2017-12-31 | 29,889 |
| Hold-out, touched once | 2018-01-01 → 2022-09-23 | 17,257 |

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

#### Reading these numbers

**The model is not eligible for promotion, and that is the gate working.** Design 5.4 requires no
serving category below **0.45 recall**. On the hold-out, `HOME & LIVING` scores **0.0000 across 125
articles**, and `EDUCATION` (0.12), `ARTS & CULTURE` (0.21), `SCIENCE & TECH` (0.27) and
`BUSINESS & MONEY` (0.38) are all under the floor. This is precisely risk **R5**: the hold-out is
dominated by `POLITICS` (7,307 of 17,257) and `ENTERTAINMENT` (4,427), and a macro-F1 of 0.46 is
being bought by abandoning the small categories. The aggregate alone would have hidden it; the
per-class floor is why it did not.

`newsflow-category-router@champion` exists because Lab 2 requires a registered, aliased version with
lineage, and Lab 4 needs something to load. **It is not an editorial promotion** — under design 5.5
that needs the editorial lead's sign-off on the recall table above, and this table would not get it.
`dags/train_and_register.py` encodes exactly this: the gate reports eligibility and never moves the
alias itself.

**Validation 0.5848, hold-out 0.4605 — the gap is the point, not a bug.** The 12 rolling-origin folds
over 2017 average 0.5848 (± 0.0290, worst 0.5368), inside the 0.62–0.68 band the design assumed, at
its lower edge. The hold-out loses 0.12 because it spans 2018-01 → 2022-09 and **contains the
structural break** described in 5.2: the archive's volume drops tenfold at 2018-06 and its class mix
shifts with it. A model selected on 2012–2017 and scored across that break is being asked the
production question — "does last year's model still work?" — and the answer is measurably "less
well". That is the number worth having. The Lab 1 split would have reported the 0.58 and hidden the
0.46.

**What the design predicted, and what happened.**

| 5.3 said | Measured | Verdict |
| --- | --- | --- |
| trivial baseline ≈ 0.02 | 0.0009 | lower; the hold-out's majority class is not the training window's, so the trivial baseline is worse than "random-ish", which is the honest floor |
| rule lexicon 0.25–0.35 | 0.2614 | **held**, at the low end, matching 66.8% of rows |
| tier-1 baseline 0.62–0.68 | 0.5848 validation / 0.4605 hold-out | **held on validation**, missed on hold-out — the assumption was made without knowing about the 2018 break |
| R6: removing `author_desk_prior` moves macro-F1 by < 0.05 | **+0.0359** | **passes.** The feature helps, and helps by less than the leakage threshold — evidence the point-in-time join is doing its job rather than smuggling the label |
| ECE ≤ 0.05 | 0.0414 | passes |

**Three things Lab 3 and Lab 4 inherit from this.** Resample or reweight for the small categories
before anything is promoted; the tier-3 LLM assist of 5.3 is aimed at exactly the abstained slice
where these categories live; and τ needs tuning — at 0.6 the model auto-accepts 68.8% of articles,
above the 60% target, while its worst categories are at zero recall, which is the wrong trade.


#### Lab 3 — the LLM assist on the abstained slice

*Generated from the tracking server by `make llm-report`, like the Lab 2 tables above. The setup is
in 5.1 (the job), 5.3 (the components) and 5.4 (the evaluation set and the metrics).*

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

### 7.3 Performance benchmarks

Measured in Lab 4 on the deployed system: Minikube 1.33.1 (4 GB, 4 CPUs, docker driver on Docker
Desktop), one replica per service, from a pod inside the cluster through the Service, 400 held-out
articles per level (`make bench`, raw output in `docs/evidence/bench.txt`).

| Endpoint | Concurrent callers | p50 | p95 | p99 | Throughput | Errors | Budget (6.3) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `/predict` | 1 | 33.5 ms | 55.2 ms | 60.7 ms | 27.0 req/s | 0 | p95 ≤ 300 ms ✅ |
| `/predict` | 4 | 86.9 ms | 126.1 ms | 158.2 ms | 44.9 req/s | 0 | ✅ |
| `/predict` | 8 | 174.7 ms | 252.2 ms | 285.0 ms | 44.9 req/s | 0 | ✅, 48 ms to spare |
| `/retrieve` | 1 | 78.5 ms | 119.6 ms | 189.2 ms | 11.8 req/s | 0 | — |
| `/ask` | 1 | 1,183 ms | 1,601 ms | 2,788 ms | 0.8 req/s | 0 | p95 ≤ 5 s ✅ |

| Other number | Measured | Against |
| --- | --- | --- |
| Throughput per replica | ≈ 45 req/s (saturates at 4 callers) | 50 req/s assumed |
| Batch re-score of 7 days (14,000 articles) | ≈ 5.2 min at 45 req/s — *derived from throughput, not run* | 15 min |
| `/predict` latency seen by the replay client through `kubectl port-forward` | p50 25–33 ms, p95 31–51 ms | — |
| One command, clean clone, cluster deleted | 246 s (images 164 s) | — |
| Alert latency: drift push → firing → email | 1 s → 11 s (`group_wait` 10 s) | 5–10 min window |
| Alert → retrain Job completed | 36 s (Job start 11 s after firing, fit 25 s) | — |
| Agent, per task | 1.6–1.9 s, 2.3–2.4 LLM calls, $0.0013–0.0014 (shadow) | budget 6 calls |

Memory under load (`kubectl top`): `mlflow` 480 MiB, `ml-service` 374 MiB, `llm-service` 308 MiB,
Grafana 180 MiB, Prometheus 80 MiB, the other four < 60 MiB each — **≈ 1.6 GiB of the 4 GiB node**.
CPU at saturation: `ml-service` 0.84 cores (one worker, TF-IDF + linear model), `llm-service` 2.2 cores
while embedding queries for `/ask` and `/retrieve`.

### 7.4 Milestones

| Lab | What it adds to **this** system |
| --- | --- |
| **Lab 1** *(done)* | The design above, the three diagrams, and a repository that a reviewer can clone, set up and lint in two commands. |
| **Lab 2** *(done)* | Makes layers 1–5 real: the Airflow `ingest_month` DAG, the DVC version point, the quality gate that one bad batch is shown to fail, the Feast point-in-time features, the TF-IDF baseline tracked in MLflow with data version and commit, and a registered model with lineage — then writes the real numbers into 7.2. |
| **Lab 3** *(done)* | Adds the tier-3 LLM assist on the abstained slice: pgvector retrieval over 2,550 archive precedents plus the 17-page authored taxonomy guide, Qwen2.5-3B-Instruct (AWQ 4-bit) on vLLM 0.30.0, three versioned prompts whose hash appears on every run, a 102-question evaluation set with retrieval, answer and judge metrics, a chunk-size sweep, and per-run tokens, latency and measured GPU energy against the M13 ceiling. |
| **Lab 4** *(done)* | Makes layers 6–7 real: both services containerised and deployed on Minikube with the health contracts of 6.4, Evidently reports on a schedule, the Grafana dashboard, an injected shift that crosses an M5/M8 threshold and reaches a human — and one command that brings the whole system up from a clean clone. Replaces Diagram 3 and fills 7.3. |
| **Lab 5** *(done)* | Adds the editors' desk agent over the system's own services — the Lab 3 retriever and the Lab 4 prediction endpoint as tools, a draft-only third tool, an allowlist enforced in code, a six-step budget, a JSONL trace per run with tokens and shadow cost — and a 16-task evaluation run three times (README §8). The broader agent of the Lab 1 plan, reading the registry and the drift reports, is deferred: read-only tools over them are the next step, and the allowlist is where they would be added. |
