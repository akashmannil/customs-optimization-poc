"""Retrieve candidates and the rules that price them.

pgvector supplies semantic candidates (tariff items / rulings that *look* like
the product); the graph helpers in app.graph then confirm a defensible
relationship actually exists. Attribute lookups — rates, measures, taxes — come
from the relational tables, the single source of truth.

Every lookup here is scoped two ways:

  * **by jurisdiction**, because a tariff item only means something inside an
    importing country's schedule, and
  * **by date**, because rules are versioned. `as_of` selects the rows in force
    on a given day: `effective_from <= as_of < effective_to`. Re-costing a
    two-year-old entry at today's rates is a common and expensive mistake; here
    it is simply a different argument.

Each rate-bearing row is returned with the label of the rule version that
produced it, so the figure can always name its source.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import numpy as np
import psycopg
from psycopg.rows import dict_row

# The predicate every date-versioned lookup shares.
IN_FORCE = "(%(as_of)s >= {t}.effective_from AND ({t}.effective_to IS NULL OR %(as_of)s < {t}.effective_to))"


def _vec(embedding: list[float]) -> np.ndarray:
    return np.asarray(embedding, dtype=np.float32)


def _in_force(alias: str) -> str:
    return IN_FORCE.format(t=alias)


# --------------------------------------------------------------------------- #
# Jurisdiction
# --------------------------------------------------------------------------- #
async def jurisdiction(conn: psycopg.AsyncConnection, iso: str) -> dict | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT iso, name, authority, tariff_name, currency, code_digits, "
            "schedule_url, notes FROM jurisdictions WHERE iso = %s",
            (iso,),
        )
        return await cur.fetchone()


async def jurisdictions(conn: psycopg.AsyncConnection) -> list[dict]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT iso, name, authority, tariff_name, currency, code_digits, "
            "schedule_url, notes FROM jurisdictions ORDER BY iso"
        )
        return await cur.fetchall()


# --------------------------------------------------------------------------- #
# Tariff items and rates
# --------------------------------------------------------------------------- #
async def code_info(conn: psycopg.AsyncConnection, jur: str, code: str) -> dict | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT jurisdiction_iso, code, description, chapter, section, uom, notes, "
            "source_url FROM hs_codes WHERE jurisdiction_iso = %s AND code = %s",
            (jur, code),
        )
        return await cur.fetchone()


async def tariff_rate(
    conn: psycopg.AsyncConnection, jur: str, code: str, treatment: str, as_of: date
) -> dict | None:
    """The rate row for one (item, treatment) in force on `as_of`."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT r.ad_valorem, r.specific_rate, r.specific_uom, r.effective_from, "
            "       r.effective_to, r.notes, v.label AS rule_version, v.title AS rule_title, "
            "       v.source_ref AS rule_source "
            "FROM tariff_rates r LEFT JOIN rule_versions v ON r.rule_version_id = v.id "
            "WHERE r.jurisdiction_iso = %(jur)s AND r.hs_code = %(code)s "
            "  AND r.treatment_code = %(tr)s AND " + _in_force("r") + " "
            "ORDER BY r.effective_from DESC LIMIT 1",
            {"jur": jur, "code": code, "tr": treatment, "as_of": as_of},
        )
        return await cur.fetchone()


async def rates_for_code(
    conn: psycopg.AsyncConnection, jur: str, code: str, as_of: date
) -> list[dict]:
    """Every treatment column priced for an item on `as_of`, cheapest first."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT r.treatment_code, t.name AS treatment_name, t.agreement_id, "
            "       t.requires_origin_proof, t.proof_document, t.is_default, "
            "       r.ad_valorem, r.specific_rate, r.specific_uom, "
            "       r.effective_from, r.effective_to, v.label AS rule_version "
            "FROM tariff_rates r "
            "JOIN tariff_treatments t ON t.jurisdiction_iso = r.jurisdiction_iso "
            "                        AND t.code = r.treatment_code "
            "LEFT JOIN rule_versions v ON r.rule_version_id = v.id "
            "WHERE r.jurisdiction_iso = %(jur)s AND r.hs_code = %(code)s "
            "  AND " + _in_force("r") + " "
            "ORDER BY r.ad_valorem ASC, r.specific_rate ASC, t.rank ASC",
            {"jur": jur, "code": code, "as_of": as_of},
        )
        return await cur.fetchall()


async def default_treatment(conn: psycopg.AsyncConnection, jur: str) -> str:
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT code FROM tariff_treatments "
            "WHERE jurisdiction_iso = %s AND is_default ORDER BY rank LIMIT 1",
            (jur,),
        )
        row = await cur.fetchone()
        return row["code"] if row else "MFN"


async def eligible_treatments(
    conn: psycopg.AsyncConnection, jur: str, origin_iso: str | None, as_of: date
) -> list[dict]:
    """Treatment columns the origin country may claim on `as_of`.

    Eligibility itself is date-versioned: a beneficiary list changes by order in
    council, so a 2014 entry and a 2026 entry can legitimately disagree.
    """
    if not origin_iso:
        return []
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT t.code, t.name, t.treatment_no, t.agreement_id, "
            "       t.requires_origin_proof, t.proof_document, t.is_default, t.rank, "
            "       a.name AS agreement_name, a.rules_of_origin, a.source_url AS agreement_url, "
            "       e.effective_from, e.effective_to, v.label AS rule_version "
            "FROM treatment_eligibility e "
            "JOIN tariff_treatments t ON t.jurisdiction_iso = e.jurisdiction_iso "
            "                        AND t.code = e.treatment_code "
            "LEFT JOIN trade_agreements a ON a.id = t.agreement_id "
            "LEFT JOIN rule_versions v ON e.rule_version_id = v.id "
            "WHERE e.jurisdiction_iso = %(jur)s AND e.country_iso = %(origin)s "
            "  AND " + _in_force("e") + " "
            "ORDER BY t.rank",
            {"jur": jur, "origin": origin_iso, "as_of": as_of},
        )
        return await cur.fetchall()


# --------------------------------------------------------------------------- #
# Additional measures (surtax / SIMA / s.301)
# --------------------------------------------------------------------------- #
async def measures(
    conn: psycopg.AsyncConnection, jur: str, code: str, origin_iso: str | None, as_of: date
) -> list[dict]:
    """Additional-duty measures covering an item for an origin on `as_of`.

    Measures match by HS prefix, so a reclassification onto a line outside a
    measure's coverage escapes it entirely — which is usually worth far more
    than the base-rate difference. Both the current and candidate items get this
    lookup before any duty math.
    """
    if not origin_iso:
        return []
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT m.id, m.kind, m.name, m.authority_ref, m.hs_prefix, m.ad_valorem, "
            "       m.specific_rate, m.survives_preference, m.remission_available, "
            "       m.remission_ref, m.effective_from, m.effective_to, m.source_url, "
            "       m.notes, v.label AS rule_version "
            "FROM trade_measures m LEFT JOIN rule_versions v ON m.rule_version_id = v.id "
            "WHERE m.jurisdiction_iso = %(jur)s AND m.origin_iso = %(origin)s "
            "  AND %(code)s LIKE m.hs_prefix || '%%' "
            "  AND " + _in_force("m") + " "
            "ORDER BY m.ad_valorem DESC",
            {"jur": jur, "origin": origin_iso, "code": code, "as_of": as_of},
        )
        return await cur.fetchall()


def measure_key(m: dict) -> str:
    return m.get("authority_ref") or m.get("name") or str(m.get("id"))


def measure_total(rows: list[dict]) -> Decimal:
    """Combined ad-valorem burden of a set of measures — display only."""
    return sum((Decimal(str(r["ad_valorem"])) for r in rows), start=Decimal("0"))


# --------------------------------------------------------------------------- #
# Taxes and relief programs
# --------------------------------------------------------------------------- #
async def tax_rows(conn: psycopg.AsyncConnection, jur: str, as_of: date) -> list[dict]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT x.region_code, x.region_name, x.kind, x.rate, x.basis, x.recoverable, "
            "       x.min_amount, x.max_amount, x.notes, x.effective_from, "
            "       v.label AS rule_version "
            "FROM tax_rates x LEFT JOIN rule_versions v ON x.rule_version_id = v.id "
            "WHERE x.jurisdiction_iso = %(jur)s AND " + _in_force("x") + " "
            "ORDER BY x.region_code, x.kind",
            {"jur": jur, "as_of": as_of},
        )
        return await cur.fetchall()


async def tax_regions(conn: psycopg.AsyncConnection, jur: str, as_of: date) -> list[dict]:
    """Regions a shipment can be released into, for the workbench selector."""
    rows = await tax_rows(conn, jur, as_of)
    seen: dict[str, dict] = {}
    for r in rows:
        if r["region_code"] == "FED":
            continue
        seen.setdefault(r["region_code"], {"code": r["region_code"], "name": r["region_name"]})
    return sorted(seen.values(), key=lambda r: r["name"])


async def relief_programs(
    conn: psycopg.AsyncConnection, jur: str, as_of: date
) -> list[dict]:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT p.id, p.lever, p.name, p.authority_ref, p.recovery_fraction, "
            "       p.applies_to_measures, p.requires_reexport, p.min_annual_value, "
            "       p.source_url, p.description, p.effective_from, "
            "       v.label AS rule_version "
            "FROM relief_programs p LEFT JOIN rule_versions v ON p.rule_version_id = v.id "
            "WHERE p.jurisdiction_iso = %(jur)s AND " + _in_force("p") + " "
            "ORDER BY p.name",
            {"jur": jur, "as_of": as_of},
        )
        return await cur.fetchall()


# --------------------------------------------------------------------------- #
# Semantic retrieval
# --------------------------------------------------------------------------- #
async def classify(
    conn: psycopg.AsyncConnection, jur: str, embedding: list[float]
) -> str | None:
    """Best semantic item match — used to infer a current classification when a
    document doesn't state one."""
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT code FROM hs_codes "
            "WHERE jurisdiction_iso = %s AND embedding IS NOT NULL "
            "ORDER BY embedding <=> %s LIMIT 1",
            (jur, _vec(embedding)),
        )
        row = await cur.fetchone()
        return row["code"] if row else None


async def code_similarity(
    conn: psycopg.AsyncConnection, jur: str, embedding: list[float], code: str
) -> float:
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT 1 - (embedding <=> %s) AS sim FROM hs_codes "
            "WHERE jurisdiction_iso = %s AND code = %s AND embedding IS NOT NULL",
            (_vec(embedding), jur, code),
        )
        row = await cur.fetchone()
        return float(row["sim"]) if row and row["sim"] is not None else 0.0


async def semantic_hs_candidates(
    conn: psycopg.AsyncConnection,
    jur: str,
    embedding: list[float],
    exclude_code: str | None,
    max_rate,
    treatment: str,
    as_of: date,
    k: int,
) -> list[dict]:
    """Top-k semantically similar items whose rate on the *same treatment column*
    is strictly lower than the current line's."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT h.code, h.description, r.ad_valorem, r.specific_rate, "
            "       r.effective_from, v.label AS rule_version, "
            "       1 - (h.embedding <=> %(emb)s) AS similarity "
            "FROM hs_codes h "
            "JOIN LATERAL ("
            "    SELECT tr.ad_valorem, tr.specific_rate, tr.effective_from, tr.rule_version_id "
            "    FROM tariff_rates tr "
            "    WHERE tr.jurisdiction_iso = h.jurisdiction_iso AND tr.hs_code = h.code "
            "      AND tr.treatment_code = %(tr)s "
            "      AND (%(as_of)s >= tr.effective_from "
            "           AND (tr.effective_to IS NULL OR %(as_of)s < tr.effective_to)) "
            "    ORDER BY tr.effective_from DESC LIMIT 1"
            ") r ON true "
            "LEFT JOIN rule_versions v ON r.rule_version_id = v.id "
            "WHERE h.jurisdiction_iso = %(jur)s AND h.embedding IS NOT NULL "
            "  AND h.code <> %(exclude)s AND r.ad_valorem < %(max_rate)s "
            "ORDER BY h.embedding <=> %(emb)s LIMIT %(k)s",
            {"emb": _vec(embedding), "jur": jur, "exclude": exclude_code or "",
             "max_rate": max_rate, "tr": treatment, "as_of": as_of, "k": k},
        )
        return await cur.fetchall()


async def ruling(conn: psycopg.AsyncConnection, ruling_id: str) -> dict | None:
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "SELECT id, jurisdiction_iso, citation, ruling_kind, ruling_text, hs_code, "
            "       issued_on, source_url FROM customs_rulings WHERE id = %s",
            (ruling_id,),
        )
        return await cur.fetchone()
