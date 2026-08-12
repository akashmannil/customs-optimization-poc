"""The processing pipeline.

1 upload → 2 parse/OCR → 3 extract fields → 4 retrieve candidates
(pgvector + graph, scoped by jurisdiction and as-of date) → 5 reason (LLM) →
6 validate and cost (rules engine) → 7 cost report → 8 log correction.
"""
from . import retrieve
from .orchestrator import (
    create_manual_product,
    ingest_document,
    load_scenario,
    optimize_product,
)
from .whatif import batch_impact, finalize, portfolio_options, what_if

__all__ = [
    "ingest_document",
    "optimize_product",
    "create_manual_product",
    "load_scenario",
    "what_if",
    "finalize",
    "portfolio_options",
    "batch_impact",
    "retrieve",
]
