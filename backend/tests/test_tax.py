from decimal import Decimal

from app.rules import tax


def _row(region, kind, rate, recoverable=False, basis="duty_paid_value", **extra):
    return {"region_code": region, "region_name": region, "kind": kind,
            "rate": Decimal(str(rate)), "recoverable": recoverable, "basis": basis,
            "rule_version": "CRA-GST-HST-2025-01-01", **extra}


CA_ROWS = [
    _row("FED", "gst", "0.05", recoverable=True),
    _row("ON", "hst", "0.13", recoverable=True),
    _row("BC", "pst", "0.07", recoverable=False),
    _row("AB", "pst", "0.00", recoverable=False),
]


def test_hst_province_replaces_the_federal_gst():
    picked = tax.select_applicable(CA_ROWS, "ON")
    assert [r["kind"] for r in picked] == ["hst"]


def test_pst_province_stacks_on_the_federal_gst():
    picked = tax.select_applicable(CA_ROWS, "BC")
    assert [r["kind"] for r in picked] == ["gst", "pst"]


def test_province_without_provincial_tax_gets_gst_only():
    picked = tax.select_applicable(CA_ROWS, "AB")
    assert [r["kind"] for r in picked] == ["gst", "pst"]
    # ...and the zero-rate row contributes nothing.
    a = tax.assess_taxes(CA_ROWS, Decimal("1000.00"), Decimal("100.00"), "AB")
    assert a.total == Decimal("55.00")


def test_gst_is_assessed_on_the_duty_paid_value():
    # (1000 value for duty + 100 duty) * 13% HST = 143.00
    a = tax.assess_taxes(CA_ROWS, Decimal("1000.00"), Decimal("100.00"), "ON")
    assert a.total == Decimal("143.00")


def test_recoverable_tax_is_split_out_of_landed_cost():
    # BC: 5% GST recoverable + 7% PST not recoverable, both on 1,100.
    a = tax.assess_taxes(CA_ROWS, Decimal("1000.00"), Decimal("100.00"), "BC")
    assert a.total == Decimal("132.00")
    assert a.recoverable == Decimal("55.00")
    assert a.non_recoverable == Decimal("77.00")


def test_duty_saving_reduces_the_gst_float():
    before = tax.assess_taxes(CA_ROWS, Decimal("1000.00"), Decimal("100.00"), "ON")
    after = tax.assess_taxes(CA_ROWS, Decimal("1000.00"), Decimal("0.00"), "ON")
    assert before.recoverable - after.recoverable == Decimal("13.00")


def test_us_merchandise_processing_fee_respects_its_floor_and_cap():
    rows = [_row("FED", "mpf", "0.003464", basis="value_for_duty",
                 min_amount=Decimal("32.71"), max_amount=Decimal("634.62"))]
    tiny = tax.assess_taxes(rows, Decimal("500.00"), Decimal("0"), "FED")
    assert tiny.total == Decimal("32.71")        # floor
    huge = tax.assess_taxes(rows, Decimal("1000000.00"), Decimal("0"), "FED")
    assert huge.total == Decimal("634.62")       # cap
    mid = tax.assess_taxes(rows, Decimal("100000.00"), Decimal("0"), "FED")
    assert mid.total == Decimal("346.40")


def test_fees_on_value_for_duty_ignore_the_duty():
    rows = [_row("FED", "hmf", "0.00125", basis="value_for_duty")]
    a = tax.assess_taxes(rows, Decimal("10000.00"), Decimal("5000.00"), "FED")
    assert a.total == Decimal("12.50")
