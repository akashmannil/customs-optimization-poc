"""Knowledge-graph explorer endpoint."""
from __future__ import annotations

from fastapi import APIRouter

from .. import graph
from ..db import connection

router = APIRouter(prefix="/api/graph", tags=["graph"])


@router.get("")
async def graph_overview(limit: int = 500):
    async with connection() as conn:
        return await graph.overview(conn, limit=limit)
