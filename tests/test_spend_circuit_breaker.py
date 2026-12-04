"""Per-tenant daily LLM-spend circuit breaker — Phase A5.

Covers :func:`cyrenza.billing.usage.compute_daily_spend_status`,
:func:`check_tenant_quota` HTTP-402 behaviour, the tenant override
column on ``tenant_quotas``, and the admin endpoints.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio

from cyrenza import models as _models  # noqa: F401 — register tables


@pytest_asyncio.fixture
async def tenant_fixture(db_session):
    """Seed a tenant with N usage events distributed across the rolling
    window. Returns the tenant_id + a helper to add more events."""
    from cyrenza.models import TenantRow, UsageEventRow

    tenant_id = "t-spend"
    db_session.add(TenantRow(
        id=tenant_id, name="Spend Test Tenant", slug="spend-test",
        plan="test",
    ))
    await db_session.flush()

    async def _add_event(
        *,
        cost_usd: float,
        seconds_ago: int = 60,
        model_id: str = "claude-opus-4-6",
        tokens: int = 1000,
    ) -> None:
        db_session.add(UsageEventRow(
            tenant_id=tenant_id,
            event_type="agent_run",
            input_tokens=tokens // 2,
            output_tokens=tokens // 2,
            total_tokens=tokens,
            cost_usd=cost_usd,
            model_id=model_id,
            created_at=datetime.now(UTC) - timedelta(seconds=seconds_ago),
        ))
        await db_session.flush()

    return {"tenant_id": tenant_id, "add_event": _add_event}


@pytest.mark.asyncio
async def test_fresh_tenant_below_warn_threshold(tenant_fixture, db_session):
    """A brand-new tenant with $0 spend: not warned, not exceeded."""
    from cyrenza.billing.usage import compute_daily_spend_status

    status = await compute_daily_spend_status(
        tenant_fixture["tenant_id"], db_session,
    )
    assert status.spend_usd == 0.0
    assert status.pct_used == 0.0
    assert status.warn is False
    assert status.exceeded is False
    assert status.limit_source == "global_default"


@pytest.mark.asyncio
async def test_warn_fires_at_80_percent(tenant_fixture, db_session):
    """At >= 80% of the limit, warn=True, exceeded=False."""
    from cyrenza.billing.usage import compute_daily_spend_status
    from cyrenza.config import get_settings
    default_limit = get_settings().tenant_daily_spend_usd_default

    # Spend 82% of the default limit in the last hour.
    await tenant_fixture["add_event"](
        cost_usd=default_limit * 0.82, seconds_ago=3600,
    )

    status = await compute_daily_spend_status(
        tenant_fixture["tenant_id"], db_session,
    )
    assert status.warn is True
    assert status.exceeded is False
    assert status.pct_used >= 0.80


@pytest.mark.asyncio
async def test_exceeded_at_100_percent(tenant_fixture, db_session):
    """At >= 100%, exceeded=True, warn=False (exceeded supersedes warn)."""
    from cyrenza.billing.usage import compute_daily_spend_status
    from cyrenza.config import get_settings
    default_limit = get_settings().tenant_daily_spend_usd_default

    # Spend 105% of the limit.
    await tenant_fixture["add_event"](
        cost_usd=default_limit * 1.05, seconds_ago=600,
    )

    status = await compute_daily_spend_status(
        tenant_fixture["tenant_id"], db_session,
    )
    assert status.exceeded is True
    # By convention warn is False once exceeded fires — callers handle
    # "exceeded" as its own state.
    assert status.warn is False
    assert status.pct_used >= 1.0


@pytest.mark.asyncio
async def test_window_only_counts_last_24h(tenant_fixture, db_session):
    """Events older than 24h do NOT count toward the rolling total."""
    from cyrenza.billing.usage import compute_daily_spend_status
    from cyrenza.config import get_settings
    default_limit = get_settings().tenant_daily_spend_usd_default

    # $1000 spend 25 hours ago: outside the window, should not count.
    await tenant_fixture["add_event"](
        cost_usd=1000.0, seconds_ago=25 * 3600,
    )
    # Tiny spend 5 minutes ago: inside the window.
    await tenant_fixture["add_event"](
        cost_usd=0.50, seconds_ago=300,
    )

    status = await compute_daily_spend_status(
        tenant_fixture["tenant_id"], db_session,
    )
    assert status.spend_usd == pytest.approx(0.50, abs=1e-6)
    assert status.exceeded is False
    assert status.pct_used == pytest.approx(0.50 / default_limit, abs=1e-4)


@pytest.mark.asyncio
async def test_tenant_override_replaces_global_default(tenant_fixture, db_session):
    """When ``tenant_quotas.daily_spend_usd_limit`` is set, it wins."""
    from cyrenza.billing.usage import compute_daily_spend_status
    from cyrenza.models import TenantQuotaRow

    db_session.add(TenantQuotaRow(
        tenant_id=tenant_fixture["tenant_id"],
        daily_spend_usd_limit=10.0,  # very low
    ))
    await db_session.commit()

    await tenant_fixture["add_event"](cost_usd=8.50, seconds_ago=300)

    status = await compute_daily_spend_status(
        tenant_fixture["tenant_id"], db_session,
    )
    assert status.limit_usd == 10.0
    assert status.limit_source == "tenant_override"
    assert status.warn is True  # 85% of $10
    assert status.exceeded is False


@pytest.mark.asyncio
async def test_zero_limit_disables_the_gate(tenant_fixture, db_session):
    """An explicit 0.0 override means 'no gate' — caller never blocks."""
    from cyrenza.billing.usage import compute_daily_spend_status
    from cyrenza.models import TenantQuotaRow

    db_session.add(TenantQuotaRow(
        tenant_id=tenant_fixture["tenant_id"],
        daily_spend_usd_limit=0.0,
    ))
    await db_session.commit()

    await tenant_fixture["add_event"](cost_usd=500.0, seconds_ago=300)

    status = await compute_daily_spend_status(
        tenant_fixture["tenant_id"], db_session,
    )
    assert status.warn is False
    assert status.exceeded is False
    assert status.pct_used == 0.0


@pytest.mark.asyncio
async def test_check_tenant_quota_raises_402_when_exceeded(
    tenant_fixture, db_session,
):
    """The real pre-flight call raises HTTPException 402."""
    from fastapi import HTTPException

    from cyrenza.billing.usage import check_tenant_quota
    from cyrenza.config import get_settings
    default_limit = get_settings().tenant_daily_spend_usd_default

    await tenant_fixture["add_event"](
        cost_usd=default_limit * 1.10, seconds_ago=300,
    )

    with pytest.raises(HTTPException) as exc:
        await check_tenant_quota(tenant_fixture["tenant_id"], db_session)
    assert exc.value.status_code == 402
    assert "Daily LLM spend limit reached" in str(exc.value.detail)


@pytest.mark.asyncio
async def test_check_tenant_quota_lets_warn_threshold_through(
    tenant_fixture, db_session,
):
    """At the 80% warn threshold the request still goes through — the
    warning is observability, not a block."""
    from cyrenza.billing.usage import check_tenant_quota
    from cyrenza.config import get_settings
    default_limit = get_settings().tenant_daily_spend_usd_default

    await tenant_fixture["add_event"](
        cost_usd=default_limit * 0.85, seconds_ago=300,
    )

    # Must NOT raise.
    await check_tenant_quota(tenant_fixture["tenant_id"], db_session)


@pytest.mark.asyncio
async def test_admin_daily_spend_endpoint_returns_status(
    tenant_fixture, db_session,
):
    from cyrenza.app_deps import AuthContext
    from cyrenza.routers.admin import admin_daily_spend

    await tenant_fixture["add_event"](cost_usd=1.25, seconds_ago=120)

    auth = AuthContext(
        user_id="admin-1",
        tenant_id=tenant_fixture["tenant_id"],
        role="admin",
    )
    result = await admin_daily_spend(auth=auth, session=db_session)
    assert result["tenant_id"] == tenant_fixture["tenant_id"]
    assert result["spend_usd"] == pytest.approx(1.25, abs=1e-6)
    assert result["exceeded"] is False
    assert "limit_usd" in result
    assert result["limit_source"] in {"global_default", "tenant_override"}


@pytest.mark.asyncio
async def test_admin_patch_spend_limit_creates_quota_row(
    tenant_fixture, db_session,
):
    from sqlalchemy import select

    from cyrenza.app_deps import AuthContext
    from cyrenza.models import TenantQuotaRow
    from cyrenza.routers.admin import admin_set_tenant_spend_limit

    auth = AuthContext(
        user_id="admin-1",
        tenant_id=tenant_fixture["tenant_id"],
        role="admin",
    )
    result = await admin_set_tenant_spend_limit(
        tenant_id=tenant_fixture["tenant_id"],
        payload={"daily_spend_usd_limit": 25.0},
        auth=auth, session=db_session,
    )
    assert result["daily_spend_usd_limit"] == 25.0

    row = (await db_session.execute(
        select(TenantQuotaRow).where(
            TenantQuotaRow.tenant_id == tenant_fixture["tenant_id"],
        )
    )).scalar_one()
    assert row.daily_spend_usd_limit == 25.0


@pytest.mark.asyncio
async def test_admin_patch_spend_limit_can_null_out(tenant_fixture, db_session):
    """Passing None reverts to the global default."""
    from cyrenza.app_deps import AuthContext
    from cyrenza.models import TenantQuotaRow
    from cyrenza.routers.admin import admin_set_tenant_spend_limit

    db_session.add(TenantQuotaRow(
        tenant_id=tenant_fixture["tenant_id"],
        daily_spend_usd_limit=15.0,
    ))
    await db_session.commit()

    auth = AuthContext(
        user_id="admin-1",
        tenant_id=tenant_fixture["tenant_id"],
        role="admin",
    )
    result = await admin_set_tenant_spend_limit(
        tenant_id=tenant_fixture["tenant_id"],
        payload={"daily_spend_usd_limit": None},
        auth=auth, session=db_session,
    )
    assert result["daily_spend_usd_limit"] is None


@pytest.mark.asyncio
async def test_admin_patch_spend_limit_cross_tenant_forbidden(
    tenant_fixture, db_session,
):
    """An admin cannot patch a different tenant's spend limit."""
    from fastapi import HTTPException

    from cyrenza.app_deps import AuthContext
    from cyrenza.routers.admin import admin_set_tenant_spend_limit

    auth = AuthContext(
        user_id="admin-other",
        tenant_id="some-other-tenant",
        role="admin",
    )
    with pytest.raises(HTTPException) as exc:
        await admin_set_tenant_spend_limit(
            tenant_id=tenant_fixture["tenant_id"],
            payload={"daily_spend_usd_limit": 10.0},
            auth=auth, session=db_session,
        )
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_admin_endpoints_require_admin_role(tenant_fixture, db_session):
    from fastapi import HTTPException

    from cyrenza.app_deps import AuthContext
    from cyrenza.routers.admin import (
        admin_daily_spend,
        admin_set_tenant_spend_limit,
    )

    auth = AuthContext(
        user_id="member-1",
        tenant_id=tenant_fixture["tenant_id"],
        role="member",
    )
    with pytest.raises(HTTPException) as exc:
        await admin_daily_spend(auth=auth, session=db_session)
    assert exc.value.status_code == 403

    with pytest.raises(HTTPException) as exc:
        await admin_set_tenant_spend_limit(
            tenant_id=tenant_fixture["tenant_id"],
            payload={"daily_spend_usd_limit": 10.0},
            auth=auth, session=db_session,
        )
    assert exc.value.status_code == 403
@pytest.mark.asyncio
async def test_paid_connector_does_not_dispatch_when_budget_store_fails(monkeypatch):
    from unittest.mock import AsyncMock, MagicMock

    from cyrenza.tools.base import ToolContext
    from cyrenza.tools.costar_query import CoStarQueryTool

    monkeypatch.setattr("cyrenza.tools._runtime_connector_tool.load_credentials_for_tenant",
                        AsyncMock(return_value={"access_token": "synthetic"}))
    db = AsyncMock()
    response = MagicMock()
    response.scalar_one_or_none.return_value = None
    db.execute.return_value = response
    cache = AsyncMock()
    cache.incrbyfloat.side_effect = ConnectionError("synthetic cache outage")
    tool = CoStarQueryTool()
    paid = AsyncMock()
    free = AsyncMock()
    monkeypatch.setattr(tool.connector, "query_paid", paid)
    monkeypatch.setattr(tool.connector, "query_free", free)
    result = await tool.execute({"query": "Industrial comparables"}, ToolContext(
        tenant_id="firm", user_id="user", workspace_id="workspace", db=db, redis=cache))
    assert result.is_error
    assert result.error_code == "provider_transient"
    paid.assert_not_awaited()
    free.assert_not_awaited()


@pytest.mark.asyncio
async def test_connector_budget_lookup_failure_does_not_select_default_cap():
    from unittest.mock import AsyncMock

    from cyrenza.billing.runtime_connector_spend import BudgetUnavailableError, check_and_reserve

    db, cache = AsyncMock(), AsyncMock()
    db.execute.side_effect = ConnectionError("synthetic database outage")
    with pytest.raises(BudgetUnavailableError):
        await check_and_reserve(tenant_id="firm", provider="costar", estimated_cost_usd=0.25,
                                redis=cache, db=db)
    cache.incrbyfloat.assert_not_awaited()


@pytest.mark.asyncio
async def test_unavailable_connector_spend_is_not_zero():
    from cyrenza.billing.runtime_connector_spend import BudgetUnavailableError, current_spend

    with pytest.raises(BudgetUnavailableError):
        await current_spend(tenant_id="firm", provider="costar", redis=None)
