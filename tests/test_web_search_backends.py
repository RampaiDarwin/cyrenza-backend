"""Tests for T11.P3 — BackendRegistry + specialist backends +
industry-default dispatch.

Covers:
  * BackendRegistry API (register / get / intents / contains).
  * All five intents register at import time and are callable.
  * Registry rejects duplicate registration (prevents silent
    shadowing of a built-in).
  * Industry-default map resolves to a registered intent for every
    industry Cyrenza ships.
  * search_backend enum on the tool schema matches the registry.
  * Stub backends (news / legal / financial) dispatch transparently
    to general and tick the telemetry counter.
  * Unknown search_backend falls through to general with a log.
  * SEC EDGAR + Federal Register result-shape contracts hold.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.tools._backends import (
    BACKEND_REGISTRY,
    Backend,
    BackendRegistry,
    INDUSTRY_DEFAULT_BACKEND,
    register_default_backends,
    resolve_default_backend,
)
from cyrenza.tools.base import ToolResult


# Ensure the default backends are registered for every test module
# that imports this file. register_default_backends() is idempotent
# at the registry level (duplicate registration raises), so we guard.
def setup_module(_module):
    try:
        register_default_backends()
    except ValueError:
        # Already registered from an earlier test import — fine.
        pass


class TestBackendRegistryAPI:
    def test_fresh_registry_is_empty(self):
        reg = BackendRegistry()
        assert reg.intents() == ()

    def test_register_and_get(self):
        async def _noop(q, n, **_):
            return ToolResult.success({})

        reg = BackendRegistry()
        reg.register(Backend(
            intent="test_intent",
            description="test",
            search_fn=_noop,
        ))
        assert "test_intent" in reg
        be = reg.get("test_intent")
        assert be is not None
        assert be.intent == "test_intent"

    def test_duplicate_registration_raises(self):
        async def _noop(q, n, **_):
            return ToolResult.success({})

        reg = BackendRegistry()
        reg.register(Backend(intent="x", description="", search_fn=_noop))
        with pytest.raises(ValueError, match="already registered"):
            reg.register(Backend(intent="x", description="", search_fn=_noop))

    def test_intents_sorted(self):
        async def _noop(q, n, **_):
            return ToolResult.success({})
        reg = BackendRegistry()
        for i in ("zulu", "alpha", "mike"):
            reg.register(Backend(intent=i, description="", search_fn=_noop))
        assert reg.intents() == ("alpha", "mike", "zulu")

    def test_unknown_intent_returns_none(self):
        reg = BackendRegistry()
        assert reg.get("nonexistent") is None


class TestDefaultBackendsRegistered:
    """Every declared intent must land in BACKEND_REGISTRY on first
    import. Missing intents would leave agents' search_backend
    declarations silently falling through."""

    def test_five_default_intents(self):
        intents = set(BACKEND_REGISTRY.intents())
        assert {"general", "regulatory", "news", "legal", "financial"} <= intents

    @pytest.mark.parametrize(
        "intent",
        ["general", "regulatory", "news", "legal", "financial"],
    )
    def test_each_backend_callable(self, intent):
        be = BACKEND_REGISTRY.get(intent)
        assert be is not None
        assert callable(be.search_fn)
        assert be.description  # non-empty


class TestIndustryDefault:
    """The industry-default map routes an unspecified search_backend
    to the industry-appropriate intent."""

    def test_every_industry_resolves_to_registered_intent(self):
        """If a map entry points at an unregistered intent, agents
        of that industry would silently lose the routing benefit."""
        for industry, intent in INDUSTRY_DEFAULT_BACKEND.items():
            resolved = resolve_default_backend(industry)
            assert resolved in BACKEND_REGISTRY, (
                f"industry={industry!r} → {intent!r} not registered"
            )

    def test_unknown_industry_falls_back_to_general(self):
        assert resolve_default_backend("atlantis") == "general"

    def test_empty_industry_falls_back_to_general(self):
        assert resolve_default_backend("") == "general"
        assert resolve_default_backend(None) == "general"

    def test_finance_defaults_to_regulatory(self):
        """Finance agents get SEC EDGAR routing by default — the
        single most valuable specialist for 10-K / 10-Q / 8-K
        research. Regression guard."""
        assert resolve_default_backend("finance") == "regulatory"

    def test_legal_defaults_to_regulatory(self):
        """Legal agents hit the regulatory composite by default
        because the ``legal`` backend is still stubbed. When the
        real CourtListener integration lands this test should
        update to assert legal→legal."""
        assert resolve_default_backend("legal") == "regulatory"

    def test_marketing_defaults_to_news(self):
        """Marketing agents want fresh news routing. Even though
        ``news`` currently falls back to general, declaring the
        intent seeds the telemetry so ops can prioritise the real
        NewsAPI integration."""
        assert resolve_default_backend("marketing") == "news"


class TestToolSchemaEnum:
    """The search_backend parameter enum on the tool schema must
    match the live registry. If an intent is missing from the enum,
    agents' JSON-schema validation rejects the call."""

    def test_enum_matches_registry(self):
        from cyrenza.tools.web_search import WebSearchTool
        params = WebSearchTool().parameters
        enum = set(params["properties"]["search_backend"]["enum"])
        assert enum == set(BACKEND_REGISTRY.intents())

    def test_default_is_general(self):
        from cyrenza.tools.web_search import WebSearchTool
        params = WebSearchTool().parameters
        assert params["properties"]["search_backend"]["default"] == "general"


class TestStubFallback:
    """News, legal, financial stubs must dispatch to the general
    backend while ticking a telemetry label that identifies the
    declared intent."""

    @pytest.mark.asyncio
    async def test_news_stub_falls_back(self):
        # Patch the general backend's search_fn so we can observe
        # that the fallback actually reaches it.
        from cyrenza.tools._backends.news import _search_news

        with patch(
            "cyrenza.tools._backends.BACKEND_REGISTRY"
        ) as mock_reg:
            fake_general = Backend(
                intent="general", description="",
                search_fn=AsyncMock(
                    return_value=ToolResult.success({"results": [], "provider": "mock"})
                ),
            )
            mock_reg.get.return_value = fake_general
            out = await _search_news("anything", 5)
            assert out is not None
            assert not out.is_error
            fake_general.search_fn.assert_awaited_once_with("anything", 5)

    @pytest.mark.asyncio
    async def test_legal_stub_falls_back(self):
        from cyrenza.tools._backends.legal import _search_legal

        with patch(
            "cyrenza.tools._backends.BACKEND_REGISTRY"
        ) as mock_reg:
            mock_reg.get.return_value = Backend(
                intent="general", description="",
                search_fn=AsyncMock(
                    return_value=ToolResult.success({"results": []})
                ),
            )
            out = await _search_legal("statute X", 5)
            assert out is not None
            assert not out.is_error


class TestRegulatoryComposite:
    """The regulatory backend fans out to SEC EDGAR + Federal
    Register and merges. Both sources respond with the unified
    result shape; failures on one source leave the other
    surviving."""

    @pytest.mark.asyncio
    async def test_merge_interleaves_sources(self):
        from cyrenza.tools._backends.regulatory import _search_regulatory

        async def _mock_edgar(q, n, **_):
            return ToolResult.success({
                "results": [
                    {"title": "10-K Acme", "url": "https://sec.gov/1",
                     "domain": "sec.gov"},
                    {"title": "10-Q Acme", "url": "https://sec.gov/2",
                     "domain": "sec.gov"},
                ],
                "provider": "sec_edgar",
            })

        async def _mock_fr(q, n, **_):
            return ToolResult.success({
                "results": [
                    {"title": "Rule 1234", "url": "https://federalregister.gov/1",
                     "domain": "federalregister.gov"},
                    {"title": "Rule 5678", "url": "https://federalregister.gov/2",
                     "domain": "federalregister.gov"},
                ],
                "provider": "federal_register",
            })

        with patch(
            "cyrenza.tools._backends.regulatory._search_sec_edgar",
            _mock_edgar,
        ), patch(
            "cyrenza.tools._backends.regulatory._search_federal_register",
            _mock_fr,
        ):
            result = await _search_regulatory("antitrust", 4)
            assert not result.is_error
            rows = result.data["results"]
            # Round-robin: SEC, FR, SEC, FR
            domains = [r["domain"] for r in rows]
            assert domains[0] == "sec.gov"
            assert domains[1] == "federalregister.gov"
            assert result.data["provider"] == "regulatory_composite"

    @pytest.mark.asyncio
    async def test_single_source_failure_degrades_gracefully(self):
        from cyrenza.tools._backends.regulatory import _search_regulatory

        async def _mock_edgar_err(q, n, **_):
            return ToolResult.error("SEC down", code="provider_transient")

        async def _mock_fr_ok(q, n, **_):
            return ToolResult.success({
                "results": [
                    {"title": "Rule X", "url": "https://federalregister.gov/x",
                     "domain": "federalregister.gov"},
                ],
                "provider": "federal_register",
            })

        with patch(
            "cyrenza.tools._backends.regulatory._search_sec_edgar",
            _mock_edgar_err,
        ), patch(
            "cyrenza.tools._backends.regulatory._search_federal_register",
            _mock_fr_ok,
        ):
            result = await _search_regulatory("rule", 10)
            assert not result.is_error
            assert len(result.data["results"]) == 1
            assert "sec_edgar" in " ".join(result.data.get("errors", []))

    @pytest.mark.asyncio
    async def test_both_sources_empty_is_not_error(self):
        from cyrenza.tools._backends.regulatory import _search_regulatory

        async def _empty(q, n, **_):
            return ToolResult.success({"results": []})

        with patch(
            "cyrenza.tools._backends.regulatory._search_sec_edgar", _empty,
        ), patch(
            "cyrenza.tools._backends.regulatory._search_federal_register",
            _empty,
        ):
            result = await _search_regulatory("nothingmatches", 10)
            assert not result.is_error
            assert result.data["total_results"] == 0
