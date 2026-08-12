"""Products: list, detail, manual create, optimize, recommendations."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, HTTPException, Query
from psycopg.rows import dict_row

from ..db import connection
from ..models import ManualProductIn
from ..pipeline import create_manual_product, optimize_product

router = APIRouter(prefix="/api/products", tags=["products"])

# Explicit columns — never SELECT * here (it would ship the embedding vector).
_COLS = (
    "p.id, p.sku, p.description, p.materials, p.declared_value, p.sell_price, "
    "p.freight_per_unit, p.weight_kg, p.unit_count, p.origin_iso, p.dest_iso, "
    "p.province_code, p.current_hs_code, p.treatment_code, p.department_id, "
    "p.document_id, p.status, p.created_at"
)

# The current rate is a date-scoped lookup, not a column: it depends on which
# treatment column the line claims and which edition of the tariff is in force.
_JOINED = (
    f"SELECT {_COLS}, d.name AS department, j.currency, j.authority, "
    "       h.description AS current_hs_description, "
    "       r.ad_valorem AS current_duty_rate, r.specific_rate AS current_specific_rate, "
    "       v.label AS rate_rule_version "
    "FROM products p "
    "LEFT JOIN departments d ON p.department_id = d.id "
    "LEFT JOIN jurisdictions j ON p.dest_iso = j.iso "
    "LEFT JOIN hs_codes h ON h.jurisdiction_iso = p.dest_iso AND h.code = p.current_hs_code "
    "LEFT JOIN LATERAL ("
    "    SELECT tr.ad_valorem, tr.specific_rate, tr.rule_version_id "
    "    FROM tariff_rates tr "
    "    WHERE tr.jurisdiction_iso = p.dest_iso AND tr.hs_code = p.current_hs_code "
    "      AND tr.treatment_code = COALESCE(p.treatment_code, 'MFN') "
    "      AND (%(as_of)s >= tr.effective_from "
    "           AND (tr.effective_to IS NULL OR %(as_of)s < tr.effective_to)) "
    "    ORDER BY tr.effective_from DESC LIMIT 1"
    ") r ON true "
    "LEFT JOIN rule_versions v ON r.rule_version_id = v.id"
)


@router.get("")
async def list_products(
    as_of: date | None = Query(default=None),
    jurisdiction: str | None = Query(default=None),
):
    params = {"as_of": as_of or date.today(), "jur": jurisdiction}
    sql = _JOINED + (" WHERE p.dest_iso = %(jur)s" if jurisdiction else "")
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(sql + " ORDER BY p.created_at DESC", params)
        return await cur.fetchall()


@router.post("")
async def create_product(payload: ManualProductIn):
    product = await create_manual_product(payload)
    recommendations = await optimize_product(product["id"])
    return {"product": product, "recommendations": recommendations}


@router.get("/{product_id}")
async def get_product(product_id: int, as_of: date | None = Query(default=None)):
    params = {"as_of": as_of or date.today(), "pid": product_id}
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_JOINED + " WHERE p.id = %(pid)s", params)
        product = await cur.fetchone()
        if not product:
            raise HTTPException(status_code=404, detail="Product not found.")
        await cur.execute(
            "SELECT * FROM recommendations "
            "WHERE product_id = %s AND status <> 'superseded' ORDER BY saving DESC",
            (product_id,),
        )
        product["recommendations"] = await cur.fetchall()
    return product


@router.post("/{product_id}/optimize")
async def optimize(product_id: int, as_of: date | None = Query(default=None)):
    return await optimize_product(product_id, as_of)


@router.get("/{product_id}/recommendations")
async def product_recommendations(product_id: int):
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT * FROM recommendations "
            "WHERE product_id = %s AND status <> 'superseded' ORDER BY saving DESC",
            (product_id,),
        )
        return await cur.fetchall()
