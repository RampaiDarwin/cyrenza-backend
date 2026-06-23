"""XLSX totals-row formula authoring.

Before this, every XLSX shipped as a static value dump — the founder's
"the agent produced an XLSX but it had no formulas" failure, confirmed by
the deep audit as a code/pipeline gap (no formula authoring existed
anywhere). This verifies the deterministic totals-row engine: financial
tables get a live ``=SUM(...)`` row, and non-additive columns (years,
rates, ratios) and non-financial tables never do. Model-independent — it
works on whatever rows the pipeline already produced.
"""
from __future__ import annotations

import io

import openpyxl

from cyrenza.tools._artifact_helpers import _create_xlsx


def _formulas(table_data: dict) -> list[str]:
    """Render an XLSX and return every cell value that is a formula."""
    raw = _create_xlsx("Test Workbook", table_data, "")
    wb = openpyxl.load_workbook(io.BytesIO(raw))  # keeps formulas as "=..."
    out: list[str] = []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("=SUM("):
                    out.append(cell.value)
    return out


def _active(table_data: dict):
    raw = _create_xlsx("Test Workbook", table_data, "")
    return openpyxl.load_workbook(io.BytesIO(raw)).active


def test_financial_table_gets_live_sum_formulas():
    td = {
        "headers": ["Tenant", "Base Rent", "GLA (sqm)"],
        "rows": [
            ["Acme Corp", "R10000", "100"],
            ["Beta Ltd", "R20000", "150"],
            ["Gamma Inc", "R5000", "50"],
        ],
    }
    formulas = _formulas(td)
    assert formulas, "expected at least one =SUM formula in the totals row"
    # 3 data rows → rows 2-4; base-rent (col B) + GLA (col C) both summed.
    assert any(f == "=SUM(B2:B4)" for f in formulas), formulas
    assert any(f == "=SUM(C2:C4)" for f in formulas), formulas


def test_totals_row_carries_label_and_sits_below_data():
    td = {
        "headers": ["Tenant", "Base Rent"],
        "rows": [["Acme", "100"], ["Beta", "200"]],
    }
    ws = _active(td)
    # header=row1, data=rows2-3, totals=row4
    assert ws.cell(row=4, column=1).value == "Total"
    assert ws.cell(row=4, column=2).value == "=SUM(B2:B3)"


def test_non_additive_columns_are_never_summed():
    # Year + cap-rate columns parse as numbers but summing them is nonsense.
    td = {
        "headers": ["Property", "Year Built", "Cap Rate"],
        "rows": [["A", "2012", "7.5%"], ["B", "2015", "8.0%"]],
    }
    assert _formulas(td) == [], "year/cap-rate columns must not be summed"


def test_non_financial_table_has_no_totals_row():
    td = {
        "headers": ["Domain", "Title"],
        "rows": [["reuters.com", "Article A"], ["ft.com", "Article B"]],
    }
    assert _formulas(td) == [], "text-only tables get no totals row"


def test_totals_row_can_be_suppressed_per_sheet():
    td = {
        "headers": ["Tenant", "Base Rent"],
        "rows": [["Acme", "100"], ["Beta", "200"]],
        "totals_row": False,
    }
    assert _formulas(td) == [], "opts['totals_row']=False must suppress the row"


def test_mixed_numeric_text_column_majority_rules():
    # A column that is mostly numeric still sums; a mostly-text one does not.
    td = {
        "headers": ["Item", "Amount", "Note"],
        "rows": [
            ["a", "100", "ok"],
            ["b", "200", "n/a"],
            ["c", "300", "pending"],
        ],
    }
    formulas = _formulas(td)
    assert any(f == "=SUM(B2:B4)" for f in formulas), formulas
    # the "Note" text column (col C) is not summed
    assert not any("C2:C4" in f for f in formulas), formulas
