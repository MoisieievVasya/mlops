"""Replay held-out articles through the ML service's /predict — unchanged or shifted.

    make replay N=300                                 # a baseline window
    make replay N=300 SHIFT=dek_outage FRACTION=0.4   # the injected shift

The rows are real: articles from the hold-out period (2018-01 onwards), never seen in
training or in the reference window. They go through the deployed service like any CMS
request, so they land in monitoring.prediction_log — the only thing the drift job reads.
Writing the current window by hand would skip the service and prove nothing.

**The shift, `dek_outage`.** The CMS stops sending the dek on a FRACTION of articles:

    batch.loc[batch.sample(frac=FRACTION, random_state=SEED).index, "dek"] = None

It is the upstream break this archive has already lived through (2014-05 → 2015-06,
40-56% of articles without a dek, design 5.2): the model loses about half the words it
reads, `has_dek` and `text_len_words` move, and nothing errors. After the predictions,
the editors' labels "arrive" (/label), so the quality metrics have something to score.
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time

import numpy as np
import pandas as pd
import requests

from newsflow.dataset import PRIOR_COLUMNS
from newsflow.text import NO_DEK

SHIFTS = ("none", "dek_outage")
HOLDOUT_FROM = "2018-01-01"


def held_out(n: int, seed: int) -> pd.DataFrame:
    from newsflow.warehouse import fetch_dicts

    rows = fetch_dicts(
        """
        SELECT article_id, event_ts, headline_norm, dek_norm, author_seen_count,
               author_desk_prior, label_category
          FROM features.article_features
         WHERE event_ts >= %(since)s
        """,
        {"since": HOLDOUT_FROM},
    )
    pool = pd.DataFrame(rows)
    batch = pool.sample(n=min(n, len(pool)), random_state=seed).reset_index(drop=True)
    batch["dek"] = batch["dek_norm"].where(batch["dek_norm"] != NO_DEK, None)
    return batch


def apply_shift(batch: pd.DataFrame, shift: str, fraction: float, seed: int) -> pd.DataFrame:
    batch = batch.copy()
    if shift == "dek_outage":
        batch.loc[batch.sample(frac=fraction, random_state=seed).index, "dek"] = None
    return batch


def payload(row: pd.Series) -> dict:
    return {
        "headline": row["headline_norm"],
        "dek": row["dek"],
        "published_at": pd.Timestamp(row["event_ts"]).date().isoformat(),
        "article_id": row["article_id"],
        "author_seen_count": int(row["author_seen_count"]),
        "author_desk_prior": [float(x) for x in row["author_desk_prior"]],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--url", default="http://localhost:8081")
    parser.add_argument("--n", type=int, default=300)
    parser.add_argument("--shift", choices=SHIFTS, default="none")
    parser.add_argument("--fraction", type=float, default=0.4)
    parser.add_argument("--seed", type=int, default=None, help="default: a new one per run")
    parser.add_argument("--label-share", type=float, default=1.0)
    args = parser.parse_args(argv)
    seed = args.seed if args.seed is not None else int(time.time()) % 100_000

    batch = apply_shift(held_out(args.n, seed), args.shift, args.fraction, seed)
    assert len(PRIOR_COLUMNS) == len(batch["author_desk_prior"].iloc[0])
    session = requests.Session()
    answers, latencies, errors = [], [], 0
    for _, row in batch.iterrows():
        started = time.perf_counter()
        reply = session.post(f"{args.url}/predict", json=payload(row), timeout=10)
        latencies.append((time.perf_counter() - started) * 1000)
        if reply.status_code != 200:
            errors += 1
            continue
        answers.append((reply.json(), row["label_category"]))

    rng = np.random.default_rng(seed)
    labelled = unlabelled = 0
    for body, label in answers:
        if rng.random() < args.label_share:
            reply = session.post(
                f"{args.url}/label",
                json={"request_id": body["request_id"], "label_category": label},
                timeout=10,
            )
            if reply.status_code == 200:
                labelled += 1
            else:  # 404: the prediction was served but never logged
                unlabelled += 1

    correct = sum(body["category"] == label for body, label in answers)
    lat = sorted(latencies)
    print(
        f"shift={args.shift}"
        + (f" fraction={args.fraction}" if args.shift != "none" else "")
        + f" seed={seed}\n"
        f"  sent {len(batch)}  ok {len(answers)}  errors {errors}  labelled {labelled}"
        + (f"  NOT IN THE LOG {unlabelled}" if unlabelled else "")
        + "\n"
        f"  has_dek share {batch['dek'].notna().mean():.3f}  "
        f"abstain {statistics.fmean(b['abstain'] for b, _ in answers):.3f}  "
        f"accuracy {correct / max(len(answers), 1):.3f}\n"
        f"  model v{answers[0][0]['model']['version'] if answers else '?'}  "
        f"client latency p50 {lat[len(lat) // 2]:.0f} ms  p95 {lat[int(len(lat) * 0.95)]:.0f} ms"
    )
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
