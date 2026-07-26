"""Structured CSV/XLSX extraction for vault_fetch (Tranche 6).

When the agent fetches a csv/xlsx file, return structured
``{headers, rows}`` instead of raw comma-separated text. The agent
stops re-parsing CSVs and the token cost drops because column labels
are carried once, not per row.

Pattern follows ``cyrenza/vault/reader.py`` — the same openpyxl path
already used elsewhere. CSV goes through the stdlib ``csv`` module.
"""

from __future__ import annotations

import csv
import io
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


# Default cap — large enough to cover most business spreadsheets
# (a 2000-row CSV is ~200 KB of text; 500 rows keeps token cost
# sane). Callers can bump via the `max_rows` kwarg.
DEFAULT_MAX_ROWS = 500


async def read_tabular(
    *,
    storage_path: str,
    document_type: str,
    storage_backend: str | None = None,
    max_rows: int = DEFAULT_MAX_ROWS,
    sheet_name: str | None = None,
) -> dict[str, Any]:
    """Read a csv/xlsx file and return structured rows.

    Returns:
        ``{"headers": [...], "rows": [[...], ...], "row_count": N,
           "truncated_rows": K, "sheet": "Sheet1", "other_sheets": [...]}``

    ``other_sheets`` is populated for XLSX with >1 sheet (names only).
    Callers can re-fetch with a sheet_name arg if needed (follow-up
    feature — not wired into the first cut).
    """
    from cyrenza.vault.storage import read_file_bytes

    try:
        data = await read_file_bytes(storage_path, backend=storage_backend)
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as e:
        logger.warning(
            "tabular_read_failed", storage_path=storage_path, error=str(e),
        )
        return {"error": f"Failed to read file: {e}", "headers": [], "rows": []}

    doc = (document_type or "").lower()
    if doc == "csv":
        result = _parse_csv(data, max_rows)
    elif doc in ("xlsx", "xls"):
        result = _parse_xlsx(data, max_rows, sheet_name=sheet_name)
    else:
        return {
            "error": f"Unsupported tabular type: {document_type!r}",
            "headers": [], "rows": [],
        }

    # 2026-07-02 (capability-diagnosis fix) — additive normalization for messy
    # CRE spreadsheets: real header detection under title rows, stacked-header
    # merge, merged-cell forward-fill, TOTAL-row separation, and the
    # "totals must tie" recomputation. Raw headers/rows stay untouched; the
    # `normalized` key only appears when normalization actually learned
    # something, so clean files keep their exact payload.
    try:
        if result.get("headers") or result.get("rows"):
            from cyrenza.tools.vault.table_normalizer import (
                normalization_applies,
                normalize_table,
            )
            norm = normalize_table([result["headers"], *result["rows"]])
            if normalization_applies(norm):
                result["normalized"] = norm
    # rationale: normalization is best-effort enrichment; the raw parse result is the contract
    except Exception as e:
        logger.warning("table_normalization_failed", error=str(e)[:200])

    return result


def _parse_csv(data: bytes, max_rows: int) -> dict[str, Any]:
    """Parse CSV bytes via stdlib. Assumes first row is headers
    (matches most business CSVs)."""
    try:
        text = data.decode("utf-8-sig", errors="replace")
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as e:
        return {"error": f"CSV decode failed: {e}", "headers": [], "rows": []}

    reader = csv.reader(io.StringIO(text))
    rows_iter = iter(reader)
    headers: list[str] = []
    try:
        headers = [h.strip() for h in next(rows_iter)]
    except StopIteration:
        return {"headers": [], "rows": [], "row_count": 0, "truncated_rows": 0}

    rows: list[list[str]] = []
    total = 0
    width = len(headers)
    for r in rows_iter:
        total += 1
        width = max(width, len(r))
        if len(rows) < max_rows:
            rows.append(list(r))

    # Broker exports often put a one-cell title above a much wider table. Do
    # not let that title truncate the actual header and every data row.
    headers += [""] * max(0, width - len(headers))
    rows = [row + [""] * max(0, width - len(row)) for row in rows]

    return {
        "headers": headers,
        "rows": rows,
        "row_count": total,
        "truncated_rows": max(0, total - len(rows)),
        "sheet": None,
        "other_sheets": [],
    }


def _parse_xlsx(
    data: bytes,
    max_rows: int,
    *,
    sheet_name: str | None = None,
) -> dict[str, Any]:
    """Parse XLSX bytes via openpyxl. Reads the first sheet by default
    and lists the other sheet names in the response."""
    try:
        import openpyxl
    except ImportError:
        return {
            "error": "openpyxl not available for XLSX parsing",
            "headers": [], "rows": [],
        }

    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as e:
        return {"error": f"XLSX load failed: {e}", "headers": [], "rows": []}

    sheet_names = wb.sheetnames
    if not sheet_names:
        return {
            "headers": [], "rows": [], "row_count": 0,
            "truncated_rows": 0, "sheet": None, "other_sheets": [],
        }

    if sheet_name is not None and sheet_name not in sheet_names:
        return {
            "error": f"XLSX sheet not found: {sheet_name!r}",
            "headers": [], "rows": [], "sheet": None,
            "other_sheets": sheet_names,
        }
    primary = sheet_name or sheet_names[0]
    other_sheets = [name for name in sheet_names if name != primary]
    ws = wb[primary]

    iterator = ws.iter_rows(values_only=True)
    try:
        first_row = next(iterator)
    except StopIteration:
        return {
            "headers": [], "rows": [], "row_count": 0,
            "truncated_rows": 0, "sheet": primary,
            "other_sheets": other_sheets,
        }

    headers = [_cell(v) for v in first_row]
    rows: list[list[str]] = []
    total = 0
    for r in iterator:
        total += 1
        if len(rows) < max_rows:
            row_values = [_cell(v) for v in r]
            # Trim trailing columns if longer than header.
            if len(row_values) > len(headers):
                row_values = row_values[:len(headers)]
            elif len(row_values) < len(headers):
                row_values += [""] * (len(headers) - len(row_values))
            rows.append(row_values)

    return {
        "headers": headers,
        "rows": rows,
        "row_count": total,
        "truncated_rows": max(0, total - len(rows)),
        "sheet": primary,
        "other_sheets": other_sheets,
    }


def _cell(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, (int, float)):
        return str(v)
    return str(v)
