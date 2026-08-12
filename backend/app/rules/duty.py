"""Deterministic duty arithmetic. Decimal only — reproducible to the cent, no
floating-point drift, and no LLM involvement.

Rates are modeled as two components per line:
  - an ad-valorem rate (fraction of declared value), into which the caller folds
    any trade-remedy surcharges (e.g. Section 301-style additions), and
  - an optional specific rate (currency per unit) for compound tariff lines.

duty = value * qty * ad_valorem  +  qty * specific_per_unit
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

CENTS = Decimal("0.01")


def _money(x) -> Decimal:
    return Decimal(str(x))


def line_value(declared_value, quantity) -> Decimal:
    """Total dutiable value for a line: per-unit value * quantity."""
    return (_money(declared_value) * Decimal(int(quantity))).quantize(CENTS, ROUND_HALF_UP)


def line_duty(declared_value, quantity, ad_valorem_rate, specific_per_unit=0) -> Decimal:
    """Full line duty: ad-valorem component + per-unit specific component."""
    qty = Decimal(int(quantity))
    total = (
        _money(declared_value) * qty * _money(ad_valorem_rate)
        + qty * _money(specific_per_unit)
    )
    return total.quantize(CENTS, ROUND_HALF_UP)


def ad_valorem_duty(declared_value, quantity, rate) -> Decimal:
    """Ad-valorem-only duty (no specific component)."""
    return line_duty(declared_value, quantity, rate)


def saving(
    declared_value,
    quantity,
    current_rate,
    proposed_rate,
    current_specific=0,
    proposed_specific=0,
) -> Decimal:
    """Duty saved by moving between rate structures (>= 0 expected)."""
    return line_duty(declared_value, quantity, current_rate, current_specific) - line_duty(
        declared_value, quantity, proposed_rate, proposed_specific
    )
