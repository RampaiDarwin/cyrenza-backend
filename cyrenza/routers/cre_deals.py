"""CRE property, deal-workspace and deal-document endpoints."""
from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, or_, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.cre.deal_documents import (
    DealDocumentConflictError,
    DealDocumentTargetNotFoundError,
    clear_deal_document_extraction,
    link_vault_file_to_deal,
    schedule_deal_document_ingestion,
)
from cyrenza.cre.diligence import sync_material_variance_issues
from cyrenza.cre.native_review_tables import has_native_table_for_document
from cyrenza.cre.professional_work import (
    ProfessionalWorkConflictError,
    ProfessionalWorkNotFoundError,
    attach_component,
    link_property_to_deal,
    list_deal_property_links,
)
from cyrenza.cre.queries import (
    deal_brief_read_model,
    deal_code_exists,
    deal_list_signals,
    deal_transaction_summary,
    fetch_deal_documents,
    fetch_deal_list,
    fetch_properties,
    property_code_exists,
)
from cyrenza.cre.taxonomy import DEAL_ANALYSIS_TITLES, DEAL_DECISION_LABELS
from cyrenza.models import (
    DealDiligenceIssueRow,
    DealDocumentRow,
    DealProfessionalWorkRow,
    DealRow,
    DealVarianceRow,
    PropertyRow,
    UserRow,
    VaultFileRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)

router = APIRouter(tags=["cre-deals"])

AssetClass = Literal[
    "office",
    "retail",
    "industrial",
    "logistics",
    "multifamily",
    "hospitality",
    "self_storage",
    "data_center",
    "mixed_use",
    "land",
    "other",
]
PropertyStatus = Literal["active", "under_contract", "owned", "disposed", "archived"]
DealType = Literal[
    "acquisition",
    "refinance",
    "debt_placement",
    "development",
    "lease_transaction",
    "disposition",
    "workout",
    "asset_review",
]
DealStage = Literal[
    "intake",
    "screening",
    "underwriting",
    "due_diligence",
    "committee",
    "approved",
    "declined",
    "closing",
    "closed",
    "archived",
]
DealStatus = Literal["active", "on_hold", "completed", "archived"]
DocumentKind = Literal[
    "offering_memorandum",
    "rent_roll",
    "operating_statement",
    "operating_metrics",
    "unit_mix",
    "lease",
    "lease_amendment",
    "lease_proposal",
    "heads_of_terms",
    "tax_statement",
    "insurance",
    "appraisal",
    "environmental",
    "property_condition",
    "title",
    "survey",
    "zoning_report",
    "purchase_sale_agreement",
    "loan_agreement",
    "loan_statement",
    "lender_term_sheet",
    "borrower_financials",
    "default_notice",
    "covenant_compliance",
    "modification_proposal",
    "construction_budget",
    "development_programme",
    "draw_report",
    "leasing_report",
    "capital_plan",
    "sale_bids",
    "broker_correspondence",
    "other",
]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PropertyCreate(_StrictModel):
    workspace_id: str = Field(..., min_length=1, max_length=36)
    name: str = Field(..., min_length=1, max_length=255)
    asset_class: AssetClass
    property_code: str | None = Field(None, max_length=80)
    status: PropertyStatus = "active"
    address_line_1: str | None = Field(None, max_length=255)
    address_line_2: str | None = Field(None, max_length=255)
    city: str | None = Field(None, max_length=120)
    region: str | None = Field(None, max_length=120)
    postal_code: str | None = Field(None, max_length=32)
    country_code: str | None = Field(None, min_length=2, max_length=2)
    gross_leasable_area: Decimal | None = Field(None, ge=0)
    area_unit: Literal["sqm", "sqft"] | None = None
    currency: str = Field("ZAR", min_length=3, max_length=3)
    metadata: dict[str, Any] = Field(default_factory=dict)


class DealPropertyCreate(_StrictModel):
    """Property facts accepted as part of one authoritative Deal intake."""

    name: str = Field(..., min_length=1, max_length=255)
    asset_class: AssetClass
    property_code: str | None = Field(None, max_length=80)
    status: PropertyStatus = "active"
    address_line_1: str | None = Field(None, max_length=255)
    address_line_2: str | None = Field(None, max_length=255)
    city: str | None = Field(None, max_length=120)
    region: str | None = Field(None, max_length=120)
    postal_code: str | None = Field(None, max_length=32)
    country_code: str | None = Field(None, min_length=2, max_length=2)
    gross_leasable_area: Decimal | None = Field(None, ge=0)
    area_unit: Literal["sqm", "sqft"] | None = None
    currency: str | None = Field(None, min_length=3, max_length=3)
    metadata: dict[str, Any] = Field(default_factory=dict)


class DealCreate(_StrictModel):
    workspace_id: str = Field(..., min_length=1, max_length=36)
    name: str = Field(..., min_length=1, max_length=255)
    deal_type: DealType
    property_id: str | None = Field(None, max_length=36)
    property: DealPropertyCreate | None = None
    additional_property_ids: list[str] = Field(default_factory=list, max_length=499)
    deal_code: str | None = Field(None, max_length=80)
    stage: DealStage = "intake"
    status: DealStatus = "active"
    currency: str = Field("ZAR", min_length=3, max_length=3)
    target_price: Decimal | None = Field(None, ge=0)
    as_of_date: date | None = None
    target_close_date: date | None = None
    assigned_user_id: str | None = Field(None, max_length=36)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def property_source_is_unambiguous(self) -> DealCreate:
        if self.property_id and self.property:
            raise ValueError("Provide either property_id or property, not both")
        if self.additional_property_ids and not (self.property_id or self.property):
            raise ValueError(
                "A multi-property Deal requires property_id or property as its primary Property",
            )
        if len(set(self.additional_property_ids)) != len(self.additional_property_ids):
            raise ValueError("additional_property_ids must be unique")
        if self.property_id and self.property_id in self.additional_property_ids:
            raise ValueError("The primary Property cannot also be an additional Property")
        return self


class DealUpdate(_StrictModel):
    name: str | None = Field(None, min_length=1, max_length=255)
    stage: DealStage | None = None
    status: DealStatus | None = None
    target_price: Decimal | None = Field(None, ge=0)
    as_of_date: date | None = None
    target_close_date: date | None = None
    metadata: dict[str, Any] | None = None


class DealDocumentCreate(_StrictModel):
    vault_file_id: str = Field(..., min_length=1, max_length=36)
    document_kind: DocumentKind
    source_party: str | None = Field(None, max_length=160)
    as_of_date: date | None = None
    effective_date: date | None = None
    is_primary: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class DealDocumentUpdate(_StrictModel):
    document_kind: DocumentKind | None = None
    source_party: str | None = Field(None, max_length=160)
    as_of_date: date | None = None
    effective_date: date | None = None
    is_primary: bool | None = None
    review_status: Literal[
        "unreviewed", "approved", "corrected", "rejected",
    ] | None = None


class VarianceResolution(_StrictModel):
    status: Literal["resolved", "dismissed"]
    resolution: str = Field(..., min_length=1, max_length=4000)


class DiligenceIssueCreate(_StrictModel):
    professional_work_id: str | None = Field(None, max_length=36)
    title: str = Field(..., min_length=1, max_length=255)
    category: Literal[
        "lease", "title", "environmental", "physical", "financial",
        "tenant_credit", "zoning", "tax", "insurance", "legal",
        "data_reconciliation", "other",
    ]
    severity: Literal["critical", "high", "medium", "low"]
    description: str = Field(..., min_length=1, max_length=10000)
    impact: str | None = Field(None, max_length=10000)
    recommendation: str | None = Field(None, max_length=10000)
    evidence: list[dict[str, Any]] = Field(default_factory=list, max_length=100)
    owner_user_id: str | None = Field(None, max_length=36)
    due_date: date | None = None


class DiligenceIssueUpdate(_StrictModel):
    title: str | None = Field(None, min_length=1, max_length=255)
    severity: Literal["critical", "high", "medium", "low"] | None = None
    status: Literal[
        "open", "in_review", "resolved", "dismissed", "accepted_risk",
    ] | None = None
    description: str | None = Field(None, min_length=1, max_length=10000)
    impact: str | None = Field(None, max_length=10000)
    recommendation: str | None = Field(None, max_length=10000)
    evidence: list[dict[str, Any]] | None = Field(None, max_length=100)
    owner_user_id: str | None = Field(None, max_length=36)
    due_date: date | None = None
    resolution: str | None = Field(None, max_length=10000)


class PropertyAddressResponse(BaseModel):
    line_1: str | None = None
    line_2: str | None = None
    city: str | None = None
    region: str | None = None
    postal_code: str | None = None
    country_code: str | None = None


class PropertyResponse(BaseModel):
    property_id: str
    workspace_id: str
    property_code: str | None = None
    name: str
    asset_class: AssetClass
    status: PropertyStatus
    address: PropertyAddressResponse
    gross_leasable_area: Decimal | None = None
    area_unit: Literal["sqm", "sqft"] | None = None
    currency: str
    metadata: dict[str, Any]
    created_by_user_id: str | None = None
    created_at: datetime
    updated_at: datetime


class DealResponse(BaseModel):
    deal_id: str
    workspace_id: str
    property_id: str | None = None
    deal_code: str | None = None
    name: str
    deal_type: DealType
    stage: DealStage
    status: DealStatus
    currency: str
    target_price: Decimal | None = None
    as_of_date: date | None = None
    target_close_date: date | None = None
    assigned_user_id: str | None = None
    metadata: dict[str, Any]
    created_by_user_id: str | None = None
    created_at: datetime
    updated_at: datetime


class DealCapabilitiesResponse(BaseModel):
    workspace_role: Literal["viewer", "editor", "admin", "owner"]
    can_create_deal: bool
    can_edit_deal: bool
    can_manage_documents: bool
    can_review_tables: bool
    can_manage_diligence: bool
    can_run_underwriting: bool
    can_review_underwriting: bool
    can_run_analysis: bool
    can_review_analysis: bool
    can_prepare_decision: bool
    can_decide_checkpoint: bool | None
    can_finalize_decision: bool | None
    can_record_outcome: bool
    underwriting_engine: Literal[
        "acquisition", "refinance", "debt_placement", "development",
        "lease_transaction", "disposition", "workout", "asset_review",
    ] | None = None
    underwriting_unavailable_reason: str | None = None
    analysis_title: str | None = None
    decision_label: str | None = None


class TableReviewPositionResponse(BaseModel):
    total: int
    reviewed: int
    pending: int
    rejected: int


class LatestUnderwritingResponse(BaseModel):
    run_id: str
    status: str
    model_artifact_id: str | None = None
    completed_at: datetime | None = None


class LatestDecisionPackageResponse(BaseModel):
    package_id: str
    status: str
    recommendation: str
    memo_artifact_id: str | None = None


class FinalDecisionResponse(BaseModel):
    decision_id: str
    decision: Literal["approved", "declined", "conditional"]
    decided_at: datetime


class DealTransactionSummaryResponse(BaseModel):
    document_count: int
    documents_pending_extraction: int
    documents_pending_review: int
    table_review: dict[str, TableReviewPositionResponse]
    open_variance_count: int
    open_material_variance_count: int
    open_diligence_issue_count: int
    open_blocking_issue_count: int
    deal_data_ready: bool
    latest_underwriting: LatestUnderwritingResponse | None = None
    latest_decision_package: LatestDecisionPackageResponse | None = None
    final_decision: FinalDecisionResponse | None = None


class PropertyMutationResponse(BaseModel):
    property: PropertyResponse


class PropertyListResponse(BaseModel):
    count: int
    properties: list[PropertyResponse]


class DealMutationResponse(BaseModel):
    deal: DealResponse
    property: PropertyResponse | None = None
    properties: list[PropertyResponse] = Field(default_factory=list)
    capabilities: DealCapabilitiesResponse


class DealUpdateResponse(BaseModel):
    deal: DealResponse
    capabilities: DealCapabilitiesResponse


class DealListPropertyResponse(BaseModel):
    property_id: str
    name: str
    asset_class: AssetClass
    city: str | None = None
    region: str | None = None
    country_code: str | None = None


class DealListOwnerResponse(BaseModel):
    user_id: str
    name: str
    email: str


class DealListAttentionResponse(BaseModel):
    total: int
    material: int
    open_material_variances: int
    open_diligence_issues: int
    open_blocking_issues: int
    documents_needing_attention: int


class DealListItemResponse(DealResponse):
    property: DealListPropertyResponse | None = None
    owner: DealListOwnerResponse | None = None
    attention: DealListAttentionResponse
    critical_date: date | None = None
    critical_date_kind: Literal["target_close", "diligence_due"] | None = None
    latest_activity_at: datetime


class DealListResponse(BaseModel):
    count: int
    total: int
    offset: int
    limit: int
    has_more: bool
    deals: list[DealListItemResponse]
    capabilities: DealCapabilitiesResponse


class DealOperatingSnapshotResponse(BaseModel):
    occupancy: float | None = None
    reported_noi: Decimal | None = None
    rebuilt_noi: Decimal | None = None
    gross_leasable_area: Decimal | None = None
    area_unit: str | None = None


class DealEvidenceReadinessResponse(BaseModel):
    ready: bool
    document_count: int
    documents_pending_extraction: int
    documents_pending_review: int
    open_material_variance_count: int
    open_blocking_issue_count: int
    missing_evidence: list[str]


class DealNextActionResponse(BaseModel):
    code: str
    label: str
    surface: Literal[
        "deal_room", "work", "tabular", "analysis", "decision", "deliverable",
    ]
    target_id: str | None = None
    blocking: bool


class DealProfessionalWorkResponse(BaseModel):
    professional_work_id: str
    assignment_type: str
    subject_type: str
    title: str
    purpose: str
    natural_surface: Literal["tabular", "analysis", "diligence", "deliverable"]
    status: str
    owner_user_id: str | None = None
    due_at: datetime | None = None
    version: int
    component_links: dict[str, list[str]]
    updated_at: datetime


class DealDecisionGateResponse(BaseModel):
    decision_package_id: str
    decision_gate_type: str
    status: str
    recommendation: str
    authority_policy_version_id: str | None = None
    submitted_at: datetime | None = None
    finalized_at: datetime | None = None
    updated_at: datetime


class DealBriefResponse(BaseModel):
    headline_metrics: dict[str, Any]
    operating_snapshot: DealOperatingSnapshotResponse
    investment_case: str | None = None
    material_risks: list[Any]
    evidence_readiness: DealEvidenceReadinessResponse
    unresolved_assumptions: list[Any]
    current_recommendation: str | None = None
    approval_position: dict[str, Any]
    professional_work: list[DealProfessionalWorkResponse]
    decision_gates: list[DealDecisionGateResponse]
    next_actions: list[DealNextActionResponse]


class DealDetailResponse(BaseModel):
    deal: DealResponse
    property: PropertyResponse | None = None
    properties: list[PropertyResponse] = Field(default_factory=list)
    summary: DealTransactionSummaryResponse
    brief: DealBriefResponse
    capabilities: DealCapabilitiesResponse


class DealBriefEnvelope(BaseModel):
    deal: DealResponse
    property: PropertyResponse | None = None
    properties: list[PropertyResponse] = Field(default_factory=list)
    brief: DealBriefResponse
    capabilities: DealCapabilitiesResponse


class DealDocumentResponse(BaseModel):
    document_id: str
    deal_id: str
    vault_file_id: str
    filename: str
    file_format: str
    file_version: int
    document_kind: DocumentKind
    source_party: str | None = None
    as_of_date: date | None = None
    effective_date: date | None = None
    extraction_status: str
    review_status: str
    is_primary: bool
    metadata: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class DealDocumentEnvelope(BaseModel):
    document: DealDocumentResponse


class DealDocumentListResponse(BaseModel):
    count: int
    documents: list[DealDocumentResponse]


class DealVarianceSideResponse(BaseModel):
    label: str
    value: Any


class DealVarianceResponse(BaseModel):
    variance_id: str
    deal_id: str
    source_document_id: str | None = None
    category: str
    canonical_key: str | None = None
    left: DealVarianceSideResponse
    right: DealVarianceSideResponse
    difference_amount: Decimal | None = None
    difference_percent: Decimal | None = None
    financial_impact: Decimal | None = None
    currency: str | None = None
    materiality: str
    status: Literal["open", "resolved", "dismissed"]
    resolution: str | None = None
    resolved_by_user_id: str | None = None
    resolved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class DealVarianceEnvelope(BaseModel):
    variance: DealVarianceResponse


class DealVarianceListResponse(BaseModel):
    count: int
    total: int
    offset: int
    limit: int
    has_more: bool
    variances: list[DealVarianceResponse]


class DiligenceOwnerResponse(BaseModel):
    user_id: str
    name: str | None = None
    email: str


class DiligenceCapabilitiesResponse(BaseModel):
    can_edit: bool
    can_assign: bool
    can_resolve: bool
    can_dismiss: bool
    can_accept_risk: bool
    can_reopen: bool


class DiligenceIssueResponse(BaseModel):
    issue_id: str
    deal_id: str
    source_variance_id: str | None = None
    title: str
    category: str
    severity: Literal["critical", "high", "medium", "low"]
    status: Literal[
        "open", "in_review", "resolved", "dismissed", "accepted_risk",
    ]
    description: str
    impact: str | None = None
    recommendation: str | None = None
    evidence: list[dict[str, Any]]
    owner_user_id: str | None = None
    owner: DiligenceOwnerResponse | None = None
    due_date: date | None = None
    resolution: str | None = None
    resolved_by_user_id: str | None = None
    resolved_at: datetime | None = None
    created_by_user_id: str | None = None
    created_at: datetime
    updated_at: datetime
    capabilities: DiligenceCapabilitiesResponse


class DiligenceIssueEnvelope(BaseModel):
    issue: DiligenceIssueResponse


class DiligenceIssueListResponse(BaseModel):
    count: int
    total: int
    offset: int
    limit: int
    has_more: bool
    issues: list[DiligenceIssueResponse]


class DiligenceSyncResponse(BaseModel):
    deal_id: str
    changed: int


@router.post("/properties", status_code=201, response_model=PropertyMutationResponse)
async def create_property(
    body: PropertyCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await require_workspace_member(body.workspace_id, auth, session, min_role="editor")
    code = _clean_optional_code(body.property_code)
    if code and await property_code_exists(
        session,
        tenant_id=auth.tenant_id,
        workspace_id=body.workspace_id,
        property_code=code,
    ):
        raise HTTPException(409, "Property code already exists in this workspace")

    row = _build_property_row(
        body,
        tenant_id=auth.tenant_id,
        workspace_id=body.workspace_id,
        created_by_user_id=auth.user_id,
        property_code=code,
        default_currency="ZAR",
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return {"property": _serialize_property(row)}


@router.get("/properties", response_model=PropertyListResponse)
async def list_properties(
    workspace_id: str = Query(..., min_length=1),
    status: PropertyStatus | None = Query(None),
    asset_class: AssetClass | None = Query(None),
    limit: int = Query(100, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")
    rows = await fetch_properties(
        session,
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        status=status,
        asset_class=asset_class,
        limit=limit,
    )
    return {"count": len(rows), "properties": [_serialize_property(row) for row in rows]}


@router.get("/properties/{property_id}", response_model=PropertyMutationResponse)
async def get_property(
    property_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_property_or_404(property_id, auth, session)
    return {"property": _serialize_property(row)}


@router.post("/deals", status_code=201, response_model=DealMutationResponse)
async def create_deal(
    body: DealCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    member = await require_workspace_member(
        body.workspace_id, auth, session, min_role="editor",
    )
    property_row = None
    additional_properties: list[PropertyRow] = []
    if body.property_id:
        property_row = await _load_property_or_404(body.property_id, auth, session)
        if property_row.workspace_id != body.workspace_id:
            raise HTTPException(400, "Property and deal must be in the same workspace")
    for additional_property_id in body.additional_property_ids:
        additional = await _load_property_or_404(
            additional_property_id, auth, session,
        )
        if additional.workspace_id != body.workspace_id:
            raise HTTPException(400, "Every Deal Property must be in the same workspace")
        additional_properties.append(additional)

    inline_property_code = (
        _clean_optional_code(body.property.property_code) if body.property else None
    )
    if inline_property_code and await property_code_exists(
        session,
        tenant_id=auth.tenant_id,
        workspace_id=body.workspace_id,
        property_code=inline_property_code,
    ):
        raise HTTPException(409, "Property code already exists in this workspace")

    code = _clean_optional_code(body.deal_code)
    if code and await deal_code_exists(
        session,
        tenant_id=auth.tenant_id,
        workspace_id=body.workspace_id,
        deal_code=code,
    ):
        raise HTTPException(409, "Deal code already exists in this workspace")
    if body.assigned_user_id:
        assigned_user = await session.get(UserRow, body.assigned_user_id)
        if (
            assigned_user is None
            or assigned_user.tenant_id != auth.tenant_id
            or assigned_user.status != "active"
        ):
            raise HTTPException(400, "Assigned user must be active in this tenant")

    if body.property:
        property_row = _build_property_row(
            body.property,
            tenant_id=auth.tenant_id,
            workspace_id=body.workspace_id,
            created_by_user_id=auth.user_id,
            property_code=inline_property_code,
            default_currency=body.currency,
        )
        session.add(property_row)
        await session.flush()

    row = DealRow(
        tenant_id=auth.tenant_id,
        workspace_id=body.workspace_id,
        property_id=property_row.id if property_row else None,
        deal_code=code,
        name=body.name,
        deal_type=body.deal_type,
        stage=body.stage,
        status=body.status,
        currency=body.currency.upper(),
        target_price=body.target_price,
        as_of_date=body.as_of_date,
        target_close_date=body.target_close_date,
        assigned_user_id=body.assigned_user_id,
        metadata_=body.metadata,
        created_by_user_id=auth.user_id,
    )
    session.add(row)
    await session.flush()
    if property_row:
        await link_property_to_deal(
            session,
            deal=row,
            property_row=property_row,
            user_id=auth.user_id,
            role="primary",
            is_primary=True,
        )
    for position, additional in enumerate(additional_properties, start=1):
        await link_property_to_deal(
            session,
            deal=row,
            property_row=additional,
            user_id=auth.user_id,
            role="included_asset",
            position=position,
        )
    await session.commit()
    await session.refresh(row)
    return {
        "deal": _serialize_deal(row),
        "property": _serialize_property(property_row) if property_row else None,
        "properties": [
            _serialize_property(prop)
            for prop in ([property_row] if property_row else []) + additional_properties
        ],
        "capabilities": _serialize_deal_capabilities(member, row.deal_type),
    }


@router.get("/deals", response_model=DealListResponse)
async def list_deals(
    workspace_id: str = Query(..., min_length=1),
    stage: DealStage | None = Query(None),
    status: DealStatus | None = Query("active"),
    all_statuses: bool = Query(False),
    property_id: str | None = Query(None),
    deal_type: DealType | None = Query(None),
    asset_class: AssetClass | None = Query(None),
    owner_user_id: str | None = Query(None, max_length=36),
    q: str | None = Query(None, min_length=2, max_length=120),
    attention_only: bool = Query(False),
    critical_from: date | None = Query(None),
    critical_to: date | None = Query(None),
    sort: Literal[
        "latest_activity", "critical_date", "name", "target_price",
    ] = Query("latest_activity"),
    order: Literal["asc", "desc"] = Query("desc"),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    if critical_from and critical_to and critical_from > critical_to:
        raise HTTPException(422, "critical_from cannot exceed critical_to")
    member = await require_workspace_member(
        workspace_id, auth, session, min_role="viewer",
    )
    total, rows = await fetch_deal_list(
        session,
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        stage=stage,
        status=None if all_statuses else status,
        property_id=property_id,
        deal_type=deal_type,
        asset_class=asset_class,
        owner_user_id=owner_user_id,
        q=q,
        attention_only=attention_only,
        critical_from=critical_from,
        critical_to=critical_to,
        sort=sort,
        order=order,
        offset=offset,
        limit=limit,
    )
    deal_ids = [deal.id for deal, _property in rows]
    signals = await deal_list_signals(
        session,
        tenant_id=auth.tenant_id,
        deal_ids=deal_ids,
    )
    owner_ids = {
        deal.assigned_user_id for deal, _property in rows
        if deal.assigned_user_id
    }
    owners = list((await session.scalars(
        select(UserRow).where(
            UserRow.tenant_id == auth.tenant_id,
            UserRow.id.in_(owner_ids),
        ),
    )).all()) if owner_ids else []
    owners_by_id = {owner.id: owner for owner in owners}
    return {
        "count": len(rows),
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(rows) < total,
        "deals": [
            _serialize_deal_list_item(
                deal,
                property_row,
                owners_by_id.get(deal.assigned_user_id),
                signals.get(deal.id, {}),
            )
            for deal, property_row in rows
        ],
        "capabilities": _serialize_deal_capabilities(member),
    }


@router.get("/deals/{deal_id}", response_model=DealDetailResponse)
async def get_deal(
    deal_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_deal_or_404(deal_id, auth, session)
    property_row = await session.get(PropertyRow, row.property_id) if row.property_id else None
    property_rows = await _deal_property_rows(session, row)
    summary = await deal_transaction_summary(
        session, tenant_id=auth.tenant_id, deal_id=row.id,
    )
    brief = await deal_brief_read_model(
        session,
        tenant_id=auth.tenant_id,
        deal=row,
        property_row=property_row,
        summary=summary,
    )
    member = await require_workspace_member(
        row.workspace_id, auth, session, min_role="viewer",
    )
    return {
        "deal": _serialize_deal(row),
        "property": _serialize_property(property_row) if property_row else None,
        "properties": [_serialize_property(prop) for prop in property_rows],
        "summary": summary,
        "brief": brief,
        "capabilities": _serialize_deal_capabilities(member, row.deal_type),
    }


@router.get("/deals/{deal_id}/brief", response_model=DealBriefEnvelope)
async def get_deal_brief(
    deal_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_deal_or_404(deal_id, auth, session)
    property_row = (
        await session.get(PropertyRow, row.property_id)
        if row.property_id else None
    )
    property_rows = await _deal_property_rows(session, row)
    summary = await deal_transaction_summary(
        session, tenant_id=auth.tenant_id, deal_id=row.id,
    )
    brief = await deal_brief_read_model(
        session,
        tenant_id=auth.tenant_id,
        deal=row,
        property_row=property_row,
        summary=summary,
    )
    member = await require_workspace_member(
        row.workspace_id, auth, session, min_role="viewer",
    )
    return {
        "deal": _serialize_deal(row),
        "property": _serialize_property(property_row) if property_row else None,
        "properties": [_serialize_property(prop) for prop in property_rows],
        "brief": brief,
        "capabilities": _serialize_deal_capabilities(member, row.deal_type),
    }


@router.patch("/deals/{deal_id}", response_model=DealUpdateResponse)
async def update_deal(
    deal_id: str,
    body: DealUpdate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    changes = body.model_dump(exclude_unset=True)
    if "metadata" in changes:
        row.metadata_ = changes.pop("metadata")
    for field_name, value in changes.items():
        setattr(row, field_name, value)
    await session.commit()
    await session.refresh(row)
    member = await require_workspace_member(
        row.workspace_id, auth, session, min_role="editor",
    )
    return {
        "deal": _serialize_deal(row),
        "capabilities": _serialize_deal_capabilities(member, row.deal_type),
    }


@router.post(
    "/deals/{deal_id}/documents",
    status_code=201,
    response_model=DealDocumentEnvelope,
)
async def link_deal_document(
    deal_id: str,
    body: DealDocumentCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    await require_workspace_member(
        deal.workspace_id, auth, session, min_role="editor",
    )
    try:
        row, vault_file = await link_vault_file_to_deal(
            session,
            deal=deal,
            vault_file_id=body.vault_file_id,
            document_kind=body.document_kind,
            linked_by_user_id=auth.user_id,
            source_party=body.source_party,
            as_of_date=body.as_of_date,
            effective_date=body.effective_date,
            is_primary=body.is_primary,
            metadata=body.metadata,
        )
    except DealDocumentTargetNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except DealDocumentConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    await session.refresh(row)
    schedule_deal_document_ingestion(row, vault_file)
    return {"document": _serialize_deal_document(row, vault_file)}


@router.get(
    "/deals/{deal_id}/documents",
    response_model=DealDocumentListResponse,
)
async def list_deal_documents(
    deal_id: str,
    document_kind: DocumentKind | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session)
    rows = await fetch_deal_documents(
        session,
        tenant_id=auth.tenant_id,
        deal_id=deal.id,
        document_kind=document_kind,
    )
    return {
        "count": len(rows),
        "documents": [_serialize_deal_document(row, vault_file) for row, vault_file in rows],
    }


@router.patch(
    "/deals/{deal_id}/documents/{document_id}",
    response_model=DealDocumentEnvelope,
)
async def update_deal_document(
    deal_id: str,
    document_id: str,
    body: DealDocumentUpdate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    row = await session.get(DealDocumentRow, document_id)
    if (
        row is None
        or row.tenant_id != auth.tenant_id
        or row.deal_id != deal.id
    ):
        raise HTTPException(404, "Deal document not found")
    old_kind = row.document_kind
    changes = body.model_dump(exclude_unset=True)
    new_kind = changes.get("document_kind", old_kind)
    make_primary = changes.get("is_primary") is True
    if make_primary:
        from cyrenza.cre.queries import clear_primary_document
        await clear_primary_document(
            session,
            tenant_id=auth.tenant_id,
            deal_id=deal.id,
            document_kind=new_kind,
        )
    for field_name, value in changes.items():
        setattr(row, field_name, value)
    if new_kind != old_kind:
        await clear_deal_document_extraction(session, document_id=row.id)
        row.extraction_status = (
            "pending"
            if new_kind in {
                "rent_roll", "operating_statement", "lease", "lease_amendment",
            } or has_native_table_for_document(new_kind)
            else "not_applicable"
        )
        row.review_status = "unreviewed"
        metadata = dict(row.metadata_ or {})
        metadata.pop("cre_extraction_error", None)
        metadata.pop("cre_native_table_mappings", None)
        metadata.pop("cre_native_table_counts", None)
        row.metadata_ = metadata
    await session.commit()
    await session.refresh(row)
    vault_file = await session.get(VaultFileRow, row.vault_file_id)
    if vault_file is None:
        raise HTTPException(409, "Canonical Vault file no longer exists")
    if new_kind != old_kind:
        schedule_deal_document_ingestion(row, vault_file)
    return {"document": _serialize_deal_document(row, vault_file)}


@router.delete("/deals/{deal_id}/documents/{document_id}", status_code=204)
async def unlink_deal_document(
    deal_id: str,
    document_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> None:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    row = await session.get(DealDocumentRow, document_id)
    if (
        row is None
        or row.tenant_id != auth.tenant_id
        or row.deal_id != deal.id
    ):
        raise HTTPException(404, "Deal document not found")
    await clear_deal_document_extraction(session, document_id=row.id)
    await session.delete(row)
    await session.commit()


@router.get(
    "/deals/{deal_id}/variances",
    response_model=DealVarianceListResponse,
)
async def list_deal_variances(
    deal_id: str,
    status: Literal["open", "resolved", "dismissed"] | None = Query("open"),
    materiality: Literal["material", "review", "unassessed"] | None = Query(None),
    category: str | None = Query(None, max_length=48),
    q: str | None = Query(None, min_length=2, max_length=120),
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session)
    stmt = select(DealVarianceRow).where(
        DealVarianceRow.tenant_id == auth.tenant_id,
        DealVarianceRow.deal_id == deal.id,
    )
    if status:
        stmt = stmt.where(DealVarianceRow.status == status)
    if materiality:
        stmt = stmt.where(DealVarianceRow.materiality == materiality)
    if category:
        stmt = stmt.where(DealVarianceRow.category == category)
    if q:
        search = f"%{q}%"
        stmt = stmt.where(or_(
            DealVarianceRow.canonical_key.ilike(search),
            DealVarianceRow.left_label.ilike(search),
            DealVarianceRow.right_label.ilike(search),
            DealVarianceRow.resolution.ilike(search),
        ))
    total = int(await session.scalar(
        select(func.count()).select_from(stmt.order_by(None).subquery()),
    ) or 0)
    rows = list((await session.scalars(
        stmt.order_by(DealVarianceRow.created_at.desc())
        .offset(offset).limit(limit)
    )).all())
    return {
        "count": len(rows),
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(rows) < total,
        "variances": [_serialize_variance(row) for row in rows],
    }


@router.patch(
    "/deals/{deal_id}/variances/{variance_id}",
    response_model=DealVarianceEnvelope,
)
async def resolve_deal_variance(
    deal_id: str,
    variance_id: str,
    body: VarianceResolution = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    row = await session.get(DealVarianceRow, variance_id)
    if row is None or row.tenant_id != auth.tenant_id or row.deal_id != deal.id:
        raise HTTPException(404, "Deal variance not found")
    row.status = body.status
    row.resolution = body.resolution
    row.resolved_by_user_id = auth.user_id
    row.resolved_at = datetime.now(UTC)
    await sync_material_variance_issues(
        session, deal=deal, created_by_user_id=auth.user_id,
    )
    await session.commit()
    await session.refresh(row)
    return {"variance": _serialize_variance(row)}


@router.post(
    "/deals/{deal_id}/diligence/issues",
    status_code=201,
    response_model=DiligenceIssueEnvelope,
)
async def create_diligence_issue(
    deal_id: str,
    body: DiligenceIssueCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    member = await require_workspace_member(
        deal.workspace_id, auth, session, min_role="editor",
    )
    await _validate_issue_owner(
        body.owner_user_id, deal.workspace_id, auth, session,
    )
    payload = body.model_dump()
    professional_work_id = payload.pop("professional_work_id", None)
    row = DealDiligenceIssueRow(
        tenant_id=auth.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        created_by_user_id=auth.user_id,
        **payload,
    )
    session.add(row)
    await session.flush()
    if professional_work_id:
        work = await session.get(DealProfessionalWorkRow, professional_work_id)
        if work is None or work.tenant_id != auth.tenant_id or work.deal_id != deal.id:
            raise HTTPException(404, "Professional work not found")
        try:
            await attach_component(
                session,
                work=work,
                component_type="diligence_issue",
                component_id=row.id,
                role="finding",
                user_id=auth.user_id,
            )
        except ProfessionalWorkNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ProfessionalWorkConflictError as exc:
            raise HTTPException(409, str(exc)) from exc
    await session.commit()
    await session.refresh(row)
    owner = await session.get(UserRow, row.owner_user_id) if row.owner_user_id else None
    return {"issue": _serialize_issue(row, member=member, owner=owner)}


@router.get(
    "/deals/{deal_id}/diligence/issues",
    response_model=DiligenceIssueListResponse,
)
async def list_diligence_issues(
    deal_id: str,
    status: Literal[
        "open", "in_review", "resolved", "dismissed", "accepted_risk",
    ] | None = Query(None),
    severity: Literal["critical", "high", "medium", "low"] | None = Query(None),
    category: str | None = Query(None, max_length=48),
    owner_user_id: str | None = Query(None, max_length=36),
    q: str | None = Query(None, min_length=2, max_length=120),
    due_before: date | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session)
    member = await require_workspace_member(
        deal.workspace_id, auth, session, min_role="viewer",
    )
    stmt = select(DealDiligenceIssueRow).where(
        DealDiligenceIssueRow.tenant_id == auth.tenant_id,
        DealDiligenceIssueRow.deal_id == deal.id,
    )
    if status:
        stmt = stmt.where(DealDiligenceIssueRow.status == status)
    if severity:
        stmt = stmt.where(DealDiligenceIssueRow.severity == severity)
    if category:
        stmt = stmt.where(DealDiligenceIssueRow.category == category)
    if owner_user_id:
        stmt = stmt.where(DealDiligenceIssueRow.owner_user_id == owner_user_id)
    if due_before:
        stmt = stmt.where(DealDiligenceIssueRow.due_date <= due_before)
    if q:
        search = f"%{q}%"
        stmt = stmt.where(or_(
            DealDiligenceIssueRow.title.ilike(search),
            DealDiligenceIssueRow.description.ilike(search),
            DealDiligenceIssueRow.impact.ilike(search),
            DealDiligenceIssueRow.recommendation.ilike(search),
        ))
    total = int(await session.scalar(
        select(func.count()).select_from(stmt.order_by(None).subquery()),
    ) or 0)
    rows = list((await session.scalars(
        stmt.order_by(
            DealDiligenceIssueRow.status,
            DealDiligenceIssueRow.created_at.desc(),
        ).offset(offset).limit(limit)
    )).all())
    owner_ids = {row.owner_user_id for row in rows if row.owner_user_id}
    owners = list((await session.scalars(
        select(UserRow).where(
            UserRow.tenant_id == auth.tenant_id,
            UserRow.id.in_(owner_ids),
        ),
    )).all()) if owner_ids else []
    owners_by_id = {owner.id: owner for owner in owners}
    return {
        "count": len(rows),
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(rows) < total,
        "issues": [
            _serialize_issue(
                row,
                member=member,
                owner=owners_by_id.get(row.owner_user_id),
            )
            for row in rows
        ],
    }


@router.patch(
    "/deals/{deal_id}/diligence/issues/{issue_id}",
    response_model=DiligenceIssueEnvelope,
)
async def update_diligence_issue(
    deal_id: str,
    issue_id: str,
    body: DiligenceIssueUpdate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    member = await require_workspace_member(
        deal.workspace_id, auth, session, min_role="editor",
    )
    row = await session.get(DealDiligenceIssueRow, issue_id)
    if row is None or row.tenant_id != auth.tenant_id or row.deal_id != deal.id:
        raise HTTPException(404, "Diligence issue not found")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("status") == "accepted_risk":
        await require_workspace_member(
            deal.workspace_id, auth, session, min_role="admin",
        )
    await _validate_issue_owner(
        changes.get("owner_user_id"), deal.workspace_id, auth, session,
    )
    for field_name, value in changes.items():
        setattr(row, field_name, value)
    if row.status in {"resolved", "dismissed", "accepted_risk"}:
        if not row.resolution:
            raise HTTPException(400, "Resolution is required to close an issue")
        row.resolved_by_user_id = auth.user_id
        row.resolved_at = datetime.now(UTC)
    elif "status" in changes:
        row.resolution = None
        row.resolved_by_user_id = None
        row.resolved_at = None
    await session.commit()
    await session.refresh(row)
    owner = await session.get(UserRow, row.owner_user_id) if row.owner_user_id else None
    return {"issue": _serialize_issue(row, member=member, owner=owner)}


@router.post(
    "/deals/{deal_id}/diligence/issues/sync",
    response_model=DiligenceSyncResponse,
)
async def sync_diligence_issues(
    deal_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    changed = await sync_material_variance_issues(
        session, deal=deal, created_by_user_id=auth.user_id,
    )
    await session.commit()
    return {"deal_id": deal.id, "changed": changed}


async def _load_property_or_404(
    property_id: str,
    auth: AuthContext,
    session,
    *,
    min_role: str = "viewer",
) -> PropertyRow:
    row = await session.get(PropertyRow, property_id)
    if row is None or row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Property not found")
    await require_workspace_member(row.workspace_id, auth, session, min_role=min_role)
    return row


async def _load_deal_or_404(
    deal_id: str,
    auth: AuthContext,
    session,
    *,
    min_role: str = "viewer",
) -> DealRow:
    row = await session.get(DealRow, deal_id)
    if row is None or row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Deal not found")
    await require_workspace_member(row.workspace_id, auth, session, min_role=min_role)
    return row


def _clean_optional_code(value: str | None) -> str | None:
    cleaned = (value or "").strip().upper()
    return cleaned or None


def _build_property_row(
    body: PropertyCreate | DealPropertyCreate,
    *,
    tenant_id: str,
    workspace_id: str,
    created_by_user_id: str,
    property_code: str | None,
    default_currency: str,
) -> PropertyRow:
    return PropertyRow(
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        property_code=property_code,
        name=body.name,
        asset_class=body.asset_class,
        status=body.status,
        address_line_1=body.address_line_1,
        address_line_2=body.address_line_2,
        city=body.city,
        region=body.region,
        postal_code=body.postal_code,
        country_code=body.country_code.upper() if body.country_code else None,
        gross_leasable_area=body.gross_leasable_area,
        area_unit=body.area_unit,
        currency=(body.currency or default_currency).upper(),
        metadata_=body.metadata,
        created_by_user_id=created_by_user_id,
    )


def _serialize_property(row: PropertyRow) -> dict[str, Any]:
    return {
        "property_id": row.id,
        "workspace_id": row.workspace_id,
        "property_code": row.property_code,
        "name": row.name,
        "asset_class": row.asset_class,
        "status": row.status,
        "address": {
            "line_1": row.address_line_1,
            "line_2": row.address_line_2,
            "city": row.city,
            "region": row.region,
            "postal_code": row.postal_code,
            "country_code": row.country_code,
        },
        "gross_leasable_area": row.gross_leasable_area,
        "area_unit": row.area_unit,
        "currency": row.currency,
        "metadata": row.metadata_ or {},
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


async def _deal_property_rows(session, deal: DealRow) -> list[PropertyRow]:
    links = await list_deal_property_links(session, deal=deal)
    if not links and deal.property_id:
        prop = await session.get(PropertyRow, deal.property_id)
        return [prop] if prop is not None else []
    by_id = {
        row.id: row
        for row in list((await session.scalars(select(PropertyRow).where(
            PropertyRow.id.in_([link.property_id for link in links]),
        ))).all())
    } if links else {}
    return [by_id[link.property_id] for link in links if link.property_id in by_id]


def _serialize_deal(row: DealRow) -> dict[str, Any]:
    return {
        "deal_id": row.id,
        "workspace_id": row.workspace_id,
        "property_id": row.property_id,
        "deal_code": row.deal_code,
        "name": row.name,
        "deal_type": row.deal_type,
        "stage": row.stage,
        "status": row.status,
        "currency": row.currency,
        "target_price": row.target_price,
        "as_of_date": row.as_of_date,
        "target_close_date": row.target_close_date,
        "assigned_user_id": row.assigned_user_id,
        "metadata": row.metadata_ or {},
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _serialize_deal_list_item(
    deal: DealRow,
    property_row: PropertyRow | None,
    owner: UserRow | None,
    signals: dict[str, Any],
) -> dict[str, Any]:
    open_material_variances = int(
        signals.get("open_material_variance_count") or 0,
    )
    open_diligence = int(signals.get("open_diligence_issue_count") or 0)
    open_blocking = int(signals.get("open_blocking_issue_count") or 0)
    document_attention = int(
        signals.get("documents_needing_attention_count") or 0,
    )
    critical_dates = []
    if deal.target_close_date:
        critical_dates.append((deal.target_close_date, "target_close"))
    if signals.get("next_diligence_due_date"):
        critical_dates.append((
            signals["next_diligence_due_date"], "diligence_due",
        ))
    critical_date, critical_kind = (
        min(critical_dates, key=lambda item: item[0])
        if critical_dates else (None, None)
    )
    child_activity = signals.get("latest_child_activity_at")
    latest_activity = (
        max(deal.updated_at, child_activity)
        if child_activity else deal.updated_at
    )
    owner_profile = owner.profile if owner and isinstance(owner.profile, dict) else {}
    owner_name = (
        owner_profile.get("full_name")
        or owner_profile.get("name")
        or (owner.username if owner else None)
        or (owner.email if owner else None)
    )
    return {
        **_serialize_deal(deal),
        "property": {
            "property_id": property_row.id,
            "name": property_row.name,
            "asset_class": property_row.asset_class,
            "city": property_row.city,
            "region": property_row.region,
            "country_code": property_row.country_code,
        } if property_row else None,
        "owner": {
            "user_id": owner.id,
            "name": owner_name,
            "email": owner.email,
        } if owner else None,
        "attention": {
            "total": open_material_variances + open_diligence + document_attention,
            "material": open_material_variances + open_blocking,
            "open_material_variances": open_material_variances,
            "open_diligence_issues": open_diligence,
            "open_blocking_issues": open_blocking,
            "documents_needing_attention": document_attention,
        },
        "critical_date": critical_date,
        "critical_date_kind": critical_kind,
        "latest_activity_at": latest_activity,
    }


def _serialize_deal_capabilities(
    member: Any,
    deal_type: str | None = None,
) -> dict[str, Any]:
    """Return workspace-role actions; endpoint rules remain authoritative."""
    role = str(getattr(member, "role", None) or "owner").lower()
    if role not in {"viewer", "editor", "admin", "owner"}:
        role = "viewer"
    role_rank = {"viewer": 1, "editor": 2, "admin": 3, "owner": 4}[role]
    can_edit = role_rank >= 2
    supported_engines = {
        "acquisition", "refinance", "debt_placement", "development",
        "lease_transaction", "disposition", "workout", "asset_review",
    }
    underwriting_engine = deal_type if deal_type in supported_engines else None
    underwriting_unavailable_reason = (
        None if deal_type is None or underwriting_engine is not None
        else f"No deterministic underwriting engine is registered for {deal_type}."
    )
    can_run_analysis = can_edit and (
        deal_type is None or underwriting_engine is not None
    )
    return {
        "workspace_role": role,
        "can_create_deal": can_edit,
        "can_edit_deal": can_edit,
        "can_manage_documents": can_edit,
        "can_review_tables": can_edit,
        "can_manage_diligence": can_edit,
        "can_run_underwriting": can_run_analysis,
        "can_review_underwriting": can_run_analysis,
        "can_run_analysis": can_run_analysis,
        "can_review_analysis": can_run_analysis,
        "can_prepare_decision": can_edit and (
            deal_type is None or underwriting_engine is not None
        ),
        # These two capabilities depend on a named checkpoint assignment and
        # the package's pinned Decision Authority rule. Deal-level workspace
        # role alone cannot answer them truthfully.
        "can_decide_checkpoint": None,
        "can_finalize_decision": None,
        "can_record_outcome": can_edit,
        "underwriting_engine": underwriting_engine,
        "underwriting_unavailable_reason": underwriting_unavailable_reason,
        "analysis_title": (
            DEAL_ANALYSIS_TITLES.get(deal_type) if deal_type else None
        ),
        "decision_label": (
            DEAL_DECISION_LABELS.get(deal_type) if deal_type else None
        ),
    }


def _serialize_deal_document(
    row: DealDocumentRow, vault_file: VaultFileRow,
) -> dict[str, Any]:
    return {
        "document_id": row.id,
        "deal_id": row.deal_id,
        "vault_file_id": row.vault_file_id,
        "filename": vault_file.filename,
        "file_format": vault_file.document_type,
        "file_version": vault_file.version,
        "document_kind": row.document_kind,
        "source_party": row.source_party,
        "as_of_date": row.as_of_date,
        "effective_date": row.effective_date,
        "extraction_status": row.extraction_status,
        "review_status": row.review_status,
        "is_primary": row.is_primary,
        "metadata": row.metadata_ or {},
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _serialize_variance(row: DealVarianceRow) -> dict[str, Any]:
    return {
        "variance_id": row.id,
        "deal_id": row.deal_id,
        "source_document_id": row.source_document_id,
        "category": row.category,
        "canonical_key": row.canonical_key,
        "left": {"label": row.left_label, "value": row.left_value},
        "right": {"label": row.right_label, "value": row.right_value},
        "difference_amount": row.difference_amount,
        "difference_percent": row.difference_percent,
        "financial_impact": row.financial_impact,
        "currency": row.currency,
        "materiality": row.materiality,
        "status": row.status,
        "resolution": row.resolution,
        "resolved_by_user_id": row.resolved_by_user_id,
        "resolved_at": row.resolved_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


async def _validate_issue_owner(
    user_id: str | None,
    workspace_id: str,
    auth: AuthContext,
    session,
) -> None:
    if user_id is None:
        return
    user = await session.get(UserRow, user_id)
    if (
        user is None
        or user.tenant_id != auth.tenant_id
        or user.status != "active"
    ):
        raise HTTPException(400, "Issue owner must be active in this workspace")
    workspace = await session.get(WorkspaceRow, workspace_id)
    membership = await session.scalar(select(WorkspaceMemberRow.id).where(
        WorkspaceMemberRow.tenant_id == auth.tenant_id,
        WorkspaceMemberRow.workspace_id == workspace_id,
        WorkspaceMemberRow.user_id == user_id,
    ))
    if workspace is None or (
        workspace.owner_id != user_id and membership is None
    ):
        raise HTTPException(400, "Issue owner must be active in this workspace")


def _serialize_issue(
    row: DealDiligenceIssueRow,
    *,
    member: Any | None = None,
    owner: UserRow | None = None,
) -> dict[str, Any]:
    role = str(getattr(member, "role", None) or "owner").lower()
    role_rank = {"viewer": 1, "editor": 2, "admin": 3, "owner": 4}.get(
        role, 1,
    )
    can_edit = role_rank >= 2
    is_closed = row.status in {
        "resolved", "dismissed", "accepted_risk",
    }
    owner_profile = owner.profile if owner and isinstance(owner.profile, dict) else {}
    owner_name = (
        owner_profile.get("full_name")
        or owner_profile.get("name")
        or (owner.username if owner else None)
        or (owner.email if owner else None)
    )
    return {
        "issue_id": row.id,
        "deal_id": row.deal_id,
        "source_variance_id": row.source_variance_id,
        "title": row.title,
        "category": row.category,
        "severity": row.severity,
        "status": row.status,
        "description": row.description,
        "impact": row.impact,
        "recommendation": row.recommendation,
        "evidence": row.evidence or [],
        "owner_user_id": row.owner_user_id,
        "owner": {
            "user_id": owner.id,
            "name": owner_name,
            "email": owner.email,
        } if owner else None,
        "due_date": row.due_date,
        "resolution": row.resolution,
        "resolved_by_user_id": row.resolved_by_user_id,
        "resolved_at": row.resolved_at,
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "capabilities": {
            "can_edit": can_edit,
            "can_assign": can_edit,
            "can_resolve": can_edit and not is_closed,
            "can_dismiss": can_edit and not is_closed,
            "can_accept_risk": role_rank >= 3 and not is_closed,
            "can_reopen": can_edit and is_closed,
        },
    }
