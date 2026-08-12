"""Deterministic rules engine — the trust boundary.

All duty, tax, landed-cost and saving figures are computed here with Decimal
arithmetic. The LLM never produces a final number; it only proposes candidate
levers, reads documents into structured fields, and writes the human-readable
justification.
"""
from . import margin, tax
from .duty import (
    DutyBreakdown,
    MeasureCharge,
    ad_valorem_duty,
    assess_duty,
    deferral_benefit,
    line_duty,
    line_value,
    measure_charge,
    saving,
)
from .engine import Candidate, RateSpec, build_provenance, confidence_score, evaluate
from .levers import AUTO_LEVERS, LEVERS, Lever, always_review, levers_for
from .tax import TaxAssessment, TaxCharge, assess_taxes, select_applicable

__all__ = [
    # duty
    "ad_valorem_duty",
    "assess_duty",
    "deferral_benefit",
    "line_duty",
    "line_value",
    "measure_charge",
    "saving",
    "DutyBreakdown",
    "MeasureCharge",
    # engine
    "Candidate",
    "RateSpec",
    "build_provenance",
    "confidence_score",
    "evaluate",
    # levers
    "LEVERS",
    "AUTO_LEVERS",
    "Lever",
    "levers_for",
    "always_review",
    # tax
    "assess_taxes",
    "select_applicable",
    "TaxAssessment",
    "TaxCharge",
    "tax",
    # margin
    "margin",
]
