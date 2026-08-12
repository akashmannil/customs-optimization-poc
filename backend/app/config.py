"""Application configuration, loaded from environment / .env."""
from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# app/config.py -> app -> backend -> repo root
REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    # Read .env from either the repo root or the backend/ dir, regardless of CWD.
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", REPO_ROOT / "backend" / ".env"),
        extra="ignore",
        case_sensitive=False,
    )

    # Database
    database_url: str = "postgresql://customs:customs@localhost:15432/customs"
    age_graph: str = "customs"

    # Embeddings
    embed_provider: str = "mock"          # mock | ollama
    embed_dim: int = 384
    embed_model: str = "nomic-embed-text"

    # LLM
    llm_provider: str = "mock"            # mock | ollama | anthropic
    llm_model: str = "qwen2.5:7b-instruct"
    ollama_base_url: str = "http://localhost:11434"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-4-8"

    # Pipeline
    confidence_threshold: float = 0.70
    retrieval_top_k: int = 5
    # Floor for semantic-only (non-graph-confirmed) reclassification candidates;
    # below this the cosine match is too weak to be worth surfacing.
    semantic_min_similarity: float = 0.30

    # App
    default_currency: str = "USD"
    storage_dir: str = "backend/storage"

    @property
    def storage_path(self) -> Path:
        p = Path(self.storage_dir)
        if not p.is_absolute():
            p = REPO_ROOT / p
        p.mkdir(parents=True, exist_ok=True)
        return p


settings = Settings()
