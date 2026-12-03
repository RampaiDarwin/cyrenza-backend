"""Authenticated review surface for governed CRE valuation runs."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.cre.valuation import ValuationInputError, review_governed_valuation
from cyrenza.models import DealValuationRunRow
from cyrenza.security.deal_access import require_deal_access
from cyrenza.security.derived_access import require_analysis_evidence_access

router = APIRouter(tags=["cre-valuation"])


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ValuationReviewRequest(_StrictModel):
    review_status: Literal["approved", "rejected"]
    note: str | None = Field(None, max_length=10_000)


class ValuationRunResponse(BaseModel):
    valuation_run_id: str
    deal_id: str
    professional_work_id: str
    status: str
    review_status: str
    valuation_date: date
    currency: str
    methods: list[str]
    source_snapshot: dict[str, Any]
    assumptions: dict[str, Any]
    market_evidence: list[dict[str, Any]]
    method_results: list[dict[str, Any]]
    conclusion: dict[str, Any]
    warnings: list[dict[str, Any]]
    input_hash: str
    review_note: str | None
    reviewed_by_user_id: str | None
    reviewed_at: datetime | None
    completed_at: datetime
    created_at: datetime


@router.get(
    "/deals/{deal_id}/valuation/runs",
    response_model=list[ValuationRunResponse],
)
async def list_valuation_runs(
    deal_id: str,
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    deal = await _load_deal(deal_id, auth, session)
    await require_workspace_member(
        deal.workspace_id, auth, session, min_role="viewer",
    )
    rows = list((await session.scalars(
        select(DealValuationRunRow).where(
            DealValuationRunRow.tenant_id == auth.tenant_id,
            DealValuationRunRow.deal_id == deal.id,
        ).order_by(DealValuationRunRow.created_at.desc()).limit(limit)
    )).all())
    visible = []
    for row in rows:
        try:
            await require_analysis_evidence_access(run=row, auth=auth, session=session)
        except HTTPException as exc:
            if exc.status_code not in {403, 404}:
                raise
        else:
            visible.append(_serialize(row))
    return visible


@router.get(
    "/deals/{deal_id}/valuation/runs/{run_id}",
    response_model=ValuationRunResponse,
)
async def get_valuation_run(
    deal_id: str,
    run_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    deal = await _load_deal(deal_id, auth, session)
    await require_workspace_member(
        deal.workspace_id, auth, session, min_role="viewer",
    )
    run = await _load_run(run_id, deal, auth, session)
    return _serialize(run)


@router.post(
    "/deals/{deal_id}/valuation/runs/{run_id}/review",
    response_model=ValuationRunResponse,
)
async def review_valuation_run(
    deal_id: str,
    run_id: str,
    body: ValuationReviewRequest = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    deal = await _load_deal(deal_id, auth, session)
    await require_workspace_member(
        deal.workspace_id, auth, session, min_role="editor",
    )
    run = await _load_run(run_id, deal, auth, session)
    try:
        reviewed = await review_governed_valuation(
            session,
            deal=deal,
            run=run,
            user_id=auth.user_id,
            review_status=body.review_status,
            note=body.note,
        )
    except ValuationInputError as exc:
        raise HTTPException(409, str(exc)) from exc
    return _serialize(reviewed)


async def _load_deal(deal_id, auth, session):
    return await require_deal_access(
        deal_id=deal_id,
        auth=auth,
        session=session,
    )


async def _load_run(run_id, deal, auth, session):
    run = await session.get(DealValuationRunRow, run_id)
    if run is None or run.tenant_id != auth.tenant_id or run.deal_id != deal.id:
        raise HTTPException(404, "Valuation run not found")
    await require_analysis_evidence_access(run=run, auth=auth, session=session)
    return run


def _serialize(row: DealValuationRunRow) -> dict[str, Any]:
    return {
        "valuation_run_id": row.id,
        "deal_id": row.deal_id,
        "professional_work_id": row.professional_work_id,
        "status": row.status,
        "review_status": row.review_status,
        "valuation_date": row.valuation_date,
        "currency": row.currency,
        "methods": row.methods or [],
        "source_snapshot": row.source_snapshot or {},
        "assumptions": row.assumptions or {},
        "market_evidence": row.market_evidence or [],
        "method_results": row.method_results or [],
        "conclusion": row.conclusion or {},
        "warnings": row.warnings or [],
        "input_hash": row.input_hash,
        "review_note": row.review_note,
        "reviewed_by_user_id": row.reviewed_by_user_id,
        "reviewed_at": row.reviewed_at,
        "completed_at": row.completed_at,
        "created_at": row.created_at,
    }


__all__ = ["router"]
