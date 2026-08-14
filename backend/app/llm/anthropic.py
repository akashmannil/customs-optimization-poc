"""Anthropic (Claude) provider via the official SDK.

NOTE: this is the one provider that is NOT local — it sends document text to the
Anthropic API, which contradicts the plan's "nothing leaves the machine" stance.
Use it for quality benchmarking against the local Qwen/Ollama path, not for the
sensitive-data POC default. Requires ANTHROPIC_API_KEY.

Per the current API: no temperature/budget_tokens on Opus 4.x; adaptive thinking
only. We keep calls simple (no thinking needed for extraction/short rationale).
"""
from __future__ import annotations

import json
import re

from anthropic import AsyncAnthropic

from ..config import settings
from .prompts import (
    build_explain_prompt,
    build_extraction_prompt,
    build_rule_ingest_prompt,
    explain_system,
    extraction_system,
    rule_ingest_system,
)

_JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


def _loads_first_object(text: str) -> dict:
    """Best-effort: parse the first JSON object in the text (tolerates fences)."""
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        pass
    m = _JSON_OBJECT.search(text or "")
    if m:
        try:
            return json.loads(m.group(0))
        except (ValueError, TypeError):
            return {}
    return {}


class AnthropicLLM:
    def __init__(self) -> None:
        if not settings.anthropic_api_key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not set. Use LLM_PROVIDER=mock (default) or "
                "LLM_PROVIDER=ollama for local inference."
            )
        self._client = AsyncAnthropic(api_key=settings.anthropic_api_key)
        self.model = settings.anthropic_model

    async def _text(self, system: str, prompt: str, max_tokens: int) -> str:
        resp = await self._client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
        )
        return "".join(b.text for b in resp.content if b.type == "text")

    async def extract(self, text: str, guidance: str = "") -> dict:
        out = await self._text(
            extraction_system(guidance), build_extraction_prompt(text), 2048
        )
        data = _loads_first_object(out)
        return {k: v for k, v in data.items() if v is not None} if isinstance(data, dict) else {}

    async def explain(self, payload: dict, guidance: str = "") -> str:
        return (await self._text(
            explain_system(guidance), build_explain_prompt(payload), 512
        )).strip()

    async def propose_rules(
        self, text: str, context: dict | None = None, guidance: str = ""
    ) -> list[dict]:
        out = await self._text(
            rule_ingest_system(guidance), build_rule_ingest_prompt(text, context), 8192
        )
        data = _loads_first_object(out)
        proposals = data.get("proposals") if isinstance(data, dict) else None
        if not isinstance(proposals, list):
            return []
        return [p for p in proposals if isinstance(p, dict) and p.get("target")]
