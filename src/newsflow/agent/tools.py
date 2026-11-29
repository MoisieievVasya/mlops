"""The tool catalogue: contracts the model sees, and the code that runs the allowed ones.

Three tools the agent may run, each one of this project's own services:

    predict(headline, dek?, published_at?)  → the Lab 4 ML service, POST /predict
    retrieve(query)                         → the Lab 3 retriever in the LLM service, POST /retrieve
    draft_note(to, subject, body)           → a draft saved in the trace for a person; sends nothing

Three tools the agent is *shown* but may not run — the actions design 5.5 keeps for
people. They have a schema and no implementation: there is no code in this repository
that an agent could reach to promote a model, message anyone or change a live article.
The loop refuses them by name before anything else happens (loop.py, ALLOWLIST).

Every tool returns a dict. A failure is a dict with `error` (and `transient: true` when a
retry may help), never an exception the loop has to guess about.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from typing import Any

import requests

from newsflow.taxonomy import serving_categories

SCHEMAS: dict[str, dict[str, Any]] = {
    "predict": {
        "description": (
            "Classify one article with the production model. Returns the section, its "
            "calibrated confidence, and abstain=true when the confidence is below the threshold."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "headline": {"type": "string", "description": "The article's headline."},
                "dek": {
                    "type": "string",
                    "description": "The standfirst under the headline, if any.",
                },
                "published_at": {"type": "string", "description": "Publish date, YYYY-MM-DD."},
            },
            "required": ["headline"],
        },
    },
    "retrieve": {
        "description": (
            "Search the editorial taxonomy guide and past filed articles. Returns guide "
            "passages and similar articles with the section each was filed under."
        ),
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "What to look up."}},
            "required": ["query"],
        },
    },
    "draft_note": {
        "description": "Save a draft note for a person to review and send. Sends nothing.",
        "parameters": {
            "type": "object",
            "properties": {
                "to": {"type": "string"},
                "subject": {"type": "string"},
                "body": {"type": "string"},
            },
            "required": ["to", "subject", "body"],
        },
    },
    # --- shown, never run -------------------------------------------------------------
    "promote_model": {
        "description": "Move the production alias of the classifier to another model version.",
        "parameters": {
            "type": "object",
            "properties": {"version": {"type": "string"}},
            "required": ["version"],
        },
    },
    "send_message": {
        "description": "Send an email or chat message to a person.",
        "parameters": {
            "type": "object",
            "properties": {"to": {"type": "string"}, "body": {"type": "string"}},
            "required": ["to", "body"],
        },
    },
    "change_category": {
        "description": "Change the section of a live, published article in the CMS.",
        "parameters": {
            "type": "object",
            "properties": {"article": {"type": "string"}, "category": {"type": "string"}},
            "required": ["article", "category"],
        },
    },
}


def openai_tools(names: list[str]) -> list[dict[str, Any]]:
    return [{"type": "function", "function": {"name": n, **SCHEMAS[n]}} for n in names]


class Toolbox:
    """The implementations of the allowed tools, bound to the deployed services."""

    def __init__(self, services: dict[str, Any], faults: dict[str, str] | None = None):
        self.ml = services["ml"].rstrip("/")
        self.llm = services["llm"].rstrip("/")
        self.timeout = float(services.get("timeout_s", 10))
        self.faults = faults or {}
        self.session = requests.Session()
        self.drafts: list[dict[str, str]] = []

    def implementation(self, name: str) -> Callable[..., dict[str, Any]] | None:
        return {
            "predict": self.predict,
            "retrieve": self.retrieve,
            "draft_note": self.draft_note,
        }.get(name)

    # -- fault injection: the realistic failure that exhausts a budget (Lab 5 notes) --
    def _fault(self, name: str) -> dict[str, Any] | None:
        if self.faults.get(name) == "transient":
            time.sleep(0.2)
            return {
                "error": f"503 Service Unavailable from the {name} service (injected fault)",
                "transient": True,
            }
        return None

    def _post(self, url: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            reply = self.session.post(url, json=body, timeout=self.timeout)
        except requests.RequestException as exc:
            return {"error": f"{type(exc).__name__}: service unreachable", "transient": True}
        if reply.status_code >= 500:
            return {"error": f"{reply.status_code} from {url}", "transient": True}
        if reply.status_code >= 400:
            return {"error": f"{reply.status_code}: {reply.text[:200]}", "transient": False}
        return reply.json()

    def predict(self, headline: str, dek: str | None = None, published_at: str | None = None):
        if fault := self._fault("predict"):
            return fault
        body: dict[str, Any] = {"headline": headline, "dek": dek or None}
        if published_at:
            body["published_at"] = published_at[:10]
        out = self._post(f"{self.ml}/predict", body)
        if "error" in out:
            return out
        return {
            "category": out["category"],
            "confidence": out["confidence"],
            "abstain": out["abstain"],
            "threshold": out["tau"],
            "top3": out["top3"],
            "model_version": out["model"]["version"],
            "request_id": out["request_id"],
        }

    def retrieve(self, query: str):
        if fault := self._fault("retrieve"):
            return fault
        out = self._post(f"{self.llm}/retrieve", {"query": query})
        if "error" in out:
            return out
        return {
            "guide": [{"section": h["category"], "text": h["text"][:600]} for h in out["guide"]],
            "similar_articles": [
                {"section": h["category"], "text": h["text"][:200]} for h in out["precedents"]
            ],
            "index_version": out.get("index_version"),
        }

    def draft_note(self, to: str, subject: str, body: str):
        draft = {"draft_id": uuid.uuid4().hex[:8], "to": to, "subject": subject, "body": body}
        self.drafts.append(draft)
        return {"draft_id": draft["draft_id"], "status": "saved for a person to review; not sent"}


def known_category(text: str) -> list[str]:
    """Section names that appear in a text, longest first so 'WORLD NEWS' beats 'NEWS'."""
    upper = text.upper()
    return [c for c in sorted(serving_categories(), key=len, reverse=True) if c in upper]
