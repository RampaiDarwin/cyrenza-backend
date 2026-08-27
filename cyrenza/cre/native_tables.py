"""Persistence services for typed native CRE Review tables."""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Float, Integer, String, cast, delete, func, or_, select

from cyrenza.cre.deal_documents import sync_deal_document_review_status
from cyrenza.cre.native_review_tables import (
    native_table_definition,
    table_applies,
    validate_native_values,
)
from cyrenza.cre.review_validation import apply_native_row_validation
from cyrenza.models import DealDocumentRow, DealReviewTableRow, DealRow, PropertyRow


class NativeReviewTableNotFoundError(LookupError):
    pass


class NativeReviewTableConflictError(ValueError):
    pass


async def ensure_native_table_for_deal(
    session, *, deal: DealRow, table_name: str,
) -> dict:
    try:
        definition = native_table_definition(table_name)
    except ValueError as exc:
        raise NativeReviewTableNotFoundError(str(exc)) from exc
    property_row = (
        await session.get(PropertyRow, deal.property_id)
        if deal.property_id else None
    )
    if not table_applies(
        table_name,
        deal_type=deal.deal_type,
        asset_class=property_row.asset_class if property_row else None,
    ):
        raise NativeReviewTableNotFoundError(
            f"{definition['label']} is not available for this Deal"
        )
    return definition


async def load_native_source_document(
    session, *, deal: DealRow, table_name: str, deal_document_id: str | None,
) -> DealDocumentRow | None:
    if not deal_document_id:
        return None
    definition = await ensure_native_table_for_deal(
        session, deal=deal, table_name=table_name,
    )
    document = await session.get(DealDocumentRow, deal_document_id)
    if (
        document is None
        or document.tenant_id != deal.tenant_id
        or document.deal_id != deal.id
        or document.document_kind not in definition["document_kinds"]
    ):
        raise NativeReviewTableNotFoundError(
            f"Valid source evidence for {definition['label']} was not found"
        )
    return document


async def replace_native_rows(
    session,
    *,
    deal: DealRow,
    table_name: str,
    document: DealDocumentRow | None,
    inputs: list[dict],
    user_id: str,
    update_document_status: bool = True,
    system_validate: bool = True,
) -> list[DealReviewTableRow]:
    definition = await ensure_native_table_for_deal(
        session, deal=deal, table_name=table_name,
    )
    keys = [str(row["record_key"]) for row in inputs]
    if len(keys) != len(set(keys)):
        raise NativeReviewTableConflictError(
            "record_key values must be unique within a CRE Review table"
        )
    different_source = (
        DealReviewTableRow.deal_document_id.is_not(None)
        if document is None else or_(
            DealReviewTableRow.deal_document_id != document.id,
            DealReviewTableRow.deal_document_id.is_(None),
        )
    )
    existing = set((await session.scalars(
        select(DealReviewTableRow.record_key).where(
            DealReviewTableRow.tenant_id == deal.tenant_id,
            DealReviewTableRow.deal_id == deal.id,
            DealReviewTableRow.table_name == table_name,
            different_source,
        )
    )).all())
    duplicates = existing.intersection(keys)
    if duplicates:
        raise NativeReviewTableConflictError(
            "record_key already exists from another source: "
            + ", ".join(sorted(duplicates)[:10])
        )
    target = [
        DealReviewTableRow(
            tenant_id=deal.tenant_id,
            deal_id=deal.id,
            deal_document_id=document.id if document else None,
            table_name=table_name,
            record_key=row["record_key"],
            values=validate_native_values(table_name, row["values"]),
            source_locator=row.get("source_locator") or {},
            raw_values=row.get("raw_values") or {},
            confidence=row.get("confidence"),
            created_by_user_id=user_id,
        )
        for row in inputs
    ]
    if system_validate:
        required_fields = {
            column["key"] for column in definition["columns"]
            if column["required"]
        }
        for row in target:
            apply_native_row_validation(row, required_fields=required_fields)
    delete_stmt = delete(DealReviewTableRow).where(
        DealReviewTableRow.tenant_id == deal.tenant_id,
        DealReviewTableRow.deal_id == deal.id,
        DealReviewTableRow.table_name == table_name,
    )
    if document:
        delete_stmt = delete_stmt.where(
            DealReviewTableRow.deal_document_id == document.id,
        )
    else:
        delete_stmt = delete_stmt.where(
            DealReviewTableRow.deal_document_id.is_(None),
        )
    await session.execute(delete_stmt)
    session.add_all(target)
    if document and update_document_status:
        document.extraction_status = "extracted"
        document.review_status = "unreviewed"
    await session.flush()
    if document:
        await sync_deal_document_review_status(
            session,
            tenant_id=deal.tenant_id,
            deal_document_id=document.id,
        )
    return target


async def fetch_native_rows(
    session,
    *,
    deal: DealRow,
    table_name: str,
    deal_document_id: str | None,
    review_status: str | None,
    validation_status: str | None,
    q: str | None,
    sort: str,
    order: str,
    offset: int,
    limit: int,
) -> tuple[int, list[DealReviewTableRow]]:
    definition = await ensure_native_table_for_deal(
        session, deal=deal, table_name=table_name,
    )
    allowed_sort = {column["key"] for column in definition["columns"]}
    allowed_sort.update({"record_key", "review_status", "confidence", "updated_at"})
    if sort not in allowed_sort:
        raise NativeReviewTableConflictError(
            f"Unsupported sort field for {table_name}: {sort}"
        )
    stmt = select(DealReviewTableRow).where(
        DealReviewTableRow.tenant_id == deal.tenant_id,
        DealReviewTableRow.deal_id == deal.id,
        DealReviewTableRow.table_name == table_name,
    )
    if deal_document_id:
        stmt = stmt.where(DealReviewTableRow.deal_document_id == deal_document_id)
    if review_status:
        stmt = stmt.where(DealReviewTableRow.review_status == review_status)
    if validation_status:
        stmt = stmt.where(
            DealReviewTableRow.validation_status == validation_status,
        )
    if q:
        stmt = stmt.where(cast(DealReviewTableRow.values, String).ilike(f"%{q}%"))
    total = int(await session.scalar(
        select(func.count()).select_from(stmt.order_by(None).subquery()),
    ) or 0)
    if sort in {"record_key", "review_status", "confidence", "updated_at"}:
        column = getattr(DealReviewTableRow, sort)
    else:
        kind = next(
            item["kind"] for item in definition["columns"]
            if item["key"] == sort
        )
        json_value = DealReviewTableRow.values[sort]
        column = (
            cast(json_value.as_string(), Float)
            if kind in {"money", "percent", "ratio", "area", "number"}
            else cast(json_value.as_string(), Integer)
            if kind in {"months", "years", "days"}
            else json_value.as_string()
        )
    direction = column.asc() if order == "asc" else column.desc()
    rows = list((await session.scalars(
        stmt.order_by(direction.nulls_last(), DealReviewTableRow.id)
        .offset(offset).limit(limit)
    )).all())
    return total, rows


async def load_native_row(
    session, *, deal: DealRow, table_name: str, row_id: str,
) -> DealReviewTableRow:
    await ensure_native_table_for_deal(session, deal=deal, table_name=table_name)
    row = await session.get(DealReviewTableRow, row_id)
    if (
        row is None
        or row.tenant_id != deal.tenant_id
        or row.deal_id != deal.id
        or row.table_name != table_name
    ):
        raise NativeReviewTableNotFoundError("CRE Review table row not found")
    return row


def review_native_row(
    row: DealReviewTableRow,
    *,
    table_name: str,
    review_status: str,
    values: dict | None,
    user_id: str,
) -> None:
    changes = validate_native_values(table_name, values or {}, partial=True)
    if review_status == "corrected" and not changes:
        raise NativeReviewTableConflictError(
            "A corrected row must include at least one changed field"
        )
    if changes and review_status != "corrected":
        raise NativeReviewTableConflictError(
            "Row values may only change with review_status=corrected"
        )
    if changes:
        row.values = {**(row.values or {}), **changes}
    if review_status in {"approved", "corrected"}:
        definition = native_table_definition(table_name)
        required_fields = {
            column["key"] for column in definition["columns"]
            if column["required"]
        }
        validation = apply_native_row_validation(
            row, required_fields=required_fields,
        )
        if validation != "passed":
            raise NativeReviewTableConflictError(
                "A customer review cannot override failed system validation; "
                "correct the supported evidence or re-run extraction"
            )
    row.review_status = review_status
    row.reviewed_by_user_id = user_id
    row.reviewed_at = datetime.now(UTC)


async def sync_native_document_review_status(
    session, *, tenant_id: str, deal_document_id: str,
) -> str:
    try:
        return await sync_deal_document_review_status(
            session,
            tenant_id=tenant_id,
            deal_document_id=deal_document_id,
        )
    except LookupError as exc:
        raise NativeReviewTableNotFoundError(str(exc)) from exc


__all__ = [
    "NativeReviewTableConflictError",
    "NativeReviewTableNotFoundError",
    "ensure_native_table_for_deal",
    "fetch_native_rows",
    "load_native_row",
    "load_native_source_document",
    "replace_native_rows",
    "review_native_row",
    "sync_native_document_review_status",
]
