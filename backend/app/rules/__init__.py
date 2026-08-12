"""Deterministic rules engine — the trust boundary.

All duty figures and savings are computed here with Decimal arithmetic. The LLM
never produces a final number; it only proposes candidate levers and writes the
human-readable justification.
"""
from . import margin
from .duty import ad_valorem_duty, line_duty, line_value, saving
from .engine import Candidate, evaluate
from .levers import LEVERS, Lever

__all__ = [
    "ad_valorem_duty",
    "line_duty",
    "line_value",
    "saving",
    "Candidate",
    "evaluate",
    "LEVERS",
    "Lever",
    "margin",
]
