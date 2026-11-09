"""Question → the top-k guide chunks and the nearest precedents.

The retriever checks, once, that the index in the database was built under the
retrieval settings in conf/llm.yaml. If it was not — someone edited chunk_size and
did not run `make index` — it refuses rather than quietly answering from an index
that no evaluation ever measured.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from newsflow.llm import index, settings


class IndexMismatchError(RuntimeError):
    pass


@dataclass(frozen=True)
class Hit:
    chunk_id: str
    doc_id: str
    category: str
    text: str
    score: float


class Retriever:
    def __init__(self, cfg: dict[str, Any]):
        from newsflow.warehouse import index_meta

        self.cfg = cfg
        meta = index_meta()
        expected = settings.rag_config_version(cfg)
        if meta is None:
            raise IndexMismatchError("there is no retrieval index yet: run `make index`")
        if meta["rag_config_version"] != expected:
            raise IndexMismatchError(
                f"the index was built under {meta['rag_config_version']}, conf/llm.yaml is "
                f"{expected}: run `make index` before evaluating or serving"
            )
        self.meta = meta

    def search(self, text: str) -> tuple[list[Hit], list[Hit]]:
        from newsflow.warehouse import nearest

        retrieval = self.cfg["retrieval"]
        query = index.embed_query(self.cfg, text)
        guide = [Hit(**row) for row in nearest(query, "guide", retrieval["top_k"])]
        precedents = [
            Hit(**row) for row in nearest(query, "precedent", retrieval["top_k_precedents"])
        ]
        return guide, precedents
