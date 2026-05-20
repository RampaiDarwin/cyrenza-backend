"""Capability 4 — runtime connectors + tool wrappers + cost guardrails.

Covers the pieces end-to-end without hitting any real paid API:

  * Credential loader returns None for tenants with no config row
    → tool wrapper dispatches to the free path.
  * Cost guardrail raises :class:`BudgetExceededError` after the cap.
  * Budget-exceeded on the paid path falls back to the free path.
  * Empty paid result falls back to the free path.
  * Marker shapes survive the full parse → render cycle for all three
    providers.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch
from typing import Any

import pytest

from cyrenza.billing.runtime_connector_spend import (
    BudgetExceededError,
    check_and_reserve,
    current_spend,
)
from cyrenza.connectors.finance.capiq import CapIQConnector
from cyrenza.connectors.legal.westlaw import WestlawConnector
from cyrenza.connectors.commercial_real_estate.costar import CoStarConnector
from cyrenza.connectors.runtime import (
    BaseRuntimeConnector,
    RuntimeQueryItem,
    RuntimeQueryResult,
)
from cyrenza.connectors.runtime_credentials import runtime_connector_type
from cyrenza.tools.artifact_synthesis.provenance import (
    DOMAIN_NATIVE_SOURCE_TYPES,
    parse_provenance,
    replace_markers,
)
from cyrenza.tools.base import ErrorCode, ToolContext
from cyrenza.tools.capiq_query import CapIQQueryTool
from cyrenza.tools.costar_query import CoStarQueryTool
from cyrenza.tools.westlaw_query import WestlawQueryTool


# ---------------------------------------------------------------------------
# Tool-registry smoke: all three tools register and validate.
# ---------------------------------------------------------------------------


def test_registry_init_includes_domain_tools():
    from cyrenza.tools.registry import init_tool_registry
    reg = init_tool_registry()
    names = {t.name for t in reg.list_all()}
    assert "capiq_query" in names
    assert "westlaw_query" in names
    assert "costar_query" in names


# ---------------------------------------------------------------------------
# Marker registry: each provider parses + renders correctly.
# ---------------------------------------------------------------------------


def test_domain_markers_parse_and_render():
    text = (
        "LBO target [CAPIQ:APPL:2026-03-31] is rated AA-. "
        "Court held [WESTLAW:Smith v Jones 123 F.3d 456:good]. "
        "Cap rate 6.2% [COSTAR:PRP123456:2026-04-15]."
    )
    pmap = parse_provenance(text)
    assert pmap.capiq_count == 1
    assert pmap.westlaw_count == 1
    assert pmap.costar_count == 1
    assert pmap.capiq_records[0].short_ref() == "CAP1"
    assert pmap.westlaw_records[0].short_ref() == "WL1"
    assert pmap.costar_records[0].short_ref() == "CS1"

    rendered = replace_markers(text, pmap)
    assert "[CAP1]" in rendered
    assert "[WL1]" in rendered
    assert "[CS1]" in rendered


def test_domain_marker_orphan_renders_sentinel():
    """Orphan sentinel fires only when the pmap has at least one
    record and a specific marker is absent from it. Empty-pmap
    short-circuits to no-op, which is the correct behaviour when a
    document has no citations at all."""
    from cyrenza.tools.artifact_synthesis.provenance import ORPHAN_SENTINEL

    # Seed the pmap with a valid CAPIQ record so the replace path
    # actually runs, then emit an unrelated marker in the text so
    # it hits the orphan branch.
    seed_text = "Seed [CAPIQ:APPL:2026-01-01]."
    pmap = parse_provenance(seed_text)
    assert pmap.capiq_count == 1

    # Text with an unrelated (unseen) marker — should orphan.
    broken_text = "Broken [CAPIQ:UNKNOWN:2026-12-31] here."
    out = replace_markers(broken_text, pmap)
    assert ORPHAN_SENTINEL in out


def test_all_three_source_types_registered():
    assert "capiq" in DOMAIN_NATIVE_SOURCE_TYPES
    assert "westlaw" in DOMAIN_NATIVE_SOURCE_TYPES
    assert "costar" in DOMAIN_NATIVE_SOURCE_TYPES


# ---------------------------------------------------------------------------
# Cost guardrails
# ---------------------------------------------------------------------------


class _FakeRedis:
    """In-memory stand-in for the Redis interface the guardrail uses."""

    def __init__(self):
        self._store: dict[str, float] = {}

    async def incrbyfloat(self, key: str, amt: float) -> float:
        self._store[key] = self._store.get(key, 0.0) + amt
        return self._store[key]

    async def expire(self, key: str, ttl: int) -> None:
        return None

    async def get(self, key: str) -> str | None:
        val = self._store.get(key)
        return str(val) if val is not None else None


@pytest.mark.asyncio
async def test_cost_guardrail_raises_when_cap_exceeded():
    """After spend exceeds the default $10 cap, the next reservation
    must raise BudgetExceededError AND refund itself so honest
    retries after a cap bump don't double-count."""
    redis = _FakeRedis()
    db = AsyncMock()
    # Mock _get_tenant_cap via the module default.
    with patch(
        "cyrenza.billing.runtime_connector_spend._get_tenant_cap",
        return_value=5.0,
    ):
        # Spend up to ~$4 — should pass.
        for _ in range(10):
            await check_and_reserve(
                tenant_id="t1", provider="capiq",
                estimated_cost_usd=0.40, redis=redis, db=db,
            )
        # Next call should push over $5 cap and raise.
        with pytest.raises(BudgetExceededError):
            await check_and_reserve(
                tenant_id="t1", provider="capiq",
                estimated_cost_usd=2.00, redis=redis, db=db,
            )
        # Refund kicked in — spend still at 4.0, a $1 call succeeds.
        result = await check_and_reserve(
            tenant_id="t1", provider="capiq",
            estimated_cost_usd=1.00, redis=redis, db=db,
        )
        assert result.spent_today_usd == pytest.approx(5.0)


@pytest.mark.asyncio
async def test_cost_guardrail_soft_pass_when_redis_down():
    """If Redis is unavailable the guardrail logs + soft-passes
    rather than blocking the call — outage of an observability
    primitive must not take down the tool surface."""
    db = AsyncMock()
    with patch(
        "cyrenza.billing.runtime_connector_spend._get_tenant_cap",
        return_value=10.0,
    ):
        result = await check_and_reserve(
            tenant_id="t1", provider="capiq",
            estimated_cost_usd=9999.0, redis=None, db=db,
        )
    assert result.reserved_usd == pytest.approx(9999.0)
    assert result.cap_usd == 10.0


# ---------------------------------------------------------------------------
# Tool wrapper dispatch: credentials → paid, no creds → free.
# ---------------------------------------------------------------------------


class _StubConnector(BaseRuntimeConnector):
    connector_type = "runtime:stub"
    industries = ("finance",)
    estimated_cost_per_query_usd = 0.10

    def __init__(self, paid_items: list, free_items: list):
        self._paid_items = paid_items
        self._free_items = free_items
        self.paid_calls = 0
        self.free_calls = 0

    async def query_paid(self, *, query, credentials, limit=10):
        self.paid_calls += 1
        return RuntimeQueryResult(
            items=self._paid_items[:limit], source="paid",
            estimated_cost_usd=self.estimated_cost_per_query_usd,
        )

    async def query_free(self, *, query, limit=10):
        self.free_calls += 1
        return RuntimeQueryResult(
            items=self._free_items[:limit], source="free",
        )


def _make_ctx(db=None, redis=None) -> ToolContext:
    from sqlalchemy.ext.asyncio import AsyncSession
    return ToolContext(
        tenant_id="t1", user_id="u1", workspace_id="w1",
        db=db or AsyncMock(spec=AsyncSession),
        redis=redis,
    )


@pytest.mark.asyncio
async def test_runtime_tool_falls_back_to_free_when_no_credentials():
    paid_item = RuntimeQueryItem(
        title="paid", url="https://paid", domain="paid.com",
        snippet="paid data", citation_marker="[CAPIQ:X:2026-01-01]",
    )
    free_item = RuntimeQueryItem(
        title="free", url="https://sec.gov/x", domain="sec.gov",
        snippet="edgar data", citation_marker="[WEB:hash:sec.gov:2026-01-01]",
    )
    connector = _StubConnector(paid_items=[paid_item], free_items=[free_item])

    class _T(CapIQQueryTool):
        pass
    tool = _T()
    tool.connector = connector  # type: ignore[assignment]
    tool._connector_id = "stub"

    # No credentials configured for this tenant.
    with patch(
        "cyrenza.tools._runtime_connector_tool.load_credentials_for_tenant",
        new=AsyncMock(return_value=None),
    ):
        result = await tool.execute(
            {"query": "Apple Inc"}, _make_ctx(),
        )
    assert not result.is_error
    assert result.data["source"] == "free"
    assert result.data["fallback_reason"] == "no_credentials"
    assert connector.paid_calls == 0
    assert connector.free_calls == 1


@pytest.mark.asyncio
async def test_runtime_tool_uses_paid_when_credentials_present():
    paid_item = RuntimeQueryItem(
        title="Apple", url="https://ciq/apple",
        domain="capitaliq.com", snippet="paid",
        citation_marker="[CAPIQ:APPL:2026-01-01]",
    )
    connector = _StubConnector(paid_items=[paid_item], free_items=[])

    class _T(CapIQQueryTool):
        pass
    tool = _T()
    tool.connector = connector  # type: ignore[assignment]
    tool._connector_id = "stub"

    with patch(
        "cyrenza.tools._runtime_connector_tool.load_credentials_for_tenant",
        new=AsyncMock(return_value={"client_id": "x", "client_secret": "y"}),
    ), patch(
        "cyrenza.tools._runtime_connector_tool.check_and_reserve",
        new=AsyncMock(return_value=None),
    ):
        result = await tool.execute(
            {"query": "Apple Inc"}, _make_ctx(),
        )
    assert not result.is_error
    assert result.data["source"] == "paid"
    assert connector.paid_calls == 1


@pytest.mark.asyncio
async def test_runtime_tool_falls_back_when_cap_exceeded():
    """When :func:`check_and_reserve` raises BudgetExceededError, the
    tool wrapper must degrade gracefully to the free path rather than
    error out the agent turn."""
    paid_item = RuntimeQueryItem(
        title="paid", url="https://x", domain="x.com",
        snippet="x", citation_marker="[CAPIQ:X:2026-01-01]",
    )
    free_item = RuntimeQueryItem(
        title="free", url="https://y", domain="y.com",
        snippet="y", citation_marker="",
    )
    connector = _StubConnector(paid_items=[paid_item], free_items=[free_item])

    class _T(CapIQQueryTool):
        pass
    tool = _T()
    tool.connector = connector  # type: ignore[assignment]
    tool._connector_id = "stub"

    async def _raise_budget(**kwargs):
        raise BudgetExceededError("daily cap exceeded")

    with patch(
        "cyrenza.tools._runtime_connector_tool.load_credentials_for_tenant",
        new=AsyncMock(return_value={"client_id": "x", "client_secret": "y"}),
    ), patch(
        "cyrenza.tools._runtime_connector_tool.check_and_reserve",
        new=_raise_budget,
    ):
        result = await tool.execute(
            {"query": "Apple Inc"}, _make_ctx(),
        )
    assert not result.is_error
    assert result.data["source"] == "free"
    assert result.data["fallback_reason"] == "daily_cap_exceeded"
    assert connector.paid_calls == 0
    assert connector.free_calls == 1


@pytest.mark.asyncio
async def test_runtime_tool_falls_back_when_paid_returns_empty():
    """Silent paid-path failure (service outage that returns [])
    shouldn't ship an empty answer — the wrapper tries the free path."""
    free_item = RuntimeQueryItem(
        title="free", url="https://y", domain="y.com",
        snippet="y", citation_marker="",
    )
    connector = _StubConnector(paid_items=[], free_items=[free_item])

    class _T(CapIQQueryTool):
        pass
    tool = _T()
    tool.connector = connector  # type: ignore[assignment]
    tool._connector_id = "stub"

    with patch(
        "cyrenza.tools._runtime_connector_tool.load_credentials_for_tenant",
        new=AsyncMock(return_value={"client_id": "x", "client_secret": "y"}),
    ), patch(
        "cyrenza.tools._runtime_connector_tool.check_and_reserve",
        new=AsyncMock(return_value=None),
    ):
        result = await tool.execute(
            {"query": "Unknown Name"}, _make_ctx(),
        )
    assert result.data["source"] == "free"
    assert result.data["fallback_reason"] == "paid_empty"
    assert connector.paid_calls == 1
    assert connector.free_calls == 1


@pytest.mark.asyncio
async def test_runtime_tool_rejects_empty_query():
    tool = CapIQQueryTool()
    result = await tool.execute({"query": ""}, _make_ctx())
    assert result.is_error
    assert result.error_code == ErrorCode.VALIDATION


# ---------------------------------------------------------------------------
# Credential namespace helper
# ---------------------------------------------------------------------------


def test_runtime_connector_type_namespaces_runtime_prefix():
    assert runtime_connector_type("westlaw") == "runtime:westlaw"
    assert runtime_connector_type("capiq") == "runtime:capiq"
    assert runtime_connector_type("costar") == "runtime:costar"
