from decimal import Decimal

from app.rules import margin


def _base():
    # 500 monitors: sell 329, declared 220, freight 6.50, duty 13750
    return margin.line_margin(
        Decimal("329.00"), Decimal("220.00"), Decimal("6.50"), 500, Decimal("13750.00")
    )


def test_line_margin_math():
    m = _base()
    assert m["revenue"] == Decimal("164500.00")            # 329 * 500
    assert m["landed"] == Decimal("127000.00")             # (220+6.50)*500 + 13750
    assert m["margin"] == Decimal("37500.00")
    assert m["margin_pct"] == Decimal("0.2280")


def test_line_margin_without_sell_price():
    m = margin.line_margin(None, Decimal("220.00"), 0, 500, Decimal("13750.00"))
    assert m["revenue"] is None and m["margin"] is None
    assert m["landed"] == Decimal("123750.00")


def test_split_saving_sums_exactly():
    customer, company = margin.split_saving(Decimal("13750.00"), Decimal("0.333"))
    assert customer + company == Decimal("13750.00")
    assert customer == Decimal("4578.75")


def test_split_saving_clamps_share():
    customer, company = margin.split_saving(Decimal("100.00"), 1.7)
    assert customer == Decimal("100.00") and company == Decimal("0.00")


def test_apply_option_splits_between_parties():
    base = _base()
    out = margin.apply_option(base, Decimal("13750.00"), 0.5, Decimal("329.00"), 500)
    assert out["customer_benefit"] == Decimal("6875.00")
    assert out["company_benefit"] == Decimal("6875.00")
    # company keeps its half as margin uplift
    assert out["margin_after"] == Decimal("44375.00")
    # customer's half shows up as a per-unit price cut: 6875/500 = 13.75
    assert out["unit_price_after"] == Decimal("315.25")
    assert out["unit_price_delta"] == Decimal("-13.75")
    assert out["revenue_after"] == Decimal("157625.00")


def test_apply_option_full_pass_through_leaves_margin_flat():
    base = _base()
    out = margin.apply_option(base, Decimal("1000.00"), 1.0, Decimal("329.00"), 500)
    assert out["company_benefit"] == Decimal("0.00")
    assert out["margin_after"] == base["margin"]
