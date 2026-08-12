from app.pipeline.extract import heuristic_fields, validated_fields


def test_validated_fields_drops_uncoercible_llm_values():
    fields = {
        "description": "leather shoes",
        "declared_value": "approx $58",   # junk from a model — must be dropped
        "unit_count": "1200",             # coercible string — must be kept
        "origin_iso": "MX",
    }
    out = validated_fields(fields)
    assert "declared_value" not in out
    assert out["unit_count"] == 1200
    assert out["description"] == "leather shoes"
    assert out["origin_iso"] == "MX"


def test_validated_fields_passthrough_when_clean():
    out = validated_fields({"description": "plates", "declared_value": 18.0})
    assert out["declared_value"] == 18.0
    assert out["unit_count"] == 1               # schema default applied


def test_extraction_does_not_invent_a_destination():
    """Which country's tariff applies decides every rate that follows, so it is
    not something extraction may guess. When the document is silent the field
    stays absent and the pipeline supplies the configured default."""
    out = validated_fields({"description": "plates", "declared_value": 18.0})
    assert "dest_iso" not in out


def test_heuristic_extraction_finds_core_fields():
    text = (
        "Description: 27-inch computer monitor\n"
        "SKU: MON-27\nDeclared value: $220.00\nQuantity: 500\n"
        "Country of Origin: China\nCurrent HS code: 8528.72.64\nNet weight: 5.5 kg\n"
    )
    f = heuristic_fields(text)
    assert f["sku"] == "MON-27"
    assert f["declared_value"] == 220.0
    assert f["unit_count"] == 500
    assert f["hs_code_guess"] == "8528.72.64"
    assert f["weight_kg"] == 5.5


def test_heuristic_extraction_reads_ten_digit_tariff_items():
    """Canadian tariff items and HTSUS lines are 10 digits; the 8- and 6-digit
    forms still turn up on commercial documents."""
    for written, expected in [
        ("Tariff item: 8528.52.00.00", "8528.52.00.00"),
        ("HS code 6403.99.90", "6403.99.90"),
        ("Classification 3924.10", "3924.10"),
    ]:
        assert heuristic_fields(f"Widget\n{written}\n")["hs_code_guess"] == expected


def test_heuristic_extraction_reads_destination_and_province():
    text = (
        "Commercial Invoice\n"
        "Country of Origin: Vietnam\n"
        "Country of destination: Canada\n"
        "Deliver to: Ontario\n"
    )
    f = heuristic_fields(text)
    assert f["origin_iso"] == "VN"
    assert f["dest_iso"] == "CA"
    assert f["province_code"] == "ON"       # decides which GST/HST rows apply
