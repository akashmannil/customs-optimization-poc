"""Local inference via Ollama (cross-platform stand-in for the plan's MLX layer).

Run `ollama serve` and `ollama pull qwen2.5:7b-instruct` (and, for real
embeddings, `ollama pull nomic-embed-text`). The RTX 2060 (6 GB) handles a
7B model at 4-bit comfortably.
"""
from __future__ import annotations

import json
import math

import httpx

from ..config import settings
from .prompts import (
    EXPLAIN_SYSTEM,
    EXTRACTION_SYSTEM,
    build_explain_prompt,
    build_extraction_prompt,
)


class OllamaLLM:
    def __init__(self) -> None:
        self.base = settings.ollama_base_url.rstrip("/")
        self.model = settings.llm_model

    async def _generate(self, prompt: str, system: str | None = None,
                        fmt: str | None = None) -> str:
        payload: dict = {"model": self.model, "prompt": prompt, "stream": False}
        if system:
            payload["system"] = system
        if fmt:
            payload["format"] = fmt
        async with httpx.AsyncClient(timeout=180) as client:
            r = await client.post(f"{self.base}/api/generate", json=payload)
            r.raise_for_status()
            return r.json().get("response", "")

    async def extract(self, text: str) -> dict:
        out = await self._generate(
            build_extraction_prompt(text), system=EXTRACTION_SYSTEM, fmt="json"
        )
        try:
            data = json.loads(out)
        except (ValueError, TypeError):
            return {}
        return {k: v for k, v in data.items() if v is not None} if isinstance(data, dict) else {}

    async def explain(self, payload: dict) -> str:
        return (await self._generate(build_explain_prompt(payload), system=EXPLAIN_SYSTEM)).strip()


class OllamaEmbedder:
    def __init__(self) -> None:
        self.base = settings.ollama_base_url.rstrip("/")
        self.model = settings.embed_model
        self.dim = settings.embed_dim

    def _conform(self, vec: list[float]) -> list[float]:
        # Match EMBED_DIM (the DDL column size) by truncate/pad, then renormalize.
        # Truncation is lossy; for full-quality vectors set EMBED_DIM to the
        # model's native size and re-create the schema.
        if len(vec) >= self.dim:
            vec = vec[: self.dim]
        else:
            vec = vec + [0.0] * (self.dim - len(vec))
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]

    async def embed_one(self, text: str) -> list[float]:
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(
                f"{self.base}/api/embeddings", json={"model": self.model, "prompt": text}
            )
            r.raise_for_status()
            return self._conform(r.json()["embedding"])

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [await self.embed_one(t) for t in texts]
