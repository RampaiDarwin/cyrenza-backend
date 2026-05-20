"""Phase G6 — admin endpoint surfacing per-workflow learning data.

``GET /v1/admin/workflows/{workflow_id}/learning?window_days=30``

Tenant admins use this to see how a specific workflow is performing
inside their firm: total runs, total edits, edit rate, week-by-week
trend, and clustered edit patterns. The structural moat over Harvey
templates lives here — a Cyrenza customer can watch their workflows
get sharper over time, with concrete edit patterns visible.

Works for both user-saved workflows AND platform catalog workflows.
For catalog workflows, the report still scopes to the CALLER's tenant
— the firm sees ITS OWN edit history of the catalog procedure, not
other firms'.

The endpoint does not run any LLM. It's purely an aggregation surface
over rows already written by ``POST /v1/workflows/{id}/runs/{run_id}/edits``.
The prompt-override-candidate pipeline (which DOES run LLM) stays in
:mod:`cyrenza.learning.prompt_refiner` and is gated by the existing
admin-approval queue at ``/v1/admin/firm-knowledge/prompt-override-queue``.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.models import WorkflowRow
from cyrenza.routers.admin._common import require_admin_role
from cyrenza.workflows.learning_aggregator import (
    compute_workflow_learning_report,
)


router = APIRouter(tags=["admin", "workflow_learning"])


class WeeklyTrendOut(BaseModel):
    week_start: str
    runs: int
    edits: int
    edit_rate: float


class ClusterOut(BaseModel):
    edit_type: str
    count: int
    sample_edited_messages: list[str]
    eligible_for_override_review: bool


class WorkflowLearningResponse(BaseModel):
    workflow_id: str
    workflow_name: str | None
    is_catalog_entry: bool
    tenant_id: str
    window_days: int
    total_runs: int
    total_edits: int
    edit_rate: float
    weekly_trend: list[WeeklyTrendOut]
    clusters: list[ClusterOut]
    trend_direction: str


@router.get(
    "/admin/workflows/{workflow_id}/learning",
    response_model=WorkflowLearningResponse,
)
async def get_workflow_learning_report(
    workflow_id: str,
    window_days: int = Query(30, ge=7, le=365),
    auth: AuthContext = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> WorkflowLearningResponse:
    """Return learning data for the named workflow, scoped to the
    caller's tenant.

    For platform catalog workflows the workflow row itself lives in
    the platform tenant and is reached via admin bypass (read-only).
    The runs + edits queried for the report scope to the caller's
    tenant — the firm sees its own edit history of the catalog
    procedure, never another firm's.
    """
    require_admin_role(auth)

    # Look up the workflow's name + catalog flag for the response. If
    # it's a catalog workflow, it lives in the platform tenant —
    # we need admin bypass to read across the tenant boundary on
    # Postgres. SQLite (test fixture) has no RLS so the bypass is a
    # no-op there.
    bind = await session.connection()
    if bind.dialect.name == "postgresql":
        await session.execute(text("SET LOCAL app.is_admin = 'true'"))

    workflow = await session.get(WorkflowRow, workflow_id)
    if workflow is None:
        raise HTTPException(404, "Workflow not found")

    # Tenant-isolation enforcement: a user-saved workflow must belong
    # to the caller's tenant. Catalog workflows live in the platform
    # tenant and are visible to every authenticated admin (the report
    # filters edit data to the caller's tenant anyway).
    if not workflow.is_catalog_entry and workflow.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workflow not found")

    report = await compute_workflow_learning_report(
        session=session,
        workflow_id=workflow_id,
        tenant_id=auth.tenant_id,
        window_days=window_days,
    )

    return WorkflowLearningResponse(
        workflow_id=report.workflow_id,
        workflow_name=workflow.name,
        is_catalog_entry=workflow.is_catalog_entry,
        tenant_id=report.tenant_id,
        window_days=report.window_days,
        total_runs=report.total_runs,
        total_edits=report.total_edits,
        edit_rate=round(report.edit_rate, 4),
        weekly_trend=[
            WeeklyTrendOut(**c.as_dict()) for c in report.weekly_trend
        ],
        clusters=[
            ClusterOut(**c.as_dict()) for c in report.clusters
        ],
        trend_direction=report.trend_direction,
    )
