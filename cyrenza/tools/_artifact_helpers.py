"""Pure helpers + tabular renderers extracted from create_artifact.py
(Remediation Phase 7 / B6 partial).

The Phase 7 plan originally proposed splitting ``create_artifact.py``
into six sibling modules. The full split requires characterisation
tests for the DOCX / PDF / PPTX renderers (byte-equality pre- and
post-split) which exceed the scope of this PR. This file takes the
low-risk half of the split: pure helpers and the tabular renderers
(XLSX, CSV, JSON) — all of which are self-contained pure functions
of their inputs, with existing test coverage that exercises them
end-to-end.

After this extract:
  * create_artifact.py is ~450 lines smaller.
  * All external callers keep working via a re-export line inside
    create_artifact.py — ``from cyrenza.tools._artifact_helpers
    import *`` hoists every function back into the old module
    namespace, so ``cyrenza.tools.create_artifact._create_xlsx`` and
    ``_should_run_synthesis`` stay callable by their historical paths.

Anything requiring careful byte-diff validation (the large DOCX /
PDF / PPTX builders, the inline synthesis orchestrator) stays in
create_artifact.py for a follow-up PR that lands alongside
characterisation tests.
"""

from __future__ import annotations

import io
import json
from typing import Any


# ---------------------------------------------------------------------------
# Synthesis routing helper
# ---------------------------------------------------------------------------


def _should_run_synthesis(args: dict[str, Any]) -> bool:
    """Decide whether to route this call through the synthesis engine.

    We synthesize when ANY of the following is true:
      * The caller supplied structured findings
      * The caller supplied an artifact_type or audience (signals intent)
      * Neither explicit content NOR hand-authored sections were provided
        (the legacy "just reformat my chat" path is exactly what synthesis
        replaces — so we route it through the engine with the narrative
        as the agent's chat and an empty findings dict)

    We SKIP synthesis when:
      * The caller supplied an explicit `sections` list (they want hand
        authoring; we respect it — that bypass is documented in the schema)
      * The caller supplied explicit `content` AND explicit `sections`
        (same — hand-authored)
    """
    # Hand-authored sections — respect the opt-out.
    raw_sections = args.get("sections")
    if isinstance(raw_sections, list) and raw_sections:
        return False

    # Findings present → synthesize.
    findings = args.get("findings")
    if isinstance(findings, dict) and findings:
        return True

    # Explicit intent signals → synthesize.
    if args.get("artifact_type") or args.get("audience"):
        return True

    # Default: legacy call with just title/format. Route through synthesis
    # anyway — this is the duplication fix. The engine uses the agent's chat
    # as narrative and the empty findings bucket degrades to a generic
    # report template.
    return True


# ---------------------------------------------------------------------------
# Legacy markdown splitter (used by the PPTX legacy path)
# ---------------------------------------------------------------------------


def _legacy_split_markdown(content: str) -> list[tuple[str, str]]:
    """Split a markdown blob into (heading, body) tuples using ## / # as the
    split boundary. Used only by the legacy PPTX path where no structured
    sections list was supplied (e.g. very old callers that bypass the Phase 1
    synthesis engine)."""
    if not content or not content.strip():
        return [("", "")]
    import re as _re
    parts = _re.split(r"(?m)^(#{1,2})\s+(.+)$", content)
    # parts shape: [pre, '##', 'title', body, '##', 'title', body, ...]
    blocks: list[tuple[str, str]] = []
    pre = parts[0].strip()
    if pre:
        blocks.append(("Overview", pre))
    i = 1
    while i + 2 < len(parts):
        title = parts[i + 1].strip()
        body = parts[i + 2].strip()
        blocks.append((title or f"Section {len(blocks) + 1}", body))
        i += 3
    if not blocks:
        blocks.append(("Overview", content))
    return blocks


# ---------------------------------------------------------------------------
# XLSX renderer (tabular, pure)
# ---------------------------------------------------------------------------


def _create_xlsx(title: str, table_data: dict | None, content: str) -> bytes:
    """Generate a professionally formatted XLSX spreadsheet.

    Features:
    - Styled headers (bold, white text, blue background, borders)
    - Auto-fit column widths (capped at 50 chars)
    - Frozen header row
    - Auto-filter on all columns
    - Number format detection (currency, percentages, decimals)
    - Formula support (cell values starting with '=' are treated as formulas)
    - Multiple sheets via `sheets` array in table_data
    - Alternating row shading for readability
    """
    import openpyxl
    from openpyxl.styles import (
        Font, PatternFill, Alignment, Border, Side, numbers,
    )
    from openpyxl.utils import get_column_letter

    # Styling constants
    HEADER_FILL = PatternFill(start_color="1a73e8", end_color="1a73e8", fill_type="solid")
    HEADER_FONT = Font(bold=True, color="FFFFFF", size=11, name="Calibri")
    HEADER_ALIGN = Alignment(horizontal="center", vertical="center", wrap_text=True)
    DATA_FONT = Font(size=11, name="Calibri")
    STRIPE_FILL = PatternFill(start_color="f0f4ff", end_color="f0f4ff", fill_type="solid")
    THIN_BORDER = Border(
        left=Side(style="thin", color="d0d0d0"),
        right=Side(style="thin", color="d0d0d0"),
        top=Side(style="thin", color="d0d0d0"),
        bottom=Side(style="thin", color="d0d0d0"),
    )
    HEADER_BORDER = Border(
        left=Side(style="thin", color="1a73e8"),
        right=Side(style="thin", color="1a73e8"),
        top=Side(style="thin", color="1a73e8"),
        bottom=Side(style="medium", color="0d47a1"),
    )

    def _guess_number_format(value: Any) -> str | None:
        """Detect number format from value patterns."""
        if isinstance(value, str):
            v = value.strip()
            # Currency patterns: $1,234.56 / R1,234 / €1,234
            if v and v[0] in "$€£¥₹R" and any(c.isdigit() for c in v):
                return '#,##0.00'
            # Percentage: 12.5% or 12%
            if v.endswith("%") and v[:-1].replace(".", "").replace("-", "").isdigit():
                try:
                    return None  # Will convert to number below
                except ValueError:
                    pass
        return None

    def _coerce_value(value: Any) -> Any:
        """Convert string values to proper types for Excel."""
        if not isinstance(value, str):
            return value
        v = value.strip()
        # Formula
        if v.startswith("="):
            return v  # openpyxl treats '=' prefix as formula
        # Currency: strip symbol, return as number
        for sym in ("$", "€", "£", "¥", "₹"):
            if v.startswith(sym):
                try:
                    return float(v[len(sym):].replace(",", "").strip())
                except ValueError:
                    return value
        if v.startswith("R") and len(v) > 1 and (v[1].isdigit() or v[1] == " "):
            try:
                return float(v[1:].replace(",", "").replace(" ", "").strip())
            except ValueError:
                return value
        # Percentage: convert to decimal for Excel
        if v.endswith("%"):
            try:
                return float(v[:-1].strip()) / 100
            except ValueError:
                return value
        # Plain number
        cleaned = v.replace(",", "")
        try:
            if "." in cleaned:
                return float(cleaned)
            return int(cleaned)
        except ValueError:
            return value

    def _apply_number_format(cell: Any, original_value: Any, col_values: list) -> None:
        """Apply Excel number format based on the original string value."""
        if isinstance(original_value, str):
            v = original_value.strip()
            for sym in ("$", "€", "£", "¥", "₹"):
                if v.startswith(sym):
                    cell.number_format = f'{sym}#,##0.00'
                    cell.alignment = Alignment(horizontal="right")
                    return
            if v.startswith("R") and len(v) > 1 and (v[1].isdigit() or v[1] == " "):
                cell.number_format = 'R#,##0.00'
                cell.alignment = Alignment(horizontal="right")
                return
            if v.endswith("%"):
                cell.number_format = '0.0%'
                cell.alignment = Alignment(horizontal="right")
                return
        if isinstance(cell.value, (int, float)) and not isinstance(cell.value, bool):
            cell.alignment = Alignment(horizontal="right")
            if isinstance(cell.value, float) and cell.value != int(cell.value):
                cell.number_format = '#,##0.00'
            elif isinstance(cell.value, int) and abs(cell.value) >= 1000:
                cell.number_format = '#,##0'

    def _write_sheet(ws: Any, headers: list, rows: list) -> None:
        """Write data to a worksheet with full formatting."""
        # Track column widths (start with header lengths)
        col_widths = [len(str(h)) + 4 for h in headers] if headers else []

        # Write headers
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.font = HEADER_FONT
            cell.fill = HEADER_FILL
            cell.alignment = HEADER_ALIGN
            cell.border = HEADER_BORDER

        # Write data rows with formatting
        for row_idx, row_data in enumerate(rows, 2):
            is_stripe = (row_idx % 2 == 0)
            for col_idx, value in enumerate(row_data, 1):
                original = value
                coerced = _coerce_value(value)
                cell = ws.cell(row=row_idx, column=col_idx, value=coerced)
                cell.font = DATA_FONT
                cell.border = THIN_BORDER
                if is_stripe:
                    cell.fill = STRIPE_FILL
                # Apply number format based on original string
                _apply_number_format(cell, original, [])
                # Track column width
                display_len = len(str(value)) + 2 if value is not None else 2
                if col_idx <= len(col_widths):
                    col_widths[col_idx - 1] = max(col_widths[col_idx - 1], display_len)
                else:
                    col_widths.append(display_len)

        # Set column widths (capped at 50)
        for col_idx, width in enumerate(col_widths, 1):
            ws.column_dimensions[get_column_letter(col_idx)].width = min(width, 50)

        # Freeze header row
        ws.freeze_panes = "A2"

        # Auto-filter
        if headers and rows:
            ws.auto_filter.ref = ws.dimensions

        # Set row height for header
        ws.row_dimensions[1].height = 28

    wb = openpyxl.Workbook()
    ws = wb.active

    if table_data:
        # Support for multiple sheets: if table_data has a "sheets" array,
        # create one sheet per entry. Otherwise, use single-sheet mode.
        sheets_data = table_data.get("sheets")
        if sheets_data and isinstance(sheets_data, list) and len(sheets_data) > 0:
            # Multi-sheet mode
            ws.title = sheets_data[0].get("sheet_name", "Sheet1")
            _write_sheet(
                ws,
                sheets_data[0].get("headers", []),
                sheets_data[0].get("rows", []),
            )
            for sheet_def in sheets_data[1:]:
                new_ws = wb.create_sheet(title=sheet_def.get("sheet_name", "Sheet"))
                _write_sheet(
                    new_ws,
                    sheet_def.get("headers", []),
                    sheet_def.get("rows", []),
                )
        else:
            # Single-sheet mode
            ws.title = table_data.get("sheet_name", "Sheet1")
            _write_sheet(
                ws,
                table_data.get("headers", []),
                table_data.get("rows", []),
            )
    elif content:
        # Parse tab-separated or line-separated content
        for row_idx, line in enumerate(content.strip().split("\n"), 1):
            for col_idx, cell_value in enumerate(line.split("\t"), 1):
                ws.cell(row=row_idx, column=col_idx, value=cell_value.strip())

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


# ---------------------------------------------------------------------------
# CSV + JSON renderers (tabular, pure)
# ---------------------------------------------------------------------------


def _create_csv(table_data: dict | None, content: str) -> bytes:
    """Generate CSV content."""
    import csv

    buffer = io.StringIO()
    writer = csv.writer(buffer)

    if table_data:
        headers = table_data.get("headers", [])
        rows = table_data.get("rows", [])
        if headers:
            writer.writerow(headers)
        for row in rows:
            writer.writerow(row)
    elif content:
        buffer.write(content)

    return buffer.getvalue().encode("utf-8")


def _create_json(content: str, table_data: dict | None) -> bytes:
    """Generate JSON content."""
    if table_data:
        data = table_data
    else:
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            data = {"content": content}

    return json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")


# ---------------------------------------------------------------------------
# Content restructuring (markdown → sectioned document model)
# ---------------------------------------------------------------------------


def _restructure_content(content: str) -> dict:
    """Parse markdown content into structured document components.

    Returns a dict with:
      - executive_summary: str (first paragraph or Summary/Overview section)
      - sections: list of {title, content, level}
      - appendix_sections: list of {title, content}
    """
    import re

    if not content or not content.strip():
        return {"executive_summary": "", "sections": [], "appendix_sections": []}

    # Strip fenced code blocks to avoid '#' inside code being parsed as headings.
    # Store them and restore after parsing.
    code_blocks: list[str] = []

    def _stash_code(m: re.Match) -> str:
        code_blocks.append(m.group(0))
        return f"\x00CODEBLOCK{len(code_blocks) - 1}\x00"

    working = re.sub(r"```[\s\S]*?```", _stash_code, content)

    def _restore_code(text: str) -> str:
        for i, block in enumerate(code_blocks):
            text = text.replace(f"\x00CODEBLOCK{i}\x00", block)
        return text

    # Split by H1/H2 headings, keeping the heading line
    parts = re.split(r"^(#{1,2}\s+.+)$", working, flags=re.MULTILINE)

    summary_keywords = {"summary", "executive summary", "overview", "introduction"}
    appendix_keywords = {
        "appendix", "appendices", "references", "methodology",
        "notes", "disclaimer", "disclaimers", "sources",
    }

    executive_summary = ""
    sections: list[dict] = []
    appendix_sections: list[dict] = []

    # parts[0] is text before the first heading (preamble)
    preamble = parts[0].strip() if parts else ""

    # Process heading+content pairs
    i = 1
    while i < len(parts):
        heading_line = parts[i].strip()
        body = parts[i + 1].strip() if i + 1 < len(parts) else ""
        i += 2

        level_match = re.match(r"^(#{1,2})\s+(.+)$", heading_line)
        if not level_match:
            continue
        level = len(level_match.group(1))
        heading_text = level_match.group(2).strip()
        heading_lower = heading_text.lower().strip("*_")

        if heading_lower in summary_keywords:
            executive_summary = _restore_code(body)
        elif heading_lower in appendix_keywords or heading_lower.startswith("appendix"):
            appendix_sections.append({
                "title": heading_text,
                "content": _restore_code(body),
            })
        else:
            sections.append({
                "title": heading_text,
                "content": _restore_code(body),
                "level": level,
            })

    # If no explicit summary section found, use preamble (text before first heading)
    if not executive_summary and preamble:
        # Use first paragraph of preamble
        paragraphs = preamble.split("\n\n")
        executive_summary = _restore_code(paragraphs[0])
        # If preamble has more content after the first paragraph, prepend it to sections
        if len(paragraphs) > 1:
            remaining = "\n\n".join(paragraphs[1:])
            if remaining.strip():
                sections.insert(0, {
                    "title": "",
                    "content": _restore_code(remaining),
                    "level": 2,
                })

    # If no headings at all, split into exec summary (first paragraph) + body
    if not sections and not appendix_sections and not executive_summary:
        paragraphs = content.strip().split("\n\n")
        executive_summary = paragraphs[0] if paragraphs else ""
        if len(paragraphs) > 1:
            sections.append({
                "title": "Analysis",
                "content": "\n\n".join(paragraphs[1:]),
                "level": 1,
            })

    return {
        "executive_summary": executive_summary,
        "sections": sections,
        "appendix_sections": appendix_sections,
    }


# ---------------------------------------------------------------------------
# Slug helper (filesystem-safe filenames)
# ---------------------------------------------------------------------------


def _slugify(text: str) -> str:
    """Create a filesystem-safe slug from text."""
    import re
    slug = re.sub(r'[^\w\s-]', '', text.lower())
    slug = re.sub(r'[-\s]+', '_', slug)
    return slug[:100]


__all__ = [
    "_should_run_synthesis",
    "_legacy_split_markdown",
    "_create_xlsx",
    "_create_csv",
    "_create_json",
    "_restructure_content",
    "_slugify",
]
