"""Stage 5½ — the what-if workbench.

`what_if` recomputes the full option set for a product under user-supplied
constraint overrides (origin, values, quantity, department, savings split) and
returns duty + landed-cost + margin outcomes for every lever. It is **stateless
and deterministic** — pure rules-engine math, no DB writes, no LLM calls — so the
UI can call it on every slider move.

`finalize` locks a chosen option in: it re-derives the numbers server-side
(client figures are never trusted), persists the scenario onto the product,
writes a `finalized_plans` row (the exportable artifact), and refreshes the
product's recommendations.
"""
from __future__ import annotations

from decimal import Decimal

from psycopg.rows import dict_row
from psycopg.types.json import Json

from .. import graph
from ..db import connection
from ..rules import duty, engine, margin
from . import retrieve
from .orchestrator import (
    OVERRIDABLE,
    _link_product_graph,
    _valid_iso,
    load_scenario,
    optimize_product,
)


def _baseline_block(product: dict, baseline: dict, current_duty: Decimal,
                    remedy_names: list[str]) -> dict:
    m = margin.line_margin(
        product.get("sell_price"), product["declared_value"],
        product.get("freight_per_unit") or 0, product.get("unit_count") or 1, current_duty,
    )
    return {
        "hs_code": product["current_hs_code"],
        "hs_description": baseline.get("description"),
        "duty": current_duty,
        "remedies": remedy_names,
        "unit_price": product.get("sell_price"),
        **m,
    }


async def what_if(product_id: int, overrides: dict, customer_share: float,
                  levers: list[str] | None) -> dict | None:
    async with connection() as conn:
        product, baseline, candidates = await load_scenario(conn, product_id, overrides)
        if not product:
            return None
        if not baseline:
            return {"product": product, "baseline": None, "options": []}

        qty = product.get("unit_count") or 1
        remedy_total, remedy_names = await retrieve.remedies(
            conn, product["current_hs_code"], product.get("origin_iso")
        )
        current_duty = duty.line_duty(
            product["declared_value"], qty,
            baseline["duty_rate"] + remedy_total, baseline["specific_rate"],
        )
        base = _baseline_block(product, baseline, current_duty, remedy_names)

        options = []
        for c in candidates:
            if levers and c.lever not in levers:
                continue
            rec = engine.evaluate(product, c)
            if rec["saving"] <= 0:
                continue
            outcome = margin.apply_option(
                base, rec["saving"], customer_share, product.get("sell_price"), qty
            )
            options.append({
                **{k: rec[k] for k in (
                    "lever", "from_hs", "to_hs", "current_duty", "proposed_duty",
                    "saving", "currency", "citation_id", "confidence", "status",
                    "graph_path",
                )},
                "to_description": c.to_description,
                "agreement": c.agreement,
                # Deterministic basis text only — the full LLM rationale is
                # generated on finalize/optimize, not per keystroke.
                "rationale": c.rationale_basis,
                **outcome,
            })
        options.sort(key=lambda o: o["company_benefit"], reverse=True)
        return {
            "product": product,
            "scenario": {"overrides": {k: v for k, v in (overrides or {}).items()
                                       if k in OVERRIDABLE and v is not None},
                         "customer_share": customer_share},
            "baseline": base,
            "options": options,
        }


async def _persist_overrides(conn, product_id: int, product: dict, overrides: dict) -> None:
    """Apply validated scenario overrides to the product row and re-link its
    graph edges so the knowledge graph reflects the finalized reality."""
    clean: dict = {}
    for key, value in (overrides or {}).items():
        if key not in OVERRIDABLE or value is None:
            continue
        if key in ("origin_iso", "dest_iso") and not await _valid_iso(conn, value):
            continue
        clean[key] = value
    if clean:
        sets = ", ".join(f"{k} = %({k})s" for k in clean)
        await conn.execute(
            f"UPDATE products SET {sets} WHERE id = %(id)s", {**clean, "id": product_id}
        )
    # Drop stale relationship edges, then re-link from current state.
    for rel in ("ORIGIN", "DEST", "BELONGS_TO", "CLASSIFIED_AS"):
        await graph.run_cypher(
            conn,
            f"MATCH (p:Product {graph.props({'id': product_id})})-[r:{rel}]->() DELETE r",
            ("r",),
        )
    await _link_product_graph(conn, {**product, "id": product_id})


async def finalize(product_id: int, overrides: dict, customer_share: float,
                   lever: str, to_hs: str | None) -> dict | None:
    """Re-derive the selected option server-side and lock it in."""
    result = await what_if(product_id, overrides, customer_share, None)
    if not result or not result.get("baseline"):
        return None
    chosen = next(
        (o for o in result["options"]
         if o["lever"] == lever and (to_hs is None or o["to_hs"] == to_hs)),
        None,
    )
    if not chosen:
        return None

    product, base = result["product"], result["baseline"]
    async with connection() as conn:
        await _persist_overrides(conn, product_id, product, overrides)
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                "INSERT INTO finalized_plans "
                "(product_id, lever, from_hs, to_hs, scenario, current_duty, proposed_duty, "
                " saving, customer_share, customer_benefit, company_benefit, revenue, "
                " margin_before, margin_after, citation_id, confidence, graph_path, currency) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
                (
                    product_id, chosen["lever"], chosen["from_hs"], chosen["to_hs"],
                    Json(result["scenario"]), chosen["current_duty"], chosen["proposed_duty"],
                    chosen["saving"], max(0.0, min(1.0, customer_share)),
                    chosen["customer_benefit"], chosen["company_benefit"],
                    base.get("revenue"), base.get("margin"), chosen.get("margin_after"),
                    chosen["citation_id"], chosen["confidence"], Json(chosen["graph_path"]),
                    chosen["currency"],
                ),
            )
            plan = await cur.fetchone()

    # Refresh recommendations against the finalized product state (supersedes
    # the old set; generates LLM rationales once, not per keystroke).
    recommendations = await optimize_product(product_id)
    return {"plan": plan, "recommendations": recommendations}
