"""Load reviewable table candidates from Deal documents in Vault."""
from __future__ import annotations

from typing import Any

from cyrenza.models import VaultFileRow


def source_security_gate(file_row: VaultFileRow) -> tuple[bool, str]:
    """Return whether a Vault source may enter CRE extraction."""
    if file_row.status == "rejected" or file_row.security_status == "rejected":
        return False, "rejected"
    if file_row.status != "ready" or file_row.security_status != "clean":
        return False, "quarantined"
    return True, "clean"

SUPPORTED_CRE_TABLE_TYPES = frozenset({"csv", "xlsx", "pdf", "docx"})


async def read_cre_table_candidates(
    file_row: VaultFileRow,
    *,
    max_rows: int,
) -> list[dict[str, Any]]:
    """Return normalized table candidates while preserving source location."""
    if file_row.document_type not in SUPPORTED_CRE_TABLE_TYPES:
        return []

    if file_row.document_type in {"csv", "xlsx"}:
        from cyrenza.tools.vault.tabular import read_tabular

        parsed = await read_tabular(
            storage_path=file_row.storage_path,
            storage_backend=file_row.storage_backend,
            document_type=file_row.document_type,
            max_rows=max_rows,
        )
        if parsed.get("error"):
            raise RuntimeError(str(parsed["error"]))
        candidates: list[dict[str, Any]] = [parsed]
        if file_row.document_type == "xlsx":
            for sheet_name in parsed.get("other_sheets") or []:
                sheet = await read_tabular(
                    storage_path=file_row.storage_path,
                    storage_backend=file_row.storage_backend,
                    document_type=file_row.document_type,
                    max_rows=max_rows,
                    sheet_name=str(sheet_name),
                )
                if not sheet.get("error"):
                    candidates.append(sheet)
        return candidates

    from cyrenza.vault.reader import read_file_with_quality

    extraction = await read_file_with_quality(
        storage_path=file_row.storage_path,
        storage_backend=file_row.storage_backend,
        document_type=file_row.document_type,
    )
    quality = dict(extraction.get("quality") or {})
    candidates = []
    for position, table in enumerate(extraction.get("tables") or [], start=1):
        headers = [str(value or "").strip() for value in table.get("headers") or []]
        rows = [
            list(row)
            for row in (table.get("rows") or [])[:max_rows]
            if isinstance(row, (list, tuple))
        ]
        if not headers or not rows:
            continue
        candidates.append({
            "headers": headers,
            "rows": rows,
            "sheet": table.get("sheet"),
            "page": table.get("page"),
            "table_index": position,
            "quality": quality,
            "normalized": {},
        })
    return candidates


def table_source_locator(candidate: dict[str, Any]) -> dict[str, Any]:
    """Return the stable location shared by rows from one source table."""
    locator: dict[str, Any] = {}
    if candidate.get("sheet"):
        locator["sheet"] = str(candidate["sheet"])
    if candidate.get("page") is not None:
        locator["page"] = int(candidate["page"])
    if candidate.get("table_index") is not None:
        locator["table"] = int(candidate["table_index"])
    return locator
