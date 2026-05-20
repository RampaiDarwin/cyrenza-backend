"""Capability 2 — per-tenant weekly learning-effectiveness rollup.

The April 2026 audit surfaced a measurement gap: the edit-clustering /
refinement / shadow-test / promote pipeline is code-complete and runs
nightly, but there is no dashboard that answers "is this tenant's
agent getting better week over week?" Without that signal, every
claim about Cyrenza's firm-learning moat is unprovable.

This module computes one ``TenantLearningEffectivenessRow`` per
(tenant_id, agent_id, window_start) from three live sources:

  * ArtifactRow + ConversationRow — gives us artifact counts,
    reviewer pass rate, and mean composite quality score per agent.
  * WorkflowOutputEditRow + MessageRow + ConversationRow — gives
    us the artifact edit rate (users rewrote the output).
  * AgentEvalRunRow — gives us the offline eval composite score,
    global-but-agent-scoped (prompts are shared across tenants).

The rollup is called weekly by the scheduler. It writes rows under
admin bypass because the computation is cross-tenant by design, but
every metric it emits is tenant-scoped on the row itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    AgentEvalRunRow,
    ArtifactRow,
    ConversationRow,
    MessageRow,
    TenantLearningEffectivenessRow,
    WorkflowOutputEditRow,
)

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class EffectivenessCell:
    """One row's worth of metrics before we write it to the DB."""

    tenant_id: str
    agent_id: str
    window_start: datetime
    window_end: datetime
    artifact_count: int
    reviewed_count: int
    edited_count: int
    eval_count: int
    reviewer_pass_rate: float | None
    artifact_edit_rate: float | None
    avg_quality_score: float | None
    avg_eval_composite: float | None


async def compute_effectiveness_for_window(
    session: AsyncSession,
    *,
    window_start: datetime,
    window_end: datetime,
) -> list[EffectivenessCell]:
    """Scan artifacts + edits + eval runs in the window; group by
    (tenant_id, agent_id); emit one cell per group.

    Tenants with zero artifacts AND zero eval runs in the window are
    dropped — we'd be writing a row of NULLs that carries no signal.
    """
    # ---- Artifact-derived signals (per tenant, per agent) ----
    # Join artifacts → conversations to get the agent_id for each
    # artifact. Skip rows without an agent_id (pre-T5 legacy artifacts).
    artifact_stmt = (
        select(
            ArtifactRow.tenant_id.label("tenant_id"),
            ConversationRow.agent_id.label("agent_id"),
            func.count(ArtifactRow.id).label("artifact_count"),
            func.sum(func.cast(ArtifactRow.review_status != "not_reviewed", sa_int_type())).label("reviewed_count"),
            func.sum(func.cast(ArtifactRow.review_status == "passed", sa_int_type())).label("passed_count"),
            func.avg(ArtifactRow.quality_score).label("avg_quality_score"),
        )
        .join(ConversationRow, ArtifactRow.conversation_id == ConversationRow.id)
        .where(
            ArtifactRow.created_at >= window_start,
            ArtifactRow.created_at < window_end,
            ArtifactRow.deleted_at.is_(None),
            ConversationRow.agent_id.isnot(None),
        )
        .group_by(ArtifactRow.tenant_id, ConversationRow.agent_id)
    )
    artifact_rows = (await session.execute(artifact_stmt)).all()

    # ---- Edit signal (WorkflowOutputEditRow → Message → Conversation → agent) ----
    edit_stmt = (
        select(
            WorkflowOutputEditRow.tenant_id.label("tenant_id"),
            ConversationRow.agent_id.label("agent_id"),
            func.count(WorkflowOutputEditRow.id).label("edited_count"),
        )
        .join(MessageRow, WorkflowOutputEditRow.message_id == MessageRow.id)
        .join(ConversationRow, MessageRow.conversation_id == ConversationRow.id)
        .where(
            WorkflowOutputEditRow.created_at >= window_start,
            WorkflowOutputEditRow.created_at < window_end,
            ConversationRow.agent_id.isnot(None),
        )
        .group_by(WorkflowOutputEditRow.tenant_id, ConversationRow.agent_id)
    )
    edit_rows = (await session.execute(edit_stmt)).all()

    # ---- Offline eval composite (global by agent, not per tenant) ----
    eval_stmt = (
        select(
            AgentEvalRunRow.agent_id.label("agent_id"),
            func.count(AgentEvalRunRow.id).label("eval_count"),
            func.avg(AgentEvalRunRow.composite_score).label("avg_eval_composite"),
        )
        .where(
            AgentEvalRunRow.run_at >= window_start,
            AgentEvalRunRow.run_at < window_end,
            AgentEvalRunRow.composite_score.isnot(None),
        )
        .group_by(AgentEvalRunRow.agent_id)
    )
    eval_rows = (await session.execute(eval_stmt)).all()
    eval_by_agent = {row.agent_id: (row.eval_count, row.avg_eval_composite) for row in eval_rows}

    # ---- Merge into cells ----
    artifacts_by_key: dict[tuple[str, str], Any] = {(r.tenant_id, r.agent_id): r for r in artifact_rows}
    edits_by_key: dict[tuple[str, str], int] = {(r.tenant_id, r.agent_id): r.edited_count for r in edit_rows}

    cells: list[EffectivenessCell] = []
    for (tenant_id, agent_id), a in artifacts_by_key.items():
        artifact_count = int(a.artifact_count or 0)
        reviewed_count = int(a.reviewed_count or 0)
        passed_count = int(a.passed_count or 0)
        edited_count = int(edits_by_key.get((tenant_id, agent_id), 0))
        eval_count, avg_eval = eval_by_agent.get(agent_id, (0, None))

        reviewer_pass_rate = passed_count / reviewed_count if reviewed_count > 0 else None
        artifact_edit_rate = edited_count / artifact_count if artifact_count > 0 else None

        cells.append(
            EffectivenessCell(
                tenant_id=tenant_id,
                agent_id=agent_id,
                window_start=window_start,
                window_end=window_end,
                artifact_count=artifact_count,
                reviewed_count=reviewed_count,
                edited_count=edited_count,
                eval_count=int(eval_count or 0),
                reviewer_pass_rate=reviewer_pass_rate,
                artifact_edit_rate=artifact_edit_rate,
                avg_quality_score=(float(a.avg_quality_score) if a.avg_quality_score is not None else None),
                avg_eval_composite=(float(avg_eval) if avg_eval is not None else None),
            )
        )
    return cells


async def persist_effectiveness_cells(
    session: AsyncSession,
    cells: list[EffectivenessCell],
) -> int:
    """Idempotent upsert on (tenant_id, agent_id, window_start).

    Each cell is written with its prior-week comparison resolved inline.
    Falls back to plain SELECT + UPDATE on SQLite (unit-test mode) since
    the PG ON CONFLICT construct only maps to Postgres.
    """
    written = 0
    for cell in cells:
        prior = await _prior_week_row(
            session,
            tenant_id=cell.tenant_id,
            agent_id=cell.agent_id,
            window_start=cell.window_start,
        )

        def _delta(current: float | None, old: float | None) -> float | None:
            if current is None or old is None:
                return None
            return current - old

        values = dict(
            tenant_id=cell.tenant_id,
            agent_id=cell.agent_id,
            window_start=cell.window_start,
            window_end=cell.window_end,
            artifact_count=cell.artifact_count,
            reviewed_count=cell.reviewed_count,
            edited_count=cell.edited_count,
            eval_count=cell.eval_count,
            reviewer_pass_rate=cell.reviewer_pass_rate,
            artifact_edit_rate=cell.artifact_edit_rate,
            avg_quality_score=cell.avg_quality_score,
            avg_eval_composite=cell.avg_eval_composite,
            reviewer_pass_rate_delta=_delta(
                cell.reviewer_pass_rate,
                prior.reviewer_pass_rate if prior else None,
            ),
            artifact_edit_rate_delta=_delta(
                cell.artifact_edit_rate,
                prior.artifact_edit_rate if prior else None,
            ),
            avg_quality_score_delta=_delta(
                cell.avg_quality_score,
                prior.avg_quality_score if prior else None,
            ),
            avg_eval_composite_delta=_delta(
                cell.avg_eval_composite,
                prior.avg_eval_composite if prior else None,
            ),
        )

        dialect = session.bind.dialect.name if session.bind else "postgresql"
        if dialect == "postgresql":
            stmt = pg_insert(TenantLearningEffectivenessRow).values(**values)
            stmt = stmt.on_conflict_do_update(
                index_elements=["tenant_id", "agent_id", "window_start"],
                set_={
                    k: v
                    for k, v in values.items()
                    if k
                    not in (
                        "tenant_id",
                        "agent_id",
                        "window_start",
                    )
                },
            )
            await session.execute(stmt)
        else:
            # SQLite / other — upsert via SELECT then UPDATE / INSERT.
            existing_stmt = select(TenantLearningEffectivenessRow).where(
                and_(
                    TenantLearningEffectivenessRow.tenant_id == cell.tenant_id,
                    TenantLearningEffectivenessRow.agent_id == cell.agent_id,
                    TenantLearningEffectivenessRow.window_start == cell.window_start,
                )
            )
            existing = (await session.execute(existing_stmt)).scalar_one_or_none()
            if existing is None:
                session.add(TenantLearningEffectivenessRow(**values))
            else:
                for k, v in values.items():
                    if k in ("tenant_id", "agent_id", "window_start"):
                        continue
                    setattr(existing, k, v)
        written += 1
    return written


async def _prior_week_row(
    session: AsyncSession,
    *,
    tenant_id: str,
    agent_id: str,
    window_start: datetime,
) -> TenantLearningEffectivenessRow | None:
    """Fetch the most recent effectiveness row strictly before
    ``window_start`` — used to compute deltas."""
    stmt = (
        select(TenantLearningEffectivenessRow)
        .where(
            TenantLearningEffectivenessRow.tenant_id == tenant_id,
            TenantLearningEffectivenessRow.agent_id == agent_id,
            TenantLearningEffectivenessRow.window_start < window_start,
        )
        .order_by(TenantLearningEffectivenessRow.window_start.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def run_weekly_rollup(session: AsyncSession) -> int:
    """Scheduler entry point. Computes + persists effectiveness rows
    for the window ``(now - 7d, now)``. Returns the number of rows
    written so the caller can log it."""
    window_end = datetime.now(UTC)
    window_start = window_end - timedelta(days=7)
    cells = await compute_effectiveness_for_window(
        session,
        window_start=window_start,
        window_end=window_end,
    )
    if not cells:
        logger.info(
            "learning_effectiveness_no_data",
            window_start=window_start.isoformat(),
            window_end=window_end.isoformat(),
        )
        return 0
    written = await persist_effectiveness_cells(session, cells)
    logger.info(
        "learning_effectiveness_rollup",
        window_start=window_start.isoformat(),
        window_end=window_end.isoformat(),
        rows_written=written,
    )
    return written


def sa_int_type():
    """Small indirection so the SQL CAST(boolean -> int) pattern works
    on both Postgres (where booleans exist) and SQLite (where the
    comparison already returns 0/1)."""
    from sqlalchemy import Integer

    return Integer
