"""Reference data: the lever catalog and tariff/agreement lookups."""
from __future__ import annotations

from fastapi import APIRouter
from psycopg.rows import dict_row

from ..db import connection
from ..rules import LEVERS

router = APIRouter(prefix="/api", tags=["reference"])


@router.get("/levers")
async def levers():
    return [
        {"key": l.key, "label": l.label, "description": l.description, "auto": l.auto}
        for l in LEVERS.values()
    ]


@router.get("/hs-codes")
async def hs_codes():
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT code, description, duty_rate, chapter FROM hs_codes ORDER BY code"
        )
        return await cur.fetchall()


@router.get("/departments")
async def departments():
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute("SELECT id, name, owner FROM departments ORDER BY name")
        return await cur.fetchall()


@router.get("/countries")
async def countries():
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute("SELECT iso, name FROM countries ORDER BY name")
        return await cur.fetchall()
