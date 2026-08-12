"""Cost dashboard + per-product report.

The dashboard headline uses each product's single best recommendation (highest
saving), so overlapping levers on one product are never double-counted.
"""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, HTTPException
from psycopg.rows import dict_row

from ..db import connection
from ..rules import duty, margin

router = APIRouter(prefix="/api", tags=["reports"])

# DISTINCT ON picks the top-saving live recommendation per product.
_BEST = (
    "SELECT DISTINCT ON (product_id) product_id, lever, from_hs, to_hs, "
    "current_duty, proposed_duty, saving, currency, status "
    "FROM recommendations WHERE status <> 'superseded' "
    "ORDER BY product_id, saving DESC"
)


async def _portfolio_totals(cur) -> dict:
    """Baseline duty / revenue / margin across ALL classified products, computed
    by the rules engine so arithmetic lives in one place."""
    await cur.execute(
        "SELECT p.declared_value, p.sell_price, p.freight_per_unit, p.unit_count, "
        "       h.duty_rate, h.specific_rate, "
        "       COALESCE((SELECT SUM(t.rate) FROM trade_remedies t "
        "                 WHERE t.origin_iso = p.origin_iso "
        "                   AND h.code LIKE t.hs_prefix || '%%'), 0) AS surcharge "
        "FROM products p JOIN hs_codes h ON p.current_hs_code = h.code"
    )
    duty_total = revenue = margin_total = Decimal("0")
    priced = 0
    for r in await cur.fetchall():
        line = duty.line_duty(
            r["declared_value"], r["unit_count"],
            r["duty_rate"] + r["surcharge"], r["specific_rate"],
        )
        duty_total += line
        m = margin.line_margin(
            r["sell_price"], r["declared_value"], r["freight_per_unit"],
            r["unit_count"], line,
        )
        if m["revenue"] is not None:
            priced += 1
            revenue += m["revenue"]
            margin_total += m["margin"]
    return {
        "current_duty_total": duty_total,
        "portfolio_revenue": revenue,
        "portfolio_margin": margin_total,
        "priced_products": priced,
    }


@router.get("/dashboard")
async def dashboard():
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute("SELECT count(*) AS n FROM products")
        products_count = (await cur.fetchone())["n"]
        await cur.execute("SELECT count(*) AS n FROM recommendations")
        recommendations_count = (await cur.fetchone())["n"]

        # Headline totals from the best recommendation per product.
        await cur.execute(
            f"""
            WITH best AS ({_BEST})
            SELECT
              COALESCE(SUM(current_duty), 0)  AS flagged_duty_total,
              COALESCE(SUM(proposed_duty), 0) AS proposed_duty_total,
              COALESCE(SUM(saving), 0)        AS total_potential_saving,
              COALESCE(SUM(saving) FILTER (
                WHERE status IN ('auto_approved','broker_approved')), 0) AS captured_saving,
              COALESCE(SUM(saving) FILTER (WHERE status = 'needs_review'), 0) AS pending_saving,
              count(*) AS products_with_opportunity
            FROM best
            """
        )
        totals = await cur.fetchone()
        portfolio = await _portfolio_totals(cur)
        totals.update(portfolio)
        # Margin if every product's best saving were captured entirely by the
        # company (customer_share=0) — the upper bound the workbench tunes within.
        totals["portfolio_margin_after_potential"] = (
            portfolio["portfolio_margin"] + totals["total_potential_saving"]
        )

        await cur.execute(
            f"""
            WITH best AS ({_BEST})
            SELECT COALESCE(d.name, 'Unassigned') AS department,
                   count(*) AS products,
                   COALESCE(SUM(b.saving), 0) AS saving
            FROM best b
            JOIN products p ON b.product_id = p.id
            LEFT JOIN departments d ON p.department_id = d.id
            GROUP BY COALESCE(d.name, 'Unassigned')
            ORDER BY saving DESC
            """
        )
        by_department = await cur.fetchall()

        await cur.execute(
            """
            SELECT lever, count(*) AS count, COALESCE(SUM(saving), 0) AS saving
            FROM recommendations WHERE status <> 'superseded'
            GROUP BY lever ORDER BY saving DESC
            """
        )
        by_lever = await cur.fetchall()

        await cur.execute(
            "SELECT status, count(*) AS count FROM recommendations GROUP BY status"
        )
        by_status = await cur.fetchall()

    return {
        "products_count": products_count,
        "recommendations_count": recommendations_count,
        **totals,
        "by_department": by_department,
        "by_lever": by_lever,
        "by_status": by_status,
    }


@router.get("/reports/product/{product_id}")
async def product_report(product_id: int):
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT p.id, p.sku, p.description, p.materials, p.declared_value, "
            "p.unit_count, p.origin_iso, p.dest_iso, p.current_hs_code, p.status, "
            "h.description AS current_hs_description, h.duty_rate AS current_duty_rate, "
            "d.name AS department "
            "FROM products p "
            "LEFT JOIN hs_codes h ON p.current_hs_code = h.code "
            "LEFT JOIN departments d ON p.department_id = d.id "
            "WHERE p.id = %s",
            (product_id,),
        )
        product = await cur.fetchone()
        if not product:
            raise HTTPException(status_code=404, detail="Product not found.")
        await cur.execute(
            "SELECT r.*, c.citation, c.ruling_text "
            "FROM recommendations r "
            "LEFT JOIN customs_rulings c ON r.citation_id = c.id "
            "WHERE r.product_id = %s AND r.status <> 'superseded' "
            "ORDER BY r.saving DESC",
            (product_id,),
        )
        product["recommendations"] = await cur.fetchall()
    return product
