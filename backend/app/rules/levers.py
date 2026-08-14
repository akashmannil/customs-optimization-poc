"""The enumerable set of cost-saving levers.

Keeping the set closed and named makes every suggestion auditable rather than
open-ended. Three flags carry the honesty of each entry:

  `auto`            this POC computes the figure deterministically end to end.
  `jurisdictions`   where the lever legally exists. First-sale valuation is a US
                    concept — Canada values on the last sale to a purchaser in
                    Canada — and the Duties Relief Program is Canadian. Offering
                    a lever in the wrong jurisdiction would be worse than not
                    offering it at all.
  `always_review`   the arithmetic is deterministic but eligibility depends on
                    licences, applications or audited controls, so the result can
                    never auto-approve no matter how high the structural
                    confidence is.
"""
from __future__ import annotations

from dataclasses import dataclass

ALL_JURISDICTIONS = ("CA", "US")


@dataclass(frozen=True)
class Lever:
    key: str
    label: str
    description: str
    auto: bool                      # computed deterministically by this POC
    category: str                   # classification | origin | measures | programs | structure
    jurisdictions: tuple[str, ...] = ALL_JURISDICTIONS
    always_review: bool = False
    requires: tuple[str, ...] = ()  # scenario inputs the lever needs to be real

    def available_in(self, jurisdiction: str | None) -> bool:
        return jurisdiction is None or jurisdiction in self.jurisdictions


_ALL = [
    # --- classification ---------------------------------------------------
    Lever("hs_reclassification", "Reclassification",
          "Move a good to a correct, lower-duty tariff item — which can also take "
          "it outside a surtax or SIMA finding that names the current item.",
          auto=True, category="classification"),
    Lever("tariff_engineering", "Tariff engineering",
          "Minor, genuine product or packaging changes that shift the applicable "
          "tariff item before importation.",
          auto=False, category="classification"),

    # --- origin / treatment -----------------------------------------------
    Lever("tariff_treatment_claim", "Tariff treatment claim",
          "Claim a preferential treatment column the origin already qualifies for "
          "(CUSMA, CPTPP, CETA, CUKTCA, GPT, LDCT ...) instead of paying MFN.",
          auto=True, category="origin"),
    Lever("origin_shift", "Origin / sourcing shift",
          "Source the same good from a country with a better treatment column or "
          "outside a surtax order. Modeled by changing origin in the workbench.",
          auto=False, category="origin"),

    # --- additional measures ----------------------------------------------
    Lever("surtax_remission", "Surtax remission",
          "Apply for remission of a surtax order where a remission framework "
          "exists for the goods.",
          auto=True, category="measures", jurisdictions=("CA",), always_review=True),
    Lever("sima_normal_value", "SIMA normal value on file",
          "Obtain exporter-specific normal values so anti-dumping duty is assessed "
          "on the difference rather than at the residual all-others rate.",
          auto=False, category="measures", jurisdictions=("CA",), always_review=True),

    # --- duty relief / deferral programs -----------------------------------
    Lever("duty_relief_program", "Duties Relief Program",
          "Import duty- and surtax-free under a s.89 licence where the goods will "
          "be re-exported in the same condition or after processing.",
          auto=True, category="programs", jurisdictions=("CA",), always_review=True,
          requires=("reexport_share",)),
    Lever("duty_drawback", "Duty drawback",
          "Recover duties already paid on goods subsequently exported or destroyed.",
          auto=True, category="programs", always_review=True,
          requires=("reexport_share",)),
    Lever("bonded_warehouse_deferral", "Bonded warehouse / FTZ deferral",
          "Defer duty and tax until release for domestic consumption. The benefit "
          "is the financing cost of the deferred amount, not the duty.",
          auto=True, category="programs", always_review=True,
          requires=("deferral_days",)),

    # --- valuation & structure --------------------------------------------
    Lever("first_sale_valuation", "First-sale valuation",
          "Declare an earlier sale in a multi-tier transaction as the transaction "
          "value. Not available for imports into Canada.",
          auto=False, category="structure", jurisdictions=("US",), always_review=True),
    Lever("value_for_duty_deductions", "Value-for-duty deductions",
          "Deduct transport and associated costs incurred after the place of direct "
          "shipment, plus post-importation charges, from the value for duty.",
          auto=False, category="structure", jurisdictions=("CA",), always_review=True),
    Lever("de_minimis", "De minimis / courier thresholds",
          "Structure low-value shipments under the applicable duty and tax "
          "thresholds for courier releases.",
          auto=False, category="structure"),
    Lever("consolidation_splitting", "Consolidation / splitting",
          "Combine or divide shipments to optimise duty, fees and release costs.",
          auto=False, category="structure"),
    Lever("gst_cashflow", "GST/HST cash-flow timing",
          "Reduce the working capital tied up between paying GST/HST at release and "
          "recovering it as an input tax credit.",
          auto=False, category="structure", jurisdictions=("CA",), always_review=True),
]

LEVERS: dict[str, Lever] = {lever.key: lever for lever in _ALL}

# Levers this POC computes end to end — the default set the workbench enables.
AUTO_LEVERS: tuple[str, ...] = tuple(k for k, v in LEVERS.items() if v.auto)


def levers_for(jurisdiction: str | None) -> list[Lever]:
    return [l for l in LEVERS.values() if l.available_in(jurisdiction)]


def always_review(lever_key: str) -> bool:
    lever = LEVERS.get(lever_key)
    return bool(lever and lever.always_review)
