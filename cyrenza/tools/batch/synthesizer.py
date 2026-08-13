"""Phase 3: XLSX generation from extraction results.

Consistency checking has moved to cross_intel.py. This module handles
spreadsheet generation only.
"""

from __future__ import annotations

import csv
import io
import json
from typing import Any

import structlog

from cyrenza.tools.batch.models import (
    EXTRACTED_META_FIELDS,
    DocumentResult,
    DocumentRole,
    ExtractionPlan,
)

logger = structlog.get_logger(__name__)


def _get_target_category_ids(plan: ExtractionPlan) -> set[str]:
    """Get category IDs that are target documents (for XLSX inclusion)."""
    return {
        cat.category_id for cat in plan.categories
        if cat.role == DocumentRole.TARGET
    }


async def generate_xlsx(
    results: list[DocumentResult],
    plan: ExtractionPlan,
) -> bytes:
    """Generate XLSX spreadsheet from extraction results.

    Only includes target documents (reference/context/linking excluded).
    Uses openpyxl directly. Falls back to CSV if openpyxl unavailable.
    """
    target_cats = _get_target_category_ids(plan)
    successful = [
        r for r in results
        if r.extracted_data and r.category_id in target_cats
    ]
    if not successful:
        return _generate_csv_fallback(results, plan)

    try:
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
        from openpyxl.worksheet.worksheet import Worksheet

        wb = openpyxl.Workbook()
        ws = wb.active
        assert isinstance(ws, Worksheet)
        ws.title = "Extracted Data"

        # Collect all field names across results
        all_fields = ["filename", "category", "completeness"]
        for r in successful:
            ed = r.extracted_data or {}
            data = ed.get("extracted_fields", ed)
            if isinstance(data, dict):
                for k in data:
                    if k not in all_fields and k not in EXTRACTED_META_FIELDS:
                        all_fields.append(k)

        # Header row with styling
        header_fill = PatternFill(
            start_color="1a73e8", end_color="1a73e8", fill_type="solid",
        )
        header_font = Font(bold=True, color="FFFFFF", size=11)

        for col, field_name in enumerate(all_fields, 1):
            cell = ws.cell(row=1, column=col, value=field_name)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center")

        # Data rows
        for row_idx, r in enumerate(successful, 2):
            ws.cell(row=row_idx, column=1, value=r.filename)
            ws.cell(row=row_idx, column=2, value=r.category_id)
            ws.cell(row=row_idx, column=3, value=r.completeness_score)

            ed = r.extracted_data or {}
            data = ed.get("extracted_fields", ed)
            if isinstance(data, dict):
                for col_idx, field_name in enumerate(all_fields[3:], 4):
                    v = data.get(field_name)
                    if isinstance(v, (list, dict)):
                        v = json.dumps(v, default=str)
                    ws.cell(row=row_idx, column=col_idx, value=v)

        # Auto-filter and freeze header
        ws.auto_filter.ref = ws.dimensions
        ws.freeze_panes = "A2"

        # Auto-width columns (capped at 50)
        for col_cells in ws.columns:
            col_tuple = tuple(col_cells)
            if not col_tuple:
                continue
            max_len = 0
            column_index = col_tuple[0].column
            if column_index is None:
                continue
            col_letter = get_column_letter(column_index)
            for column_cell in col_tuple:
                if column_cell.value:
                    max_len = max(max_len, len(str(column_cell.value)))
            ws.column_dimensions[col_letter].width = min(max_len + 2, 50)

        # Add risk assessment sheet if any results have it
        risk_results = [r for r in successful if r.risk_assessment]
        if risk_results:
            ws_risk = wb.create_sheet("Risk Assessment")
            risk_headers = ["filename", "severity", "flags"]
            for col, h in enumerate(risk_headers, 1):
                cell = ws_risk.cell(row=1, column=col, value=h)
                cell.fill = header_fill
                cell.font = header_font
            for row_idx, r in enumerate(risk_results, 2):
                ws_risk.cell(row=row_idx, column=1, value=r.filename)
                ra = r.risk_assessment or {}
                ws_risk.cell(row=row_idx, column=2, value=ra.get("severity", ""))
                flags = ra.get("flags", [])
                ws_risk.cell(row=row_idx, column=3, value="; ".join(str(f) for f in flags))

        output = io.BytesIO()
        wb.save(output)
        return output.getvalue()

    except ImportError:
        logger.warning("openpyxl_unavailable_csv_fallback")
        return _generate_csv_fallback(results, plan)
    # rationale: batch synthesis guard; single-document failure must not abort the batch
    except Exception as e:
        logger.warning("xlsx_generation_failed", error=str(e))
        return _generate_csv_fallback(results, plan)


def _generate_csv_fallback(
    results: list[DocumentResult],
    plan: ExtractionPlan,
) -> bytes:
    """Fallback: generate CSV if openpyxl is unavailable."""
    output = io.StringIO()
    target_cats = _get_target_category_ids(plan)
    successful = [
        r for r in results
        if r.extracted_data and r.category_id in target_cats
    ]

    if not successful:
        return b"No data extracted"

    all_fields = ["filename", "category", "completeness"]
    for r in successful:
        ed = r.extracted_data or {}
        data = ed.get("extracted_fields", ed)
        if isinstance(data, dict):
            for k in data:
                if k not in all_fields and k not in EXTRACTED_META_FIELDS:
                    all_fields.append(k)

    writer = csv.DictWriter(output, fieldnames=all_fields, extrasaction="ignore")
    writer.writeheader()
    for r in successful:
        ed = r.extracted_data or {}
        data = ed.get("extracted_fields", ed)
        csv_row: dict[str, Any] = {
            "filename": r.filename,
            "category": r.category_id,
            "completeness": r.completeness_score,
        }
        if isinstance(data, dict):
            csv_row.update({
                k: v for k, v in data.items() if k not in EXTRACTED_META_FIELDS
            })
        writer.writerow(csv_row)

    return output.getvalue().encode("utf-8")
