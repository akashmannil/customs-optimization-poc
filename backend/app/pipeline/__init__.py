"""The processing pipeline (plan Section 5).

1 upload → 2 parse/OCR → 3 extract fields → 4 retrieve candidates
(pgvector + graph) → 5 reason (LLM) → 6 validate (rules engine) →
7 cost report → 8 log correction.
"""
from .orchestrator import (
    create_manual_product,
    ingest_document,
    optimize_product,
)

__all__ = ["ingest_document", "optimize_product", "create_manual_product"]
