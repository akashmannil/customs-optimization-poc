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

    # Customs
    # The importing country whose tariff applies when a document does not say.
    default_jurisdiction: str = "CA"
    default_province: str = "ON"
    # Cost of capital used to value duty *deferral* (bonded warehouse / FTZ).
    # Deferral does not reduce duty, so the honest benefit is the carrying cost
    # of the deferred money — see rules/duty.deferral_benefit.
    cost_of_capital: float = 0.08
    default_deferral_days: int = 90

    # Rule-update layer
    # Fetching a rule source from the internet is the one outbound network call
    # this app can make, so it is off unless an operator deliberately turns it
    # on. Local-first is the default, not a mode.
    allow_remote_rule_fetch: bool = False
    remote_rule_fetch_allowlist: str = "cbsa-asfc.gc.ca,canada.ca,hts.usitc.gov,ustr.gov"
    rule_ingest_max_chars: int = 60000

    # App
    default_currency: str = "CAD"
    storage_dir: str = "backend/storage"

    @property
    def storage_path(self) -> Path:
        p = Path(self.storage_dir)
        if not p.is_absolute():
            p = REPO_ROOT / p
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def fetch_allowlist(self) -> tuple[str, ...]:
        return tuple(
            h.strip().lower()
            for h in self.remote_rule_fetch_allowlist.split(",")
            if h.strip()
        )


settings = Settings()
