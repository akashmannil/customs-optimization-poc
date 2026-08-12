"""Evaluate a candidate lever into a fully-costed, gated recommendation.

This is pipeline stage 6 — the decision diamond. Given a product and a candidate
proposed upstream (by retrieval + the LLM), it computes the dollar figures
deterministically, scores confidence from *structural* signals only (so the
result is reproducible regardless of the LLM), and decides auto-approve vs. route
to human review.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from ..config import settings
from . import duty


@dataclass
class Candidate:
    lever: str
    from_hs: str | None
    to_hs: str | None
    # Effective ad-valorem rates: base rate + any trade-remedy surcharges, folded
    # in by the orchestrator before evaluation.
    current_rate: float | Decimal
    proposed_rate: float | Decimal
    # Per-unit specific components for compound tariff lines.
    current_specific: float | Decimal = 0
    proposed_specific: float | Decimal = 0
    similarity: float = 0.0          # pgvector cosine similarity of the match
    graph_confirmed: bool = False    # the supporting edge/path exists in AGE
    has_ruling: bool = False
    citation_id: str | None = None
    agreement: str | None = None
    to_description: str | None = None
    rationale_basis: str | None = None  # the ALT_CLASSIFICATION rationale text
    extra: dict = field(default_factory=dict)


def confidence_score(c: Candidate) -> float:
    """Deterministic confidence from structural evidence (no LLM input)."""
    sim = max(0.0, min(1.0, float(c.similarity)))
    if c.lever == "fta_origin_qualification":
        base = 0.55 if c.graph_confirmed else 0.20
        base += 0.30 if c.agreement else 0.0
        base += 0.15 * sim
    else:  # hs_reclassification and similar code-shift levers
        base = 0.30
        base += 0.30 if c.graph_confirmed else 0.0   # ALT_CLASSIFICATION edge exists
        base += 0.20 if c.has_ruling else 0.0        # supporting ruling exists
        base += 0.20 * sim
    return round(min(base, 0.99), 3)


def _graph_path(product: dict, c: Candidate) -> list[dict]:
    sku = product.get("sku") or f"id:{product.get('id')}"
    if c.lever == "fta_origin_qualification":
        path = [
            {"from": f"Product:{sku}", "rel": "ORIGIN", "to": f"Country:{product.get('origin_iso')}"},
            {"from": f"TradeAgreement:{c.agreement}", "rel": "INCLUDES",
             "to": f"Country:{product.get('origin_iso')}"},
            {"from": f"TradeAgreement:{c.agreement}", "rel": "COVERS", "to": f"HSCode:{c.to_hs}"},
        ]
        return path
    path = [
        {"from": f"Product:{sku}", "rel": "CLASSIFIED_AS", "to": f"HSCode:{c.from_hs}"},
    ]
    if c.graph_confirmed:
        # A defensible alternative backed by an ALT_CLASSIFICATION edge (and,
        # where present, a SUPPORTS ruling).
        path.append(
            {"from": f"HSCode:{c.from_hs}", "rel": "ALT_CLASSIFICATION", "to": f"HSCode:{c.to_hs}"}
        )
        if c.citation_id:
            path.append(
                {"from": f"Ruling:{c.citation_id}", "rel": "SUPPORTS", "to": f"HSCode:{c.to_hs}"}
            )
    else:
        # Vector-similarity lead only — no graph edge exists yet; say so honestly.
        path.append(
            {"from": f"HSCode:{c.from_hs}", "rel": "SEMANTIC_MATCH", "to": f"HSCode:{c.to_hs}"}
        )
    return path


def evaluate(product: dict, c: Candidate) -> dict:
    """Return a recommendation row (sans id/created_at/rationale)."""
    value = product["declared_value"]
    qty = product.get("unit_count") or 1

    current_duty = duty.line_duty(value, qty, c.current_rate, c.current_specific)
    proposed_duty = duty.line_duty(value, qty, c.proposed_rate, c.proposed_specific)
    sav = current_duty - proposed_duty

    confidence = confidence_score(c)
    approved = confidence >= settings.confidence_threshold and sav > 0
    status = "auto_approved" if approved else "needs_review"

    return {
        "product_id": product["id"],
        "lever": c.lever,
        "from_hs": c.from_hs,
        "to_hs": c.to_hs,
        "current_duty": current_duty,
        "proposed_duty": proposed_duty,
        "saving": sav,
        "currency": settings.default_currency,
        "citation_id": c.citation_id,
        "confidence": confidence,
        "status": status,
        "graph_path": _graph_path(product, c),
    }
