"""Phase H Week 10 — UsageEventRow.source tagging + cost endpoint authority.

Locks the contract that:

  * ``record_async_work_usage`` writes a UsageEventRow with
    ``source='async_work'`` so the per-tenant async-cost endpoint can sum
    real billing instead of estimating from cycle count.
  * ``record_usage`` accepts and persists a ``source`` parameter, defaulting
    to ``"chat"`` for back-compat.
  * The ``/v1/admin/async-work/cost`` endpoint reports ``cost_source='billing'``
    once any tagged events exist for the tenant + window, with the actual
    cost matching the sum of the tagged rows; it falls back to
    ``cost_source='estimate'`` (cycles × $0.008) when no tagged rows exist.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from cyrenza.billing.usage import record_async_work_usage, record_usage
from cyrenza.matters import resolve_matter
from cyrenza.models import (
    AgentInitiativeDecisionRow,
    UsageEventRow,
)


# =============================================================================
# record_async_work_usage
# =============================================================================


@pytest.mark.asyncio
async def test_record_async_work_usage_writes_tagged_event(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )

    await record_async_work_usage(
        tenant_id="t1",
        matter_id=matter.id,
        role="sub_task",
        model_id="claude-haiku-4-5",
        input_tokens=2_400,
        output_tokens=350,
        db=db_session,
    )
    await db_session.commit()

    rows = (
        await db_session.execute(
            select(UsageEventRow).where(UsageEventRow.tenant_id == "t1")
        )
    ).scalars().all()
    assert len(rows) == 1
    row = rows[0]
    assert row.source == "async_work"
    assert row.event_type == "async_work"
    assert row.agent_id == "sub_task"
    assert row.input_tokens == 2_400
    assert row.output_tokens == 350
    assert row.total_tokens == 2_750
    assert row.cost_usd > 0  # pricing applied via model registry
    assert row.workspace_id is None
    assert row.user_id is None
    assert row.conversation_id is None
    assert row.metadata_["matter_id"] == matter.id
    assert row.metadata_["role"] == "sub_task"


@pytest.mark.asyncio
async def test_record_async_work_usage_skips_zero_token_call(db_session) -> None:
    """A no-token call (provider returned without usage block) doesn't
    write an empty row that would inflate the call count."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )

    await record_async_work_usage(
        tenant_id="t1", matter_id=matter.id, role="sub_task",
        model_id="claude-haiku-4-5",
        input_tokens=0, output_tokens=0,
        db=db_session,
    )
    await db_session.commit()

    n = (await db_session.execute(
        select(func.count()).select_from(UsageEventRow)
        .where(UsageEventRow.tenant_id == "t1")
    )).scalar()
    assert n == 0


@pytest.mark.asyncio
async def test_record_async_work_usage_swallows_pricing_failure(db_session) -> None:
    """A model that isn't in the pricing registry shouldn't break the
    cycle. Function logs + returns; no exception bubbles."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )

    # Use a model_id that the registry won't have priced. Should NOT raise.
    await record_async_work_usage(
        tenant_id="t1", matter_id=matter.id, role="sub_task",
        model_id="not-a-real-model-99",
        input_tokens=100, output_tokens=10,
        db=db_session,
    )
    # Note: deliberately no commit — if the helper raised, the test fails
    # before we get here.


# =============================================================================
# record_usage source parameter
# =============================================================================


@pytest.mark.asyncio
async def test_record_usage_default_source_is_chat(db_session) -> None:
    """Existing call sites pass no source kwarg — they tag as 'chat'."""
    await record_usage(
        tenant_id="t1", workspace_id="w1", user_id="u1", agent_id="a1",
        conversation_id="c1", model_id="claude-sonnet-4-6",
        input_tokens=500, output_tokens=120,
        db=db_session,
    )
    await db_session.commit()

    row = (await db_session.execute(
        select(UsageEventRow).where(UsageEventRow.tenant_id == "t1")
    )).scalar_one()
    assert row.source == "chat"


@pytest.mark.asyncio
async def test_record_usage_explicit_source_eval(db_session) -> None:
    """Eval harness can tag its calls so they don't pollute async-work
    cost reads."""
    await record_usage(
        tenant_id="t1", workspace_id="w1", user_id="u1", agent_id="a1",
        conversation_id="c1", model_id="claude-sonnet-4-6",
        input_tokens=500, output_tokens=120,
        db=db_session,
        source="eval",
    )
    await db_session.commit()

    row = (await db_session.execute(
        select(UsageEventRow).where(UsageEventRow.tenant_id == "t1")
    )).scalar_one()
    assert row.source == "eval"


# =============================================================================
# /v1/admin/async-work/cost — uses real billing when tagged rows exist
# =============================================================================


@pytest.mark.asyncio
async def test_cost_endpoint_uses_billing_when_tagged_rows_exist(
    test_client,
) -> None:
    """When async_work-tagged UsageEventRow rows exist in the window, the
    endpoint reports cost_source='billing' and actual_cost_usd matches
    the row sum."""
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        matter = await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="aurora", db=session,
        )
        # Two async_work usage events: $0.04 + $0.06 = $0.10
        for cost, model in [(0.04, "claude-haiku-4-5"), (0.06, "claude-haiku-4-5")]:
            session.add(UsageEventRow(
                tenant_id="test-tenant-456",
                event_type="async_work",
                agent_id="sub_task",
                model_id=model,
                input_tokens=2_000,
                output_tokens=300,
                total_tokens=2_300,
                cost_usd=cost,
                source="async_work",
                metadata_={"matter_id": matter.id, "role": "sub_task"},
            ))
        # And a chat-tagged event in the window — must NOT be summed.
        session.add(UsageEventRow(
            tenant_id="test-tenant-456",
            event_type="agent_run",
            agent_id="legal_litigation",
            model_id="claude-sonnet-4-6",
            input_tokens=10_000,
            output_tokens=2_000,
            total_tokens=12_000,
            cost_usd=1.50,
            source="chat",
        ))
        # Also seed an initiative_decisions row so cycles > 0.
        session.add(AgentInitiativeDecisionRow(
            id="d-1", tenant_id="test-tenant-456",
            matter_id=matter.id, trigger_kind="vault_upload",
            trigger_payload={}, work_done_summary="x",
            decision="silent_update", decision_reason="r",
        ))
        await session.commit()

    response = await test_client.get(
        "/v1/admin/async-work/cost", headers=auth_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["cost_source"] == "billing"
    assert body["actual_calls"] == 2
    assert body["actual_cost_usd"] == pytest.approx(0.10, abs=1e-6)
    assert body["actual_input_tokens"] == 4_000
    assert body["actual_output_tokens"] == 600
    # The chat row's $1.50 must NOT be summed in actual_cost_usd.
    assert body["actual_cost_usd"] < 1.0
    # Cycles still come from the audit log.
    assert body["cycles"] == 1


@pytest.mark.asyncio
async def test_cost_endpoint_falls_back_to_estimate_when_no_billing(
    test_client,
) -> None:
    """No async_work-tagged rows in the window → cost_source='estimate'
    and actual_cost_usd is 0; the legacy cycles × $0.008 estimate still
    populates."""
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        matter = await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="aurora", db=session,
        )
        for i in range(5):
            session.add(AgentInitiativeDecisionRow(
                id=f"d-{i}", tenant_id="test-tenant-456",
                matter_id=matter.id, trigger_kind="vault_upload",
                trigger_payload={}, work_done_summary="x",
                decision="silent_update", decision_reason="r",
            ))
        await session.commit()

    response = await test_client.get(
        "/v1/admin/async-work/cost", headers=auth_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["cost_source"] == "estimate"
    assert body["actual_calls"] == 0
    assert body["actual_cost_usd"] == 0.0
    assert body["cycles"] == 5
    assert body["estimated_cost_usd"] == 0.04  # 5 × 0.008


@pytest.mark.asyncio
async def test_cost_endpoint_isolates_tenants(test_client) -> None:
    """One tenant's async_work-tagged rows must not leak into another
    tenant's cost view. Multi-tenant safety."""
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        # Other tenant has spend.
        session.add(UsageEventRow(
            tenant_id="other-tenant-999",
            event_type="async_work",
            agent_id="sub_task",
            model_id="claude-haiku-4-5",
            input_tokens=10_000,
            output_tokens=1_000,
            total_tokens=11_000,
            cost_usd=99.00,
            source="async_work",
        ))
        await session.commit()

    response = await test_client.get(
        "/v1/admin/async-work/cost", headers=auth_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    # Auth is for test-tenant-456 — other tenant's $99 must not show.
    assert body["actual_cost_usd"] == 0.0
    assert body["actual_calls"] == 0


@pytest.mark.asyncio
async def test_cost_endpoint_respects_window_hours(test_client) -> None:
    """A row outside the window doesn't count toward actual_cost_usd."""
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        # Insert a row dated 30 days ago, then query window=24h.
        old = UsageEventRow(
            tenant_id="test-tenant-456",
            event_type="async_work",
            agent_id="sub_task",
            model_id="claude-haiku-4-5",
            input_tokens=1_000, output_tokens=100, total_tokens=1_100,
            cost_usd=0.05,
            source="async_work",
        )
        session.add(old)
        await session.flush()
        # Backdate
        old.created_at = datetime.now(timezone.utc) - timedelta(days=30)
        await session.commit()

    response = await test_client.get(
        "/v1/admin/async-work/cost?window_hours=24",
        headers=auth_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["actual_cost_usd"] == 0.0
    assert body["actual_calls"] == 0
    assert body["cost_source"] == "estimate"


@pytest.mark.asyncio
async def test_cost_endpoint_requires_admin(test_client) -> None:
    from tests.conftest import auth_headers

    response = await test_client.get(
        "/v1/admin/async-work/cost",
        headers=auth_headers(role="user"),
    )
    assert response.status_code in (401, 403)
