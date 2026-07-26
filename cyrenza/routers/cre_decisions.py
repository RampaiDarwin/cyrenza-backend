"""CRE investment-committee package, approval, and decision APIs."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.cre.decision_packages import (
    DecisionPackageConflictError,
    create_decision_package,
    finalize_investment_decision,
    record_checkpoint_decision,
    update_package_approval_status,
)
from cyrenza.models import (
    ArtifactRow,
    DealApprovalCheckpointRow,
    DealDecisionPackageRow,
    DealInvestmentDecisionRow,
    DealRow,
    DealUnderwritingRunRow,
    UserRow,
)

router = APIRouter(tags=["cre-decisions"])


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RiskInput(_StrictModel):
    risk: str = Field(..., min_length=3, max_length=1000)
    severity: Literal["low", "moderate", "high", "critical"]
    mitigant: str = Field(..., min_length=3, max_length=2000)


class CheckpointInput(_StrictModel):
    name: str = Field(..., min_length=2, max_length=160)
    required_role: str | None = Field(None, max_length=80)
    assigned_user_id: str = Field(..., min_length=1, max_length=36)


class DecisionPackageCreate(_StrictModel):
    underwriting_run_id: str = Field(..., min_length=1, max_length=36)
    recommendation: Literal["approve", "decline", "conditional"]
    executive_summary: str | None = Field(None, min_length=50, max_length=10000)
    investment_thesis: list[str] = Field(default_factory=list, max_length=12)
    key_risks: list[RiskInput] = Field(default_factory=list, max_length=20)
    conditions: list[str] = Field(default_factory=list, max_length=20)
    checkpoints: list[CheckpointInput] = Field(..., min_length=1, max_length=12)


class CheckpointDecision(_StrictModel):
    decision: Literal["approved", "declined", "conditional"]
    note: str = Field(..., min_length=3, max_length=4000)
    conditions: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def conditional_requires_conditions(self):
        if self.decision == "conditional" and not self.conditions:
            raise ValueError("Conditional approval requires at least one condition")
        return self


class FinalDecision(_StrictModel):
    decision: Literal["approved", "declined", "conditional"]
    rationale: str = Field(..., min_length=10, max_length=10000)
    conditions: list[str] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def conditional_requires_conditions(self):
        if self.decision == "conditional" and not self.conditions:
            raise ValueError("Conditional decision requires at least one condition")
        return self


@router.post("/deals/{deal_id}/decision-packages", status_code=201)
async def submit_decision_package(
    deal_id: str,
    body: DecisionPackageCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    run = await session.get(DealUnderwritingRunRow, body.underwriting_run_id)
    if run is None or run.tenant_id != auth.tenant_id or run.deal_id != deal.id:
        raise HTTPException(404, "Underwriting run not found")
    assigned_ids = {item.assigned_user_id for item in body.checkpoints}
    for assigned_id in assigned_ids:
        user = await session.get(UserRow, assigned_id)
        if user is None or user.tenant_id != auth.tenant_id or user.status != "active":
            raise HTTPException(400, "Checkpoint assignees must be active tenant users")
    try:
        result = await create_decision_package(
            session,
            deal=deal,
            underwriting_run=run,
            user_id=auth.user_id,
            payload=body.model_dump(),
        )
    except DecisionPackageConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {
        "package": _serialize_package(result.package),
        "checkpoints": [_serialize_checkpoint(row) for row in result.checkpoints],
        "artifact": _serialize_artifact(result.artifact),
        "underwriting_memo_artifact": _serialize_artifact(
            result.underwriting_memo_artifact
        ),
    }


@router.get("/deals/{deal_id}/decision-packages")
async def list_decision_packages(
    deal_id: str,
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    rows = list((await session.scalars(
        select(DealDecisionPackageRow)
        .where(
            DealDecisionPackageRow.tenant_id == auth.tenant_id,
            DealDecisionPackageRow.deal_id == deal.id,
        )
        .order_by(DealDecisionPackageRow.created_at.desc())
        .limit(limit)
    )).all())
    return {"count": len(rows), "packages": [_serialize_package(row) for row in rows]}


@router.get("/deals/{deal_id}/decision-packages/{package_id}")
async def get_decision_package(
    deal_id: str,
    package_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    await require_workspace_member(
        deal.workspace_id, auth, session, min_role="viewer",
    )
    package = await _load_package(package_id, deal, auth, session)
    checkpoints = await _checkpoints(session, package.id)
    decision = await session.scalar(
        select(DealInvestmentDecisionRow).where(
            DealInvestmentDecisionRow.decision_package_id == package.id,
        )
    )
    artifact = (
        await session.get(ArtifactRow, package.memo_artifact_id)
        if package.memo_artifact_id else None
    )
    underwriting_memo_artifact = (
        await session.get(ArtifactRow, package.underwriting_memo_artifact_id)
        if package.underwriting_memo_artifact_id else None
    )
    return {
        "package": _serialize_package(package),
        "checkpoints": [_serialize_checkpoint(row) for row in checkpoints],
        "decision": _serialize_decision(decision) if decision else None,
        "artifact": _serialize_artifact(artifact) if artifact else None,
        "underwriting_memo_artifact": (
            _serialize_artifact(underwriting_memo_artifact)
            if underwriting_memo_artifact else None
        ),
    }


@router.patch(
    "/deals/{deal_id}/decision-packages/{package_id}/checkpoints/{checkpoint_id}",
)
async def decide_checkpoint(
    deal_id: str,
    package_id: str,
    checkpoint_id: str,
    body: CheckpointDecision = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    package = await _load_package(package_id, deal, auth, session)
    checkpoint = await session.get(DealApprovalCheckpointRow, checkpoint_id)
    if (
        checkpoint is None
        or checkpoint.tenant_id != auth.tenant_id
        or checkpoint.decision_package_id != package.id
    ):
        raise HTTPException(404, "Approval checkpoint not found")
    try:
        record_checkpoint_decision(
            package=package,
            checkpoint=checkpoint,
            user_id=auth.user_id,
            decision=body.decision,
            note=body.note,
            conditions=body.conditions,
        )
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except DecisionPackageConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    checkpoints = await _checkpoints(session, package.id)
    update_package_approval_status(package, checkpoints)
    await session.commit()
    await session.refresh(package)
    await session.refresh(checkpoint)
    return {
        "package": _serialize_package(package),
        "checkpoint": _serialize_checkpoint(checkpoint),
    }


@router.post("/deals/{deal_id}/decision-packages/{package_id}/finalize")
async def finalize_decision_package(
    deal_id: str,
    package_id: str,
    body: FinalDecision = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="admin")
    package = await _load_package(package_id, deal, auth, session)
    try:
        decision = await finalize_investment_decision(
            session,
            deal=deal,
            package=package,
            user_id=auth.user_id,
            decision=body.decision,
            rationale=body.rationale,
            conditions=body.conditions,
        )
    except DecisionPackageConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.refresh(package)
    return {
        "package": _serialize_package(package),
        "decision": _serialize_decision(decision),
    }


async def _load_deal(deal_id, auth, session, *, min_role="viewer"):
    deal = await session.get(DealRow, deal_id)
    if deal is None or deal.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Deal not found")
    await require_workspace_member(deal.workspace_id, auth, session, min_role=min_role)
    return deal


async def _load_package(package_id, deal, auth, session):
    package = await session.get(DealDecisionPackageRow, package_id)
    if (
        package is None
        or package.tenant_id != auth.tenant_id
        or package.deal_id != deal.id
    ):
        raise HTTPException(404, "Decision package not found")
    return package


async def _checkpoints(session, package_id):
    return list((await session.scalars(
        select(DealApprovalCheckpointRow)
        .where(DealApprovalCheckpointRow.decision_package_id == package_id)
        .order_by(DealApprovalCheckpointRow.sequence)
    )).all())


def _serialize_package(row):
    return {
        "package_id": row.id,
        "deal_id": row.deal_id,
        "underwriting_run_id": row.underwriting_run_id,
        "status": row.status,
        "recommendation": row.recommendation,
        "executive_summary": row.executive_summary,
        "investment_thesis": row.investment_thesis or [],
        "key_risks": row.key_risks or [],
        "conditions": row.conditions or [],
        "memo_artifact_id": row.memo_artifact_id,
        "underwriting_memo_artifact_id": row.underwriting_memo_artifact_id,
        "error": row.error,
        "submitted_by_user_id": row.submitted_by_user_id,
        "submitted_at": row.submitted_at,
        "finalized_at": row.finalized_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _serialize_checkpoint(row):
    return {
        "checkpoint_id": row.id,
        "sequence": row.sequence,
        "name": row.name,
        "required_role": row.required_role,
        "assigned_user_id": row.assigned_user_id,
        "status": row.status,
        "decision_note": row.decision_note,
        "conditions": row.conditions or [],
        "decided_by_user_id": row.decided_by_user_id,
        "decided_at": row.decided_at,
    }


def _serialize_decision(row):
    return {
        "decision_id": row.id,
        "decision_package_id": row.decision_package_id,
        "underwriting_run_id": row.underwriting_run_id,
        "decision": row.decision,
        "rationale": row.rationale,
        "conditions": row.conditions or [],
        "decided_by_user_id": row.decided_by_user_id,
        "decided_at": row.decided_at,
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
