"""One-time (idempotent) setup: embed reference data, (re)build the knowledge
graph from the relational tables, and pre-compute recommendations.

Run from the backend/ directory:  python -m app.scripts.setup
"""
from __future__ import annotations

import asyncio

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
            await cur.execute("SELECT code, description, COALESCE(notes,'') AS notes FROM hs_codes")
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
                "UPDATE hs_codes SET embedding = %s WHERE code = %s", (_vec(emb), r["code"])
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
    print(f"  embedded {len(hs)} HS codes, {len(rulings)} rulings, {len(products)} products")


async def _node(conn, label: str, props: dict) -> None:
    await graph.run_cypher(conn, f"CREATE (n:{label} {graph.props(props)}) RETURN n", ("n",))


async def _edge(conn, a, akey, aval, rel, b, bkey, bval, props: dict | None = None) -> None:
    rprops = (" " + graph.props(props)) if props else ""
    await graph.run_cypher(
        conn,
        f"MATCH (a:{a} {graph.props({akey: aval})}), (b:{b} {graph.props({bkey: bval})}) "
        f"MERGE (a)-[r:{rel}{rprops}]->(b) RETURN r",
        ("r",),
    )


async def build_graph() -> None:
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
            await cur.execute("SELECT iso, name FROM countries")
            countries = await cur.fetchall()
            await cur.execute("SELECT id, name FROM departments")
            departments = await cur.fetchall()
            await cur.execute("SELECT id, name FROM trade_agreements")
            agreements = await cur.fetchall()
            await cur.execute("SELECT code, description, duty_rate, chapter FROM hs_codes")
            hs = await cur.fetchall()
            await cur.execute("SELECT id, citation FROM customs_rulings WHERE hs_code IS NOT NULL")
            rulings = await cur.fetchall()
            await cur.execute("SELECT id, ref, mode, incoterm FROM shipments")
            shipments = await cur.fetchall()
            await cur.execute(
                "SELECT id, sku, description, current_hs_code, origin_iso, dest_iso, "
                "department_id FROM products"
            )
            products = await cur.fetchall()
            await cur.execute("SELECT from_code, to_code, rationale FROM hs_alt_classifications")
            alts = await cur.fetchall()
            await cur.execute("SELECT id, hs_code FROM customs_rulings WHERE hs_code IS NOT NULL")
            ruling_codes = await cur.fetchall()
            await cur.execute("SELECT agreement_id, hs_code FROM preferential_rates")
            covers = await cur.fetchall()
            await cur.execute("SELECT agreement_id, country_iso FROM trade_agreement_members")
            members = await cur.fetchall()
            await cur.execute("SELECT shipment_id, product_id FROM shipment_items")
            ship_items = await cur.fetchall()

        # Nodes
        for c in countries:
            await _node(conn, "Country", {"iso": c["iso"], "name": c["name"]})
        for d in departments:
            await _node(conn, "Department", {"id": d["id"], "name": d["name"]})
        for a in agreements:
            await _node(conn, "TradeAgreement", {"id": a["id"], "name": a["name"]})
        for h in hs:
            await _node(conn, "HSCode", {
                "code": h["code"], "description": h["description"],
                "duty_rate": float(h["duty_rate"]), "chapter": h["chapter"] or "",
            })
        for r in rulings:
            await _node(conn, "Ruling", {"id": r["id"], "citation": r["citation"]})
        for s in shipments:
            await _node(conn, "Shipment", {
                "id": s["id"], "ref": s["ref"] or "", "mode": s["mode"] or "",
                "incoterm": s["incoterm"] or "",
            })
        for p in products:
            await _node(conn, "Product", {
                "id": p["id"], "sku": p["sku"] or f"id:{p['id']}",
                "description": (p["description"] or "")[:120],
            })

        # Edges
        for h in hs:  # HSCode -> Country (US duty schedule)
            await _edge(conn, "HSCode", "code", h["code"], "HAS_DUTY_IN", "Country", "iso", "US")
        for a in alts:
            await _edge(conn, "HSCode", "code", a["from_code"], "ALT_CLASSIFICATION",
                        "HSCode", "code", a["to_code"], {"rationale": a["rationale"] or ""})
        for r in ruling_codes:
            await _edge(conn, "Ruling", "id", r["id"], "SUPPORTS", "HSCode", "code", r["hs_code"])
        for c in covers:
            await _edge(conn, "TradeAgreement", "id", c["agreement_id"], "COVERS",
                        "HSCode", "code", c["hs_code"])
        for m in members:
            await _edge(conn, "TradeAgreement", "id", m["agreement_id"], "INCLUDES",
                        "Country", "iso", m["country_iso"])
        for p in products:
            if p["current_hs_code"]:
                await _edge(conn, "Product", "id", p["id"], "CLASSIFIED_AS",
                            "HSCode", "code", p["current_hs_code"])
            if p["origin_iso"]:
                await _edge(conn, "Product", "id", p["id"], "ORIGIN",
                            "Country", "iso", p["origin_iso"])
            if p["dest_iso"]:
                await _edge(conn, "Product", "id", p["id"], "DEST",
                            "Country", "iso", p["dest_iso"])
            if p["department_id"]:
                await _edge(conn, "Product", "id", p["id"], "BELONGS_TO",
                            "Department", "id", p["department_id"])
        for si in ship_items:
            await _edge(conn, "Product", "id", si["product_id"], "PART_OF",
                        "Shipment", "id", si["shipment_id"])
    print(f"  graph: {len(countries)} countries, {len(hs)} HS codes, {len(products)} products, "
          f"{len(alts)} alt-classifications")


async def optimize_all() -> None:
    async with connection() as conn, conn.cursor() as cur:
        await cur.execute("SELECT id FROM products ORDER BY id")
        ids = [r["id"] for r in await cur.fetchall()]
    total = 0
    for pid in ids:
        try:
            recs = await optimize_product(pid)
            total += len(recs)
        except Exception as exc:  # keep going; report at the end
            print(f"  ! optimize product {pid} failed: {exc}")
    print(f"  generated {total} recommendations across {len(ids)} products")


async def main() -> None:
    print("Setup: embedding reference data...")
    await embed_all()
    print("Setup: building knowledge graph...")
    await build_graph()
    print("Setup: pre-computing recommendations...")
    await optimize_all()
    print("Setup complete.")
    await close_pool()


if __name__ == "__main__":
    asyncio.run(main())
