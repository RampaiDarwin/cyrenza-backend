"""Deployed paid dispatch accounts for both completed and in-flight work."""
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from cyrenza.llm import usage
from cyrenza.models import UsageEventRow
from tests.test_provider_attempt_receipts import DECISION

PRICED = replace(DECISION,pricing={"search":{
    "version":"controlled-1","source_reference":"controlled-test-rate","currency":"USD",
    "usd_per_unit":{"requests":"0.60"},
}})


@pytest.fixture
def deployed_spend(monkeypatch):
    monkeypatch.setattr(usage,"get_settings",lambda:SimpleNamespace(environment="production",tenant_daily_spend_usd_default=1.0))


@pytest.mark.asyncio
async def test_inflight_and_unknown_old_attempts_keep_capacity_reserved(receipt_store,deployed_spend):
    attempt = await usage.begin_attempt(PRICED,"search",reservation_units={"requests":1})
    with pytest.raises(usage.ProviderBudgetExceededError):
        await usage.begin_attempt(PRICED,"search",reservation_units={"requests":1})
    await usage.finish_attempt(attempt,state="interrupted")
    async with receipt_store() as db:
        row=await db.get(UsageEventRow,attempt.id)
        row.created_at=datetime.now(UTC)-timedelta(days=2)
        await db.commit()
    with pytest.raises(usage.ProviderBudgetExceededError):
        await usage.begin_attempt(PRICED,"search",reservation_units={"requests":1})


@pytest.mark.asyncio
async def test_settlement_releases_only_reported_unused_capacity(receipt_store,deployed_spend):
    cheaper = replace(PRICED,pricing={"search":{**PRICED.pricing["search"],"usd_per_unit":{"requests":"0.20"}}})
    first=await usage.begin_attempt(cheaper,"search",reservation_units={"requests":4})
    await usage.finish_attempt(first,state="completed",usage={"requests":1})
    second=await usage.begin_attempt(PRICED,"search",reservation_units={"requests":1})
    assert second is not None
    async with receipt_store() as db:
        events=list((await db.scalars(select(UsageEventRow))).all())
        assert len(events)==2
        assert all(row.cost_usd==0 and row.total_tokens==0 for row in events)


@pytest.mark.asyncio
async def test_missing_rates_or_usage_bound_blocks_before_receipt(receipt_store,deployed_spend):
    with pytest.raises(usage.ProviderAccountingUnavailableError):
        await usage.begin_attempt(DECISION,"unknown",reservation_units={"requests":1})
    with pytest.raises(usage.ProviderAccountingUnavailableError):
        await usage.begin_attempt(PRICED,"search")
    async with receipt_store() as db:
        assert list((await db.scalars(select(UsageEventRow))).all())==[]


@pytest.mark.asyncio
async def test_previous_unbounded_attempt_is_not_assumed_free(receipt_store,monkeypatch):
    await usage.begin_attempt(DECISION,"unknown")
    monkeypatch.setattr(usage,"get_settings",lambda:SimpleNamespace(environment="production",tenant_daily_spend_usd_default=1.0))
    with pytest.raises(usage.ProviderAccountingUnavailableError,match="reconciliation"):
        await usage.begin_attempt(PRICED,"search",reservation_units={"requests":1})
