from decimal import Decimal

from app.rules import duty


def test_ad_valorem_duty_is_exact_decimal():
    # 220.00 value * 500 units * 5% = 5500.00
    assert duty.ad_valorem_duty(Decimal("220.00"), 500, Decimal("0.05")) == Decimal("5500.00")


def test_ad_valorem_duty_accepts_floats_without_drift():
    assert duty.ad_valorem_duty(58.0, 1200, 0.10) == Decimal("6960.00")


def test_saving_is_difference_of_duties():
    # 10% -> 0% on 58.00 * 1200 pairs.
    assert duty.saving(Decimal("58.00"), 1200, Decimal("0.10"), Decimal("0.0")) == Decimal(
        "6960.00"
    )


def test_saving_partial_rate_reduction():
    # 5.3% -> 3.4% on 18.00 * 3000 units = 18*3000*(0.053-0.034) = 1026.00
    result = duty.saving(Decimal("18.00"), 3000, Decimal("0.053"), Decimal("0.034"))
    assert result == Decimal("1026.00")


def test_rounding_to_cents_half_up():
    # 10.005 * 1 * 1.0 -> 10.01 (round half up at the cent)
    assert duty.ad_valorem_duty(Decimal("10.005"), 1, Decimal("1.0")) == Decimal("10.01")


def test_compound_rate_adds_specific_component():
    # 7.5% of 58*1200 + $0.90/pair * 1200 = 5220 + 1080 = 6300
    assert duty.line_duty(Decimal("58.00"), 1200, Decimal("0.075"), Decimal("0.90")) == Decimal(
        "6300.00"
    )


def test_surcharge_folded_into_ad_valorem():
    # Base 5.3% + Section-301-style 25% surcharge = 30.3% on 18*3000
    assert duty.line_duty(Decimal("18.00"), 3000, Decimal("0.053") + Decimal("0.25")) == Decimal(
        "16362.00"
    )


def test_saving_across_rate_structures():
    # From 10% ad-valorem to 7.5% + $0.90/unit on 58*1200:
    # 6960 - (5220 + 1080) = 660
    result = duty.saving(
        Decimal("58.00"), 1200,
        Decimal("0.10"), Decimal("0.075"),
        current_specific=0, proposed_specific=Decimal("0.90"),
    )
    assert result == Decimal("660.00")
