"""Deterministic duty arithmetic. Decimal only — reproducible to the cent, no
floating-point drift, and no LLM involvement.

A customs line is assessed in two layers, which the schema keeps separate
because they behave differently:

  1. **The tariff-schedule rate** for the claimed treatment column (MFN, GPT,
     UST, CPTPT, ...). A preferential treatment *replaces* this rate.
         schedule_duty = value*qty*ad_valorem + qty*specific_per_unit

  2. **Additional measures** that stack on top — Canadian surtax orders and SIMA
     anti-dumping / countervailing duties, US Section 301 and safeguard actions.
     Claiming a preference does not remove these (`survives_preference`), which
     is exactly why reclassifying a good *outside* a measure's coverage is often
     worth more than the base-rate difference.
         measures_duty = sum(value*qty*m.ad_valorem + qty*m.specific)

  total_duty = schedule_duty + measures_duty

`line_duty` remains available for the simple pre-folded case (a single effective
ad-valorem rate); `assess_duty` is the full breakdown that carries the per-measure
detail the UI needs for provenance.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

CENTS = Decimal("0.01")


def _money(x) -> Decimal:
    return Decimal(str(x))


def _cents(x: Decimal) -> Decimal:
    return x.quantize(CENTS, ROUND_HALF_UP)


def line_value(declared_value, quantity) -> Decimal:
    """Total value for duty on a line: per-unit value * quantity."""
    return _cents(_money(declared_value) * Decimal(int(quantity)))


def line_duty(declared_value, quantity, ad_valorem_rate, specific_per_unit=0) -> Decimal:
    """Full line duty for one rate structure: ad-valorem + per-unit specific."""
    qty = Decimal(int(quantity))
    total = (
        _money(declared_value) * qty * _money(ad_valorem_rate)
        + qty * _money(specific_per_unit)
    )
    return _cents(total)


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


# --------------------------------------------------------------------------- #
# Full assessment (schedule rate + stacked measures)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class MeasureCharge:
    """One additional-duty measure applied to a line, with its own amount so the
    UI can show what each instrument costs rather than one opaque total."""

    kind: str                 # surtax | sima_ad | sima_cvd | section_301 | safeguard
    name: str
    authority_ref: str | None
    ad_valorem: Decimal
    specific_rate: Decimal
    amount: Decimal
    survives_preference: bool = True
    remission_available: bool = False
    remission_ref: str | None = None
    rule_version: str | None = None
    effective_from: str | None = None
    source_url: str | None = None


@dataclass(frozen=True)
class DutyBreakdown:
    value_for_duty: Decimal
    treatment_code: str
    ad_valorem: Decimal
    specific_rate: Decimal
    schedule_duty: Decimal
    measures_duty: Decimal
    total_duty: Decimal
    charges: tuple[MeasureCharge, ...] = field(default=())

    @property
    def effective_rate(self) -> Decimal:
        """Total duty as a fraction of the value for duty — display only."""
        if not self.value_for_duty:
            return Decimal("0")
        return (self.total_duty / self.value_for_duty).quantize(Decimal("0.0001"))


def measure_charge(measure: dict, declared_value, quantity) -> MeasureCharge:
    """Cost one matched `trade_measures` row against a line."""
    amount = line_duty(
        declared_value, quantity,
        measure.get("ad_valorem") or 0,
        measure.get("specific_rate") or 0,
    )
    return MeasureCharge(
        kind=measure.get("kind") or "surtax",
        name=measure.get("name") or "",
        authority_ref=measure.get("authority_ref"),
        ad_valorem=_money(measure.get("ad_valorem") or 0),
        specific_rate=_money(measure.get("specific_rate") or 0),
        amount=amount,
        survives_preference=bool(measure.get("survives_preference", True)),
        remission_available=bool(measure.get("remission_available", False)),
        remission_ref=measure.get("remission_ref"),
        rule_version=measure.get("rule_version"),
        effective_from=str(measure["effective_from"]) if measure.get("effective_from") else None,
        source_url=measure.get("source_url"),
    )


def assess_duty(
    declared_value,
    quantity,
    treatment_code: str,
    ad_valorem,
    specific_per_unit=0,
    measures: list[dict] | None = None,
    exclude_measures: set[str] | None = None,
) -> DutyBreakdown:
    """Assess a full line: schedule rate for the claimed treatment, plus every
    additional measure that covers it.

    `exclude_measures` names measures (by authority_ref, falling back to name)
    that a lever removes — remission granted, or the good moving outside the
    instrument's coverage.
    """
    excluded = exclude_measures or set()
    schedule = line_duty(declared_value, quantity, ad_valorem, specific_per_unit)
    charges: list[MeasureCharge] = []
    for m in measures or []:
        key = m.get("authority_ref") or m.get("name")
        if key in excluded:
            continue
        charges.append(measure_charge(m, declared_value, quantity))
    measures_duty = _cents(sum((c.amount for c in charges), start=Decimal("0")))
    return DutyBreakdown(
        value_for_duty=line_value(declared_value, quantity),
        treatment_code=treatment_code,
        ad_valorem=_money(ad_valorem),
        specific_rate=_money(specific_per_unit),
        schedule_duty=schedule,
        measures_duty=measures_duty,
        total_duty=_cents(schedule + measures_duty),
        charges=tuple(charges),
    )


def deferral_benefit(amount, annual_rate, days: int) -> Decimal:
    """Financing value of deferring `amount` for `days` at `annual_rate`.

    A bonded warehouse or FTZ does not reduce duty — it postpones it. The honest
    benefit is the carrying cost of the money, not the duty itself.
    """
    return _cents(_money(amount) * _money(annual_rate) * Decimal(int(days)) / Decimal(365))
