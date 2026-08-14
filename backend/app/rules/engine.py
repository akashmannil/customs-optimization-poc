"""Evaluate a candidate lever into a fully-costed, gated recommendation.

This is the decision diamond. Given a product and a candidate proposed upstream
(by retrieval + the graph + the LLM), it computes the dollar figures
deterministically, scores confidence from *structural* signals only — so the
result is reproducible regardless of which model is plugged in — and decides
auto-approve versus route to human review.

Two things were added when the engine became dual-jurisdiction and
date-versioned:

  * A candidate now names a **rate structure on both sides** (treatment column,
    ad-valorem, specific, and the additional measures that stack on it), rather
    than a single pre-folded rate. That is what lets a reclassification show the
    surtax it escapes as a separate line.

  * Every candidate carries **provenance**: the rate rows, measures, rulings and
    rule versions behind its figures. The UI shows this on hover, so a broker can
    always answer "where did this number come from" without leaving the screen.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from ..config import settings
from . import duty
from .levers import LEVERS


@dataclass
class RateSpec:
    """One side of a comparison: what the line costs under a given classification
    and treatment column, including the measures that stack on it."""

    treatment_code: str = "MFN"
    ad_valorem: Decimal | float = 0
    specific_rate: Decimal | float = 0
    measures: list[dict] = field(default_factory=list)
    exclude_measures: set[str] = field(default_factory=set)


@dataclass
class Candidate:
    lever: str
    from_hs: str | None = None
    to_hs: str | None = None
    current: RateSpec = field(default_factory=RateSpec)
    # None for levers that do not change the rate structure (relief programs,
    # deferral) — those supply `direct_saving` instead.
    proposed: RateSpec | None = None
    direct_saving: Decimal | None = None

    # Structural evidence — the only inputs to confidence.
    similarity: float = 0.0           # pgvector cosine similarity of the match
    graph_confirmed: bool = False     # the supporting edge/path exists in AGE
    has_ruling: bool = False
    eligibility_confirmed: bool = False   # origin is on the treatment's list
    requires_origin_proof: bool = False
    remission_documented: bool = False

    citation_id: str | None = None
    agreement: str | None = None
    treatment_name: str | None = None
    to_description: str | None = None
    rationale_basis: str | None = None
    sources: list[dict] = field(default_factory=list)
    extra: dict = field(default_factory=dict)


# --------------------------------------------------------------------------- #
# Confidence — structural signals only, never model output
# --------------------------------------------------------------------------- #
def confidence_score(c: Candidate) -> float:
    """Deterministic confidence from structural evidence (no LLM input)."""
    sim = max(0.0, min(1.0, float(c.similarity)))

    if c.lever == "tariff_treatment_claim":
        base = 0.55 if c.eligibility_confirmed else 0.20
        base += 0.25 if c.graph_confirmed else 0.0   # agreement covers the item
        base += 0.15 * sim
        if c.requires_origin_proof:
            # The rate is certain; holding a valid certification is not.
            base -= 0.05

    elif c.lever == "surtax_remission":
        base = 0.40
        base += 0.20 if c.remission_documented else 0.0

    elif c.lever in ("duty_relief_program", "duty_drawback"):
        # The programme exists in the reference data and the arithmetic is exact,
        # so the *figure* is well supported. Whether this importer holds the
        # licence is a separate question, handled by the always_review gate below
        # rather than by pretending the number is uncertain.
        base = 0.75

    elif c.lever == "bonded_warehouse_deferral":
        base = 0.70

    else:  # hs_reclassification and other code-shift levers
        base = 0.30
        base += 0.30 if c.graph_confirmed else 0.0   # ALT_CLASSIFICATION edge exists
        base += 0.20 if c.has_ruling else 0.0        # supporting ruling exists
        base += 0.20 * sim

    return round(max(0.0, min(base, 0.99)), 3)


# --------------------------------------------------------------------------- #
# Supporting graph path (what the UI draws under a recommendation)
# --------------------------------------------------------------------------- #
def _graph_path(product: dict, c: Candidate) -> list[dict]:
    sku = product.get("sku") or f"id:{product.get('id')}"
    origin = product.get("origin_iso")

    if c.lever == "tariff_treatment_claim":
        return [
            {"from": f"Product:{sku}", "rel": "ORIGIN", "to": f"Country:{origin}"},
            {"from": f"TradeAgreement:{c.agreement}", "rel": "INCLUDES", "to": f"Country:{origin}"},
            {"from": f"TradeAgreement:{c.agreement}", "rel": "COVERS", "to": f"HSCode:{c.to_hs}"},
            {"from": f"Treatment:{c.proposed.treatment_code if c.proposed else ''}",
             "rel": "RATE_FOR", "to": f"HSCode:{c.to_hs}"},
        ]

    if c.lever in ("surtax_remission", "duty_relief_program", "duty_drawback",
                   "bonded_warehouse_deferral"):
        return [
            {"from": f"Product:{sku}", "rel": "CLASSIFIED_AS", "to": f"HSCode:{c.from_hs}"},
            {"from": f"Program:{LEVERS[c.lever].label if c.lever in LEVERS else c.lever}",
             "rel": "RELIEVES", "to": f"HSCode:{c.from_hs}"},
        ]

    path = [{"from": f"Product:{sku}", "rel": "CLASSIFIED_AS", "to": f"HSCode:{c.from_hs}"}]
    if c.graph_confirmed:
        # A defensible alternative backed by an ALT_CLASSIFICATION edge (and,
        # where present, a SUPPORTS ruling).
        path.append({"from": f"HSCode:{c.from_hs}", "rel": "ALT_CLASSIFICATION",
                     "to": f"HSCode:{c.to_hs}"})
        if c.citation_id:
            path.append({"from": f"Ruling:{c.citation_id}", "rel": "SUPPORTS",
                         "to": f"HSCode:{c.to_hs}"})
    else:
        # Vector-similarity lead only — no graph edge exists yet; say so honestly.
        path.append({"from": f"HSCode:{c.from_hs}", "rel": "SEMANTIC_MATCH",
                     "to": f"HSCode:{c.to_hs}"})
    return path


def _rate_source(label: str, spec: RateSpec, hs_code: str | None, extra: dict) -> dict:
    pct = f"{float(spec.ad_valorem) * 100:.2f}%"
    detail = f"{spec.treatment_code} {pct} ad valorem"
    if spec.specific_rate:
        detail += f" + {spec.specific_rate}/unit"
    return {
        "kind": "tariff_rate",
        "label": label,
        "reference": f"{hs_code} — {spec.treatment_code}",
        "detail": detail,
        **extra,
    }


def build_provenance(c: Candidate, before: duty.DutyBreakdown,
                     after: duty.DutyBreakdown | None) -> list[dict]:
    """Everything that produced the figures, in the order a reviewer reads them."""
    items: list[dict] = list(c.sources)

    items.append(_rate_source("Current rate", c.current, c.from_hs,
                              c.extra.get("current_rate_source", {})))
    if c.proposed is not None:
        items.append(_rate_source("Proposed rate", c.proposed, c.to_hs,
                                  c.extra.get("proposed_rate_source", {})))

    seen_before = {ch.authority_ref or ch.name for ch in before.charges}
    seen_after = {ch.authority_ref or ch.name for ch in (after.charges if after else ())}
    for ch in before.charges:
        key = ch.authority_ref or ch.name
        items.append({
            "kind": ch.kind,
            "label": ch.name,
            "reference": ch.authority_ref,
            "detail": f"{float(ch.ad_valorem) * 100:.2f}% additional duty"
                      + ("" if key in seen_after else " — removed by this option"),
            "rule_version": ch.rule_version,
            "effective_from": ch.effective_from,
            "url": ch.source_url,
            "removed": key not in seen_after and after is not None,
        })
    for ch in (after.charges if after else ()):
        key = ch.authority_ref or ch.name
        if key in seen_before:
            continue
        items.append({
            "kind": ch.kind,
            "label": ch.name,
            "reference": ch.authority_ref,
            "detail": f"{float(ch.ad_valorem) * 100:.2f}% additional duty — introduced by this option",
            "rule_version": ch.rule_version,
            "effective_from": ch.effective_from,
            "url": ch.source_url,
            "added": True,
        })

    if c.citation_id:
        items.append({
            "kind": "ruling",
            "label": "Supporting ruling",
            "reference": c.citation_id,
            "detail": c.extra.get("citation_text"),
        })
    return items


# --------------------------------------------------------------------------- #
# Evaluation
# --------------------------------------------------------------------------- #
def evaluate(product: dict, c: Candidate, currency: str | None = None) -> dict:
    """Return a recommendation row (sans id/created_at/rationale)."""
    value = product["declared_value"]
    qty = product.get("unit_count") or 1

    before = duty.assess_duty(
        value, qty, c.current.treatment_code, c.current.ad_valorem,
        c.current.specific_rate, c.current.measures, c.current.exclude_measures,
    )

    if c.proposed is not None:
        after = duty.assess_duty(
            value, qty, c.proposed.treatment_code, c.proposed.ad_valorem,
            c.proposed.specific_rate, c.proposed.measures, c.proposed.exclude_measures,
        )
        proposed_duty = after.total_duty
        sav = before.total_duty - proposed_duty
    else:
        # Relief / deferral levers do not change the rate structure; the saving is
        # supplied directly by the program rules and the duty stands unchanged.
        after = None
        sav = Decimal(str(c.direct_saving or 0))
        proposed_duty = before.total_duty - sav

    confidence = confidence_score(c)
    lever = LEVERS.get(c.lever)
    gated_by_program = bool(lever and lever.always_review)
    approved = (
        confidence >= settings.confidence_threshold
        and sav > 0
        and not gated_by_program
    )

    return {
        "product_id": product["id"],
        "jurisdiction_iso": product.get("dest_iso"),
        "lever": c.lever,
        "from_hs": c.from_hs,
        "to_hs": c.to_hs,
        "from_treatment": c.current.treatment_code,
        "to_treatment": c.proposed.treatment_code if c.proposed else c.current.treatment_code,
        "current_duty": before.total_duty,
        "proposed_duty": proposed_duty,
        "saving": sav,
        "currency": currency or settings.default_currency,
        "citation_id": c.citation_id,
        "confidence": confidence,
        "status": "auto_approved" if approved else "needs_review",
        "graph_path": _graph_path(product, c),
        "provenance": build_provenance(c, before, after),
        # Detail the workbench renders but the recommendations table does not store.
        "breakdown": {
            "before": before,
            "after": after,
        },
    }
