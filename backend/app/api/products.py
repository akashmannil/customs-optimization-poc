"""Products: list, detail, manual create, optimize, recommendations."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from psycopg.rows import dict_row

from ..db import connection
from ..models import ManualProductIn
from ..pipeline import create_manual_product, optimize_product

router = APIRouter(prefix="/api/products", tags=["products"])

# Explicit columns — never SELECT * here (it would ship the embedding vector).
_COLS = (
    "p.id, p.sku, p.description, p.materials, p.declared_value, p.sell_price, "
    "p.freight_per_unit, p.weight_kg, p.unit_count, p.origin_iso, p.dest_iso, "
    "p.current_hs_code, p.department_id, p.document_id, p.status, p.created_at"
)
_JOINED = (
    f"SELECT {_COLS}, d.name AS department, "
    "h.description AS current_hs_description, h.duty_rate AS current_duty_rate "
    "FROM products p "
    "LEFT JOIN departments d ON p.department_id = d.id "
    "LEFT JOIN hs_codes h ON p.current_hs_code = h.code"
)


@router.get("")
async def list_products():
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_JOINED + " ORDER BY p.created_at DESC")
        return await cur.fetchall()


@router.post("")
async def create_product(payload: ManualProductIn):
    product = await create_manual_product(payload)
    recommendations = await optimize_product(product["id"])
    return {"product": product, "recommendations": recommendations}


@router.get("/{product_id}")
async def get_product(product_id: int):
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_JOINED + " WHERE p.id = %s", (product_id,))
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
async def optimize(product_id: int):
    return await optimize_product(product_id)


@router.get("/{product_id}/recommendations")
async def product_recommendations(product_id: int):
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT * FROM recommendations "
            "WHERE product_id = %s AND status <> 'superseded' ORDER BY saving DESC",
            (product_id,),
        )
        return await cur.fetchall()
