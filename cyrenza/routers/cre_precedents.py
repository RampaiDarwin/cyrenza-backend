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
    list_user_visible_workspace_ids,
    require_admin,
    require_workspace_member,
)
from cyrenza.cre.firm_intelligence_publication import (
    FirmIntelligencePublicationConflictError,
    create_firm_publication,
    get_firm_publication,
    list_firm_publications,
    publication_metadata,
    publication_snapshot,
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
    DealRow,
    DealUnderwritingPrecedentRow,
    DealUnderwritingRunRow,
    FirmIntelligenceRecordRow,
    FirmStandardCandidateRow,
    ProfessionalWorkEvidenceRow,
    ProfessionalWorkRow,
    PropertyPerformancePeriodRow,
    PropertyRow,
    PropertySurveillanceReviewRow,
    UserRow,
    VaultFileRow,
    WorkspaceRow,
)
from cyrenza.security.audit import log_security_event
from cyrenza.security.deal_access import (
    excluded_deal_ids_for_user,
    require_deal_access,
)
from cyrenza.vault.acl import authorized_vault_files

router = APIRouter(tags=["cre-firm-intelligence"])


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
    """One deliberately published and redacted precedent snapshot."""

    precedent_id: str
    title: str
    summary: str
    deal_type: str | None = None
    asset_class: str | None = None
    location: IntelligenceLocationResponse
    decision: str | None = None
    recommendation: str | None = None
    material_conditions: list[Any] = Field(default_factory=list)
    effective_at: datetime | None = None
    published_at: datetime
    published_by_user_id: str | None = None


class DealPrecedentDetailResponse(DealPrecedentSummaryResponse):
    snapshot: dict[str, Any]
    source_access: Literal["available", "restricted"]
    source: dict[str, Any] | None = None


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
    """One deliberately published and redacted performance lesson."""

    performance_id: str
    title: str
    summary: str
    asset_class: str | None = None
    location: IntelligenceLocationResponse
    deal_type: str | None = None
    measurement_period: dict[str, Any] = Field(default_factory=dict)
    performance_state: str | None = None
    largest_material_variance: dict[str, Any] | None = None
    effective_at: datetime | None = None
    published_at: datetime
    published_by_user_id: str | None = None


class PerformanceLearningDetailResponse(PerformanceLearningSummaryResponse):
    snapshot: dict[str, Any]
    source_access: Literal["available", "restricted"]
    source: dict[str, Any] | None = None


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


class FirmIntelligencePublicationCreate(BaseModel):
    """The exact redacted scope an authorized publisher intends to share."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    publication_workspace_id: str = Field(..., min_length=1, max_length=36)
    title: str = Field(..., min_length=3, max_length=255)
    summary: str = Field(..., min_length=10, max_length=4000)
    include_fields: list[str] = Field(default_factory=list, max_length=20)


class FirmIntelligencePublicationResponse(BaseModel):
    publication_id: str
    family: Literal["precedent", "performance"]
    title: str
    summary: str
    published_at: datetime
    published_by_user_id: str | None = None
    snapshot: dict[str, Any]


_PRECEDENT_PUBLICATION_FIELDS = frozenset({
    "subject",
    "location",
    "rationale",
    "recommendation",
    "material_conditions",
    "headline_economics",
})
_PERFORMANCE_PUBLICATION_FIELDS = frozenset({
    "property_name",
    "location",
    "largest_material_variance",
    "actual_metrics",
    "comparison",
    "material_drivers",
})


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


@router.post(
    "/firm-intelligence/precedent/{decision_id}/publish",
    status_code=201,
    response_model=FirmIntelligencePublicationResponse,
)
async def publish_deal_precedent(
    decision_id: str,
    body: FirmIntelligencePublicationCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Deliberately publish a bounded Decision snapshot to the firm library."""

    require_admin(auth)
    await _require_publication_destination(
        body.publication_workspace_id,
        auth=auth,
        session=session,
    )
    await require_workspace_member(
        body.publication_workspace_id,
        auth,
        session,
        min_role="admin",
    )
    include_fields = _validated_publication_fields(
        body.include_fields,
        allowed=_PRECEDENT_PUBLICATION_FIELDS,
    )
    decision_row = await session.scalar(
        select(DealInvestmentDecisionRow)
        .where(
            DealInvestmentDecisionRow.id == decision_id,
            DealInvestmentDecisionRow.tenant_id == auth.tenant_id,
        )
        .with_for_update(),
    )
    if decision_row is None or decision_row.decision_gate_type != "final":
        raise HTTPException(404, "Final Deal Decision not found")
    deal = await require_deal_access(
        deal_id=decision_row.deal_id,
        auth=auth,
        session=session,
        min_role="admin",
    )
    package = await session.get(
        DealDecisionPackageRow,
        decision_row.decision_package_id,
    )
    if package is None or package.tenant_id != auth.tenant_id:
        raise HTTPException(409, "Decision source state is incomplete")
    property_row = (
        await session.get(PropertyRow, deal.property_id)
        if deal.property_id else None
    )
    outcome = (await _outcomes_by_deal(
        session,
        tenant_id=auth.tenant_id,
        deal_ids=[deal.id],
    )).get(deal.id)
    composed = await _compose_deal_precedent(
        session,
        decision_row=decision_row,
        deal=deal,
        property_row=property_row,
        package=package,
        outcome=outcome,
        detail=True,
    )
    snapshot: dict[str, Any] = {
        "deal_type": deal.deal_type,
        "asset_class": property_row.asset_class if property_row else None,
        "decision": decision_row.decision,
        "decision_gate_type": decision_row.decision_gate_type,
        "decided_at": decision_row.decided_at.isoformat(),
    }
    optional_values = {
        "subject": composed.get("subject"),
        "location": composed.get("location"),
        "rationale": composed.get("rationale"),
        "recommendation": composed.get("recommendation"),
        "material_conditions": composed.get("material_conditions") or [],
        "headline_economics": composed.get("headline_economics") or {},
    }
    snapshot.update({
        field: optional_values[field]
        for field in include_fields
    })
    try:
        publication = await create_firm_publication(
            session,
            tenant_id=auth.tenant_id,
            publication_workspace_id=body.publication_workspace_id,
            publisher_user_id=auth.user_id,
            family="precedent",
            title=body.title,
            summary=body.summary,
            snapshot=snapshot,
            source_links={
                "source_kind": "investment_decision",
                "source_decision_id": decision_row.id,
                "source_deal_id": deal.id,
                "source_workspace_id": deal.workspace_id,
                "source_decision_package_id": package.id,
            },
            source_key=f"investment_decision:{decision_row.id}",
            deal_type=deal.deal_type,
            asset_class=property_row.asset_class if property_row else None,
            location=(
                composed.get("location")
                if "location" in include_fields else None
            ),
            effective_at=decision_row.decided_at,
        )
    except FirmIntelligencePublicationConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await log_security_event(
        "firm_intelligence_published",
        auth.tenant_id,
        auth.user_id,
        resource_type="firm_intelligence_publication",
        resource_id=publication.id,
        details={
            "family": "precedent",
            "source_decision_id": decision_row.id,
            "destination_workspace_id": body.publication_workspace_id,
            "included_fields": sorted(include_fields),
        },
        db=session,
    )
    await session.commit()
    await session.refresh(publication)
    return _publication_envelope(publication)


@router.post(
    "/firm-intelligence/performance/{performance_id}/publish",
    status_code=201,
    response_model=FirmIntelligencePublicationResponse,
)
async def publish_performance_learning(
    performance_id: str,
    body: FirmIntelligencePublicationCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Publish reviewed Performance Learning; approval alone is insufficient."""

    require_admin(auth)
    await _require_publication_destination(
        body.publication_workspace_id,
        auth=auth,
        session=session,
    )
    include_fields = _validated_publication_fields(
        body.include_fields,
        allowed=_PERFORMANCE_PUBLICATION_FIELDS,
    )
    period = await session.scalar(
        select(PropertyPerformancePeriodRow)
        .where(
            PropertyPerformancePeriodRow.id == performance_id,
            PropertyPerformancePeriodRow.tenant_id == auth.tenant_id,
        )
        .with_for_update(),
    )
    if period is None or period.status != "approved":
        raise HTTPException(404, "Approved performance period not found")
    await require_workspace_member(
        period.workspace_id,
        auth,
        session,
        min_role="admin",
    )
    work = await session.get(ProfessionalWorkRow, period.professional_work_id)
    property_row = await session.get(PropertyRow, period.property_id)
    if (
        work is None
        or property_row is None
        or work.status != "accepted"
    ):
        raise HTTPException(
            409,
            "Performance Learning requires accepted professional work",
        )
    review = await session.scalar(
        select(PropertySurveillanceReviewRow)
        .where(
            PropertySurveillanceReviewRow.performance_period_id == period.id,
            PropertySurveillanceReviewRow.reviewed_at.is_not(None),
            PropertySurveillanceReviewRow.reviewed_by_user_id.is_not(None),
        )
        .order_by(PropertySurveillanceReviewRow.reviewed_at.desc())
        .limit(1),
    )
    if review is None:
        raise HTTPException(
            409,
            "Performance Learning requires a completed professional review",
        )
    deal = (
        await require_deal_access(
            deal_id=work.deal_context_id,
            auth=auth,
            session=session,
            min_role="admin",
        )
        if work.deal_context_id else None
    )
    composed = await _compose_performance_learning(
        session,
        period=period,
        property_row=property_row,
        work=work,
        deal=deal,
        review=review,
        detail=True,
    )
    snapshot: dict[str, Any] = {
        "deal_type": deal.deal_type if deal else None,
        "asset_class": property_row.asset_class,
        "measurement_period": composed.get("measurement_period") or {},
        "performance_state": composed.get("performance_state"),
    }
    optional_values = {
        "property_name": property_row.name,
        "location": composed.get("location"),
        "largest_material_variance": composed.get("largest_material_variance"),
        "actual_metrics": composed.get("actual_metrics") or {},
        "comparison": composed.get("comparison") or {},
        "material_drivers": composed.get("material_drivers") or [],
    }
    snapshot.update({
        field: optional_values[field]
        for field in include_fields
    })
    try:
        publication = await create_firm_publication(
            session,
            tenant_id=auth.tenant_id,
            publication_workspace_id=body.publication_workspace_id,
            publisher_user_id=auth.user_id,
            family="performance",
            title=body.title,
            summary=body.summary,
            snapshot=snapshot,
            source_links={
                "source_kind": "property_performance_period",
                "source_performance_id": period.id,
                "source_professional_work_id": work.id,
                "source_workspace_id": period.workspace_id,
                "source_property_id": property_row.id,
                "source_deal_id": deal.id if deal else None,
                "source_surveillance_review_id": review.id,
            },
            source_key=f"property_performance_period:{period.id}",
            deal_type=deal.deal_type if deal else None,
            asset_class=property_row.asset_class,
            location=(
                composed.get("location")
                if "location" in include_fields else None
            ),
            effective_at=datetime.combine(
                period.period_end,
                datetime.min.time(),
                tzinfo=UTC,
            ),
        )
    except FirmIntelligencePublicationConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await log_security_event(
        "firm_intelligence_published",
        auth.tenant_id,
        auth.user_id,
        resource_type="firm_intelligence_publication",
        resource_id=publication.id,
        details={
            "family": "performance",
            "source_performance_id": period.id,
            "destination_workspace_id": body.publication_workspace_id,
            "included_fields": sorted(include_fields),
        },
        db=session,
    )
    await session.commit()
    await session.refresh(publication)
    return _publication_envelope(publication)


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
    """List only snapshots that an authorized publisher shared deliberately."""

    del property_id, decided_by_user_id, currency, outcome_state, outcome_recorded
    rows = await list_firm_publications(
        session,
        tenant_id=auth.tenant_id,
        family="precedent",
    )
    if workspace_id:
        await require_workspace_member(
            workspace_id,
            auth,
            session,
            min_role="viewer",
        )
        await _require_shared_publication_workspace(
            workspace_id,
            auth=auth,
            session=session,
            min_role="viewer",
        )
        rows = [row for row in rows if row.workspace_id == workspace_id]
    composed = [_published_precedent_summary(row) for row in rows]
    normalized_query = (q or "").casefold()
    normalized_location = (location or "").casefold()
    composed = [
        item for item in composed
        if (
            not normalized_query
            or normalized_query in item["title"].casefold()
            or normalized_query in item["summary"].casefold()
        )
        and (not deal_type or item.get("deal_type") == deal_type)
        and (not asset_class or item.get("asset_class") == asset_class)
        and (not decision or item.get("decision") == decision)
        and (
            not country_code
            or item["location"].get("country_code") == country_code.upper()
        )
        and (not region or item["location"].get("region") == region)
        and (not city or item["location"].get("city") == city)
        and (
            not normalized_location
            or normalized_location in " ".join(
                str(value or "").casefold()
                for value in item["location"].values()
            )
        )
        and (
            not decision_gate_type
            or publication_snapshot(
                next(row for row in rows if row.id == item["precedent_id"]),
            ).get("decision_gate_type") == decision_gate_type
        )
        and (
            not decision_from
            or (
                item.get("effective_at") is not None
                and item["effective_at"] >= decision_from
            )
        )
        and (
            not decision_to
            or (
                item.get("effective_at") is not None
                and item["effective_at"] <= decision_to
            )
        )
    ]
    total = len(composed)
    page = composed[offset:offset + limit]
    return {
        "count": len(page), "total": total, "offset": offset, "limit": limit,
        "has_more": offset + len(page) < total, "precedents": page,
        "capabilities": {
            "can_view": True,
            "can_compare": True,
            "can_publish": auth.role in {"owner", "admin", "super_admin"},
        },
        "provenance": {
            "record_unit": "firm_publication_snapshot",
            "composition": "deliberate_redacted_precedent_publication",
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
    publication = await get_firm_publication(
        session,
        tenant_id=auth.tenant_id,
        publication_id=precedent_id,
        family="precedent",
    )
    if publication is None:
        raise HTTPException(404, "Deal Precedent not found")
    source = await _authorized_publication_source(
        publication,
        auth=auth,
        session=session,
    )
    return {
        **_published_precedent_summary(publication),
        "snapshot": publication_snapshot(publication),
        "source_access": "available" if source else "restricted",
        "source": source,
    }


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
    del property_id
    rows = await list_firm_publications(
        session,
        tenant_id=auth.tenant_id,
        family="performance",
    )
    if workspace_id:
        await require_workspace_member(
            workspace_id,
            auth,
            session,
            min_role="viewer",
        )
        await _require_shared_publication_workspace(
            workspace_id,
            auth=auth,
            session=session,
            min_role="viewer",
        )
        rows = [row for row in rows if row.workspace_id == workspace_id]
    composed = [_published_performance_summary(row) for row in rows]
    normalized_query = (q or "").casefold()
    normalized_location = (location or "").casefold()
    composed = [
        item for item in composed
        if (
            not normalized_query
            or normalized_query in item["title"].casefold()
            or normalized_query in item["summary"].casefold()
        )
        and (
            not performance_state
            or item.get("performance_state") == performance_state
        )
        and (not deal_type or item.get("deal_type") == deal_type)
        and (not asset_class or item.get("asset_class") == asset_class)
        and (
            not country_code
            or item["location"].get("country_code") == country_code.upper()
        )
        and (not region or item["location"].get("region") == region)
        and (
            not normalized_location
            or normalized_location in " ".join(
                str(value or "").casefold()
                for value in item["location"].values()
            )
        )
        and (
            not period_start
            or (
                (start_date := _publication_period_date(item, "start")) is not None
                and start_date >= period_start
            )
        )
        and (
            not period_end
            or (
                (end_date := _publication_period_date(item, "end")) is not None
                and end_date <= period_end
            )
        )
        and (
            not metric
            or (item.get("largest_material_variance") or {}).get("metric")
            == metric
        )
        and (
            not variance_direction
            or (item.get("largest_material_variance") or {}).get("direction")
            == variance_direction
        )
    ]
    total = len(composed)
    page = composed[offset:offset + limit]
    return {
        "count": len(page), "total": total, "offset": offset, "limit": limit,
        "has_more": offset + len(page) < total, "performance": page,
        "capabilities": {
            "can_view": True,
            "can_propose_standard": True,
            "can_publish": auth.role in {"owner", "admin", "super_admin"},
        },
        "provenance": {
            "record_unit": "firm_publication_snapshot",
            "composition": "deliberate_redacted_performance_publication",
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
    publication = await get_firm_publication(
        session,
        tenant_id=auth.tenant_id,
        publication_id=performance_id,
        family="performance",
    )
    if publication is None:
        raise HTTPException(404, "Performance Learning record not found")
    source = await _authorized_publication_source(
        publication,
        auth=auth,
        session=session,
    )
    return {
        **_published_performance_summary(publication),
        "snapshot": publication_snapshot(publication),
        "source_access": "available" if source else "restricted",
        "source": source,
    }


@router.post(
    "/deals/{deal_id}/outcomes",
    status_code=201,
    response_model=FirmIntelligenceRecordEnvelope,
    include_in_schema=False,
)
async def record_deal_outcome(
    deal_id: str,
    body: DealOutcomeCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Record actual Deal performance against the approved underwriting."""
    deal = await require_deal_access(
        deal_id=deal_id,
        auth=auth,
        session=session,
        min_role="editor",
    )
    await require_workspace_member(
        deal.workspace_id,
        auth,
        session,
        min_role="editor",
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
    include_in_schema=False,
)
async def get_deal_outcome_input_schema(
    deal_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await require_deal_access(
        deal_id=deal_id,
        auth=auth,
        session=session,
    )
    await require_workspace_member(
        deal.workspace_id,
        auth,
        session,
        min_role="viewer",
    )
    return {"deal_id": deal.id, **outcome_schema(deal.deal_type)}


@router.get(
    "/firm-intelligence/outcome-comparisons",
    response_model=OutcomeComparisonListResponse,
    include_in_schema=False,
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
    include_in_schema=False,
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
    include_in_schema=False,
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
    include_in_schema=False,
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
    include_in_schema=False,
)
async def list_comparable_precedents(
    deal_id: str,
    limit: int = Query(10, ge=1, le=50),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await require_deal_access(
        deal_id=deal_id,
        auth=auth,
        session=session,
    )
    await require_workspace_member(
        deal.workspace_id,
        auth,
        session,
        min_role="viewer",
    )
    property_row = (
        await session.get(PropertyRow, deal.property_id)
        if deal.property_id else None
    )
    visible_ids = await _visible_workspace_ids(auth, session)
    excluded_deal_ids = await excluded_deal_ids_for_user(
        auth=auth,
        session=session,
    )
    candidate_stmt = select(DealUnderwritingPrecedentRow).where(
            DealUnderwritingPrecedentRow.tenant_id == auth.tenant_id,
            DealUnderwritingPrecedentRow.workspace_id.in_(visible_ids),
            DealUnderwritingPrecedentRow.deal_id != deal.id,
        )
    if excluded_deal_ids:
        candidate_stmt = candidate_stmt.where(
            DealUnderwritingPrecedentRow.deal_id.not_in(excluded_deal_ids),
        )
    candidates = list((await session.scalars(
        candidate_stmt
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


def _validated_publication_fields(
    values: list[str],
    *,
    allowed: frozenset[str],
) -> set[str]:
    normalized = {str(value).strip() for value in values if str(value).strip()}
    unsupported = sorted(normalized - allowed)
    if unsupported:
        raise HTTPException(
            422,
            {
                "code": "unsupported_publication_field",
                "unsupported": unsupported,
                "allowed": sorted(allowed),
            },
        )
    return normalized


async def _require_shared_publication_workspace(
    workspace_id: str,
    *,
    auth: AuthContext,
    session,
    min_role: str,
) -> WorkspaceRow:
    workspace = await session.get(WorkspaceRow, workspace_id)
    if (
        workspace is None
        or workspace.tenant_id != auth.tenant_id
        or not workspace.is_active
    ):
        raise HTTPException(404, "Publication workspace not found")
    if workspace.is_personal:
        raise HTTPException(
            409,
            "Firm Intelligence must be published into a shared workspace",
        )
    await require_workspace_member(
        workspace.id,
        auth,
        session,
        min_role=min_role,
    )
    return workspace


async def _require_publication_destination(
    workspace_id: str,
    *,
    auth: AuthContext,
    session,
) -> WorkspaceRow:
    return await _require_shared_publication_workspace(
        workspace_id,
        auth=auth,
        session=session,
        min_role="admin",
    )


def _publication_envelope(row: FirmIntelligenceRecordRow) -> dict[str, Any]:
    metadata = publication_metadata(row)
    return {
        "publication_id": row.id,
        "family": metadata["family"],
        "title": row.title,
        "summary": row.summary,
        "published_at": metadata["published_at"],
        "published_by_user_id": metadata["published_by_user_id"],
        "snapshot": publication_snapshot(row),
    }


def _published_precedent_summary(
    row: FirmIntelligenceRecordRow,
) -> dict[str, Any]:
    metadata = publication_metadata(row)
    snapshot = publication_snapshot(row)
    return {
        "precedent_id": row.id,
        "title": row.title,
        "summary": row.summary,
        "deal_type": row.deal_type,
        "asset_class": row.asset_class,
        "location": metadata["location"],
        "decision": snapshot.get("decision"),
        "recommendation": snapshot.get("recommendation"),
        "material_conditions": snapshot.get("material_conditions") or [],
        "effective_at": row.effective_at,
        "published_at": metadata["published_at"],
        "published_by_user_id": metadata["published_by_user_id"],
    }


def _published_performance_summary(
    row: FirmIntelligenceRecordRow,
) -> dict[str, Any]:
    metadata = publication_metadata(row)
    snapshot = publication_snapshot(row)
    return {
        "performance_id": row.id,
        "title": row.title,
        "summary": row.summary,
        "asset_class": row.asset_class,
        "location": metadata["location"],
        "deal_type": row.deal_type,
        "measurement_period": snapshot.get("measurement_period") or {},
        "performance_state": snapshot.get("performance_state"),
        "largest_material_variance": snapshot.get("largest_material_variance"),
        "effective_at": row.effective_at,
        "published_at": metadata["published_at"],
        "published_by_user_id": metadata["published_by_user_id"],
    }


def _publication_period_date(
    item: dict[str, Any],
    field: Literal["start", "end"],
) -> date | None:
    value = (item.get("measurement_period") or {}).get(field)
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            return None
    return None


async def _authorized_publication_source(
    publication: FirmIntelligenceRecordRow,
    *,
    auth: AuthContext,
    session,
) -> dict[str, Any] | None:
    """Return source identifiers only after rechecking current authority.

    A published snapshot remains readable after a source wall or membership
    change.  Its private source coordinates do not.  This is deliberate: the
    publication is institutional knowledge; the underlying Deal/Work remains
    governed by its own current access boundary.
    """

    links = dict(publication.source_links or {})
    source_workspace_id = str(links.get("source_workspace_id") or "")
    source_deal_id = str(links.get("source_deal_id") or "")
    try:
        if source_workspace_id:
            await require_workspace_member(
                source_workspace_id,
                auth,
                session,
                min_role="viewer",
            )
        if source_deal_id:
            await require_deal_access(
                deal_id=source_deal_id,
                auth=auth,
                session=session,
            )
        source_work_id = str(links.get("source_professional_work_id") or "")
        if source_work_id:
            work = await session.get(ProfessionalWorkRow, source_work_id)
            if (
                work is None
                or work.tenant_id != auth.tenant_id
                or work.workspace_id != source_workspace_id
            ):
                return None
            evidence_ids = list((await session.scalars(
                select(ProfessionalWorkEvidenceRow.vault_file_id).where(
                    ProfessionalWorkEvidenceRow.tenant_id == auth.tenant_id,
                    ProfessionalWorkEvidenceRow.professional_work_id == work.id,
                ),
            )).all())
            if evidence_ids:
                authorized = await authorized_vault_files(
                    tenant_id=auth.tenant_id,
                    workspace_id=work.workspace_id,
                    user_id=auth.user_id,
                    db=session,
                    requested_ids=evidence_ids,
                    latest_only=False,
                    tenant_role=auth.role,
                )
                if {row.id for row in authorized} != set(evidence_ids):
                    return None
    except HTTPException:
        return None
    return {
        key: value
        for key, value in links.items()
        if key.startswith("source_") and value is not None
    }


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

    work_rows = list((await session.scalars(select(ProfessionalWorkRow).where(
        ProfessionalWorkRow.tenant_id == deal.tenant_id,
        ProfessionalWorkRow.deal_context_id == deal.id,
        ProfessionalWorkRow.created_at <= decision_row.decided_at,
    ).order_by(ProfessionalWorkRow.created_at))).all())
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
            "accepted_at": row.accepted_at,
        } for row in work_rows if row.status == "accepted"],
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
    work: ProfessionalWorkRow,
    deal: DealRow | None,
    review: PropertySurveillanceReviewRow | None,
    detail: bool,
) -> dict[str, Any]:
    baseline_deal_id = review.baseline_deal_id if review else (deal.id if deal else None)
    decision = await session.scalar(select(DealInvestmentDecisionRow).where(
        DealInvestmentDecisionRow.tenant_id == period.tenant_id,
        DealInvestmentDecisionRow.deal_id == baseline_deal_id,
    ).order_by(DealInvestmentDecisionRow.decided_at.desc()).limit(1)) if baseline_deal_id else None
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
        "professional_work_id": work.id,
        "professional_work_title": work.title,
        "deal_id": deal.id if deal else None,
        "deal_name": deal.name if deal else None,
        "deal_type": deal.deal_type if deal else None,
        "currency": deal.currency if deal else None,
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
    candidates = list((await session.scalars(
        select(FirmStandardCandidateRow).where(
            FirmStandardCandidateRow.tenant_id == period.tenant_id,
            FirmStandardCandidateRow.source_object_id.in_(
                candidate_source_ids,
            ),
        ).order_by(FirmStandardCandidateRow.created_at.desc()),
    )).all())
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
