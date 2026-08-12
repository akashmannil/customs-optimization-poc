"""Apache AGE (openCypher) helpers.

The graph is the *confirmation* layer: pgvector proposes candidate HS codes and
rulings by semantic similarity, and these traversals verify that a defensible
relationship (an ALT_CLASSIFICATION edge, a SUPPORTS ruling, an FTA that covers
the code and includes the origin country) actually exists in the graph.

Apache AGE requires the graph name and query to be passed as SQL string
*constants*, and parameter binding inside cypher() is awkward (PREPARE/EXECUTE
only). Since every value we interpolate originates from our own database (HS
codes, integer ids), we inline values through `cy_lit`, which escapes strings.
"""
from __future__ import annotations

import json
import secrets
from typing import Any

import psycopg
from psycopg import sql

from .config import settings


def cy_lit(value: Any) -> str:
    """Render a Python value as a Cypher literal (escaping strings)."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    s = str(value).replace("\\", "\\\\").replace("'", "\\'")
    return f"'{s}'"


def props(d: dict[str, Any]) -> str:
    """Render a dict as a Cypher property map: {k: 'v', ...}."""
    return "{" + ", ".join(f"{k}: {cy_lit(v)}" for k, v in d.items()) + "}"


def parse_agtype(raw: Any) -> Any:
    """Parse a returned agtype text value into a Python object."""
    if raw is None or not isinstance(raw, str):
        return raw
    s = raw.strip()
    for suffix in ("::vertex", "::edge", "::path"):
        if s.endswith(suffix):
            s = s[: -len(suffix)]
            break
    try:
        return json.loads(s)
    except (ValueError, TypeError):
        return s


async def run_cypher(
    conn: psycopg.AsyncConnection,
    query: str,
    columns: tuple[str, ...] = ("v",),
) -> list[tuple]:
    """Execute a Cypher query and return rows as tuples of parsed values."""
    coldefs = sql.SQL(", ").join(
        sql.SQL("{} agtype").format(sql.Identifier(c)) for c in columns
    )
    # AGE requires the query as a dollar-quoted string constant (not a normal
    # quoted literal), and the property-map braces must pass through verbatim, so
    # the query is wrapped in a dollar tag and concatenated as SQL. Values can
    # originate from user uploads (product descriptions), so a *fixed* tag would
    # be an injection vector — generate a random tag and ensure the query can't
    # contain it.
    tag = f"$cy{secrets.token_hex(8)}$"
    while tag in query:  # astronomically unlikely; loop for completeness
        tag = f"$cy{secrets.token_hex(8)}$"
    q_block = sql.SQL(f"{tag}{query}{tag}")
    stmt = (
        sql.SQL("SELECT * FROM cypher(")
        + sql.Literal(settings.age_graph)
        + sql.SQL(", ")
        + q_block
        + sql.SQL(") AS (")
        + coldefs
        + sql.SQL(")")
    )
    async with conn.cursor() as cur:
        await cur.execute(stmt)
        rows = await cur.fetchall()
    return [tuple(parse_agtype(r[c]) for c in columns) for r in rows]


# --------------------------------------------------------------------------- #
# Runtime read helpers (the "graph confirms the candidate" step)
# --------------------------------------------------------------------------- #
async def alt_classifications(conn, jur: str, code: str) -> list[dict]:
    """Defensible alternative tariff items reachable via an ALT_CLASSIFICATION edge.

    Tariff items are jurisdiction-scoped, so both ends of the edge are matched on
    (jurisdiction, code) — 8528.52 in the Canadian schedule is a different node
    from 8528.52 in the US one, and an edge must never cross between them.
    """
    rows = await run_cypher(
        conn,
        f"MATCH (:HSCode {props({'jur': jur, 'code': code})})"
        f"-[r:ALT_CLASSIFICATION]->(alt:HSCode {props({'jur': jur})}) "
        "RETURN alt.code, alt.description, r.rationale, r.ruling_id",
        columns=("code", "description", "rationale", "ruling_id"),
    )
    return [
        {"code": c, "description": d, "rationale": r, "ruling_id": rid or None}
        for c, d, r, rid in rows
    ]


async def rulings_supporting(conn, jur: str, code: str) -> list[dict]:
    """Rulings that SUPPORT a given tariff item (citation source)."""
    rows = await run_cypher(
        conn,
        f"MATCH (rl:Ruling)-[:SUPPORTS]->(:HSCode {props({'jur': jur, 'code': code})}) "
        "RETURN rl.id, rl.citation, rl.kind",
        columns=("id", "citation", "kind"),
    )
    return [{"id": i, "citation": c, "kind": k} for i, c, k in rows]


async def treatments_covering(conn, jur: str, code: str, origin_iso: str) -> list[dict]:
    """Treatment columns whose agreement both COVERS the item and INCLUDES the
    origin country — the graph's confirmation of a preference claim.

    The relational tables already know the rate and the beneficiary list; this
    traversal is what turns "a cheaper column exists" into "a documented
    agreement connects this good to this country", which is the difference
    between a lead and a defensible claim.
    """
    rows = await run_cypher(
        conn,
        "MATCH (tr:Treatment)-[:RATE_FOR]->"
        f"(:HSCode {props({'jur': jur, 'code': code})}), "
        "(tr)-[:UNDER]->(ta:TradeAgreement)-[:INCLUDES]->"
        f"(:Country {props({'iso': origin_iso})}) "
        "RETURN tr.code, ta.id, ta.name",
        columns=("code", "agreement_id", "agreement_name"),
    )
    return [{"code": c, "agreement_id": a, "agreement_name": n} for c, a, n in rows]


async def measures_covering(conn, jur: str, code: str, origin_iso: str) -> list[dict]:
    """Additional-duty measures the graph links to an item + origin."""
    rows = await run_cypher(
        conn,
        "MATCH (m:Measure)-[:APPLIES_TO]->"
        f"(:HSCode {props({'jur': jur, 'code': code})}), "
        f"(m)-[:TARGETS]->(:Country {props({'iso': origin_iso})}) "
        "RETURN m.id, m.name, m.kind",
        columns=("id", "name", "kind"),
    )
    return [{"id": i, "name": n, "kind": k} for i, n, k in rows]


async def overview(conn, limit: int = 1200, jurisdiction: str | None = None) -> dict:
    """Whole-graph snapshot for the frontend explorer (small dataset).

    `jurisdiction` filters to one tariff schedule plus the shared entities
    (countries, agreements, departments, products), which is what makes the
    explorer readable once both CA and US are loaded.
    """
    node_rows = await run_cypher(conn, f"MATCH (n) RETURN n LIMIT {int(limit)}", ("n",))
    edge_rows = await run_cypher(
        conn, f"MATCH ()-[e]->() RETURN e LIMIT {int(limit * 3)}", ("e",)
    )

    nodes = []
    for (n,) in node_rows:
        if not isinstance(n, dict):
            continue
        props_ = n.get("properties", {}) or {}
        if jurisdiction and props_.get("jur") and props_["jur"] != jurisdiction:
            continue
        nodes.append({"id": n["id"], "label": n["label"], "properties": props_})

    keep = {n["id"] for n in nodes}
    edges = [
        {
            "id": e["id"],
            "label": e["label"],
            "source": e["start_id"],
            "target": e["end_id"],
            "properties": e.get("properties", {}) or {},
        }
        for (e,) in edge_rows
        if isinstance(e, dict) and e["start_id"] in keep and e["end_id"] in keep
    ]
    return {"nodes": nodes, "edges": edges}
