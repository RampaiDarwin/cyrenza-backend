"""Typed APIs for governed CRE professional production and acceptance."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.cre.production import (
    ProductionConflictError,
    accept_deliverable_version,
    complete_evaluation,
    create_deliverable,
    create_deliverable_version,
    create_evaluation,
    create_finding,
    production_metrics,
    record_correction,
    resolve_finding,
    start_review_session,
    transition_review_session,
)
from cyrenza.cre.production_readiness import (
    empirical_production_readiness,
    record_customer_delegation_signal,
)
from cyrenza.cre.professional_work import (
    create_professional_work,
    resolve_deal_work_projection,
    transition_professional_work,
)
from cyrenza.cre.queries import fetch_deliverable_work_ids
from cyrenza.models import (
    ArtifactRow,
    DealProductionDeliverableRow,
    DeliverableAcceptanceRow,
    DeliverableEvaluationRow,
    EvaluationFindingRow,
    HumanReviewSessionRow,
    ProductionCorrectionRow,
    ProductionDeliverableVersionRow,
    ProductionRoleCostRateRow,
    ProfessionalWorkComponentRow,
    UserRole,
)
from cyrenza.security.deal_access import require_deal_access
from cyrenza.security.derived_access import require_deliverable_evidence_access

router = APIRouter(tags=["cre-production"])


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


EvaluationType = Literal[
    "source_integrity",
    "cre_structure",
    "calculation_integrity",
    "policy_compliance",
    "professional_judgment",
    "deliverable_consistency",
]


class DeliverableCreate(_StrictModel):
    professional_work_id: str | None = Field(None, max_length=36)
    deliverable_type: str = Field(..., min_length=2, max_length=64)
    title: str = Field(..., min_length=3, max_length=255)
    evidence_class: Literal[
        "controlled_proof", "pilot_evidence", "client_evidence",
    ] = "controlled_proof"
    evaluation_mode: Literal[
        "controlled_fixture", "blind", "retrospective", "live",
    ] = "controlled_fixture"
    scope: dict[str, Any] = Field(default_factory=dict)
    exclusions: list[str] = Field(default_factory=list, max_length=50)
    responsibility_boundary: dict[str, Any] = Field(default_factory=dict)
    acceptance_requirements: list[EvaluationType] | None = Field(None, min_length=1, max_length=6)
    source_cutoff_at: datetime | None = None
    due_at: datetime | None = None
    responsible_user_id: str | None = Field(None, max_length=36)


class DeliverableVersionCreate(_StrictModel):
    artifact_id: str | None = Field(None, max_length=36)
    output_context: dict[str, Any] = Field(default_factory=dict)
    policy_version_ids: list[str] = Field(default_factory=list, max_length=100)
    production_metadata: dict[str, Any] = Field(default_factory=dict)
    change_summary: str | None = Field(None, max_length=4000)
    produced_by: Literal["cyrenza", "human", "hybrid"] = "cyrenza"
    manual_production_intervention_count: int | None = Field(None, ge=0)

    @model_validator(mode="after")
    def output_required(self):
        if self.artifact_id is None and not self.output_context:
            raise ValueError("artifact_id or output_context is required")
        return self


class EvaluationCreate(_StrictModel):
    evaluation_type: EvaluationType
    evaluator_type: Literal["deterministic", "model", "human", "policy_engine"]
    evaluator_id: str | None = Field(None, max_length=120)


class EvaluationComplete(_StrictModel):
    status: Literal[
        "passed",
        "failed",
        "requires_evidence",
        "requires_exception_approval",
        "not_evaluated",
    ]
    summary: str = Field(..., min_length=3, max_length=10000)
    metrics: dict[str, Any] = Field(default_factory=dict)


class FindingCreate(_StrictModel):
    evaluation_id: str | None = Field(None, max_length=36)
    severity: Literal["t0", "t1", "t2", "t3", "t4"]
    category: str = Field(..., min_length=2, max_length=64)
    title: str = Field(..., min_length=3, max_length=255)
    description: str = Field(..., min_length=3, max_length=10000)
    affected_object_type: str | None = Field(None, max_length=64)
    affected_object_id: str | None = Field(None, max_length=64)
    affected_path: str | None = Field(None, max_length=500)
    source_links: dict[str, Any] = Field(default_factory=dict)
    economic_impact: dict[str, Any] = Field(default_factory=dict)
    detected_by: Literal[
        "cyrenza_check", "cyrenza_model", "cyrenza_evaluator", "customer_reviewer",
    ]
    was_escalated: bool = False
    escaped_delivery: bool = False
    root_cause: str | None = Field(None, max_length=120)
    preventability: str | None = Field(None, max_length=4000)
    assigned_user_id: str | None = Field(None, max_length=36)


class FindingResolution(_StrictModel):
    status: Literal["resolved", "accepted_exception"]
    resolution: str = Field(..., min_length=3, max_length=10000)


class ReviewSessionCreate(_StrictModel):
    # Authenticated customer-workspace professional; never an internal CRE expert.
    reviewer_role: str = Field(..., min_length=2, max_length=80)
    review_layer: Literal["analyst", "senior", "specialist", "customer_acceptance", "committee"]


class ReviewSessionAction(_StrictModel):
    action: Literal["pause", "resume", "complete", "cancel"]
    result: Literal["passed", "returned", "escalated"] | None = None
    review_note: str | None = Field(None, max_length=10000)
    senior_escalation_required: bool = False

    @model_validator(mode="after")
    def completed_review_has_result(self):
        if self.action == "complete" and self.result is None:
            raise ValueError("Completing a review requires result")
        return self


class CorrectionCreate(_StrictModel):
    finding_id: str | None = Field(None, max_length=36)
    target_type: str = Field(..., min_length=2, max_length=64)
    target_id: str | None = Field(None, max_length=64)
    target_path: str | None = Field(None, max_length=500)
    previous_value: dict[str, Any]
    corrected_value: dict[str, Any]
    reason: str = Field(..., min_length=3, max_length=10000)
    root_cause: str | None = Field(None, max_length=120)
    prevention_candidate: str | None = Field(None, max_length=4000)


class AcceptanceCreate(_StrictModel):
    decision: Literal["accepted", "accepted_with_exceptions", "returned", "rejected"]
    note: str = Field(..., min_length=3, max_length=10000)
    accepted_by_role: str = Field(..., min_length=2, max_length=80)


class DelegationSignalCreate(_StrictModel):
    signal: Literal[
        "expand_scope", "repeat_scope", "reduce_scope", "stop_delegating",
    ]
    note: str = Field(..., min_length=3, max_length=10000)


class CostRateCreate(_StrictModel):
    # Customer role-cost rate used to measure customer review effort.
    role_name: str = Field(..., min_length=2, max_length=80)
    hourly_cost: Decimal = Field(..., ge=0, max_digits=18, decimal_places=4)
    currency: str = Field(..., min_length=3, max_length=3, pattern="^[A-Za-z]{3}$")
    effective_from: date
    effective_to: date | None = None

    @model_validator(mode="after")
    def dates_are_ordered(self):
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to cannot precede effective_from")
        return self


class ProductionCapabilities(BaseModel):
    can_edit: bool
    can_review: bool
    can_accept: bool
    can_view_internal_metrics: bool


class DeliverableResponse(BaseModel):
    deliverable_id: str
    deal_id: str
    professional_work_id: str | None = None
    property_id: str | None
    deliverable_type: str
    title: str
    evidence_class: str
    evaluation_mode: str
    status: str
    scope: dict[str, Any]
    exclusions: list[str]
    responsibility_boundary: dict[str, Any]
    acceptance_requirements: list[str]
    source_cutoff_at: datetime | None
    due_at: datetime | None
    responsible_user_id: str | None
    created_by_user_id: str
    created_at: datetime
    updated_at: datetime
    latest_version: int | None = None
    format: str | None = None
    review_state: str | None = None
    accepted_by_user_id: str | None = None


class VersionResponse(BaseModel):
    deliverable_version_id: str
    deliverable_id: str
    version: int
    status: str
    artifact_id: str | None
    source_snapshot: dict[str, Any]
    output_snapshot: dict[str, Any]
    policy_version_ids: list[str]
    production_metadata: dict[str, Any]
    change_summary: str | None
    produced_by: str
    manual_production_intervention_count: int | None
    created_by_user_id: str
    created_at: datetime


class EvaluationResponse(BaseModel):
    evaluation_id: str
    deliverable_version_id: str
    evaluation_type: str
    evaluator_type: str
    evaluator_id: str | None
    status: str
    summary: str | None
    metrics: dict[str, Any]
    started_at: datetime
    completed_at: datetime | None


class FindingResponse(BaseModel):
    finding_id: str
    deliverable_version_id: str
    evaluation_id: str | None
    severity: str
    category: str
    status: str
    title: str
    description: str
    affected_object_type: str | None
    affected_object_id: str | None
    affected_path: str | None
    source_links: dict[str, Any]
    economic_impact: dict[str, Any]
    detected_by: str
    was_escalated: bool
    escaped_delivery: bool
    root_cause: str | None
    preventability: str | None
    assigned_user_id: str | None
    resolution: str | None
    resolved_by_user_id: str | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ReviewSessionResponse(BaseModel):
    review_session_id: str
    deliverable_version_id: str
    reviewer_user_id: str
    reviewer_role: str
    review_layer: str
    status: str
    started_at: datetime
    active_started_at: datetime | None
    paused_at: datetime | None
    completed_at: datetime | None
    active_seconds: int
    cost_rate_per_hour: Decimal | None
    cost_currency: str | None
    result: str | None
    review_note: str | None
    senior_escalation_required: bool


class CorrectionResponse(BaseModel):
    correction_id: str
    deliverable_version_id: str
    finding_id: str | None
    target_type: str
    target_id: str | None
    target_path: str | None
    previous_value: dict[str, Any]
    corrected_value: dict[str, Any]
    reason: str
    root_cause: str | None
    prevention_candidate: str | None
    corrected_by_user_id: str
    created_at: datetime


class AcceptanceResponse(BaseModel):
    acceptance_id: str
    deliverable_version_id: str
    decision: str
    note: str
    unresolved_findings: list[dict[str, Any]]
    responsibility_manifest: dict[str, Any]
    accepted_by_user_id: str
    accepted_by_role: str
    decided_at: datetime


class VersionDetailResponse(BaseModel):
    version: VersionResponse
    evaluations: list[EvaluationResponse]
    findings: list[FindingResponse]
    review_sessions: list[ReviewSessionResponse]
    corrections: list[CorrectionResponse]
    acceptances: list[AcceptanceResponse]
    capabilities: ProductionCapabilities


class DeliverableListResponse(BaseModel):
    count: int
    total: int
    offset: int
    limit: int
    has_more: bool
    deliverables: list[DeliverableResponse]


class VersionListResponse(BaseModel):
    count: int
    versions: list[VersionResponse]


class CostRateResponse(BaseModel):
    rate_id: str
    workspace_id: str
    role_name: str
    hourly_cost: Decimal
    currency: str
    effective_from: date
    effective_to: date | None
    created_at: datetime


class ProductionCostMetric(BaseModel):
    currency: str
    amount: Decimal


class ProductionMetricsResponse(BaseModel):
    deliverable_version_id: str
    customer_review_minutes: float
    total_review_minutes: float
    costs: list[ProductionCostMetric]
    completed_review_sessions: int
    senior_escalations: int
    finding_counts: dict[str, int]
    escaped_finding_counts: dict[str, int]
    t3_t4_escape_count: int


class ProductionContractResponse(BaseModel):
    finding_severities: dict[str, str]
    evaluation_types: dict[str, str]
    acceptance_decisions: dict[str, str]
    visibility: dict[str, str]


class DelegationSignalResponse(BaseModel):
    learning_event_id: str
    deliverable_version_id: str
    signal: str
    note: str
    evidence_class: str
    evaluation_mode: str
    created_at: datetime


@router.get("/production/contract", response_model=ProductionContractResponse)
async def get_production_contract(
    auth: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    return {
        "finding_severities": {
            "t0": "Presentation-only; no substantive professional effect.",
            "t1": "Immaterial factual or formatting defect; no analytical effect.",
            "t2": "Professional-quality defect requiring rework but not expected to move the decision.",
            "t3": "Economically material or decision-moving defect.",
            "t4": "Authority, compliance, source-integrity, or fundamental calculation failure; delivery is unacceptable.",
        },
        "evaluation_types": {
            "source_integrity": "Required evidence, versions, cut-off, and provenance are controlled.",
            "cre_structure": "CRE entities, periods, lease chains, and transaction state are structurally correct.",
            "calculation_integrity": "Deterministic calculations and dependent outputs reconcile.",
            "policy_compliance": "The exact effective Firm Policy version was deterministically applied.",
            "professional_judgment": "An authorized professional completed the judgment review.",
            "deliverable_consistency": "Every output in the package reflects the same accepted state.",
        },
        "acceptance_decisions": {
            "accepted": "Accepted with no unresolved T2–T4 finding.",
            "accepted_with_exceptions": "Accepted with explicit non-material exceptions; T3/T4 remain prohibited.",
            "returned": "Returned for a corrected version.",
            "rejected": "Rejected as unsuitable for delivery.",
        },
        "visibility": {
            "cre_user": "Show readiness, material exceptions, accepted version, responsibility scope, and current action.",
            "internal_operations": "Show T0–T4 details, review time, cost rates, escape analysis, and prevention candidates.",
        },
    }


@router.post(
    "/deals/{deal_id}/production-deliverables",
    status_code=201,
    response_model=DeliverableResponse,
)
async def create_production_deliverable(
    deal_id: str,
    body: DeliverableCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    if body.responsible_user_id:
        await _require_workspace_user(body.responsible_user_id, deal.workspace_id, auth, session)
    payload = body.model_dump()
    professional_work_id = payload.pop("professional_work_id", None)
    if professional_work_id:
        work = await resolve_deal_work_projection(
            session, deal=deal, professional_work_id=professional_work_id,
        )
        if work is None:
            raise HTTPException(404, "Professional work not found")
        if work.status in {"completed", "cancelled"}:
            raise HTTPException(
                409,
                "Completed or cancelled professional work cannot receive a deliverable",
            )
    else:
        work = await create_professional_work(
            session,
            deal=deal,
            user_id=auth.user_id,
            assignment_type="other_cre_work",
            subject_type="deal",
            title=body.title,
            purpose=str(body.scope.get("purpose") or f"Produce and accept {body.title}."),
            scope=body.scope,
            exclusions=body.exclusions,
            expected_outputs=[body.deliverable_type],
            source_cutoff_at=body.source_cutoff_at,
            due_at=body.due_at,
            owner_user_id=body.responsible_user_id,
        )
    try:
        row = await create_deliverable(
            session,
            deal=deal,
            user_id=auth.user_id,
            professional_work_id=work.id,
            **payload,
        )
        if work.status == "scoped":
            await transition_professional_work(
                session,
                work=work,
                deal=deal,
                user_id=auth.user_id,
                status="in_progress",
                change_summary="Professional deliverable opened",
            )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    return _serialize_deliverable(
        row,
        professional_work_id=work.id,
    )


@router.get(
    "/deals/{deal_id}/production-deliverables",
    response_model=DeliverableListResponse,
)
async def list_production_deliverables(
    deal_id: str,
    status: str | None = Query(None, max_length=24),
    deliverable_type: str | None = Query(None, max_length=64),
    document_format: str | None = Query(None, max_length=24),
    version: int | None = Query(None, ge=1),
    reviewer_user_id: str | None = Query(None, max_length=36),
    professional_work_id: str | None = Query(None, max_length=36),
    created_from: date | None = Query(None),
    created_to: date | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    deal = await _load_deal(deal_id, auth, session)
    query = select(DealProductionDeliverableRow).where(
        DealProductionDeliverableRow.tenant_id == auth.tenant_id,
        DealProductionDeliverableRow.deal_id == deal.id,
    )
    if status:
        query = query.where(DealProductionDeliverableRow.status == status)
    if deliverable_type:
        query = query.where(DealProductionDeliverableRow.deliverable_type == deliverable_type)
    if created_from:
        query = query.where(func.date(DealProductionDeliverableRow.created_at) >= created_from)
    if created_to:
        query = query.where(func.date(DealProductionDeliverableRow.created_at) <= created_to)
    if professional_work_id:
        query = query.where(
            select(ProfessionalWorkComponentRow.id)
            .where(
                ProfessionalWorkComponentRow.professional_work_id == professional_work_id,
                ProfessionalWorkComponentRow.deliverable_id
                == DealProductionDeliverableRow.id,
                ProfessionalWorkComponentRow.role == "output",
            )
            .correlate(DealProductionDeliverableRow)
            .exists()
        )
    version_exists = select(ProductionDeliverableVersionRow.id).where(
        ProductionDeliverableVersionRow.deliverable_id == DealProductionDeliverableRow.id,
    )
    if version:
        query = query.where(version_exists.where(
            ProductionDeliverableVersionRow.version == version,
        ).correlate(DealProductionDeliverableRow).exists())
    if document_format:
        query = query.where(select(ProductionDeliverableVersionRow.id).join(
            ArtifactRow, ArtifactRow.id == ProductionDeliverableVersionRow.artifact_id,
        ).where(
            ProductionDeliverableVersionRow.deliverable_id == DealProductionDeliverableRow.id,
            ArtifactRow.format == document_format,
        ).correlate(DealProductionDeliverableRow).exists())
    if reviewer_user_id:
        query = query.where(select(HumanReviewSessionRow.id).join(
            ProductionDeliverableVersionRow,
            ProductionDeliverableVersionRow.id == HumanReviewSessionRow.deliverable_version_id,
        ).where(
            ProductionDeliverableVersionRow.deliverable_id == DealProductionDeliverableRow.id,
            HumanReviewSessionRow.reviewer_user_id == reviewer_user_id,
        ).correlate(DealProductionDeliverableRow).exists())
    rows = []
    total = scanned = 0
    catalog = query.order_by(DealProductionDeliverableRow.updated_at.desc(), DealProductionDeliverableRow.id)
    while True:
        batch = list((await session.scalars(catalog.offset(scanned).limit(200))).all())
        if not batch:
            break
        for candidate in batch:
            try:
                await require_deliverable_evidence_access(deliverable=candidate, auth=auth, session=session)
            except HTTPException as exc:
                if exc.status_code not in {403, 404}:
                    raise
            else:
                if offset <= total < offset + limit:
                    rows.append(candidate)
                total += 1
        scanned += len(batch)
    work_ids = await _deliverable_work_ids(session, [row.id for row in rows])
    positions = await _deliverable_list_positions(session, [row.id for row in rows])
    return {
        "count": len(rows),
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(rows) < total,
        "deliverables": [
            {
                **_serialize_deliverable(
                    row, professional_work_id=work_ids.get(row.id),
                ),
                **positions.get(row.id, {}),
            }
            for row in rows
        ],
    }


@router.get(
    "/deals/{deal_id}/production-deliverables/{deliverable_id}",
    response_model=DeliverableResponse,
)
async def get_production_deliverable(
    deal_id: str,
    deliverable_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    deal = await _load_deal(deal_id, auth, session)
    row = await _load_deliverable(deliverable_id, deal, auth, session)
    work_ids = await _deliverable_work_ids(session, [row.id])
    return _serialize_deliverable(
        row, professional_work_id=work_ids.get(row.id),
    )


@router.post(
    "/deals/{deal_id}/production-deliverables/{deliverable_id}/versions",
    status_code=201,
    response_model=VersionResponse,
)
async def create_production_version(
    deal_id: str,
    deliverable_id: str,
    body: DeliverableVersionCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    deliverable = await _load_deliverable(deliverable_id, deal, auth, session)
    artifact = None
    if body.artifact_id:
        artifact = await session.get(ArtifactRow, body.artifact_id)
        if artifact is None or artifact.tenant_id != auth.tenant_id:
            raise HTTPException(404, "Artifact not found")
    try:
        row = await create_deliverable_version(
            session,
            deliverable=deliverable,
            user_id=auth.user_id,
            artifact=artifact,
            **body.model_dump(exclude={"artifact_id"}),
        )
    except ProductionConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    return _serialize_version(row)


@router.get(
    "/deals/{deal_id}/production-deliverables/{deliverable_id}/versions",
    response_model=VersionListResponse,
)
async def list_production_versions(
    deal_id: str,
    deliverable_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    deal = await _load_deal(deal_id, auth, session)
    deliverable = await _load_deliverable(deliverable_id, deal, auth, session)
    rows = list(
        (
            await session.scalars(
                select(ProductionDeliverableVersionRow)
                .where(ProductionDeliverableVersionRow.deliverable_id == deliverable.id)
                .order_by(ProductionDeliverableVersionRow.version.desc())
            )
        ).all()
    )
    return {"count": len(rows), "versions": [_serialize_version(r) for r in rows]}


@router.get(
    "/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}",
    response_model=VersionDetailResponse,
)
async def get_production_version(
    deal_id: str,
    deliverable_id: str,
    version_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    deal = await _load_deal(deal_id, auth, session)
    member = await require_workspace_member(deal.workspace_id, auth, session)
    deliverable = await _load_deliverable(deliverable_id, deal, auth, session)
    version = await _load_version(version_id, deliverable, auth, session)
    return await _version_detail(session, version, _capabilities(member, auth))


@router.post(
    "/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/evaluations",
    status_code=201,
    response_model=EvaluationResponse,
)
async def start_evaluation(
    deal_id: str,
    deliverable_id: str,
    version_id: str,
    body: EvaluationCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    _, _, version = await _load_scope(deal_id, deliverable_id, version_id, auth, session, min_role="editor")
    try:
        row = await create_evaluation(
            session,
            version=version,
            user_id=auth.user_id,
            **body.model_dump(),
        )
    except ProductionConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    return _serialize_evaluation(row)


@router.post(
    "/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/evaluations/{evaluation_id}/complete",
    response_model=EvaluationResponse,
)
async def finish_evaluation(
    deal_id: str,
    deliverable_id: str,
    version_id: str,
    evaluation_id: str,
    body: EvaluationComplete = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    _, _, version = await _load_scope(deal_id, deliverable_id, version_id, auth, session, min_role="editor")
    row = await _load_evaluation(evaluation_id, version, auth, session)
    try:
        row = await complete_evaluation(session, evaluation=row, **body.model_dump())
    except ProductionConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    return _serialize_evaluation(row)


@router.post(
    "/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/findings",
    status_code=201,
    response_model=FindingResponse,
)
async def add_evaluation_finding(
    deal_id: str,
    deliverable_id: str,
    version_id: str,
    body: FindingCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    deal, _, version = await _load_scope(deal_id, deliverable_id, version_id, auth, session, min_role="editor")
    await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    evaluation = None
    if body.evaluation_id:
        evaluation = await _load_evaluation(body.evaluation_id, version, auth, session)
    if body.assigned_user_id:
        await _require_workspace_user(body.assigned_user_id, deal.workspace_id, auth, session)
    row = await create_finding(
        session,
        version=version,
        evaluation=evaluation,
        user_id=auth.user_id,
        payload=body.model_dump(exclude={"evaluation_id"}),
    )
    await session.commit()
    return _serialize_finding(row)


@router.post(
    "/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/findings/{finding_id}/resolve",
    response_model=FindingResponse,
)
async def resolve_evaluation_finding(
    deal_id: str,
    deliverable_id: str,
    version_id: str,
    finding_id: str,
    body: FindingResolution = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    _, _, version = await _load_scope(deal_id, deliverable_id, version_id, auth, session, min_role="editor")
    finding = await _load_finding(finding_id, version, auth, session)
    try:
        row = await resolve_finding(session, finding=finding, user_id=auth.user_id, **body.model_dump())
    except ProductionConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    await session.refresh(row)
    return _serialize_finding(row)


@router.post(
    "/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/review-sessions",
    status_code=201,
    response_model=ReviewSessionResponse,
)
async def start_human_review(
    deal_id: str,
    deliverable_id: str,
    version_id: str,
    body: ReviewSessionCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    _, _, version = await _load_scope(deal_id, deliverable_id, version_id, auth, session, min_role="editor")
    try:
        row = await start_review_session(session, version=version, user_id=auth.user_id, **body.model_dump())
    except ProductionConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    return _serialize_review(row)


@router.post(
    "/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/review-sessions/{review_id}/action",
    response_model=ReviewSessionResponse,
)
async def act_on_human_review(
    deal_id: str,
    deliverable_id: str,
    version_id: str,
    review_id: str,
    body: ReviewSessionAction = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    _, _, version = await _load_scope(deal_id, deliverable_id, version_id, auth, session, min_role="editor")
    review = await _load_review(review_id, version, auth, session)
    if review.reviewer_user_id != auth.user_id:
        await require_workspace_member(review.workspace_id, auth, session, min_role="admin")
    try:
        row = await transition_review_session(session, review=review, **body.model_dump())
    except ProductionConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    return _serialize_review(row)


@router.post(
    "/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/corrections",
    status_code=201,
    response_model=CorrectionResponse,
)
async def add_production_correction(
    deal_id: str,
    deliverable_id: str,
    version_id: str,
    body: CorrectionCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    _, deliverable, version = await _load_scope(deal_id, deliverable_id, version_id, auth, session, min_role="editor")
    finding = None
    if body.finding_id:
        finding = await _load_finding(body.finding_id, version, auth, session)
    row = await record_correction(
        session,
        version=version,
        deliverable=deliverable,
        finding=finding,
        user_id=auth.user_id,
        payload=body.model_dump(exclude={"finding_id"}),
    )
    await session.commit()
    return _serialize_correction(row)


@router.post(
    "/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/acceptance",
    status_code=201,
    response_model=AcceptanceResponse,
)
async def decide_production_acceptance(
    deal_id: str,
    deliverable_id: str,
    version_id: str,
    body: AcceptanceCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    _, deliverable, version = await _load_scope(deal_id, deliverable_id, version_id, auth, session, min_role="admin")
    try:
        result = await accept_deliverable_version(
            session,
            version=version,
            deliverable=deliverable,
            user_id=auth.user_id,
            **body.model_dump(),
        )
    except ProductionConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    return _serialize_acceptance(result.acceptance)


@router.post(
    "/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/"
    "{version_id}/delegation-signal",
    status_code=201,
    response_model=DelegationSignalResponse,
)
async def record_production_delegation_signal(
    deal_id: str,
    deliverable_id: str,
    version_id: str,
    body: DelegationSignalCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    _, deliverable, version = await _load_scope(
        deal_id, deliverable_id, version_id, auth, session, min_role="admin",
    )
    try:
        row = await record_customer_delegation_signal(
            session,
            deliverable=deliverable,
            version=version,
            user_id=auth.user_id,
            **body.model_dump(),
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    payload = row.payload or {}
    return {
        "learning_event_id": row.id,
        "deliverable_version_id": version.id,
        "signal": payload.get("signal"),
        "note": payload.get("note"),
        "evidence_class": payload.get("evidence_class"),
        "evaluation_mode": payload.get("evaluation_mode"),
        "created_at": row.created_at,
    }


@router.get(
    "/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/metrics",
    response_model=ProductionMetricsResponse,
)
async def get_production_metrics(
    deal_id: str,
    deliverable_id: str,
    version_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> ProductionMetricsResponse:
    _, _, version = await _load_scope(deal_id, deliverable_id, version_id, auth, session, min_role="admin")
    return ProductionMetricsResponse.model_validate(await production_metrics(session, version=version))


@router.get("/workspaces/{workspace_id}/production-readiness")
async def get_empirical_production_readiness(
    workspace_id: str,
    deal_type: str | None = Query(None, min_length=2, max_length=64),
    deliverable_type: str | None = Query(None, min_length=2, max_length=64),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await require_workspace_member(workspace_id, auth, session, min_role="admin")
    return await empirical_production_readiness(
        session,
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        deal_type=deal_type,
        deliverable_type=deliverable_type,
    )


@router.post(
    "/workspaces/{workspace_id}/production-cost-rates",
    status_code=201,
    response_model=CostRateResponse,
)
async def create_production_cost_rate(
    workspace_id: str,
    body: CostRateCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    await require_workspace_member(workspace_id, auth, session, min_role="admin")
    overlapping = await session.scalar(
        select(ProductionRoleCostRateRow).where(
            ProductionRoleCostRateRow.tenant_id == auth.tenant_id,
            ProductionRoleCostRateRow.workspace_id == workspace_id,
            ProductionRoleCostRateRow.role_name == body.role_name,
            ProductionRoleCostRateRow.effective_from == body.effective_from,
        )
    )
    if overlapping:
        raise HTTPException(409, "A rate already starts on this date")
    row = ProductionRoleCostRateRow(
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        created_by_user_id=auth.user_id,
        currency=body.currency.upper(),
        **body.model_dump(exclude={"currency"}),
    )
    session.add(row)
    await session.flush()
    await session.commit()
    return _serialize_cost_rate(row)


@router.get(
    "/workspaces/{workspace_id}/production-cost-rates",
    response_model=list[CostRateResponse],
)
async def list_production_cost_rates(
    workspace_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    await require_workspace_member(workspace_id, auth, session, min_role="admin")
    rows = list(
        (
            await session.scalars(
                select(ProductionRoleCostRateRow)
                .where(
                    ProductionRoleCostRateRow.tenant_id == auth.tenant_id,
                    ProductionRoleCostRateRow.workspace_id == workspace_id,
                )
                .order_by(
                    ProductionRoleCostRateRow.role_name,
                    ProductionRoleCostRateRow.effective_from.desc(),
                )
            )
        ).all()
    )
    return [_serialize_cost_rate(row) for row in rows]


async def _load_scope(deal_id, deliverable_id, version_id, auth, session, *, min_role):
    deal = await _load_deal(deal_id, auth, session, min_role=min_role)
    deliverable = await _load_deliverable(deliverable_id, deal, auth, session)
    version = await _load_version(version_id, deliverable, auth, session)
    return deal, deliverable, version


async def _load_deal(deal_id, auth, session, *, min_role="viewer"):
    return await require_deal_access(
        deal_id=deal_id,
        auth=auth,
        session=session,
        min_role=min_role,
    )


async def _load_deliverable(deliverable_id, deal, auth, session):
    row = await session.get(DealProductionDeliverableRow, deliverable_id)
    if row is None or row.tenant_id != auth.tenant_id or row.deal_id != deal.id:
        raise HTTPException(404, "Production deliverable not found")
    await require_deliverable_evidence_access(deliverable=row, auth=auth, session=session)
    return row


async def _load_version(version_id, deliverable, auth, session):
    row = await session.get(ProductionDeliverableVersionRow, version_id)
    if row is None or row.tenant_id != auth.tenant_id or row.deliverable_id != deliverable.id:
        raise HTTPException(404, "Deliverable version not found")
    return row


async def _load_evaluation(evaluation_id, version, auth, session):
    row = await session.get(DeliverableEvaluationRow, evaluation_id)
    if row is None or row.tenant_id != auth.tenant_id or row.deliverable_version_id != version.id:
        raise HTTPException(404, "Evaluation not found")
    return row


async def _load_finding(finding_id, version, auth, session):
    row = await session.get(EvaluationFindingRow, finding_id)
    if row is None or row.tenant_id != auth.tenant_id or row.deliverable_version_id != version.id:
        raise HTTPException(404, "Finding not found")
    return row


async def _load_review(review_id, version, auth, session):
    row = await session.get(HumanReviewSessionRow, review_id)
    if row is None or row.tenant_id != auth.tenant_id or row.deliverable_version_id != version.id:
        raise HTTPException(404, "Review session not found")
    return row


async def _require_workspace_user(user_id, workspace_id, auth, session):
    from cyrenza.models import UserRow, WorkspaceMemberRow, WorkspaceRow

    user = await session.get(UserRow, user_id)
    if user is None or user.tenant_id != auth.tenant_id or user.status != "active":
        raise HTTPException(422, "Assigned user must be an active tenant user")
    workspace = await session.get(WorkspaceRow, workspace_id)
    if workspace and workspace.owner_id == user_id:
        return
    membership = await session.scalar(
        select(WorkspaceMemberRow).where(
            WorkspaceMemberRow.workspace_id == workspace_id,
            WorkspaceMemberRow.user_id == user_id,
            WorkspaceMemberRow.tenant_id == auth.tenant_id,
        )
    )
    if membership is None:
        raise HTTPException(422, "Assigned user must belong to this workspace")


async def _version_detail(session, version, capabilities):
    evaluations = list(
        (
            await session.scalars(
                select(DeliverableEvaluationRow)
                .where(DeliverableEvaluationRow.deliverable_version_id == version.id)
                .order_by(DeliverableEvaluationRow.started_at)
            )
        ).all()
    )
    findings = list(
        (
            await session.scalars(
                select(EvaluationFindingRow)
                .where(EvaluationFindingRow.deliverable_version_id == version.id)
                .order_by(EvaluationFindingRow.created_at)
            )
        ).all()
    )
    reviews = list(
        (
            await session.scalars(
                select(HumanReviewSessionRow)
                .where(HumanReviewSessionRow.deliverable_version_id == version.id)
                .order_by(HumanReviewSessionRow.started_at)
            )
        ).all()
    )
    corrections = list(
        (
            await session.scalars(
                select(ProductionCorrectionRow)
                .where(ProductionCorrectionRow.deliverable_version_id == version.id)
                .order_by(ProductionCorrectionRow.created_at)
            )
        ).all()
    )
    acceptances = list(
        (
            await session.scalars(
                select(DeliverableAcceptanceRow)
                .where(DeliverableAcceptanceRow.deliverable_version_id == version.id)
                .order_by(DeliverableAcceptanceRow.decided_at)
            )
        ).all()
    )
    return {
        "version": _serialize_version(version),
        "evaluations": [_serialize_evaluation(row) for row in evaluations],
        "findings": [_serialize_finding(row) for row in findings],
        "review_sessions": [_serialize_review(row) for row in reviews],
        "corrections": [_serialize_correction(row) for row in corrections],
        "acceptances": [_serialize_acceptance(row) for row in acceptances],
        "capabilities": capabilities,
    }


def _capabilities(member, auth):
    role = getattr(member, "role", None)
    is_tenant_admin = auth.role in {UserRole.ADMIN.value, UserRole.SUPER_ADMIN.value}
    can_edit = is_tenant_admin or member is None or role in {"owner", "admin", "editor"}
    can_accept = is_tenant_admin or member is None or role in {"owner", "admin"}
    return {
        "can_edit": can_edit,
        "can_review": can_edit,
        "can_accept": can_accept,
        "can_view_internal_metrics": can_accept,
    }


def _serialize_deliverable(row, *, professional_work_id=None):
    return {
        "deliverable_id": row.id,
        "deal_id": row.deal_id,
        "professional_work_id": professional_work_id,
        "property_id": row.property_id,
        "deliverable_type": row.deliverable_type,
        "title": row.title,
        "evidence_class": row.evidence_class,
        "evaluation_mode": row.evaluation_mode,
        "status": row.status,
        "scope": row.scope or {},
        "exclusions": row.exclusions or [],
        "responsibility_boundary": row.responsibility_boundary or {},
        "acceptance_requirements": row.acceptance_requirements or [],
        "source_cutoff_at": row.source_cutoff_at,
        "due_at": row.due_at,
        "responsible_user_id": row.responsible_user_id,
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


async def _deliverable_work_ids(session, deliverable_ids: list[str]) -> dict[str, str]:
    return await fetch_deliverable_work_ids(session, deliverable_ids)


async def _deliverable_list_positions(
    session, deliverable_ids: list[str],
) -> dict[str, dict[str, Any]]:
    if not deliverable_ids:
        return {}
    versions = list((await session.scalars(
        select(ProductionDeliverableVersionRow).where(
            ProductionDeliverableVersionRow.deliverable_id.in_(deliverable_ids),
        ).order_by(
            ProductionDeliverableVersionRow.deliverable_id,
            ProductionDeliverableVersionRow.version.desc(),
        ),
    )).all())
    latest: dict[str, ProductionDeliverableVersionRow] = {}
    for row in versions:
        latest.setdefault(row.deliverable_id, row)
    version_ids = [row.id for row in latest.values()]
    artifacts = list((await session.scalars(select(ArtifactRow).where(
        ArtifactRow.id.in_([row.artifact_id for row in latest.values() if row.artifact_id]),
    ))).all()) if version_ids else []
    artifacts_by_id = {row.id: row for row in artifacts}
    reviews = list((await session.scalars(select(HumanReviewSessionRow).where(
        HumanReviewSessionRow.deliverable_version_id.in_(version_ids),
    ).order_by(HumanReviewSessionRow.started_at.desc()))).all()) if version_ids else []
    review_by_version: dict[str, HumanReviewSessionRow] = {}
    for row in reviews:
        review_by_version.setdefault(row.deliverable_version_id, row)
    acceptances = list((await session.scalars(select(DeliverableAcceptanceRow).where(
        DeliverableAcceptanceRow.deliverable_version_id.in_(version_ids),
    ).order_by(DeliverableAcceptanceRow.decided_at.desc()))).all()) if version_ids else []
    acceptance_by_version: dict[str, DeliverableAcceptanceRow] = {}
    for row in acceptances:
        acceptance_by_version.setdefault(row.deliverable_version_id, row)
    result: dict[str, dict[str, Any]] = {}
    for deliverable_id, version_row in latest.items():
        artifact = artifacts_by_id.get(version_row.artifact_id)
        review = review_by_version.get(version_row.id)
        acceptance = acceptance_by_version.get(version_row.id)
        result[deliverable_id] = {
            "latest_version": version_row.version,
            "format": artifact.format if artifact else None,
            "review_state": (
                acceptance.decision if acceptance else (
                    review.status if review else version_row.status
                )
            ),
            "accepted_by_user_id": (
                acceptance.accepted_by_user_id if acceptance else None
            ),
        }
    return result


def _serialize_version(row):
    return {
        "deliverable_version_id": row.id,
        "deliverable_id": row.deliverable_id,
        "version": row.version,
        "status": row.status,
        "artifact_id": row.artifact_id,
        "source_snapshot": row.source_snapshot or {},
        "output_snapshot": row.output_snapshot or {},
        "policy_version_ids": row.policy_version_ids or [],
        "production_metadata": row.production_metadata or {},
        "change_summary": row.change_summary,
        "produced_by": row.produced_by,
        "manual_production_intervention_count": (
            row.manual_production_intervention_count
        ),
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at,
    }


def _serialize_evaluation(row):
    return {
        "evaluation_id": row.id,
        "deliverable_version_id": row.deliverable_version_id,
        "evaluation_type": row.evaluation_type,
        "evaluator_type": row.evaluator_type,
        "evaluator_id": row.evaluator_id,
        "status": row.status,
        "summary": row.summary,
        "metrics": row.metrics or {},
        "started_at": row.started_at,
        "completed_at": row.completed_at,
    }


def _serialize_finding(row):
    return {
        "finding_id": row.id,
        "deliverable_version_id": row.deliverable_version_id,
        "evaluation_id": row.evaluation_id,
        "severity": row.severity,
        "category": row.category,
        "status": row.status,
        "title": row.title,
        "description": row.description,
        "affected_object_type": row.affected_object_type,
        "affected_object_id": row.affected_object_id,
        "affected_path": row.affected_path,
        "source_links": row.source_links or {},
        "economic_impact": row.economic_impact or {},
        "detected_by": row.detected_by,
        "was_escalated": row.was_escalated,
        "escaped_delivery": row.escaped_delivery,
        "root_cause": row.root_cause,
        "preventability": row.preventability,
        "assigned_user_id": row.assigned_user_id,
        "resolution": row.resolution,
        "resolved_by_user_id": row.resolved_by_user_id,
        "resolved_at": row.resolved_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _serialize_review(row):
    return {
        "review_session_id": row.id,
        "deliverable_version_id": row.deliverable_version_id,
        "reviewer_user_id": row.reviewer_user_id,
        "reviewer_role": row.reviewer_role,
        "review_layer": row.review_layer,
        "status": row.status,
        "started_at": row.started_at,
        "active_started_at": row.active_started_at,
        "paused_at": row.paused_at,
        "completed_at": row.completed_at,
        "active_seconds": row.active_seconds,
        "cost_rate_per_hour": row.cost_rate_per_hour,
        "cost_currency": row.cost_currency,
        "result": row.result,
        "review_note": row.review_note,
        "senior_escalation_required": row.senior_escalation_required,
    }


def _serialize_correction(row):
    return {
        "correction_id": row.id,
        "deliverable_version_id": row.deliverable_version_id,
        "finding_id": row.finding_id,
        "target_type": row.target_type,
        "target_id": row.target_id,
        "target_path": row.target_path,
        "previous_value": row.previous_value or {},
        "corrected_value": row.corrected_value or {},
        "reason": row.reason,
        "root_cause": row.root_cause,
        "prevention_candidate": row.prevention_candidate,
        "corrected_by_user_id": row.corrected_by_user_id,
        "created_at": row.created_at,
    }


def _serialize_acceptance(row):
    return {
        "acceptance_id": row.id,
        "deliverable_version_id": row.deliverable_version_id,
        "decision": row.decision,
        "note": row.note,
        "unresolved_findings": row.unresolved_findings or [],
        "responsibility_manifest": row.responsibility_manifest or {},
        "accepted_by_user_id": row.accepted_by_user_id,
        "accepted_by_role": row.accepted_by_role,
        "decided_at": row.decided_at,
    }


def _serialize_cost_rate(row):
    return {
        "rate_id": row.id,
        "workspace_id": row.workspace_id,
        "role_name": row.role_name,
        "hourly_cost": row.hourly_cost,
        "currency": row.currency,
        "effective_from": row.effective_from,
        "effective_to": row.effective_to,
        "created_at": row.created_at,
    }
