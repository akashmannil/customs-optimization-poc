"""The rule-update layer's trust boundary: shape, unit conversion, grounding.

These are the checks that stand between a model reading a bulletin and a number
that ends up on an accounting document.
"""
from decimal import Decimal

import pytest

from app.rules_admin import schemas


# --------------------------------------------------------------------------- #
# Rate parsing — the "25% stored as 2500%" class of bug
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("written,expected", [
    ("7.5%", Decimal("0.075")),
    ("25 per cent", "25 per cent"),      # not a bare percentage form — left alone
    ("0.075", Decimal("0.075")),
    (7.5, Decimal("0.075")),             # a bare number > 1 can only be a percentage
    (0.075, Decimal("0.075")),
    ("100%", Decimal("1")),
    (None, None),
])
def test_rate_forms_land_on_a_fraction(written, expected):
    assert schemas._as_fraction(written) == expected


def test_percentage_is_converted_once_through_the_schema():
    clean, errors = schemas.validate_payload("tariff_rate", {
        "jurisdiction_iso": "CA", "hs_code": "3926.90.99.90", "treatment_code": "MFN",
        "ad_valorem": "4.5%", "effective_from": "2027-01-01",
    })
    assert errors == []
    assert Decimal(clean["ad_valorem"]) == Decimal("0.045")


def test_an_out_of_range_rate_is_rejected():
    _, errors = schemas.validate_payload("tariff_rate", {
        "jurisdiction_iso": "CA", "hs_code": "X", "treatment_code": "MFN",
        "ad_valorem": "0.9", "effective_from": "2027-01-01", "specific_rate": "-1",
    })
    assert any("specific_rate" in e for e in errors)


def test_unknown_fields_are_an_error_not_a_silent_no_op():
    _, errors = schemas.validate_payload("tariff_rate", {
        "jurisdiction_iso": "CA", "hs_code": "X", "treatment_code": "MFN",
        "ad_valorem": "0.05", "surtax_rate": "0.25",
    })
    assert any("surtax_rate" in e for e in errors)


def test_unknown_target_is_rejected():
    clean, errors = schemas.validate_payload("duty_amount", {"value": 1})
    assert clean is None and "Unknown rule target" in errors[0]


# --------------------------------------------------------------------------- #
# Grounding — a model cannot invent a figure the instrument does not contain
# --------------------------------------------------------------------------- #
def test_a_rate_present_in_the_excerpt_is_grounded():
    report = schemas.ground_payload(
        {"ad_valorem": Decimal("0.045")},
        "Effective 2027-01-01, the Most-Favoured-Nation rate for tariff item "
        "3926.90.99.90 is reduced to 4.5%.",
    )
    assert report["grounded"] is True
    assert report["ungrounded_fields"] == []


def test_a_rate_absent_from_the_excerpt_is_flagged():
    report = schemas.ground_payload(
        {"ad_valorem": Decimal("0.25")},
        "Effective 2027-01-01, the Most-Favoured-Nation rate for tariff item "
        "3926.90.99.90 is reduced to 4.5%.",
    )
    assert report["grounded"] is False
    assert "ad_valorem" in report["ungrounded_fields"]


def test_a_proposal_with_no_numeric_fields_is_neither_grounded_nor_flagged():
    """A beneficiary withdrawal carries no rate. Reporting that as ungrounded
    would read as a failure it hasn't committed."""
    report = schemas.ground_payload(
        {"treatment_code": "GPT", "country_iso": "VN"},
        "Vietnam is withdrawn from the list of beneficiaries of the GPT.",
    )
    assert report["grounded"] is None
    assert report["no_numeric_fields"] is True


def test_grounding_is_skipped_without_an_excerpt():
    report = schemas.ground_payload({"ad_valorem": Decimal("0.045")}, None)
    assert report["checked"] is False


# --------------------------------------------------------------------------- #
# Confidence — structural evidence only
# --------------------------------------------------------------------------- #
def test_a_fully_evidenced_change_scores_high():
    score = schemas.change_confidence({
        "schema_ok": True, "references_ok": True, "has_effective_date": True,
        "has_authority_ref": True, "grounding": {"checked": True, "grounded": True},
    })
    assert score >= 0.9


def test_an_ungrounded_figure_is_penalised_below_a_missing_check():
    ungrounded = schemas.change_confidence({
        "schema_ok": True, "references_ok": True, "has_effective_date": True,
        "has_authority_ref": True,
        "grounding": {"checked": True, "grounded": False,
                      "ungrounded_fields": ["ad_valorem"]},
    })
    unchecked = schemas.change_confidence({
        "schema_ok": True, "references_ok": True, "has_effective_date": True,
        "has_authority_ref": True, "grounding": {"checked": False},
    })
    assert ungrounded < unchecked


def test_a_change_that_fails_its_schema_scores_at_the_floor():
    assert schemas.change_confidence({
        "schema_ok": False, "references_ok": False, "has_effective_date": False,
        "has_authority_ref": False, "grounding": {"checked": False},
    }) == pytest.approx(0.20)


def test_every_target_has_a_table_mapping():
    """A payload schema without a table mapping would validate and then fail at
    activation — the worst place to discover it."""
    assert set(schemas.PAYLOADS) == set(schemas.TABLES)
