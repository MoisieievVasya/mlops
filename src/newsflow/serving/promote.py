"""Move `@champion` to another registered version — the whole of a promotion.

    make promote VERSION=3

A registry operation, nothing else: no image is built, no manifest changes. The ML
service picks the new version up on its next start (`make promote` restarts it). The
version that held the alias before is kept as `@previous`, so a rollback is the same
command with that number. Who may run this is a process rule, not a code one
(design 5.5: the editorial lead approves on the per-class recall table).
"""

from __future__ import annotations

import argparse
import sys

from newsflow.config import MLFLOW_TRACKING_URI, REGISTERED_MODEL


def main(argv: list[str] | None = None) -> int:
    from mlflow.tracking import MlflowClient

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--version", required=True)
    parser.add_argument("--alias", default="champion")
    args = parser.parse_args(argv)

    client = MlflowClient(MLFLOW_TRACKING_URI)
    target = client.get_model_version(REGISTERED_MODEL, args.version)
    try:
        before = client.get_model_version_by_alias(REGISTERED_MODEL, args.alias).version
    except Exception:  # noqa: BLE001 - no alias yet
        before = None
    if before is not None and str(before) != str(target.version):
        client.set_registered_model_alias(REGISTERED_MODEL, "previous", before)
    client.set_registered_model_alias(REGISTERED_MODEL, args.alias, target.version)
    print(
        f"{REGISTERED_MODEL}@{args.alias}: v{before} -> v{target.version}  (@previous = v{before})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
