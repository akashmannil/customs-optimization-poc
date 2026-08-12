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
async def alt_classifications(conn, code: str) -> list[dict]:
    """Defensible alternative HS codes reachable via an ALT_CLASSIFICATION edge."""
    rows = await run_cypher(
        conn,
        f"MATCH (:HSCode {props({'code': code})})-[r:ALT_CLASSIFICATION]->(alt:HSCode) "
        "RETURN alt.code, alt.duty_rate, r.rationale",
        columns=("code", "duty_rate", "rationale"),
    )
    return [{"code": c, "duty_rate": d, "rationale": r} for c, d, r in rows]


async def rulings_supporting(conn, code: str) -> list[dict]:
    """Rulings that SUPPORT a given HS code (citation source)."""
    rows = await run_cypher(
        conn,
        f"MATCH (rl:Ruling)-[:SUPPORTS]->(:HSCode {props({'code': code})}) "
        "RETURN rl.id, rl.citation",
        columns=("id", "citation"),
    )
    return [{"id": i, "citation": c} for i, c in rows]


async def fta_for(conn, code: str, origin_iso: str) -> list[dict]:
    """Trade agreements that COVER the code AND INCLUDE the origin country."""
    rows = await run_cypher(
        conn,
        "MATCH (ta:TradeAgreement)-[:COVERS]->"
        f"(:HSCode {props({'code': code})}), "
        f"(ta)-[:INCLUDES]->(:Country {props({'iso': origin_iso})}) "
        "RETURN ta.id, ta.name",
        columns=("id", "name"),
    )
    return [{"id": i, "name": n} for i, n in rows]


async def overview(conn, limit: int = 500) -> dict:
    """Whole-graph snapshot for the frontend graph explorer (small dataset)."""
    node_rows = await run_cypher(conn, f"MATCH (n) RETURN n LIMIT {int(limit)}", ("n",))
    edge_rows = await run_cypher(
        conn, f"MATCH ()-[e]->() RETURN e LIMIT {int(limit)}", ("e",)
    )
    nodes = [
        {
            "id": n["id"],
            "label": n["label"],
            "properties": n.get("properties", {}),
        }
        for (n,) in node_rows
        if isinstance(n, dict)
    ]
    edges = [
        {
            "id": e["id"],
            "label": e["label"],
            "source": e["start_id"],
            "target": e["end_id"],
        }
        for (e,) in edge_rows
        if isinstance(e, dict)
    ]
    return {"nodes": nodes, "edges": edges}
