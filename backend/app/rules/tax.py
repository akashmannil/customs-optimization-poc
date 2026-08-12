"""Import taxes and user fees — deterministic, Decimal only.

Duty is not the whole cost of clearing a line, and in Canada the difference
matters commercially:

  * **GST/HST** is assessed on the *duty-paid value* (value for duty + duty +
    surtax/SIMA). A GST registrant recovers it as an input tax credit, so it is
    a working-capital cost, not a margin cost. Reporting it inside landed cost
    would overstate the cost of goods and understate margin.
  * **Provincial sales tax** collected at the border generally is *not*
    recoverable, so it belongs in landed cost.
  * **US MPF/HMF** are user fees on the entered value, not recoverable, and the
    MPF is subject to a per-entry floor and cap.

`select_applicable` holds the one structural rule worth encoding: in an HST
province the harmonized rate replaces the federal GST rather than stacking on
it. Everything else is arithmetic.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

CENTS = Decimal("0.01")

# Taxes assessed on value for duty + duty, versus on the entered value alone.
BASIS_DUTY_PAID = "duty_paid_value"
BASIS_VALUE_FOR_DUTY = "value_for_duty"


def _money(x) -> Decimal:
    return Decimal(str(x))


def _cents(x: Decimal) -> Decimal:
    return x.quantize(CENTS, ROUND_HALF_UP)


@dataclass(frozen=True)
class TaxCharge:
    kind: str                 # gst | hst | pst | qst | mpf | hmf
    region_code: str
    region_name: str
    rate: Decimal
    amount: Decimal
    recoverable: bool
    basis: str
    rule_version: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class TaxAssessment:
    charges: tuple[TaxCharge, ...]
    total: Decimal
    recoverable: Decimal      # cash float — reclaimed as an input tax credit
    non_recoverable: Decimal  # a real cost, belongs in landed cost


def select_applicable(rows: list[dict], region_code: str | None) -> list[dict]:
    """Pick the tax rows that actually apply to a shipment released in `region_code`.

    Federal rows (`region_code = 'FED'`) apply everywhere *except* where a
    harmonized (HST) rate exists for the region — HST subsumes the federal GST
    rather than stacking on it.
    """
    federal = [r for r in rows if r["region_code"] == "FED"]
    # A caller may pass 'FED' itself (US fees have no sub-region); don't count
    # those rows twice.
    regional = [
        r for r in rows
        if r["region_code"] == (region_code or "") and r["region_code"] != "FED"
    ]
    has_hst = any(r["kind"] == "hst" for r in regional)
    if has_hst:
        # Harmonized province: the HST row replaces the federal GST row. Any
        # non-GST federal fee (US MPF/HMF style) still applies.
        federal = [r for r in federal if r["kind"] != "gst"]
    return federal + regional


def assess_taxes(
    rows: list[dict],
    value_for_duty,
    duty,
    region_code: str | None = None,
    preselected: bool = False,
) -> TaxAssessment:
    """Compute every applicable tax/fee on a line.

    `rows` are `tax_rates` records in force on the costing date. Pass
    `preselected=True` if `select_applicable` has already been run.
    """
    applicable = rows if preselected else select_applicable(rows, region_code)
    vfd = _money(value_for_duty)
    duty_paid = vfd + _money(duty)

    charges: list[TaxCharge] = []
    for r in applicable:
        rate = _money(r["rate"])
        if not rate:
            continue
        base = duty_paid if r.get("basis", BASIS_DUTY_PAID) == BASIS_DUTY_PAID else vfd
        amount = _cents(base * rate)
        # Per-entry floors and caps (the US merchandise processing fee).
        if r.get("min_amount") is not None:
            amount = max(amount, _money(r["min_amount"]))
        if r.get("max_amount") is not None:
            amount = min(amount, _money(r["max_amount"]))
        charges.append(TaxCharge(
            kind=r["kind"],
            region_code=r["region_code"],
            region_name=r.get("region_name") or r["region_code"],
            rate=rate,
            amount=amount,
            recoverable=bool(r.get("recoverable")),
            basis=r.get("basis", BASIS_DUTY_PAID),
            rule_version=r.get("rule_version"),
            note=r.get("notes"),
        ))

    total = _cents(sum((c.amount for c in charges), start=Decimal("0")))
    recoverable = _cents(sum((c.amount for c in charges if c.recoverable), start=Decimal("0")))
    return TaxAssessment(
        charges=tuple(charges),
        total=total,
        recoverable=recoverable,
        non_recoverable=_cents(total - recoverable),
    )
