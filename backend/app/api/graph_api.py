"""Knowledge-graph explorer: structure, per-line options, and batch impact.

The explorer is interactive rather than illustrative. `/api/graph` returns the
structure, `/api/graph/options` returns every product's live options keyed the
same way the graph nodes are, and `/api/graph/impact` costs a set of toggled
selections together. Toggling a node in the UI therefore produces a real
portfolio figure from the same rules engine that produces a single line's — not
a client-side estimate.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Query

from .. import graph
from ..db import connection
from ..models import BatchImpactIn
from ..pipeline.whatif import batch_impact, portfolio_options

router = APIRouter(prefix="/api/graph", tags=["graph"])


@router.get("")
async def graph_overview(
    limit: int = Query(default=1200, le=5000),
    jurisdiction: str | None = Query(default=None),
):
    async with connection() as conn:
        return await graph.overview(conn, limit=limit, jurisdiction=jurisdiction)


@router.get("/options")
async def graph_options(
    as_of: date | None = Query(default=None),
    jurisdiction: str | None = Query(default=None),
):
    """Every product's live options, so the explorer can toggle them per node."""
    return await portfolio_options(as_of, jurisdiction)


@router.post("/impact")
async def graph_impact(body: BatchImpactIn):
    """Combined duty / margin / tax-float effect of a set of toggled options.

    At most one option per product is honoured; overlapping levers on one line
    would double-count a saving that can only be taken once.
    """
    return await batch_impact(
        [s.model_dump() for s in body.selections], body.customer_share, body.as_of
    )
