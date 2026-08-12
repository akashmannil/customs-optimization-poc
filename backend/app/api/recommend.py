"""Recommendation review queue + broker decisions (stage 8)."""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import PlainTextResponse
from psycopg.rows import dict_row

from ..db import connection
from ..models import CorrectionIn

router = APIRouter(prefix="/api/recommendations", tags=["recommendations"])
corrections_router = APIRouter(prefix="/api/corrections", tags=["corrections"])

_DECISION_STATUS = {
    "approve": "broker_approved",
    "modify": "broker_approved",
    "reject": "rejected",
}


@router.get("")
async def list_recommendations(status: str | None = Query(default=None)):
    sql = (
        "SELECT r.*, p.sku, p.description AS product_description, "
        "p.origin_iso, p.dest_iso, c.citation "
        "FROM recommendations r "
        "JOIN products p ON r.product_id = p.id "
        "LEFT JOIN customs_rulings c ON r.citation_id = c.id "
    )
    params: tuple = ()
    if status:
        sql += "WHERE r.status = %s "
        params = (status,)
    else:
        # Superseded rows are history, not work items; ask for them explicitly
        # via ?status=superseded.
        sql += "WHERE r.status <> 'superseded' "
    sql += "ORDER BY r.saving DESC"
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(sql, params)
        return await cur.fetchall()


@router.post("/{rec_id}/decision")
async def decide(rec_id: int, decision: CorrectionIn):
    new_status = _DECISION_STATUS.get(decision.decision)
    if new_status is None:
        raise HTTPException(status_code=400, detail="decision must be approve|reject|modify")
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute("SELECT id FROM recommendations WHERE id = %s", (rec_id,))
        if not await cur.fetchone():
            raise HTTPException(status_code=404, detail="Recommendation not found.")
        await cur.execute(
            "UPDATE recommendations SET status = %s WHERE id = %s", (new_status, rec_id)
        )
        await cur.execute(
            "INSERT INTO corrections (recommendation_id, decision, corrected_hs, notes) "
            "VALUES (%s,%s,%s,%s) RETURNING *",
            (rec_id, decision.decision, decision.corrected_hs, decision.notes),
        )
        correction = await cur.fetchone()
    return {"status": new_status, "correction": correction}


@corrections_router.get("/export")
async def export_corrections():
    """Broker decisions as JSONL — the labeled set for future LoRA fine-tuning
    (plan Phase 5): product attributes -> decided HS outcome."""
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT p.description, p.materials, p.origin_iso, p.declared_value, "
            "       r.lever, r.from_hs, r.to_hs, r.confidence, "
            "       c.decision, c.corrected_hs, c.notes, c.created_at "
            "FROM corrections c "
            "JOIN recommendations r ON c.recommendation_id = r.id "
            "JOIN products p ON r.product_id = p.id "
            "ORDER BY c.created_at"
        )
        rows = await cur.fetchall()
    lines = []
    for r in rows:
        decided_hs = r["corrected_hs"] or (r["to_hs"] if r["decision"] != "reject" else r["from_hs"])
        lines.append(json.dumps({
            "description": r["description"],
            "materials": r["materials"],
            "origin_iso": r["origin_iso"],
            "declared_value": float(r["declared_value"]) if r["declared_value"] is not None else None,
            "lever": r["lever"],
            "proposed": {"from_hs": r["from_hs"], "to_hs": r["to_hs"],
                         "confidence": float(r["confidence"])},
            "decision": r["decision"],
            "decided_hs": decided_hs,
            "notes": r["notes"],
            "decided_at": r["created_at"].isoformat(),
        }))
    return PlainTextResponse("\n".join(lines), media_type="application/x-ndjson")
