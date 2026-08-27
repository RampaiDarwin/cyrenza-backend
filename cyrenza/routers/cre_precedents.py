"""CRE firm-intelligence APIs over finalized underwriting precedents."""
from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Float, cast, func, or_, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import (
    list_firm_workspace_ids,
    list_user_visible_workspace_ids,
    require_workspace_member,
)
from cyrenza.cre.intelligence_queries import (
    fetch_deal_precedent_rows,
    fetch_performance_learning_rows,
)
from cyrenza.cre.outcome_schemas import outcome_schema, validate_outcome_metrics
from cyrenza.cre.precedents import rank_comparable_precedents
from cyrenza.models import (
    ArtifactRow,
    DealDecisionPackageRow,
    DealDiligenceIssueRow,
    DealDocumentRow,
    DealInvestmentDecisionRow,
    DealProductionDeliverableRow,
    DealProfessionalWorkRow,
    DealRow,
    DealUnderwritingPrecedentRow,
    DealUnderwritingRunRow,
    FirmIntelligenceRecordRow,
    FirmStandardCandidateRow,
    PropertyPerformancePeriodRow,
    PropertyRow,
    PropertySurveillanceReviewRow,
    UserRow,
    VaultFileRow,
    WorkspaceRow,
)

router = APIRouter(tags=["cre-firm-intelligence"])


FirmIntelligenceRecordType = Literal[
    "decision", "assumption", "benchmark", "risk", "criteria",
    "relationship", "outcome",
]
FirmIntelligenceFamily = Literal[
    "firm_playbook", "precedents", "outcomes",
]

FIRM_INTELLIGENCE_FAMILY_RECORD_TYPES: dict[str, frozenset[str]] = {
    "firm_playbook": frozenset({"assumption", "benchmark", "criteria"}),
    "precedents": frozenset({"decision", "risk", "relationship"}),
    "outcomes": frozenset({"outcome"}),
}


def _resolve_firm_intelligence_record_types(
    *,
    family: FirmIntelligenceFamily | None,
    record_type: FirmIntelligenceRecordType | None,
    record_types: list[FirmIntelligenceRecordType] | None,
) -> frozenset[str] | None:
    """Resolve product-family and explicit record-type filters.

    Explicit types narrow a selected family. The legacy singular filter and
    the repeatable filter are additive so existing links remain valid.
    ``None`` means no type filter; an empty set means the requested filters do
    not overlap and must return no records.
    """
    explicit_types = set(record_types or [])
    if record_type:
        explicit_types.add(record_type)
    if family:
        family_types = FIRM_INTELLIGENCE_FAMILY_RECORD_TYPES[family]
        if explicit_types:
            return frozenset(explicit_types.intersection(family_types))
        return family_types
    if explicit_types:
        return frozenset(explicit_types)
    return None


class FirmIntelligenceRecordCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    workspace_id: str = Field(..., min_length=1, max_length=36)
    deal_id: str | None = Field(None, max_length=36)
    record_type: FirmIntelligenceRecordType
    title: str = Field(..., min_length=1, max_length=255)
    summary: str = Field(..., min_length=1, max_length=10000)
    content: dict[str, Any] = Field(default_factory=dict)
    source_links: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list, max_length=50)
    asset_class: str | None = Field(None, max_length=40)
    deal_type: str | None = Field(None, max_length=32)
    city: str | None = Field(None, max_length=120)
    region: str | None = Field(None, max_length=120)
    country_code: str | None = Field(None, min_length=2, max_length=2)
    effective_at: datetime | None = None


class DealOutcomeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    summary: str = Field(..., min_length=1, max_length=10000)
    actual_metrics: dict[str, float | int] = Field(..., min_length=1, max_length=50)
    status: Literal[
        "on_plan", "outperforming", "underperforming", "realized",
    ]
    source_links: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list, max_length=50)
    effective_at: datetime | None = None


class OutcomeFieldResponse(BaseModel):
    name: str
    label: str
    kind: Literal["money", "percent", "ratio", "months", "days"]


class OutcomeInputSchemaResponse(BaseModel):
    deal_id: str
    deal_type: str
    fields: list[OutcomeFieldResponse]


class IntelligenceLocationResponse(BaseModel):
    city: str | None = None
    region: str | None = None
    country_code: str | None = None


class IntelligenceWorkspaceReference(BaseModel):
    workspace_id: str
    name: str


class IntelligenceDealReference(BaseModel):
    deal_id: str
    name: str
    deal_type: str
    stage: str
    status: str


class IntelligencePropertyReference(BaseModel):
    property_id: str
    name: str
    asset_class: str
    location: IntelligenceLocationResponse


class IntelligenceArtifactReference(BaseModel):
    artifact_id: str
    title: str
    format: str


class IntelligenceVaultFileReference(BaseModel):
    vault_file_id: str
    filename: str
    document_type: str
    status: str
    version: int


class IntelligenceReferencesResponse(BaseModel):
    workspace: IntelligenceWorkspaceReference
    deal: IntelligenceDealReference | None = None
    property: IntelligencePropertyReference | None = None
    artifacts: list[IntelligenceArtifactReference] = Field(default_factory=list)
    vault_files: list[IntelligenceVaultFileReference] = Field(default_factory=list)


class FirmIntelligenceRecordResponse(BaseModel):
    record_id: str
    workspace_id: str
    deal_id: str | None = None
    record_type: str
    title: str
    summary: str
    content: dict[str, Any]
    source_links: dict[str, Any]
    tags: list[Any]
    asset_class: str | None = None
    deal_type: str | None = None
    location: IntelligenceLocationResponse
    effective_at: datetime | None = None
    created_by_user_id: str | None = None
    created_at: datetime
    updated_at: datetime
    references: IntelligenceReferencesResponse


class FirmIntelligenceRecordEnvelope(BaseModel):
    record: FirmIntelligenceRecordResponse


class FirmIntelligenceRecordListResponse(BaseModel):
    count: int
    total: int
    offset: int
    limit: int
    has_more: bool
    records: list[FirmIntelligenceRecordResponse]


class OutcomeComparisonResponse(BaseModel):
    record_id: str
    effective_at: datetime | None = None
    status: str | None = None
    summary: str
    actual_metrics: dict[str, Any]
    approved_metrics: dict[str, Any]
    variances: dict[str, Any]
    variance_percentages: dict[str, float]
    source_links: dict[str, Any]
    references: IntelligenceReferencesResponse


class OutcomeComparisonListResponse(BaseModel):
    count: int
    total: int
    offset: int
    limit: int
    has_more: bool
    comparisons: list[OutcomeComparisonResponse]


class UnderwritingPrecedentSummaryResponse(BaseModel):
    precedent_id: str
    deal_id: str
    workspace_id: str
    workspace_name: str
    property_name: str | None = None
    asset_class: str | None = None
    location: IntelligenceLocationResponse
    deal_name: str
    deal_type: str
    currency: str
    purchase_price: Decimal | None = None
    recommendation: str
    decision: str
    conditions: list[Any]
    base_metrics: dict[str, Any]
    decided_at: datetime


class UnderwritingPrecedentListResponse(BaseModel):
    count: int
    total: int
    offset: int
    limit: int
    has_more: bool
    precedents: list[UnderwritingPrecedentSummaryResponse]


class UnderwritingPrecedentDetailResponse(
    UnderwritingPrecedentSummaryResponse,
):
    property_id: str | None = None
    gross_leasable_area: Decimal | None = None
    area_unit: str | None = None
    as_of_date: date | None = None
    rationale: str
    investment_thesis: list[Any]
    key_risks: list[Any]
    assumptions: dict[str, Any]
    scenario_metrics: dict[str, dict[str, Any]]
    source_snapshot: dict[str, Any]
    source_links: dict[str, Any]


class ComparablePrecedentResponse(UnderwritingPrecedentSummaryResponse):
    comparability_score: float
    match_reasons: list[str]


class ComparablePrecedentListResponse(BaseModel):
    deal_id: str
    count: int
    precedents: list[ComparablePrecedentResponse]


class DealPrecedentSummaryResponse(BaseModel):
    precedent_id: str
    deal_id: str
    workspace_id: str
    deal_name: str
    deal_type: str
    subject: str
    property_id: str | None = None
    property_name: str | None = None
    asset_class: str | None = None
    location: IntelligenceLocationResponse
    currency: str
    transaction_context: dict[str, Any]
    decision_gate_type: str
    decision: str
    recommendation: str
    headline_economics: dict[str, Any]
    material_conditions: list[Any]
    decided_by_user_id: str
    decided_at: datetime
    outcome_state: str | None = None
    updated_at: datetime


class DealPrecedentDetailResponse(DealPrecedentSummaryResponse):
    rationale: str
    authority: dict[str, Any]
    accepted_work: list[dict[str, Any]]
    accepted_outputs: list[dict[str, Any]]
    approved_analysis: dict[str, Any] | None = None
    material_findings: list[dict[str, Any]]
    supporting_evidence: list[dict[str, Any]]
    outcome: dict[str, Any] | None = None
    provenance: dict[str, Any]
    capabilities: dict[str, bool]


class DealPrecedentListResponse(BaseModel):
    count: int
    total: int
    offset: int
    limit: int
    has_more: bool
    precedents: list[DealPrecedentSummaryResponse]
    capabilities: dict[str, bool]
    provenance: dict[str, Any]


class PerformanceLearningSummaryResponse(BaseModel):
    performance_id: str
    workspace_id: str
    property_id: str
    property_name: str
    asset_class: str
    location: IntelligenceLocationResponse
    deal_id: str
    deal_name: str
    deal_type: str
    measurement_period: dict[str, Any]
    performance_state: str
    largest_material_variance: dict[str, Any] | None = None
    actual_data_cutoff: date
    original_decision: dict[str, Any] | None = None
    updated_at: datetime


class PerformanceLearningDetailResponse(PerformanceLearningSummaryResponse):
    accepted_case: dict[str, Any]
    approved_metrics: dict[str, Any]
    actual_metrics: dict[str, Any]
    comparison: dict[str, Any]
    material_drivers: list[dict[str, Any]]
    source_links: dict[str, Any]
    subsequent_action: dict[str, Any] | None = None
    standard_candidates: list[dict[str, Any]]
    provenance: dict[str, Any]
    capabilities: dict[str, bool]


class PerformanceLearningListResponse(BaseModel):
    count: int
    total: int
    offset: int
    limit: int
    has_more: bool
    performance: list[PerformanceLearningSummaryResponse]
    capabilities: dict[str, bool]
    provenance: dict[str, Any]


class FirmIntelligencePropertyOption(BaseModel):
    property_id: str
    workspace_id: str
    name: str
    asset_class: str
    location: IntelligenceLocationResponse


class FirmIntelligenceUserOption(BaseModel):
    user_id: str
    name: str
    email: str


class FirmIntelligenceDimensionsResponse(BaseModel):
    properties: list[FirmIntelligencePropertyOption]
    users: list[FirmIntelligenceUserOption]


@router.post(
    "/firm-intelligence/records",
    status_code=201,
    response_model=FirmIntelligenceRecordEnvelope,
)
async def create_firm_intelligence_record(
    body: FirmIntelligenceRecordCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await require_workspace_member(
        body.workspace_id, auth, session, min_role="editor",
    )
    if body.deal_id:
        deal = await session.get(DealRow, body.deal_id)
        if (
            deal is None
            or deal.tenant_id != auth.tenant_id
            or deal.workspace_id != body.workspace_id
        ):
            raise HTTPException(404, "Deal not found")
    values = body.model_dump()
    values["country_code"] = (
        body.country_code.upper() if body.country_code else None
    )
    row = FirmIntelligenceRecordRow(
        tenant_id=auth.tenant_id,
        created_by_user_id=auth.user_id,
        **values,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    context = await _load_intelligence_context(session, [row])
    return {"record": _serialize_intelligence_record(row, context)}


@router.get(
    "/firm-intelligence/dimensions",
    response_model=FirmIntelligenceDimensionsResponse,
)
async def get_firm_intelligence_dimensions(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Return named firm-wide selectors for canonical intelligence records.

    This endpoint exposes only colleague identity and Property labels. It does
    not grant access to source workspaces, Deals, or Vault evidence.
    """
    visible_workspace_ids = await list_user_visible_workspace_ids(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        session=session,
    )
    # The response composes firm intelligence across only the workspaces this
    # professional can see. Keep every underlying membership boundary explicit
    # so a personal workspace can never leak through a firm-wide selector.
    for workspace_id in visible_workspace_ids:
        await require_workspace_member(
            workspace_id, auth, session, min_role="viewer",
        )
    properties = list((await session.scalars(
        select(PropertyRow).where(
            PropertyRow.tenant_id == auth.tenant_id,
            PropertyRow.workspace_id.in_(visible_workspace_ids),
        ).order_by(PropertyRow.name),
    )).all())
    users = list((await session.scalars(
        select(UserRow).where(
            UserRow.tenant_id == auth.tenant_id,
            UserRow.status == "active",
        ).order_by(UserRow.email),
    )).all())
    return {
        "properties": [{
            "property_id": row.id,
            "workspace_id": row.workspace_id,
            "name": row.name,
            "asset_class": row.asset_class,
            "location": {
                "city": row.city,
                "region": row.region,
                "country_code": row.country_code,
            },
        } for row in properties],
        "users": [{
            "user_id": row.id,
            "name": _firm_user_name(row),
            "email": row.email,
        } for row in users],
    }


@router.get(
    "/firm-intelligence/records",
    response_model=FirmIntelligenceRecordListResponse,
)
async def list_firm_intelligence_records(
    workspace_id: str | None = Query(None),
    family: FirmIntelligenceFamily | None = Query(
        None,
        description=(
            "CRE product family: Firm Playbook, Precedents, or Outcomes. "
            "Omit for all Firm Intelligence."
        ),
    ),
    record_type: FirmIntelligenceRecordType | None = Query(
        None,
        description="One record type; retained for existing clients.",
    ),
    record_types: list[FirmIntelligenceRecordType] | None = Query(
        None,
        min_length=1,
        max_length=7,
        description=(
            "Repeat this parameter to select several record types. When used "
            "with family, only types in that family are returned."
        ),
    ),
    deal_id: str | None = Query(None, max_length=36),
    asset_class: str | None = Query(None, max_length=40),
    deal_type: str | None = Query(None, max_length=32),
    decision: Literal["approved", "declined", "conditional"] | None = Query(None),
    city: str | None = Query(None, max_length=120),
    region: str | None = Query(None, max_length=120),
    country_code: str | None = Query(None, min_length=2, max_length=2),
    effective_from: datetime | None = Query(None),
    effective_to: datetime | None = Query(None),
    q: str | None = Query(None, min_length=2, max_length=120),
    sort: Literal["newest", "oldest"] = Query("newest"),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    visible_ids = await list_firm_workspace_ids(
        tenant_id=auth.tenant_id,
        session=session,
    )
    if workspace_id:
        await require_workspace_member(
            workspace_id, auth, session, min_role="viewer",
        )
        visible_ids = [workspace_id]
    if not visible_ids:
        return {
            "count": 0,
            "total": 0,
            "offset": offset,
            "limit": limit,
            "has_more": False,
            "records": [],
        }
    stmt = select(FirmIntelligenceRecordRow).where(
        FirmIntelligenceRecordRow.tenant_id == auth.tenant_id,
        FirmIntelligenceRecordRow.workspace_id.in_(visible_ids),
    )
    selected_record_types = _resolve_firm_intelligence_record_types(
        family=family,
        record_type=record_type,
        record_types=record_types,
    )
    if selected_record_types is not None:
        if not selected_record_types:
            return {
                "count": 0,
                "total": 0,
                "offset": offset,
                "limit": limit,
                "has_more": False,
                "records": [],
            }
        stmt = stmt.where(
            FirmIntelligenceRecordRow.record_type.in_(selected_record_types),
        )
    if deal_id:
        stmt = stmt.where(FirmIntelligenceRecordRow.deal_id == deal_id)
    if asset_class:
        stmt = stmt.where(FirmIntelligenceRecordRow.asset_class == asset_class)
    if deal_type:
        stmt = stmt.where(FirmIntelligenceRecordRow.deal_type == deal_type)
    if decision:
        stmt = stmt.where(
            FirmIntelligenceRecordRow.content["decision"].as_string() == decision,
        )
    if city:
        stmt = stmt.where(FirmIntelligenceRecordRow.city == city)
    if region:
        stmt = stmt.where(FirmIntelligenceRecordRow.region == region)
    if country_code:
        stmt = stmt.where(
            FirmIntelligenceRecordRow.country_code == country_code.upper(),
        )
    if effective_from:
        stmt = stmt.where(
            FirmIntelligenceRecordRow.effective_at >= effective_from,
        )
    if effective_to:
        stmt = stmt.where(
            FirmIntelligenceRecordRow.effective_at <= effective_to,
        )
    if q:
        search = f"%{q}%"
        stmt = stmt.where(or_(
            FirmIntelligenceRecordRow.title.ilike(search),
            FirmIntelligenceRecordRow.summary.ilike(search),
        ))
    total = int(await session.scalar(
        select(func.count()).select_from(stmt.order_by(None).subquery()),
    ) or 0)
    direction = (
        FirmIntelligenceRecordRow.effective_at.asc
        if sort == "oldest"
        else FirmIntelligenceRecordRow.effective_at.desc
    )
    created_direction = (
        FirmIntelligenceRecordRow.created_at.asc
        if sort == "oldest"
        else FirmIntelligenceRecordRow.created_at.desc
    )
    rows = list((await session.scalars(
        stmt.order_by(direction(), created_direction()).offset(offset).limit(limit)
    )).all())
    context = await _load_intelligence_context(session, rows)
    return {
        "count": len(rows),
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(rows) < total,
        "records": [
            _serialize_intelligence_record(row, context) for row in rows
        ],
    }


@router.get(
    "/firm-intelligence/records/{record_id}",
    response_model=FirmIntelligenceRecordEnvelope,
)
async def get_firm_intelligence_record(
    record_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await session.get(FirmIntelligenceRecordRow, record_id)
    if row is None or row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Firm Intelligence record not found")
    context = await _load_intelligence_context(session, [row])
    return {"record": _serialize_intelligence_record(row, context)}


@router.get(
    "/firm-intelligence/precedent",
    response_model=DealPrecedentListResponse,
)
async def list_deal_precedent(
    workspace_id: str | None = Query(None, max_length=36),
    q: str | None = Query(None, min_length=2, max_length=160),
    deal_type: str | None = Query(None, max_length=32),
    asset_class: str | None = Query(None, max_length=40),
    decision: Literal["approved", "declined", "conditional"] | None = Query(None),
    location: str | None = Query(None, min_length=2, max_length=160),
    country_code: str | None = Query(None, min_length=2, max_length=2),
    region: str | None = Query(None, max_length=120),
    city: str | None = Query(None, max_length=120),
    property_id: str | None = Query(None, max_length=36),
    decision_gate_type: str | None = Query(None, max_length=40),
    decided_by_user_id: str | None = Query(None, max_length=36),
    currency: str | None = Query(None, min_length=3, max_length=3),
    outcome_state: str | None = Query(None, max_length=40),
    outcome_recorded: bool | None = Query(None),
    decision_from: datetime | None = Query(None),
    decision_to: datetime | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """One composed governed precedent per final human Deal Decision."""
    visible_ids = await list_firm_workspace_ids(
        tenant_id=auth.tenant_id,
        session=session,
    )
    if workspace_id:
        await require_workspace_member(workspace_id, auth, session, min_role="viewer")
        visible_ids = [workspace_id]
    stmt = select(
        DealInvestmentDecisionRow, DealRow, PropertyRow, DealDecisionPackageRow,
    ).join(
        DealRow, DealRow.id == DealInvestmentDecisionRow.deal_id,
    ).join(
        DealDecisionPackageRow,
        DealDecisionPackageRow.id == DealInvestmentDecisionRow.decision_package_id,
    ).outerjoin(
        PropertyRow, PropertyRow.id == DealRow.property_id,
    ).where(
        DealInvestmentDecisionRow.tenant_id == auth.tenant_id,
        DealInvestmentDecisionRow.workspace_id.in_(visible_ids),
    )
    if q:
        search = f"%{q}%"
        stmt = stmt.where(or_(
            DealRow.name.ilike(search),
            DealRow.subject_label.ilike(search),
            PropertyRow.name.ilike(search),
        ))
    filters = {
        DealRow.deal_type: deal_type,
        PropertyRow.asset_class: asset_class,
        DealInvestmentDecisionRow.decision: decision,
        PropertyRow.country_code: country_code.upper() if country_code else None,
        PropertyRow.region: region,
        PropertyRow.city: city,
        DealRow.property_id: property_id,
        DealInvestmentDecisionRow.decision_gate_type: decision_gate_type,
        DealInvestmentDecisionRow.decided_by_user_id: decided_by_user_id,
        DealRow.currency: currency.upper() if currency else None,
    }
    for column, value in filters.items():
        if value is not None:
            stmt = stmt.where(column == value)
    if location:
        location_search = f"%{location.strip()}%"
        stmt = stmt.where(or_(
            PropertyRow.name.ilike(location_search),
            PropertyRow.address_line_1.ilike(location_search),
            PropertyRow.city.ilike(location_search),
            PropertyRow.region.ilike(location_search),
            PropertyRow.country_code.ilike(location_search),
        ))
    if decision_from:
        stmt = stmt.where(DealInvestmentDecisionRow.decided_at >= decision_from)
    if decision_to:
        stmt = stmt.where(DealInvestmentDecisionRow.decided_at <= decision_to)
    rows = await fetch_deal_precedent_rows(
        session, stmt.order_by(DealInvestmentDecisionRow.decided_at.desc()),
    )
    outcomes = await _outcomes_by_deal(
        session, tenant_id=auth.tenant_id, deal_ids=[row[1].id for row in rows],
    )
    composed = [
        await _compose_deal_precedent(
            session,
            decision_row=decision_row,
            deal=deal,
            property_row=property_row,
            package=package,
            outcome=outcomes.get(deal.id),
            detail=False,
        )
        for decision_row, deal, property_row, package in rows
    ]
    if outcome_state:
        composed = [row for row in composed if row["outcome_state"] == outcome_state]
    if outcome_recorded is not None:
        composed = [
            row for row in composed
            if bool(row.get("outcome_state")) is outcome_recorded
        ]
    total = len(composed)
    page = composed[offset:offset + limit]
    return {
        "count": len(page), "total": total, "offset": offset, "limit": limit,
        "has_more": offset + len(page) < total, "precedents": page,
        "capabilities": {"can_view": True, "can_compare": True},
        "provenance": {
            "record_unit": "final_investment_decision",
            "composition": "decision_work_outputs_analysis_evidence_outcome",
        },
    }


@router.get(
    "/firm-intelligence/precedent/{precedent_id}",
    response_model=DealPrecedentDetailResponse,
)
async def get_deal_precedent(
    precedent_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    decision_row = await session.get(DealInvestmentDecisionRow, precedent_id)
    if decision_row is None or decision_row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Deal Precedent not found")
    deal = await session.get(DealRow, decision_row.deal_id)
    package = await session.get(DealDecisionPackageRow, decision_row.decision_package_id)
    if deal is None or package is None:
        raise HTTPException(409, "Deal Precedent source state is incomplete")
    property_row = await session.get(PropertyRow, deal.property_id) if deal.property_id else None
    outcome = (await _outcomes_by_deal(
        session, tenant_id=auth.tenant_id, deal_ids=[deal.id],
    )).get(deal.id)
    return await _compose_deal_precedent(
        session,
        decision_row=decision_row,
        deal=deal,
        property_row=property_row,
        package=package,
        outcome=outcome,
        detail=True,
    )


@router.get(
    "/firm-intelligence/performance",
    response_model=PerformanceLearningListResponse,
)
async def list_performance_learning(
    workspace_id: str | None = Query(None, max_length=36),
    q: str | None = Query(None, min_length=2, max_length=160),
    performance_state: str | None = Query(None, max_length=40),
    deal_type: str | None = Query(None, max_length=32),
    asset_class: str | None = Query(None, max_length=40),
    location: str | None = Query(None, min_length=2, max_length=160),
    country_code: str | None = Query(None, min_length=2, max_length=2),
    region: str | None = Query(None, max_length=120),
    property_id: str | None = Query(None, max_length=36),
    period_start: date | None = Query(None),
    period_end: date | None = Query(None),
    metric: str | None = Query(None, max_length=120),
    variance_direction: Literal["favorable", "adverse"] | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    visible_ids = await list_firm_workspace_ids(
        tenant_id=auth.tenant_id,
        session=session,
    )
    if workspace_id:
        await require_workspace_member(workspace_id, auth, session, min_role="viewer")
        visible_ids = [workspace_id]
    stmt = select(
        PropertyPerformancePeriodRow, PropertyRow,
        DealProfessionalWorkRow, DealRow,
    ).join(
        PropertyRow, PropertyRow.id == PropertyPerformancePeriodRow.property_id,
    ).join(
        DealProfessionalWorkRow,
        DealProfessionalWorkRow.id == PropertyPerformancePeriodRow.professional_work_id,
    ).join(
        DealRow, DealRow.id == DealProfessionalWorkRow.deal_id,
    ).where(
        PropertyPerformancePeriodRow.tenant_id == auth.tenant_id,
        PropertyPerformancePeriodRow.workspace_id.in_(visible_ids),
        PropertyPerformancePeriodRow.status == "approved",
    )
    if q:
        search = f"%{q}%"
        stmt = stmt.where(or_(PropertyRow.name.ilike(search), DealRow.name.ilike(search)))
    filters = {
        DealRow.deal_type: deal_type,
        PropertyRow.asset_class: asset_class,
        PropertyRow.country_code: country_code.upper() if country_code else None,
        PropertyRow.region: region,
        PropertyRow.id: property_id,
    }
    for column, value in filters.items():
        if value is not None:
            stmt = stmt.where(column == value)
    if location:
        location_search = f"%{location.strip()}%"
        stmt = stmt.where(or_(
            PropertyRow.name.ilike(location_search),
            PropertyRow.address_line_1.ilike(location_search),
            PropertyRow.city.ilike(location_search),
            PropertyRow.region.ilike(location_search),
            PropertyRow.country_code.ilike(location_search),
        ))
    if period_start:
        stmt = stmt.where(PropertyPerformancePeriodRow.period_start >= period_start)
    if period_end:
        stmt = stmt.where(PropertyPerformancePeriodRow.period_end <= period_end)
    rows = await fetch_performance_learning_rows(
        session, stmt.order_by(PropertyPerformancePeriodRow.period_end.desc()),
    )
    period_ids = [row[0].id for row in rows]
    surveillance_rows = list((await session.scalars(select(
        PropertySurveillanceReviewRow,
    ).where(
        PropertySurveillanceReviewRow.performance_period_id.in_(period_ids),
    ).order_by(PropertySurveillanceReviewRow.created_at.desc()))).all()) if period_ids else []
    surveillance_by_period: dict[str, PropertySurveillanceReviewRow] = {}
    for review in surveillance_rows:
        surveillance_by_period.setdefault(review.performance_period_id, review)
    composed = []
    for period, property_row, work, deal in rows:
        review = surveillance_by_period.get(period.id)
        item = await _compose_performance_learning(
            session, period=period, property_row=property_row,
            work=work, deal=deal, review=review, detail=False,
        )
        if performance_state and item["performance_state"] != performance_state:
            continue
        largest = item.get("largest_material_variance") or {}
        if metric and largest.get("metric") != metric:
            continue
        if variance_direction and largest.get("direction") != variance_direction:
            continue
        composed.append(item)
    total = len(composed)
    page = composed[offset:offset + limit]
    return {
        "count": len(page), "total": total, "offset": offset, "limit": limit,
        "has_more": offset + len(page) < total, "performance": page,
        "capabilities": {"can_view": True, "can_propose_standard": True},
        "provenance": {
            "record_unit": "property_performance_period",
            "composition": "actuals_baseline_decision_surveillance",
        },
    }


@router.get(
    "/firm-intelligence/performance/{performance_id}",
    response_model=PerformanceLearningDetailResponse,
)
async def get_performance_learning(
    performance_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    period = await session.get(PropertyPerformancePeriodRow, performance_id)
    if (
        period is None
        or period.tenant_id != auth.tenant_id
        or period.status != "approved"
    ):
        raise HTTPException(404, "Performance Learning record not found")
    property_row = await session.get(PropertyRow, period.property_id)
    work = await session.get(DealProfessionalWorkRow, period.professional_work_id)
    deal = await session.get(DealRow, work.deal_id) if work else None
    if property_row is None or work is None or deal is None:
        raise HTTPException(409, "Performance Learning source state is incomplete")
    review = await session.scalar(select(PropertySurveillanceReviewRow).where(
        PropertySurveillanceReviewRow.performance_period_id == period.id,
    ).order_by(PropertySurveillanceReviewRow.created_at.desc()).limit(1))
    return await _compose_performance_learning(
        session, period=period, property_row=property_row,
        work=work, deal=deal, review=review, detail=True,
    )


@router.post(
    "/deals/{deal_id}/outcomes",
    status_code=201,
    response_model=FirmIntelligenceRecordEnvelope,
)
async def record_deal_outcome(
    deal_id: str,
    body: DealOutcomeCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Record actual Deal performance against the approved underwriting."""
    deal = await session.get(DealRow, deal_id)
    if deal is None or deal.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Deal not found")
    await require_workspace_member(
        deal.workspace_id, auth, session, min_role="editor",
    )
    decision = await session.scalar(
        select(DealInvestmentDecisionRow)
        .where(
            DealInvestmentDecisionRow.tenant_id == auth.tenant_id,
            DealInvestmentDecisionRow.deal_id == deal.id,
        )
        .order_by(DealInvestmentDecisionRow.decided_at.desc())
        .limit(1),
    )
    if decision is None:
        raise HTTPException(
            409, "A finalized Deal decision is required before recording outcomes",
        )
    try:
        actual_metrics = validate_outcome_metrics(
            deal.deal_type, body.actual_metrics,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    underwriting = await session.get(
        DealUnderwritingRunRow, decision.underwriting_run_id,
    )
    approved_metrics = dict(underwriting.metrics or {}) if underwriting else {}
    variances = {
        key: float(actual) - float(approved_metrics[key])
        for key, actual in actual_metrics.items()
        if key in approved_metrics
        and isinstance(approved_metrics[key], (int, float))
    }
    property_row = (
        await session.get(PropertyRow, deal.property_id)
        if deal.property_id else None
    )
    source_links = {
        "deal_id": deal.id,
        "investment_decision_id": decision.id,
        "underwriting_run_id": decision.underwriting_run_id,
        **body.source_links,
    }
    row = FirmIntelligenceRecordRow(
        tenant_id=auth.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        record_type="outcome",
        title=f"{deal.name}: actual outcome",
        summary=body.summary,
        content={
            "status": body.status,
            "actual_metrics": actual_metrics,
            "approved_metrics": approved_metrics,
            "variances": variances,
        },
        source_links=source_links,
        tags=["outcome", body.status, *body.tags],
        asset_class=property_row.asset_class if property_row else None,
        deal_type=deal.deal_type,
        city=property_row.city if property_row else None,
        region=property_row.region if property_row else None,
        country_code=property_row.country_code if property_row else None,
        effective_at=body.effective_at or datetime.now(UTC),
        created_by_user_id=auth.user_id,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    context = await _load_intelligence_context(session, [row])
    return {"record": _serialize_intelligence_record(row, context)}


@router.get(
    "/deals/{deal_id}/outcomes/input-schema",
    response_model=OutcomeInputSchemaResponse,
)
async def get_deal_outcome_input_schema(
    deal_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await session.get(DealRow, deal_id)
    if deal is None or deal.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Deal not found")
    await require_workspace_member(
        deal.workspace_id, auth, session, min_role="viewer",
    )
    return {"deal_id": deal.id, **outcome_schema(deal.deal_type)}


@router.get(
    "/firm-intelligence/outcome-comparisons",
    response_model=OutcomeComparisonListResponse,
)
async def list_outcome_comparisons(
    workspace_id: str | None = Query(None),
    deal_id: str | None = Query(None, max_length=36),
    asset_class: str | None = Query(None, max_length=40),
    deal_type: str | None = Query(None, max_length=32),
    status: Literal[
        "on_plan", "outperforming", "underperforming", "realized",
    ] | None = Query(None),
    city: str | None = Query(None, max_length=120),
    region: str | None = Query(None, max_length=120),
    country_code: str | None = Query(None, min_length=2, max_length=2),
    effective_from: datetime | None = Query(None),
    effective_to: datetime | None = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Return approved underwriting and actual outcomes side by side."""
    visible_ids = await _visible_workspace_ids(auth, session)
    if workspace_id:
        await require_workspace_member(
            workspace_id, auth, session, min_role="viewer",
        )
        visible_ids = [workspace_id]
    if not visible_ids:
        return {
            "count": 0,
            "total": 0,
            "offset": offset,
            "limit": limit,
            "has_more": False,
            "comparisons": [],
        }
    stmt = select(FirmIntelligenceRecordRow).where(
        FirmIntelligenceRecordRow.tenant_id == auth.tenant_id,
        FirmIntelligenceRecordRow.workspace_id.in_(visible_ids),
        FirmIntelligenceRecordRow.record_type == "outcome",
    )
    field_filters = {
        "deal_id": deal_id,
        "asset_class": asset_class,
        "deal_type": deal_type,
        "city": city,
        "region": region,
        "country_code": country_code.upper() if country_code else None,
    }
    for field_name, value in field_filters.items():
        if value is not None:
            stmt = stmt.where(
                getattr(FirmIntelligenceRecordRow, field_name) == value,
            )
    if status:
        stmt = stmt.where(
            FirmIntelligenceRecordRow.content["status"].as_string() == status,
        )
    if effective_from:
        stmt = stmt.where(
            FirmIntelligenceRecordRow.effective_at >= effective_from,
        )
    if effective_to:
        stmt = stmt.where(
            FirmIntelligenceRecordRow.effective_at <= effective_to,
        )
    total = int(await session.scalar(
        select(func.count()).select_from(stmt.order_by(None).subquery()),
    ) or 0)
    rows = list((await session.scalars(
        stmt.order_by(
            FirmIntelligenceRecordRow.effective_at.desc(),
            FirmIntelligenceRecordRow.created_at.desc(),
        ).offset(offset).limit(limit)
    )).all())
    context = await _load_intelligence_context(session, rows)
    comparisons = [
        _serialize_outcome_comparison(row, context) for row in rows
    ]
    return {
        "count": len(comparisons),
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(comparisons) < total,
        "comparisons": comparisons,
    }


@router.get(
    "/firm-intelligence/outcome-comparisons/{record_id}",
    response_model=OutcomeComparisonResponse,
)
async def get_outcome_comparison(
    record_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Return one authoritative actual-versus-underwritten comparison."""
    row = await session.get(FirmIntelligenceRecordRow, record_id)
    if (
        row is None
        or row.tenant_id != auth.tenant_id
        or row.record_type != "outcome"
    ):
        raise HTTPException(404, "Outcome comparison not found")
    await require_workspace_member(
        row.workspace_id, auth, session, min_role="viewer",
    )
    context = await _load_intelligence_context(session, [row])
    return _serialize_outcome_comparison(row, context)


@router.get(
    "/firm-intelligence/underwriting-precedents",
    response_model=UnderwritingPrecedentListResponse,
)
async def list_underwriting_precedents(
    workspace_id: str | None = Query(None),
    decision: str | None = Query(None, pattern="^(approved|declined|conditional)$"),
    asset_class: str | None = Query(None, max_length=40),
    deal_type: str | None = Query(None, max_length=32),
    country_code: str | None = Query(None, min_length=2, max_length=2),
    region: str | None = Query(None, max_length=120),
    city: str | None = Query(None, max_length=120),
    min_purchase_price: Decimal | None = Query(None, ge=0),
    max_purchase_price: Decimal | None = Query(None, ge=0),
    min_going_in_cap_rate: float | None = Query(None, ge=0, le=1),
    max_going_in_cap_rate: float | None = Query(None, ge=0, le=1),
    min_dscr: float | None = Query(None, ge=0),
    decided_from: datetime | None = Query(None),
    decided_to: datetime | None = Query(None),
    q: str | None = Query(None, min_length=2, max_length=120),
    sort: Literal["newest", "oldest"] = Query("newest"),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    if (
        min_purchase_price is not None
        and max_purchase_price is not None
        and min_purchase_price > max_purchase_price
    ):
        raise HTTPException(422, "min_purchase_price cannot exceed max_purchase_price")
    if (
        min_going_in_cap_rate is not None
        and max_going_in_cap_rate is not None
        and min_going_in_cap_rate > max_going_in_cap_rate
    ):
        raise HTTPException(
            422, "min_going_in_cap_rate cannot exceed max_going_in_cap_rate",
        )
    visible_ids = await _visible_workspace_ids(auth, session)
    if workspace_id is not None:
        await require_workspace_member(workspace_id, auth, session, min_role="viewer")
        if workspace_id not in visible_ids:
            raise HTTPException(403, "Not authorized to view this workspace")
        visible_ids = [workspace_id]
    if not visible_ids:
        return {
            "count": 0,
            "total": 0,
            "offset": offset,
            "limit": limit,
            "has_more": False,
            "precedents": [],
        }

    stmt = select(DealUnderwritingPrecedentRow).where(
        DealUnderwritingPrecedentRow.tenant_id == auth.tenant_id,
        DealUnderwritingPrecedentRow.workspace_id.in_(visible_ids),
    )
    field_filters = {
        "decision": decision,
        "asset_class": asset_class,
        "deal_type": deal_type,
        "country_code": country_code.upper() if country_code else None,
        "region": region,
        "city": city,
    }
    for field, value in field_filters.items():
        if value is not None:
            stmt = stmt.where(getattr(DealUnderwritingPrecedentRow, field) == value)
    if min_purchase_price is not None:
        stmt = stmt.where(
            DealUnderwritingPrecedentRow.purchase_price >= min_purchase_price,
        )
    if max_purchase_price is not None:
        stmt = stmt.where(
            DealUnderwritingPrecedentRow.purchase_price <= max_purchase_price,
        )
    cap_rate = cast(
        DealUnderwritingPrecedentRow.base_metrics[
            "going_in_cap_rate"
        ].as_string(),
        Float,
    )
    dscr = cast(
        DealUnderwritingPrecedentRow.base_metrics["dscr"].as_string(),
        Float,
    )
    if min_going_in_cap_rate is not None:
        stmt = stmt.where(cap_rate >= min_going_in_cap_rate)
    if max_going_in_cap_rate is not None:
        stmt = stmt.where(cap_rate <= max_going_in_cap_rate)
    if min_dscr is not None:
        stmt = stmt.where(dscr >= min_dscr)
    if decided_from:
        stmt = stmt.where(
            DealUnderwritingPrecedentRow.decided_at >= decided_from,
        )
    if decided_to:
        stmt = stmt.where(
            DealUnderwritingPrecedentRow.decided_at <= decided_to,
        )
    if q:
        search = f"%{q}%"
        stmt = stmt.where(or_(
            DealUnderwritingPrecedentRow.deal_name.ilike(search),
            DealUnderwritingPrecedentRow.property_name.ilike(search),
            DealUnderwritingPrecedentRow.city.ilike(search),
            DealUnderwritingPrecedentRow.region.ilike(search),
        ))
    total = int(await session.scalar(
        select(func.count()).select_from(stmt.order_by(None).subquery()),
    ) or 0)
    direction = (
        DealUnderwritingPrecedentRow.decided_at.asc()
        if sort == "oldest"
        else DealUnderwritingPrecedentRow.decided_at.desc()
    )
    rows = list((await session.scalars(
        stmt.order_by(direction).offset(offset).limit(limit)
    )).all())
    workspace_names = await _workspace_name_map(session, rows)
    return {
        "count": len(rows),
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(rows) < total,
        "precedents": [
            _serialize_summary(row, workspace_names) for row in rows
        ],
    }


@router.get(
    "/firm-intelligence/underwriting-precedents/{precedent_id}",
    response_model=UnderwritingPrecedentDetailResponse,
)
async def get_underwriting_precedent(
    precedent_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await session.get(DealUnderwritingPrecedentRow, precedent_id)
    if row is None or row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Underwriting precedent not found")
    await require_workspace_member(row.workspace_id, auth, session, min_role="viewer")
    workspace_names = await _workspace_name_map(session, [row])
    return _serialize_detail(row, workspace_names)


@router.get(
    "/deals/{deal_id}/comparable-precedents",
    response_model=ComparablePrecedentListResponse,
)
async def list_comparable_precedents(
    deal_id: str,
    limit: int = Query(10, ge=1, le=50),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await session.get(DealRow, deal_id)
    if deal is None or deal.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Deal not found")
    await require_workspace_member(deal.workspace_id, auth, session, min_role="viewer")
    property_row = (
        await session.get(PropertyRow, deal.property_id)
        if deal.property_id else None
    )
    visible_ids = await _visible_workspace_ids(auth, session)
    candidates = list((await session.scalars(
        select(DealUnderwritingPrecedentRow)
        .where(
            DealUnderwritingPrecedentRow.tenant_id == auth.tenant_id,
            DealUnderwritingPrecedentRow.workspace_id.in_(visible_ids),
            DealUnderwritingPrecedentRow.deal_id != deal.id,
        )
        .order_by(DealUnderwritingPrecedentRow.decided_at.desc())
        .limit(500)
    )).all()) if visible_ids else []
    ranked = rank_comparable_precedents(
        deal=deal,
        property_row=property_row,
        precedents=candidates,
    )[:limit]
    workspace_names = await _workspace_name_map(
        session, [row for row, _score, _reasons in ranked],
    )
    return {
        "deal_id": deal.id,
        "count": len(ranked),
        "precedents": [
            {
                **_serialize_summary(row, workspace_names),
                "comparability_score": score,
                "match_reasons": reasons,
            }
            for row, score, reasons in ranked
        ],
    }


async def _outcomes_by_deal(
    session,
    *,
    tenant_id: str,
    deal_ids: list[str],
) -> dict[str, FirmIntelligenceRecordRow]:
    if not deal_ids:
        return {}
    rows = list((await session.scalars(select(FirmIntelligenceRecordRow).where(
        FirmIntelligenceRecordRow.tenant_id == tenant_id,
        FirmIntelligenceRecordRow.deal_id.in_(deal_ids),
        FirmIntelligenceRecordRow.record_type == "outcome",
    ).order_by(
        FirmIntelligenceRecordRow.deal_id,
        FirmIntelligenceRecordRow.effective_at.desc(),
        FirmIntelligenceRecordRow.created_at.desc(),
    ))).all())
    result: dict[str, FirmIntelligenceRecordRow] = {}
    for row in rows:
        if row.deal_id:
            result.setdefault(row.deal_id, row)
    return result


async def _compose_deal_precedent(
    session,
    *,
    decision_row: DealInvestmentDecisionRow,
    deal: DealRow,
    property_row: PropertyRow | None,
    package: DealDecisionPackageRow,
    outcome: FirmIntelligenceRecordRow | None,
    detail: bool,
) -> dict[str, Any]:
    run = (
        await session.get(DealUnderwritingRunRow, decision_row.underwriting_run_id)
        if decision_row.underwriting_run_id else None
    )
    metrics = dict(run.metrics or {}) if run else {}
    outcome_content = dict(outcome.content or {}) if outcome else {}
    updated_at = max(
        [decision_row.decided_at, package.updated_at]
        + ([outcome.updated_at] if outcome else []),
    )
    summary = {
        "precedent_id": decision_row.id,
        "deal_id": deal.id,
        "workspace_id": deal.workspace_id,
        "deal_name": deal.name,
        "deal_type": deal.deal_type,
        "subject": (
            property_row.name if property_row else (deal.subject_label or deal.name)
        ),
        "property_id": property_row.id if property_row else None,
        "property_name": property_row.name if property_row else None,
        "asset_class": property_row.asset_class if property_row else None,
        "location": {
            "city": property_row.city if property_row else None,
            "region": property_row.region if property_row else None,
            "country_code": property_row.country_code if property_row else None,
        },
        "currency": deal.currency,
        "transaction_context": {
            "stage": deal.stage,
            "status": deal.status,
            "as_of_date": deal.as_of_date,
            "headline_amount_type": deal.headline_amount_type,
        },
        "decision_gate_type": decision_row.decision_gate_type,
        "decision": decision_row.decision,
        "recommendation": package.recommendation,
        "headline_economics": {
            "amount_type": deal.headline_amount_type,
            "amount": deal.headline_amount,
            "currency": deal.currency,
            "approved_metrics": metrics,
        },
        "material_conditions": decision_row.conditions or package.conditions or [],
        "decided_by_user_id": decision_row.decided_by_user_id,
        "decided_at": decision_row.decided_at,
        "outcome_state": outcome_content.get("status") if outcome else None,
        "updated_at": updated_at,
    }
    if not detail:
        return summary

    work_rows = list((await session.scalars(select(DealProfessionalWorkRow).where(
        DealProfessionalWorkRow.tenant_id == deal.tenant_id,
        DealProfessionalWorkRow.deal_id == deal.id,
        DealProfessionalWorkRow.created_at <= decision_row.decided_at,
    ).order_by(DealProfessionalWorkRow.created_at))).all())
    output_rows = list((await session.scalars(select(DealProductionDeliverableRow).where(
        DealProductionDeliverableRow.tenant_id == deal.tenant_id,
        DealProductionDeliverableRow.deal_id == deal.id,
        DealProductionDeliverableRow.created_at <= decision_row.decided_at,
    ).order_by(DealProductionDeliverableRow.created_at))).all())
    findings = list((await session.scalars(select(DealDiligenceIssueRow).where(
        DealDiligenceIssueRow.tenant_id == deal.tenant_id,
        DealDiligenceIssueRow.deal_id == deal.id,
        DealDiligenceIssueRow.severity.in_({"critical", "high"}),
    ).order_by(DealDiligenceIssueRow.created_at))).all())
    document_rows = list((await session.scalars(select(DealDocumentRow).where(
        DealDocumentRow.tenant_id == deal.tenant_id,
        DealDocumentRow.id.in_(package.supporting_deal_document_ids or []),
    ))).all()) if package.supporting_deal_document_ids else []
    return {
        **summary,
        "rationale": decision_row.rationale,
        "authority": {
            "decision_package_id": package.id,
            "mode": decision_row.authority_mode,
            "policy_version_id": decision_row.authority_policy_version_id,
            "rule_id": decision_row.authority_rule_id,
            "participants": decision_row.authority_participant_user_ids or [],
            "snapshot": decision_row.authority_snapshot or {},
        },
        "accepted_work": [{
            "professional_work_id": row.id,
            "assignment_type": row.assignment_type,
            "title": row.title,
            "purpose": row.purpose,
            "status": row.status,
            "version": row.version,
            "completed_at": row.completed_at,
        } for row in work_rows if row.status == "completed"],
        "accepted_outputs": [{
            "deliverable_id": row.id,
            "deliverable_type": row.deliverable_type,
            "title": row.title,
            "status": row.status,
            "source_cutoff_at": row.source_cutoff_at,
        } for row in output_rows if (
            row.id in (package.supporting_deliverable_ids or [])
            or row.status in {"accepted", "completed"}
        )],
        "approved_analysis": ({
            "analysis_run_id": run.id,
            "status": run.status,
            "review_status": run.review_status,
            "assumptions": run.assumptions or {},
            "metrics": run.metrics or {},
            "warnings": run.warnings or [],
            "source_snapshot": run.source_snapshot or {},
        } if run else None),
        "material_findings": [{
            "issue_id": row.id,
            "title": row.title,
            "category": row.category,
            "severity": row.severity,
            "status": row.status,
            "impact": row.impact,
            "resolution": row.resolution,
            "evidence": row.evidence or [],
        } for row in findings],
        "supporting_evidence": [{
            "deal_document_id": row.id,
            "vault_file_id": row.vault_file_id,
            "document_kind": row.document_kind,
            "source_party": row.source_party,
            "as_of_date": row.as_of_date,
            "effective_date": row.effective_date,
            "review_status": row.review_status,
        } for row in document_rows],
        "outcome": ({
            "record_id": outcome.id,
            "summary": outcome.summary,
            "status": outcome_content.get("status"),
            "actual_metrics": outcome_content.get("actual_metrics") or {},
            "approved_metrics": outcome_content.get("approved_metrics") or {},
            "variances": outcome_content.get("variances") or {},
            "effective_at": outcome.effective_at,
            "source_links": outcome.source_links or {},
        } if outcome else None),
        "provenance": {
            "investment_decision_id": decision_row.id,
            "decision_package_id": package.id,
            "analysis_run_id": run.id if run else None,
            "supporting_deal_document_ids": package.supporting_deal_document_ids or [],
            "supporting_deliverable_ids": package.supporting_deliverable_ids or [],
        },
        "capabilities": {"can_view_sources": True, "can_compare": True},
    }


async def _compose_performance_learning(
    session,
    *,
    period: PropertyPerformancePeriodRow,
    property_row: PropertyRow,
    work: DealProfessionalWorkRow,
    deal: DealRow,
    review: PropertySurveillanceReviewRow | None,
    detail: bool,
) -> dict[str, Any]:
    baseline_deal_id = review.baseline_deal_id if review else deal.id
    decision = await session.scalar(select(DealInvestmentDecisionRow).where(
        DealInvestmentDecisionRow.tenant_id == period.tenant_id,
        DealInvestmentDecisionRow.deal_id == baseline_deal_id,
    ).order_by(DealInvestmentDecisionRow.decided_at.desc()).limit(1))
    baseline_run_id = (
        review.baseline_underwriting_run_id if review
        else (decision.underwriting_run_id if decision else None)
    )
    run = await session.get(DealUnderwritingRunRow, baseline_run_id) if baseline_run_id else None
    exceptions = list(review.exceptions or []) if review else []
    largest_variance = _largest_performance_variance(
        (review.comparison or {}) if review else {},
    )
    if review is None:
        performance_state = "awaiting_comparison" if period.status == "approved" else "awaiting_review"
    elif review.requires_reunderwriting or (
        largest_variance
        and largest_variance.get("direction") == "adverse"
        and largest_variance.get("material_magnitude")
    ):
        performance_state = "underperforming"
    elif (
        largest_variance
        and largest_variance.get("direction") == "favorable"
        and largest_variance.get("material_magnitude")
    ):
        performance_state = "outperforming"
    elif review.status in {"ready_for_review", "accepted", "completed"}:
        performance_state = "on_plan"
    else:
        performance_state = review.status
    original_decision = ({
        "decision_id": decision.id,
        "decision": decision.decision,
        "decision_gate_type": decision.decision_gate_type,
        "decided_at": decision.decided_at,
    } if decision else None)
    summary = {
        "performance_id": period.id,
        "workspace_id": period.workspace_id,
        "property_id": property_row.id,
        "property_name": property_row.name,
        "asset_class": property_row.asset_class,
        "location": {
            "city": property_row.city,
            "region": property_row.region,
            "country_code": property_row.country_code,
        },
        "deal_id": deal.id,
        "deal_name": deal.name,
        "deal_type": deal.deal_type,
        "measurement_period": {
            "start": period.period_start,
            "end": period.period_end,
            "type": period.period_type,
        },
        "performance_state": performance_state,
        "largest_material_variance": largest_variance,
        "actual_data_cutoff": period.period_end,
        "original_decision": original_decision,
        "updated_at": period.updated_at,
    }
    if not detail:
        return summary
    triggered_deal = (
        await session.get(DealRow, review.triggered_deal_id)
        if review and review.triggered_deal_id else None
    )
    candidate_source_ids = [period.id]
    if review:
        candidate_source_ids.append(review.id)
    candidates = list((await session.scalars(select(FirmStandardCandidateRow).where(
        FirmStandardCandidateRow.tenant_id == period.tenant_id,
        FirmStandardCandidateRow.source_object_id.in_(candidate_source_ids),
    ).order_by(FirmStandardCandidateRow.created_at.desc()))).all())
    return {
        **summary,
        "accepted_case": {
            "analysis_run_id": run.id if run else None,
            "decision_id": decision.id if decision else None,
        "assumptions": (run.assumptions or {}) if run else {},
        },
        "approved_metrics": run.metrics or {} if run else {},
        "actual_metrics": period.actual_metrics or {},
        "comparison": (review.comparison or {}) if review else {},
        "material_drivers": exceptions,
        "source_links": period.source_links or {},
        "subsequent_action": ({
            "deal_id": triggered_deal.id,
            "deal_type": triggered_deal.deal_type,
            "name": triggered_deal.name,
            "status": triggered_deal.status,
        } if triggered_deal else None),
        "standard_candidates": [{
            "candidate_id": row.id,
            "title": row.title,
            "status": row.status,
            "rationale": row.rationale,
        } for row in candidates],
        "provenance": {
            "performance_period_id": period.id,
            "surveillance_review_id": review.id if review else None,
            "baseline_deal_id": baseline_deal_id,
            "baseline_underwriting_run_id": baseline_run_id,
            "professional_work_id": work.id,
        },
        "capabilities": {
            "can_view_sources": True,
            "can_propose_standard": True,
        },
    }


def _largest_performance_variance(
    comparison: dict[str, Any],
) -> dict[str, Any] | None:
    """Return the largest comparable variance without losing its direction.

    Surveillance exceptions intentionally contain adverse material matters
    only. Performance Learning must also preserve favorable and non-material
    variance so the firm can distinguish outperformance from merely having no
    exception. The comparison remains the authoritative calculation source.
    """
    metrics = comparison.get("metrics")
    if not isinstance(metrics, dict):
        return None
    candidates: list[dict[str, Any]] = []
    for metric, metric_value in metrics.items():
        if not isinstance(metric_value, dict):
            continue
        for baseline, baseline_value in metric_value.items():
            if baseline in {"actual"} or not isinstance(baseline_value, dict):
                continue
            variance_pct = baseline_value.get("variance_pct")
            if not isinstance(variance_pct, (int, float)):
                continue
            threshold = baseline_value.get("threshold")
            material_magnitude = baseline_value.get("material_magnitude")
            if material_magnitude is None:
                # Comparisons persisted before direction-aware performance
                # learning recorded only ``material`` (adverse materiality).
                # Recover magnitude from the stored threshold so favorable
                # outperformance is not erased from historical records.
                material_magnitude = bool(
                    baseline_value.get("material")
                    or (
                        isinstance(threshold, (int, float))
                        and abs(float(variance_pct)) >= float(threshold)
                    )
                )
            if not material_magnitude:
                continue
            candidates.append({
                "metric": metric,
                "baseline": baseline,
                "actual": metric_value.get("actual"),
                "expected": baseline_value.get("value"),
                "variance": baseline_value.get("variance"),
                "variance_pct": variance_pct,
                "direction": baseline_value.get("direction") or (
                    "adverse" if baseline_value.get("adverse") else "favorable"
                ),
                "threshold": threshold,
                "material_magnitude": True,
            })
    return max(
        candidates,
        key=lambda value: abs(float(value.get("variance_pct") or 0)),
        default=None,
    )


async def _visible_workspace_ids(auth, session):
    if auth.role in {"owner", "admin", "super_admin"}:
        return list((await session.scalars(
            select(WorkspaceRow.id).where(WorkspaceRow.tenant_id == auth.tenant_id)
        )).all())
    return await list_user_visible_workspace_ids(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        session=session,
    )


def _firm_user_name(row: UserRow) -> str:
    profile = row.profile or {}
    first_name = str(profile.get("first_name") or "").strip()
    last_name = str(profile.get("last_name") or "").strip()
    return " ".join(value for value in (first_name, last_name) if value) or (
        row.username or row.email
    )


async def _workspace_name_map(session, rows) -> dict[str, str]:
    workspace_ids = {row.workspace_id for row in rows}
    if not workspace_ids:
        return {}
    workspaces = list((await session.scalars(
        select(WorkspaceRow).where(WorkspaceRow.id.in_(workspace_ids)),
    )).all())
    return {workspace.id: workspace.name for workspace in workspaces}


def _serialize_summary(row, workspace_names):
    metrics = row.base_metrics or {}
    return {
        "precedent_id": row.id,
        "deal_id": row.deal_id,
        "workspace_id": row.workspace_id,
        "workspace_name": workspace_names.get(row.workspace_id, row.workspace_id),
        "property_name": row.property_name,
        "asset_class": row.asset_class,
        "location": {
            "city": row.city,
            "region": row.region,
            "country_code": row.country_code,
        },
        "deal_name": row.deal_name,
        "deal_type": row.deal_type,
        "currency": row.currency,
        "purchase_price": row.purchase_price,
        "recommendation": row.recommendation,
        "decision": row.decision,
        "conditions": row.conditions or [],
        "base_metrics": {
            key: metrics.get(key)
            for key in (
                "net_operating_income", "going_in_cap_rate", "implied_value",
                "max_loan", "binding_constraint", "dscr", "debt_yield",
                "equity_required", "cash_on_cash",
            )
        },
        "decided_at": row.decided_at,
    }


async def _load_intelligence_context(session, rows) -> dict[str, dict[str, Any]]:
    """Batch-resolve user-facing references for Firm Intelligence rows."""
    if not rows:
        return {
            "workspaces": {},
            "deals": {},
            "properties": {},
            "artifacts": {},
            "vault_files": {},
        }
    tenant_id = rows[0].tenant_id
    workspace_ids = {row.workspace_id for row in rows}
    deal_ids = {row.deal_id for row in rows if row.deal_id}
    artifact_ids: set[str] = set()
    vault_file_ids: set[str] = set()
    for row in rows:
        found_artifacts, found_files = _source_entity_ids(row.source_links or {})
        artifact_ids.update(found_artifacts)
        vault_file_ids.update(found_files)

    workspaces = list((await session.scalars(
        select(WorkspaceRow).where(
            WorkspaceRow.tenant_id == tenant_id,
            WorkspaceRow.id.in_(workspace_ids),
        ),
    )).all()) if workspace_ids else []
    deals = list((await session.scalars(
        select(DealRow).where(
            DealRow.tenant_id == tenant_id,
            DealRow.id.in_(deal_ids),
        ),
    )).all()) if deal_ids else []
    property_ids = {deal.property_id for deal in deals if deal.property_id}
    properties = list((await session.scalars(
        select(PropertyRow).where(
            PropertyRow.tenant_id == tenant_id,
            PropertyRow.id.in_(property_ids),
        ),
    )).all()) if property_ids else []
    artifacts = list((await session.scalars(
        select(ArtifactRow).where(
            ArtifactRow.tenant_id == tenant_id,
            ArtifactRow.id.in_(artifact_ids),
        ),
    )).all()) if artifact_ids else []
    vault_files = list((await session.scalars(
        select(VaultFileRow).where(
            VaultFileRow.tenant_id == tenant_id,
            VaultFileRow.id.in_(vault_file_ids),
        ),
    )).all()) if vault_file_ids else []
    return {
        "workspaces": {row.id: row for row in workspaces},
        "deals": {row.id: row for row in deals},
        "properties": {row.id: row for row in properties},
        "artifacts": {row.id: row for row in artifacts},
        "vault_files": {row.id: row for row in vault_files},
    }


def _source_entity_ids(source_links) -> tuple[set[str], set[str]]:
    artifact_ids: set[str] = set()
    vault_file_ids: set[str] = set()

    def visit(value, key: str | None = None) -> None:
        if isinstance(value, dict):
            for child_key, child_value in value.items():
                visit(child_value, str(child_key))
            return
        if isinstance(value, list):
            for item in value:
                visit(item, key)
            return
        if not isinstance(value, str) or not key:
            return
        if key == "artifact_id" or key.endswith("_artifact_id"):
            artifact_ids.add(value)
        if key == "vault_file_id" or key.endswith("_vault_file_id"):
            vault_file_ids.add(value)

    visit(source_links)
    return artifact_ids, vault_file_ids


def _serialize_references(row, context):
    workspace = context["workspaces"].get(row.workspace_id)
    deal = context["deals"].get(row.deal_id) if row.deal_id else None
    property_row = (
        context["properties"].get(deal.property_id)
        if deal and deal.property_id else None
    )
    artifact_ids, vault_file_ids = _source_entity_ids(row.source_links or {})
    return {
        "workspace": {
            "workspace_id": row.workspace_id,
            "name": workspace.name if workspace else row.workspace_id,
        },
        "deal": {
            "deal_id": deal.id,
            "name": deal.name,
            "deal_type": deal.deal_type,
            "stage": deal.stage,
            "status": deal.status,
        } if deal else None,
        "property": {
            "property_id": property_row.id,
            "name": property_row.name,
            "asset_class": property_row.asset_class,
            "location": {
                "city": property_row.city,
                "region": property_row.region,
                "country_code": property_row.country_code,
            },
        } if property_row else None,
        "artifacts": [
            {
                "artifact_id": artifact.id,
                "title": artifact.title,
                "format": artifact.format,
            }
            for artifact_id in sorted(artifact_ids)
            if (artifact := context["artifacts"].get(artifact_id)) is not None
        ],
        "vault_files": [
            {
                "vault_file_id": vault_file.id,
                "filename": vault_file.filename,
                "document_type": vault_file.document_type,
                "status": vault_file.status,
                "version": vault_file.version,
            }
            for vault_file_id in sorted(vault_file_ids)
            if (
                vault_file := context["vault_files"].get(vault_file_id)
            ) is not None
        ],
    }


def _serialize_intelligence_record(row, context):
    return {
        "record_id": row.id,
        "workspace_id": row.workspace_id,
        "deal_id": row.deal_id,
        "record_type": row.record_type,
        "title": row.title,
        "summary": row.summary,
        "content": row.content or {},
        "source_links": row.source_links or {},
        "tags": row.tags or [],
        "asset_class": row.asset_class,
        "deal_type": row.deal_type,
        "location": {
            "city": row.city,
            "region": row.region,
            "country_code": row.country_code,
        },
        "effective_at": row.effective_at,
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "references": _serialize_references(row, context),
    }


def _serialize_outcome_comparison(row, context):
    content = row.content or {}
    approved_metrics = dict(content.get("approved_metrics") or {})
    actual_metrics = dict(content.get("actual_metrics") or {})
    variances = dict(content.get("variances") or {})
    variance_percentages = {}
    for key, variance in variances.items():
        approved = approved_metrics.get(key)
        if (
            isinstance(approved, (int, float))
            and not isinstance(approved, bool)
            and approved != 0
            and isinstance(variance, (int, float))
            and not isinstance(variance, bool)
        ):
            variance_percentages[key] = float(variance) / abs(float(approved))
    return {
        "record_id": row.id,
        "effective_at": row.effective_at,
        "status": content.get("status"),
        "summary": row.summary,
        "actual_metrics": actual_metrics,
        "approved_metrics": approved_metrics,
        "variances": variances,
        "variance_percentages": variance_percentages,
        "source_links": row.source_links or {},
        "references": _serialize_references(row, context),
    }


def _serialize_detail(row, workspace_names):
    return {
        **_serialize_summary(row, workspace_names),
        "property_id": row.property_id,
        "gross_leasable_area": row.gross_leasable_area,
        "area_unit": row.area_unit,
        "as_of_date": row.as_of_date,
        "rationale": row.rationale,
        "investment_thesis": row.investment_thesis or [],
        "key_risks": row.key_risks or [],
        "assumptions": row.assumptions or {},
        "scenario_metrics": {
            "base": row.base_metrics or {},
            "downside": row.downside_metrics or {},
            "upside": row.upside_metrics or {},
        },
        "source_snapshot": row.source_snapshot or {},
        "source_links": {
            "underwriting_run_id": row.underwriting_run_id,
            "decision_package_id": row.decision_package_id,
            "investment_decision_id": row.investment_decision_id,
            "model_artifact_id": row.model_artifact_id,
            "memo_artifact_id": row.memo_artifact_id,
        },
    }
