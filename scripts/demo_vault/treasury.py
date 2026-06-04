"""Matter 11 — Aurora Q4 Treasury & 13-Week Cash Forecast Pack."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import docx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .facts import Aurora, Treasury, date_long, usd
from .styles import (
    add_page_numbers,
    configure_document,
    memo_heading,
    paragraph,
    subtitle,
    title,
)


def gen_cash_forecast(output_path: Path) -> None:
    """13-week direct cash forecast — XLSX with weekly buildup."""
    wb = Workbook()
    ws = wb.active
    ws.title = "13-Week Cash Forecast"

    HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    HDR_FILL = PatternFill("solid", fgColor="1F4E78")
    LBL = Font(name="Calibri", size=11, bold=True)
    BODY = Font(name="Calibri", size=10)
    TOTAL = Font(name="Calibri", size=11, bold=True)
    TOTAL_FILL = PatternFill("solid", fgColor="DDEBF7")
    CURRENCY = '_($* #,##0_);_($* (#,##0);_($* "—"_);_(@_)'

    ws.merge_cells("A1:O1")
    ws.cell(row=1, column=1, value="AURORA HOLDINGS — 13-WEEK DIRECT CASH FORECAST ($ thousands)").font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    ws.cell(row=1, column=1).alignment = Alignment(horizontal="center")
    ws.merge_cells("A2:O2")
    ws.cell(row=2, column=1, value=f"Forecast period: {date_long(Treasury.forecast_start)} through {date_long(Treasury.forecast_end)} — Treasury PMO").font = Font(name="Calibri", size=10, italic=True)

    weeks = [Treasury.forecast_start + timedelta(days=7 * i) for i in range(Treasury.forecast_horizon_weeks)]
    headers = ["Component"] + [f"W{i+1}\n({w.strftime('%-m/%-d')})" for i, w in enumerate(weeks)] + ["13-Wk Total"]
    for col, h in enumerate(headers, start=1):
        cell = ws.cell(row=4, column=col, value=h)
        cell.font = HDR
        cell.fill = HDR_FILL
        cell.alignment = Alignment(horizontal="center", wrap_text=True)

    # Receipts
    ws.cell(row=5, column=1, value="RECEIPTS").font = LBL
    ws.cell(row=5, column=1).fill = PatternFill("solid", fgColor="E2EFDA")

    receipts = [
        ("Customer collections (Polaris)", [38_400, 36_200, 41_500, 39_800, 42_100, 44_500, 43_200, 41_800, 40_500, 38_900, 37_400, 38_200, 41_000]),
        ("Customer collections (Aurora Industrial)", [4_200, 0, 4_400, 0, 4_500, 0, 4_600, 0, 4_700, 0, 4_800, 0, 4_900]),
        ("Customer collections (Other Aurora businesses)", [12_300, 11_800, 12_500, 13_100, 12_900, 13_400, 13_200, 12_800, 13_500, 13_700, 13_400, 13_900, 14_200]),
        ("Other receipts", [800, 500, 600, 700, 600, 800, 700, 600, 800, 700, 600, 800, 700]),
    ]
    receipt_rows = []
    for i, (label, vals) in enumerate(receipts, start=6):
        ws.cell(row=i, column=1, value=label).font = BODY
        for j, v in enumerate(vals, start=2):
            ws.cell(row=i, column=j, value=v * 1000).number_format = CURRENCY
            ws.cell(row=i, column=j).font = BODY
        total_col = len(vals) + 2
        first_col = get_column_letter(2)
        last_col = get_column_letter(len(vals) + 1)
        ws.cell(row=i, column=total_col, value=f"=SUM({first_col}{i}:{last_col}{i})").number_format = CURRENCY
        ws.cell(row=i, column=total_col).font = LBL
        receipt_rows.append(i)

    receipts_subtotal_row = max(receipt_rows) + 1
    ws.cell(row=receipts_subtotal_row, column=1, value="Total Receipts").font = TOTAL
    for col_idx in range(2, len(weeks) + 3):
        col = get_column_letter(col_idx)
        f = f"=SUM({col}{receipt_rows[0]}:{col}{receipt_rows[-1]})"
        c = ws.cell(row=receipts_subtotal_row, column=col_idx, value=f)
        c.number_format = CURRENCY
        c.font = TOTAL
        c.fill = TOTAL_FILL

    # Disbursements
    disb_start_row = receipts_subtotal_row + 2
    ws.cell(row=disb_start_row, column=1, value="DISBURSEMENTS").font = LBL
    ws.cell(row=disb_start_row, column=1).fill = PatternFill("solid", fgColor="FCE4D6")

    disbursements = [
        ("Payroll (bi-weekly cycles)", [-18_700, 0, -19_100, 0, -18_900, 0, -19_400, 0, -19_200, 0, -19_500, 0, -18_900]),
        ("Trade payable (AP)", [-22_400, -24_100, -23_700, -22_900, -25_300, -24_800, -23_500, -24_900, -25_700, -24_300, -23_800, -25_100, -24_600]),
        ("Critical-vendor AP (Polaris feedstock)", [-4_200, -4_500, -4_800, -4_300, -4_700, -4_900, -4_400, -4_600, -4_900, -4_700, -4_300, -4_500, -4_800]),
        ("Debt service (Senior Notes interest)", [0, 0, 0, 0, 0, 0, -29_250, 0, 0, 0, 0, 0, 0]),
        ("Debt service (Construction loan interest)", [0, 0, 0, 0, -1_280, 0, 0, 0, 0, -1_320, 0, 0, 0]),
        ("Tax payments", [0, 0, -8_400, 0, 0, 0, 0, 0, 0, 0, 0, 0, -12_500]),
        ("Capex commitments", [-2_400, -1_800, -2_200, -1_900, -2_400, -1_700, -2_300, -1_800, -2_500, -1_900, -2_400, -1_800, -2_200]),
        ("Rent + utilities", [-1_800, 0, 0, 0, -1_800, 0, 0, 0, -1_800, 0, 0, 0, -1_800]),
        ("Professional fees (legal, audit, M&A)", [-2_100, -1_800, -1_700, -2_200, -1_900, -1_600, -2_000, -1_900, -1_800, -2_100, -1_700, -1_900, -2_300]),
        ("Other disbursements", [-1_200, -1_100, -1_300, -1_200, -1_400, -1_300, -1_200, -1_100, -1_300, -1_200, -1_100, -1_400, -1_200]),
    ]
    disb_rows = []
    for i, (label, vals) in enumerate(disbursements, start=disb_start_row + 1):
        ws.cell(row=i, column=1, value=label).font = BODY
        for j, v in enumerate(vals, start=2):
            ws.cell(row=i, column=j, value=v * 1000).number_format = CURRENCY
            ws.cell(row=i, column=j).font = BODY
        total_col = len(vals) + 2
        first_col = get_column_letter(2)
        last_col = get_column_letter(len(vals) + 1)
        ws.cell(row=i, column=total_col, value=f"=SUM({first_col}{i}:{last_col}{i})").number_format = CURRENCY
        ws.cell(row=i, column=total_col).font = LBL
        disb_rows.append(i)

    disb_subtotal_row = max(disb_rows) + 1
    ws.cell(row=disb_subtotal_row, column=1, value="Total Disbursements").font = TOTAL
    for col_idx in range(2, len(weeks) + 3):
        col = get_column_letter(col_idx)
        f = f"=SUM({col}{disb_rows[0]}:{col}{disb_rows[-1]})"
        c = ws.cell(row=disb_subtotal_row, column=col_idx, value=f)
        c.number_format = CURRENCY
        c.font = TOTAL
        c.fill = TOTAL_FILL

    # Net + ending cash
    net_row = disb_subtotal_row + 2
    ws.cell(row=net_row, column=1, value="NET CASH FLOW").font = TOTAL
    for col_idx in range(2, len(weeks) + 3):
        col = get_column_letter(col_idx)
        f = f"={col}{receipts_subtotal_row}+{col}{disb_subtotal_row}"
        c = ws.cell(row=net_row, column=col_idx, value=f)
        c.number_format = CURRENCY
        c.font = TOTAL
        c.fill = PatternFill("solid", fgColor="FFE699")

    cash_row = net_row + 2
    ws.cell(row=cash_row, column=1, value="Beginning Cash").font = LBL
    ws.cell(row=cash_row, column=2, value=Treasury.starting_cash_balance).number_format = CURRENCY
    ws.cell(row=cash_row, column=2).font = LBL
    for col_idx in range(3, len(weeks) + 2):
        col = get_column_letter(col_idx)
        prev_col = get_column_letter(col_idx - 1)
        ws.cell(row=cash_row, column=col_idx, value=f"={prev_col}{cash_row + 1}").number_format = CURRENCY
        ws.cell(row=cash_row, column=col_idx).font = LBL

    end_cash_row = cash_row + 1
    ws.cell(row=end_cash_row, column=1, value="Ending Cash").font = TOTAL
    for col_idx in range(2, len(weeks) + 2):
        col = get_column_letter(col_idx)
        f = f"={col}{cash_row}+{col}{net_row}"
        c = ws.cell(row=end_cash_row, column=col_idx, value=f)
        c.number_format = CURRENCY
        c.font = TOTAL
        c.fill = TOTAL_FILL

    # Liquidity
    liq_row = end_cash_row + 1
    ws.cell(row=liq_row, column=1, value="Revolver Availability").font = LBL
    for col_idx in range(2, len(weeks) + 2):
        ws.cell(row=liq_row, column=col_idx, value=Treasury.revolver_availability).number_format = CURRENCY
        ws.cell(row=liq_row, column=col_idx).font = BODY

    total_liq_row = liq_row + 1
    ws.cell(row=total_liq_row, column=1, value="Total Liquidity").font = TOTAL
    for col_idx in range(2, len(weeks) + 2):
        col = get_column_letter(col_idx)
        f = f"={col}{end_cash_row}+{col}{liq_row}"
        c = ws.cell(row=total_liq_row, column=col_idx, value=f)
        c.number_format = CURRENCY
        c.font = TOTAL
        c.fill = TOTAL_FILL

    widths = [40] + [11] * len(weeks) + [13]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.row_dimensions[4].height = 28
    ws.freeze_panes = "B5"

    wb.save(str(output_path))


def gen_treasury_status_memo(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "TREASURY STATUS MEMORANDUM", size=14)
    subtitle(doc, f"Q4 2026 — {Aurora.legal_name}")
    subtitle(doc, f"Prepared by: {Treasury.treasury_team_lead}, Treasurer")

    memo_heading(doc, "1. Liquidity Summary")
    paragraph(
        doc,
        f"Aurora Holdings has total liquidity of approximately "
        f"{usd(Treasury.starting_cash_balance + Treasury.revolver_availability)} "
        f"as of forecast date, comprising {usd(Treasury.starting_cash_balance)} "
        f"in cash and short-term investments and {usd(Treasury.revolver_availability)} "
        f"in undrawn revolver capacity. Total liquidity equates to approximately "
        f"42 weeks of forward burn rate at current run rates — well above "
        f"Aurora's internal threshold of 26 weeks.",
        align="justify",
    )

    memo_heading(doc, "2. Cash Position")
    table = doc.add_table(rows=5, cols=2)
    table.style = "Light Grid Accent 1"
    rows = [
        ("Cash and cash equivalents", usd(Treasury.starting_cash_balance)),
        ("Short-term investments (T-bills < 90 days)", usd(132_000_000)),
        ("Total cash + ST investments", usd(Treasury.starting_cash_balance + 132_000_000)),
        ("Revolver outstanding", usd(Treasury.revolver_outstanding)),
        ("Revolver availability", usd(Treasury.revolver_availability)),
    ]
    for i, (k, v) in enumerate(rows):
        table.rows[i].cells[0].text = k
        table.rows[i].cells[1].text = v

    memo_heading(doc, "3. Debt Profile")
    paragraph(doc, f"Senior Notes: {usd(Treasury.senior_notes_outstanding)} outstanding, {Treasury.senior_notes_coupon}% coupon. Maturity: November 2031. Next interest payment: {date_long(Treasury.next_debt_payment_date)} ({usd(Treasury.next_debt_payment_amount)} semi-annual interest).", indent=0)
    paragraph(doc, f"Senior Secured Revolver: {usd(Treasury.revolver_facility_size)} facility; {usd(Treasury.revolver_outstanding)} outstanding (24% utilization). SOFR + 175 bps; current all-in 6.85%.", indent=0)
    paragraph(doc, f"Aurora Industrial Properties II Construction Loan (Lakeside Phase II): $82.95M facility; $14.2M drawn (17% as of forecast date). SOFR + 175 bps.", indent=0)

    memo_heading(doc, "4. 13-Week Cash Forecast Highlights")
    paragraph(doc, "Forecasted ending cash position at week 13: approximately $282M (decline of ~$5M from week 1). Drivers:", align="justify")
    paragraph(doc, "1. Solid customer collections from the specialty industrials business (~$525M aggregate over 13 weeks).", indent=0)
    paragraph(doc, "2. Significant payment in week 7 ($29.25M) for Senior Notes semi-annual interest.", indent=0)
    paragraph(doc, "3. Q4 estimated tax payment in weeks 3 and 13 (~$21M combined).", indent=0)
    paragraph(doc, "4. Capex spend continues at $2-2.5M per week for normal-course investment + Lakeside construction phase.", indent=0)

    memo_heading(doc, "5. Key Treasury Activities Q4 2026")
    paragraph(doc, "1. Polaris closing-related cash deployment — approximately $441M closing cash funded from existing cash + revolver (close: August 14, 2026; budget-to-actual on track).", indent=0)
    paragraph(doc, "2. Investment Asteria capital allocation — $114M earmarked over 5 years; first $35M reserved in Q1 2027.", indent=0)
    paragraph(doc, "3. Senior Notes refinancing planning — current notes mature November 2031; we are 5 years from refinancing window; preliminary discussions with relationship banks.", indent=0)
    paragraph(doc, "4. Cash management — ongoing optimization of cash sweeps across operating subsidiaries; ~$8M annualized yield improvement projected from Q4 cash management changes.", indent=0)

    paragraph(doc, "/s/ Priya N. Iyer", indent=0, italic=True)
    paragraph(doc, f"{Treasury.treasury_team_lead}", indent=0, bold=True)
    paragraph(doc, f"Treasurer | {Aurora.legal_name}", indent=0)

    doc.save(str(output_path))


def gen_ar_aging(output_path: Path) -> None:
    """AR aging — XLSX showing collection patterns + days outstanding."""
    wb = Workbook()
    ws = wb.active
    ws.title = "AR Aging"

    HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    HDR_FILL = PatternFill("solid", fgColor="1F4E78")
    BODY = Font(name="Calibri", size=10)
    LBL = Font(name="Calibri", size=11, bold=True)
    CURRENCY = '"$"#,##0'

    ws.merge_cells("A1:G1")
    ws.cell(row=1, column=1, value="AURORA HOLDINGS — ACCOUNTS RECEIVABLE AGING").font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    ws.cell(row=1, column=1).alignment = Alignment(horizontal="center")
    ws.merge_cells("A2:G2")
    ws.cell(row=2, column=1, value=f"As of {date_long(Treasury.forecast_start)}").font = Font(name="Calibri", size=10, italic=True)

    headers = ["Customer", "Total AR", "Current", "1-30", "31-60", "61-90", "90+"]
    for col, h in enumerate(headers, start=1):
        cell = ws.cell(row=4, column=col, value=h)
        cell.font = HDR
        cell.fill = HDR_FILL
        cell.alignment = Alignment(horizontal="center")

    customers = [
        ("Calpine Petrochemicals, Inc.", 8_400_000, 7_200_000, 1_200_000, 0, 0, 0),
        ("Western Industrial Coatings, Inc.", 5_200_000, 4_800_000, 400_000, 0, 0, 0),
        ("Bridgemark Manufacturing Co.", 4_100_000, 3_400_000, 700_000, 0, 0, 0),
        ("Concordia Industrial Group", 3_400_000, 3_100_000, 200_000, 100_000, 0, 0),
        ("Henley Marine Coatings, Inc.", 3_200_000, 2_900_000, 300_000, 0, 0, 0),
        ("Apex Aerospace Manufacturing, LLC", 2_800_000, 2_500_000, 300_000, 0, 0, 0),
        ("Northeastern Building Products Co-op", 2_400_000, 2_100_000, 250_000, 50_000, 0, 0),
        ("Pacific Western Distributors, Inc.", 4_500_000, 3_800_000, 600_000, 100_000, 0, 0),
        ("Texas Coatings Distributors", 2_600_000, 2_300_000, 250_000, 50_000, 0, 0),
        ("Northgate Building Products, LLC", 1_400_000, 0, 0, 0, 0, 1_400_000),  # Chapter 11
        ("Top 10 subtotal", None, None, None, None, None, None),
        ("All other customers", 18_400_000, 15_800_000, 2_200_000, 350_000, 50_000, 0),
        ("TOTAL ACCOUNTS RECEIVABLE", None, None, None, None, None, None),
    ]
    for i, customer in enumerate(customers, start=5):
        ws.cell(row=i, column=1, value=customer[0]).font = LBL if "subtotal" in customer[0].lower() or "TOTAL" in customer[0] else BODY
        for j in range(2, 8):
            v = customer[j-1]
            if v is None:
                # formula
                if "subtotal" in customer[0].lower():
                    col = get_column_letter(j)
                    f = f"=SUM({col}5:{col}14)"
                    c = ws.cell(row=i, column=j, value=f)
                    c.font = LBL
                    c.fill = PatternFill("solid", fgColor="DDEBF7")
                    c.number_format = CURRENCY
                elif "TOTAL" in customer[0]:
                    col = get_column_letter(j)
                    f = f"={col}15+{col}16"
                    c = ws.cell(row=i, column=j, value=f)
                    c.font = Font(name="Calibri", size=11, bold=True)
                    c.fill = PatternFill("solid", fgColor="DDEBF7")
                    c.number_format = CURRENCY
            else:
                c = ws.cell(row=i, column=j, value=v)
                c.font = BODY
                c.number_format = CURRENCY

    widths = [40, 14, 14, 12, 12, 12, 14]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "B5"

    # Summary stats sheet
    ws2 = wb.create_sheet("Aging Summary")
    ws2.merge_cells("A1:B1")
    ws2.cell(row=1, column=1, value="AR AGING SUMMARY METRICS").font = Font(name="Calibri", size=13, bold=True, color="1F4E78")
    ws2.cell(row=1, column=1).alignment = Alignment(horizontal="center")

    metrics = [
        ("Total AR", "$56,400,000"),
        ("Current (% of total)", "85.6%"),
        ("1-30 days (% of total)", "11.7%"),
        ("31-60 days (% of total)", "1.5%"),
        ("61-90 days (% of total)", "0.1%"),
        ("90+ days (% of total)", "1.1% — Northgate Chapter 11"),
        ("Days Sales Outstanding (DSO)", "47.2 days"),
        ("Industry benchmark DSO", "43-52 days (in range)"),
        ("Allowance for doubtful accounts", "$1,650,000 (2.9% of AR)"),
    ]
    for i, (k, v) in enumerate(metrics, start=3):
        ws2.cell(row=i, column=1, value=k).font = Font(name="Calibri", size=11, bold=True)
        ws2.cell(row=i, column=2, value=v).font = Font(name="Calibri", size=11)

    ws2.column_dimensions["A"].width = 38
    ws2.column_dimensions["B"].width = 28

    wb.save(str(output_path))


def gen_debt_schedule(output_path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Debt Schedule"

    HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    HDR_FILL = PatternFill("solid", fgColor="1F4E78")
    LBL = Font(name="Calibri", size=11, bold=True)
    BODY = Font(name="Calibri", size=10)
    CURRENCY = '"$"#,##0'

    ws.merge_cells("A1:H1")
    ws.cell(row=1, column=1, value="AURORA HOLDINGS — DEBT SCHEDULE").font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    ws.cell(row=1, column=1).alignment = Alignment(horizontal="center")

    headers = ["Instrument", "Lender", "Principal", "Interest Rate", "Maturity", "Next Payment", "Next Payment Amount", "Notes"]
    for col, h in enumerate(headers, start=1):
        cell = ws.cell(row=3, column=col, value=h)
        cell.font = HDR
        cell.fill = HDR_FILL
        cell.alignment = Alignment(horizontal="center", wrap_text=True)

    debts = [
        ("Senior Notes (4.875%)", "Public bond market", 1_200_000_000, "4.875% fixed", "2031-11-15", "2026-11-15", 29_250_000, "Indenture covenants: 4.0x max gross leverage; current 1.97x"),
        ("Senior Secured Revolver", "JPMorgan Chase + 6 syndicate banks", 145_000_000, "SOFR + 175bp (6.85%)", "2030-09-30", "Quarterly interest", 2_485_000, "$600M facility; 24% drawn"),
        ("Term Loan A", "Wells Fargo", 350_000_000, "SOFR + 200bp (7.10%)", "2030-09-30", "2027-01-15", 8_750_000, "Quarterly amortization $1.25M + interest"),
        ("Construction Loan (Lakeside Phase II)", "Bank of the West CRE", 14_200_000, "SOFR + 175bp (6.85%)", "2029-05-15", "2027-01-15", 121_400, "Up to $82.95M facility; in draw period"),
        ("Pol-acquired secured term loan", "Wells Fargo (Polaris facility)", 0, "n/a", "Repaid at Polaris Closing", "n/a", 0, "Repaid August 2026 from acquisition proceeds"),
    ]
    for i, debt in enumerate(debts, start=4):
        for j, v in enumerate(debt, start=1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.font = BODY
            if j == 3 or j == 7:
                cell.number_format = CURRENCY
            cell.alignment = Alignment(wrap_text=True, vertical="top")

    total_row = 4 + len(debts) + 1
    ws.cell(row=total_row, column=1, value="TOTAL DEBT").font = LBL
    ws.cell(row=total_row, column=3, value=f"=SUM(C4:C{4+len(debts)-1})").number_format = CURRENCY
    ws.cell(row=total_row, column=3).font = LBL
    ws.cell(row=total_row, column=3).fill = PatternFill("solid", fgColor="DDEBF7")

    widths = [32, 35, 16, 22, 14, 16, 18, 50]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.row_dimensions[3].height = 28

    wb.save(str(output_path))


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

DOCUMENTS = [
    ("01_13_Week_Cash_Forecast.xlsx", gen_cash_forecast),
    ("02_Treasury_Status_Memo.docx", gen_treasury_status_memo),
    ("03_AR_Aging_Report.xlsx", gen_ar_aging),
    ("04_Debt_Schedule.xlsx", gen_debt_schedule),
]


def generate_all(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, gen_fn in DOCUMENTS:
        p = output_dir / filename
        gen_fn(p)
        paths.append(p)
    return paths
