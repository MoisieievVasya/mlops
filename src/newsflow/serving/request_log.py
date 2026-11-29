"""monitoring.prediction_log — the current window of the drift job.

Written synchronously, one row per prediction, before the response leaves. A failed
write does not fail the prediction (the editor's article still gets filed); it is
counted on /metrics instead, and the drift job's "window is empty" alert is what
catches a service that has stopped writing (design 6.6, M3's logic applied here).
"""

from __future__ import annotations

import threading
import uuid
from typing import Any

import psycopg2

from newsflow.config import DSN, SQL_DIR

_COLUMNS = (
    "request_id",
    "model_name",
    "model_version",
    "model_alias",
    "image_commit",
    "article_id",
    "model_text",
    "text_len_words",
    "has_dek",
    "publish_dow",
    "publish_month",
    "author_seen_count",
    "author_desk_prior",
    "predicted_category",
    "confidence",
    "probabilities",
    "abstain",
    "tau",
    "latency_ms",
)


class RequestLog:
    """One connection, reopened on failure. The service runs one worker per pod."""

    def __init__(self, dsn: str | None = None):
        self.dsn = dsn or DSN
        self._conn: psycopg2.extensions.connection | None = None
        # FastAPI runs sync handlers in a thread pool; one connection, one writer at a time.
        self._lock = threading.Lock()

    def _connection(self) -> psycopg2.extensions.connection:
        if self._conn is None or self._conn.closed:
            self._conn = psycopg2.connect(self.dsn, connect_timeout=5)
            self._conn.autocommit = True
        return self._conn

    def apply_schema(self) -> None:
        script = (SQL_DIR / "003_monitoring.sql").read_text(encoding="utf-8")
        with self._lock, self._connection().cursor() as cur:
            cur.execute(script)

    def write(self, row: dict[str, Any]) -> None:
        values = [row[c] for c in _COLUMNS]
        sql = (
            f"INSERT INTO monitoring.prediction_log ({', '.join(_COLUMNS)}) "  # noqa: S608
            f"VALUES ({', '.join(['%s'] * len(_COLUMNS))})"
        )
        with self._lock:
            # One retry on a fresh connection: a warehouse restart leaves the pooled
            # connection dead, and without the retry the first request after it was lost
            # (measured: one row, counted by newsflow_request_log_failures_total).
            for attempt in (1, 2):
                try:
                    with self._connection().cursor() as cur:
                        cur.execute(sql, values)
                    return
                except (psycopg2.OperationalError, psycopg2.InterfaceError):
                    self._conn = None
                    if attempt == 2:
                        raise
                except psycopg2.Error:
                    self._conn = None
                    raise

    def label(self, request_id: uuid.UUID, category: str) -> bool:
        """The editor's decision arrives: write it onto the prediction it refers to."""
        with self._lock, self._connection().cursor() as cur:
            cur.execute(
                "UPDATE monitoring.prediction_log "
                "SET label_category = %s, labelled_at = now() WHERE request_id = %s",
                (category, str(request_id)),
            )
            return cur.rowcount == 1
