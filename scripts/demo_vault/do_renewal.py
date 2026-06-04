"""Matter 5 — Aurora FY2027 Directors & Officers Liability Renewal."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import docx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .facts import Aurora, DoRenewal, date_long, usd
from .styles import (
    add_page_numbers,
    configure_document,
    memo_heading,
    paragraph,
    subtitle,
    title,
)


def gen_renewal_recommendation_memo(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "D&O LIABILITY RENEWAL RECOMMENDATION", size=14)
    subtitle(doc, f"{DoRenewal.matter_name}")
    subtitle(doc, f"Renewal period: {DoRenewal.renewal_period}")
    subtitle(doc, f"Prepared by: {DoRenewal.broker_firm} for Aurora Audit Committee")

    memo_heading(doc, "1. Recommendation")
    paragraph(
        doc,
        f"Marsh USA, Inc. recommends renewal of Aurora's Directors & "
        f"Officers Liability program at a total tower limit of "
        f"{usd(DoRenewal.total_tower_limit)} for the policy period "
        f"{DoRenewal.renewal_period}, at a total premium of "
        f"{usd(DoRenewal.total_premium)} (a 3.0% rate increase from the "
        f"expiring program reflecting market-wide D&O hardening, "
        f"partially offset by Aurora's favorable claims experience and "
        f"strong governance practices).",
        align="justify",
    )

    memo_heading(doc, "2. Coverage Tower")
    table = doc.add_table(rows=5, cols=4)
    table.style = "Light Grid Accent 1"
    table.rows[0].cells[0].text = "Layer"
    table.rows[0].cells[1].text = "Carrier"
    table.rows[0].cells[2].text = "Limit / Attachment"
    table.rows[0].cells[3].text = "Premium"
    rows = [
        ("Primary D&O", DoRenewal.primary_carrier, f"{usd(DoRenewal.primary_limit_usd)} / $0", usd(DoRenewal.primary_premium_renewal_quoted)),
        ("Excess Layer 1", DoRenewal.excess_layer_1_carrier, f"{usd(DoRenewal.excess_layer_1_limit)} xs {usd(DoRenewal.excess_layer_1_attachment)}", usd(DoRenewal.excess_layer_1_premium)),
        ("Excess Layer 2", DoRenewal.excess_layer_2_carrier, f"{usd(DoRenewal.excess_layer_2_limit)} xs {usd(DoRenewal.excess_layer_2_attachment)}", usd(DoRenewal.excess_layer_2_premium)),
        ("Side A DIC", DoRenewal.side_a_carrier, f"{usd(DoRenewal.side_a_limit)} (DIC over the entire ABC tower)", usd(DoRenewal.side_a_premium)),
    ]
    for i, row in enumerate(rows, start=1):
        for j, v in enumerate(row):
            table.rows[i].cells[j].text = v

    memo_heading(doc, "3. Year-Over-Year Comparison")
    yoy_table = doc.add_table(rows=4, cols=3)
    yoy_table.style = "Light Grid Accent 1"
    yoy_table.rows[0].cells[0].text = "Item"
    yoy_table.rows[0].cells[1].text = "Expiring (FY2026)"
    yoy_table.rows[0].cells[2].text = "Renewal Quoted (FY2027)"
    yoy_rows = [
        ("Total tower limit", usd(DoRenewal.total_tower_limit), usd(DoRenewal.total_tower_limit)),
        ("Total premium", usd(1_117_500), usd(DoRenewal.total_premium)),
        ("Year-over-year change", "—", "+3.0%"),
    ]
    for i, row in enumerate(yoy_rows, start=1):
        for j, v in enumerate(row):
            yoy_table.rows[i].cells[j].text = v

    memo_heading(doc, "4. Aurora-Specific Risk Profile")
    paragraph(doc, f"1. Headcount: {DoRenewal.employee_count:,} (US: ~7,850; Mexico/LatAm: ~3,200; Asia-Pacific: ~350).", indent=0)
    paragraph(doc, "2. Privately held, but maintains S&P-style internal governance (independent board majority, Audit Committee with all independents, compensation committee with independents).", indent=0)
    paragraph(doc, f"3. Pending securities litigation: {DoRenewal.pending_securities_litigation}.", indent=0)
    paragraph(doc, f"4. Recent loss runs: {DoRenewal.expiring_loss_runs_pending} immaterial claims (both withdrawn / closed without indemnity payment) over the 5-year claims-look-back.", indent=0)
    paragraph(doc, f"5. Pro-forma equity value: {DoRenewal.market_cap_estimate}.", indent=0)
    paragraph(doc, "6. Recent corporate activity: pending acquisition of Polaris Materials (Project Triton, $487M, signing May 22, 2026, closing Q3 2026); HR transformation in progress (Project Compass).", indent=0)

    memo_heading(doc, "5. Market Conditions")
    paragraph(
        doc,
        "The D&O market entered 2026 in a moderately hardening cycle "
        "after two years of softening (2023-2024). Aon's 2026 Q1 D&O "
        "Pricing Index was up 4.2% vs 2025; primary placement increases "
        "averaged 3-5% for accounts with clean experience and 8-12% "
        "for accounts with active securities or ESG-related litigation. "
        "Key drivers: increased securities-class-action filings (up "
        "8% YoY 2025); rising defense costs (Cravath / Sullivan & "
        "Cromwell hourly rates exceeding $2,400 for senior partners); "
        "expanding scope of derivative claims (ESG-related fiduciary "
        "duty actions). Aurora's quoted 3.0% renewal increase is "
        "favorable relative to peer benchmarks for similarly-situated "
        "private companies of comparable scale.",
        align="justify",
    )

    memo_heading(doc, "6. Side A DIC — Importance for Aurora")
    paragraph(
        doc,
        f"The Side A DIC tower of {usd(DoRenewal.side_a_limit)} is "
        f"recommended in addition to the ABC tower for two reasons: "
        f"(a) protection of individual directors and officers in "
        f"scenarios where Aurora cannot indemnify (e.g., insolvency or "
        f"derivative-action carve-outs); (b) signaling to attract and "
        f"retain top-tier independent directors. Side A coverage has "
        f"become standard for institutional-quality private companies; "
        f"absence would raise questions in director recruitment.",
        align="justify",
    )

    memo_heading(doc, "7. Coverage Enhancements Recommended for FY2027")
    paragraph(doc, "1. Expand definition of \"Loss\" to include investigative costs and pre-claim consultation expenses.", indent=0)
    paragraph(doc, "2. Add affirmative ESG / climate-disclosure coverage clarification (responding to recent SEC enforcement trends).", indent=0)
    paragraph(doc, "3. Increase \"Order of Payments\" priority of Side A coverage to support DIC structure.", indent=0)
    paragraph(doc, "4. Confirm M&A bumper coverage for the Polaris transaction (definitions and conditions for run-off coverage of the target's pre-closing legacy reps and warranties).", indent=0)

    memo_heading(doc, "8. Audit Committee Approvals Requested")
    paragraph(doc, "1. Approval to bind D&O renewal at the recommended tower limits and premium.", indent=0)
    paragraph(doc, "2. Approval to maintain primary retention at $2.5M each loss.", indent=0)
    paragraph(doc, "3. Authorization for CFO to execute the renewal documentation by April 25, 2026 (binding deadline).", indent=0)

    paragraph(doc, "\n/s/ Kenneth A. Pellegrino", indent=0, italic=True)
    paragraph(doc, f"{DoRenewal.broker_lead}", indent=0, bold=True)
    paragraph(doc, "Senior Vice President | Marsh USA, Inc.", indent=0)
    paragraph(doc, f"For: {Aurora.legal_name}", indent=0)

    doc.save(str(output_path))


def gen_application(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "RENEWAL APPLICATION FOR D&O INSURANCE", size=14)
    subtitle(doc, f"Aurora Holdings, Inc. — FY2027 Renewal")
    subtitle(doc, f"Submitted to: D&O markets via {DoRenewal.broker_firm}")

    memo_heading(doc, "Section 1 — Applicant Information")
    table = doc.add_table(rows=8, cols=2)
    table.style = "Light Grid Accent 1"
    rows = [
        ("Legal name of applicant", Aurora.legal_name),
        ("State of incorporation", Aurora.formation_state),
        ("Principal place of business", Aurora.hq_address),
        ("EIN", Aurora.ein),
        ("Date of incorporation", "2002"),
        ("Public / private", "Private (no registered securities)"),
        ("Total employees worldwide", f"{DoRenewal.employee_count:,}"),
        ("Industry sector(s)", "Specialty industrial products; commercial real estate; financial services (private credit affiliate)"),
    ]
    for i, (k, v) in enumerate(rows):
        table.rows[i].cells[0].text = k
        table.rows[i].cells[1].text = v

    memo_heading(doc, "Section 2 — Board of Directors")
    paragraph(doc, "Aurora has a 9-member Board of Directors:", indent=0)
    directors = [
        "1. Margaret R. Whitfield — Chairperson, CEO of Aurora Holdings, Inc. (Director since 2018, Chair since 2023)",
        "2. Robert E. Kingston — Lead Independent Director, retired Chairman of Atlas Industrial Partners (independent; on Board since 2019; serves as Chair of the Compensation Committee)",
        "3. Lin-Mei Chao — Independent Director, former CFO of MapleLeaf Industries, CPA, retired Audit Partner of KPMG (Chair of Audit Committee; on Board since 2020)",
        "4. Andre R. Patel — Independent Director, Managing Director of Centennial Capital Partners (Vice Chair, Investment Committee; on Board since 2021)",
        "5. Dr. Helena O. Mendez — Independent Director, Professor of Operations Management, Wharton School (member of Compensation Committee, on Board since 2022)",
        "6. Joseph T. Anderson — Independent Director, former Vice Chairman of Industrial Holdings Group (member of Audit Committee, on Board since 2022)",
        "7. Vincent O. Achebe — Chief Human Resources Officer of Aurora; non-voting officer-director (since 2024)",
        "8. David A. Reyes — Chief Financial Officer of Aurora; non-voting officer-director (since 2025)",
        "9. Olivia P. Whitfield-Carrera — Family-Member Director (representing the founding family's preferred interests; on Board since 2018)",
    ]
    for d in directors:
        paragraph(doc, d, indent=0)

    memo_heading(doc, "Section 3 — Officer Roster (Senior Officers Subject to Coverage)")
    officers = [
        f"CEO: {Aurora.ceo_name}",
        f"CFO: {Aurora.cfo_name}",
        f"COO: {Aurora.coo_name}",
        f"CHRO: Vincent O. Achebe",
        f"General Counsel & Corporate Secretary: {Aurora.gc_name}",
        f"Treasurer: {Aurora.treasurer_name}",
        f"Chief Audit Executive: {Aurora.chief_audit_executive}",
        f"VP Strategic Development: Daniel K. Ortega",
        f"VP Sales Operations: Various (across business units)",
        f"All Aurora subsidiary officers (officer-directors of Aurora Holdings Africa, Aurora Industrial Properties II, etc.)",
    ]
    for o in officers:
        paragraph(doc, o, indent=0)

    memo_heading(doc, "Section 4 — Financial Information")
    paragraph(doc, "Aurora's most recently audited financial statements are attached as Schedule A.", indent=0)
    paragraph(doc, "FY2025 revenue: $4.92 billion.", indent=0)
    paragraph(doc, "FY2025 EBITDA: $812 million.", indent=0)
    paragraph(doc, "Total assets (12/31/2025): $5.78 billion.", indent=0)
    paragraph(doc, "Total long-term debt (12/31/2025): $1.65 billion.", indent=0)
    paragraph(doc, "Pro-forma equity value: ~$4.8 billion (most recent third-party valuation, dated October 2025; Lazard).", indent=0)

    memo_heading(doc, "Section 5 — Claims and Litigation History (5-Year Look-Back)")
    paragraph(doc, "Aurora answers the following standard questions:", indent=0)
    paragraph(doc, "1. Securities class actions filed: 0", indent=0)
    paragraph(doc, "2. Derivative actions filed: 0", indent=0)
    paragraph(doc, "3. Books-and-records demands received: 1 (December 2024, withdrawn after Aurora produced requested information)", indent=0)
    paragraph(doc, "4. SEC investigations: 0", indent=0)
    paragraph(doc, "5. State Attorney General investigations: 0", indent=0)
    paragraph(doc, "6. Internal investigations involving senior officers: 0", indent=0)
    paragraph(doc, "7. Material litigation involving the Company (other than routine commercial): 2 (both at subsidiary level — Cabrera v. Polaris Materials, FLSA collective action; Vega wrongful death — both arising from the Polaris acquisition target)", indent=0)
    paragraph(doc, "8. Restatements of financial statements: 0", indent=0)

    memo_heading(doc, "Section 6 — Material Recent Events")
    paragraph(doc, "1. Pending acquisition of Polaris Materials, Inc. ($487M, expected close Q3 2026). Run-off coverage to be requested for Polaris pre-closing exposures.", indent=0)
    paragraph(doc, "2. HR transformation program (Project Compass) underway.", indent=0)
    paragraph(doc, "3. Lakeside Industrial Park Phase II development underway (Aurora Industrial Properties II, LLC).", indent=0)

    memo_heading(doc, "Section 7 — Governance Practices")
    paragraph(doc, "1. Board independence: 5 of 9 directors are independent (Lin-Mei Chao, Robert E. Kingston, Andre R. Patel, Helena O. Mendez, Joseph T. Anderson).", indent=0)
    paragraph(doc, "2. Lead Independent Director: Robert E. Kingston (no executive separation; the lead-independent role is in lieu of separating Chair and CEO, which Aurora retains in single-person form per founding family preference).", indent=0)
    paragraph(doc, "3. Audit Committee independence: 100% (Lin-Mei Chao chair; Joseph T. Anderson; Andre R. Patel).", indent=0)
    paragraph(doc, "4. Compensation Committee independence: 100% (Robert E. Kingston chair; Helena O. Mendez; Andre R. Patel).", indent=0)
    paragraph(doc, "5. Whistleblower hotline: NAVEX EthicsPoint, third-party-administered. 2025 reports: 14, all investigated and closed.", indent=0)
    paragraph(doc, "6. Code of Business Conduct: most recent annual recertification 100% completion among officers; 99.6% completion firm-wide.", indent=0)

    paragraph(doc, "\n/s/ David A. Reyes", indent=0, italic=True)
    paragraph(doc, f"{Aurora.cfo_name}, Chief Financial Officer", indent=0, bold=True)
    paragraph(doc, f"{Aurora.legal_name} | {date_long(date(2026, 3, 14))}", indent=0)

    doc.save(str(output_path))


def gen_loss_run_summary(output_path: Path) -> None:
    """Loss run summary — XLSX showing 5-year claims experience."""
    wb = Workbook()
    ws = wb.active
    ws.title = "5-Year Loss Runs"

    ws.merge_cells("A1:H1")
    c = ws.cell(row=1, column=1, value="AURORA HOLDINGS — D&O LOSS RUNS (5-YEAR LOOK-BACK)")
    c.font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    c.alignment = Alignment(horizontal="center")

    ws.merge_cells("A2:H2")
    ws.cell(row=2, column=1, value="Per loss run reports from primary D&O carriers — January 1, 2021 through December 31, 2025").font = Font(name="Calibri", size=10, italic=True)
    ws.cell(row=2, column=1).alignment = Alignment(horizontal="center")

    headers = ["Claim ID", "Date Reported", "Status", "Claim Type", "Claimant", "Description", "Indemnity Paid", "Defense Costs"]
    HDR_FILL = PatternFill("solid", fgColor="1F4E78")
    HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    for col, h in enumerate(headers, start=1):
        cell = ws.cell(row=4, column=col, value=h)
        cell.font = HDR
        cell.fill = HDR_FILL
        cell.alignment = Alignment(horizontal="center", wrap_text=True)

    rows = [
        ("CHU-0429-2024", "2024-12-08", "Closed (no payment)", "Books-and-Records Demand", "Activist short-seller", "Section 220 books-and-records demand alleging misleading statements about specialty chemicals operations performance. Withdrawn after Aurora produced requested information.", 0, 24_500),
        ("CHU-0387-2023", "2023-08-22", "Closed (settled within retention)", "Employment Practices (subsidiary level)", "Former Aurora employee (terminated 2023)", "Wrongful termination claim; settled at $185K, fully within Aurora's $250K retention; no D&O implication.", 185_000, 42_000),
    ]
    for i, row in enumerate(rows, start=5):
        for j, v in enumerate(row, start=1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.font = Font(name="Calibri", size=10)
            if j in (7, 8):
                cell.number_format = '"$"#,##0'

    summary_row = 5 + len(rows) + 2
    ws.cell(row=summary_row, column=1, value="Summary Metrics").font = Font(name="Calibri", size=11, bold=True)
    ws.cell(row=summary_row + 1, column=1, value="Total claims reported (5 years)").font = Font(name="Calibri", size=10)
    ws.cell(row=summary_row + 1, column=2, value=2)
    ws.cell(row=summary_row + 2, column=1, value="Aggregate D&O claim payments (above retention)").font = Font(name="Calibri", size=10)
    ws.cell(row=summary_row + 2, column=2, value=0).number_format = '"$"#,##0'
    ws.cell(row=summary_row + 3, column=1, value="Aggregate claim payments (within retention)").font = Font(name="Calibri", size=10)
    ws.cell(row=summary_row + 3, column=2, value=185_000 + 24_500 + 42_000).number_format = '"$"#,##0'
    ws.cell(row=summary_row + 4, column=1, value="Underwriting take-away").font = Font(name="Calibri", size=10, bold=True)
    ws.cell(row=summary_row + 4, column=2, value="Excellent claims experience; carriers cite Aurora as preferred D&O risk").font = Font(name="Calibri", size=10, italic=True)

    widths = [16, 14, 20, 26, 26, 60, 16, 16]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "B5"

    wb.save(str(output_path))


def gen_market_quotes_comparison(output_path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Market Quotes — Side by Side"

    ws.merge_cells("A1:E1")
    c = ws.cell(row=1, column=1, value="MARKET QUOTES COMPARISON — D&O TOWER FY2027 RENEWAL")
    c.font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    c.alignment = Alignment(horizontal="center")

    HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    HDR_FILL = PatternFill("solid", fgColor="1F4E78")
    LBL = Font(name="Calibri", size=11, bold=True)
    BODY = Font(name="Calibri", size=10)

    headers = ["Layer", "Carrier (Quoted)", "Limit", "Premium", "Notes"]
    for col, h in enumerate(headers, start=1):
        cell = ws.cell(row=3, column=col, value=h)
        cell.font = HDR
        cell.fill = HDR_FILL
        cell.alignment = Alignment(horizontal="center")

    quotes = [
        ("Primary D&O", DoRenewal.primary_carrier, usd(DoRenewal.primary_limit_usd), usd(DoRenewal.primary_premium_renewal_quoted), "RECOMMENDED — incumbent; +3.0% YoY; favorable terms (Side A priority enhancement, $2.5M retention, 5-year tail)"),
        ("Primary D&O — Alternative #1", "Liberty Mutual Insurance Co.", usd(25_000_000), usd(528_000), "+8.3% YoY; declined; would require new carrier relationship at no premium advantage"),
        ("Primary D&O — Alternative #2", "Travelers Casualty & Surety Co.", usd(25_000_000), usd(518_500), "+6.4% YoY; competitive but Travelers' coverage form has narrower investigative cost coverage"),
        ("Excess Layer 1", DoRenewal.excess_layer_1_carrier, f"{usd(DoRenewal.excess_layer_1_limit)} xs {usd(DoRenewal.excess_layer_1_attachment)}", usd(DoRenewal.excess_layer_1_premium), "RECOMMENDED — incumbent; flat year-over-year"),
        ("Excess Layer 1 — Alternative", "Zurich North America", f"{usd(25_000_000)} xs $25M", usd(232_000), "+6.2% from incumbent quote"),
        ("Excess Layer 2", DoRenewal.excess_layer_2_carrier, f"{usd(DoRenewal.excess_layer_2_limit)} xs {usd(DoRenewal.excess_layer_2_attachment)}", usd(DoRenewal.excess_layer_2_premium), "RECOMMENDED — incumbent; flat YoY"),
        ("Side A DIC", DoRenewal.side_a_carrier, usd(DoRenewal.side_a_limit), usd(DoRenewal.side_a_premium), "RECOMMENDED — Marsh-managed multi-carrier syndicate; +2.0% YoY"),
    ]
    for i, row in enumerate(quotes, start=4):
        for j, v in enumerate(row, start=1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.font = BODY
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if "RECOMMENDED" in str(v):
                cell.fill = PatternFill("solid", fgColor="C5E0B4")

    widths = [22, 32, 32, 14, 60]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A4"

    wb.save(str(output_path))


def gen_audit_committee_briefing(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "AUDIT COMMITTEE BRIEFING — D&O RENEWAL", size=14)
    subtitle(doc, f"Aurora Holdings, Inc. — FY2027 Renewal Cycle")
    subtitle(doc, f"Briefing date: April 22, 2026")

    paragraph(doc, "EXECUTIVE SUMMARY", indent=0, bold=True)
    paragraph(
        doc,
        f"Marsh USA recommends renewing the D&O program at "
        f"{usd(DoRenewal.total_tower_limit)} total limit / "
        f"{usd(DoRenewal.total_premium)} total premium, a 3.0% rate "
        f"increase over expiring. Recommendation reflects (a) Aurora's "
        f"clean claims experience; (b) strong governance practices; "
        f"(c) market-wide hardening cycle averaging 4-5%; (d) coverage "
        f"enhancements negotiated this cycle. All four carriers in the "
        f"current tower have offered to renew on competitive terms.",
        align="justify",
    )

    memo_heading(doc, "Action Required")
    paragraph(doc, "1. Review and approve the recommended renewal structure.", indent=0)
    paragraph(doc, "2. Authorize CFO to execute the binding documentation by April 25, 2026 (binder deadline).", indent=0)
    paragraph(doc, "3. Confirm Polaris run-off coverage parameters (Aurora's PDOC layer to extend to Polaris pre-acquisition exposures for 6-year tail).", indent=0)

    memo_heading(doc, "Key Decisions Embedded in the Recommendation")
    paragraph(doc, "1. Maintain incumbent primary carrier (Chubb) — relationship continuity outweighs marginal pricing alternatives.", indent=0)
    paragraph(doc, "2. Maintain $2.5M primary retention — appropriate for Aurora's risk profile; market is willing to drop to $1.5M but at additional ~7% premium.", indent=0)
    paragraph(doc, "3. Side A DIC — maintain $50M layer; supports DIC tower structure and director recruitment.", indent=0)
    paragraph(doc, "4. M&A bumper coverage for Polaris — confirmed available at no incremental premium for the deal's 6-year run-off; trigger conditions standard.", indent=0)

    paragraph(doc, "/s/ Kenneth A. Pellegrino", indent=0, italic=True)
    paragraph(doc, f"{DoRenewal.broker_lead}", indent=0, bold=True)
    paragraph(doc, f"{DoRenewal.broker_firm}", indent=0)

    doc.save(str(output_path))


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

DOCUMENTS = [
    ("01_Renewal_Recommendation_Memo.docx", gen_renewal_recommendation_memo),
    ("02_Renewal_Application.docx", gen_application),
    ("03_5_Year_Loss_Runs.xlsx", gen_loss_run_summary),
    ("04_Market_Quotes_Comparison.xlsx", gen_market_quotes_comparison),
    ("05_Audit_Committee_Briefing.docx", gen_audit_committee_briefing),
]


def generate_all(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, gen_fn in DOCUMENTS:
        p = output_dir / filename
        gen_fn(p)
        paths.append(p)
    return paths
