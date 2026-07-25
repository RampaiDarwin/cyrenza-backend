"""Reviewable rent-roll, operating-statement and lease table APIs."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.cre.reconciliation import (
    reconcile_deal_leases,
    reconcile_lease_to_rent_roll,
)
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
    DealDocumentRow,
    DealRow,
    LeaseRecordRow,
    OperatingStatementLineRow,
    RentRollEntryRow,
)

router = APIRouter(tags=["cre-tables"])

ReviewStatus = Literal["unreviewed", "approved", "corrected", "rejected"]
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


@router.put("/deals/{deal_id}/tables/rent-roll")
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


@router.get("/deals/{deal_id}/tables/rent-roll")
async def get_rent_roll(
    deal_id: str,
    deal_document_id: str | None = Query(None),
    review_status: ReviewStatus | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    rows = await fetch_table_rows(
        session,
        tenant_id=auth.tenant_id,
        deal_id=deal.id,
        table_name="rent_roll",
        deal_document_id=deal_document_id,
        review_status=review_status,
    )
    return {"deal_id": deal.id, "row_count": len(rows), "rows": [_serialize(row) for row in rows]}


@router.patch("/deals/{deal_id}/tables/rent-roll/{row_id}")
async def review_rent_roll_entry(
    deal_id: str,
    row_id: str,
    body: RentRollReviewUpdate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    row = await _load_row(session, auth, deal.id, "rent_roll", row_id)
    _apply_review_update(row, body, auth.user_id)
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


@router.put("/deals/{deal_id}/tables/operating-statement")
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


@router.get("/deals/{deal_id}/tables/operating-statement")
async def get_operating_statement(
    deal_id: str,
    deal_document_id: str | None = Query(None),
    review_status: ReviewStatus | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    rows = await fetch_table_rows(
        session,
        tenant_id=auth.tenant_id,
        deal_id=deal.id,
        table_name="operating_statement",
        deal_document_id=deal_document_id,
        review_status=review_status,
    )
    return {"deal_id": deal.id, "row_count": len(rows), "rows": [_serialize(row) for row in rows]}


@router.patch("/deals/{deal_id}/tables/operating-statement/{row_id}")
async def review_operating_statement_line(
    deal_id: str,
    row_id: str,
    body: OperatingStatementReviewUpdate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    row = await _load_row(session, auth, deal.id, "operating_statement", row_id)
    _apply_review_update(row, body, auth.user_id)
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


@router.put("/deals/{deal_id}/tables/leases")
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


@router.get("/deals/{deal_id}/tables/leases")
async def get_lease_table(
    deal_id: str,
    deal_document_id: str | None = Query(None),
    review_status: ReviewStatus | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session)
    rows = await fetch_table_rows(
        session,
        tenant_id=auth.tenant_id,
        deal_id=deal.id,
        table_name="lease",
        deal_document_id=deal_document_id,
        review_status=review_status,
    )
    return {"deal_id": deal.id, "row_count": len(rows), "rows": [_serialize(row) for row in rows]}


@router.patch("/deals/{deal_id}/tables/leases/{row_id}")
async def review_lease_record(
    deal_id: str,
    row_id: str,
    body: LeaseReviewUpdate = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    deal = await _load_deal(deal_id, auth, session, min_role="editor")
    row = await _load_row(session, auth, deal.id, "lease", row_id)
    _apply_review_update(row, body, auth.user_id)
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


@router.post("/deals/{deal_id}/tables/{table_name}/review")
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
        mark_row_reviewed(
            row,
            user_id=auth.user_id,
            review_status=body.review_status,
        )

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


def _apply_review_update(row, body: BaseModel, user_id: str) -> None:
    changes = body.model_dump(exclude_unset=True)
    review_status = changes.pop("review_status")
    if review_status == "corrected" and not changes:
        raise HTTPException(400, "A corrected row must include at least one changed field")
    if changes and review_status != "corrected":
        raise HTTPException(400, "Row values may only change with review_status=corrected")
    for field_name, value in changes.items():
        setattr(row, field_name, value)
    mark_row_reviewed(row, user_id=user_id, review_status=review_status)


def _serialize(row) -> dict[str, Any]:
    return {
        column.name: getattr(row, column.name if column.name != "metadata" else "metadata_")
        for column in row.__table__.columns
    }
