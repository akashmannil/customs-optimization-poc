"""Provider protocols. Note what is intentionally absent: no method ever returns
a duty amount or a saving. The LLM extracts fields and writes prose
justifications; all arithmetic belongs to the deterministic rules engine."""
from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class LLMProvider(Protocol):
    async def extract(self, text: str) -> dict:
        """Extract structured product fields from raw document text (stage 3).
        Returns a partial dict of ExtractedFields keys; {} means 'defer to the
        deterministic heuristic baseline'."""
        ...

    async def explain(self, payload: dict) -> str:
        """Return a concise, broker-facing justification for a candidate lever
        (stage 5). Must not contain dollar figures."""
        ...


@runtime_checkable
class Embedder(Protocol):
    async def embed_one(self, text: str) -> list[float]: ...

    async def embed(self, texts: list[str]) -> list[list[float]]: ...
