"""Capability 2 — admin endpoints for the learning-effectiveness
dashboard.

Reads the weekly rollup rows written by the scheduled job at
``scheduler/runner._run_learning_effectiveness_rollup``. The FE
admin dashboard uses these endpoints to render 8-week trend lines
per agent so a tenant can watch the "is the learning loop working?"
signal evolve.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_admin
from cyrenza.models import TenantLearningEffectivenessRow

router = APIRouter(tags=["admin", "learning"])


class EffectivenessCellResponse(BaseModel):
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
    reviewer_pass_rate_delta: float | None
    artifact_edit_rate_delta: float | None
    avg_quality_score_delta: float | None
    avg_eval_composite_delta: float | None


class EffectivenessResponse(BaseModel):
    tenant_id: str
    weeks_requested: int
    rows: list[EffectivenessCellResponse]


@router.get(
    "/admin/learning/effectiveness",
    response_model=EffectivenessResponse,
)
async def get_learning_effectiveness(
    weeks: int = Query(8, ge=1, le=52),
    agent_id: str | None = Query(None, max_length=100),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return the last ``weeks`` worth of learning-effectiveness rows
    for the calling tenant. Optionally filtered by ``agent_id``.

    Rows come back newest-first; the FE renders them in reverse chrono
    order for a left-to-right trend line.
    """
    require_admin(auth)
    cutoff = datetime.now(UTC) - timedelta(days=weeks * 7)
    stmt = (
        select(TenantLearningEffectivenessRow)
        .where(
            TenantLearningEffectivenessRow.tenant_id == auth.tenant_id,
            TenantLearningEffectivenessRow.window_start >= cutoff,
        )
        .order_by(TenantLearningEffectivenessRow.window_start.desc())
    )
    if agent_id:
        stmt = stmt.where(
            TenantLearningEffectivenessRow.agent_id == agent_id,
        )
    rows = list((await session.execute(stmt)).scalars().all())
    return EffectivenessResponse(
        tenant_id=auth.tenant_id,
        weeks_requested=weeks,
        rows=[
            EffectivenessCellResponse(
                agent_id=r.agent_id,
                window_start=r.window_start,
                window_end=r.window_end,
                artifact_count=r.artifact_count,
                reviewed_count=r.reviewed_count,
                edited_count=r.edited_count,
                eval_count=r.eval_count,
                reviewer_pass_rate=r.reviewer_pass_rate,
                artifact_edit_rate=r.artifact_edit_rate,
                avg_quality_score=r.avg_quality_score,
                avg_eval_composite=r.avg_eval_composite,
                reviewer_pass_rate_delta=r.reviewer_pass_rate_delta,
                artifact_edit_rate_delta=r.artifact_edit_rate_delta,
                avg_quality_score_delta=r.avg_quality_score_delta,
                avg_eval_composite_delta=r.avg_eval_composite_delta,
            )
            for r in rows
        ],
    )
