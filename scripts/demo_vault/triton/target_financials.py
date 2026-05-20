"""Polaris FY2025 Audited Financials — XLSX with IS, BS, CF + footnotes."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..facts import Auditor, ProjectTriton


_TITLE = Font(name="Calibri", size=14, bold=True, color="1F4E78")
_HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
_HDR_FILL = PatternFill("solid", fgColor="1F4E78")
_LABEL = Font(name="Calibri", size=11, bold=True)
_BODY = Font(name="Calibri", size=11)
_TOTAL = Font(name="Calibri", size=11, bold=True)
_TOTAL_FILL = PatternFill("solid", fgColor="DDEBF7")
_TOP_BORDER = Border(top=Side(border_style="thin", color="000000"))
_BOTTOM_DBL = Border(bottom=Side(border_style="double", color="000000"))
_CURRENCY_THOUSANDS = '_($* #,##0_);_($* (#,##0);_($* "—"_);_(@_)'
_CURRENCY = '_($* #,##0_);_($* (#,##0);_($* "—"_);_(@_)'


def _title_block(ws, sheet_title: str):
    ws.merge_cells("A1:E1")
    c = ws.cell(row=1, column=1, value=ProjectTriton.target_legal_name.upper())
    c.font = _TITLE
    c.alignment = Alignment(horizontal="center")
    ws.merge_cells("A2:E2")
    c2 = ws.cell(row=2, column=1, value=sheet_title)
    c2.font = Font(name="Calibri", size=12, bold=True)
    c2.alignment = Alignment(horizontal="center")
    ws.merge_cells("A3:E3")
    c3 = ws.cell(row=3, column=1, value="(in thousands of U.S. dollars, except per-share data)")
    c3.font = Font(name="Calibri", size=10, italic=True)
    c3.alignment = Alignment(horizontal="center")


def generate(output_path: Path) -> None:
    wb = Workbook()

    # --- Income Statement -------------------------------------------------
    ws = wb.active
    ws.title = "Income Statement"
    _title_block(ws, "CONSOLIDATED STATEMENTS OF OPERATIONS — Years Ended December 31")

    headers = ["", "FY 2025", "FY 2024", "FY 2023", "FY 2022"]
    for col, text in enumerate(headers, start=1):
        c = ws.cell(row=5, column=col, value=text)
        c.font = _LABEL
        c.alignment = Alignment(horizontal="center" if col > 1 else "left")
        c.fill = PatternFill("solid", fgColor="F2F2F2")

    rows = [
        ("Net revenue", 283_400, 264_700, 251_300, 238_900),
        ("Cost of revenue", -169_800, -160_100, -154_300, -147_600),
        ("Gross profit", None, None, None, None),  # formula
        ("", None, None, None, None),
        ("Selling, general & administrative", -41_600, -39_200, -37_400, -36_100),
        ("Research & development", -8_300, -7_800, -7_400, -7_000),
        ("Depreciation & amortization", -11_700, -11_400, -11_100, -10_800),
        ("Operating income", None, None, None, None),
        ("", None, None, None, None),
        ("Interest expense, net", -3_800, -4_100, -3_900, -3_600),
        ("Other income/(expense), net", 240, -180, 320, 410),
        ("Income before taxes", None, None, None, None),
        ("Provision for income taxes", -10_700, -9_400, -8_700, -8_100),
        ("Net income", None, None, None, None),
    ]

    for i, (label, *vals) in enumerate(rows, start=6):
        ws.cell(row=i, column=1, value=label).font = _LABEL if "income" in label.lower() or "profit" in label.lower() else _BODY
        if "Gross profit" in label or "Operating income" in label or "Income before taxes" in label or "Net income" in label:
            # Formulas
            for col_idx in range(2, 6):
                col = get_column_letter(col_idx)
                if "Gross profit" in label:
                    f = f"=SUM({col}6:{col}7)"
                elif "Operating income" in label:
                    f = f"={col}8+SUM({col}10:{col}12)"
                elif "Income before taxes" in label:
                    f = f"={col}13+SUM({col}15:{col}16)"
                elif "Net income" in label:
                    f = f"={col}17+{col}18"
                c = ws.cell(row=i, column=col_idx, value=f)
                c.number_format = _CURRENCY_THOUSANDS
                c.font = _TOTAL
                c.fill = _TOTAL_FILL
                if "Net income" in label:
                    c.border = _BOTTOM_DBL
                if "Gross profit" in label or "Operating income" in label or "Income before taxes" in label:
                    c.border = _TOP_BORDER
            continue

        for col_idx, v in enumerate(vals, start=2):
            if v is None:
                continue
            c = ws.cell(row=i, column=col_idx, value=v * 1000)
            c.font = _BODY
            c.number_format = _CURRENCY_THOUSANDS

    # Adjusted EBITDA reconciliation
    ws.cell(row=22, column=1, value="").font = _BODY
    ws.cell(row=23, column=1, value="Reconciliation of Net Income to Adjusted EBITDA").font = _LABEL
    rec_rows = [
        ("Net income (above)", "=B19", "=C19", "=D19", "=E19"),
        ("Plus: Depreciation & amortization", 11_700, 11_400, 11_100, 10_800),
        ("Plus: Interest expense, net", 3_800, 4_100, 3_900, 3_600),
        ("Plus: Provision for income taxes", 10_700, 9_400, 8_700, 8_100),
        ("EBITDA", None, None, None, None),
        ("Plus: Stock-based compensation expense", 1_800, 1_650, 1_500, 1_400),
        ("Plus: Restructuring charges (one-time, '23 plant consolidation)", 0, 0, 4_200, 0),
        ("Plus: Litigation settlement (Vega — partial reserve)", 350, 0, 0, 0),
        ("Adjusted EBITDA", None, None, None, None),
        ("", None, None, None, None),
        ("Adjusted EBITDA Margin (% of revenue)", None, None, None, None),
    ]
    for offset, (label, *vals) in enumerate(rec_rows, start=24):
        ws.cell(row=offset, column=1, value=label).font = _LABEL if "EBITDA" in label or "Margin" in label else _BODY
        if "EBITDA" == label:
            for col_idx in range(2, 6):
                col = get_column_letter(col_idx)
                f = f"=SUM({col}24:{col}27)"
                c = ws.cell(row=offset, column=col_idx, value=f)
                c.number_format = _CURRENCY_THOUSANDS
                c.font = _TOTAL
                c.fill = _TOTAL_FILL
                c.border = _TOP_BORDER
        elif "Adjusted EBITDA" == label:
            for col_idx in range(2, 6):
                col = get_column_letter(col_idx)
                f = f"={col}28+SUM({col}29:{col}31)"
                c = ws.cell(row=offset, column=col_idx, value=f)
                c.number_format = _CURRENCY_THOUSANDS
                c.font = _TOTAL
                c.fill = _TOTAL_FILL
                c.border = _BOTTOM_DBL
        elif "Margin" in label:
            for col_idx in range(2, 6):
                col = get_column_letter(col_idx)
                f = f"={col}32/{col}6"
                c = ws.cell(row=offset, column=col_idx, value=f)
                c.number_format = "0.0%"
                c.font = _LABEL
        else:
            for col_idx, v in enumerate(vals, start=2):
                if v is None:
                    continue
                if isinstance(v, str):
                    c = ws.cell(row=offset, column=col_idx, value=v)
                else:
                    c = ws.cell(row=offset, column=col_idx, value=v * 1000)
                c.number_format = _CURRENCY_THOUSANDS
                c.font = _BODY

    ws.column_dimensions["A"].width = 56
    for letter in "BCDE":
        ws.column_dimensions[letter].width = 14
    ws.freeze_panes = "B6"

    # --- Balance Sheet -----------------------------------------------------
    ws2 = wb.create_sheet("Balance Sheet")
    _title_block(ws2, "CONSOLIDATED BALANCE SHEETS — As of December 31")

    bs_headers = ["", "FY 2025", "FY 2024", "FY 2023"]
    for col, text in enumerate(bs_headers, start=1):
        c = ws2.cell(row=5, column=col, value=text)
        c.font = _LABEL
        c.fill = PatternFill("solid", fgColor="F2F2F2")
        c.alignment = Alignment(horizontal="center" if col > 1 else "left")

    bs_rows = [
        ("ASSETS", None, None, None),
        ("Current assets", None, None, None),
        ("    Cash and cash equivalents", 28_400, 24_700, 22_100),
        ("    Accounts receivable, net of allowance of $1,650 / $1,420 / $1,280", 44_800, 41_900, 39_400),
        ("    Inventory", 29_900, 28_500, 27_200),
        ("    Prepaid expenses and other current assets", 5_200, 4_900, 4_700),
        ("Total current assets", None, None, None),
        ("Property, plant & equipment, net", 87_400, 84_100, 81_700),
        ("Goodwill", 12_800, 12_800, 12_800),
        ("Intangible assets, net", 4_900, 5_400, 5_900),
        ("Other long-term assets", 2_700, 2_500, 2_400),
        ("Total assets", None, None, None),
        ("", None, None, None),
        ("LIABILITIES AND STOCKHOLDERS' EQUITY", None, None, None),
        ("Current liabilities", None, None, None),
        ("    Accounts payable", 20_400, 19_100, 18_300),
        ("    Accrued operating expenses", 5_100, 4_900, 4_600),
        ("    Accrued payroll & benefits", 3_800, 3_500, 3_300),
        ("    Customer deposits & deferred revenue", 1_000, 1_200, 1_400),
        ("    Current portion of long-term debt", 4_500, 4_500, 4_500),
        ("    Income taxes payable", 1_700, 1_400, 1_200),
        ("Total current liabilities", None, None, None),
        ("Long-term debt, net of current portion", 41_300, 45_800, 50_300),
        ("Deferred Tax liabilities", 6_200, 5_800, 5_400),
        ("Other long-term liabilities", 1_400, 1_300, 1_200),
        ("Total liabilities", None, None, None),
        ("", None, None, None),
        ("Stockholders' equity", None, None, None),
        ("    Common stock ($0.01 par; 4,815,000 issued)", 48, 48, 48),
        ("    Additional paid-in capital", 28_500, 28_500, 28_500),
        ("    Retained earnings", 105_452, 84_852, 67_852),
        ("Total stockholders' equity", None, None, None),
        ("Total liabilities and stockholders' equity", None, None, None),
    ]
    for i, (label, *vals) in enumerate(bs_rows, start=6):
        ws2.cell(row=i, column=1, value=label).font = _LABEL if (label.startswith(("ASSETS", "LIABILITIES")) or label.startswith("Total")) else _BODY
        if label.startswith("Total current assets"):
            for col_idx in range(2, 5):
                col = get_column_letter(col_idx)
                f = f"=SUM({col}8:{col}11)"
                c = ws2.cell(row=i, column=col_idx, value=f)
                c.number_format = _CURRENCY_THOUSANDS
                c.font = _TOTAL
                c.fill = _TOTAL_FILL
                c.border = _TOP_BORDER
        elif label.startswith("Total assets"):
            for col_idx in range(2, 5):
                col = get_column_letter(col_idx)
                f = f"={col}12+SUM({col}13:{col}16)"
                c = ws2.cell(row=i, column=col_idx, value=f)
                c.number_format = _CURRENCY_THOUSANDS
                c.font = _TOTAL
                c.fill = _TOTAL_FILL
                c.border = _BOTTOM_DBL
        elif label.startswith("Total current liabilities"):
            for col_idx in range(2, 5):
                col = get_column_letter(col_idx)
                f = f"=SUM({col}21:{col}26)"
                c = ws2.cell(row=i, column=col_idx, value=f)
                c.number_format = _CURRENCY_THOUSANDS
                c.font = _TOTAL
                c.fill = _TOTAL_FILL
                c.border = _TOP_BORDER
        elif label.startswith("Total liabilities") and "stockholders" not in label:
            for col_idx in range(2, 5):
                col = get_column_letter(col_idx)
                f = f"={col}27+SUM({col}28:{col}30)"
                c = ws2.cell(row=i, column=col_idx, value=f)
                c.number_format = _CURRENCY_THOUSANDS
                c.font = _TOTAL
                c.fill = _TOTAL_FILL
        elif label.startswith("Total stockholders"):
            for col_idx in range(2, 5):
                col = get_column_letter(col_idx)
                f = f"=SUM({col}34:{col}36)"
                c = ws2.cell(row=i, column=col_idx, value=f)
                c.number_format = _CURRENCY_THOUSANDS
                c.font = _TOTAL
                c.fill = _TOTAL_FILL
                c.border = _TOP_BORDER
        elif label.startswith("Total liabilities and"):
            for col_idx in range(2, 5):
                col = get_column_letter(col_idx)
                f = f"={col}31+{col}37"
                c = ws2.cell(row=i, column=col_idx, value=f)
                c.number_format = _CURRENCY_THOUSANDS
                c.font = _TOTAL
                c.fill = _TOTAL_FILL
                c.border = _BOTTOM_DBL
        else:
            for col_idx, v in enumerate(vals, start=2):
                if v is None:
                    continue
                c = ws2.cell(row=i, column=col_idx, value=v * 1000)
                c.number_format = _CURRENCY_THOUSANDS
                c.font = _BODY

    ws2.column_dimensions["A"].width = 60
    for letter in "BCD":
        ws2.column_dimensions[letter].width = 14
    ws2.freeze_panes = "B6"

    # --- Cash Flow Statement (summary) ------------------------------------
    ws3 = wb.create_sheet("Cash Flow")
    _title_block(ws3, "CONSOLIDATED STATEMENTS OF CASH FLOWS — Years Ended December 31")

    cf_headers = ["", "FY 2025", "FY 2024", "FY 2023"]
    for col, text in enumerate(cf_headers, start=1):
        c = ws3.cell(row=5, column=col, value=text)
        c.font = _LABEL
        c.fill = PatternFill("solid", fgColor="F2F2F2")
        c.alignment = Alignment(horizontal="center" if col > 1 else "left")

    cf_rows = [
        ("OPERATING ACTIVITIES", None, None, None),
        ("Net income", 28_640, 26_120, 22_840),
        ("Depreciation & amortization", 11_700, 11_400, 11_100),
        ("Stock-based compensation", 1_800, 1_650, 1_500),
        ("Deferred income taxes", 400, 400, 350),
        ("Changes in operating assets and liabilities:", None, None, None),
        ("    Accounts receivable", -2_900, -2_500, -2_100),
        ("    Inventory", -1_400, -1_300, -1_100),
        ("    Prepaid expenses", -300, -200, -150),
        ("    Accounts payable", 1_300, 800, 700),
        ("    Accrued expenses", 600, 500, 400),
        ("Net cash provided by operating activities", None, None, None),
        ("", None, None, None),
        ("INVESTING ACTIVITIES", None, None, None),
        ("Purchases of property, plant & equipment", -15_000, -13_800, -12_400),
        ("Other, net", -200, -100, 0),
        ("Net cash used in investing activities", None, None, None),
        ("", None, None, None),
        ("FINANCING ACTIVITIES", None, None, None),
        ("Repayments of long-term debt", -4_500, -4_500, -4_500),
        ("Other, net", -340, -270, -190),
        ("Net cash used in financing activities", None, None, None),
        ("", None, None, None),
        ("Net change in cash and cash equivalents", None, None, None),
        ("Cash and cash equivalents, beginning of year", 24_700, 22_100, 20_490),
        ("Cash and cash equivalents, end of year", None, None, None),
    ]
    for i, (label, *vals) in enumerate(cf_rows, start=6):
        ws3.cell(row=i, column=1, value=label).font = _LABEL if label.startswith(("OPERATING", "INVESTING", "FINANCING", "Net cash", "Net change", "Cash and cash equivalents, end")) else _BODY
        if label == "Net cash provided by operating activities":
            for col_idx in range(2, 5):
                col = get_column_letter(col_idx)
                f = f"=SUM({col}7:{col}10)+SUM({col}12:{col}16)"
                c = ws3.cell(row=i, column=col_idx, value=f)
                c.number_format = _CURRENCY_THOUSANDS
                c.font = _TOTAL
                c.border = _TOP_BORDER
        elif label == "Net cash used in investing activities":
            for col_idx in range(2, 5):
                col = get_column_letter(col_idx)
                f = f"=SUM({col}20:{col}21)"
                c = ws3.cell(row=i, column=col_idx, value=f)
                c.number_format = _CURRENCY_THOUSANDS
                c.font = _TOTAL
                c.border = _TOP_BORDER
        elif label == "Net cash used in financing activities":
            for col_idx in range(2, 5):
                col = get_column_letter(col_idx)
                f = f"=SUM({col}25:{col}26)"
                c = ws3.cell(row=i, column=col_idx, value=f)
                c.number_format = _CURRENCY_THOUSANDS
                c.font = _TOTAL
                c.border = _TOP_BORDER
        elif label == "Net change in cash and cash equivalents":
            for col_idx in range(2, 5):
                col = get_column_letter(col_idx)
                f = f"={col}17+{col}22+{col}27"
                c = ws3.cell(row=i, column=col_idx, value=f)
                c.number_format = _CURRENCY_THOUSANDS
                c.font = _TOTAL
        elif label == "Cash and cash equivalents, end of year":
            for col_idx in range(2, 5):
                col = get_column_letter(col_idx)
                f = f"={col}29+{col}30"
                c = ws3.cell(row=i, column=col_idx, value=f)
                c.number_format = _CURRENCY_THOUSANDS
                c.font = _TOTAL
                c.fill = _TOTAL_FILL
                c.border = _BOTTOM_DBL
        else:
            for col_idx, v in enumerate(vals, start=2):
                if v is None:
                    continue
                c = ws3.cell(row=i, column=col_idx, value=v * 1000)
                c.number_format = _CURRENCY_THOUSANDS
                c.font = _BODY

    ws3.column_dimensions["A"].width = 56
    for letter in "BCD":
        ws3.column_dimensions[letter].width = 14
    ws3.freeze_panes = "B6"

    # --- Notes -------------------------------------------------------------
    ws4 = wb.create_sheet("Footnotes")
    ws4.merge_cells("A1:F1")
    ws4.cell(row=1, column=1, value=f"{ProjectTriton.target_legal_name.upper()}").font = _TITLE
    ws4.cell(row=1, column=1).alignment = Alignment(horizontal="center")
    ws4.merge_cells("A2:F2")
    ws4.cell(row=2, column=1, value="NOTES TO CONSOLIDATED FINANCIAL STATEMENTS — December 31, 2025").font = Font(name="Calibri", size=12, bold=True)
    ws4.cell(row=2, column=1).alignment = Alignment(horizontal="center")

    notes = [
        ("Note 1 — Description of Business", f"{ProjectTriton.target_legal_name} (the \"Company\") is a Texas corporation engaged in the manufacture and distribution of specialty industrial coatings and adhesives, with manufacturing operations in Houston, Texas and Monterrey, Mexico, and distribution centers in Edison, New Jersey; Riverside, California; and Atlanta, Georgia."),
        ("Note 2 — Summary of Significant Accounting Policies", "The Company's consolidated financial statements have been prepared in accordance with U.S. GAAP. Principal accounting policies include: revenue recognition under ASC 606 (recognized at point-of-shipment for product sales, generally FOB shipping point); inventory carried at the lower of cost (FIFO method) or net realizable value; property, plant and equipment depreciated on a straight-line basis over estimated useful lives of 30 years (buildings), 7-15 years (machinery), and 3-5 years (vehicles, IT equipment); intangibles amortized over weighted-average useful lives of 8 years; income taxes accounted for under the asset-and-liability method per ASC 740."),
        ("Note 3 — Accounts Receivable", "Accounts receivable consist primarily of amounts due from industrial-end-user customers, net of an allowance for doubtful accounts. The allowance is determined based on historical collection experience, current economic conditions, and specific customer creditworthiness review for accounts greater than $250,000. As of December 31, 2025, the allowance was $1,650,000 (December 31, 2024: $1,420,000)."),
        ("Note 4 — Inventory", "Inventory consists of raw materials ($11.4M FY2025), work-in-process ($5.2M), and finished goods ($13.3M). Inventory is stated at the lower of cost (first-in, first-out method) or net realizable value, net of obsolescence reserves of $1,840,000 at December 31, 2025."),
        ("Note 5 — Long-term Debt", "Long-term debt consists of senior secured term loans under the Senior Secured Credit Agreement dated March 15, 2024 with Wells Fargo Bank, N.A. as administrative agent. Original principal of $63,500,000, amortizing in equal quarterly installments of $1,125,000, with a final maturity of March 15, 2029. Interest rate: SOFR + 250 basis points. Secured by substantially all assets of the Company. Required principal repayments: $4,500,000 in each of 2026 and 2027; $36,800,000 in 2028 (including a $32,300,000 balloon at maturity)."),
        ("Note 6 — Income Taxes", "The Company's effective tax rate for FY 2025 was 27.2% (FY 2024: 26.5%; FY 2023: 27.6%). Deferred tax liabilities of $6,200,000 at December 31, 2025 relate primarily to differences between book and tax depreciation of property, plant and equipment, partially offset by deferred tax assets relating to inventory reserves and accrued bonuses."),
        ("Note 7 — Commitments and Contingencies", "The Company is party to certain claims and proceedings arising in the ordinary course of business. Management believes none of these matters, either individually or in aggregate, would have a material adverse effect on the Company's financial position, results of operations, or cash flows. Refer to the Disclosure Schedules to the Stock Purchase Agreement for additional detail regarding identified contingencies."),
        ("Note 8 — Subsequent Events", f"On {ProjectTriton.effective_loi_date.strftime('%B %-d, %Y')}, the Company received a non-binding letter of intent from {ProjectTriton.target_legal_name.split(',')[0]} regarding a proposed acquisition of all outstanding capital stock. On April 14, 2026, the Company's largest customer, Northgate Building Products, LLC (FY 2025 revenue: $24.1M), filed for protection under Chapter 11 of the U.S. Bankruptcy Code. The Company has reserved $1,400,000 against pre-petition accounts receivable from Northgate."),
        ("Independent Auditor", f"{Auditor.legal_name} ({Auditor.address}) audited the Company's consolidated financial statements for the years ended December 31, 2025, 2024, and 2023, and issued unqualified (clean) opinions. Engagement Partner: {Auditor.engagement_partner}."),
    ]
    for i, (h, b) in enumerate(notes):
        row = 4 + i * 3
        ws4.cell(row=row, column=1, value=h).font = _LABEL
        ws4.merge_cells(start_row=row, start_column=1, end_row=row, end_column=6)
        ws4.cell(row=row + 1, column=1, value=b).font = _BODY
        ws4.cell(row=row + 1, column=1).alignment = Alignment(wrap_text=True, vertical="top")
        ws4.merge_cells(start_row=row + 1, start_column=1, end_row=row + 1, end_column=6)
        ws4.row_dimensions[row + 1].height = 60
    ws4.column_dimensions["A"].width = 14
    for letter in "BCDEF":
        ws4.column_dimensions[letter].width = 16

    wb.save(str(output_path))
