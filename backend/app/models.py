"""Pydantic request/response models. DB read endpoints return plain dicts
(psycopg dict_row); FastAPI's encoder handles Decimal/datetime serialization."""
from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field


# --------------------------------------------------------------------------- #
# Ingestion
# --------------------------------------------------------------------------- #
class ExtractedFields(BaseModel):
    """Structured product attributes the LLM extracts from a document."""

    sku: str | None = None
    description: str | None = None
    materials: str | None = None
    declared_value: float | None = None
    sell_price: float | None = None
    freight_per_unit: float | None = None
    weight_kg: float | None = None
    unit_count: int = 1
    origin_iso: str | None = None
    dest_iso: str | None = None
    province_code: str | None = None
    treatment_code: str | None = None
    hs_code_guess: str | None = Field(
        default=None, description="LLM's best guess at the current tariff item, if stated."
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
    dest_iso: str | None = None          # defaults to DEFAULT_JURISDICTION
    province_code: str | None = None
    current_hs_code: str | None = None
    treatment_code: str | None = None
    department_id: int | None = None


# --------------------------------------------------------------------------- #
# Workbench
# --------------------------------------------------------------------------- #
class ScenarioOverrides(BaseModel):
    """Constraint overrides the workbench may apply before recomputation.

    The first block replaces stored product fields; the second asserts facts
    about the transaction that the programme levers need and that are never
    persisted onto the product.
    """

    declared_value: float | None = None
    sell_price: float | None = None
    freight_per_unit: float | None = None
    unit_count: int | None = None
    origin_iso: str | None = None
    dest_iso: str | None = None
    province_code: str | None = None
    current_hs_code: str | None = None
    treatment_code: str | None = None
    department_id: int | None = None

    reexport_share: float | None = Field(
        default=None, ge=0, le=1,
        description="Fraction of the line that will be re-exported — drives duty "
                    "relief and drawback.",
    )
    deferral_days: int | None = Field(
        default=None, ge=0, le=1095,
        description="Days duty would be deferred under a bonded warehouse or FTZ.",
    )


class WhatIfIn(BaseModel):
    overrides: ScenarioOverrides = Field(default_factory=ScenarioOverrides)
    customer_share: float = Field(default=0.5, ge=0, le=1,
                                  description="Fraction of the saving passed to the customer.")
    levers: list[str] | None = Field(default=None, description="Restrict to these levers.")
    as_of: date | None = Field(
        default=None,
        description="Cost against the rules in force on this date. Defaults to today.",
    )


class FinalizeIn(WhatIfIn):
    lever: str
    to_hs: str | None = None
    to_treatment: str | None = None


class GraphSelection(BaseModel):
    product_id: int
    lever: str
    to_hs: str | None = None
    to_treatment: str | None = None


class BatchImpactIn(BaseModel):
    """Combined effect of a set of toggled options — what the graph explorer sends."""

    selections: list[GraphSelection] = Field(default_factory=list)
    customer_share: float = Field(default=0.5, ge=0, le=1)
    as_of: date | None = None


class CorrectionIn(BaseModel):
    """Broker decision on a recommendation (feeds a future fine-tuning set)."""

    decision: str = Field(description="approve | reject | modify")
    corrected_hs: str | None = None
    notes: str | None = None


# --------------------------------------------------------------------------- #
# Rule registry
# --------------------------------------------------------------------------- #
RuleTarget = Literal[
    "tariff_rate", "trade_measure", "tax_rate", "treatment_eligibility",
    "hs_code", "alt_classification", "ruling",
]


class RuleVersionIn(BaseModel):
    label: str = Field(description="Stable identifier, e.g. 'CBSA-2026-07-01'.")
    title: str
    jurisdiction_iso: str | None = None
    effective_from: date
    effective_to: date | None = None
    source_kind: str = "manual"
    source_ref: str | None = None
    notes: str | None = None
    created_by: str = "admin"


class RuleChangeIn(BaseModel):
    """A single proposed change to reference data.

    `payload` is validated against a per-target schema in `rules_admin.schemas`
    before it is stored, and again before it is applied — the model can propose
    these, but nothing reaches a rate table without passing both checks and a
    human approval.
    """

    target: RuleTarget
    operation: Literal["upsert", "close"] = "upsert"
    payload: dict[str, Any]
    rationale: str | None = None
    source_excerpt: str | None = None


class RuleReviewIn(BaseModel):
    decision: Literal["approve", "reject"]
    review_notes: str | None = None
    reviewed_by: str = "admin"
    # Corrections a reviewer makes before approving.
    payload: dict[str, Any] | None = None


class RuleActivateIn(BaseModel):
    activated_by: str = "admin"
    # Activate only these change ids; omit for every approved change.
    change_ids: list[int] | None = None


class RuleIngestIn(BaseModel):
    """Feed a customs instrument to the local model for structured proposals."""

    title: str
    jurisdiction_iso: str | None = None
    text: str | None = None
    url: str | None = Field(
        default=None,
        description="Only honoured when ALLOW_REMOTE_RULE_FETCH is on and the host "
                    "is on the allowlist.",
    )
    created_by: str = "admin"
    # Create the draft version to hang the proposals off, if not reusing one.
    version_label: str | None = None
    effective_from: date | None = None


class GuidanceIn(BaseModel):
    """Admin/dev steering injected into the local model's prompts."""

    scope: Literal["extraction", "explain", "rule_ingest", "classification"]
    title: str
    body: str
    jurisdiction_iso: str | None = None
    example_input: str | None = None
    example_output: str | None = None
    priority: int = 100
    active: bool = True
    created_by: str = "admin"


class GuidancePatch(BaseModel):
    title: str | None = None
    body: str | None = None
    jurisdiction_iso: str | None = None
    example_input: str | None = None
    example_output: str | None = None
    priority: int | None = None
    active: bool | None = None


class RecommendationOut(BaseModel):
    id: int
    product_id: int
    jurisdiction_iso: str | None
    as_of: date
    lever: str
    from_hs: str | None
    to_hs: str | None
    from_treatment: str | None
    to_treatment: str | None
    current_duty: float
    proposed_duty: float
    saving: float
    currency: str
    rationale: str | None
    citation_id: str | None
    confidence: float
    status: str
    graph_path: list | None
    provenance: list | None
