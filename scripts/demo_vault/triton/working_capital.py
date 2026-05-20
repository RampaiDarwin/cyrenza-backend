"""Working Capital Methodology — XLSX with sample calculation + collar."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..facts import ProjectTriton


_HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
_HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
_LABEL_FONT = Font(name="Calibri", size=11, bold=True)
_BODY_FONT = Font(name="Calibri", size=11)
_TOTAL_FONT = Font(name="Calibri", size=11, bold=True)
_TOTAL_FILL = PatternFill("solid", fgColor="DDEBF7")
_CURRENCY = "_($* #,##0_);_($* (#,##0);_($* \"-\"_);_(@_)"
_PERCENT = "0.0%"

_THIN = Side(border_style="thin", color="808080")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _sheet_title(ws, text: str, span_cols: int = 6):
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=span_cols)
    cell = ws.cell(row=1, column=1, value=text)
    cell.font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    cell.alignment = Alignment(horizontal="center")


def _section_header(ws, row: int, text: str, span_cols: int = 6):
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=span_cols)
    cell = ws.cell(row=row, column=1, value=text)
    cell.font = _HEADER_FONT
    cell.fill = _HEADER_FILL
    cell.alignment = Alignment(horizontal="left", indent=1)


def _table_header(ws, row: int, headers: list[str]):
    for col, text in enumerate(headers, start=1):
        cell = ws.cell(row=row, column=col, value=text)
        cell.font = _LABEL_FONT
        cell.fill = PatternFill("solid", fgColor="F2F2F2")
        cell.alignment = Alignment(horizontal="center")
        cell.border = _BORDER


def generate(output_path: Path) -> None:
    wb = Workbook()

    # ---- Sheet 1: Methodology --------------------------------------------
    ws = wb.active
    ws.title = "Methodology"
    _sheet_title(ws, "Working Capital Methodology — Project Triton")
    ws["A2"] = f"Prepared for the Stock Purchase Agreement dated {ProjectTriton.target_signing_date.strftime('%B %-d, %Y')}"
    ws["A2"].font = Font(name="Calibri", size=10, italic=True)

    _section_header(ws, 4, "1. Definition of Working Capital")
    notes = [
        "Working Capital is calculated as: Current Assets minus Current Liabilities, in each case as defined below.",
        "All amounts are determined in accordance with U.S. GAAP, applied on a basis consistent with the Company's audited financial statements.",
        "Calculations are denominated in U.S. dollars; Mexican-peso balances of the Monterrey subsidiary are translated at the closing-date spot rate as published by Banco de México.",
    ]
    for i, n in enumerate(notes, start=5):
        ws.cell(row=i, column=1, value=f"• {n}").font = _BODY_FONT
        ws.merge_cells(start_row=i, start_column=1, end_row=i, end_column=6)

    _section_header(ws, 9, "2. Components — Inclusions and Exclusions")
    headers = ["Component", "Included in WC?", "Notes"]
    _table_header(ws, 10, headers)
    rows = [
        ("Trade accounts receivable, net of allowance for doubtful accounts", "Yes", "Net of bad-debt reserve consistent with historical methodology"),
        ("Inventory (raw materials, work-in-process, finished goods)", "Yes", "Net of obsolescence reserves; LIFO/FIFO method as historically applied"),
        ("Prepaid expenses (rent, insurance, software licenses)", "Yes", "Excluding prepaid Tax assets"),
        ("Other current assets", "Yes", "Reviewed by Buyer prior to Closing"),
        ("Cash and cash equivalents", "No", "Excluded — handled separately as part of Indebtedness/Cash adjustment"),
        ("Marketable securities", "No", "Excluded — treated as Cash"),
        ("Deferred Tax assets — current portion", "No", "Excluded per Section 1.01 of the Agreement"),
        ("Trade accounts payable", "Yes (negative)", "Subtracted from current assets"),
        ("Accrued operating expenses (utilities, professional fees)", "Yes (negative)", "Subtracted"),
        ("Accrued payroll, bonuses, vacation, benefits", "Yes (negative)", "Includes pro-rata accrued bonuses through closing"),
        ("Customer deposits and deferred revenue", "Yes (negative)", "Subtracted"),
        ("Current portion of long-term Indebtedness", "No", "Excluded — treated as Indebtedness"),
        ("Accrued interest on Indebtedness", "No", "Excluded — treated as Indebtedness"),
        ("Income Taxes payable", "No", "Excluded per Section 1.01"),
        ("Deferred Tax liabilities — current portion", "No", "Excluded per Section 1.01"),
        ("Transaction expenses (legal, financial advisory)", "No", "Treated as a separate downward purchase-price adjustment"),
    ]
    for i, (comp, incl, note) in enumerate(rows, start=11):
        ws.cell(row=i, column=1, value=comp).font = _BODY_FONT
        ws.cell(row=i, column=2, value=incl).font = _BODY_FONT
        ws.cell(row=i, column=2).alignment = Alignment(horizontal="center")
        ws.cell(row=i, column=3, value=note).font = Font(name="Calibri", size=10, italic=True, color="595959")
        ws.merge_cells(start_row=i, start_column=3, end_row=i, end_column=6)

    _section_header(ws, 28, "3. Working Capital Target")
    ws.cell(row=29, column=1, value="Target = trailing 12-month average of monthly Working Capital balances, calculated using the same methodology specified above.").font = _BODY_FONT
    ws.merge_cells(start_row=29, start_column=1, end_row=29, end_column=6)
    ws.cell(row=30, column=1, value=f"Working Capital Target:").font = _LABEL_FONT
    ws.cell(row=30, column=2, value=ProjectTriton.working_capital_target).number_format = _CURRENCY
    ws.cell(row=30, column=2).font = _LABEL_FONT
    ws.cell(row=31, column=1, value=f"Collar (± symmetric):").font = _LABEL_FONT
    ws.cell(row=31, column=2, value=ProjectTriton.working_capital_collar).number_format = _CURRENCY
    ws.cell(row=31, column=2).font = _LABEL_FONT
    ws.cell(row=32, column=1, value=f"Target — Lower Bound:").font = _BODY_FONT
    ws.cell(row=32, column=2, value=ProjectTriton.working_capital_target - ProjectTriton.working_capital_collar).number_format = _CURRENCY
    ws.cell(row=33, column=1, value=f"Target — Upper Bound:").font = _BODY_FONT
    ws.cell(row=33, column=2, value=ProjectTriton.working_capital_target + ProjectTriton.working_capital_collar).number_format = _CURRENCY

    # Set column widths
    ws.column_dimensions["A"].width = 60
    ws.column_dimensions["B"].width = 18
    for col in "CDEF":
        ws.column_dimensions[col].width = 16
    ws.freeze_panes = "A4"

    # ---- Sheet 2: 12-month rollup ----------------------------------------
    ws2 = wb.create_sheet("TTM Buildup")
    _sheet_title(ws2, "Trailing 12-Month Working Capital Buildup", span_cols=14)
    ws2["A2"] = "Monthly Working Capital balances for 12 months ended December 31, 2025 ($ thousands)"
    ws2["A2"].font = Font(name="Calibri", size=10, italic=True)

    months = [
        "Jan-25", "Feb-25", "Mar-25", "Apr-25", "May-25", "Jun-25",
        "Jul-25", "Aug-25", "Sep-25", "Oct-25", "Nov-25", "Dec-25", "TTM Avg",
    ]
    _table_header(ws2, 4, ["Component"] + months)
    # Realistic monthly buildup — components in $ thousands
    buildup = [
        ("Accounts Receivable", [42_300, 41_800, 43_900, 44_500, 45_100, 46_200, 47_800, 48_100, 47_400, 46_900, 45_700, 44_800]),
        ("Inventory", [29_400, 30_200, 31_100, 32_400, 33_800, 34_200, 33_500, 32_900, 32_100, 31_400, 30_700, 29_900]),
        ("Prepaid Expenses", [3_800, 3_950, 4_100, 4_250, 4_300, 4_150, 4_050, 3_950, 3_900, 3_850, 3_900, 4_000]),
        ("Other Current Assets", [1_200, 1_180, 1_150, 1_220, 1_240, 1_270, 1_290, 1_280, 1_260, 1_240, 1_220, 1_200]),
    ]
    asset_rows = []
    for i, (label, vals) in enumerate(buildup, start=5):
        ws2.cell(row=i, column=1, value=label).font = _BODY_FONT
        for j, v in enumerate(vals, start=2):
            ws2.cell(row=i, column=j, value=v * 1000).number_format = _CURRENCY
            ws2.cell(row=i, column=j).font = _BODY_FONT
        avg_col = len(vals) + 2
        avg_letter = get_column_letter(avg_col)
        first_col_letter = get_column_letter(2)
        last_col_letter = get_column_letter(len(vals) + 1)
        ws2.cell(row=i, column=avg_col, value=f"=AVERAGE({first_col_letter}{i}:{last_col_letter}{i})").number_format = _CURRENCY
        ws2.cell(row=i, column=avg_col).font = _LABEL_FONT
        asset_rows.append(i)

    # Subtotal current assets
    sub_row = max(asset_rows) + 1
    ws2.cell(row=sub_row, column=1, value="Total Current Assets").font = _TOTAL_FONT
    for col_idx in range(2, len(months) + 2):
        col_letter = get_column_letter(col_idx)
        f = f"=SUM({col_letter}{asset_rows[0]}:{col_letter}{asset_rows[-1]})"
        c = ws2.cell(row=sub_row, column=col_idx, value=f)
        c.number_format = _CURRENCY
        c.font = _TOTAL_FONT
        c.fill = _TOTAL_FILL

    # Liabilities
    liabilities = [
        ("Accounts Payable", [-18_400, -19_100, -20_300, -21_400, -22_100, -22_800, -23_500, -23_200, -22_700, -22_100, -21_300, -20_400]),
        ("Accrued Operating Expenses", [-4_800, -4_900, -5_100, -5_300, -5_400, -5_400, -5_500, -5_500, -5_400, -5_300, -5_200, -5_100]),
        ("Accrued Payroll & Benefits", [-3_200, -3_400, -3_600, -3_500, -3_300, -3_200, -3_100, -3_400, -3_500, -3_400, -3_300, -3_800]),
        ("Customer Deposits & Deferred Revenue", [-1_400, -1_350, -1_300, -1_250, -1_200, -1_180, -1_150, -1_120, -1_100, -1_080, -1_050, -1_000]),
    ]
    liab_start = sub_row + 2
    liab_rows = []
    for i, (label, vals) in enumerate(liabilities, start=liab_start):
        ws2.cell(row=i, column=1, value=label).font = _BODY_FONT
        for j, v in enumerate(vals, start=2):
            ws2.cell(row=i, column=j, value=v * 1000).number_format = _CURRENCY
        avg_col = len(vals) + 2
        first_col_letter = get_column_letter(2)
        last_col_letter = get_column_letter(len(vals) + 1)
        ws2.cell(row=i, column=avg_col, value=f"=AVERAGE({first_col_letter}{i}:{last_col_letter}{i})").number_format = _CURRENCY
        ws2.cell(row=i, column=avg_col).font = _LABEL_FONT
        liab_rows.append(i)

    sub_liab_row = max(liab_rows) + 1
    ws2.cell(row=sub_liab_row, column=1, value="Total Current Liabilities").font = _TOTAL_FONT
    for col_idx in range(2, len(months) + 2):
        col_letter = get_column_letter(col_idx)
        f = f"=SUM({col_letter}{liab_rows[0]}:{col_letter}{liab_rows[-1]})"
        c = ws2.cell(row=sub_liab_row, column=col_idx, value=f)
        c.number_format = _CURRENCY
        c.font = _TOTAL_FONT
        c.fill = _TOTAL_FILL

    # Net working capital row
    nwc_row = sub_liab_row + 2
    ws2.cell(row=nwc_row, column=1, value="Working Capital").font = _TOTAL_FONT
    for col_idx in range(2, len(months) + 2):
        col_letter = get_column_letter(col_idx)
        f = f"={col_letter}{sub_row}+{col_letter}{sub_liab_row}"
        c = ws2.cell(row=nwc_row, column=col_idx, value=f)
        c.number_format = _CURRENCY
        c.font = _TOTAL_FONT
        c.fill = PatternFill("solid", fgColor="C5E0B4")

    ws2.column_dimensions["A"].width = 38
    for j in range(2, len(months) + 2):
        ws2.column_dimensions[get_column_letter(j)].width = 12
    ws2.freeze_panes = "B5"

    # ---- Sheet 3: Closing-Date Estimate Template -------------------------
    ws3 = wb.create_sheet("Closing Estimate")
    _sheet_title(ws3, "Estimated Closing Working Capital — Template")
    ws3["A2"] = "To be completed and delivered no later than 5 Business Days prior to Closing per Section 2.05(a)."
    ws3["A2"].font = Font(name="Calibri", size=10, italic=True)

    ws3.cell(row=4, column=1, value="As of (date):").font = _LABEL_FONT
    ws3.cell(row=4, column=2, value="[Closing Date - 1]").font = _BODY_FONT
    ws3.cell(row=5, column=1, value="Component").font = _LABEL_FONT
    ws3.cell(row=5, column=2, value="Amount").font = _LABEL_FONT
    ws3.cell(row=5, column=3, value="Notes").font = _LABEL_FONT
    for col in (1, 2, 3):
        ws3.cell(row=5, column=col).fill = PatternFill("solid", fgColor="F2F2F2")
        ws3.cell(row=5, column=col).border = _BORDER

    template_rows = [
        ("Accounts Receivable, net", "[ ]", "Net of allowance for doubtful accounts; aging schedule attached"),
        ("Inventory", "[ ]", "Net of obsolescence reserves; physical count required within 5 days of Closing"),
        ("Prepaid Expenses", "[ ]", "Excluding prepaid Tax assets"),
        ("Other Current Assets", "[ ]", "Specify components in Notes"),
        ("Total Current Assets", "[ ]", ""),
        ("Accounts Payable", "[ ]", "Trade payables only; intercompany excluded"),
        ("Accrued Operating Expenses", "[ ]", ""),
        ("Accrued Payroll & Benefits", "[ ]", "Including pro-rata accrued bonuses through Closing"),
        ("Customer Deposits & Deferred Revenue", "[ ]", ""),
        ("Total Current Liabilities", "[ ]", ""),
        ("Estimated Closing Working Capital", "[ ]", "Auto-calculated: assets minus liabilities"),
    ]
    for i, (label, amount, note) in enumerate(template_rows, start=6):
        ws3.cell(row=i, column=1, value=label)
        ws3.cell(row=i, column=2, value=amount)
        ws3.cell(row=i, column=3, value=note).font = Font(name="Calibri", size=10, italic=True, color="595959")

    ws3.column_dimensions["A"].width = 42
    ws3.column_dimensions["B"].width = 18
    ws3.column_dimensions["C"].width = 60

    wb.save(str(output_path))
