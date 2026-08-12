"""Deterministic landed-cost and profit-margin arithmetic. Decimal only.

Definitions (per line = per product * quantity):
  landed   = (declared_value + freight_per_unit) * qty + duty
  revenue  = sell_price * qty
  margin   = revenue - landed

A duty saving S can be split between the two parties via `customer_share` c:
  customer_benefit = S * c        -> delivered as a price reduction
  company_benefit  = S * (1 - c)  -> retained as margin uplift
  margin_after     = margin_before + company_benefit
  unit_price_after = sell_price - customer_benefit / qty

The LLM never touches any of these numbers.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

CENTS = Decimal("0.01")
SHARE_STEP = Decimal("0.001")


def _money(x) -> Decimal:
    return Decimal(str(x))


def _cents(x: Decimal) -> Decimal:
    return x.quantize(CENTS, ROUND_HALF_UP)


def landed_cost(declared_value, freight_per_unit, quantity, duty: Decimal) -> Decimal:
    qty = Decimal(int(quantity))
    return _cents((_money(declared_value) + _money(freight_per_unit)) * qty + _money(duty))


def line_margin(sell_price, declared_value, freight_per_unit, quantity, duty: Decimal) -> dict:
    """Revenue / landed / margin / margin% for one line. sell_price may be None
    (margin fields come back None — duty math still stands on its own)."""
    qty = Decimal(int(quantity))
    landed = landed_cost(declared_value, freight_per_unit, quantity, duty)
    if sell_price is None:
        return {"revenue": None, "landed": landed, "margin": None, "margin_pct": None}
    revenue = _cents(_money(sell_price) * qty)
    margin = _cents(revenue - landed)
    margin_pct = (margin / revenue).quantize(Decimal("0.0001")) if revenue else None
    return {"revenue": revenue, "landed": landed, "margin": margin, "margin_pct": margin_pct}


def split_saving(saving: Decimal, customer_share) -> tuple[Decimal, Decimal]:
    """Split a duty saving into (customer_benefit, company_benefit). The share is
    clamped to [0, 1]; the two parts always sum exactly to the saving."""
    share = max(Decimal("0"), min(Decimal("1"), _money(customer_share)))
    customer = _cents(_money(saving) * share)
    company = _cents(_money(saving) - customer)
    return customer, company


def apply_option(base: dict, saving: Decimal, customer_share, sell_price, quantity) -> dict:
    """Margin outcome of taking an option that saves `saving`, splitting it
    between the customer (price cut) and the company (margin uplift)."""
    customer_benefit, company_benefit = split_saving(saving, customer_share)
    qty = Decimal(int(quantity))
    out = {
        "customer_benefit": customer_benefit,
        "company_benefit": company_benefit,
        "unit_price_delta": _cents(-customer_benefit / qty) if qty else Decimal("0"),
    }
    if base.get("margin") is not None and sell_price is not None:
        out["margin_after"] = _cents(base["margin"] + company_benefit)
        revenue_after = _cents(base["revenue"] - customer_benefit)
        out["revenue_after"] = revenue_after
        out["unit_price_after"] = _cents(_money(sell_price) - customer_benefit / qty)
        out["margin_pct_after"] = (
            (out["margin_after"] / revenue_after).quantize(Decimal("0.0001"))
            if revenue_after
            else None
        )
    else:
        out.update({"margin_after": None, "revenue_after": None,
                    "unit_price_after": None, "margin_pct_after": None})
    return out
