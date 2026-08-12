"""Pipeline orchestration: ingest a document into a product, and optimize a
product into costed, gated recommendations.

Everything here is scoped by **jurisdiction** (which tariff schedule applies) and
by **as-of date** (which edition of the rules applies). Those two arguments are
threaded all the way down, so re-costing last year's entry is a parameter change
rather than a different code path.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import numpy as np
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Json

from .. import graph
from ..config import settings
from ..db import connection
from ..llm import get_embedder, get_llm
from ..models import ManualProductIn
from ..rules import AUTO_LEVERS, Candidate, RateSpec, duty, engine
from ..rules_admin import guidance
from . import retrieve
from .extract import extract_fields
from .parse import parse_upload


# --------------------------------------------------------------------------- #
# Graph linkage
# --------------------------------------------------------------------------- #
async def _link_product_graph(conn: psycopg.AsyncConnection, product: dict) -> None:
    pid = product["id"]
    sku = product.get("sku") or f"id:{pid}"
    desc = (product.get("description") or "")[:120]
    jur = product.get("dest_iso") or settings.default_jurisdiction
    await graph.run_cypher(
        conn,
        f"MERGE (p:Product {graph.props({'id': pid})}) "
        f"SET p.sku = {graph.cy_lit(sku)}, p.description = {graph.cy_lit(desc)}, "
        f"p.jur = {graph.cy_lit(jur)} RETURN p",
        ("p",),
    )
    if product.get("current_hs_code"):
        await graph.run_cypher(
            conn,
            f"MATCH (p:Product {graph.props({'id': pid})}), "
            f"(n:HSCode {graph.props({'jur': jur, 'code': product['current_hs_code']})}) "
            "MERGE (p)-[r:CLASSIFIED_AS]->(n) RETURN r",
            ("r",),
        )
    simple = []
    if product.get("origin_iso"):
        simple.append(("Country", "iso", product["origin_iso"], "ORIGIN"))
    if product.get("dest_iso"):
        simple.append(("Country", "iso", product["dest_iso"], "DEST"))
    if product.get("department_id"):
        simple.append(("Department", "id", product["department_id"], "BELONGS_TO"))
    for label, key, val, rel in simple:
        await graph.run_cypher(
            conn,
            f"MATCH (p:Product {graph.props({'id': pid})}), "
            f"(n:{label} {graph.props({key: val})}) "
            f"MERGE (p)-[r:{rel}]->(n) RETURN r",
            ("r",),
        )


# --------------------------------------------------------------------------- #
# Product creation
# --------------------------------------------------------------------------- #
async def _valid_iso(conn: psycopg.AsyncConnection, iso: str | None) -> bool:
    if not iso:
        return False
    async with conn.cursor() as cur:
        await cur.execute("SELECT 1 FROM countries WHERE iso = %s", (iso,))
        return await cur.fetchone() is not None


async def _valid_jurisdiction(conn: psycopg.AsyncConnection, iso: str | None) -> bool:
    if not iso:
        return False
    async with conn.cursor() as cur:
        await cur.execute("SELECT 1 FROM jurisdictions WHERE iso = %s", (iso,))
        return await cur.fetchone() is not None


async def _create_product(
    conn: psycopg.AsyncConnection, fields: dict, document_id: int | None, embedder,
    notes: list[str] | None = None,
) -> dict:
    """Create a product from extracted fields.

    `notes` collects anything the ingestion silently decided on the operator's
    behalf — a stated tariff item that does not exist in the destination
    schedule, an origin we could not resolve. Those decisions are correct, but
    making them invisible is how a wrong classification survives to a filing.
    """
    notes = notes if notes is not None else []
    desc = fields.get("description") or "(no description)"
    materials = fields.get("materials")
    value = fields.get("declared_value") or 0
    weight = fields.get("weight_kg")
    qty = fields.get("unit_count") or 1
    sku = fields.get("sku")
    department_id = fields.get("department_id")

    stated_origin = fields.get("origin_iso")
    origin = stated_origin if await _valid_iso(conn, stated_origin) else None
    if stated_origin and not origin:
        notes.append(f"Origin '{stated_origin}' is not a country we hold; left unset.")

    stated_dest = fields.get("dest_iso")
    dest = stated_dest or settings.default_jurisdiction
    if not await _valid_jurisdiction(conn, dest):
        if stated_dest:
            notes.append(
                f"Destination '{stated_dest}' has no tariff schedule loaded; costed "
                f"against {settings.default_jurisdiction} instead."
            )
        dest = settings.default_jurisdiction
    if not stated_dest:
        notes.append(
            f"The document does not state an importing country. Costed against "
            f"{dest}, the configured default — that choice decides every rate below."
        )
    province = fields.get("province_code") or (
        settings.default_province if dest == "CA" else None
    )

    embedding = await embedder.embed_one(f"{desc} {materials or ''}")

    stated_hs = fields.get("hs_code_guess") or fields.get("current_hs_code")
    current_hs = stated_hs
    if current_hs and not await retrieve.code_info(conn, dest, current_hs):
        notes.append(
            f"The document states tariff item '{current_hs}', which does not exist in "
            f"the {dest} schedule (it may be another country's, or an 8-digit form). "
            f"Classified by description instead — confirm before relying on it."
        )
        current_hs = None
    if not current_hs:  # infer a current classification from semantics
        current_hs = await retrieve.classify(conn, dest, embedding)
        if current_hs and not stated_hs:
            notes.append(
                f"No classification on the document. Proposed {current_hs} from the "
                f"description alone — this is a starting point, not a determination."
            )

    treatment = fields.get("treatment_code") or await retrieve.default_treatment(conn, dest)

    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "INSERT INTO products "
            "(sku, description, materials, declared_value, sell_price, freight_per_unit, "
            " weight_kg, unit_count, origin_iso, dest_iso, province_code, current_hs_code, "
            " treatment_code, department_id, document_id, status, embedding) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'extracted',%s) RETURNING *",
            (sku, desc, materials, value, fields.get("sell_price"),
             fields.get("freight_per_unit") or 0, weight, qty, origin, dest, province,
             current_hs, treatment, department_id, document_id,
             np.asarray(embedding, dtype=np.float32)),
        )
        product = await cur.fetchone()
    await _link_product_graph(conn, product)
    product.pop("embedding", None)  # don't ship the raw vector to the API
    return product


async def ingest_document(filename: str, content_type: str | None, data: bytes) -> dict:
    text = parse_upload(filename, content_type, data)
    llm, embedder = get_llm(), get_embedder()
    async with connection() as conn:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                "INSERT INTO documents (filename, content_type, parsed_text, status) "
                "VALUES (%s,%s,%s,'parsed') RETURNING id",
                (filename, content_type, text),
            )
            doc_id = (await cur.fetchone())["id"]
        steering = await guidance.for_prompt("extraction", settings.default_jurisdiction)
        fields = await extract_fields(text, llm, steering)
        notes: list[str] = []
        product = await _create_product(conn, fields, doc_id, embedder, notes)
        await conn.execute("UPDATE documents SET status='extracted' WHERE id=%s", (doc_id,))
    return {
        "document_id": doc_id,
        "product": product,
        "extracted_fields": fields,
        "notes": notes,
    }


async def create_manual_product(payload: ManualProductIn) -> dict:
    embedder = get_embedder()
    fields = payload.model_dump()
    async with connection() as conn:
        product = await _create_product(conn, fields, None, embedder)
    return product


# --------------------------------------------------------------------------- #
# Candidate gathering
# --------------------------------------------------------------------------- #
def _explain_payload(product: dict, c: Candidate, jur: str) -> dict:
    return {
        "lever": c.lever,
        "jurisdiction": jur,
        "product_description": product.get("description"),
        "product_materials": product.get("materials"),
        "from_hs": c.from_hs,
        "to_hs": c.to_hs,
        "to_description": c.to_description,
        "rationale": c.rationale_basis,
        "citation": c.citation_id,
        "origin_iso": product.get("origin_iso"),
        "agreement": c.agreement,
        "treatment": c.treatment_name,
        "proof_document": c.extra.get("proof_document"),
    }


def _measure_note(before: list[dict], after: list[dict]) -> str:
    """Sentence naming the additional measures a code shift escapes."""
    after_keys = {retrieve.measure_key(m) for m in after}
    escaped = [m for m in before if retrieve.measure_key(m) not in after_keys]
    if not escaped:
        return ""
    names = ", ".join(f"{m['name']} ({m['authority_ref']})" if m.get("authority_ref")
                      else m["name"] for m in escaped)
    return (f" The proposed item also falls outside {names}, so that additional "
            f"duty no longer applies.")


def _rate_source_meta(rate: dict | None) -> dict:
    if not rate:
        return {}
    return {
        "rule_version": rate.get("rule_version"),
        "effective_from": str(rate["effective_from"]) if rate.get("effective_from") else None,
        "effective_to": str(rate["effective_to"]) if rate.get("effective_to") else None,
    }


async def _reclassification_candidates(
    conn, jur: str, as_of: date, product: dict, current: str, treatment: str,
    cur_rate: dict, cur_measures: list[dict], embedding, coverage: dict,
) -> list[Candidate]:
    origin = product.get("origin_iso")
    out: list[Candidate] = []
    seen: set[str] = set()

    async def build(code: str, description: str | None, rate: dict, similarity: float,
                    graph_confirmed: bool, rationale: str, ruling_id: str | None):
        alt_measures = await retrieve.measures(conn, jur, code, origin, as_of)
        rulings = await graph.rulings_supporting(conn, jur, code)
        citation = ruling_id or (rulings[0]["id"] if rulings else None)
        return Candidate(
            lever="hs_reclassification",
            from_hs=current, to_hs=code,
            current=RateSpec(treatment, cur_rate["ad_valorem"], cur_rate["specific_rate"],
                             list(cur_measures)),
            proposed=RateSpec(treatment, rate["ad_valorem"], rate["specific_rate"],
                              list(alt_measures)),
            similarity=similarity,
            graph_confirmed=graph_confirmed,
            has_ruling=bool(citation),
            citation_id=citation,
            to_description=description,
            rationale_basis=rationale + _measure_note(cur_measures, alt_measures),
            extra={
                "current_rate_source": _rate_source_meta(cur_rate),
                "proposed_rate_source": _rate_source_meta(rate),
            },
        )

    # (a) Graph-vetted alternative classifications.
    for a in await graph.alt_classifications(conn, jur, current):
        rate = await retrieve.tariff_rate(conn, jur, a["code"], treatment, as_of)
        if not rate:
            # A defensible alternative exists but carries no rate on this date.
            # That is usually a gap in loaded history rather than a real absence,
            # so record it instead of silently dropping the option.
            coverage["unpriced_items"].append(a["code"])
            continue
        out.append(await build(
            a["code"], a.get("description"), rate,
            await retrieve.code_similarity(conn, jur, embedding, a["code"]),
            True, a.get("rationale") or "", a.get("ruling_id"),
        ))
        seen.add(a["code"])

    # (b) Semantic-only candidates (hybrid retrieval; no graph edge -> low confidence).
    for s in await retrieve.semantic_hs_candidates(
        conn, jur, embedding, current, cur_rate["ad_valorem"], treatment, as_of,
        settings.retrieval_top_k,
    ):
        if s["code"] in seen or s["similarity"] < settings.semantic_min_similarity:
            continue
        out.append(await build(
            s["code"], s["description"], s, s["similarity"], False,
            "Semantically similar lower-duty item; no precedent edge in the graph — "
            "requires broker review.", None,
        ))
    return out


async def _treatment_candidates(
    conn, jur: str, as_of: date, product: dict, current: str, treatment: str,
    cur_rate: dict, cur_measures: list[dict],
) -> list[Candidate]:
    """Preferential treatment columns the origin already qualifies for.

    A preference replaces the schedule rate but does not remove a measure whose
    instrument says it survives one — so the candidate keeps those measures on
    both sides, and the saving reflects only the base rate.
    """
    origin = product.get("origin_iso")
    if not origin:
        return []
    out: list[Candidate] = []
    confirmed = {t["code"] for t in await graph.treatments_covering(conn, jur, current, origin)}

    for t in await retrieve.eligible_treatments(conn, jur, origin, as_of):
        if t["code"] == treatment or t.get("is_default"):
            continue
        rate = await retrieve.tariff_rate(conn, jur, current, t["code"], as_of)
        if not rate:
            continue
        surviving = [m for m in cur_measures if m.get("survives_preference", True)]
        out.append(Candidate(
            lever="tariff_treatment_claim",
            from_hs=current, to_hs=current,
            current=RateSpec(treatment, cur_rate["ad_valorem"], cur_rate["specific_rate"],
                             list(cur_measures)),
            proposed=RateSpec(t["code"], rate["ad_valorem"], rate["specific_rate"],
                              surviving),
            similarity=1.0,
            graph_confirmed=t["code"] in confirmed,
            eligibility_confirmed=True,
            requires_origin_proof=bool(t.get("requires_origin_proof")),
            agreement=t.get("agreement_name") or t.get("agreement_id"),
            treatment_name=t["name"],
            to_description=t["name"],
            rationale_basis=(
                f"Goods of {origin} are eligible for the {t['name']} column"
                + (f" under {t['agreement_name']}" if t.get("agreement_name") else "")
                + (f", supported by a {t['proof_document']}." if t.get("proof_document")
                   else ".")
                + (" Direct shipment to the destination is a condition of the claim."
                   if jur == "CA" else "")
            ),
            sources=[{
                "kind": "treatment",
                "label": t["name"],
                "reference": f"Treatment {t['treatment_no']}" if t.get("treatment_no")
                             else t["code"],
                "detail": t.get("rules_of_origin"),
                "rule_version": t.get("rule_version"),
                "effective_from": str(t["effective_from"]) if t.get("effective_from") else None,
                "url": t.get("agreement_url"),
            }],
            extra={
                "proof_document": t.get("proof_document"),
                "current_rate_source": _rate_source_meta(cur_rate),
                "proposed_rate_source": _rate_source_meta(rate),
            },
        ))
    return out


async def _program_candidates(
    conn, jur: str, as_of: date, product: dict, current: str, treatment: str,
    cur_rate: dict, cur_measures: list[dict], scenario: dict,
) -> list[Candidate]:
    """Relief and deferral programmes.

    These do not change the classification or the rate — they change how much of
    the assessed duty the importer ultimately keeps paying. They only produce a
    figure when the scenario says the goods qualify: a re-export share for relief
    and drawback, a deferral period for a bonded warehouse. Defaulting those to
    zero means the levers stay quiet until someone asserts the facts.
    """
    reexport = Decimal(str(max(0.0, min(1.0, float(scenario.get("reexport_share") or 0)))))
    deferral_days = int(scenario.get("deferral_days") or 0)
    if reexport <= 0 and deferral_days <= 0:
        return []

    assessed = duty.assess_duty(
        product["declared_value"], product.get("unit_count") or 1, treatment,
        cur_rate["ad_valorem"], cur_rate["specific_rate"], cur_measures,
    )
    out: list[Candidate] = []

    for p in await retrieve.relief_programs(conn, jur, as_of):
        base_spec = RateSpec(treatment, cur_rate["ad_valorem"], cur_rate["specific_rate"],
                             list(cur_measures))
        source = {
            "kind": "program",
            "label": p["name"],
            "reference": p.get("authority_ref"),
            "detail": p.get("description"),
            "rule_version": p.get("rule_version"),
            "effective_from": str(p["effective_from"]) if p.get("effective_from") else None,
            "url": p.get("source_url"),
        }

        if p["lever"] == "bonded_warehouse_deferral":
            if deferral_days <= 0:
                continue
            benefit = duty.deferral_benefit(
                assessed.total_duty, settings.cost_of_capital, deferral_days
            )
            if benefit <= 0:
                continue
            out.append(Candidate(
                lever=p["lever"], from_hs=current, to_hs=current,
                current=base_spec, proposed=None, direct_saving=benefit,
                to_description=p["name"], sources=[source],
                rationale_basis=(
                    f"{p['name']} defers the duty rather than removing it. The value "
                    f"shown is the carrying cost of the deferred amount over "
                    f"{deferral_days} days at the configured cost of capital, not a "
                    f"reduction in duty payable."
                ),
                extra={"current_rate_source": _rate_source_meta(cur_rate),
                       "deferral_days": deferral_days},
            ))
            continue

        if p["lever"] in ("duty_relief_program", "duty_drawback"):
            if reexport <= 0:
                continue
            relievable = assessed.schedule_duty
            if p.get("applies_to_measures"):
                relievable += assessed.measures_duty
            benefit = (Decimal(str(p["recovery_fraction"])) * reexport * relievable)
            benefit = benefit.quantize(Decimal("0.01"))
            if benefit <= 0:
                continue
            measure_note = (
                " Surtax and SIMA amounts are recoverable under this programme."
                if p.get("applies_to_measures") and assessed.measures_duty
                else (" Surtax and SIMA amounts are not recoverable under this programme."
                      if assessed.measures_duty else "")
            )
            out.append(Candidate(
                lever=p["lever"], from_hs=current, to_hs=current,
                current=base_spec, proposed=None, direct_saving=benefit,
                to_description=p["name"], sources=[source],
                rationale_basis=(
                    f"{p['name']} ({p.get('authority_ref')}) applies to the "
                    f"{float(reexport) * 100:.0f}% of this line stated as re-exported, at a "
                    f"{float(p['recovery_fraction']) * 100:.0f}% recovery rate."
                    f"{measure_note} A licence and audited inventory controls are required."
                ),
                extra={"current_rate_source": _rate_source_meta(cur_rate),
                       "reexport_share": float(reexport)},
            ))
            continue

        if p["lever"] == "surtax_remission":
            remissible = [m for m in cur_measures if m.get("remission_available")]
            if not remissible:
                continue
            keys = {retrieve.measure_key(m) for m in remissible}
            out.append(Candidate(
                lever=p["lever"], from_hs=current, to_hs=current,
                current=base_spec,
                proposed=RateSpec(treatment, cur_rate["ad_valorem"],
                                  cur_rate["specific_rate"], list(cur_measures), keys),
                remission_documented=any(m.get("remission_ref") for m in remissible),
                to_description=p["name"],
                sources=[source] + [{
                    "kind": "remission",
                    "label": m["name"],
                    "reference": m.get("remission_ref") or m.get("authority_ref"),
                    "detail": "Remission framework exists for this order.",
                    "rule_version": m.get("rule_version"),
                } for m in remissible],
                rationale_basis=(
                    "A remission framework exists for "
                    + ", ".join(m["name"] for m in remissible)
                    + ". Remission is granted on application and is specific to the goods "
                      "and the importer; the figure shown is the surtax at risk, not an "
                      "entitlement."
                ),
                extra={"current_rate_source": _rate_source_meta(cur_rate)},
            ))
    return out


# Scenario fields the what-if workbench may override before recomputation.
OVERRIDABLE = {
    "declared_value", "sell_price", "freight_per_unit", "unit_count",
    "origin_iso", "dest_iso", "province_code", "current_hs_code", "treatment_code",
    "department_id",
}
# Scenario inputs that assert facts about the transaction rather than override a
# stored product field. They drive the programme levers and are never persisted.
ASSERTIONS = {"reexport_share", "deferral_days", "as_of"}


async def load_scenario(
    conn, product_id: int, overrides: dict | None = None, as_of: date | None = None
) -> dict | None:
    """Load a product, apply scenario overrides, and gather costed candidates.

    Pure read — shared by optimize_product (no overrides) and the what-if
    workbench (user-supplied overrides, never persisted here).
    """
    overrides = overrides or {}
    as_of = as_of or overrides.get("as_of") or date.today()
    if isinstance(as_of, str):
        as_of = date.fromisoformat(as_of)

    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute("SELECT * FROM products WHERE id = %s", (product_id,))
        product = await cur.fetchone()
    if not product:
        return None
    product.pop("embedding", None)
    for key, value in overrides.items():
        if key in OVERRIDABLE and value is not None:
            product[key] = value

    jur = product.get("dest_iso") or settings.default_jurisdiction
    jur_info = await retrieve.jurisdiction(conn, jur)
    currency = (jur_info or {}).get("currency") or settings.default_currency
    # Costing at a historical date can legitimately surface fewer options than
    # today, either because a rule really did not exist yet or because only the
    # changed rows of that edition were loaded. `coverage` distinguishes the two
    # for the UI rather than letting an option quietly disappear.
    coverage: dict = {"unpriced_items": [], "fell_back_to_default_treatment": False}
    result = {
        "product": product, "jurisdiction": jur_info, "currency": currency,
        "as_of": as_of, "baseline": None, "candidates": [], "measures": [],
        "treatment": product.get("treatment_code"), "coverage": coverage,
    }

    current = product.get("current_hs_code")
    if not current:
        return result
    info = await retrieve.code_info(conn, jur, current)
    if not info:
        return result

    treatment = product.get("treatment_code") or await retrieve.default_treatment(conn, jur)
    cur_rate = await retrieve.tariff_rate(conn, jur, current, treatment, as_of)
    if not cur_rate:
        # The claimed column is not priced for this item on this date — fall back
        # to the default column rather than silently costing at zero.
        coverage["fell_back_to_default_treatment"] = True
        treatment = await retrieve.default_treatment(conn, jur)
        cur_rate = await retrieve.tariff_rate(conn, jur, current, treatment, as_of)
    if not cur_rate:
        coverage["unpriced_items"].append(current)
        return result

    cur_measures = await retrieve.measures(conn, jur, current, product.get("origin_iso"), as_of)
    result.update({
        "baseline": {**info, **cur_rate}, "treatment": treatment, "measures": cur_measures,
    })

    embedder = get_embedder()
    embedding = await embedder.embed_one(
        f"{product.get('description') or ''} {product.get('materials') or ''}"
    )

    candidates: list[Candidate] = []
    candidates += await _reclassification_candidates(
        conn, jur, as_of, product, current, treatment, cur_rate, cur_measures,
        embedding, coverage,
    )
    candidates += await _treatment_candidates(
        conn, jur, as_of, product, current, treatment, cur_rate, cur_measures
    )
    candidates += await _program_candidates(
        conn, jur, as_of, product, current, treatment, cur_rate, cur_measures, overrides
    )
    result["candidates"] = candidates
    return result


# --------------------------------------------------------------------------- #
# Optimization
# --------------------------------------------------------------------------- #
async def optimize_product(product_id: int, as_of: date | None = None) -> list[dict]:
    llm = get_llm()
    async with connection() as conn:
        scenario = await load_scenario(conn, product_id, None, as_of)
        if not scenario or not scenario.get("baseline"):
            return []
        product, jur = scenario["product"], scenario["product"]["dest_iso"]
        costing_date = scenario["as_of"]
        steering = await guidance.for_prompt("explain", jur)

        rows: list[dict] = []
        for c in scenario["candidates"]:
            if c.lever not in AUTO_LEVERS:
                continue
            rec = engine.evaluate(product, c, scenario["currency"])
            rec.pop("breakdown", None)
            if rec["saving"] <= 0:
                continue
            try:
                rec["rationale"] = await llm.explain(
                    _explain_payload(product, c, jur), steering
                )
            except Exception:
                rec["rationale"] = c.rationale_basis or ""
            rec["as_of"] = costing_date
            rows.append(rec)

        # Supersede, never delete: corrections reference recommendation rows, and
        # decision history is the future fine-tuning set. Deleting would either
        # violate the FK or destroy the training data.
        await conn.execute(
            "UPDATE recommendations SET status = 'superseded' "
            "WHERE product_id = %s AND status <> 'superseded'",
            (product_id,),
        )
        for r in rows:
            await conn.execute(
                "INSERT INTO recommendations "
                "(product_id, jurisdiction_iso, as_of, lever, from_hs, to_hs, "
                " from_treatment, to_treatment, current_duty, proposed_duty, saving, "
                " currency, rationale, citation_id, confidence, status, graph_path, provenance) "
                "VALUES (%(product_id)s,%(jurisdiction_iso)s,%(as_of)s,%(lever)s,%(from_hs)s,"
                "%(to_hs)s,%(from_treatment)s,%(to_treatment)s,%(current_duty)s,"
                "%(proposed_duty)s,%(saving)s,%(currency)s,%(rationale)s,%(citation_id)s,"
                "%(confidence)s,%(status)s,%(graph_path)s,%(provenance)s)",
                {**r, "graph_path": Json(r["graph_path"]), "provenance": Json(r["provenance"])},
            )

        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                "SELECT * FROM recommendations "
                "WHERE product_id = %s AND status <> 'superseded' ORDER BY saving DESC",
                (product_id,),
            )
            return await cur.fetchall()
