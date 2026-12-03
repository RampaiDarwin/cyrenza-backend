"""CRE property, deal-workspace and deal-document endpoints."""

from __future__ import annotations

import datetime as dt
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, or_, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.cre.attention import deal_attention_items
from cyrenza.cre.deal_creation import DealCreationError, create_authoritative_deal
from cyrenza.cre.deal_documents import (
    DealDocumentConflictError,
    DealDocumentTargetNotFoundError,
    clear_deal_document_extraction,
    link_vault_file_to_deal,
    schedule_deal_document_ingestion,
)
from cyrenza.cre.diligence import sync_material_variance_issues
from cyrenza.cre.document_processing import enqueue_ready_deal_document
from cyrenza.cre.professional_work import (
    ProfessionalWorkConflictError,
    ProfessionalWorkNotFoundError,
    attach_component,
    list_deal_property_links,
)
from cyrenza.cre.queries import (
    deal_list_signals,
    fetch_deal_documents,
    fetch_deal_list,
    fetch_deal_room_document_rows,
    fetch_grouped_candidate_fact_counts,
    fetch_properties,
    property_code_exists,
)
from cyrenza.cre.taxonomy import (
    DEAL_DEFAULT_HEADLINE_AMOUNT_TYPES,
    DEAL_TERMINAL_STAGES,
    assert_known_deal_stage,
    assert_known_headline_amount_type,
    initial_deal_stage,
)
from cyrenza.models import (
    ActivityLogRow,
    DealApprovalCheckpointRow,
    DealCriticalDateRow,
    DealDecisionPackageRow,
    DealDiligenceIssueRow,
    DealDocumentInterpretationRunRow,
    DealDocumentRelationshipRow,
    DealDocumentRow,
    DealInvestmentDecisionRow,
    DealOriginRow,
    DealParticipantRow,
    DealProductionDeliverableRow,
    DealRow,
    DealUnderwritingRunRow,
    DealVarianceRow,
    DocumentCandidateFactRow,
    ProfessionalWorkComponentRow,
    ProfessionalWorkEvidenceRow,
    ProfessionalWorkRow,
    ProfessionalWorkSubjectRow,
    PropertyRow,
    TabularActivityRow,
    TabularTableRow,
    UserRow,
    VaultFileRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)
from cyrenza.security.deal_access import (
    excluded_deal_ids_for_user,
    require_deal_access,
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
    "offer",
    "under_contract",
    "due_diligence",
    "closing",
    "closed",
    "passed",
    "identified",
    "sizing",
    "lender_market",
    "credit",
    "commitment",
    "funded",
    "mandate",
    "lender_outreach",
    "term_sheets",
    "lender_selection",
    "opportunity",
    "site_control",
    "feasibility",
    "predevelopment",
    "entitlements",
    "design",
    "financing",
    "construction",
    "lease_up",
    "stabilized",
    "completed",
    "requirement",
    "market_search",
    "touring",
    "proposals",
    "loi",
    "lease_negotiation",
    "executed",
    "commenced",
    "hold_sell",
    "preparation",
    "marketed",
    "bids",
    "bafo",
    "buyer_selected",
    "withdrawn",
    "watchlist",
    "triggered",
    "assessment",
    "strategy",
    "negotiation",
    "execution",
    "monitoring",
    "resolved",
    "opened",
    "analysis",
    "recommendation",
    "authorized_action",
    "committee",
    "approved",
    "declined",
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
    currency: str = Field("XXX", min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")
    metadata: dict[str, Any] = Field(default_factory=dict)


class DealPropertyCreate(_StrictModel):
    """Property facts accepted by direct authoritative Deal creation."""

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
    currency: str | None = Field(
        None,
        min_length=3,
        max_length=3,
        pattern=r"^[A-Za-z]{3}$",
    )
    metadata: dict[str, Any] = Field(default_factory=dict)


class DealParticipantCreate(_StrictModel):
    role: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=255)


class DealParticipantUpdate(_StrictModel):
    role: str | None = Field(None, min_length=1, max_length=64)
    name: str | None = Field(None, min_length=1, max_length=255)
    position: int | None = Field(None, ge=0, le=9999)


class DealCriticalDateCreate(_StrictModel):
    date_type: str = Field(..., min_length=1, max_length=64)
    date: date
    label: str | None = Field(None, max_length=255)


class DealCriticalDateUpdate(_StrictModel):
    date_type: str | None = Field(None, min_length=1, max_length=64)
    date: dt.date | None = None
    label: str | None = Field(None, max_length=255)
    position: int | None = Field(None, ge=0, le=9999)


class DealOriginCreate(_StrictModel):
    channel: str = Field(..., min_length=1, max_length=64)
    relationship: str | None = Field(None, max_length=255)
    reference: str | None = Field(None, max_length=1000)


class DealCreate(_StrictModel):
    workspace_id: str = Field(..., min_length=1, max_length=36)
    name: str = Field(..., min_length=1, max_length=255)
    deal_type: DealType
    property_id: str | None = Field(None, max_length=36)
    property: DealPropertyCreate | None = None
    subject_label: str | None = Field(None, min_length=1, max_length=255)
    additional_property_ids: list[str] = Field(default_factory=list, max_length=499)
    deal_code: str | None = Field(None, max_length=80)
    stage: DealStage | None = None
    status: DealStatus = "active"
    currency: str = Field("XXX", min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")
    headline_amount_type: str | None = Field(None, max_length=48)
    headline_amount: Decimal | None = Field(None, ge=0)
    target_price: Decimal | None = Field(None, ge=0)
    as_of_date: date | None = None
    target_close_date: date | None = None
    assigned_user_id: str | None = Field(None, max_length=36)
    origin: DealOriginCreate | None = None
    participants: list[DealParticipantCreate] = Field(default_factory=list, max_length=100)
    critical_dates: list[DealCriticalDateCreate] = Field(default_factory=list, max_length=100)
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
        if not (self.property_id or self.property or self.subject_label):
            raise ValueError("A Deal requires a Property or a provisional subject")
        stage = self.stage or initial_deal_stage(self.deal_type)
        assert_known_deal_stage(self.deal_type, stage)
        if self.headline_amount is not None and not self.headline_amount_type:
            self.headline_amount_type = DEAL_DEFAULT_HEADLINE_AMOUNT_TYPES[self.deal_type]
        if self.target_price is not None:
            if self.deal_type != "acquisition":
                raise ValueError("target_price is deprecated and valid only for acquisition Deals")
            if self.headline_amount is None:
                self.headline_amount = self.target_price
            if self.headline_amount_type is None:
                self.headline_amount_type = "proposed_purchase_price"
        assert_known_headline_amount_type(self.deal_type, self.headline_amount_type)
        if self.headline_amount is not None and self.headline_amount_type is None:
            raise ValueError(
                "headline_amount requires a transaction-specific headline_amount_type",
            )
        return self


class DealContextEstablish(_StrictModel):
    """Minimal fallback for bringing an existing commercial matter to Cyrenza."""

    workspace_id: str = Field(..., min_length=1, max_length=36)
    name: str = Field(..., min_length=1, max_length=255)
    deal_type: DealType
    property_id: str | None = Field(None, max_length=36)
    subject_label: str | None = Field(None, min_length=1, max_length=255)
    vault_file_ids: list[str] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def subject_defaults_to_name(self) -> DealContextEstablish:
        if not self.property_id and not self.subject_label:
            self.subject_label = self.name
        if len(set(self.vault_file_ids)) != len(self.vault_file_ids):
            raise ValueError("vault_file_ids must be unique")
        return self


class DealUpdate(_StrictModel):
    expected_updated_at: AwareDatetime
    name: str | None = Field(None, min_length=1, max_length=255)
    stage: DealStage | None = None
    status: DealStatus | None = None
    currency: str | None = Field(
        None,
        min_length=3,
        max_length=3,
        pattern=r"^[A-Za-z]{3}$",
    )
    subject_label: str | None = Field(None, min_length=1, max_length=255)
    headline_amount_type: str | None = Field(None, max_length=48)
    headline_amount: Decimal | None = Field(None, ge=0)
    target_price: Decimal | None = Field(None, ge=0)
    as_of_date: date | None = None
    target_close_date: date | None = None
    assigned_user_id: str | None = Field(None, max_length=36)
    metadata: dict[str, Any] | None = None


class DealDocumentCreate(_StrictModel):
    vault_file_id: str = Field(..., min_length=1, max_length=36)
    document_kind: DocumentKind | None = None
    source_party: str | None = Field(None, max_length=160)
    as_of_date: date | None = None
    effective_date: date | None = None
    is_primary: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class DealDocumentUpdate(_StrictModel):
    document_kind: DocumentKind | None = None
    classification_confirmed: bool | None = None
    relevance_status: Literal["relevant", "irrelevant"] | None = None
    relevance_reason: str | None = Field(None, max_length=2000)
    source_party: str | None = Field(None, max_length=160)
    as_of_date: date | None = None
    effective_date: date | None = None
    is_primary: bool | None = None
    review_status: (
        Literal[
            "unreviewed",
            "approved",
            "corrected",
            "rejected",
        ]
        | None
    ) = None


class VarianceResolution(_StrictModel):
    status: Literal["resolved", "dismissed"]
    resolution: str = Field(..., min_length=1, max_length=4000)


class DiligenceIssueCreate(_StrictModel):
    professional_work_id: str | None = Field(None, max_length=36)
    title: str = Field(..., min_length=1, max_length=255)
    category: Literal[
        "lease",
        "title",
        "environmental",
        "physical",
        "financial",
        "tenant_credit",
        "zoning",
        "tax",
        "insurance",
        "legal",
        "data_reconciliation",
        "other",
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
    status: (
        Literal[
            "open",
            "in_review",
            "resolved",
            "dismissed",
            "accepted_risk",
        ]
        | None
    ) = None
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
    subject_label: str | None = None
    stage: DealStage
    status: DealStatus
    currency: str
    headline_amount_type: str | None = None
    headline_amount: Decimal | None = None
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
    can_bring_deal: bool
    can_attach_files: bool
    can_share: bool = False


class TableReviewPositionResponse(BaseModel):
    total: int
    reviewed: int
    human_reviewed: int = 0
    system_validated: int = 0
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
    open_production_exception_count: int = 0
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


class DealContextEstablishResponse(DealMutationResponse):
    documents: list[DealDocumentResponse] = Field(default_factory=list)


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
    critical_date_kind: str | None = None
    latest_activity_at: datetime


class DealListResponse(BaseModel):
    count: int
    total: int
    offset: int
    limit: int
    has_more: bool
    deals: list[DealListItemResponse]
    capabilities: DealCapabilitiesResponse


class ExpectedActorResponse(BaseModel):
    type: Literal["user", "role", "system"]
    user_id: str | None = None
    role: str | None = None


class AttentionActionResponse(BaseModel):
    code: str
    target: str


class ProfessionalAttentionResponse(BaseModel):
    attention_id: str
    object_type: str
    object_id: str
    deal_id: str
    reason_code: str
    professional_message: str
    expected_actor: ExpectedActorResponse
    is_mine: bool
    blocking: bool
    action: AttentionActionResponse
    supporting_source: dict[str, Any] | None = None
    updated_at: datetime


class DealOriginResponse(BaseModel):
    origin_id: str
    channel: str
    relationship: str | None = None
    reference: str | None = None


class DealParticipantResponse(BaseModel):
    participant_id: str
    role: str
    name: str
    position: int


class DealCriticalDateResponse(BaseModel):
    critical_date_id: str
    date_type: str
    date: date
    label: str | None = None
    position: int


class DealCommercialContextResponse(BaseModel):
    origin: DealOriginResponse | None = None
    participants: list[DealParticipantResponse]
    critical_dates: list[DealCriticalDateResponse]
    attention: list[ProfessionalAttentionResponse]


class DealDetailResponse(BaseModel):
    deal: DealResponse
    property: PropertyResponse | None = None
    properties: list[PropertyResponse] = Field(default_factory=list)
    capabilities: DealCapabilitiesResponse


class DealCommercialContextEnvelope(BaseModel):
    deal_id: str
    commercial_context: DealCommercialContextResponse
    capabilities: DealCapabilitiesResponse


class DealActivityEventResponse(BaseModel):
    event_id: str
    event_type: str
    occurred_at: datetime
    actor_user_id: str | None = None
    object_type: str
    object_id: str
    professional_summary: str
    detail: dict[str, Any] = Field(default_factory=dict)


class DealActivityResponse(BaseModel):
    deal_id: str
    count: int
    total: int
    offset: int
    limit: int
    has_more: bool
    events: list[DealActivityEventResponse]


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
    relevance_status: str
    relevance_reason: str | None = None
    relevance_reviewed_by_user_id: str | None = None
    relevance_reviewed_at: datetime | None = None
    is_primary: bool
    metadata: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class DealDocumentEnvelope(BaseModel):
    document: DealDocumentResponse


class DealDocumentListResponse(BaseModel):
    count: int
    documents: list[DealDocumentResponse]


class DealRoomEvidenceItemResponse(BaseModel):
    document: DealDocumentResponse
    evidence_state: Literal[
        "ready",
        "processing",
        "needs_attention",
        "failed",
        "unsupported",
    ]
    authority_state: Literal[
        "current",
        "superseded",
        "amendment",
        "draft",
        "executed",
        "not_established",
    ]
    current_relationships: list[dict[str, Any]]
    professional_work_ids: list[str]
    decision_package_ids: list[str]
    admitted_fact_count: int
    unresolved_candidate_count: int
    latest_interpretation: dict[str, Any] | None = None
    attention: list[ProfessionalAttentionResponse]


class DealRoomResponse(BaseModel):
    deal_id: str
    count: int
    total: int
    offset: int
    limit: int
    has_more: bool
    evidence: list[DealRoomEvidenceItemResponse]
    available_filters: dict[str, list[str]]
    capabilities: DealCapabilitiesResponse
    provenance: dict[str, Any]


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
        "open",
        "in_review",
        "resolved",
        "dismissed",
        "accepted_risk",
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
        default_currency="XXX",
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


@router.post(
    "/deals",
    status_code=201,
    response_model=DealMutationResponse,
    include_in_schema=False,
)
async def create_deal(
    body: DealCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    member = await require_workspace_member(
        body.workspace_id,
        auth,
        session,
        min_role="editor",
    )
    try:
        creation = await create_authoritative_deal(
            session,
            tenant_id=auth.tenant_id,
            workspace_id=body.workspace_id,
            user_id=auth.user_id,
            payload=body.model_dump(mode="json", exclude_none=True),
        )
    except DealCreationError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    await session.commit()
    await session.refresh(creation.deal)
    if creation.property_row is not None:
        await session.refresh(creation.property_row)
    return {
        "deal": _serialize_deal(creation.deal),
        "property": (_serialize_property(creation.property_row) if creation.property_row else None),
        "properties": [
            _serialize_property(prop)
            for prop in (([creation.property_row] if creation.property_row else []) + creation.additional_properties)
        ],
        "capabilities": _serialize_deal_capabilities(member, creation.deal.deal_type),
    }


@router.post(
    "/deals/context",
    status_code=201,
    response_model=DealContextEstablishResponse,
)
async def establish_deal_context(
    body: DealContextEstablish = Body(...),
    idempotency_key: str = Header(...,alias="Idempotency-Key",min_length=8,max_length=160),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Bring an existing real-world Deal and its available Vault context."""

    member = await require_workspace_member(
        body.workspace_id,
        auth,
        session,
        min_role="editor",
    )
    from cyrenza.cre.deal_creation import find_context_establishment_replay

    try:
        replay,receipt=await find_context_establishment_replay(session,
            tenant_id=auth.tenant_id,workspace_id=body.workspace_id,user_id=auth.user_id,
            key=idempotency_key,payload=body.model_dump(mode="json"))
    except DealCreationError as exc:
        raise HTTPException(exc.status_code,str(exc)) from exc
    if replay is not None:
        await require_deal_access(deal_id=replay.id,auth=auth,session=session)
        from cyrenza.vault.acl import authorized_vault_file
        documents=[]
        for document in (await session.scalars(select(DealDocumentRow).where(
            DealDocumentRow.deal_id==replay.id,DealDocumentRow.tenant_id==auth.tenant_id,
        ))).all():
            file=await authorized_vault_file(tenant_id=auth.tenant_id,user_id=auth.user_id,
                file_id=document.vault_file_id,db=session,latest_only=False,include_pending=True,tenant_role=auth.role)
            if file is None:
                raise HTTPException(404,"Deal evidence is not available")
            documents.append(_serialize_deal_document(document,file))
        prop=await session.get(PropertyRow,replay.property_id) if replay.property_id else None
        result={"deal":_serialize_deal(replay),"property":_serialize_property(prop) if prop else None,
            "properties":[_serialize_property(prop)] if prop else [],"documents":documents,
            "capabilities":_serialize_deal_capabilities(member,replay.deal_type)}
        await session.commit()
        return result
    excluded = await excluded_deal_ids_for_user(auth=auth, session=session)
    duplicate = await session.scalar(
        select(DealRow).where(
            DealRow.tenant_id == auth.tenant_id,
            DealRow.workspace_id == body.workspace_id,
            func.lower(DealRow.name) == body.name.strip().lower(),
            DealRow.status != "archived",
            DealRow.id.not_in(excluded),
        )
    )
    if duplicate is not None:
        raise HTTPException(
            409,
            detail={
                "message": "This Deal context may already exist",
                "deal_id": duplicate.id,
                "name": duplicate.name,
            },
        )

    from cyrenza.vault.acl import authorized_vault_file

    authorized_files: list[VaultFileRow] = []
    for file_id in body.vault_file_ids:
        file = await authorized_vault_file(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            file_id=file_id,
            db=session,
            latest_only=False,
            tenant_role=auth.role,
        )
        if file is None or file.workspace_id != body.workspace_id:
            raise HTTPException(404, "Vault file not found")
        authorized_files.append(file)

    try:
        creation = await create_authoritative_deal(
            session,
            tenant_id=auth.tenant_id,
            workspace_id=body.workspace_id,
            user_id=auth.user_id,
            payload={
                "workspace_id": body.workspace_id,
                "name": body.name.strip(),
                "deal_type": body.deal_type,
                "property_id": body.property_id,
                "subject_label": body.subject_label,
                "assigned_user_id": auth.user_id,
                "metadata": {"context_established_via": "manual_fallback","_context_establishment":receipt},
            },
        )
    except DealCreationError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc

    linked: list[tuple[DealDocumentRow, VaultFileRow, Any]] = []
    for file in authorized_files:
        from cyrenza.cre.document_classification import classify_cre_document

        predictions = classify_cre_document(filename=file.filename, text="")
        top = predictions[0]
        metadata = {
            "document_classification": {
                "source": "automatic_filename",
                "predictions": [prediction.to_dict() for prediction in predictions],
                "requires_confirmation": top.document_kind == "other" or top.confidence < 0.82,
                "confirmed": False,
            },
        }
        try:
            document, vault_file = await link_vault_file_to_deal(
                session,
                deal=creation.deal,
                vault_file_id=file.id,
                document_kind=top.document_kind,
                linked_by_user_id=auth.user_id,
                linked_by_tenant_role=auth.role,
                metadata=metadata,
            )
        except DealDocumentTargetNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        except DealDocumentConflictError as exc:
            raise HTTPException(409, str(exc)) from exc
        processing_run = await enqueue_ready_deal_document(
            session,
            document=document,
            vault_file=vault_file,
        )
        linked.append((document, vault_file, processing_run))

    await session.commit()
    await session.refresh(creation.deal)
    if creation.property_row is not None:
        await session.refresh(creation.property_row)
    for document, vault_file, processing_run in linked:
        await session.refresh(document)
        if processing_run is not None:
            schedule_deal_document_ingestion(
                document,
                vault_file,
                run_id=processing_run.id,
            )
    return {
        "deal": _serialize_deal(creation.deal),
        "property": (_serialize_property(creation.property_row) if creation.property_row else None),
        "properties": [
            _serialize_property(prop)
            for prop in (([creation.property_row] if creation.property_row else []) + creation.additional_properties)
        ],
        "documents": [
            _serialize_deal_document(document, vault_file)
            for document, vault_file, _processing_run in linked
        ],
        "capabilities": _serialize_deal_capabilities(member, creation.deal.deal_type),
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
    owner_unassigned: bool = Query(False),
    q: str | None = Query(None, min_length=2, max_length=120),
    attention_only: bool = Query(False),
    needs_my_action: bool = Query(False),
    location: str | None = Query(None, min_length=2, max_length=160),
    country_code: str | None = Query(None, min_length=2, max_length=2),
    region: str | None = Query(None, max_length=120),
    city: str | None = Query(None, max_length=120),
    currency: str | None = Query(None, min_length=3, max_length=3),
    critical_date_type: str | None = Query(None, max_length=64),
    origin_channel: str | None = Query(None, max_length=64),
    counterparty: str | None = Query(None, min_length=2, max_length=255),
    headline_amount_min: Decimal | None = Query(None, ge=0),
    headline_amount_max: Decimal | None = Query(None, ge=0),
    created_from: date | None = Query(None),
    created_to: date | None = Query(None),
    critical_from: date | None = Query(None),
    critical_to: date | None = Query(None),
    sort: Literal[
        "latest_activity",
        "critical_date",
        "name",
        "headline_amount",
        "target_price",
        "created_at",
    ] = Query("latest_activity"),
    order: Literal["asc", "desc"] = Query("desc"),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    if critical_from and critical_to and critical_from > critical_to:
        raise HTTPException(422, "critical_from cannot exceed critical_to")
    if (
        headline_amount_min is not None
        and headline_amount_max is not None
        and headline_amount_min > headline_amount_max
    ):
        raise HTTPException(422, "headline_amount_min cannot exceed headline_amount_max")
    if created_from and created_to and created_from > created_to:
        raise HTTPException(422, "created_from cannot exceed created_to")
    member = await require_workspace_member(
        workspace_id,
        auth,
        session,
        min_role="viewer",
    )
    excluded_deal_ids = await excluded_deal_ids_for_user(
        auth=auth,
        session=session,
    )
    from cyrenza.security.deal_sharing import active_deal_shares

    shared_ids = frozenset(share.deal_id for share in (await session.scalars(
        active_deal_shares(tenant_id=auth.tenant_id, user_id=auth.user_id))).all())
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
        owner_unassigned=owner_unassigned,
        q=q,
        attention_only=attention_only,
        attention_user_id=auth.user_id if needs_my_action else None,
        location=location,
        country_code=country_code,
        region=region,
        city=city,
        currency=currency,
        critical_date_type=critical_date_type,
        origin_channel=origin_channel,
        counterparty=counterparty,
        headline_amount_min=headline_amount_min,
        headline_amount_max=headline_amount_max,
        created_from=created_from,
        created_to=created_to,
        critical_from=critical_from,
        critical_to=critical_to,
        sort=sort,
        order=order,
        offset=offset,
        limit=limit,
        excluded_deal_ids=excluded_deal_ids,
        shared_deal_ids=shared_ids,
    )
    deal_ids = [deal.id for deal, _property in rows if deal.id not in shared_ids]
    signals = await deal_list_signals(
        session,
        tenant_id=auth.tenant_id,
        deal_ids=deal_ids,
    )
    owner_ids = {deal.assigned_user_id for deal, _property in rows if deal.assigned_user_id}
    owners = (
        list(
            (
                await session.scalars(
                    select(UserRow).where(
                        UserRow.tenant_id == auth.tenant_id,
                        UserRow.id.in_(owner_ids),
                    ),
                )
            ).all()
        )
        if owner_ids
        else []
    )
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
                {} if deal.id in shared_ids else signals.get(deal.id, {}),
                shared_read=deal.id in shared_ids,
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
    row = await require_deal_access(deal_id=deal_id, auth=auth, session=session, allow_shared_read=True)
    property_row = await session.get(PropertyRow, row.property_id) if row.property_id else None
    property_rows = await _deal_property_rows(session, row)
    from cyrenza.security.deal_sharing import current_deal_share

    share = await current_deal_share(session=session, tenant_id=auth.tenant_id, user_id=auth.user_id, deal_id=row.id)
    member = None if share else await require_workspace_member(row.workspace_id, auth, session)
    deal_result = _serialize_deal(row)
    if share:
        deal_result["metadata"] = {}
    from cyrenza.models import WorkspaceRow
    owner_context = await session.get(WorkspaceRow, row.workspace_id)
    return {
        "deal": deal_result,
        "property": {**_serialize_property(property_row), **({"metadata": {}} if share else {})} if property_row else None,
        "properties": [{**_serialize_property(prop), **({"metadata": {}} if share else {})} for prop in property_rows],
        "capabilities": {**_serialize_deal_capabilities(member, row.deal_type, access_role="viewer" if share else None),
                         "can_share": bool(owner_context and owner_context.owner_id == auth.user_id)},
    }


@router.get(
    "/deals/{deal_id}/commercial-context",
    response_model=DealCommercialContextEnvelope,
    include_in_schema=False,
)
async def get_deal_commercial_context(
    deal_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session)
    member = await require_workspace_member(
        deal.workspace_id,
        auth,
        session,
        min_role="viewer",
    )
    return {
        "deal_id": deal.id,
        "commercial_context": await _deal_commercial_context(
            session,
            deal=deal,
            auth=auth,
        ),
        "capabilities": _serialize_deal_capabilities(member, deal.deal_type),
    }


@router.put(
    "/deals/{deal_id}/origin",
    response_model=DealCommercialContextEnvelope,
    include_in_schema=False,
)
async def upsert_deal_origin(
    deal_id: str,
    body: DealOriginCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    await require_workspace_member(
        deal.workspace_id,
        auth,
        session,
        min_role="editor",
    )
    origin = await session.scalar(
        select(DealOriginRow).where(
            DealOriginRow.tenant_id == auth.tenant_id,
            DealOriginRow.deal_id == deal.id,
        )
    )
    if origin is None:
        origin = DealOriginRow(
            tenant_id=auth.tenant_id,
            workspace_id=deal.workspace_id,
            deal_id=deal.id,
            channel=body.channel,
            relationship=body.relationship,
            reference=body.reference,
            created_by_user_id=auth.user_id,
        )
        session.add(origin)
    else:
        origin.channel = body.channel
        origin.relationship = body.relationship
        origin.reference = body.reference
    await _record_deal_activity(
        session,
        auth=auth,
        deal=deal,
        action="deal.origin_updated",
        professional_summary="Updated Deal origination",
        details={"channel": body.channel},
    )
    await session.commit()
    return await _deal_context_envelope(session, auth=auth, deal=deal)


@router.delete("/deals/{deal_id}/origin", status_code=204, include_in_schema=False)
async def clear_deal_origin(
    deal_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> None:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    origin = await session.scalar(
        select(DealOriginRow).where(
            DealOriginRow.tenant_id == auth.tenant_id,
            DealOriginRow.deal_id == deal.id,
        )
    )
    if origin is not None:
        await session.delete(origin)
        await _record_deal_activity(
            session,
            auth=auth,
            deal=deal,
            action="deal.origin_cleared",
            professional_summary="Cleared Deal origination",
        )
        await session.commit()


@router.post(
    "/deals/{deal_id}/participants",
    status_code=201,
    response_model=DealCommercialContextEnvelope,
    include_in_schema=False,
)
async def create_deal_participant(
    deal_id: str,
    body: DealParticipantCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    await require_workspace_member(
        deal.workspace_id,
        auth,
        session,
        min_role="editor",
    )
    max_position = await session.scalar(
        select(func.max(DealParticipantRow.position)).where(
            DealParticipantRow.tenant_id == auth.tenant_id,
            DealParticipantRow.deal_id == deal.id,
        )
    )
    participant = DealParticipantRow(
        tenant_id=auth.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        role=body.role,
        name=body.name,
        position=(int(max_position) + 1 if max_position is not None else 0),
        created_by_user_id=auth.user_id,
    )
    session.add(participant)
    await _record_deal_activity(
        session,
        auth=auth,
        deal=deal,
        action="deal.participant_added",
        professional_summary=f"Added {body.name} as {body.role}",
    )
    await session.commit()
    return await _deal_context_envelope(session, auth=auth, deal=deal)


@router.patch(
    "/deals/{deal_id}/participants/{participant_id}",
    response_model=DealCommercialContextEnvelope,
    include_in_schema=False,
)
async def update_deal_participant(
    deal_id: str,
    participant_id: str,
    body: DealParticipantUpdate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    participant = await _deal_child_or_404(
        session,
        model=DealParticipantRow,
        row_id=participant_id,
        tenant_id=auth.tenant_id,
        deal_id=deal.id,
        label="Deal participant",
    )
    for field_name, value in body.model_dump(exclude_unset=True).items():
        setattr(participant, field_name, value)
    await _record_deal_activity(
        session,
        auth=auth,
        deal=deal,
        action="deal.participant_updated",
        professional_summary=f"Updated Deal participant {participant.name}",
    )
    await session.commit()
    return await _deal_context_envelope(session, auth=auth, deal=deal)


@router.delete(
    "/deals/{deal_id}/participants/{participant_id}",
    status_code=204,
    include_in_schema=False,
)
async def delete_deal_participant(
    deal_id: str,
    participant_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> None:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    participant = await _deal_child_or_404(
        session,
        model=DealParticipantRow,
        row_id=participant_id,
        tenant_id=auth.tenant_id,
        deal_id=deal.id,
        label="Deal participant",
    )
    summary = f"Removed Deal participant {participant.name}"
    await session.delete(participant)
    await _record_deal_activity(
        session,
        auth=auth,
        deal=deal,
        action="deal.participant_removed",
        professional_summary=summary,
    )
    await session.commit()


@router.post(
    "/deals/{deal_id}/critical-dates",
    status_code=201,
    response_model=DealCommercialContextEnvelope,
    include_in_schema=False,
)
async def create_deal_critical_date(
    deal_id: str,
    body: DealCriticalDateCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    await require_workspace_member(
        deal.workspace_id,
        auth,
        session,
        min_role="editor",
    )
    max_position = await session.scalar(
        select(func.max(DealCriticalDateRow.position)).where(
            DealCriticalDateRow.tenant_id == auth.tenant_id,
            DealCriticalDateRow.deal_id == deal.id,
        )
    )
    row = DealCriticalDateRow(
        tenant_id=auth.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        date_type=body.date_type,
        date_value=body.date,
        label=body.label,
        position=(int(max_position) + 1 if max_position is not None else 0),
        created_by_user_id=auth.user_id,
    )
    session.add(row)
    await _record_deal_activity(
        session,
        auth=auth,
        deal=deal,
        action="deal.critical_date_added",
        professional_summary=f"Added {body.label or body.date_type} for {body.date.isoformat()}",
    )
    await session.commit()
    return await _deal_context_envelope(session, auth=auth, deal=deal)


@router.patch(
    "/deals/{deal_id}/critical-dates/{critical_date_id}",
    response_model=DealCommercialContextEnvelope,
    include_in_schema=False,
)
async def update_deal_critical_date(
    deal_id: str,
    critical_date_id: str,
    body: DealCriticalDateUpdate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    row = await _deal_child_or_404(
        session,
        model=DealCriticalDateRow,
        row_id=critical_date_id,
        tenant_id=auth.tenant_id,
        deal_id=deal.id,
        label="Deal critical date",
    )
    changes = body.model_dump(exclude_unset=True)
    if "date" in changes:
        changes["date_value"] = changes.pop("date")
    for field_name, value in changes.items():
        setattr(row, field_name, value)
    await _record_deal_activity(
        session,
        auth=auth,
        deal=deal,
        action="deal.critical_date_updated",
        professional_summary=f"Updated {row.label or row.date_type}",
    )
    await session.commit()
    return await _deal_context_envelope(session, auth=auth, deal=deal)


@router.delete(
    "/deals/{deal_id}/critical-dates/{critical_date_id}",
    status_code=204,
    include_in_schema=False,
)
async def delete_deal_critical_date(
    deal_id: str,
    critical_date_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> None:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    row = await _deal_child_or_404(
        session,
        model=DealCriticalDateRow,
        row_id=critical_date_id,
        tenant_id=auth.tenant_id,
        deal_id=deal.id,
        label="Deal critical date",
    )
    summary = f"Removed {row.label or row.date_type}"
    await session.delete(row)
    await _record_deal_activity(
        session,
        auth=auth,
        deal=deal,
        action="deal.critical_date_removed",
        professional_summary=summary,
    )
    await session.commit()


@router.get(
    "/deals/{deal_id}/activity",
    response_model=DealActivityResponse,
    include_in_schema=False,
)
async def get_deal_activity(
    deal_id: str,
    object_type: str | None = Query(None, max_length=64),
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session)
    events = await _compose_deal_activity(
        session,
        tenant_id=auth.tenant_id,
        deal=deal,
    )
    if object_type:
        events = [row for row in events if row["object_type"] == object_type]
    total = len(events)
    page = events[offset : offset + limit]
    return {
        "deal_id": deal.id,
        "count": len(page),
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(page) < total,
        "events": page,
    }


@router.patch(
    "/deals/{deal_id}",
    response_model=DealUpdateResponse,
    include_in_schema=False,
)
async def update_deal(
    deal_id: str,
    body: DealUpdate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    await session.refresh(row, with_for_update=True)
    revision = row.updated_at
    if revision.tzinfo is None:
        revision = revision.replace(tzinfo=UTC)
    if revision != body.expected_updated_at:
        raise HTTPException(409, "This Deal changed after it was opened. Reload before saving your correction.")
    changes = body.model_dump(exclude_unset=True, exclude={"expected_updated_at"})
    if not changes:
        raise HTTPException(422, "No Deal correction was supplied")
    previous = {
        "name": row.name,
        "stage": row.stage,
        "status": row.status,
        "assigned_user_id": row.assigned_user_id,
    }
    if changes.get("currency"):
        changes["currency"] = changes["currency"].upper()
    if "stage" in changes and changes["stage"] is not None:
        try:
            assert_known_deal_stage(row.deal_type, changes["stage"])
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    if "headline_amount_type" in changes:
        try:
            assert_known_headline_amount_type(
                row.deal_type,
                changes["headline_amount_type"],
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    if changes.get("target_price") is not None:
        if row.deal_type != "acquisition":
            raise HTTPException(
                422,
                "target_price is deprecated and valid only for acquisition Deals",
            )
        changes.setdefault("headline_amount", changes["target_price"])
        changes.setdefault("headline_amount_type", "proposed_purchase_price")
    resulting_amount = changes.get("headline_amount", row.headline_amount)
    resulting_amount_type = changes.get(
        "headline_amount_type",
        row.headline_amount_type,
    )
    if resulting_amount is not None and resulting_amount_type is None:
        raise HTTPException(
            422,
            "headline_amount requires a transaction-specific headline_amount_type",
        )
    resulting_currency = changes.get("currency", row.currency)
    if resulting_amount is not None and resulting_currency == "XXX":
        raise HTTPException(
            422,
            "Establish Deal currency before recording a headline amount",
        )
    if row.deal_type == "acquisition" and "headline_amount" in changes:
        changes["target_price"] = changes["headline_amount"]
    if "assigned_user_id" in changes and changes["assigned_user_id"] is not None:
        await _require_active_workspace_user(
            session,
            tenant_id=auth.tenant_id,
            workspace_id=row.workspace_id,
            user_id=changes["assigned_user_id"],
            message="Deal owner must be an active member of this workspace",
        )

    current_metadata = dict(row.metadata_ or {})
    internal_lifecycle = dict(current_metadata.get("_cyrenza_lifecycle") or {})
    if "metadata" in changes:
        row.metadata_ = dict(changes.pop("metadata") or {})
        row.metadata_.pop("_context_establishment",None)
        if current_metadata.get("_context_establishment"):
            row.metadata_["_context_establishment"]=current_metadata["_context_establishment"]
        if internal_lifecycle:
            row.metadata_["_cyrenza_lifecycle"] = internal_lifecycle

    requested_status = changes.get("status") if "status" in changes else None
    if requested_status == "archived" and row.status != "archived":
        metadata = dict(row.metadata_ or current_metadata)
        lifecycle = dict(metadata.get("_cyrenza_lifecycle") or {})
        lifecycle["status_before_archive"] = row.status
        metadata["_cyrenza_lifecycle"] = lifecycle
        row.metadata_ = metadata
    elif row.status == "archived" and requested_status == "active":
        metadata = dict(row.metadata_ or current_metadata)
        lifecycle = dict(metadata.get("_cyrenza_lifecycle") or {})
        restored_status = str(lifecycle.pop("status_before_archive", "active"))
        changes["status"] = restored_status if restored_status in {"active", "on_hold", "completed"} else "active"
        if lifecycle:
            metadata["_cyrenza_lifecycle"] = lifecycle
        else:
            metadata.pop("_cyrenza_lifecycle", None)
        row.metadata_ = metadata

    if "stage" in changes and "status" not in changes and row.status != "archived":
        terminal = changes["stage"] in DEAL_TERMINAL_STAGES[row.deal_type]
        if terminal:
            changes["status"] = "completed"
        elif row.status == "completed":
            changes["status"] = "active"

    for field_name, value in changes.items():
        setattr(row, field_name, value)

    changed_fields = {
        key: {"from": _activity_value(previous.get(key)), "to": _activity_value(getattr(row, key))}
        for key in previous
        if previous[key] != getattr(row, key)
    }
    activity_action, activity_summary = _deal_update_activity(
        row=row,
        previous=previous,
        changed_fields=changed_fields,
    )
    session.add(
        ActivityLogRow(
            tenant_id=auth.tenant_id,
            actor_id=auth.user_id,
            actor_email=auth.email,
            action=activity_action,
            resource_type="deal",
            resource_id=row.id,
            details={
                "professional_summary": activity_summary,
                "changes": changed_fields,
            },
        )
    )
    await session.commit()
    await session.refresh(row)
    member = await require_workspace_member(
        row.workspace_id,
        auth,
        session,
        min_role="editor",
    )
    return {
        "deal": _serialize_deal(row),
        "capabilities": _serialize_deal_capabilities(member, row.deal_type),
    }


@router.delete(
    "/deals/{deal_id}",
    status_code=204,
    include_in_schema=False,
)
async def delete_empty_deal(
    deal_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> None:
    """Delete only an archived, substantively empty mistaken Deal record.

    Evidence, accepted results, analysis, diligence or Decision history makes
    a Deal part of the firm's professional record.  Those Deals are retained
    and archived rather than cascade-deleted.
    """

    row = await _load_deal_or_404(deal_id, auth, session, min_role="admin")
    await session.refresh(row,with_for_update=True)
    if row.status != "archived":
        raise HTTPException(409, "Archive the Deal before deleting it")
    dependency_models: dict[str, Any] = {
        "evidence": DealDocumentRow,
        "professional_work": ProfessionalWorkRow,
        "tabular_tables": TabularTableRow,
        "underwriting": DealUnderwritingRunRow,
        "diligence": DealDiligenceIssueRow,
        "variances": DealVarianceRow,
        "decisions": DealDecisionPackageRow,
    }
    blockers: dict[str, int] = {}
    for label, model in dependency_models.items():
        count = int(
            await session.scalar(
                select(func.count())
                .select_from(model)
                .where(
                    model.tenant_id == auth.tenant_id,
                    (
                        model.deal_context_id == row.id
                        if model is ProfessionalWorkRow
                        else model.deal_id == row.id
                    ),
                )
            )
            or 0
        )
        if count:
            blockers[label] = count
    authority_work_count = int(
        await session.scalar(
            select(func.count(func.distinct(ProfessionalWorkRow.id)))
            .select_from(ProfessionalWorkRow)
            .outerjoin(
                ProfessionalWorkSubjectRow,
                ProfessionalWorkSubjectRow.professional_work_id == ProfessionalWorkRow.id,
            )
            .where(
                ProfessionalWorkRow.tenant_id == auth.tenant_id,
                or_(
                    ProfessionalWorkRow.deal_context_id == row.id,
                    ProfessionalWorkSubjectRow.deal_id == row.id,
                ),
            )
        )
        or 0
    )
    if authority_work_count:
        blockers["professional_work"] = max(
            blockers.get("professional_work", 0),
            authority_work_count,
        )
    from cyrenza.models import Base
    # A static list must not miss newly introduced provenance or output links.
    # Only display metadata and the Deal's direct Property relationship are
    # disposable with an otherwise empty context.
    disposable={"deal_origins","deal_participants","deal_critical_dates","deal_property_links"}
    for table in Base.metadata.tables.values():
        if table.name in disposable:
            continue
        for foreign_key in table.foreign_keys:
            if foreign_key.column.table.name!="deals":
                continue
            query=select(foreign_key.parent).where(foreign_key.parent==row.id).limit(1)
            if "tenant_id" in table.c:
                query=query.where(table.c.tenant_id==auth.tenant_id)
            if await session.scalar(query) is not None:
                label="professional_work" if table.name.startswith("professional_work") else table.name
                blockers[label]=max(blockers.get(label,0),1)
    if blockers:
        raise HTTPException(
            409,
            detail={
                "message": "This Deal is part of the firm's professional record and must remain archived",
                "blocking_records": blockers,
            },
        )
    session.add(
        ActivityLogRow(
            tenant_id=auth.tenant_id,
            actor_id=auth.user_id,
            actor_email=auth.email,
            action="deal.deleted",
            resource_type="deal",
            resource_id=row.id,
            details={"name": row.name, "deal_type": row.deal_type},
            immutable=True,
        )
    )
    await session.delete(row)
    await session.commit()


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
        deal.workspace_id,
        auth,
        session,
        min_role="editor",
    )
    metadata = dict(body.metadata or {})
    from cyrenza.vault.acl import authorized_vault_file

    vault_source = await authorized_vault_file(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        file_id=body.vault_file_id,
        db=session,
        latest_only=False,
        tenant_role=auth.role,
    )
    if vault_source is None or vault_source.workspace_id != deal.workspace_id:
        raise HTTPException(404, "Vault file not found")
    document_kind: str
    if body.document_kind is None:
        from cyrenza.cre.document_classification import classify_cre_document

        predictions = classify_cre_document(filename=vault_source.filename, text="")
        top = predictions[0]
        document_kind = top.document_kind
        metadata["document_classification"] = {
            "source": "automatic_filename",
            "predictions": [prediction.to_dict() for prediction in predictions],
            "requires_confirmation": top.document_kind == "other" or top.confidence < 0.82,
            "confirmed": False,
        }
    else:
        document_kind = body.document_kind
        metadata["document_classification"] = {
            **dict(metadata.get("document_classification") or {}),
            "source": "user",
            "confirmed": True,
        }
    try:
        row, vault_file = await link_vault_file_to_deal(
            session,
            deal=deal,
            vault_file_id=body.vault_file_id,
            document_kind=document_kind,
            linked_by_user_id=auth.user_id,
            linked_by_tenant_role=auth.role,
            source_party=body.source_party,
            as_of_date=body.as_of_date,
            effective_date=body.effective_date,
            is_primary=body.is_primary,
            metadata=metadata,
        )
    except DealDocumentTargetNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except DealDocumentConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    processing_run = await enqueue_ready_deal_document(
        session,
        document=row,
        vault_file=vault_file,
    )
    await session.commit()
    await session.refresh(row)
    if processing_run is not None:
        schedule_deal_document_ingestion(
            row,
            vault_file,
            run_id=processing_run.id,
        )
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


@router.get(
    "/deals/{deal_id}/deal-room",
    response_model=DealRoomResponse,
    include_in_schema=False,
)
async def get_deal_room(
    deal_id: str,
    q: str | None = Query(None, min_length=2, max_length=160),
    evidence_state: Literal[
        "ready",
        "processing",
        "needs_attention",
        "failed",
        "unsupported",
    ]
    | None = Query(None),
    document_kind: DocumentKind | None = Query(None),
    professional_work_id: str | None = Query(None, max_length=36),
    source_party: str | None = Query(None, max_length=160),
    relevance: Literal["relevant", "irrelevant", "unreviewed"] | None = Query(None),
    authority: Literal[
        "current",
        "superseded",
        "amendment",
        "draft",
        "executed",
        "not_established",
    ]
    | None = Query(None),
    effective_from: date | None = Query(None),
    effective_to: date | None = Query(None),
    added_from: date | None = Query(None),
    added_to: date | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Compose the Deal-scoped evidence truth used by the permanent Deal Room."""
    if effective_from and effective_to and effective_from > effective_to:
        raise HTTPException(422, "effective_from cannot exceed effective_to")
    if added_from and added_to and added_from > added_to:
        raise HTTPException(422, "added_from cannot exceed added_to")
    deal = await _load_deal_or_404(deal_id, auth, session)
    member = await require_workspace_member(
        deal.workspace_id,
        auth,
        session,
        min_role="viewer",
    )
    stmt = (
        select(DealDocumentRow, VaultFileRow)
        .join(
            VaultFileRow,
            VaultFileRow.id == DealDocumentRow.vault_file_id,
        )
        .where(
            DealDocumentRow.tenant_id == auth.tenant_id,
            DealDocumentRow.deal_id == deal.id,
        )
    )
    if document_kind:
        stmt = stmt.where(DealDocumentRow.document_kind == document_kind)
    if source_party:
        stmt = stmt.where(DealDocumentRow.source_party.ilike(f"%{source_party}%"))
    if relevance:
        stmt = stmt.where(DealDocumentRow.relevance_status == relevance)
    if effective_from:
        stmt = stmt.where(
            func.coalesce(
                DealDocumentRow.effective_date,
                DealDocumentRow.as_of_date,
            )
            >= effective_from
        )
    if effective_to:
        stmt = stmt.where(
            func.coalesce(
                DealDocumentRow.effective_date,
                DealDocumentRow.as_of_date,
            )
            <= effective_to
        )
    if added_from:
        stmt = stmt.where(func.date(DealDocumentRow.created_at) >= added_from)
    if added_to:
        stmt = stmt.where(func.date(DealDocumentRow.created_at) <= added_to)
    if q:
        search = f"%{q}%"
        stmt = stmt.where(
            or_(
                VaultFileRow.filename.ilike(search),
                DealDocumentRow.source_party.ilike(search),
                DealDocumentRow.document_kind.ilike(search),
            )
        )
    document_rows = await fetch_deal_room_document_rows(
        session,
        stmt.order_by(DealDocumentRow.updated_at.desc()),
    )
    composed = await _compose_deal_room_items(
        session,
        tenant_id=auth.tenant_id,
        deal_id=deal.id,
        document_rows=document_rows,
        current_user_id=auth.user_id,
    )
    if professional_work_id:
        composed = [item for item in composed if professional_work_id in item["professional_work_ids"]]
    if evidence_state:
        composed = [item for item in composed if item["evidence_state"] == evidence_state]
    if authority:
        composed = [item for item in composed if item["authority_state"] == authority]
    total = len(composed)
    page = composed[offset : offset + limit]
    return {
        "deal_id": deal.id,
        "count": len(page),
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(page) < total,
        "evidence": page,
        "available_filters": {
            "document_kind": sorted({row.document_kind for row, _file in document_rows}),
            "source_party": sorted({row.source_party for row, _file in document_rows if row.source_party}),
            "evidence_state": sorted({item["evidence_state"] for item in composed}),
            "authority_state": sorted({item["authority_state"] for item in composed}),
            "professional_work_id": sorted({value for item in composed for value in item["professional_work_ids"]}),
        },
        "capabilities": _serialize_deal_capabilities(member, deal.deal_type),
        "provenance": {
            "deal_id": deal.id,
            "canonical_source": "vault",
            "evidence_contract": "deal_room_v1",
        },
    }


@router.patch(
    "/deals/{deal_id}/documents/{document_id}",
    response_model=DealDocumentEnvelope,
    include_in_schema=False,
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
    if row is None or row.tenant_id != auth.tenant_id or row.deal_id != deal.id:
        raise HTTPException(404, "Deal document not found")
    old_kind = row.document_kind
    old_relevance = row.relevance_status
    changes = body.model_dump(exclude_unset=True)
    classification_confirmed = changes.pop("classification_confirmed", None)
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
    relevance_changed = row.relevance_status != old_relevance
    if relevance_changed:
        row.relevance_reviewed_by_user_id = auth.user_id
        row.relevance_reviewed_at = datetime.now(UTC)
    if classification_confirmed is not None or new_kind != old_kind:
        metadata = dict(row.metadata_ or {})
        classification = dict(metadata.get("document_classification") or {})
        classification.update(
            {
                "confirmed": (classification_confirmed if classification_confirmed is not None else True),
                "source": "user",
            }
        )
        metadata["document_classification"] = classification
        row.metadata_ = metadata
    if new_kind != old_kind or relevance_changed:
        await clear_deal_document_extraction(session, document_id=row.id)
        if row.relevance_status == "irrelevant":
            row.extraction_status = "not_applicable"
        else:
            row.extraction_status = "pending"
        row.review_status = "unreviewed"
        metadata = dict(row.metadata_ or {})
        metadata.pop("cre_extraction_error", None)
        metadata.pop("cre_native_table_mappings", None)
        metadata.pop("cre_native_table_mapping_ids", None)
        metadata.pop("cre_native_table_counts", None)
        metadata.pop("cre_header_mapping_source", None)
        metadata.pop("cre_header_mapping_id", None)
        metadata.pop("cre_extraction_coverage", None)
        metadata.pop("cre_extraction_run_id", None)
        row.metadata_ = metadata
    vault_file = await session.get(VaultFileRow, row.vault_file_id)
    if vault_file is None:
        raise HTTPException(409, "Canonical Vault file no longer exists")
    processing_run = None
    if new_kind != old_kind or relevance_changed:
        processing_run = await enqueue_ready_deal_document(
            session,
            document=row,
            vault_file=vault_file,
            force=True,
        )
    await session.commit()
    await session.refresh(row)
    if processing_run is not None:
        schedule_deal_document_ingestion(
            row,
            vault_file,
            run_id=processing_run.id,
        )
    return {"document": _serialize_deal_document(row, vault_file)}


@router.delete(
    "/deals/{deal_id}/documents/{document_id}",
    status_code=204,
    include_in_schema=False,
)
async def unlink_deal_document(
    deal_id: str,
    document_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> None:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    row = await session.get(DealDocumentRow, document_id)
    if row is None or row.tenant_id != auth.tenant_id or row.deal_id != deal.id:
        raise HTTPException(404, "Deal document not found")
    await clear_deal_document_extraction(session, document_id=row.id)
    vault_file = await session.get(VaultFileRow, row.vault_file_id)
    await session.delete(row)
    await session.flush()
    if vault_file is not None:
        from cyrenza.cre.deal_documents import sync_vault_file_deal_scope

        await sync_vault_file_deal_scope(session, vault_file=vault_file)
    await session.commit()


@router.get(
    "/deals/{deal_id}/variances",
    response_model=DealVarianceListResponse,
    include_in_schema=False,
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
        stmt = stmt.where(
            or_(
                DealVarianceRow.canonical_key.ilike(search),
                DealVarianceRow.left_label.ilike(search),
                DealVarianceRow.right_label.ilike(search),
                DealVarianceRow.resolution.ilike(search),
            )
        )
    total = int(
        await session.scalar(
            select(func.count()).select_from(stmt.order_by(None).subquery()),
        )
        or 0
    )
    rows = list(
        (await session.scalars(stmt.order_by(DealVarianceRow.created_at.desc()).offset(offset).limit(limit))).all()
    )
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
    include_in_schema=False,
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
        session,
        deal=deal,
        created_by_user_id=auth.user_id,
    )
    await session.commit()
    await session.refresh(row)
    return {"variance": _serialize_variance(row)}


@router.post(
    "/deals/{deal_id}/diligence/issues",
    status_code=201,
    response_model=DiligenceIssueEnvelope,
    include_in_schema=False,
)
async def create_diligence_issue(
    deal_id: str,
    body: DiligenceIssueCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    member = await require_workspace_member(
        deal.workspace_id,
        auth,
        session,
        min_role="editor",
    )
    await _validate_issue_owner(
        body.owner_user_id,
        deal.workspace_id,
        auth,
        session,
    )
    payload = body.model_dump()
    professional_work_id = payload.pop("professional_work_id", None)
    from cyrenza.cre.professional_work import ensure_deal_production_work

    try:
        work = await ensure_deal_production_work(
            session,
            deal=deal,
            user_id=auth.user_id,
            professional_work_id=professional_work_id,
            assignment_type="diligence_review",
            title=body.title,
            purpose=body.description,
            expected_outputs=["material diligence findings"],
        )
    except ProfessionalWorkNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ProfessionalWorkConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    row = DealDiligenceIssueRow(
        tenant_id=auth.tenant_id,
        workspace_id=deal.workspace_id,
        professional_work_id=work.id,
        deal_id=deal.id,
        created_by_user_id=auth.user_id,
        **payload,
    )
    session.add(row)
    await session.flush()
    await attach_component(
        session,
        work=work,
        component_type="diligence_issue",
        component_id=row.id,
        role="finding",
        user_id=auth.user_id,
    )
    await session.commit()
    await session.refresh(row)
    owner = await session.get(UserRow, row.owner_user_id) if row.owner_user_id else None
    return {"issue": _serialize_issue(row, member=member, owner=owner)}


@router.get(
    "/deals/{deal_id}/diligence/issues",
    response_model=DiligenceIssueListResponse,
    include_in_schema=False,
)
async def list_diligence_issues(
    deal_id: str,
    status: Literal[
        "open",
        "in_review",
        "resolved",
        "dismissed",
        "accepted_risk",
    ]
    | None = Query(None),
    severity: Literal["critical", "high", "medium", "low"] | None = Query(None),
    category: str | None = Query(None, max_length=48),
    owner_user_id: str | None = Query(None, max_length=36),
    blocking: bool | None = Query(None),
    needs_my_action: bool = Query(False),
    professional_work_id: str | None = Query(None, max_length=36),
    source_document_id: str | None = Query(None, max_length=36),
    has_economic_impact: bool | None = Query(None),
    q: str | None = Query(None, min_length=2, max_length=120),
    due_before: date | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session)
    member = await require_workspace_member(
        deal.workspace_id,
        auth,
        session,
        min_role="viewer",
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
    if blocking is True:
        stmt = stmt.where(DealDiligenceIssueRow.severity.in_({"critical", "high"}))
    elif blocking is False:
        stmt = stmt.where(DealDiligenceIssueRow.severity.in_({"medium", "low"}))
    if needs_my_action:
        stmt = stmt.where(
            DealDiligenceIssueRow.owner_user_id == auth.user_id,
            DealDiligenceIssueRow.status.in_({"open", "in_review"}),
        )
    if professional_work_id:
        stmt = stmt.where(
            select(ProfessionalWorkComponentRow.id)
            .where(
                ProfessionalWorkComponentRow.tenant_id == auth.tenant_id,
                ProfessionalWorkComponentRow.professional_work_id == professional_work_id,
                ProfessionalWorkComponentRow.component_type == "diligence_issue",
                ProfessionalWorkComponentRow.diligence_issue_id == DealDiligenceIssueRow.id,
            )
            .correlate(DealDiligenceIssueRow)
            .exists()
        )
    if source_document_id:
        stmt = stmt.where(
            select(DealVarianceRow.id)
            .where(
                DealVarianceRow.tenant_id == auth.tenant_id,
                DealVarianceRow.id == DealDiligenceIssueRow.source_variance_id,
                DealVarianceRow.source_document_id == source_document_id,
            )
            .correlate(DealDiligenceIssueRow)
            .exists()
        )
    if has_economic_impact is True:
        stmt = stmt.where(DealDiligenceIssueRow.impact.is_not(None))
    elif has_economic_impact is False:
        stmt = stmt.where(DealDiligenceIssueRow.impact.is_(None))
    if due_before:
        stmt = stmt.where(DealDiligenceIssueRow.due_date <= due_before)
    if q:
        search = f"%{q}%"
        stmt = stmt.where(
            or_(
                DealDiligenceIssueRow.title.ilike(search),
                DealDiligenceIssueRow.description.ilike(search),
                DealDiligenceIssueRow.impact.ilike(search),
                DealDiligenceIssueRow.recommendation.ilike(search),
            )
        )
    total = int(
        await session.scalar(
            select(func.count()).select_from(stmt.order_by(None).subquery()),
        )
        or 0
    )
    rows = list(
        (
            await session.scalars(
                stmt.order_by(
                    DealDiligenceIssueRow.status,
                    DealDiligenceIssueRow.created_at.desc(),
                )
                .offset(offset)
                .limit(limit)
            )
        ).all()
    )
    owner_ids = {row.owner_user_id for row in rows if row.owner_user_id}
    owners = (
        list(
            (
                await session.scalars(
                    select(UserRow).where(
                        UserRow.tenant_id == auth.tenant_id,
                        UserRow.id.in_(owner_ids),
                    ),
                )
            ).all()
        )
        if owner_ids
        else []
    )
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
    include_in_schema=False,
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
        deal.workspace_id,
        auth,
        session,
        min_role="editor",
    )
    row = await session.get(DealDiligenceIssueRow, issue_id)
    if row is None or row.tenant_id != auth.tenant_id or row.deal_id != deal.id:
        raise HTTPException(404, "Diligence issue not found")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("status") == "accepted_risk":
        await require_workspace_member(
            deal.workspace_id,
            auth,
            session,
            min_role="admin",
        )
    await _validate_issue_owner(
        changes.get("owner_user_id"),
        deal.workspace_id,
        auth,
        session,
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
    include_in_schema=False,
)
async def sync_diligence_issues(
    deal_id: str,
    professional_work_id: str | None = Query(None, max_length=36),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    changed = await sync_material_variance_issues(
        session,
        deal=deal,
        created_by_user_id=auth.user_id,
        professional_work_id=professional_work_id,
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
    return await require_deal_access(
        deal_id=deal_id,
        auth=auth,
        session=session,
        min_role=min_role,
    )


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
    by_id = (
        {
            row.id: row
            for row in list(
                (
                    await session.scalars(
                        select(PropertyRow).where(
                            PropertyRow.id.in_([link.property_id for link in links]),
                        )
                    )
                ).all()
            )
        }
        if links
        else {}
    )
    return [by_id[link.property_id] for link in links if link.property_id in by_id]


async def _require_active_workspace_user(
    session,
    *,
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    message: str,
) -> UserRow:
    user = await session.get(UserRow, user_id)
    workspace = await session.get(WorkspaceRow, workspace_id)
    membership = await session.scalar(
        select(WorkspaceMemberRow).where(
            WorkspaceMemberRow.tenant_id == tenant_id,
            WorkspaceMemberRow.workspace_id == workspace_id,
            WorkspaceMemberRow.user_id == user_id,
        )
    )
    if (
        user is None
        or user.tenant_id != tenant_id
        or user.status != "active"
        or (membership is None and getattr(workspace, "owner_id", None) != user_id)
    ):
        raise HTTPException(422, message)
    return user


async def _deal_child_or_404(
    session,
    *,
    model: Any,
    row_id: str,
    tenant_id: str,
    deal_id: str,
    label: str,
) -> Any:
    row = await session.get(model, row_id)
    if row is None or row.tenant_id != tenant_id or row.deal_id != deal_id:
        raise HTTPException(404, f"{label} not found")
    return row


async def _record_deal_activity(
    session,
    *,
    auth: AuthContext,
    deal: DealRow,
    action: str,
    professional_summary: str,
    details: dict[str, Any] | None = None,
) -> None:
    session.add(
        ActivityLogRow(
            tenant_id=auth.tenant_id,
            actor_id=auth.user_id,
            actor_email=auth.email,
            action=action,
            resource_type="deal",
            resource_id=deal.id,
            details={
                "professional_summary": professional_summary,
                **dict(details or {}),
            },
        )
    )


async def _deal_context_envelope(
    session,
    *,
    auth: AuthContext,
    deal: DealRow,
) -> dict[str, Any]:
    member = await require_workspace_member(
        deal.workspace_id,
        auth,
        session,
        min_role="viewer",
    )
    return {
        "deal_id": deal.id,
        "commercial_context": await _deal_commercial_context(
            session,
            deal=deal,
            auth=auth,
        ),
        "capabilities": _serialize_deal_capabilities(member, deal.deal_type),
    }


def _activity_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (date, datetime, Decimal)):
        return str(value)
    return str(value)


def _deal_update_activity(
    *,
    row: DealRow,
    previous: dict[str, Any],
    changed_fields: dict[str, Any],
) -> tuple[str, str]:
    if previous["stage"] != row.stage:
        return "deal.stage_changed", f"Moved Deal to {row.stage.replace('_', ' ')}"
    if previous["status"] != row.status:
        if row.status == "archived":
            return "deal.archived", f"Archived {row.name}"
        if previous["status"] == "archived":
            return "deal.restored", f"Restored {row.name} to {row.status}"
        return "deal.status_changed", f"Changed Deal status to {row.status}"
    if previous["assigned_user_id"] != row.assigned_user_id:
        return "deal.owner_changed", "Changed Deal owner"
    if previous["name"] != row.name:
        return "deal.renamed", f"Renamed Deal to {row.name}"
    return "deal.updated", (
        f"Updated {row.name}" if changed_fields else f"Reviewed {row.name} without changing its record"
    )


def _public_deal_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
    return {key: value for key, value in dict(metadata or {}).items() if key not in {"_cyrenza_lifecycle","_context_establishment"}}


async def _deal_commercial_context(
    session,
    *,
    deal: DealRow,
    auth: AuthContext,
) -> dict[str, Any]:
    origin = await session.scalar(
        select(DealOriginRow).where(
            DealOriginRow.tenant_id == auth.tenant_id,
            DealOriginRow.deal_id == deal.id,
        )
    )
    participants = list(
        (
            await session.scalars(
                select(DealParticipantRow)
                .where(
                    DealParticipantRow.tenant_id == auth.tenant_id,
                    DealParticipantRow.deal_id == deal.id,
                )
                .order_by(DealParticipantRow.position, DealParticipantRow.created_at)
            )
        ).all()
    )
    critical_dates = list(
        (
            await session.scalars(
                select(DealCriticalDateRow)
                .where(
                    DealCriticalDateRow.tenant_id == auth.tenant_id,
                    DealCriticalDateRow.deal_id == deal.id,
                )
                .order_by(DealCriticalDateRow.date_value, DealCriticalDateRow.position)
            )
        ).all()
    )
    return {
        "origin": {
            "origin_id": origin.id,
            "channel": origin.channel,
            "relationship": origin.relationship,
            "reference": origin.reference,
        }
        if origin
        else None,
        "participants": [
            {
                "participant_id": row.id,
                "role": row.role,
                "name": row.name,
                "position": row.position,
            }
            for row in participants
        ],
        "critical_dates": [
            {
                "critical_date_id": row.id,
                "date_type": row.date_type,
                "date": row.date_value,
                "label": row.label,
                "position": row.position,
            }
            for row in critical_dates
        ],
        "attention": await deal_attention_items(
            session,
            tenant_id=auth.tenant_id,
            deal_id=deal.id,
            current_user_id=auth.user_id,
        ),
    }


async def _compose_deal_room_items(
    session,
    *,
    tenant_id: str,
    deal_id: str,
    document_rows: list[tuple[DealDocumentRow, VaultFileRow]],
    current_user_id: str,
) -> list[dict[str, Any]]:
    document_ids = [row.id for row, _file in document_rows]
    if not document_ids:
        return []
    relationships = list(
        (
            await session.scalars(
                select(DealDocumentRelationshipRow).where(
                    DealDocumentRelationshipRow.tenant_id == tenant_id,
                    DealDocumentRelationshipRow.deal_id == deal_id,
                    DealDocumentRelationshipRow.status.in_({"proposed", "confirmed"}),
                )
            )
        ).all()
    )
    relations_by_document: dict[str, list[DealDocumentRelationshipRow]] = {value: [] for value in document_ids}
    for relation in relationships:
        relations_by_document.setdefault(relation.from_document_id, []).append(relation)
        relations_by_document.setdefault(relation.to_document_id, []).append(relation)

    evidence_links = list(
        (
            await session.scalars(
                select(ProfessionalWorkEvidenceRow).where(
                    ProfessionalWorkEvidenceRow.tenant_id == tenant_id,
                    ProfessionalWorkEvidenceRow.vault_file_id.in_(
                        [file_row.id for _document, file_row in document_rows],
                    ),
                )
            )
        ).all()
    )
    document_by_file = {
        file_row.id: document.id for document, file_row in document_rows
    }
    work_by_document: dict[str, list[str]] = {value: [] for value in document_ids}
    for evidence in evidence_links:
        document_id = document_by_file.get(evidence.vault_file_id)
        if document_id:
            work_by_document[document_id].append(evidence.professional_work_id)

    decision_packages = list(
        (
            await session.scalars(
                select(DealDecisionPackageRow).where(
                    DealDecisionPackageRow.tenant_id == tenant_id,
                    DealDecisionPackageRow.deal_id == deal_id,
                )
            )
        ).all()
    )
    decisions_by_document: dict[str, list[str]] = {value: [] for value in document_ids}
    for package in decision_packages:
        for document_id in package.supporting_deal_document_ids or []:
            if document_id in decisions_by_document:
                decisions_by_document[document_id].append(package.id)

    interpretation_runs = list(
        (
            await session.scalars(
                select(DealDocumentInterpretationRunRow)
                .where(
                    DealDocumentInterpretationRunRow.tenant_id == tenant_id,
                    DealDocumentInterpretationRunRow.deal_document_id.in_(document_ids),
                )
                .order_by(
                    DealDocumentInterpretationRunRow.deal_document_id,
                    DealDocumentInterpretationRunRow.created_at.desc(),
                ),
            )
        ).all()
    )
    latest_run: dict[str, DealDocumentInterpretationRunRow] = {}
    for run in interpretation_runs:
        latest_run.setdefault(run.deal_document_id, run)

    fact_rows = await fetch_grouped_candidate_fact_counts(
        session,
        select(
            DocumentCandidateFactRow.deal_document_id,
            DocumentCandidateFactRow.admission_status,
            func.count(DocumentCandidateFactRow.id),
        )
        .where(
            DocumentCandidateFactRow.tenant_id == tenant_id,
            DocumentCandidateFactRow.deal_document_id.in_(document_ids),
        )
        .group_by(
            DocumentCandidateFactRow.deal_document_id,
            DocumentCandidateFactRow.admission_status,
        ),
    )
    fact_counts: dict[str, dict[str, int]] = {value: {} for value in document_ids}
    for document_id, admission_status, count in fact_rows:
        fact_counts[document_id][admission_status] = int(count or 0)

    all_attention = await deal_attention_items(
        session,
        tenant_id=tenant_id,
        deal_id=deal_id,
        current_user_id=current_user_id,
    )
    attention_by_document: dict[str, list[dict[str, Any]]] = {value: [] for value in document_ids}
    for attention in all_attention:
        supporting_document_id = (attention.get("supporting_source") or {}).get(
            "deal_document_id",
        )
        if attention["object_type"] == "document":
            supporting_document_id = attention["object_id"]
        if supporting_document_id in attention_by_document:
            attention_by_document[supporting_document_id].append(attention)

    items: list[dict[str, Any]] = []
    for document, vault_file in document_rows:
        current_relations = relations_by_document.get(document.id, [])
        authority_state = _document_authority_state(document, current_relations)
        run = latest_run.get(document.id)
        counts = fact_counts.get(document.id, {})
        unresolved = sum(value for key, value in counts.items() if key not in {"admitted", "rejected"})
        state = _document_evidence_state(
            document,
            run=run,
            unresolved_candidate_count=unresolved,
            relationships=current_relations,
        )
        items.append(
            {
                "document": _serialize_deal_document(document, vault_file),
                "evidence_state": state,
                "authority_state": authority_state,
                "current_relationships": [
                    {
                        "relationship_id": relation.id,
                        "from_document_id": relation.from_document_id,
                        "to_document_id": relation.to_document_id,
                        "relationship_type": relation.relationship_type,
                        "status": relation.status,
                        "effective_date": relation.effective_date,
                        "rationale": relation.rationale,
                    }
                    for relation in current_relations
                ],
                "professional_work_ids": sorted(set(work_by_document.get(document.id, []))),
                "decision_package_ids": sorted(set(decisions_by_document.get(document.id, []))),
                "admitted_fact_count": int(counts.get("admitted", 0)),
                "unresolved_candidate_count": unresolved,
                "latest_interpretation": {
                    "interpretation_run_id": run.id,
                    "status": run.status,
                    "outcome": run.outcome,
                    "classification_requires_confirmation": run.classification_requires_confirmation,
                    "evidence_contract_kind": run.evidence_contract_kind,
                    "evidence_contract_version": run.evidence_contract_version,
                    "error": run.error,
                    "started_at": run.started_at,
                    "completed_at": run.completed_at,
                }
                if run
                else None,
                "attention": attention_by_document.get(document.id, []),
            }
        )
    return items


def _document_authority_state(
    document: DealDocumentRow,
    relationships: list[DealDocumentRelationshipRow],
) -> str:
    confirmed = [row for row in relationships if row.status == "confirmed"]
    if any(
        row.to_document_id == document.id and row.relationship_type in {"supersedes", "restates"} for row in confirmed
    ):
        return "superseded"
    if document.document_kind in {"lease_amendment", "modification_proposal"} or any(
        row.from_document_id == document.id and row.relationship_type in {"amends", "proposes_modification_to"}
        for row in confirmed
    ):
        return "amendment"
    authority = str((document.metadata_ or {}).get("document_authority") or "").lower()
    if authority in {"draft", "executed"}:
        return authority
    if document.is_primary and not any(row.status == "proposed" for row in relationships):
        return "current"
    return "not_established"


def _document_evidence_state(
    document: DealDocumentRow,
    *,
    run: DealDocumentInterpretationRunRow | None,
    unresolved_candidate_count: int,
    relationships: list[DealDocumentRelationshipRow],
) -> str:
    if document.extraction_status in {"failed", "error"} or (run is not None and run.status == "failed"):
        return "failed"
    if document.extraction_status in {"unsupported", "not_supported"}:
        return "unsupported"
    if document.extraction_status in {"pending", "processing", "queued", "retrying"} or (
        run is not None and run.status in {"queued", "processing", "retrying"}
    ):
        return "processing"
    if (
        document.review_status not in {"approved", "corrected", "system_validated"}
        or unresolved_candidate_count > 0
        or any(row.status == "proposed" for row in relationships)
    ):
        return "needs_attention"
    return "ready"


async def _compose_deal_activity(
    session,
    *,
    tenant_id: str,
    deal: DealRow,
) -> list[dict[str, Any]]:
    events = [
        {
            "event_id": f"deal:{deal.id}:created",
            "event_type": "deal_created",
            "occurred_at": deal.created_at,
            "actor_user_id": deal.created_by_user_id,
            "object_type": "deal",
            "object_id": deal.id,
            "professional_summary": f"Created {deal.name}",
            "detail": {"deal_type": deal.deal_type, "stage": deal.stage},
        }
    ]

    record_events = list(
        (
            await session.scalars(
                select(ActivityLogRow).where(
                    ActivityLogRow.tenant_id == tenant_id,
                    ActivityLogRow.resource_type == "deal",
                    ActivityLogRow.resource_id == deal.id,
                    ActivityLogRow.action.like("deal.%"),
                    ActivityLogRow.archived_at.is_(None),
                )
            )
        ).all()
    )
    events.extend(
        {
            "event_id": f"deal-activity:{row.id}",
            "event_type": row.action.replace(".", "_"),
            "occurred_at": row.created_at,
            "actor_user_id": row.actor_id,
            "object_type": "deal",
            "object_id": deal.id,
            "professional_summary": str(
                (row.details or {}).get("professional_summary") or row.action.replace(".", " ")
            ),
            "detail": row.details or {},
        }
        for row in record_events
        if row.action != "deal.deleted"
    )

    documents = list(
        (
            await session.scalars(
                select(DealDocumentRow).where(
                    DealDocumentRow.tenant_id == tenant_id,
                    DealDocumentRow.deal_id == deal.id,
                )
            )
        ).all()
    )
    events.extend(
        {
            "event_id": f"document:{row.id}:linked",
            "event_type": "evidence_added",
            "occurred_at": row.created_at,
            "actor_user_id": row.linked_by_user_id,
            "object_type": "document",
            "object_id": row.id,
            "professional_summary": f"Added {row.document_kind.replace('_', ' ')} evidence",
            "detail": {
                "document_kind": row.document_kind,
                "extraction_status": row.extraction_status,
                "review_status": row.review_status,
            },
        }
        for row in documents
    )

    work_rows = list(
        (
            await session.scalars(
                select(ProfessionalWorkRow).where(
                    ProfessionalWorkRow.tenant_id == tenant_id,
                    ProfessionalWorkRow.deal_context_id == deal.id,
                )
            )
        ).all()
    )
    events.extend(
        {
            "event_id": f"professional-work:{row.id}:created",
            "event_type": "professional_work_opened",
            "occurred_at": row.created_at,
            "actor_user_id": row.created_by_user_id,
            "object_type": "professional_work",
            "object_id": row.id,
            "professional_summary": f"Opened {row.title}",
            "detail": {"assignment_type": row.assignment_type, "status": row.status},
        }
        for row in work_rows
    )
    events.extend(
        {
            "event_id": f"professional-work:{row.id}:completed",
            "event_type": "professional_work_completed",
            "occurred_at": row.completed_at,
            "actor_user_id": row.reviewer_user_id or row.owner_user_id,
            "object_type": "professional_work",
            "object_id": row.id,
            "professional_summary": f"Completed {row.title}",
            "detail": {"assignment_type": row.assignment_type, "version": row.version},
        }
        for row in work_rows
        if row.completed_at
    )

    variances = list(
        (
            await session.scalars(
                select(DealVarianceRow).where(
                    DealVarianceRow.tenant_id == tenant_id,
                    DealVarianceRow.deal_id == deal.id,
                )
            )
        ).all()
    )
    events.extend(
        {
            "event_id": f"variance:{row.id}:recorded",
            "event_type": "variance_recorded",
            "occurred_at": row.created_at,
            "actor_user_id": None,
            "object_type": "variance",
            "object_id": row.id,
            "professional_summary": f"Recorded {row.materiality} {row.category.replace('_', ' ')} variance",
            "detail": {"materiality": row.materiality, "status": row.status},
        }
        for row in variances
    )
    events.extend(
        {
            "event_id": f"variance:{row.id}:resolved",
            "event_type": "variance_resolved",
            "occurred_at": row.resolved_at,
            "actor_user_id": row.resolved_by_user_id,
            "object_type": "variance",
            "object_id": row.id,
            "professional_summary": f"Resolved {row.category.replace('_', ' ')} variance",
            "detail": {"resolution": row.resolution},
        }
        for row in variances
        if row.resolved_at
    )

    issues = list(
        (
            await session.scalars(
                select(DealDiligenceIssueRow).where(
                    DealDiligenceIssueRow.tenant_id == tenant_id,
                    DealDiligenceIssueRow.deal_id == deal.id,
                )
            )
        ).all()
    )
    events.extend(
        {
            "event_id": f"diligence:{row.id}:created",
            "event_type": "diligence_issue_recorded",
            "occurred_at": row.created_at,
            "actor_user_id": row.created_by_user_id,
            "object_type": "diligence_issue",
            "object_id": row.id,
            "professional_summary": row.title,
            "detail": {"severity": row.severity, "status": row.status},
        }
        for row in issues
    )
    events.extend(
        {
            "event_id": f"diligence:{row.id}:closed",
            "event_type": "diligence_issue_closed",
            "occurred_at": row.resolved_at,
            "actor_user_id": row.resolved_by_user_id,
            "object_type": "diligence_issue",
            "object_id": row.id,
            "professional_summary": f"Closed {row.title}",
            "detail": {"status": row.status, "resolution": row.resolution},
        }
        for row in issues
        if row.resolved_at
    )

    tabular = list(
        (
            await session.scalars(
                select(TabularActivityRow).where(
                    TabularActivityRow.tenant_id == tenant_id,
                    TabularActivityRow.deal_id == deal.id,
                )
            )
        ).all()
    )
    events.extend(
        {
            "event_id": f"tabular:{row.id}",
            "event_type": row.activity_type,
            "occurred_at": row.created_at,
            "actor_user_id": row.actor_user_id,
            "object_type": row.target_type or "tabular",
            "object_id": row.target_id or row.tabular_id,
            "professional_summary": row.summary,
            "detail": row.metadata_ or {},
        }
        for row in tabular
    )

    analyses = list(
        (
            await session.scalars(
                select(DealUnderwritingRunRow).where(
                    DealUnderwritingRunRow.tenant_id == tenant_id,
                    DealUnderwritingRunRow.deal_id == deal.id,
                )
            )
        ).all()
    )
    events.extend(
        {
            "event_id": f"analysis:{row.id}:created",
            "event_type": "analysis_run_created",
            "occurred_at": row.created_at,
            "actor_user_id": row.created_by_user_id,
            "object_type": "analysis_run",
            "object_id": row.id,
            "professional_summary": f"Ran {deal.deal_type.replace('_', ' ')} analysis",
            "detail": {"status": row.status, "review_status": row.review_status},
        }
        for row in analyses
    )

    outputs = list(
        (
            await session.scalars(
                select(DealProductionDeliverableRow).where(
                    DealProductionDeliverableRow.tenant_id == tenant_id,
                    DealProductionDeliverableRow.deal_id == deal.id,
                )
            )
        ).all()
    )
    events.extend(
        {
            "event_id": f"output:{row.id}:created",
            "event_type": "output_opened",
            "occurred_at": row.created_at,
            "actor_user_id": row.created_by_user_id,
            "object_type": "output",
            "object_id": row.id,
            "professional_summary": f"Opened {row.title}",
            "detail": {"deliverable_type": row.deliverable_type, "status": row.status},
        }
        for row in outputs
    )

    packages = list(
        (
            await session.scalars(
                select(DealDecisionPackageRow).where(
                    DealDecisionPackageRow.tenant_id == tenant_id,
                    DealDecisionPackageRow.deal_id == deal.id,
                )
            )
        ).all()
    )
    package_ids = [row.id for row in packages]
    events.extend(
        {
            "event_id": f"decision-package:{row.id}:created",
            "event_type": "decision_requested",
            "occurred_at": row.created_at,
            "actor_user_id": row.submitted_by_user_id,
            "object_type": "decision_package",
            "object_id": row.id,
            "professional_summary": f"Requested {row.decision_gate_type.replace('_', ' ')} decision",
            "detail": {"status": row.status, "recommendation": row.recommendation},
        }
        for row in packages
    )
    checkpoints = (
        list(
            (
                await session.scalars(
                    select(DealApprovalCheckpointRow).where(
                        DealApprovalCheckpointRow.decision_package_id.in_(package_ids),
                    )
                )
            ).all()
        )
        if package_ids
        else []
    )
    events.extend(
        {
            "event_id": f"checkpoint:{row.id}:decided",
            "event_type": "authority_checkpoint_decided",
            "occurred_at": row.decided_at,
            "actor_user_id": row.decided_by_user_id,
            "object_type": "approval_checkpoint",
            "object_id": row.id,
            "professional_summary": f"{row.name}: {row.status}",
            "detail": {"decision_package_id": row.decision_package_id, "conditions": row.conditions or []},
        }
        for row in checkpoints
        if row.decided_at
    )
    decisions = list(
        (
            await session.scalars(
                select(DealInvestmentDecisionRow).where(
                    DealInvestmentDecisionRow.tenant_id == tenant_id,
                    DealInvestmentDecisionRow.deal_id == deal.id,
                )
            )
        ).all()
    )
    events.extend(
        {
            "event_id": f"decision:{row.id}:finalized",
            "event_type": "decision_finalized",
            "occurred_at": row.decided_at,
            "actor_user_id": row.decided_by_user_id,
            "object_type": "investment_decision",
            "object_id": row.id,
            "professional_summary": f"Recorded {row.decision} {row.decision_gate_type.replace('_', ' ')} decision",
            "detail": {"conditions": row.conditions or [], "rationale": row.rationale},
        }
        for row in decisions
    )
    events.sort(key=lambda row: (row["occurred_at"], row["event_id"]), reverse=True)
    return events


def _serialize_deal(row: DealRow) -> dict[str, Any]:
    return {
        "deal_id": row.id,
        "workspace_id": row.workspace_id,
        "property_id": row.property_id,
        "deal_code": row.deal_code,
        "name": row.name,
        "deal_type": row.deal_type,
        "subject_label": row.subject_label,
        "stage": row.stage,
        "status": row.status,
        "currency": row.currency,
        "headline_amount_type": row.headline_amount_type,
        "headline_amount": row.headline_amount,
        "target_price": row.target_price,
        "as_of_date": row.as_of_date,
        "target_close_date": row.target_close_date,
        "assigned_user_id": row.assigned_user_id,
        "metadata": _public_deal_metadata(row.metadata_),
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at.replace(tzinfo=UTC) if row.updated_at.tzinfo is None else row.updated_at,
    }


def _serialize_deal_list_item(
    deal: DealRow,
    property_row: PropertyRow | None,
    owner: UserRow | None,
    signals: dict[str, Any],
    *, shared_read: bool = False,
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
    if signals.get("next_critical_date"):
        critical_dates.append(
            (
                signals["next_critical_date"],
                signals.get("next_critical_date_type") or "critical_date",
            )
        )
    if deal.target_close_date:
        critical_dates.append((deal.target_close_date, "target_close"))
    if signals.get("next_diligence_due_date"):
        critical_dates.append(
            (
                signals["next_diligence_due_date"],
                "diligence_due",
            )
        )
    critical_date, critical_kind = min(critical_dates, key=lambda item: item[0]) if critical_dates else (None, None)
    child_activity = signals.get("latest_child_activity_at")
    latest_activity = max(deal.updated_at, child_activity) if child_activity else deal.updated_at
    owner_profile = owner.profile if owner and isinstance(owner.profile, dict) else {}
    owner_name = (
        owner_profile.get("full_name")
        or owner_profile.get("name")
        or (owner.username if owner else None)
        or (owner.email if owner else None)
    )
    return {
        **_serialize_deal(deal),
        **({"metadata": {}} if shared_read else {}),
        "property": {
            "property_id": property_row.id,
            "name": property_row.name,
            "asset_class": property_row.asset_class,
            "city": property_row.city,
            "region": property_row.region,
            "country_code": property_row.country_code,
        }
        if property_row
        else None,
        "owner": {
            "user_id": owner.id,
            "name": owner_name,
            "email": owner.email,
        }
        if owner
        else None,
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
    _deal_type: str | None = None,
    *, access_role: str | None = None,
) -> dict[str, Any]:
    """Return only the public Deal-context actions.

    Production, analysis, review and authority permissions remain enforced by
    their owning services. They are not Deal-page controls.
    """
    role = str(access_role or getattr(member, "role", None) or "owner").lower()
    if role not in {"viewer", "editor", "admin", "owner"}:
        role = "viewer"
    role_rank = {"viewer": 1, "editor": 2, "admin": 3, "owner": 4}[role]
    can_edit = role_rank >= 2
    return {
        "workspace_role": role,
        "can_bring_deal": can_edit,
        "can_attach_files": can_edit,
    }


def _serialize_deal_document(
    row: DealDocumentRow,
    vault_file: VaultFileRow,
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
        "relevance_status": row.relevance_status,
        "relevance_reason": row.relevance_reason,
        "relevance_reviewed_by_user_id": row.relevance_reviewed_by_user_id,
        "relevance_reviewed_at": row.relevance_reviewed_at,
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
    if user is None or user.tenant_id != auth.tenant_id or user.status != "active":
        raise HTTPException(400, "Issue owner must be active in this workspace")
    workspace = await session.get(WorkspaceRow, workspace_id)
    membership = await session.scalar(
        select(WorkspaceMemberRow.id).where(
            WorkspaceMemberRow.tenant_id == auth.tenant_id,
            WorkspaceMemberRow.workspace_id == workspace_id,
            WorkspaceMemberRow.user_id == user_id,
        )
    )
    if workspace is None or (workspace.owner_id != user_id and membership is None):
        raise HTTPException(400, "Issue owner must be active in this workspace")


def _serialize_issue(
    row: DealDiligenceIssueRow,
    *,
    member: Any | None = None,
    owner: UserRow | None = None,
) -> dict[str, Any]:
    role = str(getattr(member, "role", None) or "owner").lower()
    role_rank = {"viewer": 1, "editor": 2, "admin": 3, "owner": 4}.get(
        role,
        1,
    )
    can_edit = role_rank >= 2
    is_closed = row.status in {
        "resolved",
        "dismissed",
        "accepted_risk",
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
        }
        if owner
        else None,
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
