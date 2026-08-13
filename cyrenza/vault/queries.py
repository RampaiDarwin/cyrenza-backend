"""Shared vault-query helpers — Phase 7 remediation B2 / M5.

Every user-facing read path must hide rows that are in transient or
failed states. Those rows are visible to the reconciler (and the admin
"failed ingestion" view) but not to end-users browsing the vault.

Using a single helper means drift between endpoints is impossible: if a
future engineer adds a new read path, they add ``.where(ready(...))``
and get the correct behaviour by default.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy import Select, or_, select

from cyrenza.models import (
    DealDocumentRow,
    DealRow,
    PropertyRow,
    VaultFileRow,
    VaultFolderRow,
)

# The set of `status` values that are safe to expose to end users.
# Admin / reconciler paths see everything; they should not use this
# helper.
READY_STATUSES: tuple[str, ...] = ("ready",)


def ready_only(stmt: Select) -> Select:
    """Add a ``status='ready'`` filter to a VaultFileRow select.

    Null-safe: rows inserted before migration 022 don't have a status
    column and, after migration, will be backfilled to ``'ready'``.
    Adding this filter preserves their visibility.
    """
    return stmt.where(VaultFileRow.status.in_(READY_STATUSES))


def is_row_user_visible(row: VaultFileRow) -> bool:
    """Return True when ``row`` should appear to end users.

    Centralises the two checks a read path needs beyond the tenant /
    workspace filter: the soft-delete check and the two-phase status
    check. Use for paths that can't express the filter in SQL (e.g.
    ``session.get(VaultFileRow, file_id)``).
    """
    if row is None:
        return False
    if row.deleted_at is not None:
        return False
    if row.status not in READY_STATUSES:
        return False
    return True


async def folder_paths_for_ids(
    session: Any,
    folder_ids: Iterable[str],
) -> dict[str, str]:
    """Resolve folder paths outside router modules."""
    ids = set(folder_ids)
    if not ids:
        return {}
    rows = (await session.execute(
        select(VaultFolderRow.id, VaultFolderRow.path).where(
            VaultFolderRow.id.in_(ids),
        )
    )).all()
    return {folder_id: path for folder_id, path in rows}


async def deal_links_for_file(
    session: Any,
    *,
    tenant_id: str,
    workspace_id: str,
    file_id: str,
) -> list[tuple[DealDocumentRow, DealRow, PropertyRow | None]]:
    """Return every CRE Deal link for one canonical Vault file."""
    rows = (await session.execute(
        select(DealDocumentRow, DealRow, PropertyRow)
        .join(DealRow, DealRow.id == DealDocumentRow.deal_id)
        .outerjoin(PropertyRow, PropertyRow.id == DealRow.property_id)
        .where(
            DealDocumentRow.tenant_id == tenant_id,
            DealDocumentRow.vault_file_id == file_id,
            or_(
                DealDocumentRow.workspace_id == workspace_id,
                DealRow.workspace_id == workspace_id,
            ),
        )
        .order_by(DealRow.updated_at.desc())
    )).all()
    return list(rows)


async def deal_links_for_files(
    session: Any,
    *,
    tenant_id: str,
    workspace_id: str,
    file_ids: Iterable[str],
) -> list[tuple[DealDocumentRow, DealRow, PropertyRow | None]]:
    """Return CRE Deal links for a page of canonical Vault files."""
    ids = set(file_ids)
    if not ids:
        return []
    rows = (await session.execute(
        select(DealDocumentRow, DealRow, PropertyRow)
        .join(DealRow, DealRow.id == DealDocumentRow.deal_id)
        .outerjoin(PropertyRow, PropertyRow.id == DealRow.property_id)
        .where(
            DealDocumentRow.tenant_id == tenant_id,
            DealDocumentRow.workspace_id == workspace_id,
            DealDocumentRow.vault_file_id.in_(ids),
        )
        .order_by(DealDocumentRow.created_at.desc())
    )).all()
    return list(rows)
