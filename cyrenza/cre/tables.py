"""Persistence helpers for reviewable CRE data tables."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, or_, select

from cyrenza.cre.deal_documents import sync_deal_document_review_status
from cyrenza.cre.review_validation import (
    SYSTEM_VALIDATION_PASSED,
    apply_core_row_validation,
)
from cyrenza.models import (
    DealDocumentRow,
    LeaseRecordRow,
    OperatingStatementLineRow,
    RentRollEntryRow,
)

_TABLE_MODELS: dict[str, Any] = {
    "rent_roll": RentRollEntryRow,
    "operating_statement": OperatingStatementLineRow,
    "lease": LeaseRecordRow,
}
_ALLOWED_DOCUMENT_KINDS = {
    "rent_roll": {"rent_roll"},
    "operating_statement": {"operating_statement"},
    "lease": {"lease", "lease_amendment"},
}
_TABLE_SEARCH_FIELDS = {
    "rent_roll": (
        RentRollEntryRow.record_key,
        RentRollEntryRow.suite,
        RentRollEntryRow.tenant_name,
        RentRollEntryRow.guarantor_name,
    ),
    "operating_statement": (
        OperatingStatementLineRow.record_key,
        OperatingStatementLineRow.line_item,
        OperatingStatementLineRow.normalized_category,
    ),
    "lease": (
        LeaseRecordRow.record_key,
        LeaseRecordRow.suite,
        LeaseRecordRow.tenant_name,
        LeaseRecordRow.guarantor_name,
    ),
}
_TABLE_SORT_FIELDS: dict[str, dict[str, Any]] = {
    "rent_roll": {
        "tenant_name": RentRollEntryRow.tenant_name,
        "suite": RentRollEntryRow.suite,
        "rentable_area": RentRollEntryRow.rentable_area,
        "lease_expiration_date": RentRollEntryRow.lease_expiration_date,
        "base_rent_annual": RentRollEntryRow.base_rent_annual,
        "review_status": RentRollEntryRow.review_status,
        "confidence": RentRollEntryRow.confidence,
    },
    "operating_statement": {
        "line_item": OperatingStatementLineRow.line_item,
        "normalized_category": OperatingStatementLineRow.normalized_category,
        "amount": OperatingStatementLineRow.amount,
        "normalized_amount": OperatingStatementLineRow.normalized_amount,
        "period_end": OperatingStatementLineRow.period_end,
        "review_status": OperatingStatementLineRow.review_status,
        "confidence": OperatingStatementLineRow.confidence,
    },
    "lease": {
        "tenant_name": LeaseRecordRow.tenant_name,
        "suite": LeaseRecordRow.suite,
        "rentable_area": LeaseRecordRow.rentable_area,
        "expiration_date": LeaseRecordRow.expiration_date,
        "review_status": LeaseRecordRow.review_status,
        "confidence": LeaseRecordRow.confidence,
    },
}


class CreTableTargetNotFoundError(LookupError):
    pass


async def load_table_document(
    session,
    *,
    tenant_id: str,
    deal_id: str,
    deal_document_id: str,
    table_name: str,
) -> DealDocumentRow:
    document = await session.get(DealDocumentRow, deal_document_id)
    if (
        document is None
        or document.tenant_id != tenant_id
        or document.deal_id != deal_id
        or document.document_kind not in _ALLOWED_DOCUMENT_KINDS[table_name]
    ):
        raise CreTableTargetNotFoundError(
            f"{table_name.replace('_', ' ').title()} source document not found"
        )
    return document


async def replace_table_rows(
    session,
    *,
    tenant_id: str,
    deal_id: str,
    document: DealDocumentRow,
    table_name: str,
    rows: list,
) -> None:
    model = _TABLE_MODELS[table_name]
    for row in rows:
        apply_core_row_validation(row, table_name)
    await session.execute(
        delete(model).where(
            model.tenant_id == tenant_id,
            model.deal_id == deal_id,
            model.deal_document_id == document.id,
        )
    )
    session.add_all(rows)
    document.extraction_status = "extracted"
    document.review_status = "unreviewed"
    await session.flush()
    await sync_deal_document_review_status(
        session,
        tenant_id=tenant_id,
        deal_document_id=document.id,
    )


async def fetch_table_rows(
    session,
    *,
    tenant_id: str,
    deal_id: str,
    table_name: str,
    deal_document_id: str | None = None,
    review_status: str | None = None,
    validation_status: str | None = None,
    filters: dict | None = None,
    q: str | None = None,
    sort: str,
    order: str,
    offset: int,
    limit: int,
) -> tuple[int, list]:
    model = _TABLE_MODELS[table_name]
    stmt = select(model).where(
        model.tenant_id == tenant_id,
        model.deal_id == deal_id,
    )
    if deal_document_id:
        stmt = stmt.where(model.deal_document_id == deal_document_id)
    if review_status:
        stmt = stmt.where(model.review_status == review_status)
    if validation_status:
        stmt = stmt.where(model.validation_status == validation_status)
    for field_name, value in (filters or {}).items():
        if value is not None:
            stmt = stmt.where(getattr(model, field_name) == value)
    if q:
        search = f"%{q}%"
        stmt = stmt.where(or_(*(
            field.ilike(search) for field in _TABLE_SEARCH_FIELDS[table_name]
        )))
    total = int(await session.scalar(
        select(func.count()).select_from(stmt.order_by(None).subquery()),
    ) or 0)
    sort_column = _TABLE_SORT_FIELDS[table_name][sort]
    direction = sort_column.asc() if order == "asc" else sort_column.desc()
    direction = direction.nulls_last()
    rows = list((await session.scalars(
        stmt.order_by(direction, model.id).offset(offset).limit(limit),
    )).all())
    return total, rows


async def load_table_row(
    session,
    *,
    tenant_id: str,
    deal_id: str,
    table_name: str,
    row_id: str,
):
    model = _TABLE_MODELS[table_name]
    row = await session.get(model, row_id)
    if row is None or row.tenant_id != tenant_id or row.deal_id != deal_id:
        raise CreTableTargetNotFoundError("CRE table row not found")
    return row


async def sync_document_review_status(
    session,
    *,
    tenant_id: str,
    table_name: str,
    deal_document_id: str,
) -> str:
    """Keep a source consistent across its core and native Review tables."""
    del table_name  # retained for the stable service contract
    try:
        return await sync_deal_document_review_status(
            session,
            tenant_id=tenant_id,
            deal_document_id=deal_document_id,
        )
    except LookupError as exc:
        raise CreTableTargetNotFoundError(str(exc)) from exc


def mark_row_reviewed(
    row, *, user_id: str, review_status: str, table_name: str,
) -> None:
    if review_status in {"approved", "corrected"}:
        validation = apply_core_row_validation(row, table_name)
        if validation != SYSTEM_VALIDATION_PASSED:
            raise ValueError(
                "A customer review cannot override failed system validation; "
                "correct the supported evidence or re-run extraction"
            )
    row.review_status = review_status
    if review_status == "unreviewed":
        row.reviewed_by_user_id = None
        row.reviewed_at = None
    else:
        row.reviewed_by_user_id = user_id
        row.reviewed_at = datetime.now(UTC)
