"""Phase H Week 9 — initiative-decider drift detection.

Two failure modes are worth alerting on:

  * **Over-surfacing** — the decider routes too many decisions to
    ``surfaced_now``. Spam is the default failure mode of any proactive
    system. The signal: surface-rate per matter per day exceeds the
    user-facing cap meaningfully often, or the surfaced-now share of
    total decisions drifts above a baseline.

  * **Stale surfaces** — surfaced messages are landing but the user is
    dismissing them without reading (low precision). The signal: ack
    happens within seconds (auto-dismiss flick) instead of minutes
    (read + decide). The decider is producing low-value surfaces.

This module computes the per-tenant distribution + ack metrics over a
rolling window and exposes them through the admin observability path.
The actual alert wiring (PagerDuty, etc.) plugs in via the existing
drift-alert infrastructure used for reviewer-pass-rate drift.

Returns a structured snapshot — counts per decision type, surface-rate
per matter, ack-rate, median time-to-ack — that an operator can
inspect and that the alerting layer reads.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import AgentInitiativeDecisionRow, MatterRow

logger = structlog.get_logger(__name__)


@dataclass
class InitiativeDriftSnapshot:
    """One snapshot of decider behavior for a tenant + window."""

    tenant_id: str
    window_hours: int
    total_decisions: int
    decisions_by_action: dict[str, int] = field(default_factory=dict)

    # surfaced_now-specific:
    surfaced_count: int = 0
    surfaces_acked_count: int = 0
    surfaces_acked_within_60s: int = 0  # auto-dismiss flick signal
    median_ack_seconds: float | None = None

    # Per-matter:
    matters_touched: int = 0
    matters_with_surface: int = 0
    max_surfaces_per_matter: int = 0  # which matter is being spammed

    def surface_rate(self) -> float:
        """surfaced_now / total_decisions in this window. Drift alert
        fires when this climbs above baseline + tolerance."""
        if self.total_decisions == 0:
            return 0.0
        return self.surfaced_count / self.total_decisions

    def ack_rate(self) -> float:
        """surfaces_acked_count / surfaced_count. Low ack rate is
        normal (users don't always dismiss); the alerting signal is the
        auto-dismiss-flick rate, not this."""
        if self.surfaced_count == 0:
            return 0.0
        return self.surfaces_acked_count / self.surfaced_count

    def auto_dismiss_rate(self) -> float:
        """surfaces_acked_within_60s / surfaces_acked_count. High here =
        the user is reflexively dismissing without reading. The decider
        is producing low-value surfaces."""
        if self.surfaces_acked_count == 0:
            return 0.0
        return self.surfaces_acked_within_60s / self.surfaces_acked_count

    def to_dict(self) -> dict[str, Any]:
        return {
            "tenant_id": self.tenant_id,
            "window_hours": self.window_hours,
            "total_decisions": self.total_decisions,
            "decisions_by_action": dict(self.decisions_by_action),
            "surfaced_count": self.surfaced_count,
            "surfaces_acked_count": self.surfaces_acked_count,
            "surfaces_acked_within_60s": self.surfaces_acked_within_60s,
            "median_ack_seconds": self.median_ack_seconds,
            "matters_touched": self.matters_touched,
            "matters_with_surface": self.matters_with_surface,
            "max_surfaces_per_matter": self.max_surfaces_per_matter,
            "surface_rate": round(self.surface_rate(), 4),
            "ack_rate": round(self.ack_rate(), 4),
            "auto_dismiss_rate": round(self.auto_dismiss_rate(), 4),
        }


async def compute_initiative_drift(
    *,
    tenant_id: str,
    db: AsyncSession,
    window_hours: int = 168,  # 7 days
    now: datetime | None = None,
) -> InitiativeDriftSnapshot:
    """Compute a drift snapshot for ``tenant_id`` over the last
    ``window_hours``. Cheap query — count + group-by on the audit log.

    Returns a structured snapshot the admin endpoint serialises and
    the alerting layer reads.
    """
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=window_hours)

    # Total + counts by action.
    stmt = (
        select(
            AgentInitiativeDecisionRow.decision,
            func.count().label("n"),
        )
        .where(AgentInitiativeDecisionRow.tenant_id == tenant_id)
        .where(AgentInitiativeDecisionRow.created_at >= cutoff)
        .group_by(AgentInitiativeDecisionRow.decision)
    )
    by_action = {
        action: int(n) for action, n in (await db.execute(stmt)).all()
    }
    total = sum(by_action.values())
    surfaced = by_action.get("surfaced_now", 0)

    # Ack-related metrics — only for surfaced_now rows.
    surfaces_acked = 0
    surfaces_acked_within_60s = 0
    ack_durations_s: list[float] = []
    if surfaced > 0:
        ack_stmt = (
            select(
                AgentInitiativeDecisionRow.created_at,
                AgentInitiativeDecisionRow.acked_at,
            )
            .where(AgentInitiativeDecisionRow.tenant_id == tenant_id)
            .where(AgentInitiativeDecisionRow.decision == "surfaced_now")
            .where(AgentInitiativeDecisionRow.created_at >= cutoff)
            .where(AgentInitiativeDecisionRow.acked_at.isnot(None))
        )
        for created, acked in (await db.execute(ack_stmt)).all():
            surfaces_acked += 1
            # SQLite drops tz on roundtrip; coerce to UTC for delta math.
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            if acked.tzinfo is None:
                acked = acked.replace(tzinfo=timezone.utc)
            seconds = (acked - created).total_seconds()
            ack_durations_s.append(seconds)
            if seconds < 60:
                surfaces_acked_within_60s += 1

    median_ack_seconds: float | None = None
    if ack_durations_s:
        ack_durations_s.sort()
        mid = len(ack_durations_s) // 2
        if len(ack_durations_s) % 2 == 1:
            median_ack_seconds = ack_durations_s[mid]
        else:
            median_ack_seconds = (
                ack_durations_s[mid - 1] + ack_durations_s[mid]
            ) / 2.0

    # Per-matter metrics — how many matters touched, max-surfaces-per-matter.
    matter_stmt = (
        select(
            AgentInitiativeDecisionRow.matter_id,
            func.count().label("n"),
            func.sum(
                # SQLAlchemy can't case-when easily; use a manual filter
                # by selecting twice and joining. Cheaper: post-process
                # a single-pass count below.
                func.coalesce(func.length(AgentInitiativeDecisionRow.decision), 0)
            ).label("_unused"),
        )
        .where(AgentInitiativeDecisionRow.tenant_id == tenant_id)
        .where(AgentInitiativeDecisionRow.created_at >= cutoff)
        .group_by(AgentInitiativeDecisionRow.matter_id)
    )
    matters_seen = (await db.execute(matter_stmt)).all()
    matters_touched = len(matters_seen)

    surface_per_matter_stmt = (
        select(
            AgentInitiativeDecisionRow.matter_id,
            func.count().label("n"),
        )
        .where(AgentInitiativeDecisionRow.tenant_id == tenant_id)
        .where(AgentInitiativeDecisionRow.decision == "surfaced_now")
        .where(AgentInitiativeDecisionRow.created_at >= cutoff)
        .group_by(AgentInitiativeDecisionRow.matter_id)
    )
    surface_per_matter = (await db.execute(surface_per_matter_stmt)).all()
    matters_with_surface = len(surface_per_matter)
    max_surfaces_per_matter = (
        max((int(n) for _mid, n in surface_per_matter), default=0)
    )

    return InitiativeDriftSnapshot(
        tenant_id=tenant_id,
        window_hours=window_hours,
        total_decisions=total,
        decisions_by_action=by_action,
        surfaced_count=surfaced,
        surfaces_acked_count=surfaces_acked,
        surfaces_acked_within_60s=surfaces_acked_within_60s,
        median_ack_seconds=median_ack_seconds,
        matters_touched=matters_touched,
        matters_with_surface=matters_with_surface,
        max_surfaces_per_matter=max_surfaces_per_matter,
    )


def evaluate_drift_alerts(
    snapshot: InitiativeDriftSnapshot,
    *,
    surface_rate_ceiling: float = 0.30,
    auto_dismiss_ceiling: float = 0.50,
    max_surfaces_per_matter_ceiling: int = 10,
) -> list[dict[str, Any]]:
    """Translate a snapshot into a list of alert payloads. Returns an
    empty list when nothing's drifting.

    Three rules today:

    1. **Over-surfacing** — surface_rate climbs above the ceiling
       (default 30% of decisions). The decider is biased away from
       silence.

    2. **Auto-dismiss spam** — > ``auto_dismiss_ceiling`` of acked
       surfaces are dismissed within 60s. Users are reflexively
       clearing the inbox without reading; the decider is producing
       low-value surfaces.

    3. **Per-matter spam** — at least one matter received more than
       ``max_surfaces_per_matter_ceiling`` surfaces in the window. A
       single matter being hammered is its own failure mode (likely a
       trigger source firing too often).
    """
    alerts: list[dict[str, Any]] = []
    if snapshot.total_decisions == 0:
        return alerts

    if snapshot.surface_rate() > surface_rate_ceiling:
        alerts.append({
            "kind": "initiative_decider_over_surfacing",
            "tenant_id": snapshot.tenant_id,
            "window_hours": snapshot.window_hours,
            "surface_rate": round(snapshot.surface_rate(), 4),
            "ceiling": surface_rate_ceiling,
            "surfaced_count": snapshot.surfaced_count,
            "total_decisions": snapshot.total_decisions,
        })

    if snapshot.auto_dismiss_rate() > auto_dismiss_ceiling and \
            snapshot.surfaces_acked_count >= 5:
        alerts.append({
            "kind": "initiative_decider_auto_dismiss_spam",
            "tenant_id": snapshot.tenant_id,
            "window_hours": snapshot.window_hours,
            "auto_dismiss_rate": round(snapshot.auto_dismiss_rate(), 4),
            "ceiling": auto_dismiss_ceiling,
            "auto_dismissed": snapshot.surfaces_acked_within_60s,
            "total_acked": snapshot.surfaces_acked_count,
        })

    if snapshot.max_surfaces_per_matter > max_surfaces_per_matter_ceiling:
        alerts.append({
            "kind": "initiative_decider_per_matter_spam",
            "tenant_id": snapshot.tenant_id,
            "window_hours": snapshot.window_hours,
            "max_surfaces_per_matter": snapshot.max_surfaces_per_matter,
            "ceiling": max_surfaces_per_matter_ceiling,
        })

    return alerts


__all__ = [
    "InitiativeDriftSnapshot",
    "compute_initiative_drift",
    "evaluate_drift_alerts",
]
