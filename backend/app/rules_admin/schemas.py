"""Validation schemas for proposed rule changes.

This is the trust boundary for the rule-update layer. A model reading a customs
instrument may only ever produce rows in `rule_changes`; nothing reaches a rate
table until a proposal has passed **both** checks here and a human approval:

  1. **Shape** — the payload validates against the target's schema below, so a
     rate is a number in [0, 1], a date is a date, and an unknown field is an
     error rather than a silent no-op.

  2. **Grounding** — `ground_payload` checks the figure actually appears in the
     quoted source excerpt. A model cannot invent a rate that is not written in
     the instrument it claims to be reading, and if it does, the proposal scores
     low and lands in front of a reviewer instead of in a rate table.

Confidence here is structural, exactly as in the recommendation engine: it
measures how well-evidenced a proposal is, never how sure the model claims to be.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator


# --------------------------------------------------------------------------- #
# Per-target payload schemas
# --------------------------------------------------------------------------- #
class _Base(BaseModel):
    model_config = {"extra": "forbid"}


class TariffRatePayload(_Base):
    jurisdiction_iso: str
    hs_code: str
    treatment_code: str
    ad_valorem: Decimal = Field(ge=0, le=1)
    specific_rate: Decimal = Field(default=Decimal("0"), ge=0)
    specific_uom: str | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    notes: str | None = None

    @field_validator("ad_valorem", "specific_rate", mode="before")
    @classmethod
    def _rate(cls, v):
        return _as_fraction(v)


class TradeMeasurePayload(_Base):
    jurisdiction_iso: str
    kind: Literal["surtax", "sima_ad", "sima_cvd", "section_301", "safeguard"]
    name: str
    authority_ref: str | None = None
    origin_iso: str
    hs_prefix: str
    ad_valorem: Decimal = Field(default=Decimal("0"), ge=0, le=5)
    specific_rate: Decimal = Field(default=Decimal("0"), ge=0)
    survives_preference: bool = True
    remission_available: bool = False
    remission_ref: str | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    source_url: str | None = None
    notes: str | None = None

    @field_validator("ad_valorem", "specific_rate", mode="before")
    @classmethod
    def _rate(cls, v):
        return _as_fraction(v)


class TaxRatePayload(_Base):
    jurisdiction_iso: str
    region_code: str
    region_name: str
    kind: Literal["gst", "hst", "pst", "qst", "mpf", "hmf"]
    rate: Decimal = Field(ge=0, le=1)
    basis: Literal["duty_paid_value", "value_for_duty"] = "duty_paid_value"
    recoverable: bool = False
    min_amount: Decimal | None = None
    max_amount: Decimal | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    notes: str | None = None

    @field_validator("rate", mode="before")
    @classmethod
    def _rate(cls, v):
        return _as_fraction(v)


class TreatmentEligibilityPayload(_Base):
    jurisdiction_iso: str
    treatment_code: str
    country_iso: str
    effective_from: date | None = None
    effective_to: date | None = None


class HsCodePayload(_Base):
    jurisdiction_iso: str
    code: str
    description: str
    chapter: str | None = None
    section: str | None = None
    uom: str | None = None
    notes: str | None = None
    source_url: str | None = None


class AltClassificationPayload(_Base):
    jurisdiction_iso: str
    from_code: str
    to_code: str
    rationale: str
    ruling_id: str | None = None


class RulingPayload(_Base):
    id: str
    jurisdiction_iso: str
    citation: str
    ruling_kind: Literal[
        "advance_ruling", "national_customs_ruling", "tribunal", "classification_opinion"
    ] = "advance_ruling"
    ruling_text: str
    hs_code: str | None = None
    issued_on: date | None = None
    source_url: str | None = None


PAYLOADS: dict[str, type[_Base]] = {
    "tariff_rate": TariffRatePayload,
    "trade_measure": TradeMeasurePayload,
    "tax_rate": TaxRatePayload,
    "treatment_eligibility": TreatmentEligibilityPayload,
    "hs_code": HsCodePayload,
    "alt_classification": AltClassificationPayload,
    "ruling": RulingPayload,
}

# Which tables a change can touch, and what identifies an existing row there.
TABLES: dict[str, dict] = {
    "tariff_rate": {
        "table": "tariff_rates", "versioned": True,
        "key": ("jurisdiction_iso", "hs_code", "treatment_code"),
    },
    "trade_measure": {
        "table": "trade_measures", "versioned": True,
        "key": ("jurisdiction_iso", "kind", "origin_iso", "hs_prefix"),
    },
    "tax_rate": {
        "table": "tax_rates", "versioned": True,
        "key": ("jurisdiction_iso", "region_code", "kind"),
    },
    "treatment_eligibility": {
        "table": "treatment_eligibility", "versioned": True,
        "key": ("jurisdiction_iso", "treatment_code", "country_iso"),
    },
    "hs_code": {"table": "hs_codes", "versioned": False,
                "key": ("jurisdiction_iso", "code")},
    "alt_classification": {"table": "hs_alt_classifications", "versioned": False,
                           "key": ("jurisdiction_iso", "from_code", "to_code")},
    "ruling": {"table": "customs_rulings", "versioned": False, "key": ("id",)},
}


# --------------------------------------------------------------------------- #
# Rate parsing
# --------------------------------------------------------------------------- #
_PERCENT = re.compile(r"^\s*([\d.]+)\s*%\s*$")


def _as_fraction(v):
    """Accept '7.5%', '0.075', 7.5 (meaning percent) or 0.075 and land on a fraction.

    Instruments state rates as percentages; the database stores fractions. Doing
    the conversion here — once, at the boundary — is what stops a 25% surtax from
    being stored as 2500%.
    """
    if v is None or isinstance(v, bool):
        return v
    if isinstance(v, str):
        if m := _PERCENT.match(v):
            return Decimal(m.group(1)) / Decimal(100)
        try:
            v = Decimal(v.strip())
        except (InvalidOperation, ValueError):
            return v
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError):
        return v
    # A bare number greater than 1 can only sensibly be a percentage: no ad
    # valorem rate in either schedule is expressed as a multiple.
    return d / Decimal(100) if d > 1 else d


def validate_payload(target: str, payload: dict) -> tuple[dict | None, list[str]]:
    """Validate a payload against its target schema. Returns (clean, errors)."""
    model = PAYLOADS.get(target)
    if model is None:
        return None, [f"Unknown rule target '{target}'."]
    try:
        clean = model.model_validate(payload)
    except ValidationError as exc:
        return None, [
            f"{'.'.join(str(p) for p in e['loc']) or 'payload'}: {e['msg']}"
            for e in exc.errors()
        ]
    return clean.model_dump(mode="json", exclude_none=False), []


# --------------------------------------------------------------------------- #
# Grounding — is the figure actually in the source text?
# --------------------------------------------------------------------------- #
_NUMERIC_FIELDS = ("ad_valorem", "specific_rate", "rate")


def _rate_forms(value: Decimal) -> list[str]:
    """The ways a fraction might legitimately be written in an instrument."""
    pct = value * Decimal(100)
    forms = {
        f"{pct.normalize():f}", f"{pct:.1f}", f"{pct:.2f}",
        f"{value.normalize():f}", f"{value:.4f}",
    }
    return [f for f in forms if f and f not in {"0", "0.0", "0.00"}]


def ground_payload(payload: dict, excerpt: str | None) -> dict:
    """Check that every rate in the payload appears in the quoted source text.

    Returns a report rather than raising: an ungrounded proposal is still worth
    showing a reviewer, it just must not score well.
    """
    if not excerpt:
        return {"checked": False, "reason": "no source excerpt quoted"}
    haystack = re.sub(r"[\s,]", "", excerpt)
    found, missing = [], []
    for field in _NUMERIC_FIELDS:
        raw = payload.get(field)
        if raw in (None, "", 0, "0"):
            continue
        try:
            value = Decimal(str(raw))
        except (InvalidOperation, ValueError):
            missing.append(field)
            continue
        if not value:
            continue
        if any(form.replace(",", "") in haystack for form in _rate_forms(value)):
            found.append(field)
        else:
            missing.append(field)
    if not found and not missing:
        # Nothing numeric to ground — a beneficiary withdrawal or a ruling. Say so
        # rather than reporting it as ungrounded, which would read as a failure.
        return {"checked": True, "grounded": None, "no_numeric_fields": True,
                "grounded_fields": [], "ungrounded_fields": []}
    return {
        "checked": True,
        "grounded_fields": found,
        "ungrounded_fields": missing,
        "grounded": not missing,
    }


def change_confidence(validation: dict) -> float:
    """Structural confidence in a proposed rule change.

    Mirrors the recommendation engine: every term is a checkable fact about the
    proposal, never something the model asserted about itself.
    """
    score = 0.20
    if validation.get("schema_ok"):
        score += 0.20
    if validation.get("references_ok"):
        score += 0.20
    if validation.get("has_effective_date"):
        score += 0.15
    if validation.get("has_authority_ref"):
        score += 0.10
    grounding = validation.get("grounding") or {}
    if grounding.get("grounded"):
        score += 0.15
    elif grounding.get("checked") and grounding.get("ungrounded_fields"):
        # The model produced a figure that is not in the text it quoted.
        score -= 0.20
    return round(max(0.0, min(score, 0.99)), 3)
