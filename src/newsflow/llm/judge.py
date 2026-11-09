"""LLM-as-judge for the assist's reason, with a control that tests the judge itself.

The judge scores groundedness, not correctness — correctness is exact match against
the editor's category and needs no model. A judge is itself a model that can be wrong
in two ways that matter here: it can be lenient (score everything 4–5) and it can be
fooled by fluency (score a well-written reason for the wrong article highly). The
control catches both: every item is judged a second time with a reason taken from a
DIFFERENT article. A judge that scores those as high as the real ones is not
measuring anything, and the run's `judge_discrimination` says so.
"""

from __future__ import annotations

import json
from typing import Any

from newsflow.llm import prompts
from newsflow.llm.client import LLM, Completion

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "score": {"type": "integer", "enum": [1, 2, 3, 4, 5]},
        "explanation": {"type": "string"},
    },
    "required": ["score", "explanation"],
    "additionalProperties": False,
}


class Judge:
    def __init__(self, cfg: dict[str, Any], llm: LLM):
        self.prompt = prompts.load(cfg["prompts"]["judge"])
        self.llm = llm

    def score(
        self, *, context: str, headline: str, dek: str, category: str, reason: str
    ) -> tuple[int | None, str, Completion]:
        messages = self.prompt.render(
            context=context or "(none)",
            headline=headline,
            dek=dek or "(no dek)",
            category=category or "(none)",
            reason=reason or "(none)",
        )
        completion = self.llm.complete(messages, schema=JUDGE_SCHEMA)
        try:
            parsed = json.loads(completion.text)
            return int(parsed["score"]), str(parsed.get("explanation", "")), completion
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            return None, completion.text, completion
