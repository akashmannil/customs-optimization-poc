"""Pipeline orchestration: ingest a document into a product, and optimize a
product into costed, gated recommendations."""
from __future__ import annotations

import numpy as np
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Json

from .. import graph
from ..config import settings
from ..db import connection
from ..llm import get_embedder, get_llm
from ..models import ManualProductIn
from ..rules import Candidate, engine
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
    await graph.run_cypher(
        conn,
        f"MERGE (p:Product {graph.props({'id': pid})}) "
        f"SET p.sku = {graph.cy_lit(sku)}, p.description = {graph.cy_lit(desc)} RETURN p",
        ("p",),
    )
    edges = []
    if product.get("current_hs_code"):
        edges.append(("HSCode", "code", product["current_hs_code"], "CLASSIFIED_AS"))
    if product.get("origin_iso"):
        edges.append(("Country", "iso", product["origin_iso"], "ORIGIN"))
    if product.get("dest_iso"):
        edges.append(("Country", "iso", product["dest_iso"], "DEST"))
    if product.get("department_id"):
        edges.append(("Department", "id", product["department_id"], "BELONGS_TO"))
    for label, key, val, rel in edges:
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


async def _create_product(
    conn: psycopg.AsyncConnection, fields: dict, document_id: int | None, embedder
) -> dict:
    desc = fields.get("description") or "(no description)"
    materials = fields.get("materials")
    value = fields.get("declared_value") or 0
    weight = fields.get("weight_kg")
    qty = fields.get("unit_count") or 1
    sku = fields.get("sku")
    department_id = fields.get("department_id")

    origin = fields.get("origin_iso")
    origin = origin if await _valid_iso(conn, origin) else None
    dest = fields.get("dest_iso") or "US"
    dest = dest if await _valid_iso(conn, dest) else "US"

    embedding = await embedder.embed_one(f"{desc} {materials or ''}")

    current_hs = fields.get("hs_code_guess") or fields.get("current_hs_code")
    if current_hs and not await retrieve.code_info(conn, current_hs):
        current_hs = None
    if not current_hs:  # infer a current classification from semantics (stage 3+)
        current_hs = await retrieve.classify(conn, embedding)

    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(
            "INSERT INTO products "
            "(sku, description, materials, declared_value, sell_price, freight_per_unit, "
            " weight_kg, unit_count, origin_iso, dest_iso, current_hs_code, department_id, "
            " document_id, status, embedding) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'extracted',%s) RETURNING *",
            (sku, desc, materials, value, fields.get("sell_price"),
             fields.get("freight_per_unit") or 0, weight, qty, origin, dest, current_hs,
             department_id, document_id, np.asarray(embedding, dtype=np.float32)),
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
        fields = await extract_fields(text, llm)
        product = await _create_product(conn, fields, doc_id, embedder)
        await conn.execute("UPDATE documents SET status='extracted' WHERE id=%s", (doc_id,))
    return {"document_id": doc_id, "product": product, "extracted_fields": fields}


async def create_manual_product(payload: ManualProductIn) -> dict:
    embedder = get_embedder()
    fields = payload.model_dump()
    async with connection() as conn:
        product = await _create_product(conn, fields, None, embedder)
    return product


# --------------------------------------------------------------------------- #
# Optimization
# --------------------------------------------------------------------------- #
def _explain_payload(product: dict, c: Candidate) -> dict:
    return {
        "lever": c.lever,
        "product_description": product.get("description"),
        "product_materials": product.get("materials"),
        "from_hs": c.from_hs,
        "to_hs": c.to_hs,
        "to_description": c.to_description,
        "rationale": c.rationale_basis,
        "citation": c.citation_id,
        "origin_iso": product.get("origin_iso"),
        "agreement": c.agreement,
    }


def _remedy_note(cur_names: list[str], cand_names: list[str], cur_total, cand_total) -> str:
    """Sentence describing the trade-remedy delta a code shift produces."""
    escaped = [n for n in cur_names if n not in cand_names]
    if escaped and cand_total < cur_total:
        return (
            f" The proposed heading also falls outside {', '.join(escaped)}, "
            f"removing that surcharge."
        )
    return ""


async def _gather_candidates(conn, product: dict, baseline: dict, embedding) -> list[Candidate]:
    """Build candidates with *effective* rates: base ad-valorem + any trade-remedy
    surcharges for the product's origin, plus per-unit specific components."""
    current = product["current_hs_code"]
    origin = product.get("origin_iso")
    cur_remedy, cur_remedy_names = await retrieve.remedies(conn, current, origin)
    cur_rate = baseline["duty_rate"] + cur_remedy
    cur_specific = baseline.get("specific_rate") or 0
    candidates: list[Candidate] = []
    alt_codes: set[str] = set()

    async def effective(code: str, base_rate):
        rem, names = await retrieve.remedies(conn, code, origin)
        return base_rate + rem, rem, names

    # (a) Graph-vetted alternative classifications.
    for a in await graph.alt_classifications(conn, current):
        info = await retrieve.code_info(conn, a["code"]) or {}
        base = info.get("duty_rate", a.get("duty_rate"))
        eff, rem, names = await effective(a["code"], base)
        rulings = await graph.rulings_supporting(conn, a["code"])
        candidates.append(Candidate(
            lever="hs_reclassification", from_hs=current, to_hs=a["code"],
            current_rate=cur_rate, proposed_rate=eff,
            current_specific=cur_specific, proposed_specific=info.get("specific_rate") or 0,
            similarity=await retrieve.code_similarity(conn, embedding, a["code"]),
            graph_confirmed=True, has_ruling=bool(rulings),
            citation_id=(rulings[0]["id"] if rulings else None),
            to_description=info.get("description"),
            rationale_basis=(a.get("rationale") or "")
            + _remedy_note(cur_remedy_names, names, cur_remedy, rem),
        ))
        alt_codes.add(a["code"])

    # (b) Semantic-only candidates (hybrid retrieval; no graph edge -> low confidence).
    for s in await retrieve.semantic_hs_candidates(
        conn, embedding, current, baseline["duty_rate"], settings.retrieval_top_k
    ):
        if s["code"] in alt_codes or s["similarity"] < settings.semantic_min_similarity:
            continue
        eff, rem, names = await effective(s["code"], s["duty_rate"])
        rulings = await graph.rulings_supporting(conn, s["code"])
        candidates.append(Candidate(
            lever="hs_reclassification", from_hs=current, to_hs=s["code"],
            current_rate=cur_rate, proposed_rate=eff,
            current_specific=cur_specific, proposed_specific=s.get("specific_rate") or 0,
            similarity=s["similarity"], graph_confirmed=False, has_ruling=bool(rulings),
            citation_id=(rulings[0]["id"] if rulings else None),
            to_description=s["description"],
            rationale_basis="Semantically similar lower-duty heading; no precedent "
                            "edge in the graph — requires broker review."
            + _remedy_note(cur_remedy_names, names, cur_remedy, rem),
        ))

    # (c) FTA / origin qualification on the current code. Preferential rates
    # replace the base rate but do NOT remove trade-remedy surcharges.
    if origin:
        for f in await graph.fta_for(conn, current, origin):
            pref = await retrieve.preferential_rate(conn, f["id"], current)
            if pref is None:
                continue
            candidates.append(Candidate(
                lever="fta_origin_qualification", from_hs=current, to_hs=current,
                current_rate=cur_rate, proposed_rate=pref + cur_remedy,
                current_specific=cur_specific, proposed_specific=cur_specific,
                similarity=1.0, graph_confirmed=True, agreement=f["name"],
                to_description=baseline.get("description"),
            ))
    return candidates


# Scenario fields the what-if workbench may override before recomputation.
OVERRIDABLE = {
    "declared_value", "sell_price", "freight_per_unit", "unit_count",
    "origin_iso", "dest_iso", "department_id",
}


async def load_scenario(
    conn, product_id: int, overrides: dict | None = None
) -> tuple[dict | None, dict | None, list[Candidate]]:
    """Load a product, apply scenario overrides, and gather costed candidates.
    Pure read — shared by optimize_product (no overrides) and the what-if
    workbench (user-supplied overrides, never persisted here)."""
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute("SELECT * FROM products WHERE id = %s", (product_id,))
        product = await cur.fetchone()
    if not product:
        return None, None, []
    product.pop("embedding", None)
    for key, value in (overrides or {}).items():
        if key in OVERRIDABLE and value is not None:
            product[key] = value
    if not product.get("current_hs_code"):
        return product, None, []
    baseline = await retrieve.code_info(conn, product["current_hs_code"])
    if not baseline:
        return product, None, []
    embedder = get_embedder()
    embedding = await embedder.embed_one(
        f"{product.get('description') or ''} {product.get('materials') or ''}"
    )
    candidates = await _gather_candidates(conn, product, baseline, embedding)
    return product, baseline, candidates


async def optimize_product(product_id: int) -> list[dict]:
    llm = get_llm()
    async with connection() as conn:
        product, baseline, candidates = await load_scenario(conn, product_id)
        if not product or not baseline:
            return []

        rows: list[dict] = []
        for c in candidates:
            rec = engine.evaluate(product, c)
            if rec["saving"] <= 0:
                continue
            try:
                rec["rationale"] = await llm.explain(_explain_payload(product, c))
            except Exception:
                rec["rationale"] = c.rationale_basis or ""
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
                "(product_id, lever, from_hs, to_hs, current_duty, proposed_duty, saving, "
                " currency, rationale, citation_id, confidence, status, graph_path) "
                "VALUES (%(product_id)s,%(lever)s,%(from_hs)s,%(to_hs)s,%(current_duty)s,"
                "%(proposed_duty)s,%(saving)s,%(currency)s,%(rationale)s,%(citation_id)s,"
                "%(confidence)s,%(status)s,%(graph_path)s)",
                {**r, "graph_path": Json(r["graph_path"])},
            )

        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                "SELECT * FROM recommendations "
                "WHERE product_id = %s AND status <> 'superseded' ORDER BY saving DESC",
                (product_id,),
            )
            return await cur.fetchall()
