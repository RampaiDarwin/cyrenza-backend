"""Unit tests for the Wave 6.8 + 6.9 jurisdiction-resolution layer.

Covers the public contract:
  * Resolver returns the right profile for each (region, preferences)
    combination.
  * Legal-basis labels match the canonical framework citations.
  * Default fallback preserves existing US-tenant behaviour.

Does not exercise the data_export / data_purge integration — those
have their own integration tests (real_db). This suite is fast +
offline.
"""

from __future__ import annotations

from cyrenza.security.jurisdiction_retention import (
    DEFAULT_JURISDICTION,
    JURISDICTION_PROFILES,
    legal_basis_for,
    resolve_jurisdiction,
    supported_jurisdictions,
)


# ---------------------------------------------------------------------------
# Profile registry
# ---------------------------------------------------------------------------


def test_supported_jurisdictions_covers_anchor_markets():
    """Wave 7-9 anchor markets must all be in the registry."""
    profiles = supported_jurisdictions()
    # Wave 7 (UK) + Wave 8 (EU bloc + DE/FR/ES/IT/NL/IE) + Wave 9
    # APAC (SG, AU, HK, JP, CN) + default (US) all need profiles.
    # South Africa (founder home market) + Brazil + India + Canada +
    # Switzerland round it out.
    expected = {
        "EU", "UK", "DE", "FR", "ES", "IT", "NL", "IE",
        "BR", "IN", "CN", "ZA", "AU", "CA", "US", "SG", "CH",
        "HK", "JP",
    }
    missing = expected - set(profiles)
    assert not missing, f"missing jurisdiction profiles: {missing}"


def test_every_profile_has_required_metadata():
    """Every profile must declare framework + erasure + portability
    article citations + supervisory authority. These power audit logs."""
    for code, profile in JURISDICTION_PROFILES.items():
        assert profile.framework_name, f"{code}: framework_name empty"
        assert profile.framework_full_name, f"{code}: framework_full_name empty"
        assert profile.erasure_article, f"{code}: erasure_article empty"
        assert profile.portability_article, f"{code}: portability_article empty"
        assert profile.supervisory_authority, f"{code}: supervisory_authority empty"
        assert profile.response_days > 0, f"{code}: response_days must be positive"


def test_gdpr_profile_uses_canonical_citations():
    profile = JURISDICTION_PROFILES["EU"]
    assert "Article 17" in profile.erasure_article
    assert "Article 20" in profile.portability_article
    assert profile.framework_name == "GDPR"


def test_lgpd_profile_uses_brazilian_citations():
    profile = JURISDICTION_PROFILES["BR"]
    assert "Article 18 LGPD" in profile.erasure_article
    assert profile.response_days == 15  # LGPD has shorter timeline than GDPR


def test_pipl_profile_uses_chinese_citations():
    profile = JURISDICTION_PROFILES["CN"]
    assert "Article 47" in profile.erasure_article
    assert "Article 45" in profile.portability_article


def test_ccpa_profile_uses_california_citations():
    profile = JURISDICTION_PROFILES["US"]
    assert "1798.105" in profile.erasure_article
    assert profile.response_days == 45  # CCPA's 45-day window


# ---------------------------------------------------------------------------
# Resolver — preferred_jurisdictions wins over data_residency_zone
# ---------------------------------------------------------------------------


def test_resolver_uses_preferred_jurisdictions_first():
    """When a tenant explicitly names UK, that wins even if their
    region is us-east-1 (allows UK firms hosted in US to declare
    UK GDPR applies)."""
    profile = resolve_jurisdiction(
        data_residency_zone="us-east-1",
        preferred_jurisdictions=["UK:England"],
    )
    assert profile.jurisdiction == "UK"
    assert profile.framework_name == "UK GDPR + DPA 2018"


def test_resolver_falls_back_to_region_when_no_preference():
    """eu-west-1 → EU (GDPR) when preferences are empty."""
    profile = resolve_jurisdiction(
        data_residency_zone="eu-west-1",
        preferred_jurisdictions=[],
    )
    assert profile.jurisdiction == "EU"
    assert profile.framework_name == "GDPR"


def test_resolver_apac_regions_route_correctly():
    profile_sg = resolve_jurisdiction(
        data_residency_zone="ap-southeast-1",
        preferred_jurisdictions=None,
    )
    assert profile_sg.jurisdiction == "SG"

    profile_au = resolve_jurisdiction(
        data_residency_zone="ap-southeast-2",
        preferred_jurisdictions=None,
    )
    assert profile_au.jurisdiction == "AU"


def test_resolver_default_for_unknown_combination():
    """Unknown region + no preferences → US default. Preserves the
    historical Cyrenza behaviour for tenants pre-Wave-6."""
    profile = resolve_jurisdiction(
        data_residency_zone=None,
        preferred_jurisdictions=None,
    )
    assert profile.jurisdiction == DEFAULT_JURISDICTION


def test_resolver_unknown_preferred_jurisdiction_falls_through():
    """An unknown tag in preferred_jurisdictions skips to region
    resolution rather than blowing up."""
    profile = resolve_jurisdiction(
        data_residency_zone="eu-west-1",
        preferred_jurisdictions=["MARS:olympus"],   # not a real code
    )
    # Falls through to EU via region.
    assert profile.jurisdiction == "EU"


def test_resolver_handles_compound_jurisdiction_tag():
    """A tag like "EU:DE" parses on the colon. Phase 8 Extension
    Wave 8 — when a country-level profile exists (DE), the resolver
    PREFERS that over the bloc-level (EU) so a German tenant
    routes to the DE-specific reviewer content rather than the
    EU baseline."""
    profile = resolve_jurisdiction(
        data_residency_zone="us-east-1",
        preferred_jurisdictions=["EU:DE"],
    )
    # Wave 8 upgrade: country-level (DE) wins over bloc-level (EU)
    # when the country profile exists.
    assert profile.jurisdiction == "DE"
    assert profile.framework_name == "GDPR + BDSG"


def test_resolver_compound_falls_back_to_bloc_when_country_unknown():
    """A compound tag for a country we don't yet ship (e.g. EU:LU
    Luxembourg) falls back to the bloc-level (EU) profile rather
    than failing — graceful degradation."""
    profile = resolve_jurisdiction(
        data_residency_zone="us-east-1",
        preferred_jurisdictions=["EU:LU"],   # Luxembourg not yet shipped
    )
    assert profile.jurisdiction == "EU"


def test_resolver_eu_country_profiles_route_correctly():
    """Wave 8 — DE/FR/ES/IT/NL/IE direct tags resolve to country
    profiles."""
    for tag, expected_framework in [
        ("DE", "GDPR + BDSG"),
        ("FR", "GDPR + LIL"),
        ("ES", "GDPR + LOPDGDD"),
        ("IT", "GDPR + Codice Privacy"),
        ("NL", "GDPR + UAVG"),
        ("IE", "GDPR + DPA 2018 (Ireland)"),
    ]:
        profile = resolve_jurisdiction(
            data_residency_zone=None,
            preferred_jurisdictions=[tag],
        )
        assert profile.jurisdiction == tag
        assert profile.framework_name == expected_framework


def test_resolver_apac_country_profiles_route_correctly():
    """Wave 9 — APAC direct tags resolve to per-market profiles."""
    for tag, expected_framework in [
        ("SG", "PDPA"),
        ("AU", "Privacy Act 1988 (APPs)"),
        ("HK", "PDPO"),
        ("JP", "APPI"),
        ("CN", "PIPL"),
    ]:
        profile = resolve_jurisdiction(
            data_residency_zone=None,
            preferred_jurisdictions=[tag],
        )
        assert profile.jurisdiction == tag
        assert profile.framework_name == expected_framework


def test_resolver_hong_kong_region_routes_to_pdpo():
    """Wave 9 — Hong Kong region (ap-east-1) resolves to HK PDPO,
    not mainland CN PIPL (the prior Wave 6 fallback)."""
    profile = resolve_jurisdiction(
        data_residency_zone="ap-east-1",
        preferred_jurisdictions=None,
    )
    assert profile.jurisdiction == "HK"
    assert profile.framework_name == "PDPO"


def test_resolver_japan_region_routes_to_appi():
    """Wave 9 — Tokyo + Osaka regions resolve to JP APPI (was AU
    fallback before Wave 9)."""
    for region in ["ap-northeast-1", "ap-northeast-3"]:
        profile = resolve_jurisdiction(
            data_residency_zone=region,
            preferred_jurisdictions=None,
        )
        assert profile.jurisdiction == "JP"
        assert profile.framework_name == "APPI"


def test_resolver_hk_tenant_can_override_to_cn():
    """A multinational with HK office serving mainland China can
    override the default by setting preferred_jurisdictions=['CN']."""
    profile = resolve_jurisdiction(
        data_residency_zone="ap-east-1",
        preferred_jurisdictions=["CN"],
    )
    assert profile.jurisdiction == "CN"
    assert profile.framework_name == "PIPL"


def test_pdpo_profile_uses_hong_kong_citations():
    profile = JURISDICTION_PROFILES["HK"]
    assert "PDPO" in profile.framework_name
    assert "Cap. 486" in profile.framework_full_name
    assert "PDPO" in profile.erasure_article or "Principle 2" in profile.erasure_article
    assert profile.response_days == 40  # PDPO DAR window


def test_appi_profile_uses_japanese_citations():
    profile = JURISDICTION_PROFILES["JP"]
    assert profile.framework_name == "APPI"
    assert "Article 30" in profile.erasure_article
    assert "Article 28" in profile.portability_article
    assert "PPC" in profile.supervisory_authority


def test_resolver_south_africa_region_routes_to_popia():
    profile = resolve_jurisdiction(
        data_residency_zone="af-south-1",
        preferred_jurisdictions=None,
    )
    assert profile.jurisdiction == "ZA"
    assert profile.framework_name == "POPIA"


def test_resolver_brazil_region_routes_to_lgpd():
    profile = resolve_jurisdiction(
        data_residency_zone="sa-east-1",
        preferred_jurisdictions=None,
    )
    assert profile.jurisdiction == "BR"
    assert profile.framework_name == "LGPD"


# ---------------------------------------------------------------------------
# legal_basis_for — citation lookup
# ---------------------------------------------------------------------------


def test_legal_basis_for_erasure_returns_erasure_citation():
    eu = JURISDICTION_PROFILES["EU"]
    assert legal_basis_for("erasure", eu) == eu.erasure_article


def test_legal_basis_for_portability_returns_portability_citation():
    br = JURISDICTION_PROFILES["BR"]
    assert legal_basis_for("portability", br) == br.portability_article


def test_legal_basis_for_unknown_action_returns_framework_full_name():
    cn = JURISDICTION_PROFILES["CN"]
    assert legal_basis_for("rectification", cn) == cn.framework_full_name
