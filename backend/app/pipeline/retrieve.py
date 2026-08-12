"""Stage 4 — retrieve candidates.

pgvector supplies semantic candidates (HS codes / rulings that *look* like the
product); the graph helpers in app.graph then confirm a defensible relationship
actually exists. Attribute lookups (rates, descriptions) come from the relational
tables — the single source of truth.
"""
from __future__ import annotations

from decimal import Decimal

import numpy as np
import psycopg

from psycopg.rows import dict_row


def _vec(embedding: list[float]) -> np.ndarray:
    return np.asarray(embedding, dtype=np.float32)


async def code_info(conn: psycopg.AsyncConnection, code: str) -> dict | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT code, description, duty_rate, specific_rate "
            "FROM hs_codes WHERE code = %s",
            (code,),
        )
        return await cur.fetchone()


async def remedies(
    conn: psycopg.AsyncConnection, code: str, origin_iso: str | None
) -> tuple[Decimal, list[str]]:
    """Total trade-remedy surcharge (and names) stacking on a code for an origin.

    Remedies match by HS-prefix, so reclassifying onto a line outside a remedy
    list is itself a saving lever — both current and candidate codes get this
    lookup before duty math."""
    if not origin_iso:
        return Decimal("0"), []
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT name, rate FROM trade_remedies "
            "WHERE origin_iso = %s AND %s LIKE hs_prefix || '%%'",
            (origin_iso, code),
        )
        rows = await cur.fetchall()
    total = sum((r["rate"] for r in rows), start=Decimal("0"))
    return total, [r["name"] for r in rows]


async def classify(conn: psycopg.AsyncConnection, embedding: list[float]) -> str | None:
    """Best semantic HS-code match — used to infer a current classification when
    a document doesn't state one."""
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT code FROM hs_codes WHERE embedding IS NOT NULL "
            "ORDER BY embedding <=> %s LIMIT 1",
            (_vec(embedding),),
        )
        row = await cur.fetchone()
        return row["code"] if row else None


async def code_similarity(
    conn: psycopg.AsyncConnection, embedding: list[float], code: str
) -> float:
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT 1 - (embedding <=> %s) AS sim FROM hs_codes "
            "WHERE code = %s AND embedding IS NOT NULL",
            (_vec(embedding), code),
        )
        row = await cur.fetchone()
        return float(row["sim"]) if row and row["sim"] is not None else 0.0


async def semantic_hs_candidates(
    conn: psycopg.AsyncConnection,
    embedding: list[float],
    exclude_code: str | None,
    max_rate,
    k: int,
) -> list[dict]:
    """Top-k semantically similar HS codes with a strictly lower duty rate."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT code, description, duty_rate, specific_rate, "
            "1 - (embedding <=> %s) AS similarity "
            "FROM hs_codes "
            "WHERE embedding IS NOT NULL AND code <> %s AND duty_rate < %s "
            "ORDER BY embedding <=> %s LIMIT %s",
            (_vec(embedding), exclude_code or "", max_rate, _vec(embedding), k),
        )
        return await cur.fetchall()


async def preferential_rate(
    conn: psycopg.AsyncConnection, agreement_id: str, hs_code: str
):
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT rate FROM preferential_rates WHERE agreement_id = %s AND hs_code = %s",
            (agreement_id, hs_code),
        )
        row = await cur.fetchone()
        return row["rate"] if row else None
