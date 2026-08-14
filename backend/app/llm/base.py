"""Provider protocols.

Note what is intentionally absent: no method ever returns a duty amount or a
saving. The LLM reads documents into structured fields, proposes structured rule
changes, and writes prose justifications. All arithmetic belongs to the
deterministic rules engine.

`guidance` on each method is the runtime steering the customs team authors (see
`rules_admin/guidance.py`). Providers append it to their system prompt.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class LLMProvider(Protocol):
    async def extract(self, text: str, guidance: str = "") -> dict:
        """Extract structured product fields from raw document text.
        Returns a partial dict of ExtractedFields keys; {} means 'defer to the
        deterministic heuristic baseline'."""
        ...

    async def explain(self, payload: dict, guidance: str = "") -> str:
        """Return a concise, broker-facing justification for a candidate lever.
        Must not contain dollar figures."""
        ...

    async def propose_rules(
        self, text: str, context: dict | None = None, guidance: str = ""
    ) -> list[dict]:
        """Read a customs instrument into proposed rule changes.

        Each item is {target, operation, payload, rationale, source_excerpt}.
        These are *proposals only*: every one is schema-validated, checked for
        grounding against its own quoted excerpt, and approved by a human before
        it can reach a rate table.
        """
        ...


@runtime_checkable
class Embedder(Protocol):
    async def embed_one(self, text: str) -> list[float]: ...

    async def embed(self, texts: list[str]) -> list[list[float]]: ...
