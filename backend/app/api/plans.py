"""Finalized plans: list + exportable report (XLSX)."""
from __future__ import annotations

import io
import json
from datetime import datetime

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from psycopg.rows import dict_row

from ..db import connection

router = APIRouter(prefix="/api/plans", tags=["plans"])

_PLAN_SQL = (
    "SELECT fp.*, p.sku, p.description AS product_description, p.materials, "
    "p.origin_iso, p.dest_iso, p.province_code, p.unit_count, p.declared_value, "
    "p.sell_price, p.freight_per_unit, d.name AS department, "
    "j.name AS jurisdiction_name, j.authority, j.tariff_name, "
    "r.citation, r.ruling_text, r.source_url AS ruling_url "
    "FROM finalized_plans fp "
    "JOIN products p ON fp.product_id = p.id "
    "LEFT JOIN departments d ON p.department_id = d.id "
    "LEFT JOIN jurisdictions j ON j.iso = fp.jurisdiction_iso "
    "LEFT JOIN customs_rulings r ON fp.citation_id = r.id "
)


@router.get("")
async def list_plans():
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_PLAN_SQL + "ORDER BY fp.created_at DESC")
        return await cur.fetchall()


async def _get_plan(plan_id: int) -> dict:
    async with connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(_PLAN_SQL + "WHERE fp.id = %s", (plan_id,))
        plan = await cur.fetchone()
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found.")
    return plan


_HEAD = Font(bold=True, size=13)
_SECTION = Font(bold=True, color="FFFFFF")
_SECTION_FILL = PatternFill("solid", fgColor="4F46E5")
_LABEL = Font(bold=True)


def _xlsx(plan: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Optimization Plan"
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 64

    def row(label: str, value, label_font=None):
        ws.append([label, "" if value is None else value])
        if label_font:
            ws.cell(ws.max_row, 1).font = label_font
        ws.cell(ws.max_row, 2).alignment = Alignment(wrap_text=True, vertical="top")

    def section(title: str):
        ws.append([])
        ws.append([title])
        cell = ws.cell(ws.max_row, 1)
        cell.font = _SECTION
        cell.fill = _SECTION_FILL
        ws.merge_cells(start_row=ws.max_row, start_column=1, end_row=ws.max_row, end_column=2)

    ws.append(["Customs Optimization Plan"])
    ws.cell(1, 1).font = _HEAD
    row("Generated", datetime.now().isoformat(timespec="seconds"))
    row("Plan ID", plan["id"])
    row("Rules in force as of", str(plan["as_of"]), _LABEL)
    row("Jurisdiction", f"{plan.get('jurisdiction_name') or plan['jurisdiction_iso']} "
                        f"({plan.get('authority') or '—'} · {plan.get('tariff_name') or '—'})")

    section("Product")
    row("SKU", plan["sku"], _LABEL)
    row("Description", plan["product_description"])
    row("Materials", plan["materials"])
    row("Department", plan["department"])
    row("Route", f"{plan['origin_iso']} → {plan['dest_iso']}"
                 + (f" ({plan['province_code']})" if plan.get("province_code") else ""))
    row("Units", plan["unit_count"])
    row("Declared value / unit", float(plan["declared_value"]))
    if plan["sell_price"] is not None:
        row("Sell price / unit", float(plan["sell_price"]))
    row("Freight / unit", float(plan["freight_per_unit"]))

    section("Scenario (finalized constraints)")
    scenario = plan["scenario"] or {}
    overrides = scenario.get("overrides") or {}
    if overrides:
        for k, v in overrides.items():
            row(k, v)
    else:
        row("Overrides", "none — as ingested")
    for k, v in (scenario.get("assertions") or {}).items():
        row(f"Asserted: {k}", v)
    row("Customer share of saving", f"{float(plan['customer_share']) * 100:.0f}%")

    section("Lever & duty math (deterministic)")
    row("Lever", plan["lever"], _LABEL)
    row("Classification", f"{plan['from_hs']} → {plan['to_hs']}")
    row("Tariff treatment", f"{plan['from_treatment']} → {plan['to_treatment']}")
    row(f"Current duty ({plan['currency']})", float(plan["current_duty"]))
    row(f"Proposed duty ({plan['currency']})", float(plan["proposed_duty"]))
    row(f"Saving ({plan['currency']})", float(plan["saving"]))
    row("Confidence (structural)",
        float(plan["confidence"]) if plan["confidence"] is not None else None)

    section("Recoverable tax (working capital, not margin)")
    row("GST/HST float before", float(plan["recoverable_tax_before"])
        if plan["recoverable_tax_before"] is not None else None)
    row("GST/HST float after", float(plan["recoverable_tax_after"])
        if plan["recoverable_tax_after"] is not None else None)
    row("Note", "Recoverable tax is paid at release and reclaimed as an input tax "
                "credit. It is excluded from landed cost and margin, and shown here "
                "only as the working capital the change frees up.")

    section("Benefit split")
    row("Customer benefit (price reduction)", float(plan["customer_benefit"]))
    row("Company benefit (margin uplift)", float(plan["company_benefit"]))
    if plan["revenue"] is not None:
        row("Revenue", float(plan["revenue"]))
        row("Margin before", float(plan["margin_before"]))
        row("Margin after", float(plan["margin_after"]))

    section("Sources & rule versions")
    for item in plan["provenance"] or []:
        label = item.get("label") or item.get("kind")
        parts = [p for p in (item.get("reference"), item.get("detail")) if p]
        version = item.get("rule_version")
        if version:
            parts.append(f"[rule version {version}"
                         + (f", in force from {item['effective_from']}]"
                            if item.get("effective_from") else "]"))
        row(label, " — ".join(str(p) for p in parts))

    section("Audit trail")
    row("Citation", plan["citation"])
    if plan["ruling_text"]:
        row("Ruling text", plan["ruling_text"])
    if plan.get("ruling_url"):
        row("Ruling source", plan["ruling_url"])
    for i, step in enumerate(plan["graph_path"] or [], 1):
        row(f"Graph path {i}", f"({step['from']}) —{step['rel']}→ ({step['to']})")

    section("Disclaimer")
    row("Note", "Tariff items, rates, treatments, surtax and SIMA measures, taxes "
                "and rulings in this system are illustrative demo data — not real "
                "CBSA or CBP data. Review by a licensed customs broker is required "
                "before filing.")

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@router.get("/{plan_id}/export")
async def export_plan(plan_id: int):
    plan = await _get_plan(plan_id)
    data = _xlsx(plan)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition":
                 f'attachment; filename="customs_plan_{plan_id}_{plan["sku"] or "product"}.xlsx"'},
    )


@router.get("/{plan_id}/export.json")
async def export_plan_json(plan_id: int):
    plan = await _get_plan(plan_id)
    return Response(
        content=json.dumps(plan, default=str, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="customs_plan_{plan_id}.json"'},
    )
