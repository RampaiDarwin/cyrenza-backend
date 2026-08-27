"""Reviewable rent-roll, operating-statement and lease table APIs."""
from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.cre.deal_documents import schedule_deal_document_ingestion
from cyrenza.cre.document_processing import enqueue_ready_deal_document
from cyrenza.cre.document_production import (
    DocumentMappingConflictError,
    activate_mapping,
    create_mapping_version,
    serialize_mapping,
)
from cyrenza.cre.native_tables import (
    NativeReviewTableConflictError,
    NativeReviewTableNotFoundError,
    fetch_native_rows,
    load_native_row,
    load_native_source_document,
    replace_native_rows,
    review_native_row,
    sync_native_document_review_status,
)
from cyrenza.cre.reconciliation import (
    reconcile_deal_leases,
    reconcile_lease_to_rent_roll,
)
from cyrenza.cre.review_schemas import review_schema
from cyrenza.cre.tables import (
    CreTableTargetNotFoundError,
    fetch_table_rows,
    load_table_document,
    load_table_row,
    mark_row_reviewed,
    replace_table_rows,
    sync_document_review_status,
)
from cyrenza.models import (
    DealDocumentExtractionRunRow,
    DealDocumentRow,
    DealProductionExceptionRow,
    DealRow,
    FirmDocumentMappingRow,
    LeaseRecordRow,
    OperatingStatementLineRow,
    PropertyRow,
    RentRollEntryRow,
    VaultFileRow,
)

router = APIRouter(tags=["cre-tables"])

ReviewStatus = Literal["unreviewed", "approved", "corrected", "rejected"]
ValidationStatus = Literal["pending", "passed", "requires_review"]
TableName = Literal["rent-roll", "operating-statement", "leases"]
AreaUnit = Literal["sqm", "sqft"]
RecoveryStructure = Literal[
    "gross", "modified_gross", "net", "nnn", "full_service", "other",
]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RentRollEntryInput(_StrictModel):
    record_key: str = Field(..., min_length=1, max_length=160)
    suite: str | None = Field(None, max_length=80)
    tenant_name: str | None = Field(None, max_length=255)
    guarantor_name: str | None = Field(None, max_length=255)
    occupancy_status: Literal[
        "occupied", "vacant", "signed_not_commenced", "holdover", "model", "down",
    ] = "occupied"
    rentable_area: Decimal | None = Field(None, ge=0)
    area_unit: AreaUnit | None = None
    lease_commencement_date: date | None = None
    rent_commencement_date: date | None = None
    lease_expiration_date: date | None = None
    base_rent_monthly: Decimal | None = None
    base_rent_annual: Decimal | None = None
    market_rent_monthly: Decimal | None = None
    recovery_structure: RecoveryStructure | None = None
    escalation_terms: dict[str, Any] = Field(default_factory=dict)
    security_deposit: Decimal | None = None
    concessions: Decimal | None = None
    arrears: Decimal | None = None
    additional_income: dict[str, Any] = Field(default_factory=dict)
    option_summary: dict[str, Any] = Field(default_factory=dict)
    source_locator: dict[str, Any] = Field(default_factory=dict)
    raw_values: dict[str, Any] = Field(default_factory=dict)
    confidence: float | None = Field(None, ge=0, le=1)


class RentRollReplace(_StrictModel):
    deal_document_id: str = Field(..., min_length=1, max_length=36)
    rows: list[RentRollEntryInput] = Field(..., min_length=1, max_length=5000)


class RentRollReviewUpdate(_StrictModel):
    review_status: ReviewStatus
    suite: str | None = Field(None, max_length=80)
    tenant_name: str | None = Field(None, max_length=255)
    occupancy_status: str | None = Field(None, max_length=32)
    rentable_area: Decimal | None = Field(None, ge=0)
    lease_expiration_date: date | None = None
    base_rent_monthly: Decimal | None = None
    base_rent_annual: Decimal | None = None
    market_rent_monthly: Decimal | None = None
    recovery_structure: RecoveryStructure | None = None
    escalation_terms: dict[str, Any] | None = None
    security_deposit: Decimal | None = None
    concessions: Decimal | None = None
    arrears: Decimal | None = None


class OperatingStatementLineInput(_StrictModel):
    record_key: str = Field(..., min_length=1, max_length=160)
    statement_basis: Literal["actual", "budget", "pro_forma"] = "actual"
    period_start: date | None = None
    period_end: date | None = None
    line_item: str = Field(..., min_length=1, max_length=255)
    normalized_category: str = Field(..., min_length=1, max_length=80)
    amount: Decimal
    currency: str | None = Field(None, min_length=3, max_length=3)
    is_recurring: bool = True
    normalization_adjustment: Decimal | None = None
    normalized_amount: Decimal | None = None
    normalization_reason: str | None = None
    source_locator: dict[str, Any] = Field(default_factory=dict)
    raw_values: dict[str, Any] = Field(default_factory=dict)
    confidence: float | None = Field(None, ge=0, le=1)


class OperatingStatementReplace(_StrictModel):
    deal_document_id: str = Field(..., min_length=1, max_length=36)
    rows: list[OperatingStatementLineInput] = Field(..., min_length=1, max_length=5000)


class OperatingStatementReviewUpdate(_StrictModel):
    review_status: ReviewStatus
    line_item: str | None = Field(None, min_length=1, max_length=255)
    normalized_category: str | None = Field(None, min_length=1, max_length=80)
    amount: Decimal | None = None
    is_recurring: bool | None = None
    normalization_adjustment: Decimal | None = None
    normalized_amount: Decimal | None = None
    normalization_reason: str | None = None


class LeaseRecordInput(_StrictModel):
    record_key: str = Field(..., min_length=1, max_length=160)
    record_type: Literal["base_lease", "amendment", "current_effective"]
    tenant_name: str = Field(..., min_length=1, max_length=255)
    guarantor_name: str | None = Field(None, max_length=255)
    suite: str | None = Field(None, max_length=80)
    rentable_area: Decimal | None = Field(None, ge=0)
    area_unit: AreaUnit | None = None
    execution_date: date | None = None
    commencement_date: date | None = None
    rent_commencement_date: date | None = None
    expiration_date: date | None = None
    base_rent_schedule: list[dict[str, Any]] = Field(default_factory=list)
    recovery_structure: RecoveryStructure | None = None
    recovery_terms: dict[str, Any] = Field(default_factory=dict)
    options: list[dict[str, Any]] = Field(default_factory=list)
    critical_rights: dict[str, Any] = Field(default_factory=dict)
    security_deposit: Decimal | None = None
    concessions: dict[str, Any] = Field(default_factory=dict)
    use_clause: str | None = None
    amendment_sequence: int = Field(0, ge=0)
    supersedes_record_id: str | None = Field(None, max_length=36)
    is_current: bool = True
    source_locator: dict[str, Any] = Field(default_factory=dict)
    raw_values: dict[str, Any] = Field(default_factory=dict)
    confidence: float | None = Field(None, ge=0, le=1)


class LeaseTableReplace(_StrictModel):
    deal_document_id: str = Field(..., min_length=1, max_length=36)
    rows: list[LeaseRecordInput] = Field(..., min_length=1, max_length=2000)


class LeaseReviewUpdate(_StrictModel):
    review_status: ReviewStatus
    tenant_name: str | None = Field(None, min_length=1, max_length=255)
    guarantor_name: str | None = Field(None, max_length=255)
    suite: str | None = Field(None, max_length=80)
    expiration_date: date | None = None
    base_rent_schedule: list[dict[str, Any]] | None = None
    recovery_structure: RecoveryStructure | None = None
    recovery_terms: dict[str, Any] | None = None
    options: list[dict[str, Any]] | None = None
    critical_rights: dict[str, Any] | None = None
    security_deposit: Decimal | None = None
    is_current: bool | None = None


class BulkReviewUpdate(_StrictModel):
    row_ids: list[str] = Field(..., min_length=1, max_length=5000)
    review_status: Literal["approved", "rejected"]


class NativeReviewRowInput(_StrictModel):
    record_key: str = Field(..., min_length=1, max_length=160)
    values: dict[str, Any]
    source_locator: dict[str, Any] = Field(default_factory=dict)
    raw_values: dict[str, Any] = Field(default_factory=dict)
    confidence: float | None = Field(None, ge=0, le=1)


class NativeReviewTableReplace(_StrictModel):
    deal_document_id: str | None = Field(None, max_length=36)
    rows: list[NativeReviewRowInput] = Field(..., min_length=1, max_length=5000)


class NativeReviewRowUpdate(_StrictModel):
    review_status: ReviewStatus
    values: dict[str, Any] | None = None


class ReviewColumnResponse(BaseModel):
    key: str
    label: str
    kind: str
    editable: bool
    required: bool = False


class ReviewViewResponse(BaseModel):
    id: str
    label: str
    kind: Literal["system", "table"]
    required_for_analysis: bool = False
    columns: list[ReviewColumnResponse] = Field(default_factory=list)


class ReviewSchemaResponse(BaseModel):
    deal_id: str
    asset_class: str
    deal_type: str
    primary_measure: str
    required_evidence: list[str]
    review_focus: list[str]
    views: list[ReviewViewResponse]


class CoreReviewRowResponse(BaseModel):
    id: str
    deal_id: str
    deal_document_id: str
    record_key: str
    suite: str | None = None
    tenant_name: str | None = None
    guarantor_name: str | None = None
    occupancy_status: str | None = None
    rentable_area: Decimal | None = None
    area_unit: str | None = None
    lease_commencement_date: date | None = None
    rent_commencement_date: date | None = None
    lease_expiration_date: date | None = None
    base_rent_monthly: Decimal | None = None
    base_rent_annual: Decimal | None = None
    market_rent_monthly: Decimal | None = None
    recovery_structure: str | None = None
    escalation_terms: dict[str, Any] | None = None
    security_deposit: Decimal | None = None
    concessions: Decimal | dict[str, Any] | None = None
    arrears: Decimal | None = None
    additional_income: dict[str, Any] | None = None
    option_summary: dict[str, Any] | None = None
    statement_basis: str | None = None
    period_start: date | None = None
    period_end: date | None = None
    line_item: str | None = None
    normalized_category: str | None = None
    amount: Decimal | None = None
    currency: str | None = None
    is_recurring: bool | None = None
    normalization_adjustment: Decimal | None = None
    normalized_amount: Decimal | None = None
    normalization_reason: str | None = None
    record_type: str | None = None
    execution_date: date | None = None
    commencement_date: date | None = None
    expiration_date: date | None = None
    base_rent_schedule: list[dict[str, Any]] | None = None
    recovery_terms: dict[str, Any] | None = None
    options: list[dict[str, Any]] | None = None
    critical_rights: dict[str, Any] | None = None
    use_clause: str | None = None
    amendment_sequence: int | None = None
    supersedes_record_id: str | None = None
    is_current: bool | None = None
    source_locator: dict[str, Any]
    raw_values: dict[str, Any]
    confidence: float | None = None
    validation_status: ValidationStatus
    validation_findings: list[dict[str, Any]] = Field(default_factory=list)
    review_status: ReviewStatus
    reviewed_by_user_id: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class TableRowsResponse(BaseModel):
    deal_id: str
    row_count: int
    total: int
    offset: int
    limit: int
    has_more: bool
    rows: list[CoreReviewRowResponse]


class CoreReviewReplaceResponse(BaseModel):
    deal_id: str
    deal_document_id: str
    row_count: int
    variance_count: int | None = None


class CoreReviewRowEnvelope(BaseModel):
    row: CoreReviewRowResponse


class CoreBulkReviewResponse(BaseModel):
    deal_id: str
    review_status: Literal["approved", "rejected"]
    row_count: int
    rows: list[CoreReviewRowResponse]


class NativeReviewRowResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    row_id: str
    deal_id: str
    deal_document_id: str | None = None
    table_name: str
    record_key: str
    source_locator: dict[str, Any]
    raw_values: dict[str, Any]
    confidence: float | None = None
    validation_status: ValidationStatus
    validation_findings: list[dict[str, Any]] = Field(default_factory=list)
    review_status: ReviewStatus
    reviewed_by_user_id: str | None = None
    reviewed_at: datetime | None = None
    created_by_user_id: str | None = None
    created_at: datetime
    updated_at: datetime


class NativeReviewTableResponse(BaseModel):
    deal_id: str
    table_name: str
    row_count: int
    total: int | None = None
    offset: int | None = None
    limit: int | None = None
    has_more: bool | None = None
    deal_document_id: str | None = None
    rows: list[NativeReviewRowResponse]


class NativeReviewRowEnvelope(BaseModel):
    row: NativeReviewRowResponse


class NativeBulkReviewResponse(BaseModel):
    deal_id: str
    table_name: str
    review_status: Literal["approved", "rejected"]
    row_count: int
    rows: list[NativeReviewRowResponse]


class DocumentMappingCreate(_StrictModel):
    workspace_id: str = Field(..., min_length=1, max_length=36)
    name: str = Field(..., min_length=2, max_length=160)
    document_kind: str = Field(..., min_length=2, max_length=48)
    table_name: str = Field(..., min_length=2, max_length=64)
    match_headers: list[str] = Field(..., min_length=1, max_length=100)
    field_mapping: dict[str, str] = Field(..., min_length=1, max_length=100)
    deal_type: str | None = Field(None, max_length=48)
    asset_class: str | None = Field(None, max_length=48)
    notes: str | None = Field(None, max_length=4000)


class DocumentMappingResponse(BaseModel):
    mapping_id: str
    workspace_id: str
    name: str
    version: int
    status: Literal["draft", "active", "retired"]
    document_kind: str
    table_name: str
    deal_type: str | None = None
    asset_class: str | None = None
    match_headers: list[str]
    field_mapping: dict[str, str]
    notes: str | None = None
    created_by_user_id: str
    activated_by_user_id: str | None = None
    activated_at: datetime | None = None
    retired_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ExtractionRunResponse(BaseModel):
    extraction_run_id: str
    deal_document_id: str
    extractor: str
    status: str
    mapping_ids: list[str]
    coverage: dict[str, Any]
    row_count: int
    exception_count: int
    error: str | None = None
    completed_at: datetime
    created_at: datetime


class DocumentReextractionQueuedResponse(BaseModel):
    deal_id: str
    deal_document_id: str
    extraction_status: Literal["pending"]


class ProductionExceptionResponse(BaseModel):
    production_exception_id: str
    deal_id: str
    deal_document_id: str
    extraction_run_id: str | None = None
    table_name: str
    category: str
    route: Literal[
        "system_production", "client_evidence", "professional_judgment",
    ]
    severity: str
    status: Literal["open", "resolved"]
    title: str
    detail: str
    context: dict[str, Any]
    assigned_user_id: str | None = None
    resolution: str | None = None
    resolved_by_user_id: str | None = None
    resolved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ProductionExceptionResolve(_StrictModel):
    resolution: str = Field(..., min_length=3, max_length=4000)


@router.get(
    "/deals/{deal_id}/review-schema",
    response_model=ReviewSchemaResponse,
)
async def get_deal_review_schema(
    deal_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    property_row = (
        await session.get(PropertyRow, deal.property_id)
        if deal.property_id else None
    )
    return {
        "deal_id": deal.id,
        **review_schema(
            property_row.asset_class if property_row else None,
            deal.deal_type,
        ),
    }


@router.put(
    "/deals/{deal_id}/tables/rent-roll",
    response_model=CoreReviewReplaceResponse,
)
async def replace_rent_roll(
    deal_id: str,
    body: RentRollReplace = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    document = await _load_document(
        session, auth, deal.id, body.deal_document_id, "rent_roll",
    )
    _ensure_unique_keys([row.record_key for row in body.rows])
    rows = [
        RentRollEntryRow(
            tenant_id=auth.tenant_id,
            deal_id=deal.id,
            deal_document_id=document.id,
            **row.model_dump(),
        )
        for row in body.rows
    ]
    await replace_table_rows(
        session,
        tenant_id=auth.tenant_id,
        deal_id=deal.id,
        document=document,
        table_name="rent_roll",
        rows=rows,
    )
    variance_count = await reconcile_deal_leases(
        session,
        tenant_id=auth.tenant_id,
        deal_id=deal.id,
        currency=deal.currency,
    )
    await session.commit()
    return {
        "deal_id": deal.id,
        "deal_document_id": document.id,
        "row_count": len(rows),
        "variance_count": variance_count,
    }


@router.get(
    "/deals/{deal_id}/tables/rent-roll",
    response_model=TableRowsResponse,
)
async def get_rent_roll(
    deal_id: str,
    deal_document_id: str | None = Query(None),
    review_status: ReviewStatus | None = Query(None),
    validation_status: ValidationStatus | None = Query(None),
    occupancy_status: str | None = Query(None, max_length=32),
    q: str | None = Query(None, min_length=2, max_length=120),
    sort: Literal[
        "tenant_name", "suite", "rentable_area", "lease_expiration_date",
        "base_rent_annual", "review_status", "confidence",
    ] = Query("tenant_name"),
    order: Literal["asc", "desc"] = Query("asc"),
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    total, rows = await fetch_table_rows(
        session,
        tenant_id=auth.tenant_id,
        deal_id=deal.id,
        table_name="rent_roll",
        deal_document_id=deal_document_id,
        review_status=review_status,
        validation_status=validation_status,
        filters={"occupancy_status": occupancy_status},
        q=q,
        sort=sort,
        order=order,
        offset=offset,
        limit=limit,
    )
    return _table_rows_response(deal.id, rows, total, offset, limit)


@router.patch(
    "/deals/{deal_id}/tables/rent-roll/{row_id}",
    response_model=CoreReviewRowEnvelope,
)
async def review_rent_roll_entry(
    deal_id: str,
    row_id: str,
    body: RentRollReviewUpdate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    row = await _load_row(session, auth, deal.id, "rent_roll", row_id)
    _apply_review_update(
        row, body, auth.user_id, table_name="rent_roll",
    )
    await session.flush()
    await sync_document_review_status(
        session,
        tenant_id=auth.tenant_id,
        table_name="rent_roll",
        deal_document_id=row.deal_document_id,
    )
    await reconcile_deal_leases(
        session,
        tenant_id=auth.tenant_id,
        deal_id=deal.id,
        currency=deal.currency,
    )
    await session.commit()
    await session.refresh(row)
    return {"row": _serialize(row)}


@router.put(
    "/deals/{deal_id}/tables/operating-statement",
    response_model=CoreReviewReplaceResponse,
)
async def replace_operating_statement(
    deal_id: str,
    body: OperatingStatementReplace = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    document = await _load_document(
        session, auth, deal.id, body.deal_document_id, "operating_statement",
    )
    _ensure_unique_keys([row.record_key for row in body.rows])
    rows = []
    for item in body.rows:
        values = item.model_dump()
        values["currency"] = (values["currency"] or deal.currency).upper()
        rows.append(OperatingStatementLineRow(
            tenant_id=auth.tenant_id,
            deal_id=deal.id,
            deal_document_id=document.id,
            **values,
        ))
    await replace_table_rows(
        session,
        tenant_id=auth.tenant_id,
        deal_id=deal.id,
        document=document,
        table_name="operating_statement",
        rows=rows,
    )
    await session.commit()
    return {"deal_id": deal.id, "deal_document_id": document.id, "row_count": len(rows)}


@router.get(
    "/deals/{deal_id}/tables/operating-statement",
    response_model=TableRowsResponse,
)
async def get_operating_statement(
    deal_id: str,
    deal_document_id: str | None = Query(None),
    review_status: ReviewStatus | None = Query(None),
    validation_status: ValidationStatus | None = Query(None),
    statement_basis: Literal["actual", "budget", "pro_forma"] | None = Query(None),
    normalized_category: str | None = Query(None, max_length=80),
    q: str | None = Query(None, min_length=2, max_length=120),
    sort: Literal[
        "line_item", "normalized_category", "amount", "normalized_amount",
        "period_end", "review_status", "confidence",
    ] = Query("line_item"),
    order: Literal["asc", "desc"] = Query("asc"),
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    total, rows = await fetch_table_rows(
        session,
        tenant_id=auth.tenant_id,
        deal_id=deal.id,
        table_name="operating_statement",
        deal_document_id=deal_document_id,
        review_status=review_status,
        validation_status=validation_status,
        filters={
            "statement_basis": statement_basis,
            "normalized_category": normalized_category,
        },
        q=q,
        sort=sort,
        order=order,
        offset=offset,
        limit=limit,
    )
    return _table_rows_response(deal.id, rows, total, offset, limit)


@router.patch(
    "/deals/{deal_id}/tables/operating-statement/{row_id}",
    response_model=CoreReviewRowEnvelope,
)
async def review_operating_statement_line(
    deal_id: str,
    row_id: str,
    body: OperatingStatementReviewUpdate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    row = await _load_row(session, auth, deal.id, "operating_statement", row_id)
    _apply_review_update(
        row, body, auth.user_id, table_name="operating_statement",
    )
    await session.flush()
    await sync_document_review_status(
        session,
        tenant_id=auth.tenant_id,
        table_name="operating_statement",
        deal_document_id=row.deal_document_id,
    )
    await session.commit()
    await session.refresh(row)
    return {"row": _serialize(row)}


@router.put(
    "/deals/{deal_id}/tables/leases",
    response_model=CoreReviewReplaceResponse,
)
async def replace_lease_table(
    deal_id: str,
    body: LeaseTableReplace = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    document = await _load_document(
        session, auth, deal.id, body.deal_document_id, "lease",
    )
    _ensure_unique_keys([row.record_key for row in body.rows])
    rows = [
        LeaseRecordRow(
            tenant_id=auth.tenant_id,
            deal_id=deal.id,
            deal_document_id=document.id,
            **row.model_dump(),
        )
        for row in body.rows
    ]
    await replace_table_rows(
        session,
        tenant_id=auth.tenant_id,
        deal_id=deal.id,
        document=document,
        table_name="lease",
        rows=rows,
    )
    variances = await reconcile_lease_to_rent_roll(
        session, document=document, currency=deal.currency,
    )
    await session.commit()
    return {
        "deal_id": deal.id,
        "deal_document_id": document.id,
        "row_count": len(rows),
        "variance_count": len(variances),
    }


@router.get(
    "/deals/{deal_id}/tables/leases",
    response_model=TableRowsResponse,
)
async def get_lease_table(
    deal_id: str,
    deal_document_id: str | None = Query(None),
    review_status: ReviewStatus | None = Query(None),
    validation_status: ValidationStatus | None = Query(None),
    record_type: Literal[
        "base_lease", "amendment", "current_effective",
    ] | None = Query(None),
    is_current: bool | None = Query(None),
    q: str | None = Query(None, min_length=2, max_length=120),
    sort: Literal[
        "tenant_name", "suite", "rentable_area", "expiration_date",
        "review_status", "confidence",
    ] = Query("tenant_name"),
    order: Literal["asc", "desc"] = Query("asc"),
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    total, rows = await fetch_table_rows(
        session,
        tenant_id=auth.tenant_id,
        deal_id=deal.id,
        table_name="lease",
        deal_document_id=deal_document_id,
        review_status=review_status,
        validation_status=validation_status,
        filters={"record_type": record_type, "is_current": is_current},
        q=q,
        sort=sort,
        order=order,
        offset=offset,
        limit=limit,
    )
    return _table_rows_response(deal.id, rows, total, offset, limit)


@router.patch(
    "/deals/{deal_id}/tables/leases/{row_id}",
    response_model=CoreReviewRowEnvelope,
)
async def review_lease_record(
    deal_id: str,
    row_id: str,
    body: LeaseReviewUpdate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    row = await _load_row(session, auth, deal.id, "lease", row_id)
    _apply_review_update(
        row, body, auth.user_id, table_name="lease",
    )
    await session.flush()
    await sync_document_review_status(
        session,
        tenant_id=auth.tenant_id,
        table_name="lease",
        deal_document_id=row.deal_document_id,
    )
    document = await session.get(DealDocumentRow, row.deal_document_id)
    if document is None:
        raise HTTPException(404, "Lease source document not found")
    await reconcile_lease_to_rent_roll(
        session, document=document, currency=deal.currency,
    )
    await session.commit()
    await session.refresh(row)
    return {"row": _serialize(row)}


@router.post(
    "/deals/{deal_id}/tables/{table_name}/review",
    response_model=CoreBulkReviewResponse,
)
async def review_table_rows(
    deal_id: str,
    table_name: TableName,
    body: BulkReviewUpdate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Apply one review decision atomically across selected CRE table rows."""
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    internal_name = {
        "rent-roll": "rent_roll",
        "operating-statement": "operating_statement",
        "leases": "lease",
    }[table_name]
    if len(body.row_ids) != len(set(body.row_ids)):
        raise HTTPException(400, "row_ids must be unique")

    rows = [
        await _load_row(session, auth, deal.id, internal_name, row_id)
        for row_id in body.row_ids
    ]
    for row in rows:
        try:
            mark_row_reviewed(
                row,
                user_id=auth.user_id,
                review_status=body.review_status,
                table_name=internal_name,
            )
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    await session.flush()
    for deal_document_id in {row.deal_document_id for row in rows}:
        await sync_document_review_status(
            session,
            tenant_id=auth.tenant_id,
            table_name=internal_name,
            deal_document_id=deal_document_id,
        )
    if internal_name == "rent_roll":
        await reconcile_deal_leases(
            session,
            tenant_id=auth.tenant_id,
            deal_id=deal.id,
            currency=deal.currency,
        )
    elif internal_name == "lease":
        documents = {
            row.deal_document_id: await session.get(
                DealDocumentRow, row.deal_document_id,
            )
            for row in rows
        }
        for document in documents.values():
            if document is None:
                raise HTTPException(404, "Lease source document not found")
            await reconcile_lease_to_rent_roll(
                session,
                document=document,
                currency=deal.currency,
            )

    await session.commit()
    for row in rows:
        await session.refresh(row)
    return {
        "deal_id": deal.id,
        "review_status": body.review_status,
        "row_count": len(rows),
        "rows": [_serialize(row) for row in rows],
    }


@router.put(
    "/deals/{deal_id}/review-tables/{table_name}",
    response_model=NativeReviewTableResponse,
)
async def replace_native_review_table(
    deal_id: str,
    table_name: str,
    body: NativeReviewTableReplace = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Replace rows contributed by one source in a typed native CRE table."""
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    try:
        document = await load_native_source_document(
            session,
            deal=deal,
            table_name=table_name,
            deal_document_id=body.deal_document_id,
        )
        rows = await replace_native_rows(
            session,
            deal=deal,
            table_name=table_name,
            document=document,
            inputs=[row.model_dump() for row in body.rows],
            user_id=auth.user_id,
        )
    except NativeReviewTableNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except NativeReviewTableConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    for row in rows:
        await session.refresh(row)
    return {
        "deal_id": deal.id,
        "table_name": table_name,
        "deal_document_id": document.id if document else None,
        "row_count": len(rows),
        "rows": [_serialize_native(row) for row in rows],
    }


@router.get(
    "/deals/{deal_id}/review-tables/{table_name}",
    response_model=NativeReviewTableResponse,
)
async def get_native_review_table(
    deal_id: str,
    table_name: str,
    deal_document_id: str | None = Query(None),
    review_status: ReviewStatus | None = Query(None),
    validation_status: ValidationStatus | None = Query(None),
    q: str | None = Query(None, min_length=2, max_length=120),
    sort: str = Query("record_key", min_length=1, max_length=80),
    order: Literal["asc", "desc"] = Query("asc"),
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    try:
        total, rows = await fetch_native_rows(
            session,
            deal=deal,
            table_name=table_name,
            deal_document_id=deal_document_id,
            review_status=review_status,
            validation_status=validation_status,
            q=q,
            sort=sort,
            order=order,
            offset=offset,
            limit=limit,
        )
    except NativeReviewTableNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except NativeReviewTableConflictError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {
        "deal_id": deal.id,
        "table_name": table_name,
        "row_count": len(rows),
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(rows) < total,
        "rows": [_serialize_native(row) for row in rows],
    }


@router.patch(
    "/deals/{deal_id}/review-tables/{table_name}/{row_id}",
    response_model=NativeReviewRowEnvelope,
)
async def review_native_review_row(
    deal_id: str,
    table_name: str,
    row_id: str,
    body: NativeReviewRowUpdate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    try:
        row = await load_native_row(
            session, deal=deal, table_name=table_name, row_id=row_id,
        )
        review_native_row(
            row,
            table_name=table_name,
            review_status=body.review_status,
            values=body.values,
            user_id=auth.user_id,
        )
        await session.flush()
        if row.deal_document_id:
            await sync_native_document_review_status(
                session,
                tenant_id=auth.tenant_id,
                deal_document_id=row.deal_document_id,
            )
    except NativeReviewTableNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except NativeReviewTableConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    await session.refresh(row)
    return {"row": _serialize_native(row)}


@router.post(
    "/deals/{deal_id}/review-tables/{table_name}/review",
    response_model=NativeBulkReviewResponse,
)
async def bulk_review_native_rows(
    deal_id: str,
    table_name: str,
    body: BulkReviewUpdate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    if len(body.row_ids) != len(set(body.row_ids)):
        raise HTTPException(400, "row_ids must be unique")
    try:
        rows = [
            await load_native_row(
                session, deal=deal, table_name=table_name, row_id=row_id,
            )
            for row_id in body.row_ids
        ]
        for row in rows:
            review_native_row(
                row,
                table_name=table_name,
                review_status=body.review_status,
                values=None,
                user_id=auth.user_id,
            )
        await session.flush()
        for document_id in {
            row.deal_document_id for row in rows if row.deal_document_id
        }:
            await sync_native_document_review_status(
                session,
                tenant_id=auth.tenant_id,
                deal_document_id=document_id,
            )
    except NativeReviewTableNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (NativeReviewTableConflictError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    for row in rows:
        await session.refresh(row)
    return {
        "deal_id": deal.id,
        "table_name": table_name,
        "review_status": body.review_status,
        "row_count": len(rows),
        "rows": [_serialize_native(row) for row in rows],
    }


@router.post(
    "/document-mappings",
    response_model=DocumentMappingResponse,
    status_code=201,
)
async def create_document_mapping(
    body: DocumentMappingCreate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    await require_workspace_member(
        body.workspace_id, auth, session, min_role="admin",
    )
    try:
        row = await create_mapping_version(
            session,
            tenant_id=auth.tenant_id,
            workspace_id=body.workspace_id,
            user_id=auth.user_id,
            **body.model_dump(exclude={"workspace_id"}),
        )
    except (DocumentMappingConflictError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc
    await session.commit()
    await session.refresh(row)
    return serialize_mapping(row)


@router.get(
    "/document-mappings",
    response_model=list[DocumentMappingResponse],
)
async def list_document_mappings(
    workspace_id: str = Query(..., min_length=1, max_length=36),
    document_kind: str | None = Query(None, max_length=48),
    table_name: str | None = Query(None, max_length=64),
    status: Literal["draft", "active", "retired"] | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> list[dict[str, Any]]:
    await require_workspace_member(workspace_id, auth, session)
    stmt = select(FirmDocumentMappingRow).where(
        FirmDocumentMappingRow.tenant_id == auth.tenant_id,
        FirmDocumentMappingRow.workspace_id == workspace_id,
    )
    if document_kind:
        stmt = stmt.where(FirmDocumentMappingRow.document_kind == document_kind)
    if table_name:
        stmt = stmt.where(FirmDocumentMappingRow.table_name == table_name)
    if status:
        stmt = stmt.where(FirmDocumentMappingRow.status == status)
    rows = list((await session.scalars(
        stmt.order_by(FirmDocumentMappingRow.name, FirmDocumentMappingRow.version.desc())
    )).all())
    return [serialize_mapping(row) for row in rows]


@router.post(
    "/document-mappings/{mapping_id}/activate",
    response_model=DocumentMappingResponse,
)
async def activate_document_mapping(
    mapping_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    row = await session.get(FirmDocumentMappingRow, mapping_id)
    if row is None or row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Document mapping not found")
    await require_workspace_member(row.workspace_id, auth, session, min_role="admin")
    try:
        await activate_mapping(session, mapping=row, user_id=auth.user_id)
    except DocumentMappingConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    await session.commit()
    await session.refresh(row)
    return serialize_mapping(row)


@router.post(
    "/deals/{deal_id}/documents/{document_id}/reextract",
    status_code=202,
    response_model=DocumentReextractionQueuedResponse,
)
async def reextract_deal_document(
    deal_id: str,
    document_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    document = await session.get(DealDocumentRow, document_id)
    if (
        document is None
        or document.tenant_id != auth.tenant_id
        or document.deal_id != deal.id
    ):
        raise HTTPException(404, "Deal document not found")
    vault_file = await session.get(VaultFileRow, document.vault_file_id)
    if vault_file is None or vault_file.tenant_id != auth.tenant_id:
        raise HTTPException(409, "Canonical Vault file no longer exists")
    document.extraction_status = "pending"
    metadata = dict(document.metadata_ or {})
    metadata.pop("cre_extraction_error", None)
    document.metadata_ = metadata
    processing_run = await enqueue_ready_deal_document(
        session, document=document, vault_file=vault_file, force=True,
    )
    await session.commit()
    if processing_run is not None:
        schedule_deal_document_ingestion(
            document, vault_file, run_id=processing_run.id,
        )
    return {
        "deal_id": deal.id,
        "deal_document_id": document.id,
        "extraction_status": "pending",
    }


@router.get(
    "/deals/{deal_id}/documents/{document_id}/extraction-runs",
    response_model=list[ExtractionRunResponse],
)
async def list_document_extraction_runs(
    deal_id: str,
    document_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> list[dict[str, Any]]:
    deal = await _load_deal(deal_id, auth, session)
    document = await session.get(DealDocumentRow, document_id)
    if (
        document is None
        or document.tenant_id != auth.tenant_id
        or document.deal_id != deal.id
    ):
        raise HTTPException(404, "Deal document not found")
    rows = list((await session.scalars(
        select(DealDocumentExtractionRunRow).where(
            DealDocumentExtractionRunRow.tenant_id == auth.tenant_id,
            DealDocumentExtractionRunRow.deal_document_id == document.id,
        ).order_by(DealDocumentExtractionRunRow.created_at.desc())
    )).all())
    return [_serialize_extraction_run(row) for row in rows]


@router.get(
    "/deals/{deal_id}/production-exceptions",
    response_model=list[ProductionExceptionResponse],
)
async def list_production_exceptions(
    deal_id: str,
    status: Literal["open", "resolved"] | None = Query("open"),
    route: Literal[
        "system_production", "client_evidence", "professional_judgment",
    ] | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> list[dict[str, Any]]:
    deal = await _load_deal(deal_id, auth, session)
    stmt = select(DealProductionExceptionRow).where(
        DealProductionExceptionRow.tenant_id == auth.tenant_id,
        DealProductionExceptionRow.deal_id == deal.id,
    )
    if status:
        stmt = stmt.where(DealProductionExceptionRow.status == status)
    if route:
        stmt = stmt.where(DealProductionExceptionRow.route == route)
    rows = list((await session.scalars(
        stmt.order_by(
            DealProductionExceptionRow.severity.desc(),
            DealProductionExceptionRow.created_at,
        )
    )).all())
    return [_serialize_production_exception(row) for row in rows]


@router.patch(
    "/deals/{deal_id}/production-exceptions/{exception_id}/resolve",
    response_model=ProductionExceptionResponse,
)
async def resolve_production_exception(
    deal_id: str,
    exception_id: str,
    body: ProductionExceptionResolve = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    row = await session.get(DealProductionExceptionRow, exception_id)
    if (
        row is None
        or row.tenant_id != auth.tenant_id
        or row.deal_id != deal.id
    ):
        raise HTTPException(404, "Production exception not found")
    if row.route == "system_production":
        raise HTTPException(
            409,
            "System-production exceptions can only be closed by successful "
            "system execution; customer resolution cannot override them.",
        )
    row.status = "resolved"
    row.resolution = body.resolution
    row.resolved_by_user_id = auth.user_id
    row.resolved_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(row)
    return _serialize_production_exception(row)


async def _load_deal(
    deal_id: str, auth: AuthContext, session, *, min_role: str = "viewer",
) -> DealRow:
    deal = await session.get(DealRow, deal_id)
    if deal is None or deal.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Deal not found")
    await require_workspace_member(deal.workspace_id, auth, session, min_role=min_role)
    return deal


async def _load_document(session, auth, deal_id, document_id, table_name):
    try:
        return await load_table_document(
            session,
            tenant_id=auth.tenant_id,
            deal_id=deal_id,
            deal_document_id=document_id,
            table_name=table_name,
        )
    except CreTableTargetNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


async def _load_row(session, auth, deal_id, table_name, row_id):
    try:
        return await load_table_row(
            session,
            tenant_id=auth.tenant_id,
            deal_id=deal_id,
            table_name=table_name,
            row_id=row_id,
        )
    except CreTableTargetNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


def _ensure_unique_keys(keys: list[str]) -> None:
    if len(keys) != len(set(keys)):
        raise HTTPException(400, "record_key values must be unique within a source document")


def _apply_review_update(
    row, body: BaseModel, user_id: str, *, table_name: str,
) -> None:
    changes = body.model_dump(exclude_unset=True)
    review_status = changes.pop("review_status")
    if review_status == "corrected" and not changes:
        raise HTTPException(400, "A corrected row must include at least one changed field")
    if changes and review_status != "corrected":
        raise HTTPException(400, "Row values may only change with review_status=corrected")
    for field_name, value in changes.items():
        setattr(row, field_name, value)
    try:
        mark_row_reviewed(
            row,
            user_id=user_id,
            review_status=review_status,
            table_name=table_name,
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


def _table_rows_response(deal_id, rows, total, offset, limit):
    return {
        "deal_id": deal_id,
        "row_count": len(rows),
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(rows) < total,
        "rows": [_serialize(row) for row in rows],
    }


def _serialize(row) -> dict[str, Any]:
    return {
        column.name: getattr(row, column.name if column.name != "metadata" else "metadata_")
        for column in row.__table__.columns
    }


def _serialize_native(row) -> dict[str, Any]:
    return {
        "row_id": row.id,
        "deal_id": row.deal_id,
        "deal_document_id": row.deal_document_id,
        "table_name": row.table_name,
        "record_key": row.record_key,
        **(row.values or {}),
        "source_locator": row.source_locator or {},
        "raw_values": row.raw_values or {},
        "confidence": row.confidence,
        "validation_status": row.validation_status,
        "validation_findings": row.validation_findings or [],
        "review_status": row.review_status,
        "reviewed_by_user_id": row.reviewed_by_user_id,
        "reviewed_at": row.reviewed_at,
        "created_by_user_id": row.created_by_user_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _serialize_extraction_run(row) -> dict[str, Any]:
    return {
        "extraction_run_id": row.id,
        "deal_document_id": row.deal_document_id,
        "extractor": row.extractor,
        "status": row.status,
        "mapping_ids": row.mapping_ids or [],
        "coverage": row.coverage or {},
        "row_count": row.row_count,
        "exception_count": row.exception_count,
        "error": row.error,
        "completed_at": row.completed_at,
        "created_at": row.created_at,
    }


def _serialize_production_exception(row) -> dict[str, Any]:
    return {
        "production_exception_id": row.id,
        "deal_id": row.deal_id,
        "deal_document_id": row.deal_document_id,
        "extraction_run_id": row.extraction_run_id,
        "table_name": row.table_name,
        "category": row.category,
        "route": row.route,
        "severity": row.severity,
        "status": row.status,
        "title": row.title,
        "detail": row.detail,
        "context": row.context or {},
        "assigned_user_id": row.assigned_user_id,
        "resolution": row.resolution,
        "resolved_by_user_id": row.resolved_by_user_id,
        "resolved_at": row.resolved_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }
