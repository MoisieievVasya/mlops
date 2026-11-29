"""What the drift job compares, and with which statistical test.

Seven columns: five model inputs and two outputs (prediction drift). The test is named
per column instead of left to Evidently's size-based default, because the default
switches from a p-value (KS, chi-squared) to a distance (Wasserstein, Jensen-Shannon)
once the reference has more than 1,000 rows, and a threshold written for one is
meaningless for the other. Every score pushed to Prometheus is therefore a p-value:
small means "these two samples do not come from the same distribution".

`has_dek` gets the two-proportion Z-test, which is what a binary column is. It is the
column the alert is on (design 6.6, threshold paragraph in the README): the dek is half
of what the model reads, and the CMS silently dropping it is the failure this archive
has already had once (2014-05 → 2015-06, design 5.2).
"""

from __future__ import annotations

NUMERIC = ["text_len_words", "author_seen_count", "confidence"]
CATEGORICAL = ["has_dek", "publish_dow", "publish_month", "predicted_category"]
MONITORED = NUMERIC + CATEGORICAL

#: Model inputs vs model outputs, so the dashboard can show input and prediction drift apart.
INPUTS = ["text_len_words", "author_seen_count", "has_dek", "publish_dow", "publish_month"]
OUTPUTS = ["predicted_category", "confidence"]

METHOD = {
    "text_len_words": "ks",
    "author_seen_count": "ks",
    "confidence": "ks",
    "has_dek": "z",
    "publish_dow": "chisquare",
    "publish_month": "chisquare",
    "predicted_category": "chisquare",
}

#: Evidently's own per-column decision (drifted / not) uses p < 0.05. The *alert* has its
#: own, stricter threshold in k8s/monitoring/prometheus-rules.yaml; see the README.
COLUMN_P_THRESHOLD = 0.05

#: The reference is the champion's validation year: the data its numbers were measured
#: on, the last pre-serving year, and clear of the 2014-15 dek outage (design 5.2).
REFERENCE_FROM = "2017-01-01"
REFERENCE_UNTIL = "2018-01-01"
REFERENCE_ROWS = 1000
