"""Deterministic, dependency-free providers.

Default for the POC so the entire pipeline runs offline with zero model setup.
- MockEmbedder: hashed bag-of-words (+ 5-char stems to bridge simple plurals)
  projected into EMBED_DIM and L2-normalized. Cosine similarity reflects shared
  vocabulary — enough for retrieval demos.
- MockLLM: extraction defers to the pipeline's regex baseline ({}); explanations
  are templated from the candidate's own ruling/rationale.
"""
from __future__ import annotations

import hashlib
import math
import re

from ..config import settings

_WORD = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> list[str]:
    toks: list[str] = []
    for w in _WORD.findall((text or "").lower()):
        if len(w) < 2:
            continue
        toks.append(w)
        if len(w) > 5:  # crude stem to bridge monitor/monitors, computer/computers
            toks.append(w[:5])
    return toks


class MockEmbedder:
    def __init__(self, dim: int | None = None) -> None:
        self.dim = dim or settings.embed_dim

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        for tok in _tokens(text):
            h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
            idx = h % self.dim
            sign = 1.0 if (h >> 8) & 1 else -1.0
            v[idx] += sign
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    async def embed_one(self, text: str) -> list[float]:
        return self._vec(text)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]


class MockLLM:
    async def extract(self, text: str) -> dict:
        # Defer to the deterministic heuristic baseline in the pipeline.
        return {}

    async def explain(self, payload: dict) -> str:
        lever = payload.get("lever")
        if lever == "fta_origin_qualification":
            return (
                f"Goods originating in {payload.get('origin_iso')} may qualify for "
                f"preferential treatment under {payload.get('agreement')}, which covers "
                f"heading {payload.get('to_hs')}. Eligibility is subject to the "
                f"agreement's rule of origin and should be confirmed by the broker."
            )
        desc = (payload.get("product_description") or "").strip()
        short = (desc[:90] + "…") if len(desc) > 90 else desc
        basis = payload.get("rationale") or ""
        citation = payload.get("citation")
        cite_sentence = f" This is consistent with {citation}." if citation else ""
        return (
            f"The product — {short} — is more specifically described by heading "
            f"{payload.get('to_hs')} ({payload.get('to_description')}) than by the "
            f"current heading {payload.get('from_hs')}. {basis}{cite_sentence}"
        )
