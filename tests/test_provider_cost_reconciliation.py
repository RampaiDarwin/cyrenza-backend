"""Captured rates, unknown costs, exact matching, no billing mutation."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from cyrenza.llm import usage
from cyrenza.llm.reconciliation import reconcile_provider_statement
from cyrenza.models import UsageEventRow
from cyrenza.security.ai_egress import validate_provider_pricing
from tests.test_provider_attempt_receipts import DECISION


def rate_card(*, includes_cache=True):
    # Deliberately fictional rates exercise arithmetic, not live vendor prices.
    return {
        "version": "test-rate-1", "source_reference": "test-contract", "currency": "USD",
        "input_includes_cache": includes_cache,
        "usd_per_unit": {"input_tokens": "0.000002", "output_tokens": "0.00001", "cache_read_tokens": "0.0000005", "cache_write_tokens": "0.000003"},
    }


@pytest.mark.parametrize("includes_cache,expected", [(True, "0.000500"), (False, "0.000700")])
def test_cache_semantics_are_explicit(includes_cache, expected):
    result = usage.estimate_provider_cost({
        "pricing": rate_card(includes_cache=includes_cache),
        "input_tokens": 200, "output_tokens": 20, "cache_read_tokens": 80, "cache_write_tokens": 20,
    })
    assert result["status"] == "estimated"
    assert Decimal(result["amount_usd"]) == Decimal(expected)


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-0.1", "1e999", True, 0.2, "0.0000000000001"])
def test_invalid_rates_fail_closed(bad):
    card = rate_card()
    card["usd_per_unit"]["input_tokens"] = bad
    with pytest.raises(ValueError):
        validate_provider_pricing({"model": card})


@pytest.mark.parametrize("amount", ["1e-999999999", "NaN", "Infinity", "-1", "1000000001", True])
def test_statement_amounts_are_bounded(amount):
    from cyrenza.llm.reconciliation import _amount

    with pytest.raises(ValueError):
        _amount(amount)


def test_missing_counters_and_rates_do_not_become_free_usage():
    assert usage.estimate_provider_cost({})["status"] == "unpriced"
    assert usage.estimate_provider_cost({"pricing": rate_card()})["status"] == "unknown_usage"
    card = rate_card()
    del card["usd_per_unit"]["cache_write_tokens"]
    assert usage.estimate_provider_cost({"pricing": card, "input_tokens": 10, "output_tokens": 1, "cache_read_tokens": 0, "cache_write_tokens": 4})["status"] == "unpriced_cache_usage"
    assert usage.estimate_provider_cost({"pricing": rate_card(), "input_tokens": 2, "output_tokens": 1, "cache_read_tokens": 4, "cache_write_tokens": 0})["status"] == "inconsistent_usage"


@pytest.mark.asyncio
async def test_rate_change_cannot_reprice_an_existing_attempt(receipt_store):
    decision = replace(DECISION, pricing={"model": rate_card()})
    attempt = await usage.begin_attempt(decision, "model")
    decision.pricing["model"]["usd_per_unit"]["input_tokens"] = "50"
    decision.pricing["model"]["version"] = "test-rate-2"
    await usage.finish_attempt(attempt, state="completed", usage=dict(input_tokens=200, output_tokens=20, cache_read_tokens=80, cache_write_tokens=20))
    async with receipt_store() as db:
        row = await db.get(UsageEventRow, attempt.id)
        assert row.metadata_["pricing"]["version"] == "test-rate-1"
        assert Decimal(row.metadata_["cost"]["amount_usd"]) == Decimal("0.000500")
        assert row.cost_usd == 0 and row.total_tokens == 0
    unknown = await usage.begin_attempt(decision, "different-model")
    await usage.finish_attempt(unknown, state="completed", usage=dict(requests=1))
    async with receipt_store() as db:
        assert (await db.get(UsageEventRow, unknown.id)).metadata_["cost"]["status"] == "unpriced"


@pytest.mark.asyncio
async def test_reconciliation_is_exact_tenant_scoped_and_read_only(receipt_store):
    priced = replace(DECISION, pricing={"search": {
        "version": "fictional-1", "source_reference": "test", "currency": "USD", "usd_per_unit": {"requests": "0.01"},
    }})
    ids = []
    for request_id in ("matched", "variance", None, "ambiguous", "ambiguous"):
        attempt = await usage.begin_attempt(priced, "search")
        ids.append(attempt.id)
        await usage.finish_attempt(attempt, state="completed", usage={"requests": 1}, provider_request_id=request_id)
    statement = {
        "schema_version": "provider-statement-v1", "tenant_id": "firm-1", "currency": "USD",
        "source_reference": "operator-supplied-test-statement",
        "lines": [{"provider": "openai", "provider_request_id": key, "amount_usd": value}
                  for key, value in (("matched", "0.01"), ("variance", "0.02"), ("ambiguous", "0.01"), ("extra", "0.05"))],
    }
    period = dict(start=datetime.now(UTC) - timedelta(days=1), end=datetime.now(UTC) + timedelta(days=1))
    async with receipt_store() as db:
        before = [(row.id, row.metadata_, row.cost_usd) for row in (await db.execute(select(UsageEventRow))).scalars()]
        report = await reconcile_provider_statement(db, tenant_id="firm-1", statement=statement, **period)
        assert not report["fully_matched"]
        assert report["statement_authenticity_verified"] is False
        assert report["status_counts"] == {"matched": 1, "variance": 1, "missing_request_id": 1, "ambiguous_receipts": 2}
        assert {entry["provider_request_id"] for entry in report["unmatched_statement_lines"]} == {"ambiguous", "extra"}
        assert before == [(row.id, row.metadata_, row.cost_usd) for row in (await db.execute(select(UsageEventRow))).scalars()]
        with pytest.raises(ValueError):
            await reconcile_provider_statement(db, tenant_id="firm-2", statement=statement, **period)
        other = await reconcile_provider_statement(db, tenant_id="firm-2", statement={**statement, "tenant_id": "firm-2"}, **period)
        assert other["entries"] == []
        statement["lines"].append(statement["lines"][0])
        with pytest.raises(ValueError, match="Duplicate"):
            await reconcile_provider_statement(db, tenant_id="firm-1", statement=statement, **period)


@pytest.mark.asyncio
async def test_org_billing_counts_exclude_operational_receipts(receipt_store):
    from types import SimpleNamespace

    from cyrenza.routers.org import org_billing_dashboard

    attempt = await usage.begin_attempt(DECISION, "model")
    await usage.finish_attempt(attempt, state="completed", usage=dict(input_tokens=100, output_tokens=30))
    async with receipt_store() as db:
        db.add(UsageEventRow(
            tenant_id="firm-1", event_type="agent_run", user_id="user-one", agent_id="assistant",
            input_tokens=10, output_tokens=20, total_tokens=30, cost_usd=0.01,
        ))
        await db.commit()
        report = await org_billing_dashboard(auth=SimpleNamespace(tenant_id="firm-1", role="owner"), session=db)
        assert report["tokens"]["used"] == 30
        assert report["by_user"] == [{"user_id": "user-one", "tokens": 30, "runs": 1}]
        assert report["by_agent"] == [{"agent_id": "assistant", "tokens": 30, "runs": 1}]
