"""CRE firm-intelligence APIs over finalized underwriting precedents."""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import (
    list_user_visible_workspace_ids,
    require_workspace_member,
)
from cyrenza.cre.precedents import rank_comparable_precedents
from cyrenza.models import (
    DealInvestmentDecisionRow,
    DealRow,
    DealUnderwritingPrecedentRow,
    DealUnderwritingRunRow,
    FirmIntelligenceRecordRow,
    PropertyRow,
    WorkspaceRow,
)

router = APIRouter(tags=["cre-firm-intelligence"])


class FirmIntelligenceRecordCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    workspace_id: str = Field(..., min_length=1, max_length=36)
    deal_id: str | None = Field(None, max_length=36)
    record_type: Literal[
        "decision", "assumption", "benchmark", "risk", "criteria",
        "relationship", "outcome",
    ]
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
    actual_metrics: dict[str, float | int] = Field(default_factory=dict)
    status: Literal[
        "on_plan", "outperforming", "underperforming", "realized",
    ]
    source_links: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list, max_length=50)
    effective_at: datetime | None = None


@router.post("/firm-intelligence/records", status_code=201)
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
    return {"record": _serialize_intelligence_record(row)}


@router.get("/firm-intelligence/records")
async def list_firm_intelligence_records(
    workspace_id: str | None = Query(None),
    record_type: Literal[
        "decision", "assumption", "benchmark", "risk", "criteria",
        "relationship", "outcome",
    ] | None = Query(None),
    deal_id: str | None = Query(None, max_length=36),
    asset_class: str | None = Query(None, max_length=40),
    q: str | None = Query(None, min_length=2, max_length=120),
    limit: int = Query(100, ge=1, le=200),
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
        return {"count": 0, "records": []}
    stmt = select(FirmIntelligenceRecordRow).where(
        FirmIntelligenceRecordRow.tenant_id == auth.tenant_id,
        FirmIntelligenceRecordRow.workspace_id.in_(visible_ids),
    )
    if record_type:
        stmt = stmt.where(FirmIntelligenceRecordRow.record_type == record_type)
    if deal_id:
        stmt = stmt.where(FirmIntelligenceRecordRow.deal_id == deal_id)
    if asset_class:
        stmt = stmt.where(FirmIntelligenceRecordRow.asset_class == asset_class)
    if q:
        search = f"%{q}%"
        stmt = stmt.where(or_(
            FirmIntelligenceRecordRow.title.ilike(search),
            FirmIntelligenceRecordRow.summary.ilike(search),
        ))
    rows = list((await session.scalars(
        stmt.order_by(
            FirmIntelligenceRecordRow.effective_at.desc(),
            FirmIntelligenceRecordRow.created_at.desc(),
        ).limit(limit)
    )).all())
    return {
        "count": len(rows),
        "records": [_serialize_intelligence_record(row) for row in rows],
    }


@router.get("/firm-intelligence/records/{record_id}")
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
    return {"record": _serialize_intelligence_record(row)}


@router.post("/deals/{deal_id}/outcomes", status_code=201)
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
    underwriting = await session.get(
        DealUnderwritingRunRow, decision.underwriting_run_id,
    )
    approved_metrics = dict(underwriting.metrics or {}) if underwriting else {}
    variances = {
        key: float(actual) - float(approved_metrics[key])
        for key, actual in body.actual_metrics.items()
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
            "actual_metrics": body.actual_metrics,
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
    return {"record": _serialize_intelligence_record(row)}


@router.get("/firm-intelligence/underwriting-precedents")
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
    q: str | None = Query(None, min_length=2, max_length=120),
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
        return {"count": 0, "precedents": []}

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
    if q:
        search = f"%{q}%"
        stmt = stmt.where(or_(
            DealUnderwritingPrecedentRow.deal_name.ilike(search),
            DealUnderwritingPrecedentRow.property_name.ilike(search),
            DealUnderwritingPrecedentRow.city.ilike(search),
            DealUnderwritingPrecedentRow.region.ilike(search),
        ))
    candidates = list((await session.scalars(
        stmt.order_by(DealUnderwritingPrecedentRow.decided_at.desc()).limit(500)
    )).all())
    rows = [
        row for row in candidates
        if _metric_in_range(
            row.base_metrics.get("going_in_cap_rate"),
            minimum=min_going_in_cap_rate,
            maximum=max_going_in_cap_rate,
        )
        and _metric_in_range(
            row.base_metrics.get("dscr"), minimum=min_dscr, maximum=None,
        )
    ][:limit]
    return {
        "count": len(rows),
        "precedents": [_serialize_summary(row) for row in rows],
    }


@router.get("/firm-intelligence/underwriting-precedents/{precedent_id}")
async def get_underwriting_precedent(
    precedent_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await session.get(DealUnderwritingPrecedentRow, precedent_id)
    if row is None or row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Underwriting precedent not found")
    await require_workspace_member(row.workspace_id, auth, session, min_role="viewer")
    return _serialize_detail(row)


@router.get("/deals/{deal_id}/comparable-precedents")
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
    return {
        "deal_id": deal.id,
        "count": len(ranked),
        "precedents": [
            {
                **_serialize_summary(row),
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


def _serialize_summary(row):
    metrics = row.base_metrics or {}
    return {
        "precedent_id": row.id,
        "deal_id": row.deal_id,
        "workspace_id": row.workspace_id,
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


def _serialize_intelligence_record(row):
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
    }


def _serialize_detail(row):
    return {
        **_serialize_summary(row),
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


def _metric_in_range(value, *, minimum, maximum):
    if minimum is None and maximum is None:
        return True
    if value is None:
        return False
    numeric = float(value)
    return (
        (minimum is None or numeric >= minimum)
        and (maximum is None or numeric <= maximum)
    )
