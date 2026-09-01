"""Typed Deal subjects and bounded professional-work APIs."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import or_, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.cre.professional_work import (
    ProfessionalWorkConflictError,
    link_property_to_deal,
    list_deal_property_links,
    natural_surface,
    resolve_deal_work_projection,
    unlink_property_from_deal,
)
from cyrenza.cre.taxonomy import (
    PROFESSIONAL_ASSIGNMENT_SURFACES,
    PROFESSIONAL_WORK_STATUSES,
    PROFESSIONAL_WORK_SUBJECT_TYPES,
)
from cyrenza.cre.work_authority import (
    WORK_AUTHORITY_STATUSES,
    WORK_ECONOMICS_EVENT_TYPES,
    WORK_EXCEPTION_RESPONSIBILITIES,
    WORK_SUBJECT_TYPES,
    WorkAuthorityConflictError,
    WorkAuthorityNotFoundError,
    WorkEvidenceAccessError,
    admit_evidence,
    assert_evidence_entitlement,
    assert_subject_entitlement,
    begin_correction,
    create_work,
    create_work_output,
    decide_work_acceptance,
    decide_work_output,
    list_acceptances,
    list_economics_events,
    list_evidence,
    list_subjects,
    list_work_exceptions,
    list_work_outputs,
    record_economics_event,
    resolve_work_exception,
    serialize_acceptance,
    serialize_economics_event,
    serialize_evidence,
    serialize_work_exception,
    serialize_work_output,
    serialize_work_output_acceptance,
    submit_work,
    submit_work_output,
    update_work,
    work_submission_readiness,
)
from cyrenza.cre.work_authority import (
    serialize_subject as serialize_authority_subject,
)
from cyrenza.cre.work_document_interpretation import (
    decide_work_document_relationship,
    enqueue_work_evidence_interpretation,
    list_work_facts,
    review_work_candidate,
    schedule_work_evidence_interpretation,
)
from cyrenza.models import (
    ArtifactRow,
    ConversationRow,
    DealPropertyLinkRow,
    DealRow,
    LeaseRow,
    ProfessionalWorkCandidateFactRow,
    ProfessionalWorkComponentRow,
    ProfessionalWorkDocumentInterpretationRunRow,
    ProfessionalWorkDocumentRelationshipRow,
    ProfessionalWorkEvidenceRow,
    ProfessionalWorkExceptionRow,
    ProfessionalWorkExternalReferenceRow,
    ProfessionalWorkOutputRow,
    ProfessionalWorkRevisionRow,
    ProfessionalWorkRow,
    ProfessionalWorkSubjectRow,
    PropertyRow,
    UserActionRequestRow,
    UserRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)
from cyrenza.security.deal_access import require_deal_access

router = APIRouter(tags=["cre-professional-work"])

PropertyLinkRole = Literal["primary", "included_asset", "collateral", "related"]
WorkSubjectType = Literal["deal", "property", "property_group", "lease", "document_set"]
NativeSubjectType = Literal["property", "lease", "document"]
WorkStatus = Literal["scoped", "in_progress", "in_review", "completed", "cancelled"]
ComponentType = Literal["tabular", "analysis_run", "diligence_issue", "deliverable"]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


AuthoritySubjectType = Literal["deal", "property", "lease", "document", "document_set"]
AuthorityWorkStatus = Literal[
    "scoped",
    "in_progress",
    "in_review",
    "returned",
    "accepted",
    "cancelled",
]


class AuthorityWorkSubjectInput(_StrictModel):
    subject_type: AuthoritySubjectType
    subject_id: str = Field(..., min_length=1, max_length=255)
    role: Literal["primary", "supporting"] = "primary"


class LeaseCreate(_StrictModel):
    workspace_id: str = Field(..., min_length=1, max_length=36)
    property_id: str | None = Field(None, max_length=36)
    lease_code: str | None = Field(None, max_length=80)
    tenant_name: str = Field(..., min_length=1, max_length=255)
    premises: str | None = Field(None, max_length=255)
    status: Literal["active", "expired", "terminated", "prospective"] = "active"
    metadata: dict[str, Any] = Field(default_factory=dict)


class LeaseResponse(BaseModel):
    lease_id: str
    workspace_id: str
    property_id: str | None
    lease_code: str | None
    tenant_name: str
    premises: str | None
    status: str
    metadata: dict[str, Any]
    created_by_user_id: str
    created_at: datetime
    updated_at: datetime


class AuthorityWorkEvidenceInput(_StrictModel):
    vault_file_id: str = Field(..., min_length=1, max_length=36)
    role: Literal["primary", "supporting", "reference"] = "supporting"
    declared_document_kind: str | None = Field(None, max_length=48)
    as_of_date: date | None = None
    effective_date: date | None = None


class AuthorityWorkExternalReferenceInput(_StrictModel):
    source_system: str = Field(..., min_length=2, max_length=64)
    object_type: str = Field(..., min_length=2, max_length=64)
    external_id: str = Field(..., min_length=1, max_length=512)
    source_url: str | None = Field(None, max_length=4000)


class AuthorityProfessionalWorkCreate(_StrictModel):
    workspace_id: str = Field(..., min_length=1, max_length=36)
    assignment_type: str = Field(..., min_length=2, max_length=64)
    title: str = Field(..., min_length=2, max_length=255)
    purpose: str = Field(..., min_length=3, max_length=10000)
    instructions: str | None = Field(None, max_length=12000)
    subjects: list[AuthorityWorkSubjectInput] = Field(..., min_length=1, max_length=5000)
    evidence: list[AuthorityWorkEvidenceInput] = Field(default_factory=list, max_length=5000)
    external_references: list[AuthorityWorkExternalReferenceInput] = Field(
        default_factory=list,
        max_length=100,
    )
    expected_outputs: list[str] = Field(..., min_length=1, max_length=50)
    responsibility_manifest: dict[str, Any]
    scope: dict[str, Any] = Field(default_factory=dict)
    exclusions: list[str] = Field(default_factory=list, max_length=100)
    deal_context_id: str | None = Field(None, max_length=36)
    source_cutoff_at: datetime | None = None
    due_at: datetime | None = None
    owner_user_id: str | None = Field(None, max_length=36)
    reviewer_user_id: str | None = Field(None, max_length=36)
    attention_reason: str | None = Field(None, max_length=4000)
    next_action: str | None = Field(None, max_length=2000)


class AuthorityProfessionalWorkPatch(_StrictModel):
    expected_version: int = Field(..., ge=1)
    change_summary: str = Field(..., min_length=3, max_length=4000)
    title: str | None = Field(None, min_length=2, max_length=255)
    purpose: str | None = Field(None, min_length=3, max_length=10000)
    instructions: str | None = Field(None, max_length=12000)
    status: Literal["in_progress", "cancelled"] | None = None
    scope: dict[str, Any] | None = None
    exclusions: list[str] | None = Field(None, max_length=100)
    expected_outputs: list[str] | None = Field(None, min_length=1, max_length=50)
    source_cutoff_at: datetime | None = None
    due_at: datetime | None = None
    owner_user_id: str | None = Field(None, max_length=36)
    reviewer_user_id: str | None = Field(None, max_length=36)
    attention_reason: str | None = Field(None, max_length=4000)
    next_action: str | None = Field(None, max_length=2000)


class AuthorityWorkSubmit(_StrictModel):
    expected_version: int = Field(..., ge=1)
    note: str = Field(..., min_length=3, max_length=4000)


class AuthorityWorkAcceptanceCreate(_StrictModel):
    expected_version: int = Field(..., ge=1)
    decision: Literal["accepted", "returned"]
    note: str = Field(..., min_length=3, max_length=10000)
    unresolved_material_matters: list[Any] = Field(default_factory=list, max_length=1000)
    reviewer_role: str = Field(..., min_length=2, max_length=80)
    authority_source: str = Field(..., min_length=3, max_length=4000)


class AuthorityWorkCorrectionCreate(_StrictModel):
    expected_version: int = Field(..., ge=1)
    reason: str = Field(..., min_length=3, max_length=10000)


class AuthorityWorkEvidenceAdmit(_StrictModel):
    vault_file_id: str = Field(..., min_length=1, max_length=36)
    role: Literal["primary", "supporting", "reference"] = "supporting"
    declared_document_kind: str | None = Field(None, max_length=48)
    as_of_date: date | None = None
    effective_date: date | None = None
    reason: str = Field(..., min_length=3, max_length=4000)


class AuthorityWorkInterpretationCreate(_StrictModel):
    declared_document_kind: str | None = Field(None, max_length=48)
    force: bool = False


class AuthorityWorkCandidateDecision(_StrictModel):
    decision: Literal["approved", "rejected"]


class AuthorityWorkDocumentRelationshipDecision(_StrictModel):
    decision: Literal["confirmed", "rejected"]


class AuthorityWorkEconomicsEventCreate(_StrictModel):
    event_type: str = Field(..., min_length=2, max_length=48)
    quantity: Decimal | None = None
    unit: str | None = Field(None, max_length=32)
    amount: Decimal | None = None
    currency: str | None = Field(None, min_length=3, max_length=3)
    metadata: dict[str, Any] = Field(default_factory=dict)
    occurred_at: datetime


class AuthorityWorkSubjectResponse(BaseModel):
    subject_link_id: str
    subject_type: str
    subject_id: str
    role: str
    position: int


class AuthorityWorkEvidenceResponse(BaseModel):
    evidence_link_id: str
    vault_file_id: str
    vault_file_version: int
    content_hash: str | None
    role: str
    declared_document_kind: str | None
    as_of_date: date | None
    effective_date: date | None
    admitted_by_user_id: str
    admitted_at: datetime


class AuthorityWorkInterpretationResponse(BaseModel):
    interpretation_run_id: str
    professional_work_id: str
    work_evidence_id: str
    status: str
    attempts: int
    outcome: str | None
    declared_document_kind: str
    predicted_document_kind: str | None
    classification_requires_confirmation: bool
    evidence_contract_kind: str | None
    evidence_contract_version: str | None
    metrics: dict[str, Any]
    error: str | None
    created_at: datetime
    completed_at: datetime | None


class AuthorityWorkCandidateFactResponse(BaseModel):
    candidate_fact_id: str
    interpretation_run_id: str
    work_evidence_id: str
    canonical_key: str
    scope_type: str
    scope_id: str | None
    value: Any
    display_value: str | None
    data_type: str
    unit: str | None
    currency: str | None
    effective_date: date | None
    validation_status: str
    validation_findings: list[Any]
    admission_status: str
    admitted_fact_id: str | None
    reviewed_by_user_id: str | None
    reviewed_at: datetime | None


class AuthorityWorkDocumentRelationshipResponse(BaseModel):
    relationship_id: str
    professional_work_id: str
    from_work_evidence_id: str
    to_work_evidence_id: str
    relationship_type: str
    status: str
    effective_date: date | None
    confidence: float | None
    evidence: list[Any]
    rationale: str | None
    confirmed_by_user_id: str | None
    confirmed_at: datetime | None


class AuthorityWorkExternalReferenceResponse(BaseModel):
    external_reference_id: str
    source_system: str
    object_type: str
    external_id: str
    source_url: str | None


class AuthorityWorkComponentResponse(BaseModel):
    component_link_id: str
    component_type: str
    component_id: str
    role: str
    created_at: datetime


class AuthorityWorkExceptionResponse(BaseModel):
    exception_id: str
    professional_work_id: str
    source_exception_id: str | None
    exception_key: str
    category: str
    responsibility: str
    severity: str
    blocking: bool
    status: str
    title: str
    detail: str
    context: dict[str, Any]
    assigned_user_id: str | None
    resolution: str | None
    resolved_by_user_id: str | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AuthorityWorkExceptionDecision(_StrictModel):
    decision: Literal["resolved", "accepted"]
    resolution: str = Field(..., min_length=3, max_length=10000)


class AuthorityWorkOutputCreate(_StrictModel):
    artifact_id: str = Field(..., min_length=1, max_length=36)
    produced_by: Literal["cyrenza", "client"] = "cyrenza"
    production_metadata: dict[str, Any] = Field(default_factory=dict)
    submit_for_review: bool = False


class AuthorityWorkOutputResponse(BaseModel):
    output_id: str
    professional_work_id: str
    artifact_id: str
    artifact_version: int
    title: str
    format: str
    status: str
    source_snapshot: dict[str, Any]
    production_metadata: dict[str, Any]
    produced_by: str
    created_by_user_id: str
    submitted_at: datetime | None
    created_at: datetime


class AuthorityWorkOutputAcceptanceCreate(_StrictModel):
    decision: Literal["accepted", "returned"]
    note: str = Field(..., min_length=3, max_length=10000)
    reviewer_role: str = Field(..., min_length=2, max_length=80)
    authority_source: str = Field(..., min_length=3, max_length=4000)


class AuthorityWorkOutputAcceptanceResponse(BaseModel):
    output_acceptance_id: str
    professional_work_output_id: str
    decision: str
    note: str
    reviewed_by_user_id: str
    reviewer_role: str
    authority_source: str
    decided_at: datetime


class AuthorityWorkOutputDecisionEnvelope(BaseModel):
    output: AuthorityWorkOutputResponse
    acceptance: AuthorityWorkOutputAcceptanceResponse


class AuthorityProfessionalWorkResponse(BaseModel):
    professional_work_id: str
    workspace_id: str
    deal_context_id: str | None
    assignment_type: str
    title: str
    purpose: str
    instructions: str | None
    status: AuthorityWorkStatus
    scope: dict[str, Any]
    exclusions: list[Any]
    expected_outputs: list[Any]
    responsibility_manifest: dict[str, Any]
    source_cutoff_at: datetime | None
    due_at: datetime | None
    owner_user_id: str | None
    reviewer_user_id: str | None
    attention_reason: str | None
    next_action: str | None
    version: int
    subjects: list[AuthorityWorkSubjectResponse]
    evidence: list[AuthorityWorkEvidenceResponse]
    external_references: list[AuthorityWorkExternalReferenceResponse]
    components: list[AuthorityWorkComponentResponse]
    exceptions: list[AuthorityWorkExceptionResponse]
    outputs: list[AuthorityWorkOutputResponse]
    submission_readiness: dict[str, Any]
    created_by_user_id: str
    started_at: datetime | None
    submitted_at: datetime | None
    accepted_at: datetime | None
    cancelled_at: datetime | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AuthorityProfessionalWorkEnvelope(BaseModel):
    professional_work: AuthorityProfessionalWorkResponse


class AuthorityProfessionalWorkConfirm(_StrictModel):
    workspace_id: str = Field(..., min_length=1, max_length=36)
    conversation_id: str = Field(..., min_length=1, max_length=36)
    user_action_request_id: str = Field(..., min_length=1, max_length=36)
    decision: Literal["confirm", "cancel"]
    proposal_version: int = Field(1, ge=1)


class AuthorityProfessionalWorkConfirmationResponse(BaseModel):
    status: Literal["confirmed", "cancelled"]
    user_action_request_id: str
    professional_work: AuthorityProfessionalWorkResponse | None


class AuthorityProfessionalWorkListResponse(BaseModel):
    count: int
    total: int
    offset: int
    limit: int
    has_more: bool
    items: list[AuthorityProfessionalWorkResponse]


class AuthorityWorkAcceptanceResponse(BaseModel):
    acceptance_id: str
    professional_work_id: str
    work_revision_id: str
    work_version: int
    decision: str
    note: str
    unresolved_material_matters: list[Any]
    responsibility_manifest: dict[str, Any]
    reviewed_by_user_id: str
    reviewer_role: str
    authority_source: str
    decided_at: datetime


class AuthorityWorkAcceptanceEnvelope(BaseModel):
    professional_work: AuthorityProfessionalWorkResponse
    acceptance: AuthorityWorkAcceptanceResponse


class AuthorityWorkEconomicsEventResponse(BaseModel):
    event_id: str
    event_type: str
    quantity: str | None
    unit: str | None
    amount: str | None
    currency: str | None
    metadata: dict[str, Any]
    occurred_at: datetime
    recorded_by_user_id: str | None


class AuthorityWorkEconomicsResponse(BaseModel):
    professional_work_id: str
    assignment_type: str
    events: list[AuthorityWorkEconomicsEventResponse]


class WorkSubjectInput(_StrictModel):
    subject_type: NativeSubjectType
    subject_id: str = Field(..., min_length=1, max_length=36)
    role: Literal["primary", "supporting"] = "primary"


class ProfessionalWorkCreate(_StrictModel):
    assignment_type: str = Field(..., min_length=2, max_length=64)
    subject_type: WorkSubjectType
    subjects: list[WorkSubjectInput] = Field(default_factory=list, max_length=5000)
    title: str = Field(..., min_length=2, max_length=255)
    purpose: str = Field(..., min_length=3, max_length=10000)
    instructions: str | None = Field(None, max_length=12000)
    scope: dict[str, Any] = Field(default_factory=dict)
    exclusions: list[str] = Field(default_factory=list, max_length=100)
    expected_outputs: list[str] = Field(default_factory=list, max_length=50)
    source_cutoff_at: datetime | None = None
    due_at: datetime | None = None
    owner_user_id: str | None = Field(None, max_length=36)
    reviewer_user_id: str | None = Field(None, max_length=36)
    attention_reason: str | None = Field(None, max_length=4000)
    next_action: str | None = Field(None, max_length=2000)


class ProfessionalWorkPatch(_StrictModel):
    expected_version: int = Field(..., ge=1)
    change_summary: str = Field(..., min_length=3, max_length=4000)
    assignment_type: str | None = Field(None, min_length=2, max_length=64)
    subject_type: WorkSubjectType | None = None
    subjects: list[WorkSubjectInput] | None = Field(None, max_length=5000)
    title: str | None = Field(None, min_length=2, max_length=255)
    purpose: str | None = Field(None, min_length=3, max_length=10000)
    instructions: str | None = Field(None, max_length=12000)
    status: WorkStatus | None = None
    scope: dict[str, Any] | None = None
    exclusions: list[str] | None = Field(None, max_length=100)
    expected_outputs: list[str] | None = Field(None, max_length=50)
    source_cutoff_at: datetime | None = None
    due_at: datetime | None = None
    owner_user_id: str | None = Field(None, max_length=36)
    reviewer_user_id: str | None = Field(None, max_length=36)
    attention_reason: str | None = Field(None, max_length=4000)
    next_action: str | None = Field(None, max_length=2000)


class ProfessionalWorkComponentAttach(_StrictModel):
    component_type: ComponentType
    component_id: str = Field(..., min_length=1, max_length=36)
    role: Literal["primary", "supporting", "finding", "output"] = "primary"


class ProfessionalWorkCapabilities(BaseModel):
    can_edit: bool
    can_attach_components: bool
    can_complete: bool
    can_cancel: bool
    can_submit_for_review: bool
    can_review: bool


class ProfessionalWorkSubjectResponse(BaseModel):
    subject_id: str
    subject_type: str
    role: str
    position: int


class ProfessionalWorkComponentResponse(BaseModel):
    component_id: str
    component_type: str
    role: str
    created_at: datetime


class ProfessionalWorkSummaryResponse(BaseModel):
    professional_work_id: str
    deal_id: str
    workspace_id: str
    assignment_type: str
    subject_type: str
    title: str
    purpose: str
    natural_surface: Literal["assistant", "tabular"]
    status: str
    expected_outputs: list[Any]
    owner_user_id: str | None
    reviewer_user_id: str | None
    action_required_by_user_id: str | None
    needs_attention: bool
    attention_reason: str | None
    next_action: str | None
    due_at: datetime | None
    version: int
    component_counts: dict[str, int]
    created_by_user_id: str
    created_at: datetime
    updated_at: datetime
    capabilities: ProfessionalWorkCapabilities


class ProfessionalWorkDetailResponse(ProfessionalWorkSummaryResponse):
    instructions: str | None
    scope: dict[str, Any]
    exclusions: list[Any]
    source_cutoff_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    subjects: list[ProfessionalWorkSubjectResponse]
    components: list[ProfessionalWorkComponentResponse]


class ProfessionalWorkEnvelope(BaseModel):
    professional_work: ProfessionalWorkDetailResponse


class ProfessionalWorkListResponse(BaseModel):
    count: int
    total: int
    offset: int
    limit: int
    has_more: bool
    items: list[ProfessionalWorkSummaryResponse]


class ProfessionalWorkRevisionResponse(BaseModel):
    revision_id: str
    version: int
    snapshot: dict[str, Any]
    change_summary: str
    changed_by_user_id: str
    created_at: datetime


class ProfessionalWorkContractResponse(BaseModel):
    assignment_types: dict[str, str]
    subject_types: list[str]
    statuses: list[str]
    authority_subject_types: list[str]
    authority_statuses: list[str]
    economics_event_types: list[str]
    exception_responsibilities: list[str]
    component_types: list[str]
    type_axes: dict[str, str]
    deal_composition: dict[str, Any]


class DealPropertyLinkCreate(_StrictModel):
    property_id: str = Field(..., min_length=1, max_length=36)
    role: PropertyLinkRole = "included_asset"
    is_primary: bool = False
    position: int | None = Field(None, ge=0, le=10000)

    @model_validator(mode="after")
    def primary_role_is_consistent(self):
        if self.role == "primary":
            self.is_primary = True
        elif self.is_primary:
            self.role = "primary"
        return self


class DealPropertyLinkPatch(_StrictModel):
    role: PropertyLinkRole | None = None
    is_primary: bool | None = None
    position: int | None = Field(None, ge=0, le=10000)

    @model_validator(mode="after")
    def primary_role_is_consistent(self):
        if self.is_primary is False:
            raise ValueError("Choose another Property as primary instead of unsetting it")
        if self.role == "primary":
            self.is_primary = True
        return self


class DealPropertyLinkResponse(BaseModel):
    link_id: str
    deal_id: str
    property_id: str
    property_name: str
    asset_class: str
    role: str
    is_primary: bool
    position: int
    created_at: datetime
    updated_at: datetime


class DealPropertyLinkEnvelope(BaseModel):
    property_link: DealPropertyLinkResponse


class DealPropertyLinkListResponse(BaseModel):
    count: int
    subject_scope: Literal["no_property", "single_property", "multi_property"]
    primary_property_id: str | None
    properties: list[DealPropertyLinkResponse]


@router.post("/leases", status_code=201, response_model=LeaseResponse)
async def create_lease_subject(
    body: LeaseCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await require_workspace_member(
        body.workspace_id,
        auth,
        session,
        min_role="editor",
    )
    if body.property_id:
        property_row = await session.get(PropertyRow, body.property_id)
        if (
            property_row is None
            or property_row.tenant_id != auth.tenant_id
            or property_row.workspace_id != body.workspace_id
        ):
            raise HTTPException(404, "Property not found in this workspace")
    row = LeaseRow(
        tenant_id=auth.tenant_id,
        workspace_id=body.workspace_id,
        property_id=body.property_id,
        lease_code=body.lease_code,
        tenant_name=body.tenant_name,
        premises=body.premises,
        status=body.status,
        metadata_=body.metadata,
        created_by_user_id=auth.user_id,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _serialize_lease(row)


@router.get("/leases", response_model=list[LeaseResponse])
async def list_lease_subjects(
    workspace_id: str = Query(..., min_length=1, max_length=36),
    property_id: str | None = Query(None, max_length=36),
    status: str | None = Query(None, max_length=24),
    search: str | None = Query(None, max_length=255),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> list[dict[str, Any]]:
    await require_workspace_member(
        workspace_id,
        auth,
        session,
        min_role="viewer",
    )
    statement = select(LeaseRow).where(
        LeaseRow.tenant_id == auth.tenant_id,
        LeaseRow.workspace_id == workspace_id,
    )
    if property_id:
        statement = statement.where(LeaseRow.property_id == property_id)
    if status:
        statement = statement.where(LeaseRow.status == status)
    if search:
        pattern = f"%{search.strip()}%"
        statement = statement.where(
            or_(
                LeaseRow.tenant_name.ilike(pattern),
                LeaseRow.premises.ilike(pattern),
                LeaseRow.lease_code.ilike(pattern),
            )
        )
    rows = list((await session.scalars(statement.order_by(LeaseRow.tenant_name, LeaseRow.premises))).all())
    return [_serialize_lease(row) for row in rows]


@router.get("/leases/{lease_id}", response_model=LeaseResponse)
async def get_lease_subject(
    lease_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await session.get(LeaseRow, lease_id)
    if row is None or row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Lease not found")
    await require_workspace_member(
        row.workspace_id,
        auth,
        session,
        min_role="viewer",
    )
    return _serialize_lease(row)


@router.get("/leases/{lease_id}/current-position")
async def get_lease_current_position(
    lease_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    lease = await session.get(LeaseRow, lease_id)
    if lease is None or lease.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Lease not found")
    await require_workspace_member(
        lease.workspace_id,
        auth,
        session,
        min_role="viewer",
    )
    work = await session.scalar(
        select(ProfessionalWorkRow)
        .join(
            ProfessionalWorkSubjectRow,
            ProfessionalWorkSubjectRow.professional_work_id == ProfessionalWorkRow.id,
        )
        .where(
            ProfessionalWorkSubjectRow.lease_id == lease.id,
            ProfessionalWorkRow.status == "accepted",
        )
        .order_by(
            ProfessionalWorkRow.accepted_at.desc(),
            ProfessionalWorkRow.updated_at.desc(),
        )
        .limit(1)
    )
    if work is None:
        return {
            "lease": _serialize_lease(lease),
            "position": None,
            "facts": [],
        }
    return {
        "lease": _serialize_lease(lease),
        "position": {
            "accepted_at": work.accepted_at,
            "purpose": work.purpose,
        },
        "facts": [item for item in await list_work_facts(session, work=work) if item["is_current"]],
    }


# Assignment, evidence, versioning and acceptance records are internal
# authority machinery. These compatibility routes remain temporarily callable
# by backend migrations and acceptance tests, but they are deliberately absent
# from the customer-facing OpenAPI contract.
internal_router = APIRouter(
    tags=["internal-professional-production"],
    include_in_schema=False,
)


@internal_router.post(
    "/professional-work",
    status_code=201,
    response_model=AuthorityProfessionalWorkEnvelope,
)
async def create_authoritative_professional_work(
    body: AuthorityProfessionalWorkCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await require_workspace_member(
        body.workspace_id,
        auth,
        session,
        min_role="editor",
    )
    try:
        row = await create_work(
            session,
            tenant_id=auth.tenant_id,
            workspace_id=body.workspace_id,
            user_id=auth.user_id,
            assignment_type=body.assignment_type,
            title=body.title,
            purpose=body.purpose,
            instructions=body.instructions,
            subjects=[item.model_dump() for item in body.subjects],
            evidence=[item.model_dump() for item in body.evidence],
            external_references=[item.model_dump() for item in body.external_references],
            expected_outputs=body.expected_outputs,
            responsibility_manifest=body.responsibility_manifest,
            scope=body.scope,
            exclusions=body.exclusions,
            deal_context_id=body.deal_context_id,
            source_cutoff_at=body.source_cutoff_at,
            due_at=body.due_at,
            owner_user_id=body.owner_user_id,
            reviewer_user_id=body.reviewer_user_id,
            attention_reason=body.attention_reason,
            next_action=body.next_action,
            caller_role=auth.role,
        )
    except WorkAuthorityNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except WorkEvidenceAccessError as exc:
        raise HTTPException(403, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    await session.refresh(row)
    return {
        "professional_work": await _serialize_authority_work(session, row=row),
    }


@internal_router.get(
    "/professional-work",
    response_model=AuthorityProfessionalWorkListResponse,
)
async def list_authoritative_professional_work(
    workspace_id: str = Query(..., min_length=1, max_length=36),
    status: AuthorityWorkStatus | None = Query(None),
    assignment_type: str | None = Query(None, max_length=64),
    deal_context_id: str | None = Query(None, max_length=36),
    owner_user_id: str | None = Query(None, max_length=36),
    reviewer_user_id: str | None = Query(None, max_length=36),
    include_archived: bool = Query(False),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await require_workspace_member(
        workspace_id,
        auth,
        session,
        min_role="viewer",
    )
    filters: list[Any] = []
    if status:
        filters.append(ProfessionalWorkRow.status == status)
    if assignment_type:
        filters.append(ProfessionalWorkRow.assignment_type == assignment_type)
    if deal_context_id:
        filters.append(ProfessionalWorkRow.deal_context_id == deal_context_id)
    if owner_user_id:
        filters.append(ProfessionalWorkRow.owner_user_id == owner_user_id)
    if reviewer_user_id:
        filters.append(ProfessionalWorkRow.reviewer_user_id == reviewer_user_id)
    if not include_archived:
        filters.append(ProfessionalWorkRow.archived_at.is_(None))
    rows = list(
        (
            await session.scalars(
                select(ProfessionalWorkRow)
                .where(
                    ProfessionalWorkRow.tenant_id == auth.tenant_id,
                    ProfessionalWorkRow.workspace_id == workspace_id,
                    *filters,
                )
                .order_by(ProfessionalWorkRow.updated_at.desc(), ProfessionalWorkRow.id)
            )
        ).all()
    )
    visible: list[ProfessionalWorkRow] = []
    for row in rows:
        try:
            await assert_subject_entitlement(
                session,
                work=row,
                user_id=auth.user_id,
            )
            await assert_evidence_entitlement(
                session,
                work=row,
                user_id=auth.user_id,
                caller_role=auth.role,
            )
        except WorkEvidenceAccessError:
            continue
        visible.append(row)
    page = visible[offset : offset + limit]
    return {
        "count": len(page),
        "total": len(visible),
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(page) < len(visible),
        "items": [await _serialize_authority_work(session, row=row) for row in page],
    }


@internal_router.get(
    "/professional-work/contract",
    response_model=ProfessionalWorkContractResponse,
)
async def get_professional_work_contract(
    auth: AuthContext = Depends(get_current_user),
) -> dict[str, Any]:
    return {
        "assignment_types": dict(PROFESSIONAL_ASSIGNMENT_SURFACES),
        "subject_types": list(PROFESSIONAL_WORK_SUBJECT_TYPES),
        "statuses": list(PROFESSIONAL_WORK_STATUSES),
        "authority_subject_types": list(WORK_SUBJECT_TYPES),
        "authority_statuses": list(WORK_AUTHORITY_STATUSES),
        "economics_event_types": sorted(WORK_ECONOMICS_EVENT_TYPES),
        "exception_responsibilities": list(WORK_EXCEPTION_RESPONSIBILITIES),
        "component_types": ["tabular", "analysis_run", "diligence_issue", "deliverable"],
        "type_axes": {
            "deal.deal_type": "The CRE transaction or capital matter.",
            "professional_work.assignment_type": "The bounded professional instruction being performed.",
            "professional_work.subject_type": "What the instruction concerns.",
            "decision_package.decision_gate_type": "The human authority gate being decided.",
        },
        "deal_composition": {
            "landing": "deal_position_and_professional_work",
            "secondary_destinations": ["deal_room", "decisions"],
            "work_routes": {
                "tabular": "saved_tabular_review",
                "analysis": "deterministic_deal_analysis",
                "diligence": "diligence_issue_review",
                "deliverable": "professional_output_and_acceptance",
            },
            "standalone_analysis_tab": False,
            "standalone_tabular_tab": False,
        },
    }


@internal_router.post(
    "/professional-work/confirm",
    response_model=AuthorityProfessionalWorkConfirmationResponse,
)
async def confirm_assistant_professional_work(
    body: AuthorityProfessionalWorkConfirm = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Execute the exact Work proposal approved by the authenticated user."""

    await require_workspace_member(
        body.workspace_id,
        auth,
        session,
        min_role="editor",
    )
    conversation = await session.scalar(
        select(ConversationRow)
        .where(
            ConversationRow.id == body.conversation_id,
            ConversationRow.tenant_id == auth.tenant_id,
            ConversationRow.workspace_id == body.workspace_id,
            ConversationRow.user_id == auth.user_id,
        )
        .with_for_update()
    )
    if conversation is None:
        raise HTTPException(404, "Assistant conversation not found")
    action = await session.scalar(
        select(UserActionRequestRow)
        .where(
            UserActionRequestRow.id == body.user_action_request_id,
            UserActionRequestRow.tenant_id == auth.tenant_id,
            UserActionRequestRow.workspace_id == body.workspace_id,
            UserActionRequestRow.conversation_id == body.conversation_id,
            UserActionRequestRow.requested_by_user_id == auth.user_id,
        )
        .with_for_update()
    )
    if action is None:
        raise HTTPException(404, "Professional Work confirmation not found")
    target = dict(action.target or {})
    payload = dict(action.request_payload or {})
    if (
        target.get("object_type") != "professional_work_proposal"
        or target.get("object_id") != action.id
        or target.get("capability") != "confirm_professional_work"
        or int(target.get("proposal_version") or -1) != body.proposal_version
        or int(payload.get("proposal_version") or -1) != body.proposal_version
    ):
        raise HTTPException(409, "Professional Work confirmation does not match the proposal")

    if action.status == "resolved":
        if action.selected_option_id != body.decision:
            raise HTTPException(409, "Professional Work confirmation was already resolved")
        if body.decision == "cancel":
            return {
                "status": "cancelled",
                "user_action_request_id": action.id,
                "professional_work": None,
            }
        if not action.authority_work_id:
            raise HTTPException(409, "Confirmed Professional Work is unavailable")
        work = await _load_authority_work(
            session,
            work_id=action.authority_work_id,
            auth=auth,
            min_role="viewer",
        )
        return {
            "status": "confirmed",
            "user_action_request_id": action.id,
            "professional_work": await _serialize_authority_work(session, row=work),
        }
    if action.status != "pending":
        raise HTTPException(409, "Professional Work confirmation is no longer pending")

    if body.decision == "cancel":
        action.status = "resolved"
        action.selected_option_id = "cancel"
        action.resolved_by_user_id = auth.user_id
        action.resolved_at = datetime.now(UTC)
        await session.commit()
        return {
            "status": "cancelled",
            "user_action_request_id": action.id,
            "professional_work": None,
        }

    try:
        proposal = AuthorityProfessionalWorkCreate.model_validate(
            payload.get("proposal") or {},
        )
    except ValueError as exc:
        raise HTTPException(409, "Professional Work proposal is no longer valid") from exc
    if proposal.workspace_id != body.workspace_id:
        raise HTTPException(409, "Professional Work proposal belongs to another workspace")

    try:
        work = await create_work(
            session,
            tenant_id=auth.tenant_id,
            workspace_id=body.workspace_id,
            user_id=auth.user_id,
            assignment_type=proposal.assignment_type,
            title=proposal.title,
            purpose=proposal.purpose,
            instructions=proposal.instructions,
            subjects=[item.model_dump() for item in proposal.subjects],
            evidence=[item.model_dump() for item in proposal.evidence],
            external_references=[item.model_dump() for item in proposal.external_references],
            expected_outputs=proposal.expected_outputs,
            responsibility_manifest=proposal.responsibility_manifest,
            scope=proposal.scope,
            exclusions=proposal.exclusions,
            deal_context_id=proposal.deal_context_id,
            source_cutoff_at=proposal.source_cutoff_at,
            due_at=proposal.due_at,
            owner_user_id=proposal.owner_user_id,
            reviewer_user_id=proposal.reviewer_user_id,
            attention_reason=proposal.attention_reason,
            next_action=proposal.next_action,
            caller_role=auth.role,
        )
    except WorkAuthorityNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except WorkEvidenceAccessError as exc:
        raise HTTPException(403, str(exc)) from exc
    except (ProfessionalWorkConflictError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc

    action.status = "resolved"
    action.selected_option_id = "confirm"
    action.authority_work_id = work.id
    action.resolved_by_user_id = auth.user_id
    action.resolved_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(work)
    return {
        "status": "confirmed",
        "user_action_request_id": action.id,
        "professional_work": await _serialize_authority_work(session, row=work),
    }


@internal_router.get(
    "/professional-work/{professional_work_id}",
    response_model=AuthorityProfessionalWorkEnvelope,
)
async def get_authoritative_professional_work(
    professional_work_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="viewer",
    )
    return {"professional_work": await _serialize_authority_work(session, row=row)}


@internal_router.patch(
    "/professional-work/{professional_work_id}",
    response_model=AuthorityProfessionalWorkEnvelope,
)
async def patch_authoritative_professional_work(
    professional_work_id: str,
    body: AuthorityProfessionalWorkPatch = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="editor",
    )
    changes = body.model_dump(
        exclude={"expected_version", "change_summary"},
        exclude_unset=True,
    )
    try:
        await update_work(
            session,
            work=row,
            user_id=auth.user_id,
            expected_version=body.expected_version,
            change_summary=body.change_summary,
            changes=changes,
        )
    except WorkAuthorityConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    await session.refresh(row)
    return {"professional_work": await _serialize_authority_work(session, row=row)}


@internal_router.post(
    "/professional-work/{professional_work_id}/submit",
    response_model=AuthorityProfessionalWorkEnvelope,
)
async def submit_authoritative_professional_work(
    professional_work_id: str,
    body: AuthorityWorkSubmit = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="editor",
    )
    try:
        await submit_work(
            session,
            work=row,
            user_id=auth.user_id,
            expected_version=body.expected_version,
            note=body.note,
        )
    except WorkAuthorityConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    await session.refresh(row)
    return {"professional_work": await _serialize_authority_work(session, row=row)}


@internal_router.post(
    "/professional-work/{professional_work_id}/acceptances",
    status_code=201,
    response_model=AuthorityWorkAcceptanceEnvelope,
)
async def decide_authoritative_professional_work(
    professional_work_id: str,
    body: AuthorityWorkAcceptanceCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="editor",
    )
    if (
        row.reviewer_user_id
        and row.reviewer_user_id != auth.user_id
        and auth.role not in {"admin", "owner", "super_admin"}
    ):
        raise HTTPException(403, "Only the assigned reviewer may decide this Work")
    try:
        acceptance = await decide_work_acceptance(
            session,
            work=row,
            user_id=auth.user_id,
            expected_version=body.expected_version,
            decision=body.decision,
            note=body.note,
            unresolved_material_matters=body.unresolved_material_matters,
            reviewer_role=body.reviewer_role,
            authority_source=body.authority_source,
        )
    except WorkAuthorityConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    await session.refresh(row)
    await session.refresh(acceptance)
    return {
        "professional_work": await _serialize_authority_work(session, row=row),
        "acceptance": serialize_acceptance(acceptance),
    }


@internal_router.get(
    "/professional-work/{professional_work_id}/acceptances",
    response_model=list[AuthorityWorkAcceptanceResponse],
)
async def list_authoritative_professional_work_acceptances(
    professional_work_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> list[dict[str, Any]]:
    row = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="viewer",
    )
    return [serialize_acceptance(item) for item in await list_acceptances(session, work=row)]


@internal_router.get(
    "/professional-work/{professional_work_id}/revisions",
    response_model=list[ProfessionalWorkRevisionResponse],
)
async def list_authoritative_professional_work_revisions(
    professional_work_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> list[dict[str, Any]]:
    row = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="viewer",
    )
    revisions = list(
        (
            await session.scalars(
                select(ProfessionalWorkRevisionRow)
                .where(ProfessionalWorkRevisionRow.professional_work_id == row.id)
                .order_by(ProfessionalWorkRevisionRow.version.desc())
            )
        ).all()
    )
    return [_serialize_professional_work_revision(item) for item in revisions]


@internal_router.post(
    "/professional-work/{professional_work_id}/corrections",
    status_code=201,
    response_model=AuthorityProfessionalWorkEnvelope,
)
async def begin_authoritative_professional_work_correction(
    professional_work_id: str,
    body: AuthorityWorkCorrectionCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="editor",
    )
    try:
        await begin_correction(
            session,
            work=row,
            user_id=auth.user_id,
            expected_version=body.expected_version,
            reason=body.reason,
        )
    except WorkAuthorityConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    await session.refresh(row)
    return {"professional_work": await _serialize_authority_work(session, row=row)}


@internal_router.post(
    "/professional-work/{professional_work_id}/evidence",
    status_code=201,
    response_model=AuthorityProfessionalWorkEnvelope,
)
async def admit_authoritative_professional_work_evidence(
    professional_work_id: str,
    body: AuthorityWorkEvidenceAdmit = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="editor",
    )
    try:
        await admit_evidence(
            session,
            work=row,
            user_id=auth.user_id,
            caller_role=auth.role,
            vault_file_id=body.vault_file_id,
            role=body.role,
            reason=body.reason,
            declared_document_kind=body.declared_document_kind,
            as_of_date=body.as_of_date,
            effective_date=body.effective_date,
        )
    except WorkAuthorityNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except WorkEvidenceAccessError as exc:
        raise HTTPException(403, str(exc)) from exc
    except WorkAuthorityConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    await session.refresh(row)
    return {"professional_work": await _serialize_authority_work(session, row=row)}


@internal_router.post(
    "/professional-work/{professional_work_id}/evidence/{evidence_link_id}/interpretations",
    status_code=202,
    response_model=AuthorityWorkInterpretationResponse,
)
async def interpret_authoritative_professional_work_evidence(
    professional_work_id: str,
    evidence_link_id: str,
    body: AuthorityWorkInterpretationCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    work = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="editor",
    )
    evidence = await session.get(ProfessionalWorkEvidenceRow, evidence_link_id)
    if evidence is None or evidence.professional_work_id != work.id:
        raise HTTPException(404, "Professional Work evidence not found")
    try:
        run = await enqueue_work_evidence_interpretation(
            session,
            work=work,
            evidence=evidence,
            declared_document_kind=body.declared_document_kind,
            force=body.force,
        )
    except (ValueError, WorkAuthorityConflictError) as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    await session.refresh(run)
    payload = _serialize_work_interpretation(run)
    schedule_work_evidence_interpretation(run.id)
    return payload


@internal_router.get(
    "/professional-work/{professional_work_id}/interpretations",
    response_model=list[AuthorityWorkInterpretationResponse],
)
async def list_authoritative_professional_work_interpretations(
    professional_work_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> list[dict[str, Any]]:
    work = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="viewer",
    )
    rows = list(
        (
            await session.scalars(
                select(ProfessionalWorkDocumentInterpretationRunRow)
                .where(
                    ProfessionalWorkDocumentInterpretationRunRow.professional_work_id == work.id,
                )
                .order_by(ProfessionalWorkDocumentInterpretationRunRow.created_at)
            )
        ).all()
    )
    return [_serialize_work_interpretation(row) for row in rows]


@internal_router.get(
    "/professional-work/{professional_work_id}/candidate-facts",
    response_model=list[AuthorityWorkCandidateFactResponse],
)
async def list_authoritative_professional_work_candidate_facts(
    professional_work_id: str,
    admission_status: str | None = Query(None, max_length=24),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> list[dict[str, Any]]:
    work = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="viewer",
    )
    statement = select(ProfessionalWorkCandidateFactRow).where(
        ProfessionalWorkCandidateFactRow.professional_work_id == work.id,
    )
    if admission_status:
        statement = statement.where(
            ProfessionalWorkCandidateFactRow.admission_status == admission_status,
        )
    rows = list((await session.scalars(statement.order_by(ProfessionalWorkCandidateFactRow.created_at))).all())
    return [_serialize_work_candidate(row) for row in rows]


@internal_router.post(
    "/professional-work/{professional_work_id}/candidate-facts/{candidate_fact_id}/decision",
    response_model=AuthorityWorkCandidateFactResponse,
)
async def decide_authoritative_professional_work_candidate_fact(
    professional_work_id: str,
    candidate_fact_id: str,
    body: AuthorityWorkCandidateDecision = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    work = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="editor",
    )
    candidate = await session.get(ProfessionalWorkCandidateFactRow, candidate_fact_id)
    if candidate is None or candidate.professional_work_id != work.id:
        raise HTTPException(404, "Professional Work candidate not found")
    try:
        await review_work_candidate(
            session,
            work=work,
            candidate=candidate,
            decision=body.decision,
            user_id=auth.user_id,
        )
    except WorkAuthorityConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    await session.refresh(candidate)
    return _serialize_work_candidate(candidate)


@internal_router.get(
    "/professional-work/{professional_work_id}/facts",
)
async def list_authoritative_professional_work_facts(
    professional_work_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    work = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="viewer",
    )
    return {"items": await list_work_facts(session, work=work)}


@internal_router.get(
    "/professional-work/{professional_work_id}/document-relationships",
    response_model=list[AuthorityWorkDocumentRelationshipResponse],
)
async def list_authoritative_professional_work_document_relationships(
    professional_work_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> list[dict[str, Any]]:
    work = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="viewer",
    )
    rows = list(
        (
            await session.scalars(
                select(ProfessionalWorkDocumentRelationshipRow)
                .where(
                    ProfessionalWorkDocumentRelationshipRow.professional_work_id == work.id,
                )
                .order_by(ProfessionalWorkDocumentRelationshipRow.created_at)
            )
        ).all()
    )
    return [_serialize_work_document_relationship(row) for row in rows]


@internal_router.post(
    "/professional-work/{professional_work_id}/document-relationships/{relationship_id}/decision",
    response_model=AuthorityWorkDocumentRelationshipResponse,
)
async def decide_authoritative_professional_work_document_relationship(
    professional_work_id: str,
    relationship_id: str,
    body: AuthorityWorkDocumentRelationshipDecision = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    work = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="editor",
    )
    relationship = await session.get(
        ProfessionalWorkDocumentRelationshipRow,
        relationship_id,
    )
    if relationship is None or relationship.professional_work_id != work.id:
        raise HTTPException(404, "Professional Work document relationship not found")
    try:
        await decide_work_document_relationship(
            session,
            work=work,
            relationship=relationship,
            decision=body.decision,
            user_id=auth.user_id,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    await session.refresh(relationship)
    return _serialize_work_document_relationship(relationship)


@internal_router.get(
    "/professional-work/{professional_work_id}/exceptions",
    response_model=list[AuthorityWorkExceptionResponse],
)
async def list_authoritative_professional_work_exceptions(
    professional_work_id: str,
    status: Literal["open", "resolved", "accepted"] | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> list[dict[str, Any]]:
    row = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="viewer",
    )
    return [serialize_work_exception(item) for item in await list_work_exceptions(session, work=row, status=status)]


@internal_router.post(
    "/professional-work/{professional_work_id}/exceptions/{exception_id}/decision",
    response_model=AuthorityWorkExceptionResponse,
)
async def decide_authoritative_professional_work_exception(
    professional_work_id: str,
    exception_id: str,
    body: AuthorityWorkExceptionDecision = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="editor",
    )
    exception = await session.get(ProfessionalWorkExceptionRow, exception_id)
    if exception is None or exception.tenant_id != auth.tenant_id or exception.professional_work_id != row.id:
        raise HTTPException(404, "Professional Work exception not found")
    if (
        exception.assigned_user_id
        and exception.assigned_user_id != auth.user_id
        and auth.role not in {"admin", "owner", "super_admin"}
    ):
        raise HTTPException(403, "This exception is assigned to another professional")
    try:
        await resolve_work_exception(
            session,
            work=row,
            exception=exception,
            user_id=auth.user_id,
            decision=body.decision,
            resolution=body.resolution,
        )
    except WorkAuthorityConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    await session.refresh(exception)
    return serialize_work_exception(exception)


@internal_router.post(
    "/professional-work/{professional_work_id}/outputs",
    status_code=201,
    response_model=AuthorityWorkOutputResponse,
)
async def create_authoritative_professional_work_output(
    professional_work_id: str,
    body: AuthorityWorkOutputCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="editor",
    )
    artifact = await session.get(ArtifactRow, body.artifact_id)
    if artifact is None or artifact.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Professional output artifact not found")
    try:
        output = await create_work_output(
            session,
            work=row,
            artifact=artifact,
            user_id=auth.user_id,
            produced_by=body.produced_by,
            production_metadata=body.production_metadata,
            submit_for_review=body.submit_for_review,
        )
    except WorkAuthorityNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except WorkAuthorityConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    await session.refresh(output)
    return serialize_work_output(output)


@internal_router.get(
    "/professional-work/{professional_work_id}/outputs",
    response_model=list[AuthorityWorkOutputResponse],
)
async def list_authoritative_professional_work_outputs(
    professional_work_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> list[dict[str, Any]]:
    row = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="viewer",
    )
    return [serialize_work_output(item) for item in await list_work_outputs(session, work=row)]


@internal_router.post(
    "/professional-work/{professional_work_id}/outputs/{output_id}/submit",
    response_model=AuthorityWorkOutputResponse,
)
async def submit_authoritative_professional_work_output(
    professional_work_id: str,
    output_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="editor",
    )
    output = await session.get(ProfessionalWorkOutputRow, output_id)
    if output is None or output.professional_work_id != row.id:
        raise HTTPException(404, "Professional Work output not found")
    try:
        await submit_work_output(
            session,
            work=row,
            output=output,
            user_id=auth.user_id,
        )
    except WorkAuthorityConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    await session.refresh(output)
    return serialize_work_output(output)


@internal_router.post(
    "/professional-work/{professional_work_id}/outputs/{output_id}/acceptances",
    status_code=201,
    response_model=AuthorityWorkOutputDecisionEnvelope,
)
async def decide_authoritative_professional_work_output(
    professional_work_id: str,
    output_id: str,
    body: AuthorityWorkOutputAcceptanceCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="editor",
    )
    output = await session.get(ProfessionalWorkOutputRow, output_id)
    if output is None or output.professional_work_id != row.id:
        raise HTTPException(404, "Professional Work output not found")
    if (
        row.reviewer_user_id
        and row.reviewer_user_id != auth.user_id
        and auth.role not in {"admin", "owner", "super_admin"}
    ):
        raise HTTPException(403, "Only the assigned reviewer may decide this output")
    try:
        acceptance = await decide_work_output(
            session,
            work=row,
            output=output,
            user_id=auth.user_id,
            decision=body.decision,
            note=body.note,
            reviewer_role=body.reviewer_role,
            authority_source=body.authority_source,
        )
    except WorkAuthorityConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    await session.refresh(output)
    await session.refresh(acceptance)
    return {
        "output": serialize_work_output(output),
        "acceptance": serialize_work_output_acceptance(acceptance),
    }


@internal_router.post(
    "/professional-work/{professional_work_id}/economics-events",
    status_code=201,
    response_model=AuthorityWorkEconomicsEventResponse,
)
async def create_authoritative_professional_work_economics_event(
    professional_work_id: str,
    body: AuthorityWorkEconomicsEventCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="editor",
    )
    try:
        event = await record_economics_event(
            session,
            work=row,
            user_id=auth.user_id,
            event_type=body.event_type,
            quantity=body.quantity,
            unit=body.unit,
            amount=body.amount,
            currency=body.currency,
            metadata=body.metadata,
            occurred_at=body.occurred_at,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    await session.refresh(event)
    return serialize_economics_event(event)


@internal_router.get(
    "/professional-work/{professional_work_id}/economics",
    response_model=AuthorityWorkEconomicsResponse,
)
async def get_authoritative_professional_work_economics(
    professional_work_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_authority_work(
        session,
        work_id=professional_work_id,
        auth=auth,
        min_role="viewer",
    )
    events = await list_economics_events(session, work=row)
    return {
        "professional_work_id": row.id,
        "assignment_type": row.assignment_type,
        "events": [serialize_economics_event(item) for item in events],
    }


@internal_router.get(
    "/deals/{deal_id}/properties",
    response_model=DealPropertyLinkListResponse,
)
async def get_deal_properties(
    deal_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    return await _serialize_deal_properties(session, deal=deal)


@internal_router.post(
    "/deals/{deal_id}/properties",
    status_code=201,
    response_model=DealPropertyLinkEnvelope,
)
async def add_deal_property(
    deal_id: str,
    body: DealPropertyLinkCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    prop = await session.get(PropertyRow, body.property_id)
    if prop is None or prop.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Property not found")
    try:
        row = await link_property_to_deal(
            session,
            deal=deal,
            property_row=prop,
            user_id=auth.user_id,
            role=body.role,
            is_primary=body.is_primary,
            position=body.position,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    await session.refresh(row)
    return {"property_link": _serialize_property_link(row, prop)}


@internal_router.patch(
    "/deals/{deal_id}/properties/{property_id}",
    response_model=DealPropertyLinkEnvelope,
)
async def update_deal_property(
    deal_id: str,
    property_id: str,
    body: DealPropertyLinkPatch = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    row = await _load_property_link(deal, property_id, auth, session)
    prop = await session.get(PropertyRow, row.property_id)
    if body.is_primary:
        row = await link_property_to_deal(
            session,
            deal=deal,
            property_row=prop,
            user_id=auth.user_id,
            role="primary",
            is_primary=True,
            position=body.position,
        )
    else:
        if row.is_primary and body.role not in {None, "primary"}:
            raise HTTPException(409, "Choose another primary Property before changing this role")
        if body.role is not None:
            row.role = body.role
        if body.position is not None:
            row.position = body.position
    await session.commit()
    await session.refresh(row)
    return {"property_link": _serialize_property_link(row, prop)}


@internal_router.delete(
    "/deals/{deal_id}/properties/{property_id}",
    status_code=204,
)
async def remove_deal_property(
    deal_id: str,
    property_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> Response:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    row = await _load_property_link(deal, property_id, auth, session)
    try:
        await unlink_property_from_deal(session, deal=deal, link=row)
    except ProfessionalWorkConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    return Response(status_code=204)


async def _load_authority_work(
    session,
    *,
    work_id: str,
    auth: AuthContext,
    min_role: str,
) -> ProfessionalWorkRow:
    row = await session.get(ProfessionalWorkRow, work_id)
    if row is None or row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Professional Work not found")
    await require_workspace_member(
        row.workspace_id,
        auth,
        session,
        min_role=min_role,
    )
    try:
        await assert_subject_entitlement(
            session,
            work=row,
            user_id=auth.user_id,
        )
        await assert_evidence_entitlement(
            session,
            work=row,
            user_id=auth.user_id,
            caller_role=auth.role,
        )
    except WorkEvidenceAccessError as exc:
        raise HTTPException(403, str(exc)) from exc
    return row


async def _serialize_authority_work(
    session,
    *,
    row: ProfessionalWorkRow,
) -> dict[str, Any]:
    subjects = await list_subjects(session, work=row)
    evidence = await list_evidence(session, work=row)
    external_references = list(
        (
            await session.scalars(
                select(ProfessionalWorkExternalReferenceRow)
                .where(ProfessionalWorkExternalReferenceRow.professional_work_id == row.id)
                .order_by(ProfessionalWorkExternalReferenceRow.created_at)
            )
        ).all()
    )
    components = list(
        (
            await session.scalars(
                select(ProfessionalWorkComponentRow)
                .where(ProfessionalWorkComponentRow.professional_work_id == row.id)
                .order_by(ProfessionalWorkComponentRow.created_at)
            )
        ).all()
    )
    exceptions = await list_work_exceptions(session, work=row)
    outputs = await list_work_outputs(session, work=row)
    submission_readiness = await work_submission_readiness(session, work=row)
    return {
        "professional_work_id": row.id,
        "workspace_id": row.workspace_id,
        "deal_context_id": row.deal_context_id,
        "assignment_type": row.assignment_type,
        "title": row.title,
        "purpose": row.purpose,
        "instructions": row.instructions,
        "status": row.status,
        "scope": row.scope or {},
        "exclusions": row.exclusions or [],
        "expected_outputs": row.expected_outputs or [],
        "responsibility_manifest": row.responsibility_manifest or {},
        "source_cutoff_at": row.source_cutoff_at,
        "due_at": row.due_at,
        "owner_user_id": row.owner_user_id,
        "reviewer_user_id": row.reviewer_user_id,
        "attention_reason": row.attention_reason,
        "next_action": row.next_action,
        "version": row.version,
        "subjects": [serialize_authority_subject(item) for item in subjects],
        "evidence": [serialize_evidence(item) for item in evidence],
        "external_references": [
            {
                "external_reference_id": item.id,
                "source_system": item.source_system,
                "object_type": item.object_type,
                "external_id": item.external_id,
                "source_url": item.source_url,
            }
            for item in external_references
        ],
        "components": [
            {
                "component_link_id": item.id,
                "component_type": item.component_type,
                "component_id": (
                    item.work_document_interpretation_run_id
                    or item.document_interpretation_run_id
                    or item.tabular_id
                    or item.analysis_run_id
                    or item.valuation_run_id
                    or item.diligence_issue_id
                    or item.deliverable_id
                    or item.work_output_id
                ),
                "role": item.role,
                "created_at": item.created_at,
            }
            for item in components
        ],
        "exceptions": [serialize_work_exception(item) for item in exceptions],
        "outputs": [serialize_work_output(item) for item in outputs],
        "submission_readiness": submission_readiness,
        "created_by_user_id": row.created_by_user_id,
        "started_at": row.started_at,
        "submitted_at": row.submitted_at,
        "accepted_at": row.accepted_at,
        "cancelled_at": row.cancelled_at,
        "archived_at": row.archived_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _serialize_work_interpretation(
    row: ProfessionalWorkDocumentInterpretationRunRow,
) -> dict[str, Any]:
    return {
        "interpretation_run_id": row.id,
        "professional_work_id": row.professional_work_id,
        "work_evidence_id": row.work_evidence_id,
        "status": row.status,
        "attempts": row.attempts,
        "outcome": row.outcome,
        "declared_document_kind": row.declared_document_kind,
        "predicted_document_kind": row.predicted_document_kind,
        "classification_requires_confirmation": (row.classification_requires_confirmation),
        "evidence_contract_kind": row.evidence_contract_kind,
        "evidence_contract_version": row.evidence_contract_version,
        "metrics": row.metrics or {},
        "error": row.error,
        "created_at": row.created_at,
        "completed_at": row.completed_at,
    }


def _serialize_work_candidate(
    row: ProfessionalWorkCandidateFactRow,
) -> dict[str, Any]:
    return {
        "candidate_fact_id": row.id,
        "interpretation_run_id": row.interpretation_run_id,
        "work_evidence_id": row.work_evidence_id,
        "canonical_key": row.canonical_key,
        "scope_type": row.scope_type,
        "scope_id": row.scope_id,
        "value": row.value,
        "display_value": row.display_value,
        "data_type": row.data_type,
        "unit": row.unit,
        "currency": row.currency,
        "effective_date": row.effective_date,
        "validation_status": row.validation_status,
        "validation_findings": row.validation_findings or [],
        "admission_status": row.admission_status,
        "admitted_fact_id": row.admitted_fact_id,
        "reviewed_by_user_id": row.reviewed_by_user_id,
        "reviewed_at": row.reviewed_at,
    }


def _serialize_work_document_relationship(
    row: ProfessionalWorkDocumentRelationshipRow,
) -> dict[str, Any]:
    return {
        "relationship_id": row.id,
        "professional_work_id": row.professional_work_id,
        "from_work_evidence_id": row.from_work_evidence_id,
        "to_work_evidence_id": row.to_work_evidence_id,
        "relationship_type": row.relationship_type,
        "status": row.status,
        "effective_date": row.effective_date,
        "confidence": row.confidence,
        "evidence": row.evidence or [],
        "rationale": row.rationale,
        "confirmed_by_user_id": row.confirmed_by_user_id,
        "confirmed_at": row.confirmed_at,
    }


def _serialize_professional_work_revision(row) -> dict[str, Any]:
    return {
        "revision_id": row.id,
        "version": row.version,
        "snapshot": row.snapshot or {},
        "change_summary": row.change_summary,
        "changed_by_user_id": row.changed_by_user_id,
        "created_at": row.created_at,
    }


def _serialize_lease(row: LeaseRow) -> dict[str, Any]:
    return {
        "lease_id": row.id,
        "workspace_id": row.workspace_id,
        "property_id": row.property_id,
        "lease_code": row.lease_code,
        "tenant_name": row.tenant_name,
        "premises": row.premises,
        "status": row.status,
        "metadata": row.metadata_ or {},
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


async def _load_deal(deal_id, auth, session, *, min_role="viewer") -> DealRow:
    return await require_deal_access(
        deal_id=deal_id,
        auth=auth,
        session=session,
        min_role=min_role,
    )


async def _load_work(work_id, deal, auth, session) -> ProfessionalWorkRow:
    row = await resolve_deal_work_projection(
        session,
        deal=deal,
        professional_work_id=work_id,
    )
    if row is None:
        raise HTTPException(404, "Professional work not found")
    return row


async def _load_property_link(deal, property_id, auth, session) -> DealPropertyLinkRow:
    row = await session.scalar(
        select(DealPropertyLinkRow).where(
            DealPropertyLinkRow.tenant_id == auth.tenant_id,
            DealPropertyLinkRow.deal_id == deal.id,
            DealPropertyLinkRow.property_id == property_id,
        )
    )
    if row is None:
        raise HTTPException(404, "Deal Property link not found")
    return row


async def _require_workspace_user(user_id, deal, auth, session) -> None:
    user = await session.get(UserRow, user_id)
    workspace = await session.get(WorkspaceRow, deal.workspace_id)
    membership = await session.scalar(
        select(WorkspaceMemberRow.id).where(
            WorkspaceMemberRow.tenant_id == auth.tenant_id,
            WorkspaceMemberRow.workspace_id == deal.workspace_id,
            WorkspaceMemberRow.user_id == user_id,
        )
    )
    if (
        user is None
        or user.tenant_id != auth.tenant_id
        or user.status != "active"
        or workspace is None
        or (workspace.owner_id != user_id and membership is None)
    ):
        raise HTTPException(400, "User must be an active member of the Deal workspace")


async def _can_edit(deal, auth, session) -> bool:
    try:
        await require_workspace_member(deal.workspace_id, auth, session, min_role="editor")
    except HTTPException:
        return False
    return True


async def _serialize_deal_properties(session, *, deal) -> dict[str, Any]:
    rows = await list_deal_property_links(session, deal=deal)
    if not rows and deal.property_id:
        prop = await session.get(PropertyRow, deal.property_id)
        if prop is not None:
            rows = [
                DealPropertyLinkRow(
                    id=f"legacy:{deal.id}:{prop.id}",
                    tenant_id=deal.tenant_id,
                    workspace_id=deal.workspace_id,
                    deal_id=deal.id,
                    property_id=prop.id,
                    role="primary",
                    is_primary=True,
                    position=0,
                    created_by_user_id=deal.created_by_user_id or "",
                    created_at=deal.created_at,
                    updated_at=deal.updated_at,
                )
            ]
    properties = (
        {
            prop.id: prop
            for prop in list(
                (
                    await session.scalars(
                        select(PropertyRow).where(PropertyRow.id.in_([row.property_id for row in rows]))
                    )
                ).all()
            )
        }
        if rows
        else {}
    )
    serialized = [
        _serialize_property_link(row, properties[row.property_id]) for row in rows if row.property_id in properties
    ]
    count = len(serialized)
    return {
        "count": count,
        "subject_scope": "no_property" if count == 0 else "single_property" if count == 1 else "multi_property",
        "primary_property_id": deal.property_id,
        "properties": serialized,
    }


def _serialize_property_link(row, prop) -> dict[str, Any]:
    return {
        "link_id": row.id,
        "deal_id": row.deal_id,
        "property_id": row.property_id,
        "property_name": prop.name,
        "asset_class": prop.asset_class,
        "role": row.role,
        "is_primary": row.is_primary,
        "position": row.position,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


async def _serialize_work_summary(
    session,
    row,
    *,
    can_edit,
    actor_user_id: str,
) -> dict[str, Any]:
    authority = await session.get(ProfessionalWorkRow, row.authority_work_id)
    if authority is None:
        raise RuntimeError("Deal Work projection has no authoritative Work")
    view = authority
    authority_subjects = await list_subjects(session, work=authority)
    subject_type = _authority_subject_type(authority_subjects)
    components = list(
        (
            await session.scalars(
                select(ProfessionalWorkComponentRow)
                .where(ProfessionalWorkComponentRow.professional_work_id == authority.id)
                .order_by(ProfessionalWorkComponentRow.created_at)
            )
        ).all()
    )
    counts: dict[str, int] = {}
    for component in components:
        counts[component.component_type] = counts.get(component.component_type, 0) + 1
    terminal_states = {"accepted", "cancelled"}
    mutable = can_edit and view.status not in terminal_states
    action_required_by_user_id = None
    if view.status == "in_review":
        action_required_by_user_id = view.reviewer_user_id or view.owner_user_id
    elif view.status in {"scoped", "in_progress", "returned"}:
        action_required_by_user_id = view.owner_user_id
    return {
        # Canonical Work is the customer-facing identity. The Deal row is a
        # subordinate compatibility projection for transaction-scoped routes.
        "professional_work_id": authority.id,
        "deal_id": row.deal_id,
        "workspace_id": row.workspace_id,
        "assignment_type": view.assignment_type,
        "subject_type": subject_type,
        "title": view.title,
        "purpose": view.purpose,
        "natural_surface": natural_surface(view.assignment_type),
        "status": view.status,
        "expected_outputs": view.expected_outputs or [],
        "owner_user_id": view.owner_user_id,
        "reviewer_user_id": view.reviewer_user_id,
        "action_required_by_user_id": action_required_by_user_id,
        "needs_attention": bool(view.attention_reason),
        "attention_reason": view.attention_reason,
        "next_action": view.next_action,
        "due_at": view.due_at,
        "version": view.version,
        "component_counts": counts,
        "created_by_user_id": view.created_by_user_id,
        "created_at": view.created_at,
        "updated_at": view.updated_at,
        "capabilities": {
            "can_edit": mutable and view.status != "in_review",
            "can_attach_components": mutable and view.status != "in_review",
            "can_complete": False,
            "can_cancel": mutable,
            "can_submit_for_review": mutable and view.status in {"in_progress", "returned"},
            "can_review": (
                mutable
                and view.status == "in_review"
                and (view.reviewer_user_id is None or view.reviewer_user_id == actor_user_id)
            ),
        },
    }


async def _serialize_work_detail(
    session,
    row,
    *,
    can_edit,
    actor_user_id: str,
) -> dict[str, Any]:
    summary = await _serialize_work_summary(
        session,
        row,
        can_edit=can_edit,
        actor_user_id=actor_user_id,
    )
    authority = await session.get(ProfessionalWorkRow, row.authority_work_id)
    if authority is None:
        raise RuntimeError("Deal Work projection has no authoritative Work")
    view = authority
    subjects = await list_subjects(session, work=authority)
    components = list(
        (
            await session.scalars(
                select(ProfessionalWorkComponentRow)
                .where(ProfessionalWorkComponentRow.professional_work_id == authority.id)
                .order_by(ProfessionalWorkComponentRow.created_at)
            )
        ).all()
    )
    serialized_subjects = [serialize_authority_subject(subject) for subject in subjects]
    return {
        **summary,
        "instructions": view.instructions,
        "scope": view.scope or {},
        "exclusions": view.exclusions or [],
        "source_cutoff_at": view.source_cutoff_at,
        "started_at": view.started_at,
        "completed_at": view.accepted_at,
        "subjects": serialized_subjects,
        "components": [_serialize_authority_component(component) for component in components],
    }


def _serialize_authority_component(row: ProfessionalWorkComponentRow) -> dict[str, Any]:
    return {
        "component_id": (
            row.work_document_interpretation_run_id
            or row.document_interpretation_run_id
            or row.tabular_id
            or row.analysis_run_id
            or row.valuation_run_id
            or row.diligence_issue_id
            or row.deliverable_id
            or row.work_output_id
        ),
        "component_type": row.component_type,
        "role": row.role,
        "created_at": row.created_at,
    }


def _authority_subject_type(subjects: list[ProfessionalWorkSubjectRow]) -> str:
    kinds = {row.subject_type for row in subjects}
    if kinds == {"property"}:
        return "property" if len(subjects) == 1 else "property_group"
    if kinds == {"document"}:
        return "document_set"
    if len(kinds) == 1:
        return next(iter(kinds))
    return "multi_subject"


__all__ = ["router"]
