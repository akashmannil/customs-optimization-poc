"""The enumerable set of cost-saving levers (plan Section 8).

Keeping the set closed and named makes every suggestion auditable rather than
open-ended. `auto` marks levers this POC computes deterministically end-to-end;
the rest are surfaced as candidates that require a broker/manual workup (their
eligibility depends on transaction structure we don't fully model yet).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Lever:
    key: str
    label: str
    description: str
    auto: bool  # computed deterministically by this POC


_ALL = [
    Lever("hs_reclassification", "HS reclassification",
          "Move a product to a correct, lower-duty heading.", auto=True),
    Lever("fta_origin_qualification", "FTA / origin qualification",
          "Qualify for preferential rates under a trade agreement.", auto=True),
    Lever("tariff_engineering", "Tariff engineering",
          "Minor product changes that shift the applicable code.", auto=False),
    Lever("first_sale_valuation", "First-sale valuation",
          "Declare on an earlier sale price in a multi-tier transaction.", auto=False),
    Lever("de_minimis", "De minimis thresholds",
          "Structure shipments under duty-free value limits.", auto=False),
    Lever("duty_drawback", "Duty drawback",
          "Recover duties on goods later re-exported.", auto=False),
    Lever("bonded_ftz_deferral", "Bonded / FTZ deferral",
          "Defer or avoid duty via warehouse or foreign-trade zone.", auto=False),
    Lever("consolidation_splitting", "Consolidation / splitting",
          "Combine or divide shipments to optimize duty & fees.", auto=False),
]

LEVERS: dict[str, Lever] = {lever.key: lever for lever in _ALL}
