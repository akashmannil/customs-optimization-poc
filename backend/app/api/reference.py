"""Reference data: jurisdictions, tariff schedules, treatments, taxes, programs,
and the lever catalog.

Every rate-bearing endpoint takes an `as_of` date and reports the rule version
behind each row, so the UI can always show which edition of the rules it is
looking at.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Query
from psycopg.rows import dict_row

from ..config import settings
from ..db import connection
from ..pipeline import retrieve
from ..rules import LEVERS

router = APIRouter(prefix="/api", tags=["reference"])


@router.get("/jurisdictions")
async def jurisdictions():
    async with connection() as conn:
        rows = await retrieve.jurisdictions(conn)
    return {"default": settings.default_jurisdiction, "jurisdictions": rows}


@router.get("/levers")
async def levers(jurisdiction: str | None = Query(default=None)):
    return [
        {
            "key": l.key, "label": l.label, "description": l.description,
            "auto": l.auto, "category": l.category,
            "jurisdictions": list(l.jurisdictions),
            "always_review": l.always_review, "requires": list(l.requires),
            "available": l.available_in(jurisdiction),
        }
        for l in LEVERS.values()
    ]


@router.get("/treatments")
async def treatments(
    jurisdiction: str = Query(default=None),
    origin: str | None = Query(default=None),
    as_of: date | None = Query(default=None),
):
    """Treatment columns for a schedule, flagged with whether an origin qualifies."""
    jur = jurisdiction or settings.default_jurisdiction
    costing_date = as_of or date.today()
    async with connection() as conn:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                "SELECT t.jurisdiction_iso, t.code, t.name, t.treatment_no, t.agreement_id, "
                "       t.requires_origin_proof, t.proof_document, t.is_default, t.rank, "
                "       t.notes, a.name AS agreement_name, a.rules_of_origin, "
                "       a.source_url AS agreement_url "
                "FROM tariff_treatments t "
                "LEFT JOIN trade_agreements a ON a.id = t.agreement_id "
                "WHERE t.jurisdiction_iso = %s ORDER BY t.rank",
                (jur,),
            )
            rows = await cur.fetchall()
        eligible = {t["code"] for t in await retrieve.eligible_treatments(
            conn, jur, origin, costing_date
        )}
    return [{**r, "eligible": r["code"] in eligible if origin else None} for r in rows]


@router.get("/tariff-items")
async def tariff_items(
    jurisdiction: str | None = Query(default=None),
    as_of: date | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=200, le=1000),
):
    """The tariff schedule with each item's rate columns in force on `as_of`."""
    jur = jurisdiction or settings.default_jurisdiction
    costing_date = as_of or date.today()
    async with connection() as conn:
        async with conn.cursor(row_factory=dict_row) as cur:
            sql = (
                "SELECT jurisdiction_iso, code, description, chapter, section, uom, notes "
                "FROM hs_codes WHERE jurisdiction_iso = %(jur)s"
            )
            params: dict = {"jur": jur, "limit": limit}
            if search:
                sql += " AND (code ILIKE %(q)s OR description ILIKE %(q)s)"
                params["q"] = f"%{search}%"
            await cur.execute(sql + " ORDER BY code LIMIT %(limit)s", params)
            items = await cur.fetchall()
        for item in items:
            item["rates"] = await retrieve.rates_for_code(
                conn, jur, item["code"], costing_date
            )
    return {"jurisdiction": jur, "as_of": costing_date.isoformat(), "items": items}


@router.get("/measures")
async def measures(
    jurisdiction: str | None = Query(default=None),
    as_of: date | None = Query(default=None),
):
    """Surtax orders, SIMA findings and Section 301 actions in force on `as_of`."""
    jur = jurisdiction or settings.default_jurisdiction
    costing_date = as_of or date.today()
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT m.*, v.label AS rule_version, c.name AS origin_name "
            "FROM trade_measures m "
            "LEFT JOIN rule_versions v ON m.rule_version_id = v.id "
            "LEFT JOIN countries c ON c.iso = m.origin_iso "
            "WHERE m.jurisdiction_iso = %(jur)s "
            "  AND %(as_of)s >= m.effective_from "
            "  AND (m.effective_to IS NULL OR %(as_of)s < m.effective_to) "
            "ORDER BY m.kind, m.ad_valorem DESC",
            {"jur": jur, "as_of": costing_date},
        )
        return await cur.fetchall()


@router.get("/taxes")
async def taxes(
    jurisdiction: str | None = Query(default=None),
    as_of: date | None = Query(default=None),
):
    jur = jurisdiction or settings.default_jurisdiction
    costing_date = as_of or date.today()
    async with connection() as conn:
        rows = await retrieve.tax_rows(conn, jur, costing_date)
        regions = await retrieve.tax_regions(conn, jur, costing_date)
    return {"jurisdiction": jur, "as_of": costing_date.isoformat(),
            "regions": regions, "rates": rows}


@router.get("/programs")
async def programs(
    jurisdiction: str | None = Query(default=None),
    as_of: date | None = Query(default=None),
):
    jur = jurisdiction or settings.default_jurisdiction
    costing_date = as_of or date.today()
    async with connection() as conn:
        return await retrieve.relief_programs(conn, jur, costing_date)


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


@router.get("/rulings")
async def rulings(jurisdiction: str | None = Query(default=None)):
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        sql = ("SELECT id, jurisdiction_iso, citation, ruling_kind, ruling_text, hs_code, "
               "issued_on, source_url FROM customs_rulings")
        params: tuple = ()
        if jurisdiction:
            sql += " WHERE jurisdiction_iso = %s"
            params = (jurisdiction,)
        await cur.execute(sql + " ORDER BY issued_on DESC NULLS LAST", params)
        return await cur.fetchall()
