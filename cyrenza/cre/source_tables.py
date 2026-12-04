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

SUPPORTED_CRE_TABLE_TYPES = frozenset({
    "csv", "xls", "xlsx", "pdf", "doc", "docx", "pptx",
})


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
        _attach_candidate_coverage(parsed)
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
                    _attach_candidate_coverage(sheet)
                    candidates.append(sheet)
        return candidates

    from cyrenza.vault.reader import read_file_with_quality

    extraction = await read_file_with_quality(
        storage_path=file_row.storage_path,
        storage_backend=file_row.storage_backend,
        document_type=file_row.document_type,
    )
    quality = dict(extraction.get("quality") or {})
    structural_coverage = dict(extraction.get("coverage") or {})
    candidates = []
    for position, table in enumerate(extraction.get("tables") or [], start=1):
        headers = [str(value or "").strip() for value in table.get("headers") or []]
        all_rows = [
            list(row)
            for row in (table.get("rows") or [])
            if isinstance(row, (list, tuple))
        ]
        rows = all_rows[:max_rows]
        if not headers or not rows:
            continue
        source_row_count = max(
            len(all_rows), int(table.get("row_count") or 0),
        )
        upstream_truncated = max(0, int(table.get("truncated_rows") or 0))
        truncated_rows = max(
            upstream_truncated,
            max(0, source_row_count - len(rows)),
        )
        candidate = {
            "headers": headers,
            "rows": rows,
            "sheet": table.get("sheet"),
            "page": table.get("page"),
            "slide": table.get("slide"),
            "shape": table.get("shape"),
            "table_index": position,
            "row_count": source_row_count,
            "truncated_rows": truncated_rows,
            "quality": quality,
            "structural_coverage": structural_coverage,
            "normalized": {},
        }
        _attach_candidate_coverage(candidate)
        candidates.append(candidate)
    return candidates


def table_candidate_coverage(candidate: dict[str, Any]) -> dict[str, Any]:
    """Return explicit row and structural coverage for one candidate table."""
    existing = dict(candidate.get("candidate_coverage") or {})
    if existing:
        return existing
    return _attach_candidate_coverage(candidate)


def table_candidate_is_complete(candidate: dict[str, Any]) -> bool:
    """Return whether a candidate may safely enter deterministic production."""
    return bool(table_candidate_coverage(candidate).get("complete"))


def _attach_candidate_coverage(candidate: dict[str, Any]) -> dict[str, Any]:
    rows = list(candidate.get("rows") or [])
    source_row_count = max(len(rows), int(candidate.get("row_count") or 0))
    truncated_rows = max(
        int(candidate.get("truncated_rows") or 0),
        max(0, source_row_count - len(rows)),
    )
    structural = dict(candidate.get("structural_coverage") or {})
    structural_complete = structural.get("complete") is not False
    coverage = {
        "source_row_count": source_row_count,
        "processed_row_count": len(rows),
        "truncated_row_count": truncated_rows,
        "structural_coverage": structural,
        "complete": truncated_rows == 0 and structural_complete,
    }
    candidate["row_count"] = source_row_count
    candidate["truncated_rows"] = truncated_rows
    candidate["candidate_coverage"] = coverage
    return coverage


def table_source_locator(candidate: dict[str, Any]) -> dict[str, Any]:
    """Return the stable location shared by rows from one source table."""
    locator: dict[str, Any] = {}
    if candidate.get("sheet"):
        locator["sheet"] = str(candidate["sheet"])
    if candidate.get("page") is not None:
        locator["page"] = int(candidate["page"])
    if candidate.get("slide") is not None:
        locator["slide"] = int(candidate["slide"])
    if candidate.get("shape") is not None:
        locator["shape"] = int(candidate["shape"])
    if candidate.get("table_index") is not None:
        locator["table"] = int(candidate["table_index"])
    return locator
