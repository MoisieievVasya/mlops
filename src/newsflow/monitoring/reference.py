"""Build the reference window for a registered version and store it on that version's run.

    make reference                 # for @champion
    make reference VERSION=3

The reference belongs to the model, not to the monitoring job: it is logged into the
version's own source run as `monitoring/reference.parquet` and the version is tagged
`drift_reference` with its URI. Promote another version and the drift job compares
against *that* version's reference without anyone editing a config — the same
"the alias is the deployment" rule the ML service follows.

The window: a seeded sample of the champion's validation year (columns.REFERENCE_*),
scored by the version itself, so the reference carries the prediction distribution
(predicted_category, confidence) as well as the inputs.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd

from newsflow import dataset, lineage
from newsflow.config import MLFLOW_TRACKING_URI, RANDOM_SEED, REGISTERED_MODEL
from newsflow.monitoring import columns

ARTIFACT_DIR = "monitoring"
ARTIFACT_FILE = "reference.parquet"
TAG = "drift_reference"


def score(model, frame: pd.DataFrame) -> pd.DataFrame:
    """The monitored columns of `frame`, plus the model's own answer on each row."""
    proba = model.predict_proba(frame[dataset.FEATURE_COLUMNS])
    out = frame[columns.INPUTS].copy()
    out["predicted_category"] = model.classes_[proba.argmax(axis=1)]
    out["confidence"] = proba.max(axis=1)
    return out.reset_index(drop=True)


def log_reference(client, version, model, frame: pd.DataFrame, window: dict) -> str:
    """Score `frame` with `model`, log it on the version's run, tag the version."""
    reference = score(model, frame)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / ARTIFACT_FILE
        reference.to_parquet(path, index=False)
        meta = {
            **window,
            "rows": len(reference),
            "model_version": str(version.version),
            "built_at": datetime.now(UTC).isoformat(),
            "git_commit": lineage.git_commit(),
            "columns": columns.MONITORED,
        }
        (Path(tmp) / "reference.json").write_text(json.dumps(meta, indent=2))
        client.log_artifact(version.run_id, str(path), ARTIFACT_DIR)
        client.log_artifact(version.run_id, str(Path(tmp) / "reference.json"), ARTIFACT_DIR)
    uri = f"runs:/{version.run_id}/{ARTIFACT_DIR}/{ARTIFACT_FILE}"
    client.set_model_version_tag(version.name, version.version, TAG, uri)
    return uri


def main(argv: list[str] | None = None) -> int:
    import mlflow
    from mlflow.tracking import MlflowClient

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--version", default="champion", help="a version number or an alias")
    parser.add_argument("--force", action="store_true", help="rebuild even if tagged")
    args = parser.parse_args(argv)

    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    client = MlflowClient()
    version = (
        client.get_model_version(REGISTERED_MODEL, args.version)
        if args.version.isdigit()
        else client.get_model_version_by_alias(REGISTERED_MODEL, args.version)
    )
    if TAG in version.tags and not args.force:
        print(f"v{version.version} already has a reference: {version.tags[TAG]}")
        return 0

    frame = dataset.load(
        since=date.fromisoformat(columns.REFERENCE_FROM),
        until=date.fromisoformat(columns.REFERENCE_UNTIL),
    )
    sample = frame.sample(n=min(columns.REFERENCE_ROWS, len(frame)), random_state=RANDOM_SEED)
    model = mlflow.sklearn.load_model(f"models:/{REGISTERED_MODEL}/{version.version}")
    window = {
        "window_from": columns.REFERENCE_FROM,
        "window_until": columns.REFERENCE_UNTIL,
        "sampled_from_rows": len(frame),
        "seed": RANDOM_SEED,
    }
    uri = log_reference(client, version, model, sample, window)
    print(f"v{version.version}: reference of {len(sample)} rows → {uri}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
