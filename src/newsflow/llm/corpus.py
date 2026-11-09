"""The two corpora the assist retrieves from, turned into chunks.

guide       — docs/taxonomy_guide/<slug>.md, one page per serving category, cut into
              overlapping word windows. A chunk carries its page's category in front of
              its text, so a window cut mid-page still says which page it came from.
precedents  — articles from the training window, sampled per category so that a
              small category has as many precedents as POLITICS (design R5). One row
              per article: a headline and a dek are shorter than any chunk.

Both are pure functions of their inputs and the configuration, so the same commit,
the same config and the same warehouse produce the same chunks — which is what lets
`corpus_sha256` mean something.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from newsflow.config import RANDOM_SEED
from newsflow.llm.settings import GUIDE_DIR, sha256_json
from newsflow.taxonomy import serving_categories

_TITLE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    source: str  # "guide" | "precedent"
    category: str
    text: str


def guide_pages() -> list[tuple[str, str, str]]:
    """(doc_id, category, markdown) for every category page. README is not a page."""
    categories = set(serving_categories())
    pages = []
    for path in sorted(GUIDE_DIR.glob("*.md")):
        if path.name == "README.md":
            continue
        body = path.read_text(encoding="utf-8")
        match = _TITLE.search(body)
        if not match or match.group(1) not in categories:
            raise ValueError(f"{path} must open with '# <serving category>'")
        pages.append((f"guide/{path.stem}", match.group(1), body))
    return pages


def chunk_words(text: str, size: int, overlap: int) -> list[str]:
    """Overlapping windows of `size` words, stepping `size - overlap`.

    Words rather than tokens because the embedding model and the LLM tokenise
    differently, and a chunk size that means the same thing to both is easier to
    reason about. The last window is kept even when short, so no text is dropped.
    """
    if size <= 0 or not 0 <= overlap < size:
        raise ValueError(f"chunk_size={size}, chunk_overlap={overlap}: need 0 <= overlap < size")
    words = text.split()
    step = size - overlap
    windows = []
    for start in range(0, len(words), step):
        windows.append(" ".join(words[start : start + size]))
        if start + size >= len(words):
            break
    return windows


def guide_chunks(cfg: dict[str, Any]) -> list[Chunk]:
    retrieval = cfg["retrieval"]
    chunks = []
    for doc_id, category, body in guide_pages():
        for n, window in enumerate(
            chunk_words(body, retrieval["chunk_size"], retrieval["chunk_overlap"])
        ):
            chunks.append(
                Chunk(
                    chunk_id=f"{doc_id}#{n}",
                    doc_id=doc_id,
                    source="guide",
                    category=category,
                    text=f"[{category}] {window}",
                )
            )
    return chunks


def precedent_chunks(cfg: dict[str, Any]) -> list[Chunk]:
    """A stratified, deterministic sample of training-window articles with their label.

    Original casing from raw.articles (the clean layer is lower-cased for the
    vectoriser), the label from dwh.articles. No byline: design 6.5 keeps author names
    out of every prompt, and a precedent ends up in one.
    """
    from newsflow.warehouse import fetch_dicts  # the database is not needed to chunk the guide

    retrieval = cfg["retrieval"]
    rows = fetch_dicts(
        """
        WITH ranked AS (
            SELECT d.article_id, d.label_category, r.headline, r.short_description,
                   row_number() OVER (
                       PARTITION BY d.label_category
                       ORDER BY md5(d.article_id || %(seed)s)
                   ) AS rn
              FROM dwh.articles d
              JOIN raw.articles r
                ON r.article_id = d.article_id AND r.batch_month = d.batch_month
             WHERE d.event_ts >= %(since)s AND d.event_ts < %(until)s
               AND coalesce(r.headline, '') <> ''
        )
        SELECT article_id, label_category, headline, short_description
          FROM ranked
         WHERE rn <= %(per_category)s
         ORDER BY label_category, rn
        """,
        {
            "seed": str(RANDOM_SEED),
            "since": retrieval["precedents_from"],
            "until": retrieval["precedents_until"],
            "per_category": retrieval["precedents_per_category"],
        },
    )
    return [
        Chunk(
            chunk_id=f"article/{row['article_id']}",
            doc_id=f"article/{row['article_id']}",
            source="precedent",
            category=row["label_category"],
            text=article_text(row["headline"], row["short_description"]),
        )
        for row in rows
    ]


def article_text(headline: str | None, dek: str | None) -> str:
    """The one way an article is written into a query, a precedent and a prompt."""
    headline = (headline or "").strip()
    dek = (dek or "").strip()
    return f"{headline} — {dek}" if dek else headline


def corpus_sha256(chunks: list[Chunk]) -> str:
    return sha256_json([(c.chunk_id, c.category, c.text) for c in chunks])
