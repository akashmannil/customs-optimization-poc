"""Pydantic request/response models. DB read endpoints return plain dicts
(psycopg dict_row); FastAPI's encoder handles Decimal/datetime serialization."""
from __future__ import annotations

from pydantic import BaseModel, Field


class ExtractedFields(BaseModel):
    """Structured product attributes the LLM extracts from a document (stage 3)."""

    sku: str | None = None
    description: str | None = None
    materials: str | None = None
    declared_value: float | None = None
    weight_kg: float | None = None
    unit_count: int = 1
    origin_iso: str | None = None
    dest_iso: str | None = "US"
    hs_code_guess: str | None = Field(
        default=None, description="LLM's best guess at the current HS code, if stated."
    )


class ManualProductIn(BaseModel):
    """Create a product directly (without uploading a document)."""

    sku: str | None = None
    description: str
    materials: str | None = None
    declared_value: float
    sell_price: float | None = None
    freight_per_unit: float = 0
    weight_kg: float | None = None
    unit_count: int = 1
    origin_iso: str = "CN"
    dest_iso: str = "US"
    current_hs_code: str | None = None
    department_id: int | None = None


class ScenarioOverrides(BaseModel):
    """Constraint overrides the workbench may apply before recomputation."""

    declared_value: float | None = None
    sell_price: float | None = None
    freight_per_unit: float | None = None
    unit_count: int | None = None
    origin_iso: str | None = None
    dest_iso: str | None = None
    department_id: int | None = None


class WhatIfIn(BaseModel):
    overrides: ScenarioOverrides = Field(default_factory=ScenarioOverrides)
    customer_share: float = Field(default=0.5, ge=0, le=1,
                                  description="Fraction of the saving passed to the customer.")
    levers: list[str] | None = Field(default=None, description="Restrict to these levers.")


class FinalizeIn(WhatIfIn):
    lever: str
    to_hs: str | None = None


class CorrectionIn(BaseModel):
    """Broker decision on a recommendation (stage 8 — feeds future fine-tuning)."""

    decision: str = Field(description="approve | reject | modify")
    corrected_hs: str | None = None
    notes: str | None = None


class RecommendationOut(BaseModel):
    id: int
    product_id: int
    lever: str
    from_hs: str | None
    to_hs: str | None
    current_duty: float
    proposed_duty: float
    saving: float
    currency: str
    rationale: str | None
    citation_id: str | None
    confidence: float
    status: str
    graph_path: list | None
