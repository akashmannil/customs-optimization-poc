"""Deterministic landed-cost and profit-margin arithmetic. Decimal only.

Definitions (per line = per unit * quantity):
  landed   = (declared_value + freight_per_unit) * qty + duty + non_recoverable_tax
  revenue  = sell_price * qty
  margin   = revenue - landed

Recoverable tax (Canadian GST/HST for a registrant) is deliberately **not** in
landed cost — it is reclaimed as an input tax credit, so putting it there would
overstate cost of goods and understate margin. It is reported separately as
`tax_float`: real money out the door between release and recovery, which is a
working-capital number a broker's client cares about even though it never
touches margin.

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


def landed_cost(declared_value, freight_per_unit, quantity, duty: Decimal,
                non_recoverable_tax=0) -> Decimal:
    qty = Decimal(int(quantity))
    return _cents(
        (_money(declared_value) + _money(freight_per_unit)) * qty
        + _money(duty)
        + _money(non_recoverable_tax)
    )


def line_margin(sell_price, declared_value, freight_per_unit, quantity, duty: Decimal,
                non_recoverable_tax=0, recoverable_tax=0) -> dict:
    """Revenue / landed / margin / margin% for one line. sell_price may be None
    (margin fields come back None — duty math still stands on its own)."""
    qty = Decimal(int(quantity))
    landed = landed_cost(declared_value, freight_per_unit, quantity, duty,
                         non_recoverable_tax)
    out = {
        "landed": landed,
        "non_recoverable_tax": _cents(_money(non_recoverable_tax)),
        # Cash paid at release and later reclaimed as an input tax credit.
        "tax_float": _cents(_money(recoverable_tax)),
    }
    if sell_price is None:
        return {**out, "revenue": None, "margin": None, "margin_pct": None}
    revenue = _cents(_money(sell_price) * qty)
    margin = _cents(revenue - landed)
    margin_pct = (margin / revenue).quantize(Decimal("0.0001")) if revenue else None
    return {**out, "revenue": revenue, "margin": margin, "margin_pct": margin_pct}


def split_saving(saving: Decimal, customer_share) -> tuple[Decimal, Decimal]:
    """Split a duty saving into (customer_benefit, company_benefit). The share is
    clamped to [0, 1]; the two parts always sum exactly to the saving."""
    share = max(Decimal("0"), min(Decimal("1"), _money(customer_share)))
    customer = _cents(_money(saving) * share)
    company = _cents(_money(saving) - customer)
    return customer, company


def apply_option(base: dict, saving: Decimal, customer_share, sell_price, quantity,
                 tax_float_after=None) -> dict:
    """Margin outcome of taking an option that saves `saving`, splitting it
    between the customer (price cut) and the company (margin uplift)."""
    customer_benefit, company_benefit = split_saving(saving, customer_share)
    qty = Decimal(int(quantity))
    out = {
        "customer_benefit": customer_benefit,
        "company_benefit": company_benefit,
        "unit_price_delta": _cents(-customer_benefit / qty) if qty else Decimal("0"),
    }
    if tax_float_after is not None:
        out["tax_float_after"] = _cents(_money(tax_float_after))
        if base.get("tax_float") is not None:
            out["tax_float_delta"] = _cents(_money(tax_float_after) - base["tax_float"])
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
