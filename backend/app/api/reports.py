"""Cost dashboard + per-product report.

The dashboard headline uses each product's single best recommendation (highest
saving), so overlapping levers on one line are never double-counted.

Portfolio duty and margin are **not** derived in SQL. SQL fetches the rate,
measure and tax rows in force on the costing date; the arithmetic runs through
`rules/` like every other figure in the system, so there is exactly one
implementation of what a duty is. Totals are reported per currency, because
adding CAD to USD would be a lie dressed as a number.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Query
from psycopg.rows import dict_row

from ..db import connection
from ..pipeline import retrieve
from ..rules import duty, margin, tax

router = APIRouter(prefix="/api", tags=["reports"])

# DISTINCT ON picks the top-saving live recommendation per product.
_BEST = (
    "SELECT DISTINCT ON (product_id) product_id, lever, from_hs, to_hs, "
    "current_duty, proposed_duty, saving, currency, status "
    "FROM recommendations WHERE status <> 'superseded' "
    "ORDER BY product_id, saving DESC"
)


async def _portfolio_totals(conn, as_of: date) -> dict:
    """Baseline duty / tax float / revenue / margin across all classified products.

    One pass per product: fetch the rows in force, then hand them to the rules
    engine. Fine for a POC book; the shape generalises to a batch job.
    """
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT p.id, p.declared_value, p.sell_price, p.freight_per_unit, "
            "       p.unit_count, p.origin_iso, p.dest_iso, p.province_code, "
            "       p.current_hs_code, COALESCE(p.treatment_code, 'MFN') AS treatment_code, "
            "       j.currency "
            "FROM products p "
            "JOIN jurisdictions j ON j.iso = p.dest_iso "
            "WHERE p.current_hs_code IS NOT NULL"
        )
        rows = await cur.fetchall()

    tax_cache: dict[str, list[dict]] = {}
    per_currency: dict[str, dict] = defaultdict(lambda: {
        "current_duty_total": Decimal("0"), "portfolio_revenue": Decimal("0"),
        "portfolio_margin": Decimal("0"), "portfolio_landed": Decimal("0"),
        "recoverable_tax_total": Decimal("0"), "non_recoverable_tax_total": Decimal("0"),
        "priced_products": 0, "products": 0,
    })

    for r in rows:
        jur, ccy = r["dest_iso"], r["currency"]
        rate = await retrieve.tariff_rate(conn, jur, r["current_hs_code"],
                                          r["treatment_code"], as_of)
        if not rate:
            rate = await retrieve.tariff_rate(
                conn, jur, r["current_hs_code"],
                await retrieve.default_treatment(conn, jur), as_of,
            )
        if not rate:
            continue
        measures = await retrieve.measures(conn, jur, r["current_hs_code"],
                                           r["origin_iso"], as_of)
        if jur not in tax_cache:
            tax_cache[jur] = await retrieve.tax_rows(conn, jur, as_of)

        assessed = duty.assess_duty(
            r["declared_value"], r["unit_count"], r["treatment_code"],
            rate["ad_valorem"], rate["specific_rate"], measures,
        )
        taxes = tax.assess_taxes(
            tax_cache[jur], assessed.value_for_duty, assessed.total_duty,
            r["province_code"],
        )
        m = margin.line_margin(
            r["sell_price"], r["declared_value"], r["freight_per_unit"],
            r["unit_count"], assessed.total_duty, taxes.non_recoverable, taxes.recoverable,
        )

        bucket = per_currency[ccy]
        bucket["products"] += 1
        bucket["current_duty_total"] += assessed.total_duty
        bucket["portfolio_landed"] += m["landed"]
        bucket["recoverable_tax_total"] += taxes.recoverable
        bucket["non_recoverable_tax_total"] += taxes.non_recoverable
        if m["revenue"] is not None:
            bucket["priced_products"] += 1
            bucket["portfolio_revenue"] += m["revenue"]
            bucket["portfolio_margin"] += m["margin"]

    return dict(per_currency)


@router.get("/dashboard")
async def dashboard(
    as_of: date | None = Query(default=None),
    currency: str | None = Query(default=None),
):
    costing_date = as_of or date.today()
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute("SELECT count(*) AS n FROM products")
        products_count = (await cur.fetchone())["n"]
        await cur.execute("SELECT count(*) AS n FROM recommendations")
        recommendations_count = (await cur.fetchone())["n"]

        # Headline totals from the best recommendation per product, per currency.
        await cur.execute(
            f"""
            WITH best AS ({_BEST})
            SELECT currency,
              COALESCE(SUM(current_duty), 0)  AS flagged_duty_total,
              COALESCE(SUM(proposed_duty), 0) AS proposed_duty_total,
              COALESCE(SUM(saving), 0)        AS total_potential_saving,
              COALESCE(SUM(saving) FILTER (
                WHERE status IN ('auto_approved','broker_approved')), 0) AS captured_saving,
              COALESCE(SUM(saving) FILTER (WHERE status = 'needs_review'), 0) AS pending_saving,
              count(*) AS products_with_opportunity
            FROM best GROUP BY currency
            """
        )
        by_currency_recs = {r["currency"]: r for r in await cur.fetchall()}

        portfolio = await _portfolio_totals(conn, costing_date)

        currencies = sorted(set(portfolio) | set(by_currency_recs))
        chosen = currency or (currencies[0] if currencies else "CAD")
        blocks = {}
        for ccy in currencies:
            base = portfolio.get(ccy, {})
            recs = by_currency_recs.get(ccy, {})
            block = {
                **{k: v for k, v in base.items()},
                **{k: v for k, v in recs.items() if k != "currency"},
            }
            block.setdefault("total_potential_saving", Decimal("0"))
            block.setdefault("captured_saving", Decimal("0"))
            block.setdefault("pending_saving", Decimal("0"))
            block.setdefault("flagged_duty_total", Decimal("0"))
            block.setdefault("proposed_duty_total", Decimal("0"))
            block.setdefault("products_with_opportunity", 0)
            block.setdefault("portfolio_margin", Decimal("0"))
            # Margin if every product's best saving were captured entirely by the
            # company (customer_share=0) — the upper bound the workbench tunes within.
            block["portfolio_margin_after_potential"] = (
                block["portfolio_margin"] + block["total_potential_saving"]
            )
            blocks[ccy] = block

        await cur.execute(
            f"""
            WITH best AS ({_BEST})
            SELECT COALESCE(d.name, 'Unassigned') AS department, b.currency,
                   count(*) AS products,
                   COALESCE(SUM(b.saving), 0) AS saving
            FROM best b
            JOIN products p ON b.product_id = p.id
            LEFT JOIN departments d ON p.department_id = d.id
            GROUP BY COALESCE(d.name, 'Unassigned'), b.currency
            ORDER BY saving DESC
            """
        )
        by_department = await cur.fetchall()

        await cur.execute(
            """
            SELECT lever, currency, count(*) AS count, COALESCE(SUM(saving), 0) AS saving
            FROM recommendations WHERE status <> 'superseded'
            GROUP BY lever, currency ORDER BY saving DESC
            """
        )
        by_lever = await cur.fetchall()

        await cur.execute(
            "SELECT status, count(*) AS count FROM recommendations GROUP BY status"
        )
        by_status = await cur.fetchall()

        await cur.execute(
            "SELECT p.dest_iso AS jurisdiction, j.name, j.currency, count(*) AS products "
            "FROM products p JOIN jurisdictions j ON j.iso = p.dest_iso "
            "GROUP BY p.dest_iso, j.name, j.currency ORDER BY products DESC"
        )
        by_jurisdiction = await cur.fetchall()

        await cur.execute(
            "SELECT label, title, jurisdiction_iso, effective_from, status "
            "FROM rule_versions WHERE status = 'active' ORDER BY effective_from DESC LIMIT 6"
        )
        active_rules = await cur.fetchall()

    return {
        "as_of": costing_date.isoformat(),
        "products_count": products_count,
        "recommendations_count": recommendations_count,
        "currencies": currencies,
        "currency": chosen,
        "totals": blocks.get(chosen, {}),
        "by_currency": blocks,
        "by_department": by_department,
        "by_lever": by_lever,
        "by_status": by_status,
        "by_jurisdiction": by_jurisdiction,
        "active_rule_versions": active_rules,
    }


@router.get("/reports/product/{product_id}")
async def product_report(product_id: int, as_of: date | None = Query(default=None)):
    costing_date = as_of or date.today()
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT p.id, p.sku, p.description, p.materials, p.declared_value, "
            "p.unit_count, p.origin_iso, p.dest_iso, p.province_code, p.current_hs_code, "
            "p.treatment_code, p.status, h.description AS current_hs_description, "
            "d.name AS department, j.currency, j.authority "
            "FROM products p "
            "LEFT JOIN hs_codes h ON h.jurisdiction_iso = p.dest_iso "
            "                    AND h.code = p.current_hs_code "
            "LEFT JOIN departments d ON p.department_id = d.id "
            "LEFT JOIN jurisdictions j ON j.iso = p.dest_iso "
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

        jur = product["dest_iso"]
        if jur and product["current_hs_code"]:
            product["rate_columns"] = await retrieve.rates_for_code(
                conn, jur, product["current_hs_code"], costing_date
            )
            product["measures"] = await retrieve.measures(
                conn, jur, product["current_hs_code"], product["origin_iso"], costing_date
            )
            product["eligible_treatments"] = await retrieve.eligible_treatments(
                conn, jur, product["origin_iso"], costing_date
            )
    product["as_of"] = costing_date.isoformat()
    return product
