"""The alert-triggered action (Lab 4 stretch): retrain on the current window, register a candidate.

    python -m newsflow.monitoring.retrain --alert NewsflowDekDrift --fingerprint <fp>

Started by `newsflow.monitoring.trigger` as a Kubernetes Job when Alertmanager fires an
alert labelled `action="retrain"` — never by hand in the demonstration, so "one run
started by the alert" is checkable from the Job's owner, its name (the alert's
fingerprint) and the tags on the version it registers.

What it does:

1. **training data** — the most recent labelled warehouse window
   (NEWSFLOW_RETRAIN_SINCE … the start of the hold-out) plus every request-log row whose
   label has arrived in the last NEWSFLOW_RETRAIN_WINDOW_H hours: the current window,
   drifted rows included, with the editors' categories;
2. **the same estimator** as the champion (`newsflow.model.build_pipeline` + Platt
   calibration on the most recent 10 %), so the candidate differs in data only;
3. **a comparison a human can act on** — candidate and champion scored on the same
   most recent 20 % of the labelled current window, which the candidate did not train on;
4. **register with alias `candidate`**, tagged with the alert, its fingerprint, the
   window and both scores; build the candidate's own drift reference.

It never moves `@champion`. Design 5.5: a promotion is approved by the editorial lead on
the per-class recall table, because which categories may lose recall is a product
decision. An alert may start work; it may not ship it.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd

from newsflow import dataset
from newsflow.config import MLFLOW_EXPERIMENT, MLFLOW_TRACKING_URI, RANDOM_SEED, REGISTERED_MODEL
from newsflow.metrics import macro_f1, per_class_recall
from newsflow.model import build_pipeline, calibrate
from newsflow.monitoring import columns
from newsflow.taxonomy import serving_categories

SINCE = os.environ.get("NEWSFLOW_RETRAIN_SINCE", "2017-01-01")
UNTIL = os.environ.get("NEWSFLOW_RETRAIN_UNTIL", "2018-01-01")
WINDOW_H = int(os.environ.get("NEWSFLOW_RETRAIN_WINDOW_H", "24"))
COMPARE_SHARE = 0.2
CANDIDATE_ALIAS = "candidate"


def labelled_window(hours: int) -> pd.DataFrame:
    """Request-log rows whose label has arrived, as a training frame."""
    from newsflow.warehouse import fetch_dicts

    rows = fetch_dicts(
        """
        SELECT received_at AS event_ts, model_text, text_len_words, author_seen_count,
               publish_dow, publish_month, has_dek, author_desk_prior, label_category
          FROM monitoring.prediction_log
         WHERE label_category IS NOT NULL
           AND received_at >= now() - make_interval(hours => %(h)s)
         ORDER BY received_at
        """,
        {"h": hours},
    )
    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame
    frame["event_ts"] = pd.to_datetime(frame["event_ts"], utc=True).dt.tz_localize(None)
    priors = pd.DataFrame(
        frame.pop("author_desk_prior").tolist(), columns=dataset.PRIOR_COLUMNS, index=frame.index
    ).astype("float32")
    return pd.concat([frame, priors], axis=1)


def main(argv: list[str] | None = None) -> int:
    import mlflow
    from mlflow.models import infer_signature
    from mlflow.tracking import MlflowClient

    from newsflow.monitoring import reference

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--alert", default="manual")
    parser.add_argument("--fingerprint", default="manual")
    args = parser.parse_args(argv)

    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    client = MlflowClient()
    champion = client.get_model_version_by_alias(REGISTERED_MODEL, "champion")

    recent = dataset.load(since=date.fromisoformat(SINCE), until=date.fromisoformat(UNTIL))
    window = labelled_window(WINDOW_H)
    if len(window) < 50:
        print(f"only {len(window)} labelled rows in the last {WINDOW_H} h: nothing to retrain on")
        return 1
    cut = int(len(window) * (1 - COMPARE_SHARE))
    window_train, compare = window.iloc[:cut], window.iloc[cut:]

    fitted = pd.concat([recent, window_train], ignore_index=True).sort_values("event_ts")
    calib_cut = int(len(fitted) * 0.9)
    core, calibration = fitted.iloc[:calib_cut], fitted.iloc[calib_cut:]
    print(
        f"training on {len(core)} rows, calibrating on {len(calibration)}, "
        f"comparing on {len(compare)}"
    )

    pipeline = build_pipeline()
    pipeline.fit(core[dataset.FEATURE_COLUMNS], core[dataset.LABEL_COLUMN])
    candidate = calibrate(
        pipeline, calibration[dataset.FEATURE_COLUMNS], calibration[dataset.LABEL_COLUMN]
    )
    champion_model = mlflow.sklearn.load_model(f"models:/{REGISTERED_MODEL}/{champion.version}")

    truth = compare[dataset.LABEL_COLUMN]
    scores = {
        "macro_f1_candidate_on_window": macro_f1(truth, candidate.predict(compare)),
        "macro_f1_champion_on_window": macro_f1(truth, champion_model.predict(compare)),
    }
    recall = per_class_recall(truth, candidate.predict(compare), serving_categories()).merge(
        per_class_recall(truth, champion_model.predict(compare), serving_categories()),
        on="category",
        suffixes=("_candidate", "_champion"),
    )

    commit = os.environ.get("NEWSFLOW_IMAGE_COMMIT", "unknown")
    started = datetime.now(UTC).isoformat()
    trigger_tags = {
        "trigger": "alert",
        "trigger_alert": args.alert,
        "trigger_fingerprint": args.fingerprint,
        "trigger_job": os.environ.get("HOSTNAME", "local"),
        "git_commit": commit,
        "data_version": champion.tags.get("data_version", "unknown"),
        "feature_version": str(recent["feature_version"].iloc[-1]),
        "retrain_window": f"warehouse {SINCE}..{UNTIL} + request log last {WINDOW_H}h",
        "retrained_from_champion": str(champion.version),
    }
    mlflow.set_experiment(MLFLOW_EXPERIMENT)
    with mlflow.start_run(run_name="retrain-on-alert") as run:
        mlflow.set_tags(trigger_tags | {"tier": "1-retrain-candidate"})
        mlflow.log_params(
            {
                "rows_warehouse": len(recent),
                "rows_window_train": len(window_train),
                "rows_compare": len(compare),
                "seed": RANDOM_SEED,
            }
        )
        mlflow.log_metrics(scores)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "per_class_recall_candidate_vs_champion.csv"
            recall.to_csv(path, index=False)
            mlflow.log_artifact(str(path))
        example = compare[dataset.FEATURE_COLUMNS].head(3)
        mlflow.sklearn.log_model(
            sk_model=candidate,
            name="model",
            signature=infer_signature(example, candidate.predict(example)),
            input_example=example,
            registered_model_name=REGISTERED_MODEL,
            serialization_format="cloudpickle",
        )
        run_id = run.info.run_id

    version = next(
        v for v in client.search_model_versions(f"name='{REGISTERED_MODEL}'") if v.run_id == run_id
    )
    for key, value in (trigger_tags | {"registered_at": started}).items():
        client.set_model_version_tag(REGISTERED_MODEL, version.version, key, value)
    client.set_model_version_tag(
        REGISTERED_MODEL, version.version, "promotion", "pending human approval (design 5.5)"
    )
    client.set_registered_model_alias(REGISTERED_MODEL, CANDIDATE_ALIAS, version.version)

    ref = recent.sample(n=min(columns.REFERENCE_ROWS, len(recent)), random_state=RANDOM_SEED)
    reference.log_reference(
        client,
        client.get_model_version(REGISTERED_MODEL, version.version),
        candidate,
        ref,
        {"window_from": SINCE, "window_until": UNTIL, "seed": RANDOM_SEED},
    )
    print(
        json.dumps(
            {
                "registered": f"{REGISTERED_MODEL} v{version.version} @{CANDIDATE_ALIAS}",
                "champion_untouched": f"v{champion.version}",
                **scores,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
