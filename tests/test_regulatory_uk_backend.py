"""Unit tests for the Wave 7.1 UK regulatory web-search backend.

Two registration tests + URL-parser unit tests + composite merge
behaviour. Live HTTP calls to legislation.gov.uk are NOT exercised
here; that's covered by an integration smoke (skipped in default
suite). Mocked responses verify the parsing + merge logic.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.tools._backends import (
    BACKEND_REGISTRY,
    register_default_backends,
    resolve_default_backend,
)
from cyrenza.tools._backends.regulatory_uk_legislation import (
    _parse_legislation_url,
    _search_legislation_gov_uk,
)
from cyrenza.tools._backends.regulatory_uk_regulators import (
    _classify_uk_regulator,
)

# Quarantine marker for the UNWIRED surface only. The regulatory_uk
# source modules (legislation parser, regulator classifier, Atom-feed
# search) are real and their tests below run; what was never wired is
# (a) the composite's registration — register_default_backends() does
# not import regulatory_uk, so the intent never lands in
# BACKEND_REGISTRY — and (b) jurisdiction-aware routing —
# resolve_default_backend() has no `jurisdiction` kwarg. Wiring it is
# ~15 lines but is a frozen product commitment: the registry's
# stability contract pins every registered intent into the agent-facing
# search_backend enum forever, and test_web_search_backends.py asserts
# the enum is exactly {general, regulatory}.
_UNWIRED = pytest.mark.skip(
    reason=(
        "regulatory_uk backend unwired — deferred (CRE refocus, SA-first "
        "GTM; UK intent would freeze into the agent-facing search_backend "
        "enum); tracked in cy-cleanup-backlog"
    )
)

# ---------------------------------------------------------------------------
# Registration contract
# ---------------------------------------------------------------------------


@_UNWIRED
def test_regulatory_uk_intent_registers():
    """Wave 7.1 requires the regulatory_uk intent to load at startup
    so agent YAMLs declaring search_backend=regulatory_uk work."""
    register_default_backends()
    intents = BACKEND_REGISTRY.intents()
    assert "regulatory_uk" in intents


def test_regulatory_intent_still_present():
    """Regression: adding regulatory_uk must not displace the US
    regulatory backend."""
    register_default_backends()
    intents = BACKEND_REGISTRY.intents()
    assert "regulatory" in intents
    assert "general" in intents


@_UNWIRED
def test_regulatory_uk_backend_metadata():
    register_default_backends()
    backend = BACKEND_REGISTRY.get("regulatory_uk")
    assert backend is not None
    assert "legislation.gov.uk" in backend.description
    assert "FCA" in backend.description
    # No required config — UK backend is always available.
    assert backend.requires_config == ()


# ---------------------------------------------------------------------------
# resolve_default_backend — jurisdiction-aware routing
# ---------------------------------------------------------------------------


@_UNWIRED
def test_uk_legal_routes_to_regulatory_uk():
    register_default_backends()
    assert resolve_default_backend("legal", jurisdiction="UK") == "regulatory_uk"


@_UNWIRED
def test_uk_finance_routes_to_regulatory_uk():
    register_default_backends()
    assert resolve_default_backend("finance", jurisdiction="UK") == "regulatory_uk"


def test_us_legal_keeps_regulatory_default():
    """Backwards-compat — pre-Wave-7.1 callers (no jurisdiction) get
    the historical US default."""
    register_default_backends()
    assert resolve_default_backend("legal") == "regulatory"


@_UNWIRED
def test_unknown_jurisdiction_falls_through_to_industry_default():
    register_default_backends()
    # ZA / South Africa not yet routed to a specialist backend
    assert resolve_default_backend("legal", jurisdiction="ZA") == "regulatory"


@_UNWIRED
def test_uk_non_legal_stays_on_industry_default():
    """UK insurance / consulting / etc. still default to general
    until those verticals get UK-specific backends in later waves."""
    register_default_backends()
    assert resolve_default_backend("insurance", jurisdiction="UK") == "general"
    assert resolve_default_backend("marketing", jurisdiction="UK") == "general"


# ---------------------------------------------------------------------------
# legislation.gov.uk URL parser
# ---------------------------------------------------------------------------


def test_legislation_url_parser_canonical_form():
    leg_type, year = _parse_legislation_url(
        "https://www.legislation.gov.uk/ukpga/2006/46/contents"
    )
    assert leg_type == "ukpga"
    assert year == "2006"


def test_legislation_url_parser_id_form():
    """Atom feed returns /id/<type>/... shape — must skip the id prefix."""
    leg_type, year = _parse_legislation_url(
        "http://www.legislation.gov.uk/id/uksi/2009/1941"
    )
    assert leg_type == "uksi"
    assert year == "2009"


def test_legislation_url_parser_devolved_nation_types():
    for url, expected_type in [
        ("https://www.legislation.gov.uk/asp/2010/8/contents", "asp"),
        ("https://www.legislation.gov.uk/anaw/2017/2/contents", "anaw"),
        ("https://www.legislation.gov.uk/nia/2020/3/contents", "nia"),
        ("https://www.legislation.gov.uk/wsi/2018/100/contents", "wsi"),
    ]:
        leg_type, year = _parse_legislation_url(url)
        assert leg_type == expected_type, f"failed for {url}"


def test_legislation_url_parser_returns_empty_for_non_canonical():
    """A /developer/ URL or an unrelated domain returns empty."""
    assert _parse_legislation_url("https://www.legislation.gov.uk/developer") == ("", "")
    assert _parse_legislation_url("https://example.com/uksi/2009/1941") == ("", "")
    assert _parse_legislation_url("") == ("", "")


# ---------------------------------------------------------------------------
# UK regulator classification
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("domain,expected", [
    ("handbook.fca.org.uk", "FCA"),
    ("fca.org.uk", "FCA"),
    ("bankofengland.co.uk", "BoE/PRA"),
    ("prarulebook.co.uk", "PRA"),
    ("hmrc.gov.uk", "HMRC"),
    ("gov.uk", "UK Gov"),
    ("ico.org.uk", "ICO"),
    ("companieshouse.gov.uk", "Companies House"),
    ("find-and-update.company-information.service.gov.uk", "Companies House"),
    ("ofcom.org.uk", "Ofcom"),
    ("ofgem.gov.uk", "Ofgem"),
    ("judiciary.uk", "UK Judiciary"),
    ("supremecourt.uk", "UK Judiciary"),
    ("bailii.org", "BAILII"),
    ("example.com", ""),  # non-UK regulator
    ("", ""),
])
def test_classify_uk_regulator(domain, expected):
    assert _classify_uk_regulator(domain) == expected


# ---------------------------------------------------------------------------
# legislation.gov.uk Atom-feed parsing — mocked response
# ---------------------------------------------------------------------------


_MOCK_ATOM = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Companies Act 2006 results</title>
  <updated>2026-05-03T00:00:00Z</updated>
  <entry>
    <title>Companies Act 2006</title>
    <link href="https://www.legislation.gov.uk/ukpga/2006/46/contents"/>
    <summary>An Act to reform company law and restate the greater part of the enactments relating to companies.</summary>
    <updated>2024-12-31T00:00:00Z</updated>
  </entry>
  <entry>
    <title>The Companies Act 2006 (Consequential Amendments) Order 2008</title>
    <link href="http://www.legislation.gov.uk/id/uksi/2008/948"/>
    <summary>Statutory Instrument made under the Companies Act 2006.</summary>
    <updated>2008-04-01T00:00:00Z</updated>
  </entry>
</feed>
"""


@pytest.mark.asyncio
async def test_legislation_search_parses_atom_response():
    """Mock httpx; verify the Atom feed parses correctly into the
    unified result row shape."""
    with patch(
        "cyrenza.tools._backends.regulatory_uk_legislation.httpx.AsyncClient"
    ) as mock_client:
        mock_resp = MagicMock()
        mock_resp.text = _MOCK_ATOM
        mock_resp.raise_for_status = MagicMock()
        instance = AsyncMock()
        instance.get = AsyncMock(return_value=mock_resp)
        mock_client.return_value.__aenter__.return_value = instance

        result = await _search_legislation_gov_uk(
            "Companies Act 2006", num_results=5,
        )

    assert not result.is_error, result.error_message
    rows = result.data["results"]
    assert len(rows) == 2

    first = rows[0]
    assert first["type"] == "uk_legislation"
    assert first["title"] == "Companies Act 2006"
    assert first["domain"] == "legislation.gov.uk"
    assert first["url"] == "https://www.legislation.gov.uk/ukpga/2006/46/contents"
    assert first["citation_marker"].startswith("[WEB:")
    assert first["backend_metadata"]["legislation_type"] == "ukpga"
    assert first["backend_metadata"]["legislation_year"] == "2006"

    second = rows[1]
    assert second["backend_metadata"]["legislation_type"] == "uksi"
    assert second["backend_metadata"]["legislation_year"] == "2008"


@pytest.mark.asyncio
async def test_legislation_search_handles_http_error():
    """503 from upstream surfaces as PROVIDER_TRANSIENT."""
    import httpx
    with patch(
        "cyrenza.tools._backends.regulatory_uk_legislation.httpx.AsyncClient"
    ) as mock_client:
        instance = AsyncMock()
        mock_resp = MagicMock()
        mock_resp.status_code = 503
        instance.get = AsyncMock(side_effect=httpx.HTTPStatusError(
            "boom", request=MagicMock(), response=mock_resp,
        ))
        mock_client.return_value.__aenter__.return_value = instance

        result = await _search_legislation_gov_uk("test", num_results=5)
    assert result.is_error
    assert "503" in result.error_message
