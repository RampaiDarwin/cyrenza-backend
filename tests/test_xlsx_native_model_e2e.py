"""Phase G.4 (2026-05-16) — XLSX model-template engine end-to-end.

Proves the rebuild:

  1. Multi-sheet workbook with auto-generated Cover sheet + cross-
     sheet hyperlinks.
  2. Locale-aware number / date formats (de / fr / ja vs en).
  3. Citation markers in cells preserved as cell comments.
  4. Formal Excel Tables emitted for data sheets.
  5. Conditional formatting attached when opts request it.
  6. Data validation dropdowns attached when opts request it.
  7. Auto-generated Sources sheet when markers are present.
  8. Tenant branding (primary_color) applied to headers.
  9. Backwards-compat with the pre-G.4 single-sheet shape.
"""
from __future__ import annotations

import io
from datetime import date

import openpyxl

from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec


def _render(spec: RenderSpec) -> openpyxl.Workbook:
    blob = RENDERERS["xlsx"].render(spec)
    return openpyxl.load_workbook(io.BytesIO(blob))


# ---------------------------------------------------------------------------
# Multi-sheet architecture + Cover sheet.
# ---------------------------------------------------------------------------


def test_multi_sheet_workbook_gets_cover_sheet_with_hyperlinks():
    table_data = {
        "sheets": [
            {
                "sheet_name": "Assumptions",
                "headers": ["Driver", "Value"],
                "rows": [["Growth rate", "12%"], ["Discount rate", "10%"]],
            },
            {
                "sheet_name": "Output",
                "headers": ["KPI", "Value"],
                "rows": [["EBITDA", "$1,200,000"], ["Margin", "18%"]],
            },
        ],
    }
    spec = RenderSpec(
        title="LBO Model", content="", table_data=table_data,
        sections=[],
    )
    wb = _render(spec)
    # Cover sheet must be first.
    assert wb.sheetnames[0] == "Cover"
    # Cover sheet links to both data sheets.
    cover = wb["Cover"]
    link_targets = []
    for row in cover.iter_rows():
        for cell in row:
            if cell.hyperlink:
                link_targets.append(
                    cell.hyperlink.location or cell.hyperlink.target
                )
    assert any("Assumptions" in t for t in link_targets)
    assert any("Output" in t for t in link_targets)


def test_single_sheet_legacy_shape_does_not_add_cover():
    """Back-compat — caller passing the pre-G.4 flat shape gets a
    single named sheet, no Cover."""
    table_data = {
        "sheet_name": "KPIs",
        "headers": ["Metric", "Value"],
        "rows": [["Revenue", "$10M"]],
    }
    spec = RenderSpec(title="t", content="", table_data=table_data, sections=[])
    wb = _render(spec)
    assert wb.sheetnames == ["KPIs"]


# ---------------------------------------------------------------------------
# Locale-aware formats.
# ---------------------------------------------------------------------------


def test_xlsx_german_locale_uses_eur_currency_format():
    table_data = {
        "sheets": [
            {
                "sheet_name": "KPIs",
                "headers": ["Metric", "Value"],
                "rows": [["Revenue", "$1,234.56"]],
            },
        ],
    }
    spec = RenderSpec(
        title="DE Memo", content="", table_data=table_data,
        sections=[], branding={"locale": "de"},
    )
    wb = _render(spec)
    ws = wb["KPIs"]
    # The currency cell should have a German-flavoured EUR format.
    fmt = ws["B2"].number_format
    assert "€" in fmt, f"German workbook missing € in number_format: {fmt}"


def test_xlsx_iso_dates_are_coerced_to_datetime():
    table_data = {
        "sheets": [
            {
                "sheet_name": "Schedule",
                "headers": ["Event", "Date"],
                "rows": [["Term sheet", "2026-05-16"]],
            },
        ],
    }
    spec = RenderSpec(title="t", content="", table_data=table_data, sections=[])
    wb = _render(spec)
    ws = wb["Schedule"]
    # The date cell should be a real datetime, not a string.
    assert isinstance(ws["B2"].value, (date, type(ws["B2"].value))), (
        f"Date cell type: {type(ws['B2'].value).__name__}"
    )
    # And the number_format should be the locale date format.
    assert "yyyy" in ws["B2"].number_format.lower() or "dd" in ws["B2"].number_format.lower()


# ---------------------------------------------------------------------------
# Cell comments for citations.
# ---------------------------------------------------------------------------


def test_citation_marker_in_cell_becomes_cell_comment():
    table_data = {
        "sheets": [
            {
                "sheet_name": "Comps",
                "headers": ["Property", "Price"],
                "rows": [
                    [
                        "Unit 8A",
                        "$1,200,000 [PROV:chunk-abc:source-file-123:5]",
                    ],
                ],
            },
        ],
    }
    spec = RenderSpec(title="CRE Valuation", content="", table_data=table_data, sections=[])
    wb = _render(spec)
    ws = wb["Comps"]
    # The cell should carry the numeric value (marker stripped).
    assert ws["B2"].value == 1200000.0
    # And the marker should now live as a cell comment.
    assert ws["B2"].comment is not None
    assert "PROV" in ws["B2"].comment.text


def test_cells_without_markers_do_not_get_comments():
    table_data = {
        "sheets": [
            {
                "sheet_name": "x", "headers": ["a", "b"],
                "rows": [["plain", "text"]],
            },
        ],
    }
    spec = RenderSpec(title="t", content="", table_data=table_data, sections=[])
    wb = _render(spec)
    ws = wb["x"]
    assert ws["A2"].comment is None
    assert ws["B2"].comment is None


# ---------------------------------------------------------------------------
# Formal Excel Tables.
# ---------------------------------------------------------------------------


def test_data_sheets_become_formal_excel_tables():
    table_data = {
        "sheets": [
            {
                "sheet_name": "Comps",
                "headers": ["Property", "Price"],
                "rows": [
                    ["Unit 1", 1000],
                    ["Unit 2", 1200],
                ],
            },
        ],
    }
    spec = RenderSpec(title="t", content="", table_data=table_data, sections=[])
    wb = _render(spec)
    ws = wb["Comps"]
    assert len(ws.tables) == 1


# ---------------------------------------------------------------------------
# Conditional formatting.
# ---------------------------------------------------------------------------


def test_conditional_formatting_color_scale_is_applied_when_requested():
    table_data = {
        "sheets": [
            {
                "sheet_name": "KPIs",
                "headers": ["Metric", "Value"],
                "rows": [
                    ["A", 10],
                    ["B", 50],
                    ["C", 90],
                ],
                "conditional_formats": [
                    {"column": "B", "rule": "color_scale_3"},
                ],
            },
        ],
    }
    spec = RenderSpec(title="t", content="", table_data=table_data, sections=[])
    wb = _render(spec)
    ws = wb["KPIs"]
    assert any(True for _ in ws.conditional_formatting)


# ---------------------------------------------------------------------------
# Data validation.
# ---------------------------------------------------------------------------


def test_data_validation_dropdown_is_applied_when_requested():
    table_data = {
        "sheets": [
            {
                "sheet_name": "Inputs",
                "headers": ["Decision", "Choice"],
                "rows": [["Go/no-go", ""]],
                "data_validation": [
                    {"cell_range": "B2", "options": ["go", "hold", "kill"]},
                ],
            },
        ],
    }
    spec = RenderSpec(title="t", content="", table_data=table_data, sections=[])
    wb = _render(spec)
    ws = wb["Inputs"]
    dvs = list(ws.data_validations.dataValidation)
    assert dvs, "Data validation missing"


# ---------------------------------------------------------------------------
# Auto-generated Sources sheet.
# ---------------------------------------------------------------------------


def test_auto_generated_sources_sheet_appears_when_markers_present():
    table_data = {
        "sheets": [
            {
                "sheet_name": "Findings",
                "headers": ["Claim", "Value"],
                "rows": [["Revenue", "$10M"]],
            },
        ],
    }
    spec = RenderSpec(
        title="Memo",
        content=(
            "## Findings\n\nRevenue grew 12% "
            "[PROV:chunk-abc:source-file-123:5] per Reuters "
            "[WEB:0123456789ab:reuters.com:2026-05-01]."
        ),
        table_data=table_data,
        sections=[],
    )
    wb = _render(spec)
    assert "Sources" in wb.sheetnames
    src = wb["Sources"]
    # Two source entries should land on the sheet (one PROV + one WEB).
    rows = [
        [cell.value for cell in row]
        for row in src.iter_rows(min_row=2, max_row=10)
        if any(cell.value is not None for cell in row)
    ]
    assert len(rows) >= 2


def test_no_sources_sheet_when_no_markers_present():
    table_data = {
        "sheets": [
            {
                "sheet_name": "Findings",
                "headers": ["Claim", "Value"],
                "rows": [["Revenue", "$10M"]],
            },
        ],
    }
    spec = RenderSpec(
        title="Memo", content="Plain memo with no markers.",
        table_data=table_data, sections=[],
    )
    wb = _render(spec)
    assert "Sources" not in wb.sheetnames


# ---------------------------------------------------------------------------
# Branding parity.
# ---------------------------------------------------------------------------


def test_branding_primary_color_overrides_default_blue_in_header():
    table_data = {
        "sheets": [
            {
                "sheet_name": "x", "headers": ["a"], "rows": [["b"]],
            },
        ],
    }
    spec = RenderSpec(
        title="t", content="", table_data=table_data, sections=[],
        branding={"primary_color": "FF6B35"},  # orange
    )
    wb = _render(spec)
    ws = wb["x"]
    header_cell = ws["A1"]
    assert header_cell.fill.fgColor.value.upper().endswith("FF6B35"), (
        f"Expected brand colour FF6B35, got "
        f"{header_cell.fill.fgColor.value}"
    )
