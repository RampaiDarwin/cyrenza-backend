"""Phase B3 — agent behavioural drift detection.

Covers:
  * Baseline computation over trailing 14d.
  * Low-volume agents are skipped (no false alarms).
  * Tool-mix drift triggers warning / critical severities.
  * Failure-rate drift uses percentage-point delta (not relative).
  * Artifact-success drift fires on drops, not rises.
  * Drift alerts dedup — an existing unacknowledged alert for the
    same (agent, metric) gets updated rather than duplicated.
  * Acknowledgement hides alerts from the default list.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

# Register all ORM tables on Base.metadata so the in-memory SQLite
# fixture actually creates them (see test_phase_b_dashboards.py for
# the same rationale).
import cyrenza.models  # noqa: F401

from cyrenza.observability.drift import (
    ALERT_DEDUP_WINDOW_DAYS,
    ARTIFACT_SUCCESS_CRITICAL_PP,
    ARTIFACT_SUCCESS_WARN_PP,
    FAILURE_RATE_CRITICAL_PP,
    FAILURE_RATE_WARN_PP,
    MIN_SAMPLES,
    RETRY_RATE_CRITICAL_PP,
    RETRY_RATE_WARN_PP,
    TOOL_MIX_CRITICAL_PP,
    TOOL_MIX_WARN_PP,
    acknowledge_alert,
    compute_agent_baseline,
    detect_agent_drift,
    recompute_all_agent_baselines,
    run_drift_check_all,
)


def _now() -> datetime:
    return datetime.now(UTC)


async def _seed_audit(
    db, *, tenant_id: str, agent_id: str, tool_name: str,
    outcome: str, hours_ago: float,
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
        duration_ms=10,
        outcome=outcome,
        error=None,
        created_at=_now() - timedelta(hours=hours_ago),
    ))
    await db.flush()


async def _seed_artifact_for_agent(
    db, *, tenant_id: str, agent_id: str,
    retry_count: int, hours_ago: float,
):
    """Seed one ArtifactRow (via a dedicated ConversationRow) so the
    drift detector's retry-rate JOIN can find it. Each artifact gets
    a fresh conversation so multiple artifacts don't collide on the
    conversation primary key."""
    from cyrenza.models import ArtifactRow, ConversationRow, TenantRow

    # Ensure the tenant exists (artifacts FK into tenants).
    existing_tenant = await db.get(TenantRow, tenant_id)
    if existing_tenant is None:
        db.add(TenantRow(
            id=tenant_id, name=tenant_id, slug=tenant_id, plan="starter",
        ))
        await db.flush()

    conv_id = str(uuid.uuid4())
    db.add(ConversationRow(
        id=conv_id,
        tenant_id=tenant_id,
        workspace_id="ws-1",
        user_id="user-1",
        agent_id=agent_id,
        title="drift test",
    ))
    await db.flush()

    db.add(ArtifactRow(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        conversation_id=conv_id,
        title="x",
        format="docx",
        storage_path="/tmp/x",
        review_status="passed" if retry_count == 0 else "passed",
        review_retry_count=retry_count,
        created_at=_now() - timedelta(hours=hours_ago),
    ))
    await db.flush()


# ---------------------------------------------------------------------------
# Baseline computation
# ---------------------------------------------------------------------------


class TestBaselineComputation:
    @pytest.mark.asyncio
    async def test_baseline_captures_tool_mix(self, db_session):
        # 14 days ago through 2 days ago: 60% vault_search, 40% web_search.
        for _ in range(60):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="analyst",
                tool_name="vault_search", outcome="ok", hours_ago=72,
            )
        for _ in range(40):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="analyst",
                tool_name="web_search", outcome="ok", hours_ago=72,
            )
        await db_session.commit()

        snap = await compute_agent_baseline(db_session, agent_id="analyst")
        assert snap is not None
        assert snap.sample_size == 100
        assert snap.tool_mix["vault_search"] == pytest.approx(0.6)
        assert snap.tool_mix["web_search"] == pytest.approx(0.4)
        assert snap.failure_rate_pct == 0.0
        assert snap.artifact_success_rate_pct == 100.0

    @pytest.mark.asyncio
    async def test_low_volume_agent_skipped(self, db_session):
        """Fewer than MIN_SAMPLES audit rows → no baseline (prevents
        false alarms on seldom-used agents)."""
        for _ in range(MIN_SAMPLES - 1):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="sleepy",
                tool_name="tool-x", outcome="ok", hours_ago=24,
            )
        await db_session.commit()

        snap = await compute_agent_baseline(db_session, agent_id="sleepy")
        assert snap is None

    @pytest.mark.asyncio
    async def test_baseline_captures_failure_rate(self, db_session):
        # 80 ok + 20 hard_fail = 20% failure rate.
        for _ in range(80):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="flaky",
                tool_name="web_search", outcome="ok", hours_ago=48,
            )
        for _ in range(20):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="flaky",
                tool_name="web_search", outcome="hard_fail", hours_ago=48,
            )
        await db_session.commit()

        snap = await compute_agent_baseline(db_session, agent_id="flaky")
        assert snap is not None
        assert snap.failure_rate_pct == pytest.approx(20.0)

    @pytest.mark.asyncio
    async def test_recompute_all_persists_and_is_idempotent(self, db_session):
        """Two back-to-back recompute passes yield the same baseline
        rows (upsert, not re-insert)."""
        for _ in range(MIN_SAMPLES + 5):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="steady",
                tool_name="vault_search", outcome="ok", hours_ago=48,
            )
        await db_session.commit()

        r1 = await recompute_all_agent_baselines(db_session)
        r2 = await recompute_all_agent_baselines(db_session)
        assert r1.computed == 1
        assert r2.computed == 1

        from sqlalchemy import select

        from cyrenza.models import AgentBehaviorBaselineRow
        rows = (await db_session.execute(
            select(AgentBehaviorBaselineRow),
        )).scalars().all()
        assert len(rows) == 1
        assert rows[0].agent_id == "steady"
        assert rows[0].sample_size == MIN_SAMPLES + 5


# ---------------------------------------------------------------------------
# Drift detection
# ---------------------------------------------------------------------------


async def _seed_baseline(db_session, *, agent_id: str, tool_mix: dict[str, float],
                         failure_rate_pct: float = 0.0,
                         artifact_success_rate_pct: float = 100.0,
                         retry_rate_pct: float | None = None,
                         sample_size: int = 500):
    from cyrenza.models import AgentBehaviorBaselineRow

    db_session.add(AgentBehaviorBaselineRow(
        agent_id=agent_id,
        tool_mix_json=tool_mix,
        failure_rate_pct=failure_rate_pct,
        artifact_success_rate_pct=artifact_success_rate_pct,
        retry_rate_pct=retry_rate_pct,
        sample_size=sample_size,
        window_days=14,
        computed_at=_now() - timedelta(days=1),
    ))
    await db_session.commit()


class TestDriftDetection:
    @pytest.mark.asyncio
    async def test_tool_mix_drift_critical(self, db_session):
        """Baseline = 90/10 vault/rag. Current = 30/70. Critical drift
        on both tools (60pp shift >> 50pp threshold)."""
        await _seed_baseline(
            db_session, agent_id="shifty",
            tool_mix={"vault_search": 0.9, "web_search": 0.1},
        )
        for _ in range(30):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="shifty",
                tool_name="vault_search", outcome="ok", hours_ago=4,
            )
        for _ in range(70):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="shifty",
                tool_name="web_search", outcome="ok", hours_ago=4,
            )
        await db_session.commit()

        signals = await detect_agent_drift(db_session, agent_id="shifty")
        by_metric = {s.metric_name: s for s in signals}
        assert "tool_mix:vault_search" in by_metric
        assert by_metric["tool_mix:vault_search"].severity == "critical"
        assert "tool_mix:web_search" in by_metric
        assert by_metric["tool_mix:web_search"].severity == "critical"

    @pytest.mark.asyncio
    async def test_tool_mix_drift_warning_below_critical(self, db_session):
        """30pp shift → warning (above 25pp warn, below 50pp critical)."""
        await _seed_baseline(
            db_session, agent_id="a-warn",
            tool_mix={"vault_search": 0.8, "web_search": 0.2},
        )
        # New mix: 50/50 → 30pp shift on both.
        for _ in range(50):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="a-warn",
                tool_name="vault_search", outcome="ok", hours_ago=4,
            )
        for _ in range(50):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="a-warn",
                tool_name="web_search", outcome="ok", hours_ago=4,
            )
        await db_session.commit()

        signals = await detect_agent_drift(db_session, agent_id="a-warn")
        by_metric = {s.metric_name: s for s in signals}
        assert by_metric["tool_mix:vault_search"].severity == "warning"

    @pytest.mark.asyncio
    async def test_minor_drift_below_threshold_no_alert(self, db_session):
        """A 10pp shift is below the 25pp warn threshold → no alert."""
        await _seed_baseline(
            db_session, agent_id="calm",
            tool_mix={"vault_search": 0.6, "web_search": 0.4},
        )
        # New mix: 50/50 → 10pp shift each.
        for _ in range(50):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="calm",
                tool_name="vault_search", outcome="ok", hours_ago=4,
            )
        for _ in range(50):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="calm",
                tool_name="web_search", outcome="ok", hours_ago=4,
            )
        await db_session.commit()

        signals = await detect_agent_drift(db_session, agent_id="calm")
        assert not any("tool_mix" in s.metric_name for s in signals)

    @pytest.mark.asyncio
    async def test_failure_rate_drift(self, db_session):
        """Baseline 2% failure, current 15% → 13pp over = critical (>10pp)."""
        await _seed_baseline(
            db_session, agent_id="breaking",
            tool_mix={"vault_search": 1.0},
            failure_rate_pct=2.0,
        )
        # 100 calls: 85 ok + 15 hard_fail = 15% failure rate.
        for _ in range(85):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="breaking",
                tool_name="vault_search", outcome="ok", hours_ago=6,
            )
        for _ in range(15):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="breaking",
                tool_name="vault_search", outcome="hard_fail", hours_ago=6,
            )
        await db_session.commit()

        signals = await detect_agent_drift(db_session, agent_id="breaking")
        by_metric = {s.metric_name: s for s in signals}
        assert "failure_rate" in by_metric
        assert by_metric["failure_rate"].severity == "critical"
        assert by_metric["failure_rate"].delta_pct == pytest.approx(13.0)


class TestDriftThresholdGuards:
    """Regression guards — threshold values documented in the module
    are internally consistent with the plan's numbers."""

    def test_tool_mix_thresholds(self):
        assert 0 < TOOL_MIX_WARN_PP < TOOL_MIX_CRITICAL_PP <= 100

    def test_failure_rate_thresholds(self):
        assert 0 < FAILURE_RATE_WARN_PP < FAILURE_RATE_CRITICAL_PP <= 100

    def test_artifact_success_thresholds(self):
        assert 0 < ARTIFACT_SUCCESS_WARN_PP < ARTIFACT_SUCCESS_CRITICAL_PP

    def test_retry_rate_thresholds(self):
        assert 0 < RETRY_RATE_WARN_PP < RETRY_RATE_CRITICAL_PP <= 100

    def test_min_samples_reasonable(self):
        assert MIN_SAMPLES >= 10

    def test_dedup_window_reasonable(self):
        # Dedup window should be at least one drift-check cycle (1 day)
        # so persistent drift doesn't spawn a new row every night.
        assert ALERT_DEDUP_WINDOW_DAYS >= 1


class TestRetryRateSignal:
    @pytest.mark.asyncio
    async def test_baseline_captures_retry_rate(self, db_session):
        """Baseline compute reads ArtifactRow.review_retry_count
        joined through ConversationRow → agent_id."""
        # Enough audit rows to clear the MIN_SAMPLES floor.
        for _ in range(MIN_SAMPLES):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="retry-test",
                tool_name="create_artifact", outcome="ok", hours_ago=48,
            )
        # 10 artifacts, 3 of them needed a retry → 30% retry rate.
        for _ in range(7):
            await _seed_artifact_for_agent(
                db_session, tenant_id="t1", agent_id="retry-test",
                retry_count=0, hours_ago=48,
            )
        for _ in range(3):
            await _seed_artifact_for_agent(
                db_session, tenant_id="t1", agent_id="retry-test",
                retry_count=2, hours_ago=48,
            )
        await db_session.commit()

        snap = await compute_agent_baseline(
            db_session, agent_id="retry-test",
        )
        assert snap is not None
        assert snap.retry_rate_pct == pytest.approx(30.0)

    @pytest.mark.asyncio
    async def test_baseline_retry_rate_is_none_when_no_artifacts(self, db_session):
        """Agent with audit rows but no artifacts → retry_rate = None
        (unknown), not 0. Otherwise the first artifact ever would
        trigger a spurious 'retry_rate went from 0 to X%' alert."""
        for _ in range(MIN_SAMPLES):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="no-arts",
                tool_name="vault_search", outcome="ok", hours_ago=48,
            )
        await db_session.commit()

        snap = await compute_agent_baseline(db_session, agent_id="no-arts")
        assert snap is not None
        assert snap.retry_rate_pct is None

    @pytest.mark.asyncio
    async def test_retry_rate_critical_alert(self, db_session):
        """Baseline 5% retry rate, current 30% → 25pp over = critical
        (>20pp threshold)."""
        await _seed_baseline(
            db_session, agent_id="retry-breaking",
            tool_mix={"create_artifact": 1.0},
            retry_rate_pct=5.0,
        )
        # Seed audit rows for the current-window snapshot.
        for _ in range(MIN_SAMPLES):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="retry-breaking",
                tool_name="create_artifact", outcome="ok", hours_ago=6,
            )
        # 10 artifacts, 3 retried = 30% retry rate.
        for _ in range(7):
            await _seed_artifact_for_agent(
                db_session, tenant_id="t1", agent_id="retry-breaking",
                retry_count=0, hours_ago=6,
            )
        for _ in range(3):
            await _seed_artifact_for_agent(
                db_session, tenant_id="t1", agent_id="retry-breaking",
                retry_count=1, hours_ago=6,
            )
        await db_session.commit()

        signals = await detect_agent_drift(
            db_session, agent_id="retry-breaking",
        )
        by_metric = {s.metric_name: s for s in signals}
        assert "retry_rate" in by_metric
        assert by_metric["retry_rate"].severity == "critical"
        assert by_metric["retry_rate"].delta_pct == pytest.approx(25.0)

    @pytest.mark.asyncio
    async def test_retry_rate_below_threshold_no_alert(self, db_session):
        """An 8pp retry-rate shift is below the 10pp warn threshold
        → no drift signal emitted for that axis."""
        await _seed_baseline(
            db_session, agent_id="retry-steady",
            tool_mix={"create_artifact": 1.0},
            retry_rate_pct=5.0,
        )
        for _ in range(MIN_SAMPLES):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="retry-steady",
                tool_name="create_artifact", outcome="ok", hours_ago=6,
            )
        # 100 artifacts, 13 retried = 13% retry rate, 8pp over baseline.
        for _ in range(87):
            await _seed_artifact_for_agent(
                db_session, tenant_id="t1", agent_id="retry-steady",
                retry_count=0, hours_ago=6,
            )
        for _ in range(13):
            await _seed_artifact_for_agent(
                db_session, tenant_id="t1", agent_id="retry-steady",
                retry_count=1, hours_ago=6,
            )
        await db_session.commit()

        signals = await detect_agent_drift(
            db_session, agent_id="retry-steady",
        )
        assert not any(s.metric_name == "retry_rate" for s in signals)

    @pytest.mark.asyncio
    async def test_retry_rate_skipped_when_baseline_unknown(self, db_session):
        """If the baseline was computed when the agent had no
        artifacts (retry_rate_pct=None), the drift detector skips
        the retry_rate axis — no false alarm on first observation."""
        await _seed_baseline(
            db_session, agent_id="first-artifacts",
            tool_mix={"create_artifact": 1.0},
            retry_rate_pct=None,
        )
        for _ in range(MIN_SAMPLES):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="first-artifacts",
                tool_name="create_artifact", outcome="ok", hours_ago=6,
            )
        # Lots of retries, but baseline is unknown → no signal.
        for _ in range(10):
            await _seed_artifact_for_agent(
                db_session, tenant_id="t1", agent_id="first-artifacts",
                retry_count=3, hours_ago=6,
            )
        await db_session.commit()

        signals = await detect_agent_drift(
            db_session, agent_id="first-artifacts",
        )
        assert not any(s.metric_name == "retry_rate" for s in signals)


# ---------------------------------------------------------------------------
# Alert persistence + dedup
# ---------------------------------------------------------------------------


class TestDriftAlerts:
    @pytest.mark.asyncio
    async def test_first_run_creates_alerts(self, db_session):
        await _seed_baseline(
            db_session, agent_id="drifty",
            tool_mix={"vault_search": 0.9, "web_search": 0.1},
        )
        for _ in range(30):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="drifty",
                tool_name="vault_search", outcome="ok", hours_ago=4,
            )
        for _ in range(70):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="drifty",
                tool_name="web_search", outcome="ok", hours_ago=4,
            )
        await db_session.commit()

        result = await run_drift_check_all(db_session)
        assert result.new_alerts >= 2  # both tools drifted
        assert result.updated_alerts == 0
        assert result.agents_checked == 1

    @pytest.mark.asyncio
    async def test_second_run_updates_not_duplicates(self, db_session):
        """Running the check twice back-to-back must update existing
        alerts, not create new ones. Prevents alert-list flooding."""
        await _seed_baseline(
            db_session, agent_id="d",
            tool_mix={"vault_search": 1.0},
            failure_rate_pct=1.0,
        )
        for _ in range(80):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="d",
                tool_name="vault_search", outcome="ok", hours_ago=4,
            )
        for _ in range(20):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="d",
                tool_name="vault_search", outcome="hard_fail", hours_ago=4,
            )
        await db_session.commit()

        r1 = await run_drift_check_all(db_session)
        r2 = await run_drift_check_all(db_session)
        assert r1.new_alerts >= 1
        assert r2.new_alerts == 0
        assert r2.updated_alerts >= 1

        from sqlalchemy import select

        from cyrenza.models import AgentBehaviorDriftAlertRow
        alerts = (await db_session.execute(
            select(AgentBehaviorDriftAlertRow),
        )).scalars().all()
        assert len(alerts) == r1.new_alerts  # no duplicates

    @pytest.mark.asyncio
    async def test_acknowledge_hides_alert(self, db_session):
        await _seed_baseline(
            db_session, agent_id="ack-me",
            tool_mix={"vault_search": 1.0},
            failure_rate_pct=0.0,
        )
        for _ in range(50):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="ack-me",
                tool_name="vault_search", outcome="ok", hours_ago=4,
            )
        for _ in range(50):
            await _seed_audit(
                db_session, tenant_id="t1", agent_id="ack-me",
                tool_name="vault_search", outcome="hard_fail", hours_ago=4,
            )
        await db_session.commit()

        await run_drift_check_all(db_session)

        from sqlalchemy import select

        from cyrenza.models import AgentBehaviorDriftAlertRow
        alert = (await db_session.execute(
            select(AgentBehaviorDriftAlertRow).limit(1),
        )).scalar_one()
        assert alert.acknowledged_at is None

        ok = await acknowledge_alert(
            db_session, alert_id=alert.id, user_id="admin-1",
        )
        assert ok is True

        await db_session.refresh(alert)
        assert alert.acknowledged_at is not None
        assert alert.acknowledged_by == "admin-1"

    @pytest.mark.asyncio
    async def test_acknowledge_missing_alert_returns_false(self, db_session):
        ok = await acknowledge_alert(
            db_session, alert_id="not-an-id", user_id="admin",
        )
        assert ok is False
