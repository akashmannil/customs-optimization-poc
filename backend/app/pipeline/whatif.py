"""The what-if workbench and the batch impact model.

`what_if` recomputes the full option set for one product under user-supplied
constraint overrides (origin, values, quantity, release province, costing date,
re-export share, deferral period, savings split) and returns duty, tax,
landed-cost and margin outcomes for every lever. It is **stateless and
deterministic** — pure rules-engine math, no DB writes, no LLM calls — so the UI
can call it on every slider move.

`batch_impact` answers the same question for a *set* of selections across the
book: what happens to portfolio duty, margin and GST float if these options are
taken together. That is what the interactive knowledge graph toggles drive.

`finalize` locks a chosen option in: it re-derives the numbers server-side
(client figures are never trusted), persists the scenario onto the product,
writes a `finalized_plans` row (the exportable artifact), and refreshes the
product's recommendations.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from psycopg.rows import dict_row
from psycopg.types.json import Json

from .. import graph
from ..config import settings
from ..db import connection
from ..rules import duty, engine, margin, tax
from . import retrieve
from .orchestrator import (
    ASSERTIONS,
    OVERRIDABLE,
    _link_product_graph,
    _valid_iso,
    load_scenario,
    optimize_product,
)


# --------------------------------------------------------------------------- #
# Serialization helpers
# --------------------------------------------------------------------------- #
def _breakdown_dict(b: duty.DutyBreakdown | None) -> dict | None:
    if b is None:
        return None
    return {
        "value_for_duty": b.value_for_duty,
        "treatment": b.treatment_code,
        "ad_valorem": b.ad_valorem,
        "specific_rate": b.specific_rate,
        "schedule_duty": b.schedule_duty,
        "measures_duty": b.measures_duty,
        "total_duty": b.total_duty,
        "effective_rate": b.effective_rate,
        "charges": [
            {
                "kind": c.kind, "name": c.name, "authority_ref": c.authority_ref,
                "ad_valorem": c.ad_valorem, "amount": c.amount,
                "survives_preference": c.survives_preference,
                "remission_available": c.remission_available,
                "rule_version": c.rule_version, "effective_from": c.effective_from,
                "url": c.source_url,
            }
            for c in b.charges
        ],
    }


def _tax_dict(a: tax.TaxAssessment) -> dict:
    return {
        "total": a.total,
        "recoverable": a.recoverable,
        "non_recoverable": a.non_recoverable,
        "charges": [
            {
                "kind": c.kind, "region_code": c.region_code, "region_name": c.region_name,
                "rate": c.rate, "amount": c.amount, "recoverable": c.recoverable,
                "basis": c.basis, "rule_version": c.rule_version, "note": c.note,
            }
            for c in a.charges
        ],
    }


def _scenario_block(overrides: dict, customer_share: float, as_of: date) -> dict:
    return {
        "overrides": {k: v for k, v in (overrides or {}).items()
                      if k in OVERRIDABLE and v is not None},
        "assertions": {k: v for k, v in (overrides or {}).items()
                       if k in ASSERTIONS and v is not None},
        "customer_share": customer_share,
        "as_of": as_of.isoformat(),
    }


# --------------------------------------------------------------------------- #
# Single-product what-if
# --------------------------------------------------------------------------- #
async def _cost_line(conn, scenario: dict, product: dict, tax_rows: list[dict]):
    """Baseline duty + tax + margin for a product under a loaded scenario."""
    baseline, treatment = scenario["baseline"], scenario["treatment"]
    qty = product.get("unit_count") or 1

    assessed = duty.assess_duty(
        product["declared_value"], qty, treatment,
        baseline["ad_valorem"], baseline["specific_rate"], scenario["measures"],
    )
    taxes = tax.assess_taxes(
        tax_rows, assessed.value_for_duty, assessed.total_duty,
        product.get("province_code"),
    )
    m = margin.line_margin(
        product.get("sell_price"), product["declared_value"],
        product.get("freight_per_unit") or 0, qty, assessed.total_duty,
        taxes.non_recoverable, taxes.recoverable,
    )
    return assessed, taxes, m


async def what_if(product_id: int, overrides: dict, customer_share: float,
                  levers: list[str] | None, as_of: date | None = None) -> dict | None:
    async with connection() as conn:
        scenario = await load_scenario(conn, product_id, overrides, as_of)
        if not scenario:
            return None
        product = scenario["product"]
        costing_date = scenario["as_of"]
        jur = product.get("dest_iso") or settings.default_jurisdiction
        block = _scenario_block(overrides, customer_share, costing_date)

        if not scenario.get("baseline"):
            return {"product": product, "jurisdiction": scenario["jurisdiction"],
                    "currency": scenario["currency"], "scenario": block,
                    "coverage": scenario["coverage"], "baseline": None, "options": []}

        tax_rows = await retrieve.tax_rows(conn, jur, costing_date)
        assessed, taxes, m = await _cost_line(conn, scenario, product, tax_rows)
        baseline = scenario["baseline"]
        qty = product.get("unit_count") or 1

        base = {
            "hs_code": product["current_hs_code"],
            "hs_description": baseline.get("description"),
            "treatment": scenario["treatment"],
            "duty": assessed.total_duty,
            "duty_breakdown": _breakdown_dict(assessed),
            "taxes": _tax_dict(taxes),
            "measures": [m_["name"] for m_ in scenario["measures"]],
            "unit_price": product.get("sell_price"),
            "rule_version": baseline.get("rule_version"),
            **m,
        }

        options = []
        for c in scenario["candidates"]:
            if levers and c.lever not in levers:
                continue
            rec = engine.evaluate(product, c, scenario["currency"])
            bd = rec.pop("breakdown")
            if rec["saving"] <= 0:
                continue

            # Tax follows duty: a lower duty-paid value means a smaller GST/HST
            # float and, where provincial tax applies, a genuinely lower landed
            # cost. Deferral levers do not change the assessed duty at all.
            after_duty = rec["proposed_duty"] if c.proposed is not None else assessed.total_duty
            taxes_after = tax.assess_taxes(
                tax_rows, assessed.value_for_duty, after_duty, product.get("province_code")
            )
            outcome = margin.apply_option(
                base, rec["saving"], customer_share, product.get("sell_price"), qty,
                tax_float_after=taxes_after.recoverable,
            )
            options.append({
                **{k: rec[k] for k in (
                    "lever", "from_hs", "to_hs", "from_treatment", "to_treatment",
                    "current_duty", "proposed_duty", "saving", "currency",
                    "citation_id", "confidence", "status", "graph_path", "provenance",
                )},
                "to_description": c.to_description,
                "agreement": c.agreement,
                "treatment_name": c.treatment_name,
                # Deterministic basis text only — the full LLM rationale is
                # generated on finalize/optimize, not per keystroke.
                "rationale": c.rationale_basis,
                "duty_breakdown_after": _breakdown_dict(bd["after"]),
                "taxes_after": _tax_dict(taxes_after),
                "non_recoverable_tax_after": taxes_after.non_recoverable,
                **outcome,
            })
        options.sort(key=lambda o: (o["company_benefit"], o["saving"]), reverse=True)
        return {
            "product": product,
            "jurisdiction": scenario["jurisdiction"],
            "currency": scenario["currency"],
            "scenario": block,
            "coverage": scenario["coverage"],
            "baseline": base,
            "options": options,
        }


# --------------------------------------------------------------------------- #
# Portfolio-wide options and batch impact (drives the graph explorer)
# --------------------------------------------------------------------------- #
def _option_key(lever: str, to_hs: str | None, to_treatment: str | None) -> str:
    return f"{lever}|{to_hs or ''}|{to_treatment or ''}"


async def portfolio_options(as_of: date | None = None,
                            jurisdiction: str | None = None) -> dict:
    """Every product's live options, flat, for the interactive graph.

    Returned once so the explorer can toggle nodes locally and only call back for
    the combined figure.
    """
    costing_date = as_of or date.today()
    async with connection() as conn:
        async with conn.cursor(row_factory=dict_row) as cur:
            sql = ("SELECT id FROM products WHERE current_hs_code IS NOT NULL"
                   + (" AND dest_iso = %(jur)s" if jurisdiction else "")
                   + " ORDER BY id")
            await cur.execute(sql, {"jur": jurisdiction})
            ids = [r["id"] for r in await cur.fetchall()]

    lines = []
    for pid in ids:
        result = await what_if(pid, {}, 0.5, None, costing_date)
        if not result or not result.get("baseline"):
            continue
        p, base = result["product"], result["baseline"]
        lines.append({
            "product_id": pid,
            "sku": p.get("sku"),
            "description": p.get("description"),
            "jurisdiction": p.get("dest_iso"),
            "origin_iso": p.get("origin_iso"),
            "department_id": p.get("department_id"),
            "currency": result["currency"],
            "hs_code": base["hs_code"],
            "treatment": base["treatment"],
            "duty": base["duty"],
            "margin": base.get("margin"),
            "tax_float": base.get("tax_float"),
            "options": [
                {
                    "key": _option_key(o["lever"], o["to_hs"], o["to_treatment"]),
                    "lever": o["lever"],
                    "to_hs": o["to_hs"],
                    "to_treatment": o["to_treatment"],
                    "to_description": o["to_description"],
                    "saving": o["saving"],
                    "proposed_duty": o["proposed_duty"],
                    "confidence": o["confidence"],
                    "status": o["status"],
                    "citation_id": o["citation_id"],
                }
                for o in result["options"]
            ],
        })
    return {"as_of": costing_date.isoformat(), "lines": lines}


async def batch_impact(selections: list[dict], customer_share: float,
                       as_of: date | None = None) -> dict:
    """Combined effect of taking a set of options across many products.

    Each selection is {product_id, lever, to_hs?, to_treatment?}. At most one
    option per product is honoured — overlapping levers on one line would
    double-count a saving that can only be taken once.
    """
    costing_date = as_of or date.today()
    by_product: dict[int, dict] = {}
    for s in selections or []:
        pid = int(s["product_id"])
        by_product.setdefault(pid, s)   # first selection per product wins

    lines, totals = [], {
        "duty_before": Decimal("0"), "duty_after": Decimal("0"),
        "saving": Decimal("0"), "customer_benefit": Decimal("0"),
        "company_benefit": Decimal("0"), "margin_before": Decimal("0"),
        "margin_after": Decimal("0"), "tax_float_before": Decimal("0"),
        "tax_float_after": Decimal("0"), "landed_before": Decimal("0"),
    }
    currencies: set[str] = set()

    for pid, sel in by_product.items():
        result = await what_if(pid, {}, customer_share, None, costing_date)
        if not result or not result.get("baseline"):
            continue
        base = result["baseline"]
        want = _option_key(sel["lever"], sel.get("to_hs"), sel.get("to_treatment"))
        chosen = next(
            (o for o in result["options"]
             if _option_key(o["lever"], o["to_hs"], o["to_treatment"]) == want),
            None,
        )
        if not chosen:
            continue
        currencies.add(result["currency"])
        lines.append({
            "product_id": pid,
            "sku": result["product"].get("sku"),
            "lever": chosen["lever"],
            "from_hs": chosen["from_hs"],
            "to_hs": chosen["to_hs"],
            "to_treatment": chosen["to_treatment"],
            "currency": result["currency"],
            "duty_before": base["duty"],
            "duty_after": chosen["proposed_duty"],
            "saving": chosen["saving"],
            "customer_benefit": chosen["customer_benefit"],
            "company_benefit": chosen["company_benefit"],
            "margin_before": base.get("margin"),
            "margin_after": chosen.get("margin_after"),
            "unit_price_after": chosen.get("unit_price_after"),
            "confidence": chosen["confidence"],
            "status": chosen["status"],
        })
        totals["duty_before"] += base["duty"]
        totals["duty_after"] += chosen["proposed_duty"]
        totals["saving"] += chosen["saving"]
        totals["customer_benefit"] += chosen["customer_benefit"]
        totals["company_benefit"] += chosen["company_benefit"]
        totals["landed_before"] += base["landed"]
        totals["tax_float_before"] += base.get("tax_float") or Decimal("0")
        totals["tax_float_after"] += chosen.get("tax_float_after") or Decimal("0")
        if base.get("margin") is not None:
            totals["margin_before"] += base["margin"]
            totals["margin_after"] += chosen.get("margin_after") or base["margin"]

    return {
        "as_of": costing_date.isoformat(),
        "customer_share": customer_share,
        # Mixed-currency selections are reported rather than silently summed.
        "currency": currencies.pop() if len(currencies) == 1 else None,
        "mixed_currency": len(currencies) > 1,
        "lines": lines,
        "totals": totals,
    }


# --------------------------------------------------------------------------- #
# Finalize
# --------------------------------------------------------------------------- #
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
                   lever: str, to_hs: str | None, to_treatment: str | None = None,
                   as_of: date | None = None) -> dict | None:
    """Re-derive the selected option server-side and lock it in."""
    result = await what_if(product_id, overrides, customer_share, None, as_of)
    if not result or not result.get("baseline"):
        return None
    chosen = next(
        (o for o in result["options"]
         if o["lever"] == lever
         and (to_hs is None or o["to_hs"] == to_hs)
         and (to_treatment is None or o["to_treatment"] == to_treatment)),
        None,
    )
    if not chosen:
        return None

    product, base = result["product"], result["baseline"]
    costing_date = date.fromisoformat(result["scenario"]["as_of"])

    # A reclassification or treatment claim changes what the product *is* going
    # forward, so those move onto the product row alongside the scenario
    # overrides. Programme levers describe a transaction, not the good.
    persist = dict(overrides or {})
    if chosen["lever"] == "hs_reclassification" and chosen["to_hs"]:
        persist["current_hs_code"] = chosen["to_hs"]
    if chosen["lever"] == "tariff_treatment_claim" and chosen["to_treatment"]:
        persist["treatment_code"] = chosen["to_treatment"]

    async with connection() as conn:
        await _persist_overrides(conn, product_id, {**product, **persist}, persist)
        async with conn.cursor(row_factory=dict_row) as cur:
            await cur.execute(
                "INSERT INTO finalized_plans "
                "(product_id, jurisdiction_iso, as_of, lever, from_hs, to_hs, "
                " from_treatment, to_treatment, scenario, current_duty, proposed_duty, "
                " saving, recoverable_tax_before, recoverable_tax_after, customer_share, "
                " customer_benefit, company_benefit, revenue, margin_before, margin_after, "
                " citation_id, confidence, graph_path, provenance, currency) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
                "%s,%s,%s) RETURNING *",
                (
                    product_id, product.get("dest_iso"), costing_date,
                    chosen["lever"], chosen["from_hs"], chosen["to_hs"],
                    chosen["from_treatment"], chosen["to_treatment"],
                    Json(result["scenario"]), chosen["current_duty"], chosen["proposed_duty"],
                    chosen["saving"], base.get("tax_float"), chosen.get("tax_float_after"),
                    max(0.0, min(1.0, customer_share)),
                    chosen["customer_benefit"], chosen["company_benefit"],
                    base.get("revenue"), base.get("margin"), chosen.get("margin_after"),
                    chosen["citation_id"], chosen["confidence"], Json(chosen["graph_path"]),
                    Json(chosen["provenance"]), chosen["currency"],
                ),
            )
            plan = await cur.fetchone()

    # Refresh recommendations against the finalized product state (supersedes
    # the old set; generates LLM rationales once, not per keystroke).
    recommendations = await optimize_product(product_id, costing_date)
    return {"plan": plan, "recommendations": recommendations}
