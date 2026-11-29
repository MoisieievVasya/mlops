"""The scheduled drift job: reference window vs current window → Pushgateway.

    python -m newsflow.monitoring.drift            # what the CronJob runs

One run, top to bottom:

1. resolve the served version (`@champion`) and download *its* reference window;
2. read the current window from monitoring.prediction_log — the rows that version
   served in the last NEWSFLOW_DRIFT_WINDOW_MIN minutes, and nothing else;
3. Evidently's DataDriftPreset, one named test per column (columns.METHOD);
4. quality on the rows of the window whose labels have arrived (macro-F1, accuracy);
5. push everything to the Pushgateway as one group, replacing the previous push, and
   log the run (metrics + the Evidently HTML report) to MLflow, experiment
   `newsflow-monitoring`.

**A green job is not a fresh table.** The job always pushes how many rows the window
held and how old the newest one is, *before* deciding whether there is enough to test.
An empty window is a successful run with `window_rows 0` — which an alert reads —
not a crash that a dashboard shows as "last run: OK".

When the window is too small to test, the drift series are *not* pushed, and because a
push replaces its group, the previous window's p-values disappear rather than linger
as if they described the present.
"""

from __future__ import annotations

import logging
import os
import sys
import tempfile
import time
import warnings
from pathlib import Path
from typing import Any

import pandas as pd

from newsflow.config import MLFLOW_TRACKING_URI, REGISTERED_MODEL
from newsflow.monitoring import columns

log = logging.getLogger("newsflow.drift")

WINDOW_MIN = int(os.environ.get("NEWSFLOW_DRIFT_WINDOW_MIN", "10"))
MIN_ROWS = int(os.environ.get("NEWSFLOW_DRIFT_MIN_ROWS", "100"))
MIN_LABELLED = int(os.environ.get("NEWSFLOW_QUALITY_MIN_LABELLED", "50"))
PUSHGATEWAY = os.environ.get("NEWSFLOW_PUSHGATEWAY", "http://pushgateway:9091")
ALIAS = os.environ.get("NEWSFLOW_MODEL_ALIAS", "champion")
MONITORING_EXPERIMENT = os.environ.get("NEWSFLOW_MONITORING_EXPERIMENT", "newsflow-monitoring")
JOB = "newsflow_drift"


def current_window(model_version: str, minutes: int) -> pd.DataFrame:
    from newsflow.warehouse import fetch_dicts

    rows = fetch_dicts(
        """
        SELECT received_at, text_len_words, author_seen_count, has_dek, publish_dow,
               publish_month, predicted_category, confidence, label_category
          FROM monitoring.prediction_log
         WHERE received_at >= now() - make_interval(mins => %(m)s)
           AND model_version = %(v)s
         ORDER BY received_at
        """,
        {"m": minutes, "v": model_version},
    )
    return pd.DataFrame(rows)


def window_stats(model_version: str, minutes: int) -> dict[str, float]:
    """Rows in the window, the newest row's age, and rows other versions served."""
    from newsflow.warehouse import fetch_all

    ((rows, newest_age, others),) = fetch_all(
        """
        SELECT count(*) FILTER (WHERE model_version = %(v)s),
               extract(epoch FROM now() - max(received_at)),
               count(*) FILTER (WHERE model_version <> %(v)s)
          FROM monitoring.prediction_log
         WHERE received_at >= now() - make_interval(mins => %(m)s)
        """,
        {"m": minutes, "v": model_version},
    )
    if newest_age is None:  # empty window: the age of the newest row anywhere
        ((newest_age,),) = fetch_all(
            "SELECT extract(epoch FROM now() - max(received_at)) FROM monitoring.prediction_log"
        )
    return {
        "window_rows": float(rows),
        "newest_row_age_seconds": float(newest_age) if newest_age is not None else float("nan"),
        "window_rows_other_versions": float(others),
    }


def _prepare(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame[columns.MONITORED].copy()
    for name in columns.NUMERIC:
        out[name] = pd.to_numeric(out[name], errors="coerce").astype("float64")
    for name in columns.CATEGORICAL:
        out[name] = out[name].astype(str)
    return out


def drift_report(reference: pd.DataFrame, current: pd.DataFrame):
    """Evidently DataDriftPreset with a named test per column. Returns (scores, snapshot)."""
    from evidently import DataDefinition, Dataset, Report
    from evidently.presets import DataDriftPreset

    definition = DataDefinition(
        numerical_columns=columns.NUMERIC, categorical_columns=columns.CATEGORICAL
    )
    report = Report(
        [
            DataDriftPreset(
                columns=columns.MONITORED,
                per_column_method=columns.METHOD,
                threshold=columns.COLUMN_P_THRESHOLD,
            )
        ]
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        snapshot = report.run(
            Dataset.from_pandas(_prepare(current), data_definition=definition),
            Dataset.from_pandas(_prepare(reference), data_definition=definition),
        )
    scores: dict[str, float] = {}
    share = float("nan")
    for metric in snapshot.dict()["metrics"]:
        config = metric["config"]
        if config["type"].endswith("ValueDrift"):
            scores[config["column"]] = float(metric["value"])
        elif config["type"].endswith("DriftedColumnsCount"):
            share = float(metric["value"]["share"])
    return scores, share, snapshot


def quality(current: pd.DataFrame) -> dict[str, float]:
    from sklearn.metrics import accuracy_score, f1_score

    labelled = current.dropna(subset=["label_category"])
    out = {"labelled_rows": float(len(labelled))}
    if len(labelled) >= MIN_LABELLED:
        y, p = labelled["label_category"], labelled["predicted_category"]
        out["macro_f1"] = float(f1_score(y, p, average="macro", zero_division=0))
        out["accuracy"] = float(accuracy_score(y, p))
    return out


def push(model_version: str, values: dict[str, Any]) -> None:
    from prometheus_client import CollectorRegistry, Gauge, push_to_gateway

    registry = CollectorRegistry()

    def gauge(name: str, doc: str, value: float, **labels: str) -> None:
        g = Gauge(name, doc, list(labels), registry=registry)
        (g.labels(**labels) if labels else g).set(value)

    v = {"model_version": model_version}
    gauge("newsflow_drift_last_run_timestamp_seconds", "When the job last ran", time.time(), **v)
    gauge("newsflow_drift_window_minutes", "Current window length", WINDOW_MIN, **v)
    for key in ("window_rows", "newest_row_age_seconds", "window_rows_other_versions"):
        gauge(f"newsflow_drift_{key}", key.replace("_", " "), values[key], **v)
    if "scores" in values:
        g = Gauge(
            "newsflow_drift_pvalue",
            "Per-column drift test p-value, reference vs current window",
            ["column", "method", "kind", "model_version"],
            registry=registry,
        )
        for column, p in values["scores"].items():
            kind = "input" if column in columns.INPUTS else "prediction"
            g.labels(column, columns.METHOD[column], kind, model_version).set(p)
        gauge("newsflow_drift_share", "Share of drifted columns (p < 0.05)", values["share"], **v)
        gauge(
            "newsflow_drift_has_dek_share",
            "Share of window rows with a dek",
            values["has_dek_share"],
            **v,
        )
        gauge(
            "newsflow_drift_abstain_rate",
            "Share of window rows below tau",
            values["abstain_rate"],
            **v,
        )
        gauge(
            "newsflow_drift_reference_rows",
            "Rows in the reference window",
            values["reference_rows"],
            **v,
        )
    gauge(
        "newsflow_quality_labelled_rows",
        "Labelled rows in the window",
        values["labelled_rows"],
        **v,
    )
    for key in ("macro_f1", "accuracy"):
        if key in values:
            gauge(f"newsflow_quality_{key}", f"{key} on labelled window rows", values[key], **v)
    push_to_gateway(PUSHGATEWAY, job=JOB, registry=registry, timeout=10)


def run() -> dict[str, Any]:
    import mlflow
    from mlflow.tracking import MlflowClient

    from newsflow.monitoring.reference import TAG

    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    client = MlflowClient()
    version = client.get_model_version_by_alias(REGISTERED_MODEL, ALIAS)
    model_version = str(version.version)
    values: dict[str, Any] = window_stats(model_version, WINDOW_MIN)
    current = current_window(model_version, WINDOW_MIN)
    values.update(quality(current) if len(current) else {"labelled_rows": 0.0})

    tested = len(current) >= MIN_ROWS
    if tested:
        if TAG not in version.tags:
            raise RuntimeError(f"v{model_version} has no {TAG} tag: run `make reference`")
        with tempfile.TemporaryDirectory() as tmp:
            path = mlflow.artifacts.download_artifacts(version.tags[TAG], dst_path=tmp)
            reference = pd.read_parquet(path)
        scores, share, snapshot = drift_report(reference, current)
        values.update(
            scores=scores,
            share=share,
            has_dek_share=float(current["has_dek"].astype(bool).mean()),
            abstain_rate=float(
                (current["confidence"] < float(os.environ.get("NEWSFLOW_TAU", "0.6"))).mean()
            ),
            reference_rows=float(len(reference)),
        )
    push(model_version, values)

    mlflow.set_experiment(MONITORING_EXPERIMENT)
    with mlflow.start_run(run_name=f"drift-v{model_version}"):
        mlflow.set_tags(
            {
                "model_version": model_version,
                "window_minutes": WINDOW_MIN,
                "tested": tested,
                "image_commit": os.environ.get("NEWSFLOW_IMAGE_COMMIT", "unknown"),
            }
        )
        flat = {k: v for k, v in values.items() if isinstance(v, float) and v == v}
        flat.update({f"pvalue_{c}": p for c, p in values.get("scores", {}).items()})
        mlflow.log_metrics(flat)
        if tested:
            with tempfile.TemporaryDirectory() as tmp:
                html = Path(tmp) / "drift_report.html"
                snapshot.save_html(str(html))
                mlflow.log_artifact(str(html), "evidently")
    return values


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    values = run()
    scores = values.get("scores", {})
    print(
        f"window {WINDOW_MIN} min: {int(values['window_rows'])} rows, "
        f"labelled {int(values['labelled_rows'])}, "
        + (
            f"share drifted {values['share']:.2f} | "
            + " ".join(f"{c}={p:.2e}" for c, p in scores.items())
            if scores
            else f"fewer than {MIN_ROWS} rows: no drift test, window size pushed"
        ),
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
