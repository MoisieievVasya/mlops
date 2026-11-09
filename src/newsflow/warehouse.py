"""PostgreSQL access for the three layers.

Two things are deliberate here:

* every write is scoped to one `batch_month` and is **delete-then-insert inside one
  transaction**, which is what makes a second run of the same interval a no-op rather
  than a duplicate (design: idempotency; Appendix 2's `load` question);
* no module outside this one writes SQL against the warehouse, so "what can touch the
  warehouse" is one file long.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator, Sequence
from datetime import date
from typing import Any

import psycopg2
import psycopg2.errors
import psycopg2.extras

from newsflow.config import DSN, SQL_DIR


@contextlib.contextmanager
def connect(dsn: str | None = None) -> Iterator[psycopg2.extensions.connection]:
    """A connection that commits on a clean exit and rolls back on any exception."""
    conn = psycopg2.connect(dsn or DSN)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def apply_schema(dsn: str | None = None) -> None:
    """Apply sql/001_schema.sql. Idempotent; run on every `make up`."""
    script = (SQL_DIR / "001_schema.sql").read_text(encoding="utf-8")
    with connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(script)


def scalar(sql: str, params: Sequence[Any] | dict[str, Any] | None = None) -> Any:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    return row[0] if row else None


def fetch_all(sql: str, params: Sequence[Any] | dict[str, Any] | None = None) -> list[tuple]:
    with connect() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def fetch_dicts(sql: str, params: Sequence[Any] | dict[str, Any] | None = None) -> list[dict]:
    with connect() as conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(sql, params)
        return [dict(row) for row in cur.fetchall()]


# ------------------------------------------------------------------ rag (Lab 3) ---


def _vector(values: Sequence[float]) -> str:
    return "[" + ",".join(f"{v:.7f}" for v in values) + "]"


def replace_index(dim: int, rows: Sequence[dict[str, Any]], meta: dict[str, Any]) -> None:
    """Rebuild rag.chunks from scratch and record what it was built from, atomically.

    Dropped and recreated rather than truncated because the vector width follows the
    embedding model. One transaction: a reader sees the old index or the new one with
    its matching meta row, never a half-built table under a new version.
    """
    script = (SQL_DIR / "002_rag.sql").read_text(encoding="utf-8")
    with connect() as conn, conn.cursor() as cur:
        cur.execute(script)
        cur.execute("DROP TABLE IF EXISTS rag.chunks")
        cur.execute(
            f"""
            CREATE TABLE rag.chunks (
                chunk_id  text PRIMARY KEY,
                doc_id    text NOT NULL,
                source    text NOT NULL CHECK (source IN ('guide', 'precedent')),
                category  text NOT NULL,
                text      text NOT NULL,
                embedding vector({int(dim)}) NOT NULL
            )
            """
        )
        psycopg2.extras.execute_values(
            cur,
            "INSERT INTO rag.chunks (chunk_id, doc_id, source, category, text, embedding) "
            "VALUES %s",
            [
                (
                    r["chunk_id"],
                    r["doc_id"],
                    r["source"],
                    r["category"],
                    r["text"],
                    _vector(r["embedding"]),
                )
                for r in rows
            ],
            template="(%s, %s, %s, %s, %s, %s::vector)",
            page_size=500,
        )
        cur.execute("DELETE FROM rag.index_meta")
        columns = ", ".join(meta)
        cur.execute(
            f"INSERT INTO rag.index_meta ({columns}) VALUES ({', '.join(['%s'] * len(meta))})",
            list(meta.values()),
        )


def index_meta() -> dict[str, Any] | None:
    try:
        rows = fetch_dicts("SELECT * FROM rag.index_meta")
    except psycopg2.errors.UndefinedTable:
        return None
    return rows[0] if rows else None


def nearest(embedding: Sequence[float], source: str, k: int) -> list[dict[str, Any]]:
    """Exact cosine nearest neighbours within one source, closest first.

    No ANN index: at a few thousand rows a sequential scan takes milliseconds and is
    exact, so the evaluated ranking and the served ranking are the same ranking. An
    HNSW index is the change to make when the corpus grows past ~100k rows.
    """
    return fetch_dicts(
        """
        SELECT chunk_id, doc_id, category, text,
               1 - (embedding <=> %(q)s::vector) AS score
          FROM rag.chunks
         WHERE source = %(source)s
         ORDER BY embedding <=> %(q)s::vector, chunk_id
         LIMIT %(k)s
        """,
        {"q": _vector(embedding), "source": source, "k": k},
    )


def replace_partition(
    table: str,
    columns: Sequence[str],
    rows: Sequence[Sequence[Any]],
    batch_month: date,
    *,
    month_column: str = "batch_month",
) -> int:
    """Replace one month's rows in `table` with `rows`, atomically.

    This is the idempotency statement the README points at. The DELETE and the INSERT
    share one transaction, so a reader never sees the month half-written and a rerun
    of the same interval converges on exactly the same rows — including the case
    where the rerun produces *fewer* rows than the first run, which an upsert without
    a delete would silently get wrong by leaving the surplus behind.
    """
    placeholders = ", ".join(columns)
    with connect() as conn, conn.cursor() as cur:
        cur.execute(f"DELETE FROM {table} WHERE {month_column} = %s", (batch_month,))  # noqa: S608
        if rows:
            psycopg2.extras.execute_values(
                cur,
                f"INSERT INTO {table} ({placeholders}) VALUES %s",  # noqa: S608
                rows,
                page_size=1000,
            )
    return len(rows)


def delete_partition(table: str, batch_month: date, *, month_column: str = "batch_month") -> int:
    """Remove one month. Used by the quality gate to reject a batch it has failed."""
    with connect() as conn, conn.cursor() as cur:
        cur.execute(f"DELETE FROM {table} WHERE {month_column} = %s", (batch_month,))  # noqa: S608
        return cur.rowcount


def record_run(record: dict[str, Any]) -> None:
    """Append one row to the ledger. Never updates.

    Airflow reuses a backfill's run_id when it reprocesses a date, so an upsert keyed
    on the run id would overwrite the first execution with the second — destroying
    the only evidence that the two produced the same counts.
    """
    columns = list(record)
    placeholders = ", ".join(["%s"] * len(columns))
    sql = f"INSERT INTO dwh.batch_runs ({', '.join(columns)}) VALUES ({placeholders})"  # noqa: S608
    with connect() as conn, conn.cursor() as cur:
        cur.execute(sql, [record[c] for c in columns])
