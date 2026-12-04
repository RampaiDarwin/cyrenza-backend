"""Committed metering survives retries without duplicating external events."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from cyrenza.billing.usage import deliver_pending_metering, record_usage
from cyrenza.models import TenantRow, UsageEventRow


@pytest.fixture
def metering(monkeypatch):
    settings = SimpleNamespace(stripe_api_key="controlled-test-key", stripe_meter_event_name="controlled_tokens")
    monkeypatch.setattr("cyrenza.billing.usage.get_settings", lambda: settings)
    monkeypatch.setattr("cyrenza.billing.usage._get_model_pricing", lambda _: {"input": 0.01, "output": 0.01})
    send = AsyncMock()
    monkeypatch.setattr("cyrenza.billing.usage._report_to_stripe", send)
    return send, settings


async def record(db, *, message="metered-message"):
    await record_usage(tenant_id="metered-firm", workspace_id="ws", user_id="user",
        agent_id="assistant", conversation_id="conversation", message_id=message,
        model_id="controlled", input_tokens=10, output_tokens=5, db=db)


async def firm(db):
    db.add(TenantRow(id="metered-firm", name="Metered", slug="metered",
        settings={"billing": {"stripe_customer_id": "cus_controlled"}}))
    await db.commit()


@pytest.mark.asyncio
async def test_rollback_never_dispatches_usage(db_session, metering):
    send, _ = metering
    await firm(db_session)
    await record(db_session)
    send.assert_not_awaited()
    await db_session.rollback()
    assert await deliver_pending_metering(db_session) == 0
    send.assert_not_awaited()


@pytest.mark.asyncio
async def test_failed_delivery_retries_exact_committed_payload(db_session, metering):
    send, _ = metering
    await firm(db_session)
    await record(db_session)
    await db_session.commit()
    send.side_effect = TimeoutError("controlled ambiguous delivery")
    assert await deliver_pending_metering(db_session) == 0
    first = send.await_args.kwargs
    event = await db_session.scalar(select(UsageEventRow))
    assert event.metadata_["stripe_metering"]["state"] == "pending"
    # Retries inside backoff do not send.
    assert await deliver_pending_metering(db_session) == 0
    assert send.await_count == 1
    event = await db_session.scalar(select(UsageEventRow))
    metadata = dict(event.metadata_)
    delivery = dict(metadata["stripe_metering"])
    delivery["next_attempt_at"] = (datetime.now(UTC)-timedelta(seconds=1)).isoformat()
    metadata["stripe_metering"] = delivery
    event.metadata_ = metadata
    await db_session.commit()
    send.side_effect = None
    assert await deliver_pending_metering(db_session) == 1
    assert send.await_args.kwargs == first
    assert await deliver_pending_metering(db_session) == 0
    assert send.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["too_old", "credentials"])
async def test_uncertain_old_or_differently_routed_delivery_requires_reconciliation(db_session, metering, change):
    send, settings = metering
    await firm(db_session)
    await record(db_session)
    event = await db_session.scalar(select(UsageEventRow))
    if change == "too_old":
        event.created_at = datetime.now(UTC)-timedelta(hours=24)
    else:
        settings.stripe_api_key = "different-account-or-key"
    await db_session.commit()
    assert await deliver_pending_metering(db_session) == 0
    send.assert_not_awaited()
    await db_session.refresh(event)
    assert event.metadata_["stripe_metering"]["state"] == "reconciliation_required"


@pytest.mark.asyncio
async def test_billing_refuses_missing_identity_and_changed_replay(db_session, metering):
    await firm(db_session)
    with pytest.raises(ValueError, match="stable"):
        await record(db_session, message=None)
    await record(db_session)
    await db_session.commit()
    with pytest.raises(ValueError, match="differs"):
        await record_usage(tenant_id="metered-firm", workspace_id="ws", user_id="user",
            agent_id="assistant", conversation_id="conversation", message_id="metered-message",
            model_id="controlled", input_tokens=999, output_tokens=5, db=db_session)
