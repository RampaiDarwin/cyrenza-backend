"""CRE property, deal-workspace and deal-document endpoints."""
from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.cre.deal_documents import (
    DealDocumentConflictError,
    DealDocumentTargetNotFoundError,
    link_vault_file_to_deal,
)
from cyrenza.cre.diligence import sync_material_variance_issues
from cyrenza.cre.queries import (
    deal_code_exists,
    deal_transaction_summary,
    fetch_deal_documents,
    fetch_deals,
    fetch_properties,
    property_code_exists,
)
from cyrenza.models import (
    DealDiligenceIssueRow,
    DealDocumentRow,
    DealRow,
    DealVarianceRow,
    PropertyRow,
    UserRow,
    VaultFileRow,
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
    "development",
    "disposition",
    "debt_placement",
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
    "lease",
    "lease_amendment",
    "tax_statement",
    "insurance",
    "appraisal",
    "environmental",
    "property_condition",
    "title",
    "survey",
    "construction_budget",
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


class VarianceResolution(_StrictModel):
    status: Literal["resolved", "dismissed"]
    resolution: str = Field(..., min_length=1, max_length=4000)


class DiligenceIssueCreate(_StrictModel):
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
    status: Literal["open", "in_review", "resolved", "dismissed"] | None = None
    description: str | None = Field(None, min_length=1, max_length=10000)
    impact: str | None = Field(None, max_length=10000)
    recommendation: str | None = Field(None, max_length=10000)
    evidence: list[dict[str, Any]] | None = Field(None, max_length=100)
    owner_user_id: str | None = Field(None, max_length=36)
    due_date: date | None = None
    resolution: str | None = Field(None, max_length=10000)


@router.post("/properties", status_code=201)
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


@router.get("/properties")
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


@router.get("/properties/{property_id}")
async def get_property(
    property_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_property_or_404(property_id, auth, session)
    return {"property": _serialize_property(row)}


@router.post("/deals", status_code=201)
async def create_deal(
    body: DealCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await require_workspace_member(body.workspace_id, auth, session, min_role="editor")
    property_row = None
    if body.property_id:
        property_row = await _load_property_or_404(body.property_id, auth, session)
        if property_row.workspace_id != body.workspace_id:
            raise HTTPException(400, "Property and deal must be in the same workspace")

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
    await session.commit()
    await session.refresh(row)
    return {
        "deal": _serialize_deal(row),
        "property": _serialize_property(property_row) if property_row else None,
    }


@router.get("/deals")
async def list_deals(
    workspace_id: str = Query(..., min_length=1),
    stage: DealStage | None = Query(None),
    status: DealStatus | None = Query(None),
    property_id: str | None = Query(None),
    limit: int = Query(100, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")
    rows = await fetch_deals(
        session,
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        stage=stage,
        status=status,
        property_id=property_id,
        limit=limit,
    )
    return {"count": len(rows), "deals": [_serialize_deal(row) for row in rows]}


@router.get("/deals/{deal_id}")
async def get_deal(
    deal_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await _load_deal_or_404(deal_id, auth, session)
    property_row = await session.get(PropertyRow, row.property_id) if row.property_id else None
    summary = await deal_transaction_summary(
        session, tenant_id=auth.tenant_id, deal_id=row.id,
    )
    return {
        "deal": _serialize_deal(row),
        "property": _serialize_property(property_row) if property_row else None,
        "summary": summary,
    }


@router.patch("/deals/{deal_id}")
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
    return {"deal": _serialize_deal(row)}


@router.post("/deals/{deal_id}/documents", status_code=201)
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
    _schedule_document_ingestion(row, vault_file)
    return {"document": _serialize_deal_document(row, vault_file)}


@router.get("/deals/{deal_id}/documents")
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


@router.get("/deals/{deal_id}/variances")
async def list_deal_variances(
    deal_id: str,
    status: Literal["open", "resolved", "dismissed"] | None = Query("open"),
    materiality: Literal["material", "review", "unassessed"] | None = Query(None),
    category: str | None = Query(None, max_length=48),
    limit: int = Query(200, ge=1, le=1000),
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
    rows = list((await session.scalars(
        stmt.order_by(DealVarianceRow.created_at.desc()).limit(limit)
    )).all())
    return {"count": len(rows), "variances": [_serialize_variance(row) for row in rows]}


@router.patch("/deals/{deal_id}/variances/{variance_id}")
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


@router.post("/deals/{deal_id}/diligence/issues", status_code=201)
async def create_diligence_issue(
    deal_id: str,
    body: DiligenceIssueCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    await require_workspace_member(
        deal.workspace_id, auth, session, min_role="editor",
    )
    await _validate_issue_owner(body.owner_user_id, auth, session)
    row = DealDiligenceIssueRow(
        tenant_id=auth.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        created_by_user_id=auth.user_id,
        **body.model_dump(),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return {"issue": _serialize_issue(row)}


@router.get("/deals/{deal_id}/diligence/issues")
async def list_diligence_issues(
    deal_id: str,
    status: Literal["open", "in_review", "resolved", "dismissed"] | None = Query(None),
    severity: Literal["critical", "high", "medium", "low"] | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session)
    stmt = select(DealDiligenceIssueRow).where(
        DealDiligenceIssueRow.tenant_id == auth.tenant_id,
        DealDiligenceIssueRow.deal_id == deal.id,
    )
    if status:
        stmt = stmt.where(DealDiligenceIssueRow.status == status)
    if severity:
        stmt = stmt.where(DealDiligenceIssueRow.severity == severity)
    rows = list((await session.scalars(
        stmt.order_by(
            DealDiligenceIssueRow.status,
            DealDiligenceIssueRow.created_at.desc(),
        )
    )).all())
    return {"count": len(rows), "issues": [_serialize_issue(row) for row in rows]}


@router.patch("/deals/{deal_id}/diligence/issues/{issue_id}")
async def update_diligence_issue(
    deal_id: str,
    issue_id: str,
    body: DiligenceIssueUpdate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal_or_404(deal_id, auth, session, min_role="editor")
    row = await session.get(DealDiligenceIssueRow, issue_id)
    if row is None or row.tenant_id != auth.tenant_id or row.deal_id != deal.id:
        raise HTTPException(404, "Diligence issue not found")
    changes = body.model_dump(exclude_unset=True)
    await _validate_issue_owner(changes.get("owner_user_id"), auth, session)
    for field_name, value in changes.items():
        setattr(row, field_name, value)
    if row.status in {"resolved", "dismissed"}:
        if not row.resolution:
            raise HTTPException(400, "Resolution is required to close an issue")
        row.resolved_by_user_id = auth.user_id
        row.resolved_at = datetime.now(UTC)
    elif "status" in changes:
        row.resolved_by_user_id = None
        row.resolved_at = None
    await session.commit()
    await session.refresh(row)
    return {"issue": _serialize_issue(row)}


@router.post("/deals/{deal_id}/diligence/issues/sync")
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
        raise HTTPException(400, "Issue owner must be active in this tenant")


def _serialize_issue(row: DealDiligenceIssueRow) -> dict[str, Any]:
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
        "due_date": row.due_date,
        "resolution": row.resolution,
        "resolved_by_user_id": row.resolved_by_user_id,
        "resolved_at": row.resolved_at,
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _schedule_document_ingestion(
    document: DealDocumentRow, vault_file: VaultFileRow,
) -> None:
    from cyrenza.cre.source_tables import SUPPORTED_CRE_TABLE_TYPES
    if vault_file.document_type not in SUPPORTED_CRE_TABLE_TYPES:
        return
    from cyrenza.observability.task_manager import spawn
    if document.document_kind == "rent_roll":
        from cyrenza.cre.rent_roll_ingestion import ingest_rent_roll_document
        spawn("cre_rent_roll_ingest", ingest_rent_roll_document(document.id))
    elif document.document_kind == "operating_statement":
        from cyrenza.cre.operating_statement_ingestion import (
            ingest_operating_statement_document,
        )
        spawn(
            "cre_operating_statement_ingest",
            ingest_operating_statement_document(document.id),
        )
    elif document.document_kind in {"lease", "lease_amendment"}:
        from cyrenza.cre.lease_ingestion import ingest_lease_document
        spawn("cre_lease_ingest", ingest_lease_document(document.id))
