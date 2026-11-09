"""The query path: an article → retrieve → render the prompt → the LLM → a suggestion.

This is the code Lab 4's LLM service will import; the evaluation calls exactly this
and nothing else, so the path that was measured is the path that serves.

Two modes:
    zeroshot — no retrieval; the category names only (the LLM baseline);
    rag      — top-k guide chunks + the nearest precedents in the prompt.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from newsflow.llm import prompts
from newsflow.llm.client import LLM, Completion
from newsflow.llm.retrieve import Hit, Retriever
from newsflow.taxonomy import serving_categories

MODES = ("zeroshot", "rag")
NO_DEK = "(no dek)"


def answer_schema(*, with_citations: bool) -> dict[str, Any]:
    """The JSON the model must return. `category` is an enum of the 17 names, so the
    server's structured decoding makes an out-of-taxonomy label impossible."""
    properties: dict[str, Any] = {
        "category": {"type": "string", "enum": serving_categories()},
        "reason": {"type": "string"},
    }
    if with_citations:
        properties["cited"] = {"type": "array", "items": {"type": "string"}}
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def format_categories() -> str:
    return "\n".join(f"- {name}" for name in serving_categories())


def labels(guide: list[Hit], precedents: list[Hit]) -> dict[str, str]:
    """Short in-prompt labels (g1…, p1…) → chunk ids.

    A 40-character article hash costs the model a dozen tokens every time it cites one,
    and a model citing long opaque ids copies them wrong. The label is what the model
    sees and cites; the chunk id is what gets recorded.
    """
    return {f"g{i}": h.chunk_id for i, h in enumerate(guide, start=1)} | {
        f"p{i}": h.chunk_id for i, h in enumerate(precedents, start=1)
    }


def format_guide(hits: list[Hit]) -> str:
    return "\n\n".join(f"[g{i}] {h.text}" for i, h in enumerate(hits, start=1)) or "(none)"


def format_precedents(hits: list[Hit]) -> str:
    return (
        "\n".join(f"[p{i}] filed under {h.category}: {h.text}" for i, h in enumerate(hits, start=1))
        or "(none)"
    )


@dataclass
class Suggestion:
    category: str | None
    reason: str
    cited: list[str]
    completion: Completion
    guide: list[Hit] = field(default_factory=list)
    precedents: list[Hit] = field(default_factory=list)
    context: str = ""

    @property
    def valid(self) -> bool:
        return self.category in serving_categories()


class Assist:
    def __init__(self, cfg: dict[str, Any], mode: str, *, llm: LLM | None = None):
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        self.cfg = cfg
        self.mode = mode
        self.prompt = prompts.load(cfg["prompts"][mode])
        self.llm = llm or LLM(cfg)
        self.retriever = Retriever(cfg) if mode == "rag" else None
        self.schema = answer_schema(with_citations=mode == "rag")

    def suggest(self, headline: str, dek: str | None) -> Suggestion:
        from newsflow.llm.corpus import article_text

        dek = (dek or "").strip()
        values = {"categories": format_categories(), "headline": headline, "dek": dek or NO_DEK}
        guide: list[Hit] = []
        precedents: list[Hit] = []
        context = ""
        if self.retriever is not None:
            guide, precedents = self.retriever.search(article_text(headline, dek))
            values["guide"] = format_guide(guide)
            values["precedents"] = format_precedents(precedents)
            context = f"{values['guide']}\n\n{values['precedents']}"

        completion = self.llm.complete(self.prompt.render(**values), schema=self.schema)
        try:
            parsed = json.loads(completion.text)
        except json.JSONDecodeError:
            parsed = {}
        # A label the prompt never showed stays as written, so the evaluation can count
        # it as a citation outside the context instead of silently dropping it.
        known = labels(guide, precedents)
        cited = [str(c).strip("[] ") for c in parsed.get("cited", []) or []]
        return Suggestion(
            category=parsed.get("category"),
            reason=str(parsed.get("reason", "")),
            cited=[known.get(c, c) for c in cited],
            completion=completion,
            guide=guide,
            precedents=precedents,
            context=context,
        )
