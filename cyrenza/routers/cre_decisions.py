"""CRE investment-committee package, approval, and decision APIs."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.cre.decision_authority import (
    DecisionAuthorityConflictError,
    resolve_decision_authority,
)
from cyrenza.cre.decision_packages import (
    DecisionPackageConflictError,
    create_decision_package,
    decision_materials_position,
    finalize_investment_decision,
    record_checkpoint_decision,
    update_package_approval_status,
)
from cyrenza.cre.firm_policy import (
    FirmPolicyConflictError,
    evaluate_active_policies,
    evaluate_pinned_decision_policies,
)
from cyrenza.cre.production import produce_decision_deliverable
from cyrenza.cre.professional_work import resolve_deal_work_projection
from cyrenza.models import (
    ArtifactRow,
    DealApprovalCheckpointRow,
    DealDecisionPackageRow,
    DealInvestmentDecisionRow,
    DealPolicyEvaluationRow,
    DealUnderwritingRunRow,
    FirmIntelligenceRecordRow,
    ProfessionalWorkComponentRow,
    UserRow,
)
from cyrenza.security.deal_access import require_deal_access
from cyrenza.security.derived_access import require_decision_evidence_access

router = APIRouter(tags=["cre-decisions"])


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RiskInput(_StrictModel):
    risk: str = Field(..., min_length=3, max_length=1000)
    severity: Literal["low", "moderate", "high", "critical"]
    mitigant: str = Field(..., min_length=3, max_length=2000)


class CheckpointInput(_StrictModel):
    authority_checkpoint_code: str | None = Field(None, min_length=1, max_length=80)
    name: str = Field(..., min_length=2, max_length=160)
    required_role: str | None = Field(None, max_length=80)
    assigned_user_id: str = Field(..., min_length=1, max_length=36)


class DecisionPackageCreate(_StrictModel):
    professional_work_id: str | None = Field(None, min_length=1, max_length=36)
    underwriting_run_id: str | None = Field(None, min_length=1, max_length=36)
    decision_gate_type: str = Field("final", min_length=1, max_length=40)
    supporting_deal_document_ids: list[str] = Field(default_factory=list, max_length=200)
    supporting_deliverable_ids: list[str] = Field(default_factory=list, max_length=100)
    recommendation: Literal["approve", "decline", "conditional"]
    executive_summary: str | None = Field(None, min_length=50, max_length=10000)
    investment_thesis: list[str] = Field(default_factory=list, max_length=12)
    key_risks: list[RiskInput] = Field(default_factory=list, max_length=20)
    conditions: list[str] = Field(default_factory=list, max_length=20)
    checkpoints: list[CheckpointInput] = Field(default_factory=list, max_length=24)


class CheckpointDecision(_StrictModel):
    decision: Literal["approved", "declined", "conditional", "abstained", "recused"]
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


class DecisionPackageResponse(BaseModel):
    package_id: str
    deal_id: str
    underwriting_run_id: str | None = None
    decision_gate_type: str
    supporting_deal_document_ids: list[str] = Field(default_factory=list)
    supporting_deliverable_ids: list[str] = Field(default_factory=list)
    authority_policy_version_id: str | None = None
    authority_rule_id: str | None = None
    authority: dict[str, Any]
    status: str
    recommendation: Literal["approve", "decline", "conditional"]
    executive_summary: str
    investment_thesis: list[str]
    key_risks: list[RiskInput]
    conditions: list[str]
    memo_artifact_id: str | None = None
    underwriting_memo_artifact_id: str | None = None
    production_deliverable_id: str | None = None
    production_version_id: str | None = None
    policy_evaluation_ids: list[str] = Field(default_factory=list)
    error: str | None = None
    submitted_by_user_id: str | None = None
    submitted_at: datetime | None = None
    finalized_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ApprovalCheckpointResponse(BaseModel):
    checkpoint_id: str
    sequence: int
    authority_checkpoint_code: str | None = None
    name: str
    required_role: str | None = None
    assigned_user_id: str | None = None
    status: Literal["pending", "approved", "declined", "conditional", "abstained", "recused"]
    decision_note: str | None = None
    conditions: list[str]
    decided_by_user_id: str | None = None
    decided_at: datetime | None = None


class InvestmentDecisionResponse(BaseModel):
    decision_id: str
    decision_package_id: str
    underwriting_run_id: str | None = None
    decision_gate_type: str
    authority_policy_version_id: str | None = None
    authority_rule_id: str | None = None
    authority_mode: str | None = None
    authority: dict[str, Any]
    authority_participant_user_ids: list[str]
    recorded_by_user_id: str | None = None
    decision: Literal["approved", "declined", "conditional"]
    rationale: str
    conditions: list[str]
    decided_by_user_id: str
    decided_at: datetime


class DecisionArtifactResponse(BaseModel):
    artifact_id: str
    deal_id: str | None = None
    title: str
    format: str
    size_bytes: int
    download_url: str | None = None
    metadata: dict[str, Any]


class DecisionCapabilitiesResponse(BaseModel):
    can_edit_package: bool
    can_submit: bool
    can_decide_checkpoint: bool
    can_finalize: bool
    can_record_outcome: bool


class DecisionMaterialsPositionResponse(BaseModel):
    ready_for_authority: bool
    professional_work_id: str | None = None
    professional_work_status: str | None = None
    work_acceptance_id: str | None = None
    work_revision_id: str | None = None
    production_deliverable_id: str | None = None
    production_version_id: str | None = None
    exact_output_accepted: bool = False
    blocking_reasons: list[str] = Field(default_factory=list)


class DecisionPolicyEvaluationResponse(BaseModel):
    policy_evaluation_id: str
    policy_version_id: str
    status: str
    results: list[dict[str, Any]]
    evaluated_at: datetime


class DecisionPackageDetailResponse(BaseModel):
    package: DecisionPackageResponse
    checkpoints: list[ApprovalCheckpointResponse]
    decision: InvestmentDecisionResponse | None = None
    artifact: DecisionArtifactResponse | None = None
    underwriting_memo_artifact: DecisionArtifactResponse | None = None
    capabilities: DecisionCapabilitiesResponse
    materials_position: DecisionMaterialsPositionResponse
    policy_evaluations: list[DecisionPolicyEvaluationResponse] = Field(default_factory=list)


class DecisionPackageListResponse(BaseModel):
    count: int
    total: int
    offset: int
    limit: int
    has_more: bool
    packages: list[DecisionPackageListItemResponse]


class DecisionPackageListItemResponse(DecisionPackageResponse):
    next_checkpoint: ApprovalCheckpointResponse | None = None
    needs_my_action: bool = False
    final_decision: InvestmentDecisionResponse | None = None
    outcome_recorded: bool = False
    professional_work_ids: list[str] = Field(default_factory=list)


class CheckpointDecisionResponse(BaseModel):
    package: DecisionPackageResponse
    checkpoint: ApprovalCheckpointResponse
    capabilities: DecisionCapabilitiesResponse
    materials_position: DecisionMaterialsPositionResponse


class FinalDecisionResponse(BaseModel):
    package: DecisionPackageResponse
    decision: InvestmentDecisionResponse
    capabilities: DecisionCapabilitiesResponse
    materials_position: DecisionMaterialsPositionResponse
    policy_evaluations: list[DecisionPolicyEvaluationResponse] = Field(default_factory=list)


class DecisionAuthorityResponse(BaseModel):
    configured: bool
    status: str
    policy_version_id: str | None = None
    policy_rule_id: str | None = None
    rule_code: str | None = None
    title: str
    mode: str | None = None
    requirements: dict[str, Any]
    reason: str


DecisionActivityEventType = Literal[
    "package_created",
    "package_submitted",
    "policy_evaluated",
    "checkpoint_decided",
    "decision_finalized",
]


class DecisionActivityEventResponse(BaseModel):
    event_id: str
    event_type: DecisionActivityEventType
    occurred_at: datetime
    actor_user_id: str | None = None
    subject_type: Literal[
        "decision_package",
        "policy_evaluation",
        "approval_checkpoint",
        "investment_decision",
    ]
    subject_id: str
    status: str
    detail: dict[str, Any] = Field(default_factory=dict)


class DecisionActivityResponse(BaseModel):
    deal_id: str
    package_id: str
    events: list[DecisionActivityEventResponse]


@router.get(
    "/deals/{deal_id}/decision-authority",
    response_model=DecisionAuthorityResponse,
)
async def get_decision_authority(
    deal_id: str,
    decision_gate_type: str = Query("final", min_length=1, max_length=40),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    try:
        resolution = await resolve_decision_authority(
            session,
            deal=deal,
            decision_gate_type=decision_gate_type,
        )
    except (ValueError, DecisionAuthorityConflictError) as exc:
        raise HTTPException(409, str(exc)) from exc
    return resolution.snapshot()


@router.post(
    "/deals/{deal_id}/decision-packages",
    status_code=201,
    response_model=DecisionPackageDetailResponse,
)
async def submit_decision_package(
    deal_id: str,
    body: DecisionPackageCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    run = None
    if body.underwriting_run_id:
        run = await session.get(DealUnderwritingRunRow, body.underwriting_run_id)
        if run is None or run.tenant_id != auth.tenant_id or run.deal_id != deal.id:
            raise HTTPException(404, "Analysis run not found")
    assigned_ids = {item.assigned_user_id for item in body.checkpoints}
    for assigned_id in assigned_ids:
        user = await session.get(UserRow, assigned_id)
        if user is None or user.tenant_id != auth.tenant_id or user.status != "active":
            raise HTTPException(400, "Checkpoint assignees must be active tenant users")
    work = None
    if body.professional_work_id:
        work = await resolve_deal_work_projection(
            session, deal=deal, professional_work_id=body.professional_work_id,
        )
        if work is None:
            raise HTTPException(404, "Professional work not found")
    try:
        package_payload = body.model_dump()
        package_payload.pop("professional_work_id", None)
        result = await create_decision_package(
            session,
            deal=deal,
            underwriting_run=run,
            user_id=auth.user_id,
            payload=package_payload,
        )
    except DecisionPackageConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    member = await require_workspace_member(
        deal.workspace_id,
        auth,
        session,
        min_role="editor",
    )
    policy_evaluations = await evaluate_active_policies(
        session,
        deal=deal,
        user_id=auth.user_id,
        underwriting_run=run,
        decision_package=result.package,
        evaluation_phase="decision",
    )
    await produce_decision_deliverable(
        session,
        deal=deal,
        package=result.package,
        underwriting_run=run,
        decision_artifact=result.artifact,
        underwriting_memo_artifact=result.underwriting_memo_artifact,
        user_id=auth.user_id,
        policy_evaluations=policy_evaluations,
        professional_work_id=work.id if work is not None else None,
    )
    await session.commit()
    await session.refresh(result.package)
    materials_position = await _decision_materials_position(
        session, package=result.package,
    )
    return {
        "package": _serialize_package(result.package),
        "checkpoints": [_serialize_checkpoint(row) for row in result.checkpoints],
        "decision": None,
        "artifact": _serialize_artifact(result.artifact),
        "underwriting_memo_artifact": (
            _serialize_artifact(result.underwriting_memo_artifact)
            if result.underwriting_memo_artifact else None
        ),
        "capabilities": _decision_capabilities(
            member=member,
            user_id=auth.user_id,
            package=result.package,
            checkpoints=result.checkpoints,
            decision=None,
            materials_ready=materials_position["ready_for_authority"],
        ),
        "materials_position": materials_position,
        "policy_evaluations": [_serialize_policy_evaluation(row) for row in policy_evaluations],
    }


@router.get(
    "/deals/{deal_id}/decision-packages",
    response_model=DecisionPackageListResponse,
)
async def list_decision_packages(
    deal_id: str,
    status: str | None = Query(None, max_length=32),
    decision_gate_type: str | None = Query(None, max_length=40),
    assigned_approver_user_id: str | None = Query(None, max_length=36),
    needs_my_action: bool = Query(False),
    professional_work_id: str | None = Query(None, max_length=36),
    decision_from: datetime | None = Query(None),
    decision_to: datetime | None = Query(None),
    outcome_recorded: bool | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    query = select(DealDecisionPackageRow).where(
        DealDecisionPackageRow.tenant_id == auth.tenant_id,
        DealDecisionPackageRow.deal_id == deal.id,
    )
    if status:
        query = query.where(DealDecisionPackageRow.status == status)
    if decision_gate_type:
        query = query.where(
            DealDecisionPackageRow.decision_gate_type == decision_gate_type,
        )
    if assigned_approver_user_id or needs_my_action:
        approver = auth.user_id if needs_my_action else assigned_approver_user_id
        query = query.where(select(DealApprovalCheckpointRow.id).where(
            DealApprovalCheckpointRow.decision_package_id == DealDecisionPackageRow.id,
            DealApprovalCheckpointRow.assigned_user_id == approver,
            DealApprovalCheckpointRow.status == "pending",
        ).correlate(DealDecisionPackageRow).exists())
    if decision_from or decision_to:
        decision_query = select(DealInvestmentDecisionRow.id).where(
            DealInvestmentDecisionRow.decision_package_id == DealDecisionPackageRow.id,
        )
        if decision_from:
            decision_query = decision_query.where(
                DealInvestmentDecisionRow.decided_at >= decision_from,
            )
        if decision_to:
            decision_query = decision_query.where(
                DealInvestmentDecisionRow.decided_at <= decision_to,
            )
        query = query.where(decision_query.correlate(DealDecisionPackageRow).exists())
    rows = list((await session.scalars(
        query.order_by(DealDecisionPackageRow.created_at.desc()),
    )).all())
    visible = []
    for row in rows:
        try:
            await require_decision_evidence_access(package=row, auth=auth, session=session)
        except HTTPException as exc:
            if exc.status_code not in {403, 404}:
                raise
        else:
            visible.append(row)
    rows = visible
    package_ids = [row.id for row in rows]
    checkpoints = list((await session.scalars(select(DealApprovalCheckpointRow).where(
        DealApprovalCheckpointRow.decision_package_id.in_(package_ids),
    ).order_by(
        DealApprovalCheckpointRow.decision_package_id,
        DealApprovalCheckpointRow.sequence,
    ))).all()) if package_ids else []
    checkpoints_by_package: dict[str, list[DealApprovalCheckpointRow]] = {}
    for checkpoint in checkpoints:
        checkpoints_by_package.setdefault(checkpoint.decision_package_id, []).append(checkpoint)
    decisions = list((await session.scalars(select(DealInvestmentDecisionRow).where(
        DealInvestmentDecisionRow.decision_package_id.in_(package_ids),
    ))).all()) if package_ids else []
    decisions_by_package = {row.decision_package_id: row for row in decisions}
    outcomes = list((await session.scalars(select(FirmIntelligenceRecordRow).where(
        FirmIntelligenceRecordRow.tenant_id == auth.tenant_id,
        FirmIntelligenceRecordRow.deal_id == deal.id,
        FirmIntelligenceRecordRow.record_type == "outcome",
    ))).all())
    outcome_decision_ids = {
        str((row.source_links or {}).get("investment_decision_id"))
        for row in outcomes if (row.source_links or {}).get("investment_decision_id")
    }
    work_components = list((await session.scalars(select(
        ProfessionalWorkComponentRow,
    ).where(
        ProfessionalWorkComponentRow.tenant_id == auth.tenant_id,
        ProfessionalWorkComponentRow.deliverable_id.is_not(None),
    ))).all())
    work_by_deliverable = {
        row.deliverable_id: row.professional_work_id for row in work_components
        if row.deliverable_id
    }
    composed = []
    for row in rows:
        package_checkpoints = checkpoints_by_package.get(row.id, [])
        next_checkpoint = next(
            (value for value in package_checkpoints if value.status == "pending"),
            None,
        )
        decision = decisions_by_package.get(row.id)
        work_ids = sorted({
            work_by_deliverable[value]
            for value in row.supporting_deliverable_ids or []
            if value in work_by_deliverable
        })
        item = {
            **_serialize_package(row),
            "next_checkpoint": _serialize_checkpoint(next_checkpoint) if next_checkpoint else None,
            "needs_my_action": any(
                value.status == "pending" and value.assigned_user_id == auth.user_id
                for value in package_checkpoints
            ),
            "final_decision": _serialize_decision(decision) if decision else None,
            "outcome_recorded": bool(decision and decision.id in outcome_decision_ids),
            "professional_work_ids": work_ids,
        }
        if professional_work_id and professional_work_id not in work_ids:
            continue
        if outcome_recorded is not None and item["outcome_recorded"] != outcome_recorded:
            continue
        composed.append(item)
    total = len(composed)
    page = composed[offset:offset + limit]
    return {
        "count": len(page),
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(page) < total,
        "packages": page,
    }


@router.get(
    "/deals/{deal_id}/decision-packages/{package_id}",
    response_model=DecisionPackageDetailResponse,
)
async def get_decision_package(
    deal_id: str,
    package_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    member = await require_workspace_member(
        deal.workspace_id,
        auth,
        session,
        min_role="viewer",
    )
    package = await _load_package(package_id, deal, auth, session)
    materials_position = await _decision_materials_position(
        session, package=package,
    )
    checkpoints = await _checkpoints(session, package.id)
    decision = await session.scalar(
        select(DealInvestmentDecisionRow).where(
            DealInvestmentDecisionRow.decision_package_id == package.id,
        )
    )
    artifact = await session.get(ArtifactRow, package.memo_artifact_id) if package.memo_artifact_id else None
    underwriting_memo_artifact = (
        await session.get(ArtifactRow, package.underwriting_memo_artifact_id)
        if package.underwriting_memo_artifact_id
        else None
    )
    policy_evaluations = await _package_policy_evaluations(session, package.id)
    return {
        "package": _serialize_package(package),
        "checkpoints": [_serialize_checkpoint(row) for row in checkpoints],
        "decision": _serialize_decision(decision) if decision else None,
        "artifact": _serialize_artifact(artifact) if artifact else None,
        "underwriting_memo_artifact": (
            _serialize_artifact(underwriting_memo_artifact) if underwriting_memo_artifact else None
        ),
        "capabilities": _decision_capabilities(
            member=member,
            user_id=auth.user_id,
            package=package,
            checkpoints=checkpoints,
            decision=decision,
            materials_ready=materials_position["ready_for_authority"],
        ),
        "materials_position": materials_position,
        "policy_evaluations": [_serialize_policy_evaluation(row) for row in policy_evaluations],
    }


@router.get(
    "/deals/{deal_id}/decision-packages/{package_id}/activity",
    response_model=DecisionActivityResponse,
)
async def get_decision_package_activity(
    deal_id: str,
    package_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Return the backend-owned governance history for one Decision package."""
    deal = await _load_deal(deal_id, auth, session)
    package = await _load_package(package_id, deal, auth, session)
    checkpoints = await _checkpoints(session, package.id)
    policy_evaluations = await _package_policy_evaluations(session, package.id)
    decision = await session.scalar(
        select(DealInvestmentDecisionRow).where(
            DealInvestmentDecisionRow.decision_package_id == package.id,
        )
    )

    events: list[dict[str, Any]] = [
        {
            "event_id": f"decision-package:{package.id}:created",
            "event_type": "package_created",
            "occurred_at": package.created_at,
            "actor_user_id": package.submitted_by_user_id,
            "subject_type": "decision_package",
            "subject_id": package.id,
            "status": "draft",
            "detail": {
                "decision_gate_type": package.decision_gate_type,
                "recommendation": package.recommendation,
            },
        },
    ]
    if package.submitted_at is not None:
        events.append({
            "event_id": f"decision-package:{package.id}:submitted",
            "event_type": "package_submitted",
            "occurred_at": package.submitted_at,
            "actor_user_id": package.submitted_by_user_id,
            "subject_type": "decision_package",
            "subject_id": package.id,
            "status": "submitted",
            "detail": {
                "checkpoint_count": len(checkpoints),
                "authority_policy_version_id": package.authority_policy_version_id,
                "authority_rule_id": package.authority_rule_id,
            },
        })
    events.extend({
        "event_id": f"policy-evaluation:{row.id}",
        "event_type": "policy_evaluated",
        "occurred_at": row.evaluated_at,
        "actor_user_id": row.created_by_user_id,
        "subject_type": "policy_evaluation",
        "subject_id": row.id,
        "status": row.status,
        "detail": {
            "policy_version_id": row.policy_version_id,
            "evaluated_by": row.evaluated_by,
            "result_count": len(row.results or []),
        },
    } for row in policy_evaluations)
    events.extend({
        "event_id": f"approval-checkpoint:{row.id}:decided",
        "event_type": "checkpoint_decided",
        "occurred_at": row.decided_at,
        "actor_user_id": row.decided_by_user_id,
        "subject_type": "approval_checkpoint",
        "subject_id": row.id,
        "status": row.status,
        "detail": {
            "sequence": row.sequence,
            "name": row.name,
            "authority_checkpoint_code": row.authority_checkpoint_code,
            "required_role": row.required_role,
            "assigned_user_id": row.assigned_user_id,
            "decision_note": row.decision_note,
            "conditions": row.conditions or [],
        },
    } for row in checkpoints if row.decided_at is not None)
    if decision is not None:
        events.append({
            "event_id": f"investment-decision:{decision.id}:finalized",
            "event_type": "decision_finalized",
            "occurred_at": decision.decided_at,
            "actor_user_id": decision.decided_by_user_id,
            "subject_type": "investment_decision",
            "subject_id": decision.id,
            "status": decision.decision,
            "detail": {
                "decision_gate_type": decision.decision_gate_type,
                "authority_mode": decision.authority_mode,
                "authority_participant_user_ids": (
                    decision.authority_participant_user_ids or []
                ),
                "rationale": decision.rationale,
                "conditions": decision.conditions or [],
            },
        })
    events.sort(key=lambda event: (
        event["occurred_at"].isoformat(),
        event["event_id"],
    ))
    return {
        "deal_id": deal.id,
        "package_id": package.id,
        "events": events,
    }


@router.patch(
    "/deals/{deal_id}/decision-packages/{package_id}/checkpoints/{checkpoint_id}",
    response_model=CheckpointDecisionResponse,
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
    if checkpoint is None or checkpoint.tenant_id != auth.tenant_id or checkpoint.decision_package_id != package.id:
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
    member = await require_workspace_member(
        deal.workspace_id,
        auth,
        session,
        min_role="editor",
    )
    materials_position = await _decision_materials_position(
        session, package=package,
    )
    return {
        "package": _serialize_package(package),
        "checkpoint": _serialize_checkpoint(checkpoint),
        "capabilities": _decision_capabilities(
            member=member,
            user_id=auth.user_id,
            package=package,
            checkpoints=checkpoints,
            decision=None,
            materials_ready=materials_position["ready_for_authority"],
        ),
        "materials_position": materials_position,
    }


@router.post(
    "/deals/{deal_id}/decision-packages/{package_id}/finalize",
    response_model=FinalDecisionResponse,
)
async def finalize_decision_package(
    deal_id: str,
    package_id: str,
    body: FinalDecision = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="viewer")
    member = await require_workspace_member(
        deal.workspace_id,
        auth,
        session,
        min_role="viewer",
    )
    package = await _load_package(package_id, deal, auth, session)
    await _require_accepted_decision_materials(session, package=package)
    run = (
        await session.get(DealUnderwritingRunRow, package.underwriting_run_id)
        if package.underwriting_run_id else None
    )
    try:
        policy_evaluations = await evaluate_pinned_decision_policies(
            session,
            deal=deal,
            user_id=auth.user_id,
            underwriting_run=run,
            decision_package=package,
            deliverable_version_id=package.production_version_id,
        )
    except FirmPolicyConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    blockers = [row for row in policy_evaluations if row.status != "passed"]
    if blockers:
        raise HTTPException(
            409,
            {
                "code": "firm_policy_not_satisfied",
                "policy_evaluations": [_serialize_policy_evaluation(row) for row in blockers],
            },
        )
    try:
        decision = await finalize_investment_decision(
            session,
            deal=deal,
            package=package,
            user_id=auth.user_id,
            recorder_workspace_role=str(getattr(member, "role", None) or "owner"),
            decision=body.decision,
            rationale=body.rationale,
            conditions=body.conditions,
        )
    except DecisionPackageConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    await session.refresh(package)
    checkpoints = await _checkpoints(session, package.id)
    materials_position = await _decision_materials_position(
        session, package=package,
    )
    return {
        "package": _serialize_package(package),
        "decision": _serialize_decision(decision),
        "capabilities": _decision_capabilities(
            member=member,
            user_id=auth.user_id,
            package=package,
            checkpoints=checkpoints,
            decision=decision,
            materials_ready=materials_position["ready_for_authority"],
        ),
        "materials_position": materials_position,
        "policy_evaluations": [_serialize_policy_evaluation(row) for row in policy_evaluations],
    }


async def _load_deal(deal_id, auth, session, *, min_role="viewer"):
    return await require_deal_access(
        deal_id=deal_id,
        auth=auth,
        session=session,
        min_role=min_role,
    )


async def _load_package(package_id, deal, auth, session):
    package = await session.get(DealDecisionPackageRow, package_id)
    if package is None or package.tenant_id != auth.tenant_id or package.deal_id != deal.id:
        raise HTTPException(404, "Decision package not found")
    await require_decision_evidence_access(package=package, auth=auth, session=session)
    return package


async def _checkpoints(session, package_id):
    return list(
        (
            await session.scalars(
                select(DealApprovalCheckpointRow)
                .where(DealApprovalCheckpointRow.decision_package_id == package_id)
                .order_by(DealApprovalCheckpointRow.sequence)
            )
        ).all()
    )


async def _package_policy_evaluations(session, package_id):
    return list(
        (
            await session.scalars(
                select(DealPolicyEvaluationRow)
                .where(DealPolicyEvaluationRow.decision_package_id == package_id)
                .order_by(DealPolicyEvaluationRow.evaluated_at)
            )
        ).all()
    )


def _decision_capabilities(
    *,
    member,
    user_id,
    package,
    checkpoints,
    decision,
    materials_ready: bool,
) -> dict[str, bool]:
    # ``require_workspace_member`` returns None for a workspace owner or a
    # tenant-admin bypass; both resolve as owner-level workspace authority.
    role = str(getattr(member, "role", None) or "owner").lower()
    rank = {"viewer": 1, "editor": 2, "admin": 3, "owner": 4}.get(
        role,
        1,
    )
    pending_for_user = any(row.status == "pending" and row.assigned_user_id == user_id for row in checkpoints)
    final_exists = decision is not None
    authority = dict(package.authority_snapshot or {})
    requirements = dict(authority.get("requirements") or {})
    permitted_roles = set(requirements.get("permitted_recorder_workspace_roles") or [])
    permitted_users = set(requirements.get("permitted_recorder_user_ids") or [])
    policy_can_record = (
        authority.get("configured") is True
        and role in permitted_roles
        and (not permitted_users or user_id in permitted_users)
        and (
            requirements.get("allow_preparer_to_record") is True
            or user_id != package.submitted_by_user_id
        )
    )
    return {
        "can_edit_package": rank >= 2 and package.status == "draft",
        "can_submit": rank >= 2 and package.status == "draft",
        "can_decide_checkpoint": rank >= 2 and pending_for_user,
        "can_finalize": (
            policy_can_record
            and package.status == "ready_for_decision"
            and materials_ready
            and not final_exists
        ),
        "can_record_outcome": rank >= 2 and final_exists,
    }


async def _require_accepted_decision_materials(
    session,
    *,
    package: DealDecisionPackageRow,
) -> None:
    """Keep professional production, output acceptance and Deal authority separate."""

    position = await _decision_materials_position(session, package=package)
    if position["ready_for_authority"]:
        return
    raise HTTPException(409, position["blocking_reasons"][0])


async def _decision_materials_position(
    session,
    *,
    package: DealDecisionPackageRow,
) -> dict[str, Any]:
    return await decision_materials_position(session, package=package)


def _serialize_package(row):
    return {
        "package_id": row.id,
        "deal_id": row.deal_id,
        "underwriting_run_id": row.underwriting_run_id,
        "decision_gate_type": row.decision_gate_type,
        "supporting_deal_document_ids": row.supporting_deal_document_ids or [],
        "supporting_deliverable_ids": row.supporting_deliverable_ids or [],
        "authority_policy_version_id": row.authority_policy_version_id,
        "authority_rule_id": row.authority_rule_id,
        "authority": row.authority_snapshot or {},
        "status": row.status,
        "recommendation": row.recommendation,
        "executive_summary": row.executive_summary,
        "investment_thesis": row.investment_thesis or [],
        "key_risks": row.key_risks or [],
        "conditions": row.conditions or [],
        "memo_artifact_id": row.memo_artifact_id,
        "underwriting_memo_artifact_id": row.underwriting_memo_artifact_id,
        "production_deliverable_id": row.production_deliverable_id,
        "production_version_id": row.production_version_id,
        "policy_evaluation_ids": row.policy_evaluation_ids or [],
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
        "authority_checkpoint_code": row.authority_checkpoint_code,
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
        "decision_gate_type": row.decision_gate_type,
        "authority_policy_version_id": row.authority_policy_version_id,
        "authority_rule_id": row.authority_rule_id,
        "authority_mode": row.authority_mode,
        "authority": row.authority_snapshot or {},
        "authority_participant_user_ids": row.authority_participant_user_ids or [],
        "recorded_by_user_id": row.recorded_by_user_id,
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


def _serialize_policy_evaluation(row):
    return {
        "policy_evaluation_id": row.id,
        "policy_version_id": row.policy_version_id,
        "status": row.status,
        "results": row.results or [],
        "evaluated_at": row.evaluated_at,
    }
