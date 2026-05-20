"""Phase G6 — per-workflow learning aggregator.

Reads ``WorkflowOutputEditRow`` + ``WorkflowRunRow`` for a single
workflow within the caller's tenant and computes:

  * Total runs and total edits in the window
  * Edit rate (edits / runs) over the window + week-by-week trend
  * Edit clusters grouped by classification (additions / deletions /
    reformatting / minor — minor is excluded from the cluster surface
    but folded into edit-rate)
  * "Trend direction" — comparing the most-recent 4 weeks vs. the
    prior 4 weeks: declining / stable / improving

The structural moat over Harvey lives here: every catalog procedure
gets sharper for each firm that uses it, because the firm's edits
are clustered + surfaced + (eventually) folded back into the
prompt-override candidate pipeline. Harvey ships templates; Cyrenza
ships templates that learn per-firm.

This aggregator does NOT generate prompt-override candidates — that's
the existing :mod:`cyrenza.learning.prompt_refiner` path, which is
gated separately for admin review. G6 surfaces the data the admin
needs to decide whether the override pipeline should run on a given
workflow.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.learning.edit_clustering import classify_edit
from cyrenza.models import (
    MessageRow,
    WorkflowOutputEditRow,
    WorkflowRunRow,
)


# ---------------------------------------------------------------------------
# Result shapes
# ---------------------------------------------------------------------------


@dataclass
class WeeklyTrendCell:
    """One bucket in the weekly trend series."""
    week_start: datetime
    runs: int
    edits: int

    @property
    def edit_rate(self) -> float:
        if self.runs == 0:
            return 0.0
        return self.edits / self.runs

    def as_dict(self) -> dict[str, Any]:
        return {
            "week_start": self.week_start.isoformat(),
            "runs": self.runs,
            "edits": self.edits,
            "edit_rate": round(self.edit_rate, 4),
        }


@dataclass
class ClusterSummary:
    """One row in the cluster surface — folds same-edit-type rows
    into a single line for the dashboard."""
    edit_type: str
    count: int
    sample_edited_messages: list[str]
    eligible_for_override_review: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "edit_type": self.edit_type,
            "count": self.count,
            "sample_edited_messages": self.sample_edited_messages,
            "eligible_for_override_review": self.eligible_for_override_review,
        }


@dataclass
class WorkflowLearningReport:
    workflow_id: str
    tenant_id: str
    window_days: int
    total_runs: int
    total_edits: int
    weekly_trend: list[WeeklyTrendCell]
    clusters: list[ClusterSummary]
    trend_direction: str  # "declining" / "stable" / "improving" / "insufficient_data"

    @property
    def edit_rate(self) -> float:
        if self.total_runs == 0:
            return 0.0
        return self.total_edits / self.total_runs

    def as_dict(self) -> dict[str, Any]:
        return {
            "workflow_id": self.workflow_id,
            "tenant_id": self.tenant_id,
            "window_days": self.window_days,
            "total_runs": self.total_runs,
            "total_edits": self.total_edits,
            "edit_rate": round(self.edit_rate, 4),
            "weekly_trend": [c.as_dict() for c in self.weekly_trend],
            "clusters": [c.as_dict() for c in self.clusters],
            "trend_direction": self.trend_direction,
        }


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------


def _bucket_week_start(when: datetime) -> datetime:
    """Floor a timestamp to its ISO-week start (Monday UTC, midnight)."""
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    week_start = when - timedelta(days=when.weekday())
    return week_start.replace(
        hour=0, minute=0, second=0, microsecond=0, tzinfo=timezone.utc,
    )


def _classify_trend(weekly: list[WeeklyTrendCell]) -> str:
    """Compare the most-recent 4 weeks against the prior 4 weeks.

    Declining (good): edit_rate falling — workflow getting sharper.
    Improving (bad): edit_rate rising — workflow producing more
                     work for the user. Bad signal; admin should
                     review.
    Stable: change within 2 percentage points.
    Insufficient data: < 8 weeks observed OR < 5 runs in either half.
    """
    if len(weekly) < 8:
        return "insufficient_data"

    # Most recent first in the input list — slice accordingly. Aggregator
    # always builds weeks in chronological order (oldest to newest).
    recent = weekly[-4:]
    prior = weekly[-8:-4]

    recent_runs = sum(c.runs for c in recent)
    prior_runs = sum(c.runs for c in prior)
    if recent_runs < 5 or prior_runs < 5:
        return "insufficient_data"

    recent_rate = sum(c.edits for c in recent) / max(recent_runs, 1)
    prior_rate = sum(c.edits for c in prior) / max(prior_runs, 1)
    delta = recent_rate - prior_rate

    if delta < -0.02:
        return "declining"
    if delta > 0.02:
        return "improving"
    return "stable"


async def compute_workflow_learning_report(
    *,
    session: AsyncSession,
    workflow_id: str,
    tenant_id: str,
    window_days: int = 30,
    sample_size: int = 5,
    min_cluster: int = 5,
) -> WorkflowLearningReport:
    """Compute the per-workflow learning report for the named workflow,
    scoped to the caller's tenant.

    The workflow_id may be platform-owned (catalog procedure) — the
    aggregator queries by ``tenant_id`` on the run + edit rows, so a
    catalog workflow's report reflects the CALLER's firm's edit
    history, not other firms'.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, window_days))

    # Total runs in the window (any status — completed, failed, running).
    runs_stmt = (
        select(WorkflowRunRow)
        .where(
            WorkflowRunRow.workflow_id == workflow_id,
            WorkflowRunRow.tenant_id == tenant_id,
            WorkflowRunRow.started_at >= cutoff,
        )
    )
    runs = list((await session.execute(runs_stmt)).scalars().all())
    total_runs = len(runs)

    # All edits in the window for this workflow + tenant.
    edits_stmt = (
        select(WorkflowOutputEditRow)
        .where(
            WorkflowOutputEditRow.workflow_id == workflow_id,
            WorkflowOutputEditRow.tenant_id == tenant_id,
            WorkflowOutputEditRow.created_at >= cutoff,
        )
        .order_by(WorkflowOutputEditRow.created_at.desc())
    )
    edits = list((await session.execute(edits_stmt)).scalars().all())
    total_edits = len(edits)

    # Build weekly buckets covering the entire window. Always emit
    # one cell per week even if zero runs / zero edits — the trend
    # series visualization needs continuous bins.
    week_starts: list[datetime] = []
    cursor = _bucket_week_start(cutoff)
    end = _bucket_week_start(datetime.now(timezone.utc))
    while cursor <= end:
        week_starts.append(cursor)
        cursor = cursor + timedelta(days=7)

    runs_per_week: dict[datetime, int] = defaultdict(int)
    for r in runs:
        runs_per_week[_bucket_week_start(r.started_at)] += 1
    edits_per_week: dict[datetime, int] = defaultdict(int)
    for e in edits:
        edits_per_week[_bucket_week_start(e.created_at)] += 1

    weekly_trend = [
        WeeklyTrendCell(
            week_start=ws,
            runs=runs_per_week.get(ws, 0),
            edits=edits_per_week.get(ws, 0),
        )
        for ws in week_starts
    ]

    # Cluster the edits by edit_type (using the existing classifier).
    cluster_buckets: dict[str, list[WorkflowOutputEditRow]] = defaultdict(list)
    for e in edits:
        edit_type = classify_edit(e.diff_summary)
        cluster_buckets[edit_type].append(e)

    # Build cluster summaries, excluding "minor" (noise) and emitting
    # one row per non-minor edit_type.
    clusters: list[ClusterSummary] = []
    for edit_type, rows_in_cluster in cluster_buckets.items():
        if edit_type == "minor":
            continue
        # Sample post-edit messages for visibility into what users
        # produced.
        sample_msg_ids = [
            r.message_id for r in rows_in_cluster[:sample_size] if r.message_id
        ]
        samples: list[str] = []
        if sample_msg_ids:
            msg_stmt = select(MessageRow).where(MessageRow.id.in_(sample_msg_ids))
            msg_rows = (await session.execute(msg_stmt)).scalars().all()
            for m in msg_rows:
                content = (m.content or "").strip()
                if content:
                    samples.append(content[:1500])
        clusters.append(
            ClusterSummary(
                edit_type=edit_type,
                count=len(rows_in_cluster),
                sample_edited_messages=samples,
                eligible_for_override_review=(len(rows_in_cluster) >= min_cluster),
            )
        )
    # Sort by count desc — most-edited patterns first.
    clusters.sort(key=lambda c: c.count, reverse=True)

    trend_direction = _classify_trend(weekly_trend)

    return WorkflowLearningReport(
        workflow_id=workflow_id,
        tenant_id=tenant_id,
        window_days=window_days,
        total_runs=total_runs,
        total_edits=total_edits,
        weekly_trend=weekly_trend,
        clusters=clusters,
        trend_direction=trend_direction,
    )
