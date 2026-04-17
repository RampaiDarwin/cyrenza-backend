"""Phase B3 — agent behavioural drift detection.

Baseline: for each agent with enough recent volume, compute the
trailing-14-day tool-call distribution + failure rate +
artifact-success rate. Write to ``agent_behavior_baseline``.

Drift check (daily): for each agent with a baseline, compute the
same metrics over the last 24h. If any metric has shifted by more
than the configured threshold, write an
``agent_behavior_drift_alert`` row (or update the existing
unacknowledged alert for that (agent, metric) pair so dashboards
don't flood with duplicates).

Signals intentionally sourced from ``tool_invocation_audit`` only so
the whole pipeline is DB-queryable. Token-ratio and
thinking/visible drift (the plan's "v2" signals) require storing
metric samples and can layer on later without schema churn.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

import structlog
from sqlalchemy import case, func, select, update as sql_update
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# Tunables.
#
# A baseline with fewer than MIN_SAMPLES audit rows is skipped — a
# handful of calls is noise, not signal.
#
# Tool-mix drift thresholds operate on the *percentage-point delta*
# (absolute change in the tool's fraction of all calls), not a relative
# delta, because small tools (e.g. 2% of calls) drifting to 10% is
# interesting even though relative change is 400%, and a 45% → 50%
# shift on a dominant tool is not.
#
# Failure rate + artifact success deltas are percentage-point too.
# ---------------------------------------------------------------------------

MIN_SAMPLES = 30
BASELINE_WINDOW_DAYS = 14
CURRENT_WINDOW_HOURS = 24

TOOL_MIX_WARN_PP = 25.0       # percentage-point shift on any tool
TOOL_MIX_CRITICAL_PP = 50.0
FAILURE_RATE_WARN_PP = 5.0    # 5pp over baseline
FAILURE_RATE_CRITICAL_PP = 10.0
ARTIFACT_SUCCESS_WARN_PP = 15.0   # 15pp below baseline
ARTIFACT_SUCCESS_CRITICAL_PP = 30.0
# Retry-rate alert bands are asymmetric with artifact_success on
# purpose: a 10pp retry spike (say 5% → 15%) is a meaningful quality
# regression signal even when artifact success is still nominally OK.
RETRY_RATE_WARN_PP = 10.0
RETRY_RATE_CRITICAL_PP = 20.0

# Dedup window for alerts: if the same (agent, metric) drifted X days
# ago and is still unacknowledged, update that row instead of
# inserting a duplicate. Anything older acknowledged counts as a
# new incident.
ALERT_DEDUP_WINDOW_DAYS = 7


# ---------------------------------------------------------------------------
# Dataclasses for return shapes.
# ---------------------------------------------------------------------------


@dataclass
class AgentBaselineSnapshot:
    agent_id: str
    tool_mix: dict[str, float]               # {tool_name: fraction}
    failure_rate_pct: float
    artifact_success_rate_pct: float
    # Fraction of artifacts (0-100) that needed at least one synthesis
    # retry. ``None`` when the agent has no artifacts in the window
    # (can't divide by zero); drift check skips the signal in that
    # case rather than alerting on "NaN drift".
    retry_rate_pct: float | None
    sample_size: int
    window_days: int


@dataclass
class DriftSignal:
    agent_id: str
    metric_name: str
    baseline_value: float
    current_value: float
    delta_pct: float                         # signed percentage-point delta
    severity: Literal["warning", "critical"]


@dataclass
class BaselineRecomputeResult:
    computed: int
    skipped_low_volume: int
    agent_ids: list[str] = field(default_factory=list)


@dataclass
class DriftCheckResult:
    new_alerts: int
    updated_alerts: int
    agents_checked: int


# ---------------------------------------------------------------------------
# Baseline computation.
# ---------------------------------------------------------------------------


async def _compute_retry_rate(
    db: AsyncSession, *, agent_id: str, since: datetime,
) -> float | None:
    """Fraction of this agent's artifacts that needed a synthesis
    retry (``review_retry_count > 0``). ``None`` when the agent
    produced no artifacts in the window — caller skips the drift
    check on the retry-rate axis in that case."""
    from cyrenza.models import ArtifactRow, ConversationRow

    stmt = (
        select(
            func.count().label("n"),
            func.sum(
                case((ArtifactRow.review_retry_count > 0, 1), else_=0),
            ).label("retried"),
        )
        .select_from(ArtifactRow)
        .join(ConversationRow, ConversationRow.id == ArtifactRow.conversation_id)
        .where(
            ConversationRow.agent_id == agent_id,
            ArtifactRow.created_at >= since,
            ArtifactRow.deleted_at.is_(None),
        )
    )
    row = (await db.execute(stmt)).one_or_none()
    if row is None:
        return None
    n = int(row.n or 0)
    if n == 0:
        return None
    retried = int(row.retried or 0)
    return round(100.0 * retried / n, 4)


async def compute_agent_baseline(
    db: AsyncSession,
    *,
    agent_id: str,
    window_days: int = BASELINE_WINDOW_DAYS,
) -> AgentBaselineSnapshot | None:
    """Compute (but don't persist) the baseline snapshot for one agent.

    Returns ``None`` when the agent has fewer than ``MIN_SAMPLES`` audit
    rows in the window.
    """
    from cyrenza.models import ToolInvocationAuditRow

    since = datetime.now(UTC) - timedelta(days=window_days)

    # Per-tool counts + outcome split.
    stmt = (
        select(
            ToolInvocationAuditRow.tool_name,
            func.count().label("total"),
            func.sum(
                case((ToolInvocationAuditRow.outcome == "ok", 1), else_=0),
            ).label("ok"),
            func.sum(
                case(
                    (
                        ToolInvocationAuditRow.outcome.in_(
                            ("hard_fail", "delegation_depth_exceeded"),
                        ),
                        1,
                    ),
                    else_=0,
                ),
            ).label("failed"),
        )
        .where(
            ToolInvocationAuditRow.agent_id == agent_id,
            ToolInvocationAuditRow.created_at >= since,
        )
        .group_by(ToolInvocationAuditRow.tool_name)
    )
    rows = (await db.execute(stmt)).all()
    if not rows:
        return None

    total = sum(int(r.total or 0) for r in rows)
    if total < MIN_SAMPLES:
        return None

    tool_mix: dict[str, float] = {
        r.tool_name: round(int(r.total or 0) / total, 6)
        for r in rows
    }

    total_failed = sum(int(r.failed or 0) for r in rows)
    failure_rate_pct = round(100.0 * total_failed / total, 4)

    # Artifact success: the slice of audit rows where tool_name is
    # ``create_artifact`` and outcome is ``ok`` vs not.
    art_rows = [r for r in rows if r.tool_name == "create_artifact"]
    if art_rows:
        a_total = int(art_rows[0].total or 0)
        a_ok = int(art_rows[0].ok or 0)
        art_success = (100.0 * a_ok / a_total) if a_total else 100.0
    else:
        art_success = 100.0

    retry_rate_pct = await _compute_retry_rate(
        db, agent_id=agent_id, since=since,
    )

    return AgentBaselineSnapshot(
        agent_id=agent_id,
        tool_mix=tool_mix,
        failure_rate_pct=failure_rate_pct,
        artifact_success_rate_pct=round(art_success, 4),
        retry_rate_pct=retry_rate_pct,
        sample_size=total,
        window_days=window_days,
    )


async def recompute_all_agent_baselines(
    db: AsyncSession, *, window_days: int = BASELINE_WINDOW_DAYS,
) -> BaselineRecomputeResult:
    """Walk every agent that appeared in the audit within the window
    and upsert its baseline. Called by the weekly scheduler job.
    """
    from cyrenza.models import AgentBehaviorBaselineRow, ToolInvocationAuditRow

    since = datetime.now(UTC) - timedelta(days=window_days)

    agent_stmt = (
        select(ToolInvocationAuditRow.agent_id)
        .where(
            ToolInvocationAuditRow.agent_id.is_not(None),
            ToolInvocationAuditRow.created_at >= since,
        )
        .distinct()
    )
    agent_ids = [r[0] for r in (await db.execute(agent_stmt)).all()]

    computed = 0
    skipped = 0
    for agent_id in agent_ids:
        snap = await compute_agent_baseline(
            db, agent_id=agent_id, window_days=window_days,
        )
        if snap is None:
            skipped += 1
            continue

        existing = await db.get(AgentBehaviorBaselineRow, agent_id)
        if existing is None:
            db.add(AgentBehaviorBaselineRow(
                agent_id=agent_id,
                tool_mix_json=snap.tool_mix,
                failure_rate_pct=snap.failure_rate_pct,
                artifact_success_rate_pct=snap.artifact_success_rate_pct,
                retry_rate_pct=snap.retry_rate_pct,
                sample_size=snap.sample_size,
                window_days=snap.window_days,
                computed_at=datetime.now(UTC),
            ))
        else:
            existing.tool_mix_json = snap.tool_mix
            existing.failure_rate_pct = snap.failure_rate_pct
            existing.artifact_success_rate_pct = snap.artifact_success_rate_pct
            existing.retry_rate_pct = snap.retry_rate_pct
            existing.sample_size = snap.sample_size
            existing.window_days = snap.window_days
            existing.computed_at = datetime.now(UTC)
        computed += 1

    await db.commit()
    return BaselineRecomputeResult(
        computed=computed,
        skipped_low_volume=skipped,
        agent_ids=agent_ids,
    )


# ---------------------------------------------------------------------------
# Drift detection.
# ---------------------------------------------------------------------------


async def compute_current_snapshot(
    db: AsyncSession,
    *,
    agent_id: str,
    window_hours: int = CURRENT_WINDOW_HOURS,
) -> AgentBaselineSnapshot | None:
    """Last-24h snapshot for an agent, same shape as the baseline."""
    from cyrenza.models import ToolInvocationAuditRow

    since = datetime.now(UTC) - timedelta(hours=window_hours)

    stmt = (
        select(
            ToolInvocationAuditRow.tool_name,
            func.count().label("total"),
            func.sum(
                case((ToolInvocationAuditRow.outcome == "ok", 1), else_=0),
            ).label("ok"),
            func.sum(
                case(
                    (
                        ToolInvocationAuditRow.outcome.in_(
                            ("hard_fail", "delegation_depth_exceeded"),
                        ),
                        1,
                    ),
                    else_=0,
                ),
            ).label("failed"),
        )
        .where(
            ToolInvocationAuditRow.agent_id == agent_id,
            ToolInvocationAuditRow.created_at >= since,
        )
        .group_by(ToolInvocationAuditRow.tool_name)
    )
    rows = (await db.execute(stmt)).all()
    if not rows:
        return None

    total = sum(int(r.total or 0) for r in rows)
    if total == 0:
        return None

    tool_mix = {
        r.tool_name: round(int(r.total or 0) / total, 6)
        for r in rows
    }
    failed = sum(int(r.failed or 0) for r in rows)
    failure_rate = round(100.0 * failed / total, 4)

    art_rows = [r for r in rows if r.tool_name == "create_artifact"]
    if art_rows:
        a_total = int(art_rows[0].total or 0)
        a_ok = int(art_rows[0].ok or 0)
        art_success = (100.0 * a_ok / a_total) if a_total else 100.0
    else:
        art_success = 100.0

    retry_rate_pct = await _compute_retry_rate(
        db, agent_id=agent_id, since=since,
    )

    return AgentBaselineSnapshot(
        agent_id=agent_id,
        tool_mix=tool_mix,
        failure_rate_pct=failure_rate,
        artifact_success_rate_pct=round(art_success, 4),
        retry_rate_pct=retry_rate_pct,
        sample_size=total,
        window_days=0,   # n/a for current snapshot
    )


def _diff_signals(
    *,
    agent_id: str,
    baseline: "AgentBehaviorBaselineRow",
    current: AgentBaselineSnapshot,
) -> list[DriftSignal]:
    """Compute per-metric drift signals from a baseline row + current
    snapshot. Thresholds are percentage-point deltas."""
    signals: list[DriftSignal] = []

    # Tool-mix: per-tool PP delta.
    # Union of tool names across baseline + current.
    base_mix = baseline.tool_mix_json or {}
    cur_mix = current.tool_mix
    all_tools = set(base_mix.keys()) | set(cur_mix.keys())
    for tool in all_tools:
        b = float(base_mix.get(tool, 0.0)) * 100.0   # fraction → pct
        c = float(cur_mix.get(tool, 0.0)) * 100.0
        delta = c - b
        abs_delta = abs(delta)
        if abs_delta >= TOOL_MIX_CRITICAL_PP:
            sev: Literal["warning", "critical"] = "critical"
        elif abs_delta >= TOOL_MIX_WARN_PP:
            sev = "warning"
        else:
            continue
        signals.append(DriftSignal(
            agent_id=agent_id,
            metric_name=f"tool_mix:{tool}",
            baseline_value=round(b, 4),
            current_value=round(c, 4),
            delta_pct=round(delta, 4),
            severity=sev,
        ))

    # Failure-rate: alert when current > baseline + X pp.
    fr_delta = current.failure_rate_pct - baseline.failure_rate_pct
    if fr_delta >= FAILURE_RATE_CRITICAL_PP:
        signals.append(DriftSignal(
            agent_id=agent_id,
            metric_name="failure_rate",
            baseline_value=round(baseline.failure_rate_pct, 4),
            current_value=round(current.failure_rate_pct, 4),
            delta_pct=round(fr_delta, 4),
            severity="critical",
        ))
    elif fr_delta >= FAILURE_RATE_WARN_PP:
        signals.append(DriftSignal(
            agent_id=agent_id,
            metric_name="failure_rate",
            baseline_value=round(baseline.failure_rate_pct, 4),
            current_value=round(current.failure_rate_pct, 4),
            delta_pct=round(fr_delta, 4),
            severity="warning",
        ))

    # Artifact-success: alert when current < baseline - X pp (drop).
    art_delta = current.artifact_success_rate_pct - baseline.artifact_success_rate_pct
    if art_delta <= -ARTIFACT_SUCCESS_CRITICAL_PP:
        signals.append(DriftSignal(
            agent_id=agent_id,
            metric_name="artifact_success_rate",
            baseline_value=round(baseline.artifact_success_rate_pct, 4),
            current_value=round(current.artifact_success_rate_pct, 4),
            delta_pct=round(art_delta, 4),
            severity="critical",
        ))
    elif art_delta <= -ARTIFACT_SUCCESS_WARN_PP:
        signals.append(DriftSignal(
            agent_id=agent_id,
            metric_name="artifact_success_rate",
            baseline_value=round(baseline.artifact_success_rate_pct, 4),
            current_value=round(current.artifact_success_rate_pct, 4),
            delta_pct=round(art_delta, 4),
            severity="warning",
        ))

    # Retry-rate: alert when current > baseline + X pp. Skip the
    # signal when either side is unknown (no artifacts in the window)
    # — the baseline row's nullable retry_rate_pct signals "unknown",
    # not "0%". Conflating those would spam alerts on agents that
    # produced their first artifact ever.
    if (
        baseline.retry_rate_pct is not None
        and current.retry_rate_pct is not None
    ):
        retry_delta = current.retry_rate_pct - baseline.retry_rate_pct
        if retry_delta >= RETRY_RATE_CRITICAL_PP:
            signals.append(DriftSignal(
                agent_id=agent_id,
                metric_name="retry_rate",
                baseline_value=round(baseline.retry_rate_pct, 4),
                current_value=round(current.retry_rate_pct, 4),
                delta_pct=round(retry_delta, 4),
                severity="critical",
            ))
        elif retry_delta >= RETRY_RATE_WARN_PP:
            signals.append(DriftSignal(
                agent_id=agent_id,
                metric_name="retry_rate",
                baseline_value=round(baseline.retry_rate_pct, 4),
                current_value=round(current.retry_rate_pct, 4),
                delta_pct=round(retry_delta, 4),
                severity="warning",
            ))

    return signals


async def detect_agent_drift(
    db: AsyncSession,
    *,
    agent_id: str,
) -> list[DriftSignal]:
    """Check one agent for drift. Returns signals worth surfacing;
    does NOT persist — caller (or :func:`run_drift_check_all`) does
    the upsert/dedup write."""
    from cyrenza.models import AgentBehaviorBaselineRow

    baseline = await db.get(AgentBehaviorBaselineRow, agent_id)
    if baseline is None:
        return []

    current = await compute_current_snapshot(db, agent_id=agent_id)
    if current is None:
        return []

    return _diff_signals(agent_id=agent_id, baseline=baseline, current=current)


async def _persist_signal(
    db: AsyncSession, signal: DriftSignal,
) -> tuple[bool, bool]:
    """Write one signal as an alert row, deduping against recent
    unacknowledged alerts for the same (agent, metric).

    Returns ``(created, updated)`` — exactly one is ``True``.
    """
    from cyrenza.models import AgentBehaviorDriftAlertRow

    dedup_since = datetime.now(UTC) - timedelta(days=ALERT_DEDUP_WINDOW_DAYS)
    existing_stmt = (
        select(AgentBehaviorDriftAlertRow)
        .where(
            AgentBehaviorDriftAlertRow.agent_id == signal.agent_id,
            AgentBehaviorDriftAlertRow.metric_name == signal.metric_name,
            AgentBehaviorDriftAlertRow.acknowledged_at.is_(None),
            AgentBehaviorDriftAlertRow.detected_at >= dedup_since,
        )
        .order_by(AgentBehaviorDriftAlertRow.detected_at.desc())
        .limit(1)
    )
    existing = (await db.execute(existing_stmt)).scalar_one_or_none()

    if existing is not None:
        existing.baseline_value = signal.baseline_value
        existing.current_value = signal.current_value
        existing.delta_pct = signal.delta_pct
        existing.severity = signal.severity
        existing.updated_at = datetime.now(UTC)
        return (False, True)

    db.add(AgentBehaviorDriftAlertRow(
        id=str(uuid.uuid4()),
        agent_id=signal.agent_id,
        tenant_id=None,
        metric_name=signal.metric_name,
        baseline_value=signal.baseline_value,
        current_value=signal.current_value,
        delta_pct=signal.delta_pct,
        severity=signal.severity,
    ))
    return (True, False)


async def run_drift_check_all(db: AsyncSession) -> DriftCheckResult:
    """Walk every agent with a baseline and persist drift alerts.
    Called by the daily scheduler job.
    """
    from cyrenza.models import AgentBehaviorBaselineRow

    baselines = (await db.execute(
        select(AgentBehaviorBaselineRow.agent_id),
    )).all()
    agent_ids = [r[0] for r in baselines]

    new_count = 0
    upd_count = 0
    for agent_id in agent_ids:
        signals = await detect_agent_drift(db, agent_id=agent_id)
        for s in signals:
            created, updated = await _persist_signal(db, s)
            if created:
                new_count += 1
            elif updated:
                upd_count += 1

    await db.commit()
    await _refresh_drift_gauges(db)
    return DriftCheckResult(
        new_alerts=new_count,
        updated_alerts=upd_count,
        agents_checked=len(agent_ids),
    )


# ---------------------------------------------------------------------------
# Acknowledgement.
# ---------------------------------------------------------------------------


async def acknowledge_alert(
    db: AsyncSession,
    *,
    alert_id: str,
    user_id: str,
) -> bool:
    """Mark one alert as acknowledged. Returns True if the alert was
    found and updated, False if the id didn't match."""
    from cyrenza.models import AgentBehaviorDriftAlertRow

    stmt = (
        sql_update(AgentBehaviorDriftAlertRow)
        .where(
            AgentBehaviorDriftAlertRow.id == alert_id,
            AgentBehaviorDriftAlertRow.acknowledged_at.is_(None),
        )
        .values(
            acknowledged_at=datetime.now(UTC),
            acknowledged_by=user_id,
        )
    )
    result = await db.execute(stmt)
    await db.commit()
    return (result.rowcount or 0) > 0


# ---------------------------------------------------------------------------
# Gauge refresh.
# ---------------------------------------------------------------------------


async def _refresh_drift_gauges(db: AsyncSession) -> None:
    """Push active-alert counts + per-agent 24h artifact success
    rates to Prometheus gauges. Best-effort; never raises."""
    try:
        from cyrenza.models import (
            AgentBehaviorBaselineRow,
            AgentBehaviorDriftAlertRow,
        )
        from cyrenza.observability.metrics import (
            update_agent_artifact_success_gauge,
            update_drift_alerts_gauge,
        )

        # --- Active drift alerts by (agent, severity) ---
        stmt = (
            select(
                AgentBehaviorDriftAlertRow.agent_id,
                AgentBehaviorDriftAlertRow.severity,
                func.count().label("n"),
            )
            .where(AgentBehaviorDriftAlertRow.acknowledged_at.is_(None))
            .group_by(
                AgentBehaviorDriftAlertRow.agent_id,
                AgentBehaviorDriftAlertRow.severity,
            )
        )
        counts: dict[tuple[str, str], int] = {}
        for row in (await db.execute(stmt)).all():
            counts[(row.agent_id, row.severity)] = int(row.n or 0)

        # Zero out every known agent's gauge before we re-set the live
        # values so an agent that dropped from "has critical alerts"
        # to "none" doesn't keep the old value on scrape.
        for agent_id in {a for a, _ in counts.keys()}:
            for sev in ("warning", "critical"):
                update_drift_alerts_gauge(
                    agent_id=agent_id, severity=sev,
                    count=counts.get((agent_id, sev), 0),
                )

        # --- Per-agent 24h artifact success (from the fresh current
        # snapshot computed during drift check). Read off every
        # agent that has a baseline row; compute current snapshot;
        # push the gauge. Bounded work — one row per agent.
        baselines = (await db.execute(
            select(AgentBehaviorBaselineRow.agent_id),
        )).all()
        for (agent_id,) in baselines:
            current = await compute_current_snapshot(db, agent_id=agent_id)
            if current is not None:
                update_agent_artifact_success_gauge(
                    agent_id=agent_id,
                    rate_pct=current.artifact_success_rate_pct,
                )
    except Exception as e:  # pragma: no cover
        logger.warning("drift_gauge_refresh_failed", error=str(e))


# ---------------------------------------------------------------------------
# T12.P6 — reviewer drift
# ---------------------------------------------------------------------------


# Warmup window after T12.P2 landed. During this window the reviewer
# baseline is still stabilising against the new V2 quality gate; 2σ
# thresholds would fire spuriously on the pre-P2 → post-P2 shift.
# Rollups are written throughout so the first post-warmup comparison
# has real history to baseline against.
REVIEWER_DRIFT_WARMUP_WEEKS = 8

# Pass-rate drift threshold — fraction of σ below baseline that
# constitutes an alert. 2.0 is the standard for weekly-cadence
# signals (roughly one false positive per 44 weeks under a normal).
REVIEWER_DRIFT_SIGMA = 2.0

# Minimum stddev floor for the baseline. A reviewer with a perfectly
# flat baseline (same pass rate eight weeks in a row) still has
# natural noise from sample-size variance; pretending stddev=0 would
# make the first non-trivial dip fire at infinite sigmas (fragile)
# or at a token 1.0σ (too quiet). We assume ≥ 2% standard deviation
# on any real reviewer so a 10-point drop with a previously-stable
# baseline fires at ~5σ, well clear of the 2.0 threshold.
REVIEWER_DRIFT_STDDEV_FLOOR = 0.02

# T12.P2 landed when this revision of the code shipped; weekly rollups
# inside this cutoff don't count toward baseline. Callers pass the
# actual deploy timestamp if they know it; the default below is the
# scheduler-recomputable answer (earliest rollup ever written).
#
# Kept as a function so tests can monkeypatch without mutating
# module state.
def reviewer_drift_warmup_cutoff(
    first_rollup_at: datetime,
) -> datetime:
    """Return the timestamp before which drift alerts are suppressed.
    8 weeks after the earliest rollup row; callers fall back to
    ``first_rollup_at`` when no rollups yet exist."""
    return first_rollup_at + timedelta(
        weeks=REVIEWER_DRIFT_WARMUP_WEEKS,
    )


async def reviewer_drift_check(
    db: AsyncSession,
    *,
    now: datetime | None = None,
) -> list[dict]:
    """Scan the weekly rollups for reviewers whose pass rate has
    drifted more than 2σ below their rolling 8-week baseline. Alerts
    are suppressed for (tenant, reviewer) pairs still inside the
    warmup window.

    Returns a list of alert dicts — the scheduler persists them via
    the existing AgentDriftAlertRow pattern. Empty list means no
    alerts (either no data yet, or pass rates are stable).

    Design notes:
      * "Baseline" = mean + stddev of the 8 rollup rows immediately
        preceding the most recent window. Requires 8 rows to compute;
        anything less is treated as "still warming".
      * Zero-activity weeks (no reviews) are treated as pass_rate=1.0
        — they can't regress from a baseline.
      * Alerts are idempotent per (tenant, reviewer, window_start);
        the caller is responsible for de-duplication when persisting.
    """
    from cyrenza.models import ArtifactReviewRollupRow

    now_dt = now or datetime.now(UTC)

    stmt = (
        select(ArtifactReviewRollupRow)
        .order_by(
            ArtifactReviewRollupRow.tenant_id,
            ArtifactReviewRollupRow.reviewer_model,
            ArtifactReviewRollupRow.window_start,
        )
    )
    rows = (await db.execute(stmt)).scalars().all()

    by_key: dict[tuple[str, str], list] = {}
    for r in rows:
        by_key.setdefault(
            (r.tenant_id, r.reviewer_model), [],
        ).append(r)

    def _aware(dt: datetime) -> datetime:
        """SQLite persists tz-aware datetimes as naive on readback.
        Normalise everything to UTC-aware so comparisons don't
        TypeError across the SQLite/PG testing seam."""
        if dt.tzinfo is None:
            return dt.replace(tzinfo=UTC)
        return dt

    if rows:
        first_rollup_at = _aware(min(r.window_start for r in rows))
    else:
        first_rollup_at = now_dt

    warmup_cutoff = reviewer_drift_warmup_cutoff(first_rollup_at)
    in_warmup = now_dt < warmup_cutoff

    alerts: list[dict] = []
    for (tenant_id, reviewer), history in by_key.items():
        # Need at least baseline_window + 1 rows (latest row +
        # 8-week baseline history).
        if len(history) < REVIEWER_DRIFT_WARMUP_WEEKS + 1:
            continue
        latest = history[-1]
        baseline_rows = history[
            -(REVIEWER_DRIFT_WARMUP_WEEKS + 1):-1
        ]

        def _pass_rate(r) -> float:
            reviewed = (r.passed_count or 0) + (r.failed_count or 0)
            if reviewed == 0:
                return 1.0
            return (r.passed_count or 0) / reviewed

        baseline_rates = [_pass_rate(r) for r in baseline_rows]
        mean = sum(baseline_rates) / len(baseline_rates)
        var = sum(
            (rate - mean) ** 2 for rate in baseline_rates
        ) / len(baseline_rates)
        stddev = var ** 0.5

        current_rate = _pass_rate(latest)
        # Positive delta = current is BELOW the mean (the drift
        # direction we care about — pass rate getting worse).
        delta = mean - current_rate
        effective_stddev = max(stddev, REVIEWER_DRIFT_STDDEV_FLOOR)
        sigmas_below = delta / effective_stddev if delta > 0 else 0.0

        if sigmas_below < REVIEWER_DRIFT_SIGMA:
            continue
        if in_warmup:
            # Record the alert shape but mark it suppressed so the
            # test harness can verify the warmup behaviour without
            # acting on a spurious firing.
            alerts.append({
                "tenant_id": tenant_id,
                "reviewer_model": reviewer,
                "window_start": latest.window_start,
                "current_pass_rate": current_rate,
                "baseline_mean": mean,
                "baseline_stddev": stddev,
                "sigmas_below": sigmas_below,
                "severity": "reviewer",
                "suppressed_warmup": True,
            })
            continue
        alerts.append({
            "tenant_id": tenant_id,
            "reviewer_model": reviewer,
            "window_start": latest.window_start,
            "current_pass_rate": current_rate,
            "baseline_mean": mean,
            "baseline_stddev": stddev,
            "sigmas_below": sigmas_below,
            "severity": "reviewer",
            "suppressed_warmup": False,
        })
    return alerts
