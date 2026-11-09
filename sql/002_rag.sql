-- newsflow — the retrieval index of the Lab 3 assist (design 5.2 item 4, 6.2 "vector store").
--
-- pgvector inside the warehouse's own PostgreSQL rather than a second store: the corpus is
-- a few thousand rows, the warehouse already holds every precedent's text and label, and one
-- server is one backup, one set of credentials and one thing to monitor (design 7.1).
--
-- rag.chunks is created by `make index` itself (newsflow.warehouse.replace_index), because its
-- vector column's width is the embedding model's dimension, which lives in conf/llm.yaml. The
-- table is rebuilt from the corpus on every run and never patched in place.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS rag;

-- One row: what the live index was built from. The query path compares rag_config_version
-- with conf/llm.yaml and refuses to answer from an index built under another configuration.
CREATE TABLE IF NOT EXISTS rag.index_meta (
    singleton          boolean     PRIMARY KEY DEFAULT true CHECK (singleton),
    index_version      text        NOT NULL,
    rag_config_version text        NOT NULL,
    corpus_sha256      text        NOT NULL,
    embedding_model    text        NOT NULL,
    guide_documents    integer     NOT NULL,
    guide_chunks       integer     NOT NULL,
    precedents         integer     NOT NULL,
    data_version       text        NOT NULL,
    git_commit         text        NOT NULL,
    built_at           timestamptz NOT NULL DEFAULT now()
);
