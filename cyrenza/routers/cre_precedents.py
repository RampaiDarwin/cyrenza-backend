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
    require_workspace_member,
)
from cyrenza.cre.outcome_schemas import outcome_schema, validate_outcome_metrics
from cyrenza.cre.precedents import rank_comparable_precedents
from cyrenza.models import (
    ArtifactRow,
    DealInvestmentDecisionRow,
    DealRow,
    DealUnderwritingPrecedentRow,
    DealUnderwritingRunRow,
    FirmIntelligenceRecordRow,
    PropertyRow,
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
    await require_workspace_member(
        row.workspace_id, auth, session, min_role="viewer",
    )
    context = await _load_intelligence_context(session, [row])
    return {"record": _serialize_intelligence_record(row, context)}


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
