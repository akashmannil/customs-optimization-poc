"""The rule registry: versions, proposed changes, activation and rollback.

A rule version is a named, dated bundle of reference-data changes. Its life is:

    draft ──approve changes──▶ draft ──activate──▶ active ──▶ superseded
      └────────────── reject ──────────────▶ rejected

Activation is the only path from a proposal to a rate table, and it obeys one
rule: **nothing is ever updated in place.** Applying a change closes the row it
replaces by setting `effective_to` to the new row's `effective_from`, then
inserts the new row stamped with the version id. That is what makes any past
duty figure reproducible — the row that priced it is still there, with the dates
that made it apply.

Because closing is recorded, activation is reversible: rollback deletes the rows
a version inserted and re-opens the rows it closed.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from psycopg.rows import dict_row
from psycopg.types.json import Json

from ..db import connection
from . import schemas


# --------------------------------------------------------------------------- #
# Versions
# --------------------------------------------------------------------------- #
async def list_versions(status: str | None = None, jurisdiction: str | None = None) -> list[dict]:
    sql = (
        "SELECT v.*, "
        "  (SELECT count(*) FROM rule_changes c WHERE c.version_id = v.id) AS change_count, "
        "  (SELECT count(*) FROM rule_changes c WHERE c.version_id = v.id "
        "     AND c.status = 'proposed') AS proposed_count, "
        "  (SELECT count(*) FROM rule_changes c WHERE c.version_id = v.id "
        "     AND c.status = 'approved') AS approved_count, "
        "  (SELECT count(*) FROM rule_changes c WHERE c.version_id = v.id "
        "     AND c.status = 'applied') AS applied_count "
        "FROM rule_versions v WHERE 1=1"
    )
    params: dict = {}
    if status:
        sql += " AND v.status = %(status)s"
        params["status"] = status
    if jurisdiction:
        sql += " AND (v.jurisdiction_iso = %(jur)s OR v.jurisdiction_iso IS NULL)"
        params["jur"] = jurisdiction
    sql += " ORDER BY v.effective_from DESC, v.id DESC"
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(sql, params)
        return await cur.fetchall()


async def get_version(version_id: int) -> dict | None:
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute("SELECT * FROM rule_versions WHERE id = %s", (version_id,))
        version = await cur.fetchone()
        if not version:
            return None
        await cur.execute(
            "SELECT c.*, i.title AS ingestion_title, i.source_kind, i.source_ref "
            "FROM rule_changes c "
            "LEFT JOIN rule_ingestions i ON c.ingestion_id = i.id "
            "WHERE c.version_id = %s ORDER BY c.id",
            (version_id,),
        )
        version["changes"] = await cur.fetchall()
    return version


async def create_version(payload: dict) -> dict:
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "INSERT INTO rule_versions "
            "(label, jurisdiction_iso, title, source_kind, source_ref, effective_from, "
            " effective_to, status, notes, created_by) "
            "VALUES (%(label)s,%(jurisdiction_iso)s,%(title)s,%(source_kind)s,%(source_ref)s,"
            "%(effective_from)s,%(effective_to)s,'draft',%(notes)s,%(created_by)s) "
            "RETURNING *",
            {
                "label": payload["label"],
                "jurisdiction_iso": payload.get("jurisdiction_iso"),
                "title": payload["title"],
                "source_kind": payload.get("source_kind", "manual"),
                "source_ref": payload.get("source_ref"),
                "effective_from": payload["effective_from"],
                "effective_to": payload.get("effective_to"),
                "notes": payload.get("notes"),
                "created_by": payload.get("created_by", "admin"),
            },
        )
        return await cur.fetchone()


# --------------------------------------------------------------------------- #
# Changes
# --------------------------------------------------------------------------- #
async def _check_references(conn, target: str, payload: dict) -> list[str]:
    """Referential checks the payload schema cannot express: does the tariff
    item, treatment, country and jurisdiction this change names actually exist?"""
    problems: list[str] = []

    async def exists(sql: str, params: tuple) -> bool:
        async with conn.cursor() as cur:
            await cur.execute(sql, params)
            return await cur.fetchone() is not None

    jur = payload.get("jurisdiction_iso")
    if jur and not await exists("SELECT 1 FROM jurisdictions WHERE iso = %s", (jur,)):
        problems.append(f"Unknown jurisdiction '{jur}'.")

    for field in ("origin_iso", "country_iso"):
        iso = payload.get(field)
        if iso and not await exists("SELECT 1 FROM countries WHERE iso = %s", (iso,)):
            problems.append(f"Unknown country '{iso}' in {field}.")

    if target != "hs_code":
        for field in ("hs_code", "from_code", "to_code"):
            code = payload.get(field)
            if code and jur and not await exists(
                "SELECT 1 FROM hs_codes WHERE jurisdiction_iso = %s AND code = %s",
                (jur, code),
            ):
                problems.append(
                    f"Tariff item '{code}' does not exist in the {jur} schedule. "
                    f"Propose the item first, then its rate."
                )

    treatment = payload.get("treatment_code")
    if treatment and jur and not await exists(
        "SELECT 1 FROM tariff_treatments WHERE jurisdiction_iso = %s AND code = %s",
        (jur, treatment),
    ):
        problems.append(f"Unknown treatment column '{treatment}' for {jur}.")

    ruling = payload.get("ruling_id")
    if ruling and not await exists("SELECT 1 FROM customs_rulings WHERE id = %s", (ruling,)):
        problems.append(f"Unknown ruling '{ruling}'.")

    return problems


async def validate_change(conn, target: str, payload: dict,
                          source_excerpt: str | None) -> tuple[dict | None, dict, float]:
    """Run every check on a proposed change and score it. Never raises."""
    clean, errors = schemas.validate_payload(target, payload)
    validation: dict = {"schema_ok": not errors, "errors": errors}
    if clean is None:
        validation.update({"references_ok": False, "has_effective_date": False,
                           "has_authority_ref": False,
                           "grounding": schemas.ground_payload(payload, source_excerpt)})
        return None, validation, schemas.change_confidence(validation)

    reference_problems = await _check_references(conn, target, clean)
    validation.update({
        "references_ok": not reference_problems,
        "reference_problems": reference_problems,
        "has_effective_date": bool(clean.get("effective_from") or target
                                   in ("hs_code", "alt_classification", "ruling")),
        "has_authority_ref": bool(clean.get("authority_ref") or clean.get("source_url")
                                  or clean.get("citation")),
        "grounding": schemas.ground_payload(clean, source_excerpt),
    })
    return clean, validation, schemas.change_confidence(validation)


async def add_change(version_id: int, target: str, payload: dict,
                     operation: str = "upsert", rationale: str | None = None,
                     source_excerpt: str | None = None,
                     ingestion_id: int | None = None) -> dict:
    async with connection() as conn:
        clean, validation, confidence = await validate_change(
            conn, target, payload, source_excerpt
        )
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                "INSERT INTO rule_changes "
                "(version_id, ingestion_id, target, operation, payload, rationale, "
                " source_excerpt, validation, confidence, status) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'proposed') RETURNING *",
                (version_id, ingestion_id, target, operation,
                 Json(clean if clean is not None else payload), rationale,
                 source_excerpt, Json(validation), confidence),
            )
            return await cur.fetchone()


async def review_change(change_id: int, decision: str, review_notes: str | None,
                        reviewed_by: str, payload: dict | None = None) -> dict | None:
    """Approve or reject a proposal. A reviewer may correct the payload first —
    a corrected payload is re-validated, because an edit is no more trusted than
    a proposal."""
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute("SELECT * FROM rule_changes WHERE id = %s", (change_id,))
        change = await cur.fetchone()
        if not change:
            return None
        if change["status"] == "applied":
            raise ValueError("This change has already been applied and cannot be re-reviewed.")

        updates = {
            "status": "approved" if decision == "approve" else "rejected",
            "review_notes": review_notes,
            "reviewed_by": reviewed_by,
            "reviewed_at": datetime.now(timezone.utc),
            "id": change_id,
        }
        set_sql = ("status = %(status)s, review_notes = %(review_notes)s, "
                   "reviewed_by = %(reviewed_by)s, reviewed_at = %(reviewed_at)s")

        if payload is not None:
            clean, validation, confidence = await validate_change(
                conn, change["target"], payload, change["source_excerpt"]
            )
            if clean is None:
                raise ValueError(
                    "Corrected payload is invalid: "
                    + "; ".join(validation.get("errors") or ["unknown error"])
                )
            updates.update({"payload": Json(clean), "validation": Json(validation),
                            "confidence": confidence})
            set_sql += (", payload = %(payload)s, validation = %(validation)s, "
                        "confidence = %(confidence)s")

        await cur.execute(f"UPDATE rule_changes SET {set_sql} WHERE id = %(id)s RETURNING *",
                          updates)
        return await cur.fetchone()


# --------------------------------------------------------------------------- #
# Activation
# --------------------------------------------------------------------------- #
def _where(key: tuple[str, ...], payload: dict) -> tuple[str, dict]:
    clause = " AND ".join(f"{k} = %(k_{k})s" for k in key)
    return clause, {f"k_{k}": payload.get(k) for k in key}


async def _apply_change(conn, change: dict, version: dict) -> dict:
    """Write one approved change into its table, closing what it replaces."""
    target = change["target"]
    spec = schemas.TABLES[target]
    payload = dict(change["payload"])
    table, key = spec["table"], spec["key"]
    applied: dict = {"closed": [], "inserted": None, "table": table}

    if spec["versioned"]:
        starts = payload.get("effective_from") or str(version["effective_from"])
        payload["effective_from"] = starts
        where, params = _where(key, payload)

        # Close any row that overlaps the new one's start. The prior end date is
        # recorded so rollback can restore it exactly.
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                f"SELECT id, effective_to FROM {table} "
                f"WHERE {where} AND effective_from < %(starts)s "
                f"  AND (effective_to IS NULL OR effective_to > %(starts)s)",
                {**params, "starts": starts},
            )
            overlapping = await cur.fetchall()
            for row in overlapping:
                await cur.execute(
                    f"UPDATE {table} SET effective_to = %s WHERE id = %s",
                    (starts, row["id"]),
                )
                applied["closed"].append({
                    "id": row["id"],
                    "prior_effective_to": row["effective_to"].isoformat()
                    if row["effective_to"] else None,
                })

        if change["operation"] == "close":
            # A pure closure: end the current row and insert nothing.
            applied["closed_only"] = True
            return applied

        payload["rule_version_id"] = version["id"]
        cols = ", ".join(payload)
        vals = ", ".join(f"%({c})s" for c in payload)
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                f"INSERT INTO {table} ({cols}) VALUES ({vals}) RETURNING id", payload
            )
            applied["inserted"] = (await cur.fetchone())["id"]
        return applied

    # Unversioned reference rows (items, alternatives, rulings): upsert on the key.
    if target in ("hs_code", "alt_classification"):
        payload["rule_version_id"] = version["id"] if target == "alt_classification" else None
        payload = {k: v for k, v in payload.items() if v is not None or k in key}
    where, params = _where(key, payload)
    conflict = ", ".join(key)
    updatable = [c for c in payload if c not in key]
    cols = ", ".join(payload)
    vals = ", ".join(f"%({c})s" for c in payload)
    do_update = (", ".join(f"{c} = EXCLUDED.{c}" for c in updatable)
                 if updatable else None)
    sql = f"INSERT INTO {table} ({cols}) VALUES ({vals}) ON CONFLICT ({conflict}) "
    sql += f"DO UPDATE SET {do_update}" if do_update else "DO NOTHING"
    async with conn.cursor() as cur:
        await cur.execute(sql, payload)
    applied["upserted"] = {k: payload.get(k) for k in key}
    return applied


async def activate_version(version_id: int, activated_by: str,
                           change_ids: list[int] | None = None) -> dict:
    """Apply a version's approved changes and mark it active.

    Runs in one transaction: either the whole version lands or none of it does.
    A half-applied tariff edition is worse than an unapplied one.
    """
    async with connection() as conn:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute("SELECT * FROM rule_versions WHERE id = %s", (version_id,))
            version = await cur.fetchone()
            if not version:
                raise LookupError("Rule version not found.")
            if version["status"] == "active":
                raise ValueError("This version is already active.")

            sql = "SELECT * FROM rule_changes WHERE version_id = %s AND status = 'approved'"
            params: list = [version_id]
            if change_ids:
                sql += " AND id = ANY(%s)"
                params.append(change_ids)
            await cur.execute(sql + " ORDER BY id", params)
            changes = await cur.fetchall()

        if not changes:
            raise ValueError(
                "No approved changes to activate. Approve at least one proposal first."
            )

        applied_ids = []
        for change in changes:
            report = await _apply_change(conn, change, version)
            async with conn.cursor() as cur:
                await cur.execute(
                    "UPDATE rule_changes SET status = 'applied', applied_at = now(), "
                    "validation = validation || %s::jsonb WHERE id = %s",
                    (Json({"applied": report}), change["id"]),
                )
            applied_ids.append(change["id"])

        async with conn.cursor(row_factory=dict_row) as cur:
            # Supersede the version this one replaces for the same jurisdiction.
            await cur.execute(
                "UPDATE rule_versions SET status = 'superseded', "
                "  effective_to = COALESCE(effective_to, %(from)s) "
                "WHERE status = 'active' AND id <> %(id)s "
                "  AND jurisdiction_iso IS NOT DISTINCT FROM %(jur)s "
                "  AND source_ref IS NOT DISTINCT FROM %(ref)s",
                {"from": version["effective_from"], "id": version_id,
                 "jur": version["jurisdiction_iso"], "ref": version["source_ref"]},
            )
            await cur.execute(
                "UPDATE rule_versions SET status = 'active', activated_at = now(), "
                "activated_by = %s WHERE id = %s RETURNING *",
                (activated_by, version_id),
            )
            version = await cur.fetchone()

    return {"version": version, "applied_change_ids": applied_ids}


async def rollback_version(version_id: int) -> dict:
    """Undo an activation: delete the rows this version inserted and re-open the
    rows it closed. Possible only because closing was recorded, not destructive."""
    async with connection() as conn:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute("SELECT * FROM rule_versions WHERE id = %s", (version_id,))
            version = await cur.fetchone()
            if not version:
                raise LookupError("Rule version not found.")
            await cur.execute(
                "SELECT * FROM rule_changes WHERE version_id = %s AND status = 'applied' "
                "ORDER BY id DESC",
                (version_id,),
            )
            changes = await cur.fetchall()

        reverted = 0
        for change in changes:
            report = ((change.get("validation") or {}).get("applied")) or {}
            table = report.get("table")
            if not table:
                continue
            async with conn.cursor() as cur:
                if report.get("inserted"):
                    await cur.execute(f"DELETE FROM {table} WHERE id = %s",
                                      (report["inserted"],))
                for closed in report.get("closed", []):
                    await cur.execute(
                        f"UPDATE {table} SET effective_to = %s WHERE id = %s",
                        (closed.get("prior_effective_to"), closed["id"]),
                    )
                await cur.execute(
                    "UPDATE rule_changes SET status = 'approved', applied_at = NULL "
                    "WHERE id = %s",
                    (change["id"],),
                )
            reverted += 1

        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                "UPDATE rule_versions SET status = 'draft', activated_at = NULL, "
                "activated_by = NULL WHERE id = %s RETURNING *",
                (version_id,),
            )
            version = await cur.fetchone()
    return {"version": version, "reverted_changes": reverted}


# --------------------------------------------------------------------------- #
# Timeline
# --------------------------------------------------------------------------- #
async def timeline(jurisdiction: str | None = None) -> list[dict]:
    """What changed, when, and what it touched — the audit view."""
    sql = (
        "SELECT v.id, v.label, v.title, v.jurisdiction_iso, v.status, v.effective_from, "
        "       v.effective_to, v.source_kind, v.source_ref, v.created_at, v.activated_at, "
        "       v.activated_by, "
        "       count(c.id) FILTER (WHERE c.status = 'applied') AS applied_changes, "
        "       array_remove(array_agg(DISTINCT c.target), NULL) AS targets "
        "FROM rule_versions v LEFT JOIN rule_changes c ON c.version_id = v.id "
        "WHERE 1=1"
    )
    params: dict = {}
    if jurisdiction:
        sql += " AND (v.jurisdiction_iso = %(jur)s OR v.jurisdiction_iso IS NULL)"
        params["jur"] = jurisdiction
    sql += (" GROUP BY v.id ORDER BY v.effective_from DESC, v.id DESC")
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(sql, params)
        return await cur.fetchall()


async def diff_between(jurisdiction: str, left: date, right: date) -> dict:
    """What a costing on `right` sees that a costing on `left` did not.

    This is the question a broker actually asks when a new edition lands: not
    "what did the document say", but "which of my lines moves".
    """
    async def rows(conn, as_of: date) -> dict:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                "SELECT hs_code, treatment_code, ad_valorem, specific_rate "
                "FROM tariff_rates WHERE jurisdiction_iso = %(jur)s "
                "  AND %(as_of)s >= effective_from "
                "  AND (effective_to IS NULL OR %(as_of)s < effective_to)",
                {"jur": jurisdiction, "as_of": as_of},
            )
            rates = {(r["hs_code"], r["treatment_code"]): r for r in await cur.fetchall()}
            await cur.execute(
                "SELECT id, name, kind, authority_ref, origin_iso, hs_prefix, ad_valorem "
                "FROM trade_measures WHERE jurisdiction_iso = %(jur)s "
                "  AND %(as_of)s >= effective_from "
                "  AND (effective_to IS NULL OR %(as_of)s < effective_to)",
                {"jur": jurisdiction, "as_of": as_of},
            )
            measures = {r["id"]: r for r in await cur.fetchall()}
        return {"rates": rates, "measures": measures}

    async with connection() as conn:
        before, after = await rows(conn, left), await rows(conn, right)

    changed, added, removed = [], [], []
    for key, new in after["rates"].items():
        old = before["rates"].get(key)
        if old is None:
            added.append({"hs_code": key[0], "treatment_code": key[1],
                          "ad_valorem": new["ad_valorem"],
                          "specific_rate": new["specific_rate"]})
        elif (old["ad_valorem"] != new["ad_valorem"]
              or old["specific_rate"] != new["specific_rate"]):
            changed.append({
                "hs_code": key[0], "treatment_code": key[1],
                "from_ad_valorem": old["ad_valorem"], "to_ad_valorem": new["ad_valorem"],
                "from_specific": old["specific_rate"], "to_specific": new["specific_rate"],
            })
    for key, old in before["rates"].items():
        if key not in after["rates"]:
            removed.append({"hs_code": key[0], "treatment_code": key[1],
                            "ad_valorem": old["ad_valorem"]})

    return {
        "jurisdiction": jurisdiction,
        "from": left.isoformat(),
        "to": right.isoformat(),
        "rates": {"changed": changed, "added": added, "removed": removed},
        "measures": {
            "added": [m for i, m in after["measures"].items() if i not in before["measures"]],
            "removed": [m for i, m in before["measures"].items() if i not in after["measures"]],
        },
    }
