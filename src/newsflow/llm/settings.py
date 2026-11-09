"""conf/llm.yaml, read once per process, and the hashes that version it.

Overrides exist for exactly one caller: the sweep, which changes one value at a time
(`retrieval.chunk_size=64`). An override is applied to a copy, so the hash of the
effective configuration — not of the file on disk — is what the run records.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import yaml

from newsflow.config import CONF_DIR, PROJECT_ROOT

LLM_CONF_PATH = CONF_DIR / "llm.yaml"
GUIDE_DIR = PROJECT_ROOT / "docs" / "taxonomy_guide"


def load(overrides: list[str] | None = None) -> dict[str, Any]:
    """The configuration with `section.key=value` overrides applied, values parsed as YAML."""
    with LLM_CONF_PATH.open(encoding="utf-8") as handle:
        cfg = yaml.safe_load(handle)
    cfg = copy.deepcopy(cfg)
    for item in overrides or []:
        dotted, _, raw = item.partition("=")
        section, _, key = dotted.partition(".")
        if not raw or section not in cfg or key not in cfg[section]:
            raise KeyError(f"override {item!r} does not name an existing key of conf/llm.yaml")
        cfg[section][key] = yaml.safe_load(raw)
    return cfg


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def sha256_json(value: Any) -> str:
    return sha256_bytes(json.dumps(value, sort_keys=True, default=str).encode("utf-8"))


def rag_config_version(cfg: dict[str, Any]) -> str:
    """`rc1.<hash of the retrieval block>` — what the index was built under."""
    return f"rc1.{sha256_json(cfg['retrieval'])[:12]}"


def resolve(relative: str) -> Path:
    """A path from the config, relative to the repository root."""
    return PROJECT_ROOT / relative
