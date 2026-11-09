"""The OpenAI-compatible endpoint, timed and metered.

The code talks to vLLM exactly as it would talk to an API: the base URL, the model
name and the name of the key's environment variable come from conf/llm.yaml. What the
provider reports is what gets recorded — prompt tokens, completion tokens, prefix-cache
hits — rather than a count re-derived on this side, because the provider's count is
the one a bill would be computed from.
"""

from __future__ import annotations

import json
import os
import time
import urllib.request
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Completion:
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    cached_tokens: int
    latency_s: float
    finish_reason: str


class LLM:
    def __init__(self, cfg: dict[str, Any]):
        from openai import OpenAI  # the `llm` extra

        llm = cfg["llm"]
        self.cfg = llm
        self.base_url = llm["base_url"].rstrip("/")
        self.client = OpenAI(
            base_url=self.base_url,
            # A local vLLM accepts any key; an API reads its own from the environment.
            api_key=os.environ.get(llm["api_key_env"]) or "local-no-key",
            timeout=llm["timeout_s"],
            max_retries=0,  # a retry would hide a slow call inside the latency we report
        )

    def complete(self, messages: list[dict[str, str]], schema: dict | None = None) -> Completion:
        extra: dict[str, Any] = {}
        if schema is not None:
            extra["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "answer", "schema": schema, "strict": True},
            }
        started = time.perf_counter()
        response = self.client.chat.completions.create(
            model=self.cfg["model"],
            messages=messages,
            temperature=self.cfg["temperature"],
            max_tokens=self.cfg["max_tokens"],
            seed=self.cfg["seed"],
            **extra,
        )
        latency = time.perf_counter() - started
        usage = response.usage
        details = getattr(usage, "prompt_tokens_details", None)
        return Completion(
            text=response.choices[0].message.content or "",
            model=response.model,
            prompt_tokens=usage.prompt_tokens,
            completion_tokens=usage.completion_tokens,
            cached_tokens=(getattr(details, "cached_tokens", None) or 0) if details else 0,
            latency_s=latency,
            finish_reason=response.choices[0].finish_reason or "",
        )

    def _server_root(self) -> str:
        return self.base_url.removesuffix("/v1")

    def reset_prefix_cache(self) -> bool:
        """Empty vLLM's prefix cache so the next call is a cold prompt.

        Only a vLLM started with VLLM_SERVER_DEV_MODE=1 exposes this (`make llm-serve`
        does). Against an API there is no such thing, and False is the honest answer.
        """
        request = urllib.request.Request(f"{self._server_root()}/reset_prefix_cache", method="POST")
        try:
            with urllib.request.urlopen(request, timeout=10) as reply:  # noqa: S310 - config URL
                return 200 <= reply.status < 300
        except OSError:
            return False

    def served_model(self) -> dict[str, Any]:
        """What the server says it serves — the weights behind the configured name."""
        try:
            with urllib.request.urlopen(f"{self.base_url}/models", timeout=10) as reply:  # noqa: S310
                data = json.load(reply)["data"]
        except OSError:
            return {}
        match = next((m for m in data if m.get("id") == self.cfg["model"]), data[0] if data else {})
        return {
            "id": match.get("id"),
            "root": match.get("root"),
            "max_model_len": match.get("max_model_len"),
        }
