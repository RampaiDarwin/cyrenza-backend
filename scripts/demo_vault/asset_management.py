"""Aurora CRE asset-management demo for Lakeside Phase I."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import docx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .facts import AssetManagement, date_long, usd
from .styles import (
    add_page_numbers,
    configure_document,
    memo_heading,
    paragraph,
    subtitle,
    title,
)


def gen_quarterly_asset_report(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "QUARTERLY ASSET MANAGEMENT REPORT", size=14)
    subtitle(doc, f"{AssetManagement.deal_name}")
    subtitle(doc, "Reporting Quarter: Q3 2026")

    memo_heading(doc, "Executive Summary")
    paragraph(
        doc,
        f"Aurora Industrial Properties Phase I continues to perform "
        f"ahead of underwriting. Q3 2026 occupancy at "
        f"{AssetManagement.current_occupancy}% (vs. 95.0% underwritten); "
        f"annualized NOI of {usd(AssetManagement.annualized_noi)} (vs. "
        f"$8.0M underwritten); Q3 2026 valuation by Cushman & Wakefield "
        f"at {usd(AssetManagement.valuation_q3_2026)} ({AssetManagement.cap_rate_implied:.2f}% "
        f"implied cap rate). Three lease renewals completed during the quarter "
        f"at marked-up rates. No tenant defaults; collections at 99.7%.",
        align="justify",
    )

    memo_heading(doc, "Portfolio Snapshot")
    table = doc.add_table(rows=8, cols=2)
    table.style = "Light Grid Accent 1"
    rows = [
        ("Total square footage", "432,000 SF (4 buildings, 108K SF average)"),
        ("Current occupancy", f"{AssetManagement.current_occupancy}% (416,500 SF leased)"),
        ("Tenant count", str(AssetManagement.tenant_count)),
        ("Largest tenant", f"{AssetManagement.largest_tenant_name} — {AssetManagement.largest_tenant_sf:,} SF (33.5% of leased)"),
        ("WALT (weighted-average lease term)", "8.7 years"),
        ("Q3 2026 annualized NOI", usd(AssetManagement.annualized_noi)),
        ("Implied valuation (Q3 2026)", usd(AssetManagement.valuation_q3_2026)),
        ("Implied cap rate", f"{AssetManagement.cap_rate_implied:.2f}%"),
    ]
    for i, (k, v) in enumerate(rows):
        table.rows[i].cells[0].text = k
        table.rows[i].cells[1].text = v

    memo_heading(doc, "Quarterly Performance — Q3 2026")
    paragraph(doc, "Revenue: $2.32M (vs. $2.18M Q3 2025; +6.4% YoY).", indent=0)
    paragraph(doc, "Operating expenses: $0.75M (vs. $0.71M Q3 2025; +5.6% YoY).", indent=0)
    paragraph(doc, "NOI: $1.57M (vs. $1.47M Q3 2025; +6.8% YoY).", indent=0)
    paragraph(doc, f"Annualized NOI: {usd(AssetManagement.annualized_noi)} (vs. $7.85M annualized Q3 2025).", indent=0)

    memo_heading(doc, "Leasing Activity Q3 2026")
    paragraph(doc, "1. NorCal Logistics — 5-year extension on 145,000 SF (Building A). Starting rent $26.40/SF (vs. expiring $24.20); 3.5% annual escalators; 3-month free rent.", indent=0)
    paragraph(doc, "2. CoastalSupply Distributors — 7-year renewal on 65,000 SF (Building B partial). Starting rent $25.80/SF (vs. $24.50); 3.5% escalators; 4 months free rent.", indent=0)
    paragraph(doc, "3. PrimaTex Industrial — 3-year renewal on 32,500 SF (Building C partial). Starting rent $24.90/SF (vs. $23.60); 3.5% escalators; 2 months free.", indent=0)

    memo_heading(doc, "Capital Items Completed Q3 2026")
    paragraph(doc, "1. LED retrofit Building C — completed September 2026. $185,000 capex; estimated 5-year payback through utility savings reimbursed to landlord under triple-net.", indent=0)
    paragraph(doc, "2. Building B roof inspection + minor repairs — $42,000 routine maintenance.", indent=0)
    paragraph(doc, "3. Stormwater management upgrade (Building A) — $98,000 (Bay Area Air Quality Management compliance).", indent=0)

    memo_heading(doc, "Outlook")
    paragraph(doc, "1. Building D expiration (15,500 SF) in Q1 2027 — currently in early renewal discussions with tenant; market suggests 8-12% rent uplift on extension.", indent=0)
    paragraph(doc, "2. Bay Area Class-A industrial market remains tight; vacancy 4.5% submarket; competitive new supply being absorbed quickly.", indent=0)
    paragraph(doc, "3. Property tax assessment increase expected for 2027 fiscal year (+8-10%); reflected in NOI projections.", indent=0)
    paragraph(doc, "4. Refinancing of senior debt (current MetLife mortgage matures Q3 2027) — discussions advanced; expected execution Q1 2027 at SOFR + 195bp.", indent=0)

    paragraph(doc, "/s/ Marisa T. Cordova", indent=0, italic=True)
    paragraph(doc, "Marisa T. Cordova, Senior Portfolio Manager", indent=0, bold=True)
    paragraph(doc, "Aurora Industrial Properties LLC", indent=0)

    doc.save(str(output_path))


def gen_rent_roll(output_path: Path) -> None:
    """Rent roll — XLSX with all leases."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Rent Roll"

    HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")  # noqa: N806
    HDR_FILL = PatternFill("solid", fgColor="1F4E78")  # noqa: N806
    LBL = Font(name="Calibri", size=11, bold=True)  # noqa: N806
    BODY = Font(name="Calibri", size=10)  # noqa: N806
    CURRENCY = '"$"#,##0'  # noqa: N806
    PSF = '"$"#,##0.00'  # noqa: N806

    ws.merge_cells("A1:L1")
    ws.cell(row=1, column=1, value="LAKESIDE INDUSTRIAL PARK PHASE I — RENT ROLL").font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    ws.cell(row=1, column=1).alignment = Alignment(horizontal="center")

    ws.merge_cells("A2:L2")
    ws.cell(row=2, column=1, value=f"As of {date_long(date(2026, 9, 30))}").font = Font(name="Calibri", size=10, italic=True)

    headers = ["Bldg / Suite", "Tenant", "Commenced", "Expires", "SF", "Annual Rent", "Rent/SF", "OpEx Recovery", "Last Increase", "Next Increase", "TI Allowance", "Notes"]
    for col, h in enumerate(headers, start=1):
        cell = ws.cell(row=4, column=col, value=h)
        cell.font = HDR
        cell.fill = HDR_FILL
        cell.alignment = Alignment(horizontal="center", wrap_text=True)

    leases = [
        ("A-100", "NorCal Logistics Group", "2024-04-01", "2034-12-31", 145_000, 3_828_000, 26.40, "100% NNN", "2026-04-01", "2027-04-01", 35.0, "Renewed Q3 2026; 5-year extension; 3.5% annual escalators"),
        ("B-100", "Pacific Cold Chain, Inc.", "2024-08-15", "2034-08-14", 100_000, 2_680_000, 26.80, "100% NNN", "2026-08-15", "2027-08-15", 52.0, "Cold storage premium; 350-ton refrigeration"),
        ("B-200", "CoastalSupply Distributors", "2024-10-01", "2031-09-30", 65_000, 1_677_000, 25.80, "100% NNN", "2026-10-01", "2027-10-01", 28.0, "Renewed Q3 2026; 7-year renewal"),
        ("C-100", "PrimaTex Industrial", "2024-11-15", "2027-11-14", 32_500, 809_250, 24.90, "100% NNN", "2026-11-15", "2027-11-15", 18.0, "Renewed Q3 2026; 3-year renewal"),
        ("C-200", "Bayside Marine Outfitters", "2024-12-01", "2029-11-30", 28_000, 689_500, 24.625, "100% NNN", "2025-12-01", "2026-12-01", 22.0, "On schedule; 4 years remaining"),
        ("D-100", "Highline Manufacturing Inc.", "2025-01-15", "2027-01-14", 15_500, 351_725, 22.69, "100% NNN", "2025-07-15", "2026-07-15", 15.0, "EXPIRATION Q1 2027 — in renewal discussions"),
        ("D-200", "Quantum Bioscience Storage", "2025-02-01", "2030-01-31", 30_500, 793_000, 26.00, "100% NNN", "2025-08-01", "2026-08-01", 38.0, "Pharmaceutical-grade environmental controls"),
        ("Vacant", "—", "", "", 15_500, 0, 0, "—", "", "", 0, "Available — reletting / building D200 expansion option"),
    ]
    for i, lease in enumerate(leases, start=5):
        for j, v in enumerate(lease, start=1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.font = BODY
            if j in (6, 11):  # Annual rent + TI
                cell.number_format = CURRENCY
            elif j == 7:  # Rent/SF
                cell.number_format = PSF
            cell.alignment = Alignment(wrap_text=True, vertical="top")

    # Totals row
    total_row = 5 + len(leases)
    ws.cell(row=total_row, column=1, value="PORTFOLIO TOTAL").font = LBL
    for col_idx in [5, 6]:
        col = get_column_letter(col_idx)
        c = ws.cell(row=total_row, column=col_idx, value=f"=SUM({col}5:{col}{5+len(leases)-1})")
        c.font = LBL
        c.fill = PatternFill("solid", fgColor="DDEBF7")
        if col_idx == 6:
            c.number_format = CURRENCY

    widths = [12, 32, 12, 12, 9, 14, 11, 14, 13, 13, 13, 50]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "B5"

    wb.save(str(output_path))


def gen_operating_statement(output_path: Path) -> None:
    """T-12 operating statement."""
    wb = Workbook()
    ws = wb.active
    ws.title = "T-12 Operating Statement"

    HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")  # noqa: N806
    HDR_FILL = PatternFill("solid", fgColor="1F4E78")  # noqa: N806
    LBL = Font(name="Calibri", size=11, bold=True)  # noqa: N806
    BODY = Font(name="Calibri", size=10)  # noqa: N806
    CURRENCY = '_($* #,##0_);_($* (#,##0);_($* "—"_);_(@_)'  # noqa: N806

    ws.merge_cells("A1:N1")
    ws.cell(row=1, column=1, value="LAKESIDE PHASE I — TRAILING-12-MONTH OPERATING STATEMENT").font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    ws.cell(row=1, column=1).alignment = Alignment(horizontal="center")

    months = [(date(2025, 10, 1) + timedelta(days=30*i)).strftime("%b-%y") for i in range(12)] + ["T-12 Total"]
    headers = [""] + months
    for col, h in enumerate(headers, start=1):
        cell = ws.cell(row=3, column=col, value=h)
        cell.font = HDR
        cell.fill = HDR_FILL
        cell.alignment = Alignment(horizontal="center")

    rows = [
        ("REVENUE", None, None, None, None, None, None, None, None, None, None, None, None),
        ("Base rent", 712_000, 716_000, 720_000, 724_000, 728_000, 732_000, 736_000, 740_000, 744_000, 748_000, 752_000, 756_000),
        ("OpEx recovery", 56_000, 56_500, 57_000, 57_400, 57_900, 58_300, 58_700, 59_100, 59_400, 59_700, 60_000, 60_400),
        ("Other income (parking, late fees, signage)", 8_500, 8_700, 9_000, 8_800, 9_200, 8_900, 8_600, 9_100, 9_300, 8_800, 8_500, 9_000),
        ("Total Revenue", None, None, None, None, None, None, None, None, None, None, None, None),
        ("", None, None, None, None, None, None, None, None, None, None, None, None),
        ("OPERATING EXPENSES", None, None, None, None, None, None, None, None, None, None, None, None),
        ("Property tax", -84_000, -84_000, -84_000, -88_000, -88_000, -88_000, -88_000, -88_000, -88_000, -91_000, -91_000, -91_000),
        ("Insurance", -28_000, -28_000, -28_000, -28_500, -28_500, -28_500, -28_500, -28_500, -28_500, -29_200, -29_200, -29_200),
        ("Utilities (common areas)", -12_000, -10_500, -9_800, -8_400, -7_200, -6_800, -7_100, -7_900, -9_400, -10_800, -11_500, -12_500),
        ("Repairs + maintenance", -18_000, -22_000, -28_000, -16_500, -19_000, -24_000, -34_000, -28_500, -22_000, -19_500, -25_000, -41_000),
        ("Property management", -15_500, -15_700, -15_800, -15_900, -16_000, -16_100, -16_200, -16_300, -16_400, -16_500, -16_600, -16_700),
        ("Other operating expense", -8_400, -8_200, -8_700, -8_500, -8_900, -8_400, -8_600, -8_800, -8_500, -8_300, -8_700, -8_900),
        ("Total Operating Expenses", None, None, None, None, None, None, None, None, None, None, None, None),
        ("", None, None, None, None, None, None, None, None, None, None, None, None),
        ("NET OPERATING INCOME", None, None, None, None, None, None, None, None, None, None, None, None),
        ("Annualized NOI", None, None, None, None, None, None, None, None, None, None, None, None),
    ]

    for i, (label, *vals) in enumerate(rows, start=4):
        ws.cell(row=i, column=1, value=label).font = LBL if any(k in label for k in ("Total", "REVENUE", "EXPENSES", "NET", "Annualized")) else BODY
        if label == "Total Revenue":
            for col_idx in range(2, 14):
                col = get_column_letter(col_idx)
                f = f"=SUM({col}5:{col}7)"
                c = ws.cell(row=i, column=col_idx, value=f)
                c.number_format = CURRENCY
                c.font = LBL
                c.fill = PatternFill("solid", fgColor="DDEBF7")
        elif label == "Total Operating Expenses":
            for col_idx in range(2, 14):
                col = get_column_letter(col_idx)
                f = f"=SUM({col}11:{col}16)"
                c = ws.cell(row=i, column=col_idx, value=f)
                c.number_format = CURRENCY
                c.font = LBL
                c.fill = PatternFill("solid", fgColor="DDEBF7")
        elif label == "NET OPERATING INCOME":
            for col_idx in range(2, 14):
                col = get_column_letter(col_idx)
                f = f"={col}8+{col}17"
                c = ws.cell(row=i, column=col_idx, value=f)
                c.number_format = CURRENCY
                c.font = LBL
                c.fill = PatternFill("solid", fgColor="C5E0B4")
        elif label == "Annualized NOI":
            ws.cell(row=i, column=14, value="=N18*1").number_format = CURRENCY
        elif label not in ("REVENUE", "OPERATING EXPENSES", ""):
            for col_idx, v in enumerate(vals, start=2):
                if v is None:
                    continue
                cell = ws.cell(row=i, column=col_idx, value=v)
                cell.number_format = CURRENCY
                cell.font = BODY
            # Total column
            col = get_column_letter(2)
            last = get_column_letter(13)
            ws.cell(row=i, column=14, value=f"=SUM({col}{i}:{last}{i})").number_format = CURRENCY
            ws.cell(row=i, column=14).font = LBL

    widths = [40] + [11] * 12 + [13]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "B4"

    wb.save(str(output_path))


def gen_lease_abstract(output_path: Path) -> None:
    """Lease abstract — the most important tenant relationship."""
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "LEASE ABSTRACT", size=14)
    subtitle(doc, "NorCal Logistics Group — Building A, Lakeside Phase I")
    subtitle(doc, "(Largest Tenant — 145,000 SF)")

    table = doc.add_table(rows=20, cols=2)
    table.style = "Light Grid Accent 1"
    rows = [
        ("Landlord", "Aurora Industrial Properties I, LLC"),
        ("Tenant", "NorCal Logistics Group, LLC"),
        ("Premises", "Building A, 12000 Lakeside Industrial Boulevard, Hayward, CA — 145,000 RSF"),
        ("Lease Type", "Triple Net (NNN); tenant pays all operating expenses including property tax, insurance, utilities, and maintenance"),
        ("Initial Term", "10 years; commenced April 1, 2024"),
        ("Original Expiration", "March 31, 2034"),
        ("Renewal Status (per Q3 2026)", "Extended to December 31, 2034 (5-year extension executed Q3 2026)"),
        ("Renewal Options", "Two (2) additional 5-year extension options at fair market rent"),
        ("Initial Rent", "$24.20/SF NNN ($3,509,000 per annum starting)"),
        ("Current Rent (Q3 2026)", "$26.40/SF NNN ($3,828,000 per annum)"),
        ("Annual Escalators", "3.5% per annum (compounding)"),
        ("Free Rent (Initial Term)", "6 months upon commencement"),
        ("Free Rent (Renewal Q3 2026)", "3 months in conjunction with extension"),
        ("Tenant Improvement Allowance", "$35.00/SF — fully utilized at original commencement"),
        ("Security Deposit", "6 months base rent; held by Aurora in interest-bearing account"),
        ("Permitted Use", "Distribution, warehousing, light assembly, and ancillary office; specifically permitting third-party logistics services"),
        ("Subleasing", "Permitted with landlord consent; NorCal has subleased 25,000 SF to a related party (NorCal Cold Chain Cosmetics, LLC) effective 2025-09"),
        ("Assignment", "Permitted with landlord consent (not unreasonably withheld); change-of-control provisions allow assignment to wholly-owned subsidiary or successor in interest"),
        ("Insurance Requirements", "$5M general liability, $5M property contents, business interruption, workers' comp; landlord named as additional insured"),
        ("Default and Cure", "Standard 5-day grace on monetary default; 30-day cure period for non-monetary defaults"),
    ]
    for i, (k, v) in enumerate(rows):
        table.rows[i].cells[0].text = k
        table.rows[i].cells[1].text = v

    paragraph(doc, "\nKey Lease Provisions of Note", indent=0, bold=True)
    paragraph(doc, "1. Operating Expense Cap — Year-over-year operating expense increases capped at 5% (controllable expenses only); property tax and insurance pass through directly without cap.", indent=0)
    paragraph(doc, "2. Building Maintenance Allocation — Tenant responsible for interior maintenance and HVAC; landlord responsible for roof, structural, parking lot, and exterior.", indent=0)
    paragraph(doc, "3. Sublease Income — Tenant entitled to 50% of sublease income above the underlying base rent.", indent=0)
    paragraph(doc, "4. Cooperation Covenant — Tenant agrees to cooperate with landlord on any future capital improvements, energy efficiency upgrades, or LEED certification efforts.", indent=0)
    paragraph(doc, "5. Estoppel Certificate — Tenant required to provide estoppel certificate within 15 days upon written request; provided most recently at renewal Q3 2026.", indent=0)

    paragraph(doc, "\nLast updated: " + date_long(date(2026, 9, 30)), indent=0, italic=True)
    paragraph(doc, "Reviewed by: Aurora Asset Management Team", indent=0, italic=True)

    doc.save(str(output_path))


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

DOCUMENTS = [
    ("01_Quarterly_Asset_Management_Report.docx", gen_quarterly_asset_report),
    ("02_Rent_Roll.xlsx", gen_rent_roll),
    ("03_T12_Operating_Statement.xlsx", gen_operating_statement),
    ("04_NorCal_Lease_Abstract.docx", gen_lease_abstract),
]


def generate_all(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, gen_fn in DOCUMENTS:
        p = output_dir / filename
        gen_fn(p)
        paths.append(p)
    return paths
