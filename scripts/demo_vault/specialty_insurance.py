"""Matter 10 — Aurora Specialty Insurance Portfolio (P&C lines)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import docx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .facts import Aurora, SpecialtyInsurance, date_long, usd
from .styles import (
    add_page_numbers,
    configure_document,
    memo_heading,
    paragraph,
    subtitle,
    title,
)


def gen_property_schedule(output_path: Path) -> None:
    """Statement of Values for property insurance — XLSX."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Statement of Values"

    HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    HDR_FILL = PatternFill("solid", fgColor="1F4E78")
    LBL = Font(name="Calibri", size=11, bold=True)
    BODY = Font(name="Calibri", size=10)
    CURRENCY = '"$"#,##0'

    ws.merge_cells("A1:H1")
    ws.cell(row=1, column=1, value="AURORA HOLDINGS — STATEMENT OF VALUES (FY2027 RENEWAL)").font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    ws.cell(row=1, column=1).alignment = Alignment(horizontal="center")

    ws.merge_cells("A2:H2")
    ws.cell(row=2, column=1, value=f"Prepared for {SpecialtyInsurance.primary_property_carrier} (FM Global) — Property Insurance Renewal").font = Font(name="Calibri", size=10, italic=True)

    headers = ["Loc #", "Address", "Construction", "Occupancy", "Building TIV", "Contents TIV", "BI/EE TIV", "Total TIV"]
    for col, h in enumerate(headers, start=1):
        cell = ws.cell(row=4, column=col, value=h)
        cell.font = HDR
        cell.fill = HDR_FILL
        cell.alignment = Alignment(horizontal="center", wrap_text=True)

    locations = [
        (1, "Aurora Holdings HQ — 1209 Orange Street, Wilmington, DE", "Class 1 (Reinforced Concrete)", "Office HQ", 18_400_000, 4_200_000, 8_500_000, 31_100_000),
        (2, "Polaris Houston Plant — 5500 Memorial Drive, Houston, TX", "Class 2 (Steel-Framed Industrial)", "Specialty Chemicals Mfg", 142_300_000, 64_800_000, 78_200_000, 285_300_000),
        (3, "Polaris Monterrey Plant — Carretera Monterrey-Saltillo Km 14", "Class 2 (Steel-Framed Industrial)", "Specialty Chemicals Mfg", 87_400_000, 38_600_000, 42_100_000, 168_100_000),
        (4, "Polaris Edison NJ DC — 285 Edison Boulevard", "Class 2", "Distribution / Warehouse", 14_200_000, 8_400_000, 6_500_000, 29_100_000),
        (5, "Polaris Riverside CA DC — 5400 Goodman Avenue", "Class 2", "Distribution / Warehouse", 10_800_000, 6_900_000, 4_200_000, 21_900_000),
        (6, "Polaris Atlanta DC — 4250 International Boulevard", "Class 2", "Distribution / Warehouse", 9_400_000, 5_200_000, 3_800_000, 18_400_000),
        (7, "Lakeside Industrial Park I (4 buildings) — Hayward, CA", "Class 2", "Industrial — Multi-Tenant", 124_500_000, 48_700_000, 0, 173_200_000),
        (8, "Aurora Industrial Properties II (in development) — Hayward, CA", "Class 2 (Construction)", "Builders Risk", 76_800_000, 0, 0, 76_800_000),
        (9, "Aurora Capital Strategy — NY Office (885 Third Avenue, NYC)", "Class 1 — Tenant Improvement", "Office", 4_200_000, 2_100_000, 4_800_000, 11_100_000),
        (10, "Aurora SA Cape Town Office — 14 Loop St, V&A Waterfront", "Class 1 — Tenant Improvement", "Office", 2_400_000, 800_000, 1_200_000, 4_400_000),
        (11, "Aurora SA Sea Point Apt 802 — 123 Beach Road", "Class 1 — Sectional Title", "Corporate Housing", 8_550_000, 0, 0, 8_550_000),
        (12, "Multi-Site IT Disaster Recovery Co-Location (Equinix DA11)", "Class 2", "IT/Co-location", 4_200_000, 1_200_000, 14_500_000, 19_900_000),
    ]
    total_tiv = 0
    for i, loc in enumerate(locations, start=5):
        for j, v in enumerate(loc, start=1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.font = BODY
            if j >= 5:
                cell.number_format = CURRENCY
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        total_tiv += loc[7]

    total_row = 5 + len(locations)
    ws.cell(row=total_row, column=1, value="TOTAL TIV").font = LBL
    for col_idx in range(5, 9):
        col = get_column_letter(col_idx)
        f = f"=SUM({col}5:{col}{5+len(locations)-1})"
        c = ws.cell(row=total_row, column=col_idx, value=f)
        c.number_format = CURRENCY
        c.font = LBL
        c.fill = PatternFill("solid", fgColor="DDEBF7")

    widths = [8, 50, 30, 24, 14, 14, 14, 14]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "B5"

    wb.save(str(output_path))


def gen_claims_register(output_path: Path) -> None:
    """5-year claims register across all P&C lines — XLSX."""
    wb = Workbook()
    ws = wb.active
    ws.title = "5-Year Claims Register"

    HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    HDR_FILL = PatternFill("solid", fgColor="1F4E78")
    BODY = Font(name="Calibri", size=10)
    CURRENCY = '"$"#,##0'

    ws.merge_cells("A1:I1")
    ws.cell(row=1, column=1, value="AURORA HOLDINGS — P&C CLAIMS REGISTER (5-YEAR LOOKBACK)").font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    ws.cell(row=1, column=1).alignment = Alignment(horizontal="center")

    headers = ["Claim #", "DOL", "Line", "Carrier", "Location", "Description", "Status", "Paid Indemnity", "Open Reserve"]
    for col, h in enumerate(headers, start=1):
        c = ws.cell(row=3, column=col, value=h)
        c.font = HDR
        c.fill = HDR_FILL

    claims = [
        ("AURORA-2021-001", "2021-04-12", "GL", "Liberty Mutual", "Polaris Houston", "Trip-and-fall, contractor on premises", "Closed", 47_500, 0),
        ("AURORA-2021-002", "2021-08-22", "Property", "FM Global", "Polaris Edison NJ", "Storm damage to roof - $215K", "Closed", 215_400, 0),
        ("AURORA-2021-003", "2021-12-04", "Auto", "Liberty Mutual", "Aurora HQ DE", "Fleet vehicle accident", "Closed", 28_900, 0),
        ("AURORA-2022-001", "2022-03-15", "WC", "Travelers", "Polaris Monterrey", "Forklift accident — back injury", "Closed", 184_200, 0),
        ("AURORA-2022-002", "2022-07-30", "Property", "FM Global", "Aurora HQ DE", "Water damage from sprinkler", "Closed", 67_800, 0),
        ("AURORA-2022-003", "2022-09-18", "Cyber", "Chubb", "Multi-site", "Phishing-driven email breach (no exfiltration)", "Closed", 38_400, 0),
        ("AURORA-2023-001", "2023-02-08", "Auto", "Liberty Mutual", "Aurora HQ DE", "Pedestrian struck — settled", "Closed", 425_000, 0),
        ("AURORA-2023-002", "2023-05-22", "GL", "Liberty Mutual", "Polaris Riverside CA", "Forklift incident with visitor", "Closed", 187_500, 0),
        ("AURORA-2023-003", "2023-09-04", "Property", "FM Global", "Polaris Houston", "Equipment fire — partial loss", "Closed", 1_245_000, 0),
        ("AURORA-2024-001", "2024-01-15", "WC", "Travelers", "Polaris Houston", "Chemical exposure — minor", "Closed", 95_400, 0),
        ("AURORA-2024-002", "2024-04-30", "Property", "FM Global", "Polaris Atlanta", "Hail damage — completed roof", "Closed", 412_000, 0),
        ("AURORA-2024-003", "2024-06-18", "GL", "Liberty Mutual", "Aurora HQ DE", "Slip and fall - office visitor", "Closed", 24_800, 0),
        ("AURORA-2024-004", "2024-08-22", "EPLI", "Hartford", "Aurora HQ DE", "Wrongful termination claim - withdrawn", "Closed", 38_500, 0),
        ("AURORA-2024-005", "2024-11-12", "Cyber", "Chubb", "Multi-site", "Ransomware attempt - blocked", "Closed", 12_400, 0),
        ("AURORA-2025-001", "2025-02-08", "WC", "Travelers", "Polaris Houston", "Repetitive-motion injury", "Closed", 178_500, 0),
        ("AURORA-2025-002", "2025-03-25", "WC", "Travelers", "Polaris Monterrey", "Wrongful death — Vega", "Open (reserved)", 0, 4_200_000),
        ("AURORA-2025-003", "2025-04-14", "GL", "Liberty Mutual", "Aurora Industrial Prop I", "Visitor injury during property tour", "Closed", 67_200, 0),
        ("AURORA-2025-004", "2025-07-08", "Property", "FM Global", "Polaris Riverside CA", "Burglary - inventory loss", "Closed", 84_500, 0),
        ("AURORA-2025-005", "2025-08-22", "EPLI", "Hartford", "Aurora HQ DE", "Discrimination claim - dismissed", "Closed", 84_200, 0),
        ("AURORA-2025-006", "2025-10-14", "WC", "Travelers", "Polaris Houston", "Cabrera FLSA collective action", "Open", 0, 750_000),
    ]
    for i, claim in enumerate(claims, start=4):
        for j, v in enumerate(claim, start=1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.font = BODY
            if j in (8, 9):
                cell.number_format = CURRENCY

    total_row = 4 + len(claims) + 1
    ws.cell(row=total_row, column=1, value="TOTALS").font = Font(name="Calibri", size=11, bold=True)
    for col_idx in (8, 9):
        col = get_column_letter(col_idx)
        c = ws.cell(row=total_row, column=col_idx, value=f"=SUM({col}4:{col}{4+len(claims)-1})")
        c.number_format = CURRENCY
        c.font = Font(name="Calibri", size=11, bold=True)
        c.fill = PatternFill("solid", fgColor="DDEBF7")

    widths = [18, 12, 8, 16, 26, 50, 14, 14, 14]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "B4"

    wb.save(str(output_path))


def gen_renewal_strategy_memo(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "PROPERTY & CASUALTY RENEWAL STRATEGY", size=14)
    subtitle(doc, f"{SpecialtyInsurance.matter_name}")
    subtitle(doc, "Marsh USA, Inc. — Strategic Recommendation Memo")

    memo_heading(doc, "Executive Summary")
    paragraph(
        doc,
        f"Aurora's FY2027 P&C renewal cycle covers a {usd(SpecialtyInsurance.aurora_total_insured_value)} "
        f"total insured value across {SpecialtyInsurance.locations_count} locations. The market is "
        f"generally hardening due to recent natural-catastrophe activity (2024 California wildfires; 2025 Atlantic "
        f"hurricane activity) and inflation-driven property values. Aurora's renewal indications are favorable "
        f"relative to peer benchmarks, reflecting the strong loss profile and FM Global's relationship "
        f"position. Total premium increase: 7.4% across all P&C lines, vs. industry peer increases of "
        f"9-12% typical for industrial-manufacturing accounts.",
        align="justify",
    )

    memo_heading(doc, "Coverage Tower & Premium Summary")
    table = doc.add_table(rows=7, cols=4)
    table.style = "Light Grid Accent 1"
    table.rows[0].cells[0].text = "Line"
    table.rows[0].cells[1].text = "Carrier"
    table.rows[0].cells[2].text = "Expiring Premium"
    table.rows[0].cells[3].text = "Renewal Quoted"

    rows = [
        ("Property", SpecialtyInsurance.primary_property_carrier, usd(SpecialtyInsurance.expiring_property_premium), usd(SpecialtyInsurance.renewal_property_premium_quoted)),
        ("General Liability", SpecialtyInsurance.primary_casualty_carrier, usd(SpecialtyInsurance.expiring_casualty_premium), usd(SpecialtyInsurance.renewal_casualty_premium_quoted)),
        ("Workers' Compensation", SpecialtyInsurance.workers_comp_carrier, usd(2_840_000), usd(2_995_000)),
        ("Cyber", SpecialtyInsurance.cyber_carrier, usd(485_000), usd(478_000)),
        ("EPLI", SpecialtyInsurance.epli_carrier, usd(225_000), usd(245_000)),
        ("TOTAL", "", usd(10_209_000), usd(10_888_500)),
    ]
    for i, row in enumerate(rows, start=1):
        for j, v in enumerate(row):
            table.rows[i].cells[j].text = v

    memo_heading(doc, "Claims Profile")
    paragraph(doc, f"Total claims (5 years): {SpecialtyInsurance.aggregated_claims_5yr}.", indent=0)
    paragraph(doc, f"Aggregated paid indemnity: {usd(SpecialtyInsurance.aggregated_claim_paid_5yr)}.", indent=0)
    paragraph(doc, "Significant open reserves: Vega wrongful-death ($4.2M, fully covered by Liberty Mutual GL); Cabrera FLSA action ($750K reserve, sub-cap structure; covered by Aurora's reps + warranties insurance via the Polaris acquisition).", indent=0)
    paragraph(doc, "Loss ratio (5-year aggregate): 23% — significantly favorable to industry typical 35-45%.", indent=0)

    memo_heading(doc, "Recommendations")
    paragraph(doc, "1. Bind all expiring incumbent carriers at the quoted premiums.", indent=0)
    paragraph(doc, "2. Increase property deductibles to $250,000 per loss (from $100,000) to capture an additional 1.5-2.0% premium reduction. Aurora is well-positioned to absorb deductibles given the favorable loss history.", indent=0)
    paragraph(doc, "3. Add purpose-built earthquake coverage for the California sites (Hayward, Riverside) at attaching limits — quote received: $310K incremental.", indent=0)
    paragraph(doc, "4. Initiate market check on cyber renewal in 2027; current market is softening for cyber and Aurora may benefit from competitive bidding.", indent=0)

    paragraph(doc, "/s/ Yui M. Nakamura", indent=0, italic=True)
    paragraph(doc, "Yui M. Nakamura, Account Manager — Marsh USA", indent=0, bold=True)

    doc.save(str(output_path))


def gen_actuarial_review(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "ACTUARIAL LOSS RESERVE REVIEW", size=13)
    subtitle(doc, f"{Aurora.legal_name} — P&C Captive Reserve Adequacy")
    subtitle(doc, "Independent Review — Milliman Actuarial Services")
    subtitle(doc, f"Date: {date_long(date(2026, 4, 16))}")

    memo_heading(doc, "Engagement Scope")
    paragraph(
        doc,
        "Milliman Actuarial Services has been engaged by Aurora Risk "
        "Management to perform an independent review of loss reserves "
        "held in the Aurora Captive Insurance Company (Cayman). The "
        "review covers reserves for general liability, workers' "
        "compensation, and auto liability claims as of December 31, 2025.",
        align="justify",
    )

    memo_heading(doc, "Reserve Adequacy Conclusion")
    paragraph(doc, "OVERALL: ADEQUATE. Carried reserves of $14.85M as of December 31, 2025 fall within the actuarial central estimate range of $14.20M to $15.40M. Carried reserve is at the 52nd percentile of the actuarial estimate distribution.", indent=0, bold=True)

    memo_heading(doc, "By-Line Conclusions")
    paragraph(doc, "General Liability — ADEQUATE. Carried $4.2M; central estimate range $3.9M-$4.4M. Adequate.", indent=0)
    paragraph(doc, "Workers' Compensation — ADEQUATE BUT LOWER END. Carried $8.6M; central estimate $8.4M-$9.7M. Carried at 18th percentile; recommend strengthening to mid-range. Vega wrongful-death claim drives the higher end.", indent=0)
    paragraph(doc, "Auto Liability — ADEQUATE. Carried $2.05M; central estimate $1.9M-$2.3M. Adequate.", indent=0)

    memo_heading(doc, "Methodology")
    paragraph(doc, "Standard actuarial methods applied: chain-ladder development, Bornhuetter-Ferguson, and frequency-severity. Loss data: 10 years of paid + reported losses by accident year. Tail factors: industry benchmark with adjustment for Aurora's mix.", indent=0)
    paragraph(doc, "Discount rate: 4.5% (5-year Treasury yield + 100bp); reserves shown on a discounted basis as held in the captive. Aurora's audited financial statements report the same on a discounted basis per ASC 944.", indent=0)

    memo_heading(doc, "Sensitivity Analysis")
    paragraph(doc, "Stress test 1 (adverse loss development on Vega claim from $4.2M reserve to $7.5M settlement): incremental reserve need $3.3M. Captive surplus of $24M provides adequate coverage.", indent=0)
    paragraph(doc, "Stress test 2 (FLSA collective certification with adverse jury award above $2.5M): not within scope of this review (handled outside captive via reps + warranties insurance).", indent=0)
    paragraph(doc, "Stress test 3 (industry-wide 15% adverse development): incremental reserve need $2.2M. Captive surplus adequate.", indent=0)

    memo_heading(doc, "Recommendations")
    paragraph(doc, "1. Strengthen workers' compensation reserve by $0.5M to bring carrying to mid-range of central estimate.", indent=0)
    paragraph(doc, "2. Continue quarterly claims review with focus on the Vega claim's litigation trajectory.", indent=0)
    paragraph(doc, "3. Annual reserve review continues per current cadence; mid-year assessment if material claim development occurs.", indent=0)

    paragraph(doc, "/s/ Caroline T. Beaumont, FCAS, MAAA", indent=0, italic=True)
    paragraph(doc, "Caroline T. Beaumont, Principal & Consulting Actuary", indent=0, bold=True)
    paragraph(doc, "Milliman Actuarial Services | Atlanta, GA", indent=0)

    doc.save(str(output_path))


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

DOCUMENTS = [
    ("01_Property_Statement_of_Values.xlsx", gen_property_schedule),
    ("02_5_Year_Claims_Register.xlsx", gen_claims_register),
    ("03_Renewal_Strategy_Memo.docx", gen_renewal_strategy_memo),
    ("04_Actuarial_Loss_Reserve_Review.docx", gen_actuarial_review),
]


def generate_all(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, gen_fn in DOCUMENTS:
        p = output_dir / filename
        gen_fn(p)
        paths.append(p)
    return paths
