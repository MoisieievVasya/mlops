"""Corpus → chunks → embeddings → pgvector. `make index` runs this and nothing else.

The index is always rebuilt from the corpus, never patched: a guide page edited or a
precedent window moved means a new corpus hash, a new index_version and a full
rebuild, which at a few thousand rows takes seconds. The command prints the document
count the README states, so a reviewer who runs it can compare the two.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

from newsflow import lineage
from newsflow.llm import corpus, settings
from newsflow.llm.settings import sha256_json

#: Where fastembed keeps the ONNX weights. Outside the repository, outside /tmp.
EMBED_CACHE = Path(os.environ.get("FASTEMBED_CACHE_PATH", Path.home() / ".cache" / "fastembed"))


@lru_cache(maxsize=2)
def _model(name: str):
    from fastembed import TextEmbedding  # the `llm` extra; CI's contract tests never get here

    return TextEmbedding(model_name=name, cache_dir=str(EMBED_CACHE), threads=None)


def embed_passages(cfg: dict[str, Any], texts: list[str]) -> list[list[float]]:
    model = _model(cfg["retrieval"]["embedding_model"])
    return [vector.tolist() for vector in model.passage_embed(texts, batch_size=128)]


def embed_query(cfg: dict[str, Any], text: str) -> list[float]:
    model = _model(cfg["retrieval"]["embedding_model"])
    return next(iter(model.query_embed([text]))).tolist()


def index_version(rag_config_version: str, corpus_sha: str) -> str:
    return f"ix.{sha256_json([rag_config_version, corpus_sha])[:12]}"


def build(cfg: dict[str, Any], *, quiet: bool = False) -> dict[str, Any]:
    """Rebuild rag.chunks under `cfg`; return the meta row it recorded."""
    from newsflow.warehouse import replace_index

    started = time.perf_counter()
    guide = corpus.guide_chunks(cfg)
    precedents = corpus.precedent_chunks(cfg)
    chunks = guide + precedents
    vectors = embed_passages(cfg, [c.text for c in chunks])
    dim = cfg["retrieval"]["embedding_dim"]
    if any(len(v) != dim for v in vectors):
        raise ValueError(
            f"embedding_dim is {dim} in conf/llm.yaml; the model returned {len(vectors[0])}"
        )

    rc_version = settings.rag_config_version(cfg)
    corpus_sha = corpus.corpus_sha256(chunks)
    lineage_tags = lineage.tags()
    meta = {
        "index_version": index_version(rc_version, corpus_sha),
        "rag_config_version": rc_version,
        "corpus_sha256": corpus_sha,
        "embedding_model": cfg["retrieval"]["embedding_model"],
        "guide_documents": len({c.doc_id for c in guide}),
        "guide_chunks": len(guide),
        "precedents": len(precedents),
        "data_version": lineage_tags["data_version"],
        "git_commit": lineage_tags["git_commit"],
    }
    replace_index(
        dim,
        [
            {
                "chunk_id": c.chunk_id,
                "doc_id": c.doc_id,
                "source": c.source,
                "category": c.category,
                "text": c.text,
                "embedding": v,
            }
            for c, v in zip(chunks, vectors, strict=True)
        ],
        meta,
    )
    if not quiet:
        documents = meta["guide_documents"] + meta["precedents"]
        print(f"index rebuilt in {time.perf_counter() - started:.1f}s")
        print(
            f"  documents        {documents}  "
            f"({meta['guide_documents']} guide pages + {meta['precedents']} precedent articles)"
        )
        print(
            f"  rows             {len(chunks)}  "
            f"({meta['guide_chunks']} guide chunks + {meta['precedents']} precedents)"
        )
        r = cfg["retrieval"]
        print(f"  chunking         {r['chunk_size']} words, overlap {r['chunk_overlap']}")
        print(f"  embedding        {meta['embedding_model']} ({dim} dims, CPU)")
        print(f"  index_version    {meta['index_version']}")
        print(f"  rag_config       {rc_version}")
        print(f"  corpus_sha256    {corpus_sha[:16]}…")
    return meta


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="SECTION.KEY=VALUE",
        help="override one conf/llm.yaml value for this build (the sweep uses it)",
    )
    args = parser.parse_args(argv)
    build(settings.load(args.set))
    return 0


if __name__ == "__main__":
    sys.exit(main())
