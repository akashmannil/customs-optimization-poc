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
    assert out["dest_iso"] == "US"  # schema default applied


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
