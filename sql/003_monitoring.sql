-- newsflow — the request log of Lab 4 (design 6.6 "What is logged").
--
-- One row per prediction the ML service served: the features it scored, what it answered,
-- which model version answered and from which image. It is the *current window* of the
-- drift job: the job reads only this table, so a batch that was not sent through the
-- service cannot reach the drift report. Labels arrive later (F3: the editor's decision)
-- and are written onto the same row, which is what the quality metrics are computed from.
--
-- Applied by the ML service on start-up; idempotent.

CREATE SCHEMA IF NOT EXISTS monitoring;

CREATE TABLE IF NOT EXISTS monitoring.prediction_log (
    request_id          uuid        PRIMARY KEY,
    received_at         timestamptz NOT NULL DEFAULT now(),
    model_name          text        NOT NULL,
    model_version       text        NOT NULL,
    model_alias         text        NOT NULL,
    image_commit        text        NOT NULL,
    article_id          text,
    model_text          text        NOT NULL,
    text_len_words      integer     NOT NULL,
    has_dek             boolean     NOT NULL,
    publish_dow         smallint    NOT NULL,
    publish_month       smallint    NOT NULL,
    author_seen_count   integer     NOT NULL,
    author_desk_prior   real[]      NOT NULL,
    predicted_category  text        NOT NULL,
    confidence          real        NOT NULL,
    probabilities       real[]      NOT NULL,
    abstain             boolean     NOT NULL,
    tau                 real        NOT NULL,
    latency_ms          real        NOT NULL,
    label_category      text,
    labelled_at         timestamptz
);

CREATE INDEX IF NOT EXISTS prediction_log_received_at_idx
    ON monitoring.prediction_log (received_at);
