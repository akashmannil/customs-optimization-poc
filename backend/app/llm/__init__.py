"""Pluggable LLM + embedding providers.

The provider is selected by env (LLM_PROVIDER / EMBED_PROVIDER). The rest of the
app depends only on the small protocols in `base.py`, so swapping the local
runtime (mock -> Ollama -> Anthropic) requires no pipeline changes. This is the
adaptation of the plan's "Qwen via MLX" layer to a cross-platform setup.
"""
from __future__ import annotations

from ..config import settings
from .base import Embedder, LLMProvider


def get_llm() -> LLMProvider:
    provider = settings.llm_provider.lower()
    if provider == "ollama":
        from .ollama import OllamaLLM

        return OllamaLLM()
    if provider == "anthropic":
        from .anthropic import AnthropicLLM

        return AnthropicLLM()
    from .mock import MockLLM

    return MockLLM()


def get_embedder() -> Embedder:
    provider = settings.embed_provider.lower()
    if provider == "ollama":
        from .ollama import OllamaEmbedder

        return OllamaEmbedder()
    from .mock import MockEmbedder

    return MockEmbedder()


__all__ = ["get_llm", "get_embedder", "LLMProvider", "Embedder"]
