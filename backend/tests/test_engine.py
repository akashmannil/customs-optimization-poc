from decimal import Decimal

from app.config import settings
from app.rules import Candidate, RateSpec, engine


def _product(dest="CA"):
    return {"id": 1, "sku": "SHOE-1", "declared_value": Decimal("78.00"),
            "unit_count": 1200, "origin_iso": "MX", "dest_iso": dest}


def _measure(name, prefix_rate, ref="SOR/2024-X", survives=True, remission=False):
    return {"kind": "surtax", "name": name, "authority_ref": ref,
            "ad_valorem": Decimal(str(prefix_rate)), "specific_rate": Decimal("0"),
            "survives_preference": survives, "remission_available": remission,
            "rule_version": "CBSA-SURTAX-2024-10-01", "effective_from": "2024-10-01"}


def test_strong_reclassification_is_auto_approved():
    c = Candidate(
        lever="hs_reclassification",
        from_hs="6403.99.90.00", to_hs="6403.99.30.00",
        current=RateSpec("MFN", Decimal("0.18")),
        proposed=RateSpec("MFN", Decimal("0.175")),
        similarity=0.9, graph_confirmed=True, has_ruling=True,
        citation_id="CA-CITT-AP-2022-014",
    )
    rec = engine.evaluate(_product(), c)
    # 78.00 * 1200 = 93,600 value for duty
    assert rec["current_duty"] == Decimal("16848.00")
    assert rec["proposed_duty"] == Decimal("16380.00")
    assert rec["saving"] == Decimal("468.00")
    assert rec["confidence"] >= settings.confidence_threshold
    assert rec["status"] == "auto_approved"


def test_treatment_claim_reaches_zero_and_is_confirmed():
    c = Candidate(
        lever="tariff_treatment_claim",
        from_hs="6403.99.90.00", to_hs="6403.99.90.00",
        current=RateSpec("MFN", Decimal("0.18")),
        proposed=RateSpec("MXT", Decimal("0.0")),
        similarity=1.0, graph_confirmed=True, eligibility_confirmed=True,
        agreement="CUSMA", requires_origin_proof=True,
    )
    rec = engine.evaluate(_product(), c)
    assert rec["saving"] == Decimal("16848.00")
    assert rec["to_treatment"] == "MXT"
    assert rec["status"] == "auto_approved"
    rels = [step["rel"] for step in rec["graph_path"]]
    assert rels == ["ORIGIN", "INCLUDES", "COVERS", "RATE_FOR"]


def test_semantic_only_candidate_routes_to_review():
    c = Candidate(
        lever="hs_reclassification", from_hs="6403.99.90.00", to_hs="9999.99.99.99",
        current=RateSpec("MFN", Decimal("0.18")),
        proposed=RateSpec("MFN", Decimal("0.02")),
        similarity=0.2, graph_confirmed=False, has_ruling=False,
    )
    rec = engine.evaluate(_product(), c)
    assert rec["saving"] > 0
    assert rec["confidence"] < settings.confidence_threshold
    assert rec["status"] == "needs_review"


def test_reclassification_graph_path_includes_ruling():
    c = Candidate(
        lever="hs_reclassification", from_hs="A", to_hs="B",
        current=RateSpec("MFN", Decimal("0.10")),
        proposed=RateSpec("MFN", Decimal("0.0")),
        similarity=0.8, graph_confirmed=True, has_ruling=True,
        citation_id="CA-AR-2024-0117",
    )
    rec = engine.evaluate(_product(), c)
    rels = [step["rel"] for step in rec["graph_path"]]
    assert rels == ["CLASSIFIED_AS", "ALT_CLASSIFICATION", "SUPPORTS"]


def test_escaping_a_surtax_dominates_the_base_rate_difference():
    """The commercial point of the Canadian model: a 5% -> 0% base-rate move is
    worth far less than the 75% surtax the same move escapes."""
    surtax = _measure("Surtax Order — TV apparatus", "0.75", "SOR/2024-TV")
    c = Candidate(
        lever="hs_reclassification",
        from_hs="8528.72.00.00", to_hs="8528.52.00.00",
        current=RateSpec("MFN", Decimal("0.05"), measures=[surtax]),
        proposed=RateSpec("MFN", Decimal("0.00"), measures=[]),
        similarity=0.9, graph_confirmed=True, has_ruling=True,
    )
    rec = engine.evaluate({"id": 2, "declared_value": Decimal("100.00"),
                           "unit_count": 100, "dest_iso": "CA"}, c)
    # 10,000 value: 500 base + 7,500 surtax = 8,000 before; 0 after.
    assert rec["current_duty"] == Decimal("8000.00")
    assert rec["proposed_duty"] == Decimal("0.00")
    assert rec["saving"] == Decimal("8000.00")
    removed = [p for p in rec["provenance"] if p.get("removed")]
    assert len(removed) == 1
    assert "removed by this option" in removed[0]["detail"]


def test_preference_claim_does_not_remove_a_surviving_measure():
    """A preferential treatment replaces the schedule rate but not a surtax."""
    surtax = _measure("Surtax Order — steel", "0.25", "SOR/2024-STEEL")
    c = Candidate(
        lever="tariff_treatment_claim",
        from_hs="7208.51.00.10", to_hs="7208.51.00.10",
        current=RateSpec("MFN", Decimal("0.05"), measures=[surtax]),
        proposed=RateSpec("CPTPT", Decimal("0.00"), measures=[surtax]),
        eligibility_confirmed=True, graph_confirmed=True, similarity=1.0,
    )
    rec = engine.evaluate({"id": 3, "declared_value": Decimal("1000.00"),
                           "unit_count": 10, "dest_iso": "CA"}, c)
    # 10,000 value: (500 + 2500) -> (0 + 2500). Only the base rate goes.
    assert rec["current_duty"] == Decimal("3000.00")
    assert rec["proposed_duty"] == Decimal("2500.00")
    assert rec["saving"] == Decimal("500.00")


def test_program_levers_never_auto_approve():
    """Relief programs are deterministic arithmetic but discretionary eligibility,
    so they are gated to human review regardless of structural confidence."""
    c = Candidate(
        lever="duty_relief_program",
        from_hs="7208.51.00.10", to_hs="7208.51.00.10",
        current=RateSpec("MFN", Decimal("0.05")),
        proposed=None, direct_saving=Decimal("400.00"),
    )
    rec = engine.evaluate({"id": 4, "declared_value": Decimal("1000.00"),
                           "unit_count": 10, "dest_iso": "CA"}, c)
    assert rec["saving"] == Decimal("400.00")
    assert rec["proposed_duty"] == Decimal("100.00")   # 500 duty - 400 relieved
    assert rec["confidence"] >= settings.confidence_threshold
    assert rec["status"] == "needs_review"


def test_provenance_names_both_rate_rows():
    c = Candidate(
        lever="hs_reclassification", from_hs="A", to_hs="B",
        current=RateSpec("MFN", Decimal("0.10")),
        proposed=RateSpec("MFN", Decimal("0.02")),
        graph_confirmed=True, similarity=0.7,
    )
    rec = engine.evaluate(_product(), c)
    rate_sources = [p for p in rec["provenance"] if p["kind"] == "tariff_rate"]
    assert [s["label"] for s in rate_sources] == ["Current rate", "Proposed rate"]
    assert "10.00% ad valorem" in rate_sources[0]["detail"]
