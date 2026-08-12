"""One-time (idempotent) setup: embed reference data, (re)build the knowledge
graph from the relational tables, and pre-compute recommendations.

Run from the backend/ directory:  python -m app.scripts.setup

The graph is a *projection* of the relational tables, rebuilt from scratch each
run, so the two can never drift. Rate edges are projected at today's date — the
graph confirms that a relationship exists, while the exact figure always comes
from a date-scoped relational lookup at costing time.
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import date

import numpy as np
from psycopg.rows import dict_row

from .. import graph
from ..db import close_pool, connection
from ..llm import get_embedder
from ..pipeline import optimize_product


def _vec(embedding: list[float]) -> np.ndarray:
    return np.asarray(embedding, dtype=np.float32)


async def embed_all() -> None:
    embedder = get_embedder()
    async with connection() as conn:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                "SELECT jurisdiction_iso, code, description, COALESCE(notes,'') AS notes "
                "FROM hs_codes"
            )
            hs = await cur.fetchall()
            await cur.execute("SELECT id, ruling_text FROM customs_rulings")
            rulings = await cur.fetchall()
            await cur.execute(
                "SELECT id, description, COALESCE(materials,'') AS materials FROM products"
            )
            products = await cur.fetchall()

        for r in hs:
            emb = await embedder.embed_one(f"{r['description']} {r['notes']}")
            await conn.execute(
                "UPDATE hs_codes SET embedding = %s "
                "WHERE jurisdiction_iso = %s AND code = %s",
                (_vec(emb), r["jurisdiction_iso"], r["code"]),
            )
        for r in rulings:
            emb = await embedder.embed_one(r["ruling_text"])
            await conn.execute(
                "UPDATE customs_rulings SET embedding = %s WHERE id = %s", (_vec(emb), r["id"])
            )
        for r in products:
            emb = await embedder.embed_one(f"{r['description']} {r['materials']}")
            await conn.execute(
                "UPDATE products SET embedding = %s WHERE id = %s", (_vec(emb), r["id"])
            )
    print(f"  embedded {len(hs)} tariff items, {len(rulings)} rulings, "
          f"{len(products)} products")


async def _node(conn, label: str, props: dict) -> None:
    await graph.run_cypher(conn, f"CREATE (n:{label} {graph.props(props)}) RETURN n", ("n",))


async def _edge(conn, a, akeys: dict, rel, b, bkeys: dict, props: dict | None = None) -> None:
    rprops = (" " + graph.props(props)) if props else ""
    await graph.run_cypher(
        conn,
        f"MATCH (a:{a} {graph.props(akeys)}), (b:{b} {graph.props(bkeys)}) "
        f"MERGE (a)-[r:{rel}{rprops}]->(b) RETURN r",
        ("r",),
    )


async def build_graph(as_of: date | None = None) -> None:
    as_of = as_of or date.today()
    async with connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "SELECT count(*) AS n FROM ag_catalog.ag_graph WHERE name = 'customs'"
            )
            if (await cur.fetchone())["n"]:
                await cur.execute("SELECT drop_graph('customs', true)")
            await cur.execute("SELECT create_graph('customs')")

    async with connection() as conn:
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute("SELECT iso, name, authority, currency FROM jurisdictions")
            jurs = await cur.fetchall()
            await cur.execute("SELECT iso, name FROM countries")
            countries = await cur.fetchall()
            await cur.execute("SELECT id, name FROM departments")
            departments = await cur.fetchall()
            await cur.execute("SELECT id, name FROM trade_agreements")
            agreements = await cur.fetchall()
            await cur.execute(
                "SELECT jurisdiction_iso, code, name, treatment_no, agreement_id, is_default "
                "FROM tariff_treatments"
            )
            treatments = await cur.fetchall()
            await cur.execute(
                "SELECT jurisdiction_iso, code, description, chapter FROM hs_codes"
            )
            hs = await cur.fetchall()
            await cur.execute(
                "SELECT id, jurisdiction_iso, citation, ruling_kind, hs_code "
                "FROM customs_rulings WHERE hs_code IS NOT NULL"
            )
            rulings = await cur.fetchall()
            await cur.execute(
                "SELECT id, jurisdiction_iso, kind, name, authority_ref, origin_iso, "
                "       hs_prefix, ad_valorem "
                "FROM trade_measures "
                "WHERE %(as_of)s >= effective_from "
                "  AND (effective_to IS NULL OR %(as_of)s < effective_to)",
                {"as_of": as_of},
            )
            measures = await cur.fetchall()
            await cur.execute(
                "SELECT id, jurisdiction_iso, lever, name FROM relief_programs"
            )
            programs = await cur.fetchall()
            await cur.execute("SELECT id, ref, mode, incoterm FROM shipments")
            shipments = await cur.fetchall()
            await cur.execute(
                "SELECT id, sku, description, current_hs_code, origin_iso, dest_iso, "
                "department_id FROM products"
            )
            products = await cur.fetchall()
            await cur.execute(
                "SELECT jurisdiction_iso, from_code, to_code, rationale, ruling_id "
                "FROM hs_alt_classifications"
            )
            alts = await cur.fetchall()
            await cur.execute(
                "SELECT DISTINCT ON (r.jurisdiction_iso, r.hs_code, r.treatment_code) "
                "       r.jurisdiction_iso, r.hs_code, r.treatment_code, r.ad_valorem, "
                "       v.label AS rule_version "
                "FROM tariff_rates r LEFT JOIN rule_versions v ON r.rule_version_id = v.id "
                "WHERE %(as_of)s >= r.effective_from "
                "  AND (r.effective_to IS NULL OR %(as_of)s < r.effective_to) "
                "ORDER BY r.jurisdiction_iso, r.hs_code, r.treatment_code, "
                "         r.effective_from DESC",
                {"as_of": as_of},
            )
            rates = await cur.fetchall()
            await cur.execute(
                "SELECT DISTINCT jurisdiction_iso, treatment_code, country_iso "
                "FROM treatment_eligibility "
                "WHERE %(as_of)s >= effective_from "
                "  AND (effective_to IS NULL OR %(as_of)s < effective_to)",
                {"as_of": as_of},
            )
            eligibility = await cur.fetchall()
            await cur.execute("SELECT agreement_id, country_iso FROM trade_agreement_members")
            members = await cur.fetchall()
            await cur.execute("SELECT shipment_id, product_id FROM shipment_items")
            ship_items = await cur.fetchall()

        # ---- Nodes ----
        for j in jurs:
            await _node(conn, "Jurisdiction", {
                "iso": j["iso"], "name": j["name"], "authority": j["authority"],
                "currency": j["currency"],
            })
        for c in countries:
            await _node(conn, "Country", {"iso": c["iso"], "name": c["name"]})
        for d in departments:
            await _node(conn, "Department", {"id": d["id"], "name": d["name"]})
        for a in agreements:
            await _node(conn, "TradeAgreement", {"id": a["id"], "name": a["name"]})
        for t in treatments:
            await _node(conn, "Treatment", {
                "jur": t["jurisdiction_iso"], "code": t["code"], "name": t["name"],
                "treatment_no": t["treatment_no"] or 0,
                "is_default": bool(t["is_default"]),
            })
        for h in hs:
            await _node(conn, "HSCode", {
                "jur": h["jurisdiction_iso"], "code": h["code"],
                "description": h["description"][:160], "chapter": h["chapter"] or "",
            })
        for r in rulings:
            await _node(conn, "Ruling", {
                "id": r["id"], "jur": r["jurisdiction_iso"], "citation": r["citation"],
                "kind": r["ruling_kind"],
            })
        for m in measures:
            await _node(conn, "Measure", {
                "id": m["id"], "jur": m["jurisdiction_iso"], "kind": m["kind"],
                "name": m["name"][:120], "ref": m["authority_ref"] or "",
                "rate": float(m["ad_valorem"]), "prefix": m["hs_prefix"],
            })
        for p in programs:
            await _node(conn, "Program", {
                "id": p["id"], "jur": p["jurisdiction_iso"], "lever": p["lever"],
                "name": p["name"],
            })
        for s in shipments:
            await _node(conn, "Shipment", {
                "id": s["id"], "ref": s["ref"] or "", "mode": s["mode"] or "",
                "incoterm": s["incoterm"] or "",
            })
        for p in products:
            await _node(conn, "Product", {
                "id": p["id"], "sku": p["sku"] or f"id:{p['id']}",
                "description": (p["description"] or "")[:120],
                "jur": p["dest_iso"] or "",
            })

        # ---- Edges ----
        for h in hs:
            await _edge(conn, "HSCode", {"jur": h["jurisdiction_iso"], "code": h["code"]},
                        "IN_SCHEDULE", "Jurisdiction", {"iso": h["jurisdiction_iso"]})
        for t in treatments:
            await _edge(conn, "Treatment", {"jur": t["jurisdiction_iso"], "code": t["code"]},
                        "IN_SCHEDULE", "Jurisdiction", {"iso": t["jurisdiction_iso"]})
            if t["agreement_id"]:
                await _edge(conn, "Treatment",
                            {"jur": t["jurisdiction_iso"], "code": t["code"]},
                            "UNDER", "TradeAgreement", {"id": t["agreement_id"]})
        # Treatment -> HSCode carries the rate in force today: the graph confirms
        # a column is priced for an item; the figure still comes from a date-scoped
        # relational lookup at costing time.
        for r in rates:
            await _edge(conn, "Treatment",
                        {"jur": r["jurisdiction_iso"], "code": r["treatment_code"]},
                        "RATE_FOR", "HSCode",
                        {"jur": r["jurisdiction_iso"], "code": r["hs_code"]},
                        {"ad_valorem": float(r["ad_valorem"]),
                         "rule_version": r["rule_version"] or ""})
        for e in eligibility:
            await _edge(conn, "Treatment",
                        {"jur": e["jurisdiction_iso"], "code": e["treatment_code"]},
                        "OPEN_TO", "Country", {"iso": e["country_iso"]})
        for a in alts:
            await _edge(conn, "HSCode",
                        {"jur": a["jurisdiction_iso"], "code": a["from_code"]},
                        "ALT_CLASSIFICATION", "HSCode",
                        {"jur": a["jurisdiction_iso"], "code": a["to_code"]},
                        {"rationale": a["rationale"] or "",
                         "ruling_id": a["ruling_id"] or ""})
        for r in rulings:
            await _edge(conn, "Ruling", {"id": r["id"]}, "SUPPORTS", "HSCode",
                        {"jur": r["jurisdiction_iso"], "code": r["hs_code"]})
        for m in measures:
            await _edge(conn, "Measure", {"id": m["id"]}, "IN_SCHEDULE", "Jurisdiction",
                        {"iso": m["jurisdiction_iso"]})
            if m["origin_iso"]:
                await _edge(conn, "Measure", {"id": m["id"]}, "TARGETS", "Country",
                            {"iso": m["origin_iso"]})
            # Expand the coverage prefix onto the items it actually reaches, so
            # the explorer can show what a measure touches.
            for h in hs:
                if (h["jurisdiction_iso"] == m["jurisdiction_iso"]
                        and h["code"].startswith(m["hs_prefix"])):
                    await _edge(conn, "Measure", {"id": m["id"]}, "APPLIES_TO", "HSCode",
                                {"jur": h["jurisdiction_iso"], "code": h["code"]})
        for p in programs:
            await _edge(conn, "Program", {"id": p["id"]}, "RELIEVES", "Jurisdiction",
                        {"iso": p["jurisdiction_iso"]})
        for m in members:
            await _edge(conn, "TradeAgreement", {"id": m["agreement_id"]}, "INCLUDES",
                        "Country", {"iso": m["country_iso"]})
        for p in products:
            if p["current_hs_code"] and p["dest_iso"]:
                await _edge(conn, "Product", {"id": p["id"]}, "CLASSIFIED_AS", "HSCode",
                            {"jur": p["dest_iso"], "code": p["current_hs_code"]})
            if p["origin_iso"]:
                await _edge(conn, "Product", {"id": p["id"]}, "ORIGIN", "Country",
                            {"iso": p["origin_iso"]})
            if p["dest_iso"]:
                await _edge(conn, "Product", {"id": p["id"]}, "DEST", "Country",
                            {"iso": p["dest_iso"]})
            if p["department_id"]:
                await _edge(conn, "Product", {"id": p["id"]}, "BELONGS_TO", "Department",
                            {"id": p["department_id"]})
        for si in ship_items:
            await _edge(conn, "Product", {"id": si["product_id"]}, "PART_OF", "Shipment",
                        {"id": si["shipment_id"]})

    print(f"  graph: {len(jurs)} jurisdictions, {len(hs)} tariff items, "
          f"{len(treatments)} treatments, {len(rates)} rate edges, "
          f"{len(measures)} measures, {len(products)} products, "
          f"{len(alts)} alt-classifications")


async def optimize_all(as_of: date | None = None) -> None:
    async with connection() as conn, conn.cursor() as cur:
        await cur.execute("SELECT id FROM products ORDER BY id")
        ids = [r["id"] for r in await cur.fetchall()]
    total = 0
    for pid in ids:
        try:
            recs = await optimize_product(pid, as_of)
            total += len(recs)
        except Exception as exc:  # keep going; report at the end
            print(f"  ! optimize product {pid} failed: {exc}")
    print(f"  generated {total} recommendations across {len(ids)} products")


async def main(as_of: date | None = None) -> None:
    print(f"Setup (rules as of {as_of or date.today()}): embedding reference data...")
    await embed_all()
    print("Setup: building knowledge graph...")
    await build_graph(as_of)
    print("Setup: pre-computing recommendations...")
    await optimize_all(as_of)
    print("Setup complete.")
    await close_pool()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--as-of", type=date.fromisoformat, default=None,
        help="Cost against the rules in force on this date (YYYY-MM-DD). "
             "Defaults to today.",
    )
    args = parser.parse_args()
    asyncio.run(main(args.as_of))
