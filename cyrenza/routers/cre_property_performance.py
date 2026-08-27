"""Property performance, covenant, surveillance, and lifecycle Deal APIs."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.cre.property_performance import (
    PropertyPerformanceConflictError,
    approve_performance_period,
    create_lifecycle_deal,
    create_surveillance_review,
    evaluate_property_covenants,
)
from cyrenza.cre.surveillance_evidence import (
    SurveillanceEvidenceError,
    build_surveillance_metrics,
)
from cyrenza.models import (
    DealProfessionalWorkRow,
    DealPropertyLinkRow,
    DealRow,
    DealUnderwritingRunRow,
    PropertyAssetEventRow,
    PropertyBusinessPlanMilestoneRow,
    PropertyCovenantDefinitionRow,
    PropertyLifecycleDealLinkRow,
    PropertyPerformancePeriodRow,
    PropertyRow,
    PropertySurveillanceReviewRow,
)

router = APIRouter(tags=["cre-property-performance"])


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PerformancePeriodCreate(_StrictModel):
    professional_work_id: str = Field(..., min_length=1, max_length=36)
    period_start: date
    period_end: date
    period_type: Literal["monthly", "quarterly", "annual", "trailing_twelve_months"]
    metric_bindings: dict[str, str]

    @model_validator(mode="after")
    def valid_period(self):
        if self.period_end < self.period_start:
            raise ValueError("period_end cannot precede period_start")
        if not self.metric_bindings:
            raise ValueError("metric_bindings are required")
        return self


class CovenantCreate(_StrictModel):
    name: str = Field(..., min_length=3, max_length=255)
    covenant_type: str = Field(..., min_length=2, max_length=40)
    metric_path: str = Field(..., min_length=3, max_length=255)
    operator: Literal["gt", "gte", "lt", "lte", "eq"]
    threshold: Decimal
    unit: str | None = Field(None, max_length=24)
    effective_from: date
    effective_to: date | None = None
    cure_terms: dict[str, Any] = Field(default_factory=dict)
    source_links: dict[str, Any]

    @model_validator(mode="after")
    def valid_dates(self):
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to cannot precede effective_from")
        if not self.source_links:
            raise ValueError("Covenant source_links are required")
        return self


class AssetEventCreate(_StrictModel):
    event_type: Literal[
        "lease",
        "tenant",
        "capital",
        "valuation",
        "financing",
        "physical",
        "environmental",
        "legal",
        "insurance",
        "tax",
        "market",
    ]
    effective_date: date
    title: str = Field(..., min_length=3, max_length=255)
    description: str = Field(..., min_length=3, max_length=10000)
    economic_impact: dict[str, Any] = Field(default_factory=dict)
    source_links: dict[str, Any] = Field(default_factory=dict)


class MilestoneCreate(_StrictModel):
    originating_deal_id: str | None = Field(None, max_length=36)
    name: str = Field(..., min_length=3, max_length=255)
    category: str = Field(..., min_length=2, max_length=48)
    target_date: date
    target: dict[str, Any]
    source_links: dict[str, Any] = Field(default_factory=dict)


class MilestoneUpdate(_StrictModel):
    status: Literal["pending", "on_track", "at_risk", "completed", "missed"]
    actual: dict[str, Any] = Field(default_factory=dict)
    source_links: dict[str, Any] = Field(default_factory=dict)


class SurveillanceCreate(_StrictModel):
    performance_period_id: str = Field(..., min_length=1, max_length=36)
    baseline_deal_id: str = Field(..., min_length=1, max_length=36)
    baseline_underwriting_run_id: str = Field(..., min_length=1, max_length=36)
    materiality_thresholds: dict[str, float] = Field(default_factory=dict)


class LifecycleDealCreate(_StrictModel):
    deal_type: Literal["asset_review", "refinance", "workout"]
    reason: str = Field(..., min_length=10, max_length=10000)


class PerformancePeriodResponse(BaseModel):
    performance_period_id: str
    property_id: str
    professional_work_id: str
    period_start: date
    period_end: date
    period_type: str
    status: str
    actual_metrics: dict[str, Any]
    budget_metrics: dict[str, Any]
    business_plan_metrics: dict[str, Any]
    operating_statement: dict[str, Any]
    rent_roll_summary: dict[str, Any]
    debt_snapshot: dict[str, Any]
    valuation_snapshot: dict[str, Any]
    capex_snapshot: dict[str, Any]
    source_links: dict[str, Any]
    approved_by_user_id: str | None
    approved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CovenantResponse(BaseModel):
    covenant_definition_id: str
    property_id: str
    name: str
    covenant_type: str
    metric_path: str
    operator: str
    threshold: Decimal
    unit: str | None
    effective_from: date
    effective_to: date | None
    cure_terms: dict[str, Any]
    source_links: dict[str, Any]
    status: str


class CovenantResultResponse(BaseModel):
    covenant_result_id: str
    performance_period_id: str
    covenant_definition_id: str
    status: str
    actual_value: Decimal | None
    threshold: Decimal
    operator: str
    headroom: Decimal | None
    details: dict[str, Any]
    tested_at: datetime


class AssetEventResponse(BaseModel):
    asset_event_id: str
    property_id: str
    event_type: str
    effective_date: date
    title: str
    description: str
    economic_impact: dict[str, Any]
    source_links: dict[str, Any]
    created_at: datetime


class MilestoneResponse(BaseModel):
    milestone_id: str
    property_id: str
    originating_deal_id: str | None
    name: str
    category: str
    target_date: date
    target: dict[str, Any]
    actual: dict[str, Any]
    status: str
    completed_at: datetime | None
    source_links: dict[str, Any]


class SurveillanceResponse(BaseModel):
    surveillance_review_id: str
    property_id: str
    professional_work_id: str
    performance_period_id: str
    baseline_deal_id: str
    baseline_underwriting_run_id: str
    status: str
    comparison: dict[str, Any]
    exceptions: list[dict[str, Any]]
    covenant_result_ids: list[str]
    requires_reunderwriting: bool
    recommended_deal_type: str | None
    production_deliverable_id: str | None
    production_version_id: str | None
    triggered_deal_id: str | None
    created_at: datetime


class LifecycleDealResponse(BaseModel):
    deal_id: str
    property_id: str | None
    name: str
    deal_type: str
    stage: str
    status: str
    lifecycle_link_id: str
    surveillance_review_id: str


@router.post(
    "/properties/{property_id}/performance-periods",
    status_code=201,
    response_model=PerformancePeriodResponse,
)
async def create_performance_period(
    property_id: str,
    body: PerformancePeriodCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    prop = await _load_property(property_id, auth, session, min_role="editor")
    await require_workspace_member(prop.workspace_id, auth, session, min_role="editor")
    work = await session.scalar(select(DealProfessionalWorkRow).where(
        DealProfessionalWorkRow.id == body.professional_work_id,
        DealProfessionalWorkRow.tenant_id == auth.tenant_id,
        DealProfessionalWorkRow.workspace_id == prop.workspace_id,
    ))
    if work is None:
        raise HTTPException(404, "Professional work not found")
    if work.status in {"completed", "cancelled"}:
        raise HTTPException(409, "Closed professional work cannot receive a performance period")
    deal = await session.scalar(select(DealRow).where(
        DealRow.id == work.deal_id,
        DealRow.tenant_id == auth.tenant_id,
        DealRow.workspace_id == prop.workspace_id,
    ))
    if deal is None:
        raise HTTPException(404, "Professional work Deal not found")
    property_link = await session.scalar(select(DealPropertyLinkRow.id).where(
        DealPropertyLinkRow.deal_id == deal.id,
        DealPropertyLinkRow.property_id == prop.id,
    ))
    if deal.property_id != prop.id and property_link is None:
        raise HTTPException(409, "Professional work does not concern this Property")
    duplicate = await session.scalar(
        select(PropertyPerformancePeriodRow).where(
            PropertyPerformancePeriodRow.property_id == prop.id,
            PropertyPerformancePeriodRow.period_start == body.period_start,
            PropertyPerformancePeriodRow.period_end == body.period_end,
            PropertyPerformancePeriodRow.period_type == body.period_type,
        )
    )
    if duplicate:
        raise HTTPException(409, "This Property reporting period already exists")
    try:
        metrics, source_links = await build_surveillance_metrics(
            session,
            tenant_id=auth.tenant_id,
            deal_id=deal.id,
            property_id=prop.id,
            metric_bindings=body.metric_bindings,
        )
    except SurveillanceEvidenceError as exc:
        raise HTTPException(422, str(exc)) from exc
    row = PropertyPerformancePeriodRow(
        tenant_id=prop.tenant_id,
        workspace_id=prop.workspace_id,
        property_id=prop.id,
        professional_work_id=work.id,
        status="draft",
        created_by_user_id=auth.user_id,
        period_start=body.period_start,
        period_end=body.period_end,
        period_type=body.period_type,
        actual_metrics=metrics["actual_metrics"],
        budget_metrics=metrics["budget_metrics"],
        business_plan_metrics=metrics["business_plan_metrics"],
        operating_statement=metrics["operating_statement"],
        rent_roll_summary=metrics["rent_roll_summary"],
        debt_snapshot=metrics["debt_snapshot"],
        valuation_snapshot=metrics["valuation_snapshot"],
        capex_snapshot=metrics["capex_snapshot"],
        source_links=source_links,
    )
    session.add(row)
    await session.flush()
    await session.commit()
    return _serialize_period(row)


@router.post(
    "/properties/{property_id}/performance-periods/{period_id}/approve",
    response_model=PerformancePeriodResponse,
)
async def approve_property_period(
    property_id: str,
    period_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    prop = await _load_property(property_id, auth, session, min_role="admin")
    period = await _load_period(period_id, prop, auth, session)
    try:
        await approve_performance_period(session, period=period, user_id=auth.user_id)
    except PropertyPerformanceConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    await session.refresh(period)
    return _serialize_period(period)


@router.get(
    "/properties/{property_id}/performance-periods",
    response_model=list[PerformancePeriodResponse],
)
async def list_performance_periods(
    property_id: str,
    status: str | None = Query(None, max_length=24),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    prop = await _load_property(property_id, auth, session)
    query = select(PropertyPerformancePeriodRow).where(
        PropertyPerformancePeriodRow.tenant_id == auth.tenant_id,
        PropertyPerformancePeriodRow.property_id == prop.id,
    )
    if status:
        query = query.where(PropertyPerformancePeriodRow.status == status)
    rows = list(
        (await session.scalars(query.order_by(PropertyPerformancePeriodRow.period_end.desc()).limit(200))).all()
    )
    return [_serialize_period(row) for row in rows]


@router.post(
    "/properties/{property_id}/covenants",
    status_code=201,
    response_model=CovenantResponse,
)
async def create_covenant(
    property_id: str,
    body: CovenantCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    prop = await _load_property(property_id, auth, session, min_role="editor")
    await require_workspace_member(prop.workspace_id, auth, session, min_role="editor")
    row = PropertyCovenantDefinitionRow(
        tenant_id=prop.tenant_id,
        workspace_id=prop.workspace_id,
        property_id=prop.id,
        status="active",
        created_by_user_id=auth.user_id,
        **body.model_dump(),
    )
    session.add(row)
    await session.flush()
    await session.commit()
    return _serialize_covenant(row)


@router.get(
    "/properties/{property_id}/covenants",
    response_model=list[CovenantResponse],
)
async def list_covenants(
    property_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    prop = await _load_property(property_id, auth, session)
    rows = list(
        (
            await session.scalars(
                select(PropertyCovenantDefinitionRow)
                .where(PropertyCovenantDefinitionRow.property_id == prop.id)
                .order_by(PropertyCovenantDefinitionRow.effective_from.desc())
            )
        ).all()
    )
    return [_serialize_covenant(row) for row in rows]


@router.post(
    "/properties/{property_id}/performance-periods/{period_id}/covenant-tests",
    response_model=list[CovenantResultResponse],
)
async def test_covenants(
    property_id: str,
    period_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    prop = await _load_property(property_id, auth, session, min_role="editor")
    period = await _load_period(period_id, prop, auth, session)
    rows = await evaluate_property_covenants(session, prop=prop, period=period, user_id=auth.user_id)
    await session.commit()
    return [_serialize_covenant_result(row) for row in rows]


@router.post(
    "/properties/{property_id}/asset-events",
    status_code=201,
    response_model=AssetEventResponse,
)
async def create_asset_event(
    property_id: str,
    body: AssetEventCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    prop = await _load_property(property_id, auth, session, min_role="editor")
    await require_workspace_member(prop.workspace_id, auth, session, min_role="editor")
    row = PropertyAssetEventRow(
        tenant_id=prop.tenant_id,
        workspace_id=prop.workspace_id,
        property_id=prop.id,
        created_by_user_id=auth.user_id,
        **body.model_dump(),
    )
    session.add(row)
    await session.flush()
    await session.commit()
    return _serialize_event(row)


@router.get(
    "/properties/{property_id}/asset-events",
    response_model=list[AssetEventResponse],
)
async def list_asset_events(
    property_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    prop = await _load_property(property_id, auth, session)
    rows = list(
        (
            await session.scalars(
                select(PropertyAssetEventRow)
                .where(PropertyAssetEventRow.property_id == prop.id)
                .order_by(PropertyAssetEventRow.effective_date.desc())
                .limit(500)
            )
        ).all()
    )
    return [_serialize_event(row) for row in rows]


@router.post(
    "/properties/{property_id}/business-plan-milestones",
    status_code=201,
    response_model=MilestoneResponse,
)
async def create_milestone(
    property_id: str,
    body: MilestoneCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    prop = await _load_property(property_id, auth, session, min_role="editor")
    await require_workspace_member(prop.workspace_id, auth, session, min_role="editor")
    if body.originating_deal_id:
        deal = await _load_property_deal(body.originating_deal_id, prop, auth, session)
        originating_deal_id = deal.id
    else:
        originating_deal_id = None
    row = PropertyBusinessPlanMilestoneRow(
        tenant_id=prop.tenant_id,
        workspace_id=prop.workspace_id,
        property_id=prop.id,
        originating_deal_id=originating_deal_id,
        name=body.name,
        category=body.category,
        target_date=body.target_date,
        target=body.target,
        actual={},
        status="pending",
        source_links=body.source_links,
        created_by_user_id=auth.user_id,
    )
    session.add(row)
    await session.flush()
    await session.commit()
    return _serialize_milestone(row)


@router.patch(
    "/properties/{property_id}/business-plan-milestones/{milestone_id}",
    response_model=MilestoneResponse,
)
async def update_milestone(
    property_id: str,
    milestone_id: str,
    body: MilestoneUpdate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    prop = await _load_property(property_id, auth, session, min_role="editor")
    row = await session.get(PropertyBusinessPlanMilestoneRow, milestone_id)
    if row is None or row.tenant_id != auth.tenant_id or row.property_id != prop.id:
        raise HTTPException(404, "Business-plan milestone not found")
    row.status = body.status
    row.actual = body.actual
    row.source_links = body.source_links or row.source_links
    row.completed_at = datetime.now(UTC) if body.status == "completed" else None
    await session.commit()
    await session.refresh(row)
    return _serialize_milestone(row)


@router.get(
    "/properties/{property_id}/business-plan-milestones",
    response_model=list[MilestoneResponse],
)
async def list_milestones(
    property_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    prop = await _load_property(property_id, auth, session)
    rows = list(
        (
            await session.scalars(
                select(PropertyBusinessPlanMilestoneRow)
                .where(PropertyBusinessPlanMilestoneRow.property_id == prop.id)
                .order_by(PropertyBusinessPlanMilestoneRow.target_date)
            )
        ).all()
    )
    return [_serialize_milestone(row) for row in rows]


@router.post(
    "/properties/{property_id}/surveillance-reviews",
    status_code=201,
    response_model=SurveillanceResponse,
)
async def run_surveillance(
    property_id: str,
    body: SurveillanceCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    prop = await _load_property(property_id, auth, session, min_role="editor")
    period = await _load_period(body.performance_period_id, prop, auth, session)
    deal = await _load_property_deal(body.baseline_deal_id, prop, auth, session)
    run = await session.get(DealUnderwritingRunRow, body.baseline_underwriting_run_id)
    if run is None or run.tenant_id != auth.tenant_id or run.deal_id != deal.id:
        raise HTTPException(404, "Baseline analysis run not found")
    try:
        row = await create_surveillance_review(
            session,
            prop=prop,
            period=period,
            baseline_deal=deal,
            baseline_run=run,
            user_id=auth.user_id,
            materiality_thresholds=body.materiality_thresholds,
        )
    except PropertyPerformanceConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    return _serialize_surveillance(row)


@router.get(
    "/properties/{property_id}/surveillance-reviews",
    response_model=list[SurveillanceResponse],
)
async def list_surveillance(
    property_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    prop = await _load_property(property_id, auth, session)
    rows = list(
        (
            await session.scalars(
                select(PropertySurveillanceReviewRow)
                .where(PropertySurveillanceReviewRow.property_id == prop.id)
                .order_by(PropertySurveillanceReviewRow.created_at.desc())
                .limit(200)
            )
        ).all()
    )
    return [_serialize_surveillance(row) for row in rows]


@router.post(
    "/properties/{property_id}/surveillance-reviews/{review_id}/lifecycle-deal",
    status_code=201,
    response_model=LifecycleDealResponse,
)
async def open_lifecycle_deal(
    property_id: str,
    review_id: str,
    body: LifecycleDealCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    prop = await _load_property(property_id, auth, session, min_role="editor")
    review = await session.get(PropertySurveillanceReviewRow, review_id)
    if review is None or review.tenant_id != auth.tenant_id or review.property_id != prop.id:
        raise HTTPException(404, "Surveillance review not found")
    baseline = await _load_property_deal(review.baseline_deal_id, prop, auth, session)
    try:
        deal = await create_lifecycle_deal(
            session,
            review=review,
            prop=prop,
            baseline_deal=baseline,
            user_id=auth.user_id,
            deal_type=body.deal_type,
            reason=body.reason,
        )
    except PropertyPerformanceConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    link = await session.scalar(
        select(PropertyLifecycleDealLinkRow).where(PropertyLifecycleDealLinkRow.to_deal_id == deal.id)
    )
    return {
        "deal_id": deal.id,
        "property_id": deal.property_id,
        "name": deal.name,
        "deal_type": deal.deal_type,
        "stage": deal.stage,
        "status": deal.status,
        "lifecycle_link_id": link.id,
        "surveillance_review_id": review.id,
    }


async def _load_property(property_id, auth, session, *, min_role="viewer"):
    row = await session.get(PropertyRow, property_id)
    if row is None or row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Property not found")
    await require_workspace_member(row.workspace_id, auth, session, min_role=min_role)
    return row


async def _load_period(period_id, prop, auth, session):
    row = await session.get(PropertyPerformancePeriodRow, period_id)
    if row is None or row.tenant_id != auth.tenant_id or row.property_id != prop.id:
        raise HTTPException(404, "Performance period not found")
    return row


async def _load_property_deal(deal_id, prop, auth, session):
    row = await session.get(DealRow, deal_id)
    if row is None or row.tenant_id != auth.tenant_id or row.property_id != prop.id:
        raise HTTPException(404, "Property Deal not found")
    return row


def _serialize_period(row):
    return {
        "performance_period_id": row.id,
        "property_id": row.property_id,
        "professional_work_id": row.professional_work_id,
        "period_start": row.period_start,
        "period_end": row.period_end,
        "period_type": row.period_type,
        "status": row.status,
        "actual_metrics": row.actual_metrics or {},
        "budget_metrics": row.budget_metrics or {},
        "business_plan_metrics": row.business_plan_metrics or {},
        "operating_statement": row.operating_statement or {},
        "rent_roll_summary": row.rent_roll_summary or {},
        "debt_snapshot": row.debt_snapshot or {},
        "valuation_snapshot": row.valuation_snapshot or {},
        "capex_snapshot": row.capex_snapshot or {},
        "source_links": row.source_links or {},
        "approved_by_user_id": row.approved_by_user_id,
        "approved_at": row.approved_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _serialize_covenant(row):
    return {
        "covenant_definition_id": row.id,
        "property_id": row.property_id,
        "name": row.name,
        "covenant_type": row.covenant_type,
        "metric_path": row.metric_path,
        "operator": row.operator,
        "threshold": row.threshold,
        "unit": row.unit,
        "effective_from": row.effective_from,
        "effective_to": row.effective_to,
        "cure_terms": row.cure_terms or {},
        "source_links": row.source_links or {},
        "status": row.status,
    }


def _serialize_covenant_result(row):
    return {
        "covenant_result_id": row.id,
        "performance_period_id": row.performance_period_id,
        "covenant_definition_id": row.covenant_definition_id,
        "status": row.status,
        "actual_value": row.actual_value,
        "threshold": row.threshold,
        "operator": row.operator,
        "headroom": row.headroom,
        "details": row.details or {},
        "tested_at": row.tested_at,
    }


def _serialize_event(row):
    return {
        "asset_event_id": row.id,
        "property_id": row.property_id,
        "event_type": row.event_type,
        "effective_date": row.effective_date,
        "title": row.title,
        "description": row.description,
        "economic_impact": row.economic_impact or {},
        "source_links": row.source_links or {},
        "created_at": row.created_at,
    }


def _serialize_milestone(row):
    return {
        "milestone_id": row.id,
        "property_id": row.property_id,
        "originating_deal_id": row.originating_deal_id,
        "name": row.name,
        "category": row.category,
        "target_date": row.target_date,
        "target": row.target or {},
        "actual": row.actual or {},
        "status": row.status,
        "completed_at": row.completed_at,
        "source_links": row.source_links or {},
    }


def _serialize_surveillance(row):
    return {
        "surveillance_review_id": row.id,
        "property_id": row.property_id,
        "professional_work_id": row.professional_work_id,
        "performance_period_id": row.performance_period_id,
        "baseline_deal_id": row.baseline_deal_id,
        "baseline_underwriting_run_id": row.baseline_underwriting_run_id,
        "status": row.status,
        "comparison": row.comparison or {},
        "exceptions": row.exceptions or [],
        "covenant_result_ids": row.covenant_result_ids or [],
        "requires_reunderwriting": row.requires_reunderwriting,
        "recommended_deal_type": row.recommended_deal_type,
        "production_deliverable_id": row.production_deliverable_id,
        "production_version_id": row.production_version_id,
        "triggered_deal_id": row.triggered_deal_id,
        "created_at": row.created_at,
    }
