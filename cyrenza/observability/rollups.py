"""Phase B — observability rollup helpers.

Pure aggregation functions used by:

* The scheduler's ``_run_failure_rate_rollup`` job (writes into
  ``failure_rate_daily`` before the tool-audit sweep).
* The admin ``/admin/metrics/*`` endpoints (reads aggregates for
  dashboards + the one-screen tenant overview).

Design choices:

* **24h failure rate = live read** from ``tool_invocation_audit``
  (the table retains 48h, so 24h is fully covered and freshest).
* **7d failure rate = read from** ``failure_rate_daily`` (audit can't
  reach back that far; the rollup job fills this in hourly).
* **Cost = live read** from ``usage_events`` (already indexed by
  ``(tenant_id, created_at)`` — see ``ix_usage_tenant_created``).
* **Watchers = live read** from ``watcher_firings`` (no retention
  cap on that table).

Keep this module pure-DB; endpoints wrap results in HTTP shapes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Literal

import structlog
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# Status thresholds
# ---------------------------------------------------------------------------

# Per-(tenant, agent, tool) failure-rate traffic light.
# These are the numbers a human operator sees in the dashboard —
# keep them well under the aspirational "< 1% per tenant/agent/tool"
# exit-criteria for Phase B.
FAILURE_RATE_WARN_PCT = 1.0   # amber at > 1%
FAILURE_RATE_ALERT_PCT = 5.0  # red at > 5%

# "Hot" watcher threshold — firing > 10x per 7d is the canary for
# alert fatigue (CLAUDE.md Phase B §B4).
WATCHER_HOT_THRESHOLD_7D = 10


# ---------------------------------------------------------------------------
# Return shapes (JSON-serialisable dataclasses)
# ---------------------------------------------------------------------------


@dataclass
class FailureRateRow:
    tenant_id: str
    agent_id: str | None
    tool_name: str
    total: int
    ok: int
    failed: int             # hard_fail + delegation_depth_exceeded
    soft_fail: int
    redirected: int
    failure_rate_pct: float
    status: Literal["ok", "warning", "alert"]


@dataclass
class FailureRatesResponse:
    window: Literal["24h", "7d"]
    generated_at: datetime
    rows: list[FailureRateRow]


@dataclass
class CostByModelEntry:
    model_id: str
    cost_usd: float
    input_tokens: int
    output_tokens: int


@dataclass
class CostDailyEntry:
    date: str                # ISO YYYY-MM-DD
    cost_usd: float
    input_tokens: int
    output_tokens: int
    tool_invocations: int
    artifacts: int
    by_model: list[CostByModelEntry] = field(default_factory=list)


@dataclass
class CostTenantRollup:
    tenant_id: str
    days: int
    total_cost_usd: float
    total_input_tokens: int
    total_output_tokens: int
    total_tool_invocations: int
    total_artifacts: int
    daily_series: list[CostDailyEntry] = field(default_factory=list)


@dataclass
class WatcherAuditRow:
    watcher_id: str
    watcher_type: str | None
    tenant_id: str
    firing_count_7d: int
    firing_count_24h: int
    flag: Literal["hot", "normal"]


@dataclass
class TenantOverviewRow:
    tenant_id: str
    failure_rate_24h_pct: float
    failure_rate_status: Literal["ok", "warning", "alert"]
    cost_24h_usd: float
    cost_30d_usd: float
    hot_watchers: int
    artifact_success_pct: float


# ---------------------------------------------------------------------------
# Rollup writer (scheduler-side)
# ---------------------------------------------------------------------------


async def rollup_audit_to_daily(
    db: AsyncSession,
    *,
    horizon_hours: int = 48,
) -> int:
    """Aggregate ``tool_invocation_audit`` rows into ``failure_rate_daily``.

    Called by the scheduler (hourly + once before the audit sweep).
    Re-runs are **idempotent** thanks to the unique constraint on
    ``(tenant_id, agent_id, tool_name, date)``: we always recompute
    the last 48h from source so a re-run just overwrites the count.

    Returns the number of rollup rows upserted.
    """
    from cyrenza.models import FailureRateDailyRow, ToolInvocationAuditRow

    horizon_start = datetime.now(UTC) - timedelta(hours=horizon_hours)

    # GROUP BY (tenant_id, agent_id, tool_name, date) counting each
    # outcome. SQLite + Postgres both support the cast below.
    stmt = (
        select(
            ToolInvocationAuditRow.tenant_id,
            ToolInvocationAuditRow.agent_id,
            ToolInvocationAuditRow.tool_name,
            func.date(ToolInvocationAuditRow.created_at).label("day"),
            func.count().label("total"),
            func.sum(
                _case_eq(ToolInvocationAuditRow.outcome, "ok"),
            ).label("ok"),
            func.sum(
                _case_eq(ToolInvocationAuditRow.outcome, "soft_fail"),
            ).label("soft_fail"),
            func.sum(
                _case_eq(ToolInvocationAuditRow.outcome, "hard_fail"),
            ).label("hard_fail"),
            func.sum(
                _case_eq(ToolInvocationAuditRow.outcome, "redirected_to_batch"),
            ).label("redirected"),
            func.sum(
                _case_eq(
                    ToolInvocationAuditRow.outcome,
                    "delegation_depth_exceeded",
                ),
            ).label("delegation_depth_exceeded"),
        )
        .where(ToolInvocationAuditRow.created_at >= horizon_start)
        .group_by(
            ToolInvocationAuditRow.tenant_id,
            ToolInvocationAuditRow.agent_id,
            ToolInvocationAuditRow.tool_name,
            func.date(ToolInvocationAuditRow.created_at),
        )
    )

    result = await db.execute(stmt)
    upserted = 0

    for row in result.all():
        # ``func.date`` returns a ``date`` on PG, ``str`` on SQLite.
        day_val = row.day
        if isinstance(day_val, str):
            day_val = date.fromisoformat(day_val)

        payload = dict(
            id=_deterministic_id(row.tenant_id, row.agent_id, row.tool_name, day_val),
            tenant_id=row.tenant_id,
            agent_id=row.agent_id,
            tool_name=row.tool_name,
            date=day_val,
            total=int(row.total or 0),
            ok=int(row.ok or 0),
            soft_fail=int(row.soft_fail or 0),
            hard_fail=int(row.hard_fail or 0),
            redirected=int(row.redirected or 0),
            delegation_depth_exceeded=int(row.delegation_depth_exceeded or 0),
        )

        # Dialect-aware UPSERT. SQLite + PG both support
        # ON CONFLICT (unique_constraint) DO UPDATE.
        bind = db.get_bind()
        dialect = bind.dialect.name if bind is not None else "sqlite"
        if dialect == "postgresql":
            stmt_insert = pg_insert(FailureRateDailyRow).values(**payload)
            stmt_insert = stmt_insert.on_conflict_do_update(
                constraint="uq_failure_rate_daily",
                set_={
                    "total": payload["total"],
                    "ok": payload["ok"],
                    "soft_fail": payload["soft_fail"],
                    "hard_fail": payload["hard_fail"],
                    "redirected": payload["redirected"],
                    "delegation_depth_exceeded":
                        payload["delegation_depth_exceeded"],
                    "updated_at": func.now(),
                },
            )
        else:
            stmt_insert = sqlite_insert(FailureRateDailyRow).values(**payload)
            stmt_insert = stmt_insert.on_conflict_do_update(
                index_elements=[
                    FailureRateDailyRow.tenant_id,
                    FailureRateDailyRow.agent_id,
                    FailureRateDailyRow.tool_name,
                    FailureRateDailyRow.date,
                ],
                set_={
                    "total": payload["total"],
                    "ok": payload["ok"],
                    "soft_fail": payload["soft_fail"],
                    "hard_fail": payload["hard_fail"],
                    "redirected": payload["redirected"],
                    "delegation_depth_exceeded":
                        payload["delegation_depth_exceeded"],
                    "updated_at": func.now(),
                },
            )

        await db.execute(stmt_insert)
        upserted += 1

    await db.commit()
    logger.debug("failure_rate_rollup", upserted=upserted)
    return upserted


def _case_eq(col, value):
    """Dialect-neutral ``CASE WHEN col = value THEN 1 ELSE 0 END`` for
    the count-by-outcome aggregation."""
    from sqlalchemy import case
    return case((col == value, 1), else_=0)


def _deterministic_id(
    tenant_id: str, agent_id: str | None, tool_name: str, day: date,
) -> str:
    """Stable UUID per (tenant, agent, tool, day) so repeated rollups
    of the same bucket land on the same PK. Makes idempotency visible
    even without the unique constraint."""
    import hashlib
    import uuid as _uuid
    key = f"{tenant_id}|{agent_id or ''}|{tool_name}|{day.isoformat()}"
    digest = hashlib.sha256(key.encode()).digest()[:16]
    return str(_uuid.UUID(bytes=digest, version=5))


# ---------------------------------------------------------------------------
# Failure-rate reader
# ---------------------------------------------------------------------------


async def compute_failure_rates(
    db: AsyncSession,
    *,
    tenant_id: str | None = None,
    agent_id: str | None = None,
    tool_name: str | None = None,
    window: Literal["24h", "7d"] = "24h",
) -> FailureRatesResponse:
    """Compute per-(tenant, agent, tool) failure rate for the window.

    24h → live read from ``tool_invocation_audit``.
    7d  → read from ``failure_rate_daily`` (rolled up hourly).
    """
    if window == "24h":
        rows = await _failure_rates_24h(
            db, tenant_id=tenant_id, agent_id=agent_id, tool_name=tool_name,
        )
    else:
        rows = await _failure_rates_7d(
            db, tenant_id=tenant_id, agent_id=agent_id, tool_name=tool_name,
        )

    return FailureRatesResponse(
        window=window,
        generated_at=datetime.now(UTC),
        rows=rows,
    )


async def _failure_rates_24h(
    db: AsyncSession,
    *,
    tenant_id: str | None,
    agent_id: str | None,
    tool_name: str | None,
) -> list[FailureRateRow]:
    from cyrenza.models import ToolInvocationAuditRow

    since = datetime.now(UTC) - timedelta(hours=24)
    stmt = (
        select(
            ToolInvocationAuditRow.tenant_id,
            ToolInvocationAuditRow.agent_id,
            ToolInvocationAuditRow.tool_name,
            func.count().label("total"),
            func.sum(_case_eq(ToolInvocationAuditRow.outcome, "ok")).label("ok"),
            func.sum(
                _case_eq(ToolInvocationAuditRow.outcome, "soft_fail"),
            ).label("soft_fail"),
            func.sum(
                _case_eq(ToolInvocationAuditRow.outcome, "hard_fail"),
            ).label("hard_fail"),
            func.sum(
                _case_eq(ToolInvocationAuditRow.outcome, "redirected_to_batch"),
            ).label("redirected"),
            func.sum(
                _case_eq(
                    ToolInvocationAuditRow.outcome,
                    "delegation_depth_exceeded",
                ),
            ).label("delegation_depth_exceeded"),
        )
        .where(ToolInvocationAuditRow.created_at >= since)
        .group_by(
            ToolInvocationAuditRow.tenant_id,
            ToolInvocationAuditRow.agent_id,
            ToolInvocationAuditRow.tool_name,
        )
    )
    if tenant_id:
        stmt = stmt.where(ToolInvocationAuditRow.tenant_id == tenant_id)
    if agent_id:
        stmt = stmt.where(ToolInvocationAuditRow.agent_id == agent_id)
    if tool_name:
        stmt = stmt.where(ToolInvocationAuditRow.tool_name == tool_name)

    result = await db.execute(stmt)
    return [_to_failure_row(r) for r in result.all()]


async def _failure_rates_7d(
    db: AsyncSession,
    *,
    tenant_id: str | None,
    agent_id: str | None,
    tool_name: str | None,
) -> list[FailureRateRow]:
    from cyrenza.models import FailureRateDailyRow

    since = date.today() - timedelta(days=7)
    stmt = (
        select(
            FailureRateDailyRow.tenant_id,
            FailureRateDailyRow.agent_id,
            FailureRateDailyRow.tool_name,
            func.sum(FailureRateDailyRow.total).label("total"),
            func.sum(FailureRateDailyRow.ok).label("ok"),
            func.sum(FailureRateDailyRow.soft_fail).label("soft_fail"),
            func.sum(FailureRateDailyRow.hard_fail).label("hard_fail"),
            func.sum(FailureRateDailyRow.redirected).label("redirected"),
            func.sum(
                FailureRateDailyRow.delegation_depth_exceeded,
            ).label("delegation_depth_exceeded"),
        )
        .where(FailureRateDailyRow.date >= since)
        .group_by(
            FailureRateDailyRow.tenant_id,
            FailureRateDailyRow.agent_id,
            FailureRateDailyRow.tool_name,
        )
    )
    if tenant_id:
        stmt = stmt.where(FailureRateDailyRow.tenant_id == tenant_id)
    if agent_id:
        stmt = stmt.where(FailureRateDailyRow.agent_id == agent_id)
    if tool_name:
        stmt = stmt.where(FailureRateDailyRow.tool_name == tool_name)

    result = await db.execute(stmt)
    return [_to_failure_row(r) for r in result.all()]


def _to_failure_row(r) -> FailureRateRow:
    total = int(r.total or 0)
    ok = int(r.ok or 0)
    soft_fail = int(r.soft_fail or 0)
    hard_fail = int(r.hard_fail or 0)
    redirected = int(r.redirected or 0)
    dde = int(r.delegation_depth_exceeded or 0)
    failed = hard_fail + dde
    rate = (100.0 * failed / total) if total else 0.0
    status: Literal["ok", "warning", "alert"]
    if rate >= FAILURE_RATE_ALERT_PCT:
        status = "alert"
    elif rate > FAILURE_RATE_WARN_PCT:
        status = "warning"
    else:
        status = "ok"
    return FailureRateRow(
        tenant_id=r.tenant_id,
        agent_id=r.agent_id,
        tool_name=r.tool_name,
        total=total,
        ok=ok,
        failed=failed,
        soft_fail=soft_fail,
        redirected=redirected,
        failure_rate_pct=round(rate, 4),
        status=status,
    )


# ---------------------------------------------------------------------------
# Cost rollup reader
# ---------------------------------------------------------------------------


async def compute_cost_rollup(
    db: AsyncSession,
    *,
    tenant_id: str | None = None,
    days: int = 30,
) -> list[CostTenantRollup]:
    """Per-day cost + token + tool-invocation + artifact counts.

    Live read — no summary table needed because ``usage_events`` is
    already indexed on ``(tenant_id, created_at)``. At the expected
    cardinalities (< 10k events/tenant/day) the GROUP BY stays well
    under 100ms on the PG index.

    Returns one ``CostTenantRollup`` per tenant. Pass a specific
    ``tenant_id`` to scope; omit for the all-tenants view.
    """
    from cyrenza.models import ArtifactRow, ToolInvocationAuditRow, UsageEventRow

    days = max(1, min(int(days or 30), 365))
    since = datetime.now(UTC) - timedelta(days=days)

    # --- Cost + tokens by (tenant, day, model) ---
    cost_stmt = (
        select(
            UsageEventRow.tenant_id,
            func.date(UsageEventRow.created_at).label("day"),
            UsageEventRow.model_id,
            func.coalesce(func.sum(UsageEventRow.cost_usd), 0.0).label("cost_usd"),
            func.coalesce(
                func.sum(UsageEventRow.input_tokens), 0,
            ).label("input_tokens"),
            func.coalesce(
                func.sum(UsageEventRow.output_tokens), 0,
            ).label("output_tokens"),
        )
        .where(UsageEventRow.created_at >= since)
        .group_by(
            UsageEventRow.tenant_id,
            func.date(UsageEventRow.created_at),
            UsageEventRow.model_id,
        )
    )
    if tenant_id:
        cost_stmt = cost_stmt.where(UsageEventRow.tenant_id == tenant_id)
    cost_rows = (await db.execute(cost_stmt)).all()

    # --- Tool invocations by (tenant, day) ---
    tool_stmt = (
        select(
            ToolInvocationAuditRow.tenant_id,
            func.date(ToolInvocationAuditRow.created_at).label("day"),
            func.count().label("n"),
        )
        .where(ToolInvocationAuditRow.created_at >= since)
        .group_by(
            ToolInvocationAuditRow.tenant_id,
            func.date(ToolInvocationAuditRow.created_at),
        )
    )
    if tenant_id:
        tool_stmt = tool_stmt.where(
            ToolInvocationAuditRow.tenant_id == tenant_id,
        )
    tool_rows = (await db.execute(tool_stmt)).all()

    # --- Artifact counts by (tenant, day) ---
    art_stmt = (
        select(
            ArtifactRow.tenant_id,
            func.date(ArtifactRow.created_at).label("day"),
            func.count().label("n"),
        )
        .where(ArtifactRow.created_at >= since)
        .group_by(ArtifactRow.tenant_id, func.date(ArtifactRow.created_at))
    )
    if tenant_id:
        art_stmt = art_stmt.where(ArtifactRow.tenant_id == tenant_id)
    art_rows = (await db.execute(art_stmt)).all()

    # --- Assemble per-tenant series ---
    by_tenant: dict[str, dict] = {}

    def _ensure(t: str):
        if t not in by_tenant:
            by_tenant[t] = {
                "days": {},  # day_str -> CostDailyEntry
                "total_cost": 0.0,
                "total_in": 0,
                "total_out": 0,
                "total_tools": 0,
                "total_arts": 0,
            }
        return by_tenant[t]

    def _day_key(day_val) -> str:
        if isinstance(day_val, str):
            return day_val[:10]
        if hasattr(day_val, "isoformat"):
            return day_val.isoformat()
        return str(day_val)[:10]

    def _ensure_day(tbucket, day_str: str) -> CostDailyEntry:
        if day_str not in tbucket["days"]:
            tbucket["days"][day_str] = CostDailyEntry(
                date=day_str,
                cost_usd=0.0,
                input_tokens=0,
                output_tokens=0,
                tool_invocations=0,
                artifacts=0,
                by_model=[],
            )
        return tbucket["days"][day_str]

    for r in cost_rows:
        tbucket = _ensure(r.tenant_id)
        day = _ensure_day(tbucket, _day_key(r.day))
        day.cost_usd = round(day.cost_usd + float(r.cost_usd or 0.0), 6)
        day.input_tokens += int(r.input_tokens or 0)
        day.output_tokens += int(r.output_tokens or 0)
        day.by_model.append(CostByModelEntry(
            model_id=(r.model_id or "unknown"),
            cost_usd=round(float(r.cost_usd or 0.0), 6),
            input_tokens=int(r.input_tokens or 0),
            output_tokens=int(r.output_tokens or 0),
        ))
        tbucket["total_cost"] += float(r.cost_usd or 0.0)
        tbucket["total_in"] += int(r.input_tokens or 0)
        tbucket["total_out"] += int(r.output_tokens or 0)

    for r in tool_rows:
        tbucket = _ensure(r.tenant_id)
        day = _ensure_day(tbucket, _day_key(r.day))
        day.tool_invocations += int(r.n or 0)
        tbucket["total_tools"] += int(r.n or 0)

    for r in art_rows:
        tbucket = _ensure(r.tenant_id)
        day = _ensure_day(tbucket, _day_key(r.day))
        day.artifacts += int(r.n or 0)
        tbucket["total_arts"] += int(r.n or 0)

    out: list[CostTenantRollup] = []
    for tid, bucket in by_tenant.items():
        series = sorted(bucket["days"].values(), key=lambda d: d.date)
        out.append(CostTenantRollup(
            tenant_id=tid,
            days=days,
            total_cost_usd=round(bucket["total_cost"], 6),
            total_input_tokens=bucket["total_in"],
            total_output_tokens=bucket["total_out"],
            total_tool_invocations=bucket["total_tools"],
            total_artifacts=bucket["total_arts"],
            daily_series=series,
        ))
    return out


# ---------------------------------------------------------------------------
# Watcher audit reader
# ---------------------------------------------------------------------------


async def compute_watcher_audit(
    db: AsyncSession,
    *,
    tenant_id: str | None = None,
) -> list[WatcherAuditRow]:
    """List watchers ranked by firing count. Flag any firing >10x/7d.

    Reads directly from ``watcher_firings``; no summary table needed
    since there's no retention cap on that table.
    """
    from cyrenza.models import AgentWatcherRow, WatcherFiringRow

    now = datetime.now(UTC)
    since_7d = now - timedelta(days=7)
    since_24h = now - timedelta(hours=24)

    # 7-day count per watcher.
    stmt7 = (
        select(
            WatcherFiringRow.watcher_id,
            WatcherFiringRow.tenant_id,
            func.count().label("n"),
        )
        .where(WatcherFiringRow.fired_at >= since_7d)
        .group_by(WatcherFiringRow.watcher_id, WatcherFiringRow.tenant_id)
    )
    if tenant_id:
        stmt7 = stmt7.where(WatcherFiringRow.tenant_id == tenant_id)
    rows7 = {r.watcher_id: r for r in (await db.execute(stmt7)).all()}

    # 24-hour count per watcher.
    stmt24 = (
        select(
            WatcherFiringRow.watcher_id,
            func.count().label("n"),
        )
        .where(WatcherFiringRow.fired_at >= since_24h)
        .group_by(WatcherFiringRow.watcher_id)
    )
    if tenant_id:
        stmt24 = stmt24.where(WatcherFiringRow.tenant_id == tenant_id)
    rows24 = {r.watcher_id: int(r.n or 0) for r in (await db.execute(stmt24)).all()}

    # Resolve watcher_type via AgentWatcherRow.
    type_stmt = select(AgentWatcherRow.id, AgentWatcherRow.watcher_type)
    if tenant_id:
        type_stmt = type_stmt.where(AgentWatcherRow.tenant_id == tenant_id)
    types = {
        wid: wtype
        for wid, wtype in (await db.execute(type_stmt)).all()
    }

    out: list[WatcherAuditRow] = []
    for wid, row in rows7.items():
        n7 = int(row.n or 0)
        n24 = rows24.get(wid, 0)
        flag: Literal["hot", "normal"] = (
            "hot" if n7 > WATCHER_HOT_THRESHOLD_7D else "normal"
        )
        out.append(WatcherAuditRow(
            watcher_id=wid,
            watcher_type=types.get(wid),
            tenant_id=row.tenant_id,
            firing_count_7d=n7,
            firing_count_24h=n24,
            flag=flag,
        ))
    # Busiest watchers first.
    out.sort(key=lambda r: r.firing_count_7d, reverse=True)
    return out


# ---------------------------------------------------------------------------
# Tenant overview — the "one-screen" answer
# ---------------------------------------------------------------------------


async def compute_tenant_overview(
    db: AsyncSession,
    *,
    tenant_id: str | None = None,
) -> list[TenantOverviewRow]:
    """Per-tenant summary row: which tenants are happy, what they cost,
    what regressed. This is the answer Phase B's exit criteria asks for.
    """
    from cyrenza.models import (
        ArtifactRow,
        TenantRow,
        ToolInvocationAuditRow,
        UsageEventRow,
        WatcherFiringRow,
    )

    now = datetime.now(UTC)
    since_24h = now - timedelta(hours=24)
    since_7d = now - timedelta(days=7)
    since_30d = now - timedelta(days=30)

    # Tenant list — just the IDs.
    tstmt = select(TenantRow.id)
    if tenant_id:
        tstmt = tstmt.where(TenantRow.id == tenant_id)
    tenants = [r[0] for r in (await db.execute(tstmt)).all()]

    # 24h failure rate per tenant.
    fr_stmt = (
        select(
            ToolInvocationAuditRow.tenant_id,
            func.count().label("total"),
            func.sum(
                _case_eq(ToolInvocationAuditRow.outcome, "hard_fail"),
            ).label("hard_fail"),
            func.sum(
                _case_eq(
                    ToolInvocationAuditRow.outcome, "delegation_depth_exceeded",
                ),
            ).label("dde"),
        )
        .where(ToolInvocationAuditRow.created_at >= since_24h)
        .group_by(ToolInvocationAuditRow.tenant_id)
    )
    fr_map = {
        r.tenant_id: (
            int(r.total or 0),
            int(r.hard_fail or 0) + int(r.dde or 0),
        )
        for r in (await db.execute(fr_stmt)).all()
    }

    # 24h + 30d cost per tenant.
    cost24_stmt = (
        select(
            UsageEventRow.tenant_id,
            func.coalesce(func.sum(UsageEventRow.cost_usd), 0.0).label("c"),
        )
        .where(UsageEventRow.created_at >= since_24h)
        .group_by(UsageEventRow.tenant_id)
    )
    cost24_map = {
        r.tenant_id: float(r.c or 0.0)
        for r in (await db.execute(cost24_stmt)).all()
    }
    cost30_stmt = (
        select(
            UsageEventRow.tenant_id,
            func.coalesce(func.sum(UsageEventRow.cost_usd), 0.0).label("c"),
        )
        .where(UsageEventRow.created_at >= since_30d)
        .group_by(UsageEventRow.tenant_id)
    )
    cost30_map = {
        r.tenant_id: float(r.c or 0.0)
        for r in (await db.execute(cost30_stmt)).all()
    }

    # Hot watcher count per tenant (watchers with > threshold firings/7d).
    watcher_stmt = (
        select(
            WatcherFiringRow.tenant_id,
            WatcherFiringRow.watcher_id,
            func.count().label("n"),
        )
        .where(WatcherFiringRow.fired_at >= since_7d)
        .group_by(WatcherFiringRow.tenant_id, WatcherFiringRow.watcher_id)
    )
    hot_map: dict[str, int] = {}
    for r in (await db.execute(watcher_stmt)).all():
        if int(r.n or 0) > WATCHER_HOT_THRESHOLD_7D:
            hot_map[r.tenant_id] = hot_map.get(r.tenant_id, 0) + 1

    # Artifact success rate per tenant (24h). ArtifactRow has a
    # ``review_status`` column (values: ``passed``, ``failed``,
    # ``not_reviewed``). Anything except ``failed`` is a success for
    # this metric — ``not_reviewed`` means it got through the
    # integrity gate but the reviewer hadn't run (legacy path), which
    # is still a produced artifact from the pipeline's perspective.
    from sqlalchemy import case as _case
    art_stmt = (
        select(
            ArtifactRow.tenant_id,
            func.count().label("total"),
            func.sum(
                _case((ArtifactRow.review_status != "failed", 1), else_=0),
            ).label("ok"),
        )
        .where(ArtifactRow.created_at >= since_24h)
        .group_by(ArtifactRow.tenant_id)
    )
    art_map = {
        r.tenant_id: (int(r.total or 0), int(r.ok or 0))
        for r in (await db.execute(art_stmt)).all()
    }

    out: list[TenantOverviewRow] = []
    for tid in tenants:
        tot, failed = fr_map.get(tid, (0, 0))
        rate_pct = (100.0 * failed / tot) if tot else 0.0
        if rate_pct >= FAILURE_RATE_ALERT_PCT:
            status: Literal["ok", "warning", "alert"] = "alert"
        elif rate_pct > FAILURE_RATE_WARN_PCT:
            status = "warning"
        else:
            status = "ok"
        art_tot, art_ok = art_map.get(tid, (0, 0))
        art_pct = (100.0 * art_ok / art_tot) if art_tot else 100.0
        out.append(TenantOverviewRow(
            tenant_id=tid,
            failure_rate_24h_pct=round(rate_pct, 4),
            failure_rate_status=status,
            cost_24h_usd=round(cost24_map.get(tid, 0.0), 6),
            cost_30d_usd=round(cost30_map.get(tid, 0.0), 6),
            hot_watchers=hot_map.get(tid, 0),
            artifact_success_pct=round(art_pct, 4),
        ))
    return out


# ---------------------------------------------------------------------------
# Prometheus gauge refresh — called by the scheduler after each rollup.
# ---------------------------------------------------------------------------


async def refresh_prometheus_gauges(db: AsyncSession) -> None:
    """Push the current 24h failure-rate, last-24h cost, and 7d watcher
    counts into Prometheus gauges so external Grafana can scrape them.

    Best-effort; never raises. The scheduler calls this after the
    rollup write so every run refreshes the gauge set.
    """
    try:
        from cyrenza.observability.metrics import (
            update_cost_last_24h_gauge,
            update_failure_rate_24h_gauge,
            update_watcher_fires_7d_gauge,
        )

        # Failure rates.
        rates = await _failure_rates_24h(
            db, tenant_id=None, agent_id=None, tool_name=None,
        )
        for r in rates:
            update_failure_rate_24h_gauge(
                tenant_id=r.tenant_id,
                agent_id=r.agent_id or "",
                tool_name=r.tool_name,
                rate_pct=r.failure_rate_pct,
            )

        # Cost (last 24h, by tenant+model).
        from cyrenza.models import UsageEventRow
        since = datetime.now(UTC) - timedelta(hours=24)
        stmt = (
            select(
                UsageEventRow.tenant_id,
                UsageEventRow.model_id,
                func.coalesce(func.sum(UsageEventRow.cost_usd), 0.0).label("c"),
            )
            .where(UsageEventRow.created_at >= since)
            .group_by(UsageEventRow.tenant_id, UsageEventRow.model_id)
        )
        for row in (await db.execute(stmt)).all():
            update_cost_last_24h_gauge(
                tenant_id=row.tenant_id,
                model_id=row.model_id or "unknown",
                cost_usd=float(row.c or 0.0),
            )

        # Watcher firings (7d).
        audits = await compute_watcher_audit(db, tenant_id=None)
        for a in audits:
            update_watcher_fires_7d_gauge(
                tenant_id=a.tenant_id,
                watcher_id=a.watcher_id,
                count=a.firing_count_7d,
            )
    # rationale: rollup computation best-effort; partial rollup better than no rollup
    except Exception as e:  # pragma: no cover
        logger.warning("prometheus_gauge_refresh_failed", error=str(e))


# ---------------------------------------------------------------------------
# T12.P6 — reviewer rollup
# ---------------------------------------------------------------------------


@dataclass
class ReviewerRollupRow:
    """One (tenant, reviewer) aggregation over a single weekly window.
    Mirrored onto :class:`ArtifactReviewRollupRow` for persistence."""

    tenant_id: str
    reviewer_model: str
    window_start: datetime
    window_end: datetime
    total_reviews: int
    passed_count: int
    failed_count: int
    not_reviewed_count: int
    blocking_issues: int
    major_issues: int
    minor_issues: int
    failure_class_distribution: dict[str, int] = field(
        default_factory=dict,
    )

    @property
    def pass_rate(self) -> float:
        """Fraction of reviewed artifacts that passed. Vacuously 1.0
        when no reviews occurred (avoids divide-by-zero in drift
        calculations — zero-activity windows are not regressions)."""
        reviewed = self.passed_count + self.failed_count
        if reviewed == 0:
            return 1.0
        return self.passed_count / reviewed


async def rollup_reviewer_outcomes(
    db: AsyncSession,
    *,
    window_start: datetime,
    window_end: datetime,
    tenant_id: str | None = None,
) -> list[ReviewerRollupRow]:
    """Aggregate :class:`ArtifactRow` reviewer outcomes in the given
    window into one row per ``(tenant_id, reviewer_model)``.

    Called nightly by the scheduler. Re-runs are idempotent against
    :class:`ArtifactReviewRollupRow` via the unique index on
    ``(tenant_id, reviewer_model, window_start)`` — a re-run
    overwrites the row with the recomputed counts. Failure-class
    distribution is derived from ``review_issues.[*].code``; codes
    absent from the window don't appear in the dict.

    Returns the computed rows. The caller persists them in a
    separate step so this function is pure compute (useful for
    unit tests + the admin dashboard preview path).
    """
    from cyrenza.models import ArtifactRow

    conditions = [
        ArtifactRow.created_at >= window_start,
        ArtifactRow.created_at < window_end,
    ]
    if tenant_id is not None:
        conditions.append(ArtifactRow.tenant_id == tenant_id)

    stmt = select(ArtifactRow).where(*conditions)
    result = await db.execute(stmt)
    artifacts = result.scalars().all()

    # Bucket by (tenant_id, reviewer_model). reviewer_model is NULL
    # for not-reviewed artifacts — bucket them under the literal
    # string ``"not_reviewed"`` so the rollup carries a single row
    # per bucket with a stable key.
    buckets: dict[tuple[str, str], ReviewerRollupRow] = {}
    for art in artifacts:
        reviewer = art.reviewed_by or "not_reviewed"
        key = (art.tenant_id, reviewer)
        row = buckets.get(key)
        if row is None:
            row = ReviewerRollupRow(
                tenant_id=art.tenant_id,
                reviewer_model=reviewer,
                window_start=window_start,
                window_end=window_end,
                total_reviews=0,
                passed_count=0,
                failed_count=0,
                not_reviewed_count=0,
                blocking_issues=0,
                major_issues=0,
                minor_issues=0,
            )
            buckets[key] = row
        row.total_reviews += 1
        status = (art.review_status or "not_reviewed").lower()
        if status == "passed":
            row.passed_count += 1
        elif status == "failed":
            row.failed_count += 1
        else:
            row.not_reviewed_count += 1
        # Severity + failure-class rollup from review_issues JSONB.
        issues = art.review_issues or []
        for iss in issues:
            if not isinstance(iss, dict):
                continue
            sev = (iss.get("severity") or "").lower()
            if sev == "blocking":
                row.blocking_issues += 1
            elif sev == "major":
                row.major_issues += 1
            elif sev == "minor":
                row.minor_issues += 1
            code = (iss.get("code") or "").strip()
            if code:
                row.failure_class_distribution[code] = (
                    row.failure_class_distribution.get(code, 0) + 1
                )
    return list(buckets.values())


async def persist_reviewer_rollup(
    db: AsyncSession, rows: list[ReviewerRollupRow],
) -> int:
    """Upsert a batch of reviewer rollups. Returns the count written.

    Uses the same dialect-aware upsert pattern as
    :func:`rollup_audit_to_daily` so the nightly scheduler can
    re-run safely without duplicating rows."""
    from cyrenza.models import ArtifactReviewRollupRow

    if not rows:
        return 0

    bind = db.get_bind()
    dialect = bind.dialect.name if bind is not None else "postgresql"

    import hashlib
    import uuid as _uuid

    def _rollup_id(tid: str, reviewer: str, ts: datetime) -> str:
        key = f"{tid}|{reviewer}|{ts.isoformat()}"
        return str(_uuid.UUID(
            hashlib.sha1(key.encode("utf-8")).hexdigest()[:32],
        ))

    written = 0
    for r in rows:
        payload = dict(
            id=_rollup_id(r.tenant_id, r.reviewer_model, r.window_start),
            tenant_id=r.tenant_id,
            reviewer_model=r.reviewer_model,
            window_start=r.window_start,
            window_end=r.window_end,
            total_reviews=r.total_reviews,
            passed_count=r.passed_count,
            failed_count=r.failed_count,
            not_reviewed_count=r.not_reviewed_count,
            blocking_issues=r.blocking_issues,
            major_issues=r.major_issues,
            minor_issues=r.minor_issues,
            failure_class_distribution=r.failure_class_distribution,
        )
        if dialect == "postgresql":
            stmt = pg_insert(ArtifactReviewRollupRow).values(**payload)
            stmt = stmt.on_conflict_do_update(
                index_elements=[
                    "tenant_id", "reviewer_model", "window_start",
                ],
                set_={
                    k: v for k, v in payload.items()
                    if k not in {
                        "id", "tenant_id", "reviewer_model",
                        "window_start",
                    }
                },
            )
        else:
            stmt = sqlite_insert(ArtifactReviewRollupRow).values(**payload)
            stmt = stmt.on_conflict_do_update(
                index_elements=[
                    "tenant_id", "reviewer_model", "window_start",
                ],
                set_={
                    k: v for k, v in payload.items()
                    if k not in {
                        "id", "tenant_id", "reviewer_model",
                        "window_start",
                    }
                },
            )
        await db.execute(stmt)
        written += 1
    await db.commit()
    return written
