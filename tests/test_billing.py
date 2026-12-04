"""
Billing tests — usage recording, quota enforcement, per-model pricing.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest


class TestRecordUsage:
    @pytest.mark.asyncio
    async def test_record_creates_event(self, db_session):
        from sqlalchemy import select

        from cyrenza.billing.usage import record_usage
        from cyrenza.models import UsageEventRow

        await record_usage(
            tenant_id="tenant-1",
            workspace_id="ws-1",
            user_id="user-1",
            agent_id="credit-risk",
            conversation_id="conv-1",
            message_id="fixture-message",
            model_id="claude-sonnet-4-20250514",
            input_tokens=1000,
            output_tokens=500,
            db=db_session,
        )

        stmt = select(UsageEventRow).where(UsageEventRow.tenant_id == "tenant-1")
        result = await db_session.execute(stmt)
        event = result.scalar_one_or_none()

        assert event is not None
        assert event.input_tokens == 1000
        assert event.output_tokens == 500
        assert event.total_tokens == 1500
        assert event.agent_id == "credit-risk"
        assert event.cost_usd > 0

    @pytest.mark.asyncio
    async def test_per_model_pricing_opus_more_expensive(self, db_session):
        from sqlalchemy import select

        from cyrenza.billing.usage import record_usage
        from cyrenza.models import UsageEventRow

        # Record with Opus
        await record_usage(
            tenant_id="tenant-opus", workspace_id="ws", user_id="u",
            agent_id="a", conversation_id=None,
            message_id="fixture-opus",
            model_id="claude-opus-4-20250514",
            input_tokens=1000, output_tokens=1000, db=db_session,
        )

        # Record with Haiku
        await record_usage(
            tenant_id="tenant-haiku", workspace_id="ws", user_id="u",
            agent_id="a", conversation_id=None,
            message_id="fixture-haiku",
            model_id="claude-haiku-4-5-20251001",
            input_tokens=1000, output_tokens=1000, db=db_session,
        )

        stmt_opus = select(UsageEventRow).where(UsageEventRow.tenant_id == "tenant-opus")
        stmt_haiku = select(UsageEventRow).where(UsageEventRow.tenant_id == "tenant-haiku")

        opus_event = (await db_session.execute(stmt_opus)).scalar_one()
        haiku_event = (await db_session.execute(stmt_haiku)).scalar_one()

        # Opus should be significantly more expensive
        assert opus_event.cost_usd > haiku_event.cost_usd * 5

    @pytest.mark.asyncio
    async def test_unknown_model_uses_default_pricing(self, db_session):
        from sqlalchemy import select

        from cyrenza.billing.usage import record_usage
        from cyrenza.models import UsageEventRow

        await record_usage(
            tenant_id="tenant-unknown", workspace_id="ws", user_id="u",
            agent_id="a", conversation_id=None,
            message_id="fixture-unknown",
            model_id="some-future-model-v99",
            input_tokens=1000, output_tokens=1000, db=db_session,
        )

        stmt = select(UsageEventRow).where(UsageEventRow.tenant_id == "tenant-unknown")
        event = (await db_session.execute(stmt)).scalar_one()
        assert event.cost_usd > 0  # Default pricing applied, not zero

    @pytest.mark.asyncio
    async def test_duplicate_event_does_not_abort_or_double_charge_quota(
        self,
        db_session,
    ):
        from sqlalchemy import func, select

        from cyrenza.billing.usage import record_usage
        from cyrenza.models import TenantQuotaRow, UsageEventRow

        quota = TenantQuotaRow(
            tenant_id="tenant-deduplicated",
            monthly_token_limit=100_000,
            current_usage=0,
        )
        db_session.add(quota)
        await db_session.flush()
        kwargs = {
            "tenant_id": quota.tenant_id,
            "workspace_id": "ws",
            "user_id": "user",
            "agent_id": "agent",
            "conversation_id": "conversation",
            "message_id": "message",
            "model_id": "claude-sonnet-4-20250514",
            "input_tokens": 100,
            "output_tokens": 50,
            "db": db_session,
        }

        await record_usage(**kwargs)
        await record_usage(**kwargs)
        # Prove the outer transaction remains usable after the unique-key
        # collision, rather than being left in PostgreSQL's aborted state.
        await db_session.flush()

        event_count = await db_session.scalar(
            select(func.count(UsageEventRow.id)).where(
                UsageEventRow.tenant_id == quota.tenant_id,
            )
        )
        await db_session.refresh(quota)
        assert event_count == 1
        assert quota.current_usage == 150


class TestTenantQuotas:
    @pytest.mark.asyncio
    async def test_quota_allows_within_limit(self, db_session):
        from cyrenza.billing.usage import check_tenant_quota
        from cyrenza.models import TenantQuotaRow

        quota = TenantQuotaRow(
            tenant_id="tenant-ok",
            monthly_token_limit=100_000,
            current_usage=50_000,
        )
        db_session.add(quota)
        await db_session.commit()

        # Should not raise
        await check_tenant_quota("tenant-ok", db_session)

    @pytest.mark.asyncio
    async def test_quota_blocks_over_limit(self, db_session):
        from fastapi import HTTPException

        from cyrenza.billing.usage import check_tenant_quota
        from cyrenza.models import TenantQuotaRow

        quota = TenantQuotaRow(
            tenant_id="tenant-exceeded",
            monthly_token_limit=100_000,
            current_usage=100_001,
        )
        db_session.add(quota)
        await db_session.commit()

        with pytest.raises(HTTPException) as exc_info:
            await check_tenant_quota("tenant-exceeded", db_session)
        assert exc_info.value.status_code == 429

    @pytest.mark.asyncio
    async def test_no_quota_row_allows_unlimited(self, db_session):
        from cyrenza.billing.usage import check_tenant_quota

        # No quota row exists for this tenant
        await check_tenant_quota("tenant-no-quota", db_session)
        # Should not raise

    @pytest.mark.asyncio
    async def test_expired_month_rolls_over_before_enforcement(self, db_session):
        from cyrenza.billing.usage import check_tenant_quota
        from cyrenza.models import TenantQuotaRow

        quota = TenantQuotaRow(
            tenant_id="tenant-new-month",
            monthly_token_limit=100_000,
            current_usage=100_001,
            period_start=datetime(2020, 1, 1, tzinfo=UTC),
            period_end=datetime(2020, 2, 1, tzinfo=UTC),
        )
        db_session.add(quota)
        await db_session.flush()

        await check_tenant_quota(quota.tenant_id, db_session)
        await db_session.refresh(quota)
        assert quota.current_usage == 0
        assert quota.period_start.day == 1
        assert quota.period_end is not None
        assert quota.period_end > quota.period_start

    @pytest.mark.asyncio
    async def test_usage_summary_aggregates(self, db_session):
        from cyrenza.billing.usage import get_usage_summary, record_usage

        tenant = "tenant-summary"
        for i in range(3):
            await record_usage(
                tenant_id=tenant, workspace_id="ws", user_id="u",
                agent_id=f"agent-{i}", conversation_id=None,
                message_id=f"fixture-summary-{i}",
                model_id="claude-sonnet-4-20250514",
                input_tokens=100, output_tokens=50, db=db_session,
            )

        summary = await get_usage_summary(tenant_id=tenant, workspace_id=None, db=db_session)

        assert summary.total_tokens == 450  # 3 * 150
        assert summary.total_events == 3
        assert len(summary.by_agent) == 3


@pytest.mark.asyncio
async def test_stripe_metering_uses_explicit_customer_and_checks_response(
    monkeypatch,
):
    import httpx

    from cyrenza.billing.usage import _report_to_stripe

    response = SimpleNamespace(raise_for_status=MagicMock())
    post = AsyncMock(return_value=response)

    class _Client:
        async def __aenter__(self):
            return SimpleNamespace(post=post)

        async def __aexit__(self, *_args):
            return None

    monkeypatch.setattr(httpx, "AsyncClient", _Client)
    await _report_to_stripe(
        stripe_customer_id="cus_authoritative",
        total_tokens=321,
        identifier="cyrenza_event",
        settings=SimpleNamespace(
            stripe_api_key="sk_test",
            stripe_meter_event_name="cyrenza_tokens",
        ),
    )

    request = post.await_args
    assert request.kwargs["data"]["payload[stripe_customer_id]"] == "cus_authoritative"
    assert request.kwargs["data"]["payload[value]"] == "321"
    assert request.kwargs["headers"]["Idempotency-Key"] == "cyrenza_event"
    response.raise_for_status.assert_called_once()


@pytest.mark.asyncio
async def test_stripe_customer_never_defaults_to_tenant_id(db_session):
    from cyrenza.billing.usage import _resolve_stripe_customer_id
    from cyrenza.models import TenantRow

    tenant = TenantRow(
        id="tenant-is-not-a-stripe-customer",
        name="Billing firm",
        slug="billing-firm",
        settings={},
    )
    db_session.add(tenant)
    await db_session.flush()
    assert await _resolve_stripe_customer_id(tenant.id, db_session) is None

    tenant.settings = {"billing": {"stripe_customer_id": "cus_mapped"}}
    await db_session.flush()
    assert await _resolve_stripe_customer_id(tenant.id, db_session) == "cus_mapped"
