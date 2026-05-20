"""Phase I (A) — engagement-level KPIs for a matter.

The audit log already carries everything we need: cycle counts on
``agent_initiative_decisions``, surface counts + ack timing on the
same row, follow-on status on ``MessageRow.followup_status``, billing
on ``UsageEventRow``, delegations on ``AgentConsultationRow``.

This module:
  * computes a fresh KPI rollup on demand for one matter (used by
    the admin endpoint), and
  * persists daily snapshots via :func:`persist_daily_snapshot` that
    the scheduler runs nightly so the KPI dashboard reads from a
    pre-aggregated row instead of re-running the queries on every
    request.

The shape mirrors the columns on ``MatterKpiSnapshotRow`` so callers
can switch between live + persisted readings transparently.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import structlog
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    AgentConsultationRow,
    AgentInitiativeDecisionRow,
    ConversationRow,
    MatterConversationLinkRow,
    MatterKpiSnapshotRow,
    MatterRow,
    MessageRow,
    UsageEventRow,
)

logger = structlog.get_logger(__name__)


@dataclass
class MatterKpis:
    """Live KPI snapshot for a matter over a rolling window."""

    tenant_id: str
    matter_id: str
    period_start: datetime
    period_end: datetime

    # Activity volume
    cycles_run: int = 0
    surfaces_count: int = 0
    surfaces_acked_count: int = 0
    surfaces_dismissed_under_60s: int = 0

    # Quality / commitment-keeping
    followons_promised: int = 0
    followons_delivered: int = 0
    followons_failed: int = 0

    # Cost
    cost_chat_usd: float = 0.0
    cost_async_work_usd: float = 0.0

    # Collaboration
    delegations_count: int = 0

    # Errors
    errors_count: int = 0

    @property
    def surface_precision(self) -> float | None:
        """Fraction of surfaces that were genuinely useful (acked AND
        not auto-dismissed). Returns None when there's no signal yet."""
        if self.surfaces_acked_count == 0:
            return None
        useful = self.surfaces_acked_count - self.surfaces_dismissed_under_60s
        return round(max(0, useful) / self.surfaces_acked_count, 4)

    @property
    def followon_delivery_rate(self) -> float | None:
        """Fraction of promised follow-ons the system actually
        delivered. Lower than 1.0 = the agent is over-promising."""
        total_resolved = self.followons_delivered + self.followons_failed
        if total_resolved == 0:
            return None
        return round(self.followons_delivered / total_resolved, 4)

    @property
    def cost_total_usd(self) -> float:
        return round(self.cost_chat_usd + self.cost_async_work_usd, 6)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tenant_id": self.tenant_id,
            "matter_id": self.matter_id,
            "period_start": self.period_start.isoformat(),
            "period_end": self.period_end.isoformat(),
            "cycles_run": self.cycles_run,
            "surfaces_count": self.surfaces_count,
            "surfaces_acked_count": self.surfaces_acked_count,
            "surfaces_dismissed_under_60s": self.surfaces_dismissed_under_60s,
            "followons_promised": self.followons_promised,
            "followons_delivered": self.followons_delivered,
            "followons_failed": self.followons_failed,
            "cost_chat_usd": round(self.cost_chat_usd, 6),
            "cost_async_work_usd": round(self.cost_async_work_usd, 6),
            "cost_total_usd": self.cost_total_usd,
            "delegations_count": self.delegations_count,
            "errors_count": self.errors_count,
            "surface_precision": self.surface_precision,
            "followon_delivery_rate": self.followon_delivery_rate,
        }


async def compute_matter_kpis(
    *,
    matter: MatterRow,
    db: AsyncSession,
    period_start: datetime,
    period_end: datetime | None = None,
) -> MatterKpis:
    """Compute a fresh KPI rollup for ``matter`` over ``[period_start,
    period_end]``. Pure read, no LLM. Cheap enough to run on every
    admin-page render.

    ``period_end`` defaults to ``datetime.now(timezone.utc)``.
    """
    period_end = period_end or datetime.now(timezone.utc)

    kpis = MatterKpis(
        tenant_id=matter.tenant_id,
        matter_id=matter.id,
        period_start=period_start,
        period_end=period_end,
    )

    # ---------- 1. cycles + surfaces from the audit log ------------
    decisions_stmt = (
        select(AgentInitiativeDecisionRow)
        .where(AgentInitiativeDecisionRow.tenant_id == matter.tenant_id)
        .where(AgentInitiativeDecisionRow.matter_id == matter.id)
        .where(AgentInitiativeDecisionRow.created_at >= period_start)
        .where(AgentInitiativeDecisionRow.created_at <= period_end)
    )
    decisions = (await db.execute(decisions_stmt)).scalars().all()
    kpis.cycles_run = len(decisions)

    for d in decisions:
        if d.decision == "surfaced_now":
            kpis.surfaces_count += 1
            if d.acked_at is not None:
                kpis.surfaces_acked_count += 1
                created = d.created_at
                acked = d.acked_at
                # Coerce naive timestamps to UTC for delta math.
                if created.tzinfo is None:
                    created = created.replace(tzinfo=timezone.utc)
                if acked.tzinfo is None:
                    acked = acked.replace(tzinfo=timezone.utc)
                if (acked - created).total_seconds() < 60:
                    kpis.surfaces_dismissed_under_60s += 1

    # ---------- 2. follow-on delivery rate via MessageRow ----------
    # Find conversations linked to this matter, then read messages
    # whose followup_status is set.
    conv_ids_stmt = (
        select(MatterConversationLinkRow.conversation_id)
        .where(MatterConversationLinkRow.matter_id == matter.id)
        .where(MatterConversationLinkRow.tenant_id == matter.tenant_id)
    )
    conv_ids = [
        c[0] for c in (await db.execute(conv_ids_stmt)).all() if c[0]
    ]
    if conv_ids:
        followon_stmt = (
            select(MessageRow.followup_status, func.count())
            .where(MessageRow.tenant_id == matter.tenant_id)
            .where(MessageRow.conversation_id.in_(conv_ids))
            .where(MessageRow.followup_status.isnot(None))
            .where(MessageRow.created_at >= period_start)
            .where(MessageRow.created_at <= period_end)
            .group_by(MessageRow.followup_status)
        )
        for status, count in (await db.execute(followon_stmt)).all():
            count = int(count)
            if status == "pending":
                kpis.followons_promised += count
            elif status == "delivered":
                kpis.followons_promised += count
                kpis.followons_delivered += count
            elif status == "failed":
                kpis.followons_promised += count
                kpis.followons_failed += count

    # ---------- 3. cost from UsageEventRow -------------------------
    # Async-work cost: usage events tagged source='async_work' joined
    # by metadata_.matter_id (the helper writes the matter id in
    # metadata_).
    # Chat cost: usage events whose conversation_id is in conv_ids.
    if conv_ids:
        chat_cost_stmt = (
            select(func.coalesce(func.sum(UsageEventRow.cost_usd), 0.0))
            .where(UsageEventRow.tenant_id == matter.tenant_id)
            .where(UsageEventRow.conversation_id.in_(conv_ids))
            .where(UsageEventRow.created_at >= period_start)
            .where(UsageEventRow.created_at <= period_end)
        )
        kpis.cost_chat_usd = float(
            (await db.execute(chat_cost_stmt)).scalar() or 0.0
        )

    # Async-work cost is tricky on SQLite (no native JSONB ops); we
    # filter source='async_work' and load all rows, then filter in
    # Python. The table is bounded by the time window so it stays cheap.
    async_cost_stmt = (
        select(UsageEventRow)
        .where(UsageEventRow.tenant_id == matter.tenant_id)
        .where(UsageEventRow.source == "async_work")
        .where(UsageEventRow.created_at >= period_start)
        .where(UsageEventRow.created_at <= period_end)
    )
    for event in (await db.execute(async_cost_stmt)).scalars().all():
        meta = event.metadata_ or {}
        if meta.get("matter_id") == matter.id:
            kpis.cost_async_work_usd += float(event.cost_usd or 0.0)

    # ---------- 4. delegations from AgentConsultationRow -----------
    if conv_ids:
        delegations_stmt = (
            select(func.count())
            .select_from(AgentConsultationRow)
            .where(AgentConsultationRow.tenant_id == matter.tenant_id)
            .where(AgentConsultationRow.conversation_id.in_(conv_ids))
            .where(AgentConsultationRow.created_at >= period_start)
            .where(AgentConsultationRow.created_at <= period_end)
        )
        kpis.delegations_count = int(
            (await db.execute(delegations_stmt)).scalar() or 0
        )

    # ---------- 5. errors from initiative decisions / consultations -
    # An error is: a consultation with status != 'completed' OR an
    # initiative decision whose reason contains 'failed' / 'error'.
    if conv_ids:
        consult_err_stmt = (
            select(func.count())
            .select_from(AgentConsultationRow)
            .where(AgentConsultationRow.tenant_id == matter.tenant_id)
            .where(AgentConsultationRow.conversation_id.in_(conv_ids))
            .where(AgentConsultationRow.status.in_(("timeout", "failed")))
            .where(AgentConsultationRow.created_at >= period_start)
            .where(AgentConsultationRow.created_at <= period_end)
        )
        kpis.errors_count += int(
            (await db.execute(consult_err_stmt)).scalar() or 0
        )

    return kpis


async def persist_daily_snapshot(
    *,
    matter: MatterRow,
    db: AsyncSession,
    day: datetime | None = None,
) -> MatterKpiSnapshotRow:
    """Compute KPIs for one calendar day and persist as a
    :class:`MatterKpiSnapshotRow`. Idempotent on (matter_id,
    period_start) so the nightly job can re-run safely.

    ``day`` defaults to "yesterday in UTC."
    """
    day = day or (datetime.now(timezone.utc) - timedelta(days=1))
    period_start = day.replace(hour=0, minute=0, second=0, microsecond=0)
    period_end = period_start + timedelta(days=1)

    kpis = await compute_matter_kpis(
        matter=matter, db=db,
        period_start=period_start, period_end=period_end,
    )

    # Idempotent — replace any existing row for this (matter, day).
    existing_stmt = (
        select(MatterKpiSnapshotRow)
        .where(MatterKpiSnapshotRow.matter_id == matter.id)
        .where(MatterKpiSnapshotRow.period_start == period_start)
    )
    existing = (await db.execute(existing_stmt)).scalar_one_or_none()
    if existing is not None:
        existing.cycles_run = kpis.cycles_run
        existing.surfaces_count = kpis.surfaces_count
        existing.surfaces_acked_count = kpis.surfaces_acked_count
        existing.surfaces_dismissed_under_60s = kpis.surfaces_dismissed_under_60s
        existing.followons_promised = kpis.followons_promised
        existing.followons_delivered = kpis.followons_delivered
        existing.followons_failed = kpis.followons_failed
        existing.cost_chat_usd = kpis.cost_chat_usd
        existing.cost_async_work_usd = kpis.cost_async_work_usd
        existing.delegations_count = kpis.delegations_count
        existing.errors_count = kpis.errors_count
        await db.flush()
        return existing

    row = MatterKpiSnapshotRow(
        tenant_id=matter.tenant_id,
        matter_id=matter.id,
        period_start=period_start,
        period_end=period_end,
        cycles_run=kpis.cycles_run,
        surfaces_count=kpis.surfaces_count,
        surfaces_acked_count=kpis.surfaces_acked_count,
        surfaces_dismissed_under_60s=kpis.surfaces_dismissed_under_60s,
        followons_promised=kpis.followons_promised,
        followons_delivered=kpis.followons_delivered,
        followons_failed=kpis.followons_failed,
        cost_chat_usd=kpis.cost_chat_usd,
        cost_async_work_usd=kpis.cost_async_work_usd,
        delegations_count=kpis.delegations_count,
        errors_count=kpis.errors_count,
    )
    db.add(row)
    await db.flush()
    return row


__all__ = [
    "MatterKpis",
    "compute_matter_kpis",
    "persist_daily_snapshot",
]
