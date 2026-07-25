"""Persistence helpers for reviewable CRE data tables."""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import delete, select

from cyrenza.models import (
    DealDocumentRow,
    LeaseRecordRow,
    OperatingStatementLineRow,
    RentRollEntryRow,
)

_TABLE_MODELS = {
    "rent_roll": RentRollEntryRow,
    "operating_statement": OperatingStatementLineRow,
    "lease": LeaseRecordRow,
}
_ALLOWED_DOCUMENT_KINDS = {
    "rent_roll": {"rent_roll"},
    "operating_statement": {"operating_statement"},
    "lease": {"lease", "lease_amendment"},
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


async def fetch_table_rows(
    session,
    *,
    tenant_id: str,
    deal_id: str,
    table_name: str,
    deal_document_id: str | None = None,
    review_status: str | None = None,
) -> list:
    model = _TABLE_MODELS[table_name]
    stmt = select(model).where(
        model.tenant_id == tenant_id,
        model.deal_id == deal_id,
    )
    if deal_document_id:
        stmt = stmt.where(model.deal_document_id == deal_document_id)
    if review_status:
        stmt = stmt.where(model.review_status == review_status)
    return list((await session.scalars(stmt.order_by(model.created_at, model.id))).all())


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
    """Keep a Deal document's review state consistent with its normalized rows."""
    model = _TABLE_MODELS[table_name]
    document = await session.get(DealDocumentRow, deal_document_id)
    if document is None or document.tenant_id != tenant_id:
        raise CreTableTargetNotFoundError("CRE source document not found")
    statuses = list((await session.scalars(
        select(model.review_status).where(
            model.tenant_id == tenant_id,
            model.deal_document_id == deal_document_id,
        )
    )).all())
    if "rejected" in statuses:
        review_status = "rejected"
    elif not statuses or "unreviewed" in statuses:
        review_status = "unreviewed"
    elif "corrected" in statuses:
        review_status = "corrected"
    else:
        review_status = "approved"
    document.review_status = review_status
    return review_status


def mark_row_reviewed(row, *, user_id: str, review_status: str) -> None:
    row.review_status = review_status
    if review_status == "unreviewed":
        row.reviewed_by_user_id = None
        row.reviewed_at = None
    else:
        row.reviewed_by_user_id = user_id
        row.reviewed_at = datetime.now(UTC)
