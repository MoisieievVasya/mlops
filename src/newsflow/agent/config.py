"""conf/agent.yaml and prompts/agent_system.md, loaded once, with the hashes a trace carries."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from string import Template
from typing import Any

import yaml

from newsflow.config import CONF_DIR, PROJECT_ROOT
from newsflow.llm.settings import sha256_file, sha256_json
from newsflow.taxonomy import serving_categories

AGENT_CONF = CONF_DIR / "agent.yaml"
SYSTEM_PROMPT = PROJECT_ROOT / "prompts" / "agent_system.md"


@dataclass(frozen=True)
class AgentConfig:
    raw: dict[str, Any]
    config_sha256: str
    prompt_sha256: str
    system_prompt: str

    @property
    def llm(self) -> dict[str, Any]:
        return self.raw["llm"]

    @property
    def budget(self) -> int:
        return int(self.raw["step_budget"])

    @property
    def allowlist(self) -> list[str]:
        return list(self.raw["allowlist"])

    @property
    def denied_visible(self) -> list[str]:
        return list(self.raw.get("denied_tools_visible", []))


def load(overrides: dict[str, Any] | None = None) -> AgentConfig:
    """The file plus `{"llm.temperature": 0.0}`-style overrides; the hash is of the result."""
    raw = yaml.safe_load(AGENT_CONF.read_text(encoding="utf-8"))
    raw = copy.deepcopy(raw)
    for dotted, value in (overrides or {}).items():
        node = raw
        *path, key = dotted.split(".")
        for part in path:
            node = node[part]
        if key not in node:
            raise KeyError(f"override {dotted} names no key of conf/agent.yaml")
        node[key] = value
    categories = "\n".join(f"- {c}" for c in serving_categories())
    system = Template(SYSTEM_PROMPT.read_text(encoding="utf-8")).substitute(categories=categories)
    return AgentConfig(
        raw=raw,
        config_sha256=sha256_json(raw),
        prompt_sha256=sha256_file(SYSTEM_PROMPT),
        system_prompt=system,
    )
