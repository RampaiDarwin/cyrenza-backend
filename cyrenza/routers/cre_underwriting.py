"""Deal-native acquisition underwriting run APIs."""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.cre.underwriting import (
    UnderwritingReadinessError,
    execute_acquisition_underwriting,
)
from cyrenza.models import (
    ArtifactRow,
    DealRow,
    DealUnderwritingRunRow,
    DealUnderwritingScenarioRow,
)

router = APIRouter(tags=["cre-underwriting"])


class UnderwritingRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purchase_price: Decimal | None = Field(None, gt=0)
    cap_rate: Decimal = Field(..., gt=0, lt=1)
    annual_rate: Decimal = Field(..., ge=0, lt=1)
    vacancy_rate: Decimal | None = Field(None, ge=0, lt=1)
    gpr_annual: Decimal | None = Field(None, ge=0)
    other_income: Decimal | None = Field(None, ge=0)
    opex_taxes: Decimal | None = Field(None, ge=0)
    opex_insurance: Decimal | None = Field(None, ge=0)
    opex_utilities: Decimal | None = Field(None, ge=0)
    opex_maintenance: Decimal | None = Field(None, ge=0)
    opex_other: Decimal | None = Field(None, ge=0)
    mgmt_fee_rate: Decimal | None = Field(None, ge=0, lt=1)
    reserves: Decimal | None = Field(None, ge=0)
    max_ltv: Decimal | None = Field(None, gt=0, le=1)
    min_dscr: Decimal | None = Field(None, gt=0)
    min_debt_yield: Decimal | None = Field(None, gt=0, lt=1)
    amort_years: int | None = Field(None, ge=1, le=50)
    variance_override_reason: str | None = Field(None, min_length=10, max_length=4000)
    diligence_override_reason: str | None = Field(None, min_length=10, max_length=4000)
    downside_rent_delta: Decimal | None = Field(None, ge=0, lt=1)
    downside_vacancy_delta: Decimal | None = Field(None, ge=0, lt=1)
    downside_opex_delta: Decimal | None = Field(None, ge=0, lt=1)
    downside_cap_delta: Decimal | None = Field(None, ge=0, lt=1)
    upside_rent_delta: Decimal | None = Field(None, ge=0, lt=1)
    upside_vacancy_delta: Decimal | None = Field(None, ge=0, lt=1)
    upside_opex_delta: Decimal | None = Field(None, ge=0, lt=1)
    upside_cap_delta: Decimal | None = Field(None, ge=0, lt=1)


@router.post("/deals/{deal_id}/underwriting/runs", status_code=201)
async def create_underwriting_run(
    deal_id: str,
    body: UnderwritingRunRequest = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    try:
        result = await execute_acquisition_underwriting(
            session,
            deal=deal,
            user_id=auth.user_id,
            requested=body.model_dump(exclude_none=True),
        )
    except UnderwritingReadinessError as exc:
        raise HTTPException(
            409,
            {
                "code": "underwriting_not_ready",
                "run_id": exc.run_id,
                "readiness": exc.readiness,
            },
        ) from exc
    return {
        "run": _serialize_run(result.run),
        "scenarios": [_serialize_scenario(row) for row in result.scenarios],
        "artifact": _serialize_artifact(result.artifact),
    }


@router.get("/deals/{deal_id}/underwriting/runs")
async def list_underwriting_runs(
    deal_id: str,
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    rows = list((await session.scalars(
        select(DealUnderwritingRunRow)
        .where(
            DealUnderwritingRunRow.tenant_id == auth.tenant_id,
            DealUnderwritingRunRow.deal_id == deal.id,
        )
        .order_by(DealUnderwritingRunRow.created_at.desc())
        .limit(limit)
    )).all())
    return {"count": len(rows), "runs": [_serialize_run(row) for row in rows]}


@router.get("/deals/{deal_id}/underwriting/runs/{run_id}")
async def get_underwriting_run(
    deal_id: str,
    run_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    await require_workspace_member(
        deal.workspace_id, auth, session, min_role="viewer",
    )
    run = await session.get(DealUnderwritingRunRow, run_id)
    if run is None or run.tenant_id != auth.tenant_id or run.deal_id != deal.id:
        raise HTTPException(404, "Underwriting run not found")
    scenarios = list((await session.scalars(
        select(DealUnderwritingScenarioRow)
        .where(DealUnderwritingScenarioRow.underwriting_run_id == run.id)
        .order_by(DealUnderwritingScenarioRow.scenario_name)
    )).all())
    artifact = (
        await session.get(ArtifactRow, run.model_artifact_id)
        if run.model_artifact_id else None
    )
    return {
        "run": _serialize_run(run),
        "scenarios": [_serialize_scenario(row) for row in scenarios],
        "artifact": _serialize_artifact(artifact) if artifact else None,
    }


async def _load_deal(deal_id, auth, session, *, min_role="viewer"):
    deal = await session.get(DealRow, deal_id)
    if deal is None or deal.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Deal not found")
    await require_workspace_member(deal.workspace_id, auth, session, min_role=min_role)
    return deal


def _serialize_run(row):
    return {
        "run_id": row.id,
        "deal_id": row.deal_id,
        "status": row.status,
        "source_snapshot": row.source_snapshot or {},
        "assumptions": row.assumptions or {},
        "readiness": row.readiness or {},
        "metrics": row.metrics or {},
        "warnings": row.warnings or [],
        "variance_override_reason": row.variance_override_reason,
        "model_artifact_id": row.model_artifact_id,
        "error": row.error,
        "created_by_user_id": row.created_by_user_id,
        "started_at": row.started_at,
        "completed_at": row.completed_at,
        "created_at": row.created_at,
    }


def _serialize_scenario(row):
    return {
        "scenario_id": row.id,
        "scenario_name": row.scenario_name,
        "assumptions": row.assumptions or {},
        "metrics": row.metrics or {},
    }


def _serialize_artifact(row):
    return {
        "artifact_id": row.id,
        "deal_id": row.deal_id,
        "title": row.title,
        "format": row.format,
        "size_bytes": row.size_bytes,
        "download_url": row.download_url,
        "metadata": row.metadata_ or {},
    }
