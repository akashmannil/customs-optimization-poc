"""The offline instrument parser in the mock provider.

Kept honest by tests because it is the default path: with LLM_PROVIDER=mock the
whole rule-update flow runs with no model, and these cases are what a real
notice actually looks like — hard-wrapped at 80 columns, with the effective date
and the rate it applies to on different physical lines.
"""
import asyncio

from app.llm.mock import MockLLM


def propose(text: str, **context):
    return asyncio.run(MockLLM().propose_rules(text, {"jurisdiction": "CA", **context}))


def one(text: str, target: str) -> dict:
    matches = [p for p in propose(text) if p["target"] == target]
    assert matches, f"no {target} proposal from: {text[:80]!r}"
    return matches[0]


def test_a_wrapped_sentence_keeps_its_effective_date_with_its_rate():
    """The failure this guards: splitting on newlines separates 'effective
    2027-01-01' from the rate two lines down, producing undated proposals."""
    text = (
        "1.1 Effective 2027-01-01, the Most-Favoured-Nation rate of customs duty for\n"
        "tariff item 3926.90.99.90 is reduced to 4.5%.\n"
    )
    p = one(text, "tariff_rate")
    assert p["payload"]["hs_code"] == "3926.90.99.90"
    assert p["payload"]["ad_valorem"] == "4.5%"
    assert p["payload"]["effective_from"] == "2027-01-01"
    assert p["payload"]["treatment_code"] == "MFN"


def test_a_preferential_column_is_read_from_its_name():
    text = ("Effective 2027-01-01, the General Preferential Tariff rate for tariff "
            "item 6109.10.00.00 is reduced to 15.0%.")
    p = one(text, "tariff_rate")
    assert p["payload"]["treatment_code"] == "GPT"


def test_a_surtax_order_becomes_a_measure_not_a_schedule_rate():
    """The distinction the whole model rests on: a surtax stacks on the schedule
    rate, it does not replace it."""
    text = ("Pursuant to SOR/2026-ILLUS-01, a surtax of 12.5% is imposed on goods of "
            "China of heading 8504.40, effective 2026-11-01. A remission framework "
            "is available for goods contracted before the coming-into-force date.")
    proposals = propose(text)
    assert [p["target"] for p in proposals] == ["trade_measure"]
    payload = proposals[0]["payload"]
    assert payload["kind"] == "surtax"
    assert payload["origin_iso"] == "CN"
    assert payload["hs_prefix"] == "8504.40"
    assert payload["ad_valorem"] == "12.5%"
    assert payload["authority_ref"] == "SOR/2026-ILLUS-01"
    assert payload["survives_preference"] is True
    assert payload["remission_available"] is True


def test_a_sima_finding_is_distinguished_from_a_surtax():
    text = ("Following the finding of the Canadian International Trade Tribunal in "
            "CITT NQ-2026-ILL, anti-dumping duty of 32% is applied to goods of China "
            "of heading 7601.10, effective 2026-09-15.")
    p = one(text, "trade_measure")
    assert p["payload"]["kind"] == "sima_ad"
    assert p["payload"]["hs_prefix"] == "7601.10"


def test_countervailing_is_not_mistaken_for_anti_dumping():
    text = ("Countervailing duty of 12% is applied to goods of China of heading "
            "7208.51, effective 2026-09-15.")
    assert one(text, "trade_measure")["payload"]["kind"] == "sima_cvd"


def test_a_chapter_wide_measure_keeps_its_two_digit_prefix():
    text = ("Pursuant to SOR/2026-ILLUS-02, a surtax of 20% is imposed on goods of "
            "Vietnam of chapter 94, effective 2027-02-01.")
    assert one(text, "trade_measure")["payload"]["hs_prefix"] == "94"


def test_a_beneficiary_withdrawal_closes_eligibility():
    text = ("Effective 2027-01-01, Vietnam is withdrawn from the list of beneficiaries "
            "of the General Preferential Tariff and no longer entitled to that "
            "treatment.")
    p = one(text, "treatment_eligibility")
    assert p["operation"] == "close"
    assert p["payload"] == {
        "jurisdiction_iso": "CA", "treatment_code": "GPT", "country_iso": "VN",
        "effective_from": "2027-01-01",
    }


def test_a_harmonized_tax_change_is_scoped_to_its_province():
    text = ("Effective 2027-04-01, the harmonized sales tax rate applicable to goods "
            "released in Nova Scotia is 13%.")
    p = one(text, "tax_rate")
    assert p["payload"]["kind"] == "hst"
    assert p["payload"]["region_code"] == "NS"
    assert p["payload"]["recoverable"] is True


def test_every_proposal_quotes_the_sentence_it_came_from():
    """Without an excerpt the grounding check cannot run, so a proposal without
    one would score as unverifiable."""
    text = ("Effective 2027-01-01, the Most-Favoured-Nation rate for tariff item "
            "3926.90.99.90 is reduced to 4.5%. Pursuant to SOR/2026-ILLUS-02, a "
            "surtax of 20% is imposed on goods of Vietnam of chapter 94, effective "
            "2027-02-01.")
    proposals = propose(text)
    assert len(proposals) == 2
    for p in proposals:
        assert p["source_excerpt"]
        rate = p["payload"].get("ad_valorem", "").rstrip("%")
        assert rate in p["source_excerpt"]


def test_prose_without_a_rate_produces_nothing():
    text = ("This notice is issued for information purposes only and does not amend "
            "the Customs Tariff. Importers should consult a licensed customs broker.")
    assert propose(text) == []


def test_an_unknown_item_is_flagged_rather_than_dropped():
    """A rate for an item the schedule has never heard of is still worth showing
    a reviewer — it usually means the item needs adding first, not that the
    proposal is wrong."""
    text = ("Effective 2027-01-01, the Most-Favoured-Nation rate for tariff item "
            "9999.99.99.99 is set at 3%.")
    proposals = propose(text, known_items=["3926.90.99.90", "6109.10.00.00"])
    p = next(x for x in proposals if x["target"] == "tariff_rate")
    assert "not yet in the schedule" in p["rationale"]


def test_a_measure_that_yields_to_a_preference_is_marked_as_such():
    text = ("A surtax of 10% is imposed on goods of China of heading 8504.40, "
            "effective 2026-11-01. This surtax does not survive a claim for a "
            "preferential tariff treatment.")
    assert one(text, "trade_measure")["payload"]["survives_preference"] is False


def test_the_same_rule_is_not_proposed_twice():
    text = ("Effective 2027-01-01, the MFN rate for tariff item 3926.90.99.90 is "
            "reduced to 4.5%. For clarity, the MFN rate for tariff item "
            "3926.90.99.90 is 4.5% as of that date.")
    assert len(propose(text)) == 1
