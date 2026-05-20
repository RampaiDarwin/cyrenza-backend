"""Phase B1 + B2 + B4 — observability dashboards.

Covers:
  * Failure-rate rollup job idempotency + 7d aggregation (B1).
  * Failure-rate 24h live read from tool_invocation_audit (B1).
  * Cost rollup per tenant with per-day, per-model breakdown (B2).
  * Watcher audit + hot-watcher flagging (B4).
  * One-screen tenant overview (Phase B exit criterion).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

# Force full model registration so Base.metadata.create_all() inside the
# db_session fixture actually creates every table we touch. Without this
# the test file fails when run in isolation (the fixture creates metadata
# *before* the test body imports models).
import cyrenza.models  # noqa: F401
from cyrenza.observability.rollups import (
    FAILURE_RATE_ALERT_PCT,
    FAILURE_RATE_WARN_PCT,
    WATCHER_HOT_THRESHOLD_7D,
    compute_cost_rollup,
    compute_failure_rates,
    compute_tenant_overview,
    compute_watcher_audit,
    rollup_audit_to_daily,
)


def _now() -> datetime:
    return datetime.now(UTC)


async def _seed_audit(
    db, *, tenant_id: str, agent_id: str | None, tool_name: str,
    outcome: str, hours_ago: float = 0.5,
):
    from cyrenza.models import ToolInvocationAuditRow

    db.add(ToolInvocationAuditRow(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        user_id="user-1",
        conversation_id=None,
        message_id=None,
        agent_id=agent_id,
        tool_name=tool_name,
        input_summary={},
        duration_ms=42,
        outcome=outcome,
        error=None,
        created_at=_now() - timedelta(hours=hours_ago),
    ))
    await db.flush()


async def _seed_usage(
    db, *, tenant_id: str, model_id: str, cost_usd: float,
    input_tokens: int = 100, output_tokens: int = 100,
    hours_ago: float = 1.0,
):
    from cyrenza.models import UsageEventRow

    db.add(UsageEventRow(
        tenant_id=tenant_id,
        workspace_id="ws-1",
        event_type="agent_run",
        user_id="user-1",
        agent_id="agent-1",
        conversation_id="conv-1",
        model_id=model_id,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=input_tokens + output_tokens,
        cost_usd=cost_usd,
        idempotency_key=str(uuid.uuid4())[:32],
        created_at=_now() - timedelta(hours=hours_ago),
    ))
    await db.flush()


async def _seed_tenant(db, tenant_id: str):
    from cyrenza.models import TenantRow
    db.add(TenantRow(
        id=tenant_id, name=tenant_id, slug=tenant_id, plan="starter",
    ))
    await db.flush()


# ---------------------------------------------------------------------------
# B1 — failure-rate dashboard
# ---------------------------------------------------------------------------


class TestFailureRateRollup:
    @pytest.mark.asyncio
    async def test_rollup_is_idempotent(self, db_session):
        """Running the rollup twice produces the same row counts."""
        await _seed_audit(
            db_session, tenant_id="t1", agent_id="cma-agent",
            tool_name="vault_search", outcome="ok",
        )
        await _seed_audit(
            db_session, tenant_id="t1", agent_id="cma-agent",
            tool_name="vault_search", outcome="hard_fail",
        )
        await _seed_audit(
            db_session, tenant_id="t1", agent_id="cma-agent",
            tool_name="vault_search", outcome="ok",
        )
        await db_session.commit()

        n1 = await rollup_audit_to_daily(db_session)
        n2 = await rollup_audit_to_daily(db_session)
        assert n1 == n2
        assert n1 == 1  # single (t1, cma-agent, vault_search, today) bucket

        from sqlalchemy import select

        from cyrenza.models import FailureRateDailyRow
        rows = (await db_session.execute(select(FailureRateDailyRow))).scalars().all()
        assert len(rows) == 1
        assert rows[0].total == 3
        assert rows[0].ok == 2
        assert rows[0].hard_fail == 1

    @pytest.mark.asyncio
    async def test_24h_window_status_classification(self, db_session):
        """Status is ok | warning | alert based on failure-rate bucket."""
        # Tenant A: 100 calls, 0 fails -> ok
        for _ in range(100):
            await _seed_audit(
                db_session, tenant_id="t-ok", agent_id="a", tool_name="tool-a",
                outcome="ok",
            )
        # Tenant B: 100 calls, 2 hard_fail -> warning (2% > 1%)
        for _ in range(98):
            await _seed_audit(
                db_session, tenant_id="t-warn", agent_id="a", tool_name="tool-a",
                outcome="ok",
            )
        for _ in range(2):
            await _seed_audit(
                db_session, tenant_id="t-warn", agent_id="a", tool_name="tool-a",
                outcome="hard_fail",
            )
        # Tenant C: 100 calls, 10 hard_fail -> alert (10% > 5%)
        for _ in range(90):
            await _seed_audit(
                db_session, tenant_id="t-alert", agent_id="a", tool_name="tool-a",
                outcome="ok",
            )
        for _ in range(10):
            await _seed_audit(
                db_session, tenant_id="t-alert", agent_id="a", tool_name="tool-a",
                outcome="hard_fail",
            )
        await db_session.commit()

        response = await compute_failure_rates(db_session, window="24h")
        by_tenant = {r.tenant_id: r for r in response.rows}
        assert by_tenant["t-ok"].status == "ok"
        assert by_tenant["t-ok"].failure_rate_pct == 0.0
        assert by_tenant["t-warn"].status == "warning"
        assert by_tenant["t-warn"].failure_rate_pct == pytest.approx(2.0)
        assert by_tenant["t-alert"].status == "alert"
        assert by_tenant["t-alert"].failure_rate_pct == pytest.approx(10.0)

    @pytest.mark.asyncio
    async def test_delegation_depth_exceeded_counts_as_failure(self, db_session):
        """The rarer delegation_depth_exceeded outcome still counts
        against failure rate (Tranche 7 semantics)."""
        await _seed_audit(
            db_session, tenant_id="t1", agent_id="a", tool_name="delegate_agent",
            outcome="delegation_depth_exceeded",
        )
        await _seed_audit(
            db_session, tenant_id="t1", agent_id="a", tool_name="delegate_agent",
            outcome="ok",
        )
        await db_session.commit()

        response = await compute_failure_rates(db_session, window="24h")
        row = response.rows[0]
        assert row.total == 2
        assert row.failed == 1
        assert row.failure_rate_pct == 50.0

    @pytest.mark.asyncio
    async def test_7d_window_reads_from_rollup_table(self, db_session):
        """The 7d path reads failure_rate_daily, not live audit rows."""
        # Seed a past-dated audit then roll it up. Then delete the audit
        # row to simulate the 48h sweep — the 7d view must still see it.
        await _seed_audit(
            db_session, tenant_id="t1", agent_id="a", tool_name="t",
            outcome="hard_fail", hours_ago=30,
        )
        await db_session.commit()
        await rollup_audit_to_daily(db_session)

        from sqlalchemy import delete as sql_delete

        from cyrenza.models import ToolInvocationAuditRow
        await db_session.execute(sql_delete(ToolInvocationAuditRow))
        await db_session.commit()

        response = await compute_failure_rates(db_session, window="7d")
        assert len(response.rows) == 1
        assert response.rows[0].failed == 1


# ---------------------------------------------------------------------------
# B2 — cost rollup
# ---------------------------------------------------------------------------


class TestCostRollup:
    @pytest.mark.asyncio
    async def test_cost_rollup_per_model_breakdown(self, db_session):
        await _seed_usage(
            db_session, tenant_id="t1",
            model_id="claude-opus-4-20250514", cost_usd=1.50,
            input_tokens=10000, output_tokens=5000, hours_ago=1.0,
        )
        await _seed_usage(
            db_session, tenant_id="t1",
            model_id="claude-haiku-4-5-20251001", cost_usd=0.03,
            input_tokens=5000, output_tokens=2000, hours_ago=2.0,
        )
        await db_session.commit()

        rollups = await compute_cost_rollup(db_session, tenant_id="t1", days=7)
        assert len(rollups) == 1
        r = rollups[0]
        assert r.tenant_id == "t1"
        assert r.total_cost_usd == pytest.approx(1.53, rel=1e-3)
        assert r.total_input_tokens == 15000
        assert r.total_output_tokens == 7000

        # Today bucket has both models.
        today_entry = r.daily_series[-1]
        models = {m.model_id: m for m in today_entry.by_model}
        assert "claude-opus-4-20250514" in models
        assert "claude-haiku-4-5-20251001" in models
        assert (
            models["claude-opus-4-20250514"].cost_usd
            > models["claude-haiku-4-5-20251001"].cost_usd * 10
        )

    @pytest.mark.asyncio
    async def test_cost_rollup_counts_tools_and_artifacts(self, db_session):
        from cyrenza.models import ArtifactRow

        await _seed_usage(
            db_session, tenant_id="t1", model_id="m", cost_usd=0.10,
        )
        await _seed_audit(
            db_session, tenant_id="t1", agent_id="a",
            tool_name="vault_search", outcome="ok",
        )
        await _seed_audit(
            db_session, tenant_id="t1", agent_id="a",
            tool_name="web_search", outcome="ok",
        )

        # Need a parent conversation to satisfy the FK on artifacts.
        from cyrenza.models import ConversationRow, TenantRow
        db_session.add(TenantRow(
            id="t1", name="t1", slug="t1", plan="starter",
        ))
        db_session.add(ConversationRow(
            id="conv-1", tenant_id="t1", workspace_id="ws-1",
            user_id="user-1", title="t",
        ))
        await db_session.flush()

        db_session.add(ArtifactRow(
            id="art-1", tenant_id="t1", conversation_id="conv-1",
            title="x", format="docx", storage_path="/tmp/x",
            review_status="passed",
        ))
        await db_session.commit()

        rollups = await compute_cost_rollup(db_session, tenant_id="t1", days=7)
        assert rollups[0].total_tool_invocations == 2
        assert rollups[0].total_artifacts == 1

    @pytest.mark.asyncio
    async def test_cost_rollup_all_tenants_view(self, db_session):
        """Omitting tenant_id returns rollups for every tenant with usage."""
        await _seed_usage(db_session, tenant_id="t1", model_id="m", cost_usd=0.5)
        await _seed_usage(db_session, tenant_id="t2", model_id="m", cost_usd=0.2)
        await db_session.commit()

        rollups = await compute_cost_rollup(db_session, tenant_id=None, days=7)
        assert {r.tenant_id for r in rollups} == {"t1", "t2"}


# ---------------------------------------------------------------------------
# B4 — watcher audit
# ---------------------------------------------------------------------------


class TestWatcherAudit:
    @pytest.mark.asyncio
    async def test_hot_watcher_flagged(self, db_session):
        """A watcher firing > 10x in 7 days is flagged 'hot'."""
        from cyrenza.models import AgentWatcherRow, WatcherFiringRow

        db_session.add(AgentWatcherRow(
            id="w-noisy", tenant_id="t1", workspace_id="ws",
            user_id="u1", agent_id="a", watcher_type="topic_change",
            label="Noisy Watcher", config={}, active=True,
        ))
        db_session.add(AgentWatcherRow(
            id="w-quiet", tenant_id="t1", workspace_id="ws",
            user_id="u1", agent_id="a", watcher_type="deadline",
            label="Quiet Watcher", config={}, active=True,
        ))
        await db_session.flush()

        # 15 firings for the noisy one, 2 for the quiet one.
        for _ in range(15):
            db_session.add(WatcherFiringRow(
                id=str(uuid.uuid4()),
                tenant_id="t1", watcher_id="w-noisy", user_id="u1",
                message="fired",
            ))
        for _ in range(2):
            db_session.add(WatcherFiringRow(
                id=str(uuid.uuid4()),
                tenant_id="t1", watcher_id="w-quiet", user_id="u1",
                message="fired",
            ))
        await db_session.commit()

        rows = await compute_watcher_audit(db_session, tenant_id="t1")
        by_id = {r.watcher_id: r for r in rows}
        assert by_id["w-noisy"].firing_count_7d == 15
        assert by_id["w-noisy"].flag == "hot"
        assert by_id["w-quiet"].firing_count_7d == 2
        assert by_id["w-quiet"].flag == "normal"
        assert WATCHER_HOT_THRESHOLD_7D == 10  # regression guard

    @pytest.mark.asyncio
    async def test_watcher_audit_sort_order(self, db_session):
        """Busiest watchers come first so operators triage them."""
        from cyrenza.models import AgentWatcherRow, WatcherFiringRow

        for wid, n in [("w-a", 3), ("w-b", 12), ("w-c", 7)]:
            db_session.add(AgentWatcherRow(
                id=wid, tenant_id="t1", workspace_id="ws", user_id="u1",
                agent_id="a", watcher_type="topic_change",
                label=wid, config={}, active=True,
            ))
            await db_session.flush()
            for _ in range(n):
                db_session.add(WatcherFiringRow(
                    id=str(uuid.uuid4()),
                    tenant_id="t1", watcher_id=wid, user_id="u1",
                    message="x",
                ))
        await db_session.commit()

        rows = await compute_watcher_audit(db_session, tenant_id="t1")
        assert [r.watcher_id for r in rows] == ["w-b", "w-c", "w-a"]


# ---------------------------------------------------------------------------
# Phase B exit criterion — one-screen overview.
# ---------------------------------------------------------------------------


class TestTenantOverview:
    @pytest.mark.asyncio
    async def test_overview_combines_all_signals(self, db_session):
        """The one-screen answer: failure rate + cost + watchers + artifact
        success, all in one response per tenant."""
        from cyrenza.models import (
            AgentWatcherRow,
            ArtifactRow,
            ConversationRow,
            WatcherFiringRow,
        )

        await _seed_tenant(db_session, "t-healthy")
        await _seed_tenant(db_session, "t-angry")

        # t-healthy: 100 ok calls, $1 cost, 1 passed artifact, no hot watchers.
        for _ in range(100):
            await _seed_audit(
                db_session, tenant_id="t-healthy", agent_id="a",
                tool_name="vault_search", outcome="ok",
            )
        await _seed_usage(
            db_session, tenant_id="t-healthy", model_id="m", cost_usd=1.0,
        )

        db_session.add(ConversationRow(
            id="c-healthy", tenant_id="t-healthy", workspace_id="ws-1",
            user_id="u1", title="t",
        ))
        await db_session.flush()
        db_session.add(ArtifactRow(
            id="art-good", tenant_id="t-healthy", conversation_id="c-healthy",
            title="x", format="docx", storage_path="/tmp/x",
            review_status="passed",
        ))

        # t-angry: 20 calls, 5 hard_fail (25% -> alert). $10 cost.
        # 1 hot watcher. 1 failed artifact.
        for _ in range(15):
            await _seed_audit(
                db_session, tenant_id="t-angry", agent_id="a",
                tool_name="vault_search", outcome="ok",
            )
        for _ in range(5):
            await _seed_audit(
                db_session, tenant_id="t-angry", agent_id="a",
                tool_name="vault_search", outcome="hard_fail",
            )
        await _seed_usage(
            db_session, tenant_id="t-angry", model_id="m", cost_usd=10.0,
        )

        db_session.add(AgentWatcherRow(
            id="w-hot", tenant_id="t-angry", workspace_id="ws",
            user_id="u1", agent_id="a", watcher_type="topic_change",
            label="Hot", config={}, active=True,
        ))
        await db_session.flush()
        for _ in range(15):
            db_session.add(WatcherFiringRow(
                id=str(uuid.uuid4()), tenant_id="t-angry",
                watcher_id="w-hot", user_id="u1", message="x",
            ))

        db_session.add(ConversationRow(
            id="c-angry", tenant_id="t-angry", workspace_id="ws-1",
            user_id="u1", title="t",
        ))
        await db_session.flush()
        db_session.add(ArtifactRow(
            id="art-bad", tenant_id="t-angry", conversation_id="c-angry",
            title="x", format="docx", storage_path="/tmp/x",
            review_status="failed",
        ))
        await db_session.commit()

        rows = await compute_tenant_overview(db_session)
        by_tid = {r.tenant_id: r for r in rows}

        assert by_tid["t-healthy"].failure_rate_status == "ok"
        assert by_tid["t-healthy"].failure_rate_24h_pct == 0.0
        assert by_tid["t-healthy"].cost_24h_usd == pytest.approx(1.0)
        assert by_tid["t-healthy"].hot_watchers == 0
        assert by_tid["t-healthy"].artifact_success_pct == 100.0

        assert by_tid["t-angry"].failure_rate_status == "alert"
        assert by_tid["t-angry"].failure_rate_24h_pct == pytest.approx(25.0)
        assert by_tid["t-angry"].cost_24h_usd == pytest.approx(10.0)
        assert by_tid["t-angry"].hot_watchers == 1
        assert by_tid["t-angry"].artifact_success_pct == 0.0


# ---------------------------------------------------------------------------
# Threshold regression guards — catch accidental threshold drift.
# ---------------------------------------------------------------------------


def test_failure_rate_thresholds_sane():
    assert 0.0 < FAILURE_RATE_WARN_PCT < FAILURE_RATE_ALERT_PCT < 100.0
    # Phase B exit criterion says "< 1% per tenant/agent/tool".
    # Warning should fire at or below that.
    assert FAILURE_RATE_WARN_PCT <= 1.0
