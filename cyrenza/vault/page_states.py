"""Persistence for current page-level OCR and layout state."""

from __future__ import annotations

from sqlalchemy import delete

from cyrenza.models import VaultDocumentPageRow, VaultFileRow


async def replace_page_states(
    session,
    *,
    file_row: VaultFileRow,
    extraction_method: str,
    pages: tuple[dict, ...],
) -> None:
    await session.execute(
        delete(VaultDocumentPageRow).where(
            VaultDocumentPageRow.tenant_id == file_row.tenant_id,
            VaultDocumentPageRow.vault_file_id == file_row.id,
        )
    )
    session.add_all([
        VaultDocumentPageRow(
            tenant_id=file_row.tenant_id,
            workspace_id=file_row.workspace_id,
            vault_file_id=file_row.id,
            page_number=int(page["page_number"]),
            processing_state=str(page["state"]),
            extraction_method=str(page.get("method") or extraction_method),
            extraction_version=str(
                page.get("extraction_version") or "reader-v3",
            ),
            confidence=page.get("confidence"),
            width=page.get("width"),
            height=page.get("height"),
            rotation=int(page.get("rotation") or 0),
            rotation_applied=float(page.get("rotation_applied") or 0),
            is_truncated=bool(page.get("truncated")),
            warnings=list(page.get("warnings") or ()),
            text_length=int(page.get("text_length") or 0),
            layout_regions=list(page.get("layout_regions") or ()),
        )
        for page in pages
    ])
    file_row.page_count = len(pages) or file_row.page_count


__all__ = ["replace_page_states"]
