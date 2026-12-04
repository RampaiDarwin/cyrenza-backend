from cyrenza.cre.jurisdictions import resolve_jurisdiction_pack


def test_south_africa_pack_is_explicit_and_conservative() -> None:
    pack = resolve_jurisdiction_pack("za")
    assert pack.pack_id == "za-cre-conservative"
    assert pack.version == "1.0.0"
    assert pack.currency == "ZAR"
    assert "sqm" in pack.preferred_area_units
    assert any("VAT" in item for item in pack.required_confirmations)


def test_unknown_jurisdiction_imports_no_foreign_defaults() -> None:
    pack = resolve_jurisdiction_pack("US")
    assert pack.pack_id == "global-conservative"
    assert pack.country_code is None
    assert pack.currency is None
    assert pack.preferred_area_units == ()
