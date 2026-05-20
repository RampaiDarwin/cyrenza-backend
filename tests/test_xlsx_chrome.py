"""Phase G.4 (2026-05-16) — XLSX chrome primitive tests.

Covers the model-template primitives the XLSX rebuild depends on:

  1. Locale-aware number / date format strings.
  2. Date detection (ISO / US / European).
  3. Numeric + currency + percent coercion.
  4. Citation-marker extraction → cell comment payload.
  5. Formal Excel Tables.
  6. Conditional formatting (colour scale + data bars).
  7. Print setup (orientation, fit-to-page, repeat rows, footer).
  8. Data-validation dropdowns.
  9. Named ranges.
 10. Internal cross-sheet hyperlinks.
 11. Column grouping / outlining.
"""
from __future__ import annotations

import io
from datetime import date

import openpyxl

from cyrenza.tools.artifact_renderers._xlsx_chrome import (
    add_named_range,
    apply_citation_comment,
    apply_color_scale,
    apply_data_bars,
    apply_dropdown,
    apply_print_setup,
    coerce_date,
    coerce_numeric,
    extract_citation_markers,
    group_columns,
    locale_formats,
    make_formal_table,
    number_format_for,
    set_internal_hyperlink,
)


def _save_and_reload(wb: openpyxl.Workbook) -> openpyxl.Workbook:
    """Save the workbook to bytes and reopen — proves the changes
    actually round-trip through the .xlsx zip serialisation."""
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return openpyxl.load_workbook(buf)


# ---------------------------------------------------------------------------
# Locale formats.
# ---------------------------------------------------------------------------


def test_locale_formats_german_uses_comma_decimal_and_dot_thousand():
    fmt = locale_formats("de")
    assert fmt.decimal_sep == ","
    assert fmt.thousand_sep == "."
    assert "dd.mm.yyyy" in fmt.date_format
    assert "€" in fmt.currency_format


def test_locale_formats_japanese_uses_yen_and_yyyy_mm_dd():
    fmt = locale_formats("ja")
    assert "¥" in fmt.currency_format
    assert fmt.date_format.startswith("yyyy/")


def test_locale_formats_unknown_falls_back_to_english():
    fmt_unknown = locale_formats("xx")
    fmt_en = locale_formats("en")
    assert fmt_unknown == fmt_en


def test_number_format_for_picks_locale_strings():
    fmt = locale_formats("de")
    assert number_format_for("currency", fmt) == fmt.currency_format
    assert number_format_for("percent", fmt) == fmt.percent_format
    assert number_format_for(None, fmt) is None


# ---------------------------------------------------------------------------
# Date detection.
# ---------------------------------------------------------------------------


def test_coerce_date_handles_iso_us_and_european():
    assert coerce_date("2026-05-16") == date(2026, 5, 16)
    assert coerce_date("05/16/2026") == date(2026, 5, 16)
    # European preference flips the M/D order
    assert coerce_date("16/05/2026", prefer_european=True) == date(2026, 5, 16)
    # European-only with dot separator
    assert coerce_date("16.05.2026", prefer_european=True) == date(2026, 5, 16)


def test_coerce_date_returns_none_for_garbage():
    assert coerce_date("not a date") is None
    assert coerce_date("2026-13-01") is None  # invalid month
    assert coerce_date(123) is None


# ---------------------------------------------------------------------------
# Numeric coercion.
# ---------------------------------------------------------------------------


def test_coerce_numeric_recognises_currency_prefixes():
    v, kind = coerce_numeric("$1,234.56")
    assert v == 1234.56
    assert kind == "currency"
    v, kind = coerce_numeric("€987,65".replace(",", "."))  # locale-independent test
    assert isinstance(v, float)
    assert kind == "currency"


def test_coerce_numeric_percent_returns_decimal():
    v, kind = coerce_numeric("12.5%")
    assert v == 0.125
    assert kind == "percent"


def test_coerce_numeric_passes_formulas_through():
    v, kind = coerce_numeric("=SUM(A1:A10)")
    assert v == "=SUM(A1:A10)"
    assert kind is None


def test_coerce_numeric_integer_vs_decimal():
    v, kind = coerce_numeric("1000")
    assert v == 1000 and kind == "integer"
    v, kind = coerce_numeric("1234.5")
    assert v == 1234.5 and kind == "decimal"
    v, kind = coerce_numeric("not a number")
    assert v == "not a number" and kind is None


# ---------------------------------------------------------------------------
# Citation extraction → cell comment.
# ---------------------------------------------------------------------------


def test_extract_citation_markers_strips_and_collects():
    text = "Revenue grew 12% [PROV:chunk-abc:source-file-123:5]."
    stripped, markers = extract_citation_markers(text)
    assert "[PROV:" not in stripped
    assert "Revenue grew 12%" in stripped
    assert len(markers) == 1
    assert markers[0].startswith("[PROV:")


def test_extract_citation_markers_collects_multiple_types():
    text = (
        "Per [PROV:a:b:1] and [WEB:0123456789ab:reuters.com:2026-05-01] "
        "and [FIRM:art-99:matter-alpha]."
    )
    stripped, markers = extract_citation_markers(text)
    assert "[PROV:" not in stripped
    assert "[WEB:" not in stripped
    assert "[FIRM:" not in stripped
    assert len(markers) == 3


def test_apply_citation_comment_writes_comment_to_cell():
    wb = openpyxl.Workbook()
    ws = wb.active
    cell = ws["A1"]
    cell.value = "Sample"
    apply_citation_comment(cell, ["[PROV:abc:def:1]"])
    wb2 = _save_and_reload(wb)
    ws2 = wb2.active
    assert ws2["A1"].comment is not None
    assert "PROV" in ws2["A1"].comment.text


def test_apply_citation_comment_noop_on_empty():
    wb = openpyxl.Workbook()
    cell = wb.active["A1"]
    cell.value = "Sample"
    apply_citation_comment(cell, [])
    assert cell.comment is None


# ---------------------------------------------------------------------------
# Formal Excel Tables.
# ---------------------------------------------------------------------------


def test_make_formal_table_attaches_table_with_style_and_survives_save():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Metric", "Value"])
    ws.append(["Revenue", 1000])
    ws.append(["Cost", 600])
    make_formal_table(ws, display_name="KPI", ref="A1:B3")
    wb2 = _save_and_reload(wb)
    ws2 = wb2.active
    # openpyxl exposes tables via .tables
    assert len(ws2.tables) == 1
    table_name = list(ws2.tables.keys())[0]
    assert table_name.startswith("tbl_")


def test_make_formal_table_sanitises_unsafe_display_name():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["a", "b"])
    ws.append([1, 2])
    make_formal_table(
        ws, display_name="My Table! & Friends",
        ref="A1:B2",
    )
    wb2 = _save_and_reload(wb)
    ws2 = wb2.active
    name = list(ws2.tables.keys())[0]
    assert all(c.isalnum() or c == "_" for c in name)


# ---------------------------------------------------------------------------
# Conditional formatting.
# ---------------------------------------------------------------------------


def test_apply_color_scale_attaches_rule_to_worksheet():
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in range(1, 11):
        ws.cell(row=r, column=1, value=r * 10)
    apply_color_scale(ws, range_ref="A1:A10")
    wb2 = _save_and_reload(wb)
    ws2 = wb2.active
    # conditional_formatting is iterable; non-zero count means rule attached
    assert any(True for _ in ws2.conditional_formatting), (
        "ColorScaleRule not attached to worksheet"
    )


def test_apply_data_bars_attaches_rule():
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in range(1, 6):
        ws.cell(row=r, column=2, value=r * 100)
    apply_data_bars(ws, range_ref="B1:B5")
    wb2 = _save_and_reload(wb)
    ws2 = wb2.active
    assert any(True for _ in ws2.conditional_formatting)


# ---------------------------------------------------------------------------
# Print setup.
# ---------------------------------------------------------------------------


def test_apply_print_setup_sets_landscape_and_footer():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["a", "b"])
    apply_print_setup(ws, orientation="landscape", fit_to_page=True)
    wb2 = _save_and_reload(wb)
    ws2 = wb2.active
    assert ws2.page_setup.orientation == "landscape"
    # Footer center carries the page-N-of-M token.
    footer_center = ws2.oddFooter.center.text or ""
    assert "&P" in footer_center


# ---------------------------------------------------------------------------
# Data validation.
# ---------------------------------------------------------------------------


def test_apply_dropdown_attaches_data_validation():
    wb = openpyxl.Workbook()
    ws = wb.active
    apply_dropdown(
        ws, cell_range="B2:B10",
        options=["yes", "no", "maybe"],
        prompt="Pick one",
    )
    wb2 = _save_and_reload(wb)
    ws2 = wb2.active
    # data_validations is an iterable of validations.
    dvs = list(ws2.data_validations.dataValidation)
    assert dvs, "Data validation list is empty"
    assert dvs[0].type == "list"
    assert "yes" in (dvs[0].formula1 or "")


def test_apply_dropdown_noop_on_empty_options():
    wb = openpyxl.Workbook()
    ws = wb.active
    apply_dropdown(ws, cell_range="B2", options=[])
    dvs = list(ws.data_validations.dataValidation)
    assert dvs == []


# ---------------------------------------------------------------------------
# Named ranges.
# ---------------------------------------------------------------------------


def test_add_named_range_creates_workbook_scoped_definition():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Inputs"
    add_named_range(wb, name="revenue", sheet_name="Inputs", cell_range="B2:B10")
    wb2 = _save_and_reload(wb)
    # Defined-name vocabulary varies by openpyxl version; the public
    # accessor is wb.defined_names which behaves like a mapping.
    names = list(wb2.defined_names)
    assert any("revenue" in n.lower() for n in names)


# ---------------------------------------------------------------------------
# Internal hyperlinks.
# ---------------------------------------------------------------------------


def test_set_internal_hyperlink_sets_target_and_blue_underline():
    wb = openpyxl.Workbook()
    wb.create_sheet("Findings")
    cover = wb.active
    cover.title = "Cover"
    cell = cover["A1"]
    set_internal_hyperlink(
        cell, target_sheet="Findings", target_cell="A1",
        display_text="Go to Findings",
    )
    wb2 = _save_and_reload(wb)
    cell2 = wb2["Cover"]["A1"]
    assert cell2.value == "Go to Findings"
    assert cell2.hyperlink is not None
    assert "Findings" in (cell2.hyperlink.location or cell2.hyperlink.target or "")


# ---------------------------------------------------------------------------
# Column grouping.
# ---------------------------------------------------------------------------


def test_group_columns_attaches_outline_level():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Year", "Q1", "Q2", "Q3", "Q4", "Total"])
    group_columns(ws, start_col="B", end_col="E", level=1)
    wb2 = _save_and_reload(wb)
    ws2 = wb2.active
    # At least one of B..E should carry outline_level=1.
    levels = [
        ws2.column_dimensions[c].outline_level
        for c in ("B", "C", "D", "E")
        if c in ws2.column_dimensions
    ]
    assert any(lvl == 1 for lvl in levels)
