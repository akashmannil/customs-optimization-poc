from decimal import Decimal

from app.config import settings
from app.rules import Candidate, engine


def _product():
    return {"id": 1, "sku": "SHOE-1", "declared_value": Decimal("58.00"),
            "unit_count": 1200, "origin_iso": "MX"}


def test_strong_reclassification_is_auto_approved():
    c = Candidate(
        lever="hs_reclassification", from_hs="6403.99.90", to_hs="6403.99.60",
        current_rate=Decimal("0.10"), proposed_rate=Decimal("0.085"),
        similarity=0.9, graph_confirmed=True, has_ruling=True, citation_id="HQ H123456",
    )
    rec = engine.evaluate(_product(), c)
    assert rec["current_duty"] == Decimal("6960.00")
    assert rec["proposed_duty"] == Decimal("5916.00")
    assert rec["saving"] == Decimal("1044.00")
    assert rec["confidence"] >= settings.confidence_threshold
    assert rec["status"] == "auto_approved"


def test_fta_lever_reaches_zero_and_is_confirmed():
    c = Candidate(
        lever="fta_origin_qualification", from_hs="6403.99.90", to_hs="6403.99.90",
        current_rate=Decimal("0.10"), proposed_rate=Decimal("0.0"),
        similarity=1.0, graph_confirmed=True, agreement="USMCA",
    )
    rec = engine.evaluate(_product(), c)
    assert rec["saving"] == Decimal("6960.00")
    assert rec["status"] == "auto_approved"
    # FTA path: Product -> ORIGIN -> Country <- INCLUDES - Agreement -> COVERS -> HSCode
    rels = [step["rel"] for step in rec["graph_path"]]
    assert rels == ["ORIGIN", "INCLUDES", "COVERS"]


def test_semantic_only_candidate_routes_to_review():
    c = Candidate(
        lever="hs_reclassification", from_hs="6403.99.90", to_hs="9999.99.99",
        current_rate=Decimal("0.10"), proposed_rate=Decimal("0.02"),
        similarity=0.2, graph_confirmed=False, has_ruling=False,
    )
    rec = engine.evaluate(_product(), c)
    assert rec["saving"] > 0
    assert rec["confidence"] < settings.confidence_threshold
    assert rec["status"] == "needs_review"


def test_reclassification_graph_path_includes_ruling():
    c = Candidate(
        lever="hs_reclassification", from_hs="A", to_hs="B",
        current_rate=Decimal("0.10"), proposed_rate=Decimal("0.0"),
        similarity=0.8, graph_confirmed=True, has_ruling=True, citation_id="NY N301245",
    )
    rec = engine.evaluate(_product(), c)
    rels = [step["rel"] for step in rec["graph_path"]]
    assert rels == ["CLASSIFIED_AS", "ALT_CLASSIFICATION", "SUPPORTS"]
