"""Typed query helpers for CRE property, deal and evidence records."""
from __future__ import annotations

from sqlalchemy import func, select, update

from cyrenza.models import (
    DealDocumentRow,
    DealRow,
    DealVarianceRow,
    PropertyRow,
    VaultFileRow,
)


async def fetch_properties(
    session,
    *,
    tenant_id: str,
    workspace_id: str,
    status: str | None,
    asset_class: str | None,
    limit: int,
) -> list[PropertyRow]:
    stmt = select(PropertyRow).where(
        PropertyRow.tenant_id == tenant_id,
        PropertyRow.workspace_id == workspace_id,
    )
    if status:
        stmt = stmt.where(PropertyRow.status == status)
    if asset_class:
        stmt = stmt.where(PropertyRow.asset_class == asset_class)
    return list((await session.scalars(
        stmt.order_by(PropertyRow.updated_at.desc()).limit(limit)
    )).all())


async def fetch_deals(
    session,
    *,
    tenant_id: str,
    workspace_id: str,
    stage: str | None,
    status: str | None,
    property_id: str | None,
    limit: int,
) -> list[DealRow]:
    stmt = select(DealRow).where(
        DealRow.tenant_id == tenant_id,
        DealRow.workspace_id == workspace_id,
    )
    if stage:
        stmt = stmt.where(DealRow.stage == stage)
    if status:
        stmt = stmt.where(DealRow.status == status)
    if property_id:
        stmt = stmt.where(DealRow.property_id == property_id)
    return list((await session.scalars(
        stmt.order_by(DealRow.updated_at.desc()).limit(limit)
    )).all())


async def property_code_exists(
    session, *, tenant_id: str, workspace_id: str, property_code: str,
) -> bool:
    row_id = await session.scalar(
        select(PropertyRow.id).where(
            PropertyRow.tenant_id == tenant_id,
            PropertyRow.workspace_id == workspace_id,
            PropertyRow.property_code == property_code,
        )
    )
    return row_id is not None


async def deal_code_exists(
    session, *, tenant_id: str, workspace_id: str, deal_code: str,
) -> bool:
    row_id = await session.scalar(
        select(DealRow.id).where(
            DealRow.tenant_id == tenant_id,
            DealRow.workspace_id == workspace_id,
            DealRow.deal_code == deal_code,
        )
    )
    return row_id is not None


async def deal_summary_counts(
    session, *, tenant_id: str, deal_id: str,
) -> tuple[int, int]:
    document_count = await session.scalar(
        select(func.count()).select_from(DealDocumentRow).where(
            DealDocumentRow.tenant_id == tenant_id,
            DealDocumentRow.deal_id == deal_id,
        )
    )
    open_variance_count = await session.scalar(
        select(func.count()).select_from(DealVarianceRow).where(
            DealVarianceRow.tenant_id == tenant_id,
            DealVarianceRow.deal_id == deal_id,
            DealVarianceRow.status == "open",
        )
    )
    return int(document_count or 0), int(open_variance_count or 0)


async def find_deal_document(
    session, *, deal_id: str, vault_file_id: str,
) -> DealDocumentRow | None:
    return await session.scalar(
        select(DealDocumentRow).where(
            DealDocumentRow.deal_id == deal_id,
            DealDocumentRow.vault_file_id == vault_file_id,
        )
    )


async def clear_primary_document(
    session, *, tenant_id: str, deal_id: str, document_kind: str,
) -> None:
    await session.execute(
        update(DealDocumentRow)
        .where(
            DealDocumentRow.tenant_id == tenant_id,
            DealDocumentRow.deal_id == deal_id,
            DealDocumentRow.document_kind == document_kind,
        )
        .values(is_primary=False)
    )


async def fetch_deal_documents(
    session,
    *,
    tenant_id: str,
    deal_id: str,
    document_kind: str | None,
) -> list[tuple[DealDocumentRow, VaultFileRow]]:
    stmt = (
        select(DealDocumentRow, VaultFileRow)
        .join(VaultFileRow, VaultFileRow.id == DealDocumentRow.vault_file_id)
        .where(
            DealDocumentRow.tenant_id == tenant_id,
            DealDocumentRow.deal_id == deal_id,
            VaultFileRow.deleted_at.is_(None),
        )
    )
    if document_kind:
        stmt = stmt.where(DealDocumentRow.document_kind == document_kind)
    rows = await session.execute(stmt.order_by(DealDocumentRow.created_at.desc()))
    return list(rows.all())
