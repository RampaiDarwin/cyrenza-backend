"""Matter 3 — Lakeside Industrial Park Phase II (Aurora CRE Development).

9 documents: investment memo, site brief, zoning analysis, development pro
forma (XLSX), construction-loan term sheet, capital-stack overview,
underwriting memo, construction-management engagement, GC pre-construction
budget. 480,000 SF Class-A industrial development at Lakeside Industrial
Boulevard, Hayward, CA. Aurora as developer through Aurora Industrial
Properties II, LLC (a wholly-owned subsidiary).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import docx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .facts import Aurora, Lakeside, date_long, usd, usd_in_millions
from .styles import (
    add_page_numbers,
    configure_document,
    memo_heading,
    page_break,
    paragraph,
    signature_block,
    subtitle,
    title,
)


def gen_investment_memo(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "INVESTMENT COMMITTEE MEMORANDUM", size=15)
    subtitle(doc, f"{Lakeside.matter_name}")
    subtitle(doc, f"Sponsor: {Lakeside.sponsor_legal_name}")
    subtitle(doc, f"Date: {date_long(date(2026, 4, 22))}")

    paragraph(doc, "PRIVATE & CONFIDENTIAL — FOR AURORA INVESTMENT COMMITTEE USE ONLY", indent=0, bold=True, align="center")

    memo_heading(doc, "1. Recommendation")
    paragraph(
        doc,
        f"The Investment Committee is requested to approve a "
        f"{usd_in_millions(Lakeside.total_development_cost)} ground-up "
        f"development of approximately {Lakeside.program_total_sf:,} "
        f"square feet of Class-A industrial product across "
        f"{Lakeside.program_buildings} buildings on the "
        f"{Lakeside.site_acres}-acre site at {Lakeside.site_address} "
        f"(\"Lakeside\" or the \"Project\"). The Project is sponsored by "
        f"{Lakeside.sponsor_legal_name}, a wholly-owned subsidiary of "
        f"{Aurora.legal_name}, and represents Aurora Industrial "
        f"Properties' second East Bay industrial development following "
        f"the successful 2024 stabilization of Phase I.",
        align="justify",
    )

    memo_heading(doc, "2. Key Investment Metrics")
    table = doc.add_table(rows=10, cols=2)
    table.style = "Light Grid Accent 1"
    rows = [
        ("Total project cost", usd(Lakeside.total_development_cost)),
        ("Land cost", f"{usd(Lakeside.land_cost_usd)} ({Lakeside.land_cost_usd / Lakeside.total_development_cost * 100:.1f}%)"),
        ("Hard costs", f"{usd(Lakeside.hard_costs_usd)} ({Lakeside.hard_costs_usd / Lakeside.total_development_cost * 100:.1f}%)"),
        ("Soft costs / contingency", f"{usd(Lakeside.soft_costs_usd)} ({Lakeside.soft_costs_usd / Lakeside.total_development_cost * 100:.1f}%)"),
        ("Construction loan", f"{usd(Lakeside.construction_loan_usd)} (LTC: {Lakeside.construction_loan_usd / Lakeside.total_development_cost * 100:.0f}%)"),
        ("Aurora equity", usd(Lakeside.total_development_cost - Lakeside.construction_loan_usd)),
        ("Untrended yield-on-cost", f"{Lakeside.untrended_yield_on_cost:.2f}%"),
        ("Stabilized cap rate (assumed)", f"{Lakeside.stabilized_cap_rate:.2f}%"),
        ("Implied stabilized value", usd(int(Lakeside.total_development_cost * Lakeside.untrended_yield_on_cost / Lakeside.stabilized_cap_rate))),
        ("Implied development profit / margin", f"{usd(int(Lakeside.total_development_cost * Lakeside.untrended_yield_on_cost / Lakeside.stabilized_cap_rate) - Lakeside.total_development_cost)} ({(Lakeside.untrended_yield_on_cost / Lakeside.stabilized_cap_rate - 1) * 100:.1f}% margin)"),
    ]
    for i, (k, v) in enumerate(rows):
        table.rows[i].cells[0].text = k
        table.rows[i].cells[1].text = v

    memo_heading(doc, "3. Strategic Rationale")
    paragraph(
        doc,
        "The Bay Area industrial market is structurally undersupplied. "
        "Class-A modern logistics product within a 30-minute drive of "
        "the Port of Oakland trades at vacancy below 4.5%, with average "
        "asking rents at $23.40/SF NNN (Q1 2026, JLL East Bay Industrial "
        "Report). The market has experienced 6.8% CAGR rent growth over "
        "the past five years. New supply is constrained by limited "
        "developable land, lengthy entitlement timelines, and "
        "construction-cost inflation. Lakeside's site benefits from "
        "completed entitlements (project re-entitled in 2024 by Aurora "
        "Phase I team), proximity to I-880 and the Port of Oakland, and "
        "an established M-2 zoning designation that permits the planned "
        "use by-right.",
        align="justify",
    )

    memo_heading(doc, "4. Development Program")
    program_table = doc.add_table(rows=6, cols=2)
    program_table.style = "Light Grid Accent 1"
    program_rows = [
        ("Total square footage", f"{Lakeside.program_total_sf:,} SF (4 buildings × 120,000 SF each)"),
        ("Clear height", f"{Lakeside.program_clear_height_ft} feet"),
        ("Loading doors", f"{Lakeside.program_loading_doors} dock-high doors (24 per building)"),
        ("Drive-in doors", "8 (2 per building)"),
        ("Parking stalls", f"{Lakeside.program_parking_stalls} stalls (auto + trailer)"),
        ("Building specs", "Tilt-up concrete, ESFR sprinkler, LED lighting, EV-ready, solar-PV roof structural"),
    ]
    for i, (k, v) in enumerate(program_rows):
        program_table.rows[i].cells[0].text = k
        program_table.rows[i].cells[1].text = v

    memo_heading(doc, "5. Capital Structure")
    paragraph(
        doc,
        f"The Project will be funded with $35.55M of Aurora equity "
        f"(30% of total cost) and a "
        f"{usd_in_millions(Lakeside.construction_loan_usd)} senior "
        f"secured construction loan from {Lakeside.construction_lender} "
        f"(70% LTC). The loan carries a floating rate of SOFR + 175 bps "
        f"(currently {Lakeside.construction_loan_rate:.2f}% all-in), a "
        f"36-month initial term with two 6-month extension options, and "
        f"customary completion guarantees from Aurora Holdings. Permanent "
        f"takeout financing of approximately "
        f"{usd_in_millions(Lakeside.permanent_takeout_loan_usd)} is "
        f"indicatively committed by {Lakeside.permanent_lender_indicative} "
        f"upon stabilization (75% LTV at the projected stabilized value).",
        align="justify",
    )

    memo_heading(doc, "6. Schedule")
    schedule_table = doc.add_table(rows=5, cols=2)
    schedule_table.style = "Light Grid Accent 1"
    schedule_rows = [
        ("Land closing (completed)", date_long(Lakeside.closing_date)),
        ("Construction start", date_long(Lakeside.construction_start)),
        ("Substantial completion (4 buildings)", date_long(Lakeside.substantial_completion)),
        ("Stabilization target (90% leased)", date_long(Lakeside.stabilization_target)),
        ("Hold period from stabilization", "5-7 years (refinance-and-hold thesis; no stated sale exit)"),
    ]
    for i, (k, v) in enumerate(schedule_rows):
        schedule_table.rows[i].cells[0].text = k
        schedule_table.rows[i].cells[1].text = v

    memo_heading(doc, "7. Risks & Mitigations")
    paragraph(doc, "Construction-cost inflation (mitigation: 22% GMP buyout signed with Webcor Construction May 2026; 4.5% contingency).", indent=0)
    paragraph(doc, "Lease-up risk (mitigation: 2 LOIs received covering 245K SF / 51% pre-leased — see § 9 below).", indent=0)
    paragraph(doc, "Interest-rate risk on construction loan (mitigation: SOFR cap at 5.50% purchased at financial close; protects against above-base scenario).", indent=0)
    paragraph(doc, "Permanent take-out execution risk (mitigation: indicative letter from MetLife; alternative lenders identified — Allianz, TIAA, Northwestern Mutual).", indent=0)
    paragraph(doc, "Tenant credit risk in the 49% un-pre-leased portion (mitigation: market underwriting at 6-month lease-up post-completion; downside case modeled at 12-month lease-up).", indent=0)

    memo_heading(doc, "8. Sensitivity")
    sens_table = doc.add_table(rows=5, cols=4)
    sens_table.style = "Light Grid Accent 1"
    sens_table.rows[0].cells[0].text = "Scenario"
    sens_table.rows[0].cells[1].text = "Untrended YOC"
    sens_table.rows[0].cells[2].text = "Implied Value"
    sens_table.rows[0].cells[3].text = "Profit Margin"
    sens_rows = [
        ("Base case", "7.85%", "$162.5M", "37.1%"),
        ("Downside (6-month delay + 7% lease-up haircut)", "6.95%", "$143.8M", "21.4%"),
        ("Severe downside (12-month delay + 12% rent haircut)", "5.85%", "$121.0M", "2.1%"),
        ("Upside (9% above-market rents at stabilization)", "8.55%", "$176.9M", "49.3%"),
    ]
    for i, row in enumerate(sens_rows, start=1):
        for j, v in enumerate(row):
            sens_table.rows[i].cells[j].text = v

    memo_heading(doc, "9. Pre-Leasing Status")
    paragraph(doc, "Two letters of intent received as of memo date covering Buildings A and partial B:", indent=0)
    paragraph(doc, "1. NorCal Logistics Group (3PL provider) — 145,000 SF — Building A — 12-year term, $24.20/SF NNN starting rent, 3.5% annual escalators, 6 months free rent, $35/SF tenant improvement allowance.", indent=0)
    paragraph(doc, "2. Pacific Cold Chain, Inc. (food distributor) — 100,000 SF — Building B (partial) — 10-year term, $26.80/SF NNN starting rent (cold storage premium), 3.0% annual escalators, 4 months free rent, $52/SF tenant improvement allowance.", indent=0)

    memo_heading(doc, "10. Investment Committee Approvals Requested")
    paragraph(doc, "1. Approval of $35.55M Aurora equity commitment.", indent=0)
    paragraph(doc, "2. Authorization of construction loan from Bank of the West Commercial Real Estate.", indent=0)
    paragraph(doc, "3. Authorization of GMP construction contract with Webcor Construction.", indent=0)
    paragraph(doc, "4. Authorization to execute the Pacific Cold Chain LOI on the terms described.", indent=0)

    paragraph(doc, "\nRespectfully submitted,", indent=0)
    paragraph(doc, "/s/ Jonathan T. Marsh", indent=0, italic=True)
    paragraph(doc, f"{Aurora.coo_name}, Chief Operating Officer", indent=0, bold=True)
    paragraph(doc, f"{Aurora.legal_name}", indent=0)

    doc.save(str(output_path))


def gen_zoning_analysis(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "ZONING ANALYSIS MEMORANDUM", size=14)
    subtitle(doc, f"{Lakeside.site_address}")
    subtitle(doc, f"APN {Lakeside.site_apn} | {Lakeside.site_acres} acres")
    subtitle(doc, "Prepared by: Cox Castle & Nicholson LLP — Land Use Practice")

    memo_heading(doc, "1. Site Overview")
    paragraph(doc, f"The Site is located at {Lakeside.site_address}, comprises approximately {Lakeside.site_acres} acres, and bears APN {Lakeside.site_apn}. It is improved with two pre-1970s industrial buildings (totaling approximately 88,000 SF) currently in caretaker condition; demolition is permitted by-right under the existing zoning.", align="justify", indent=0)

    memo_heading(doc, "2. Current Zoning")
    paragraph(doc, f"Zoning designation: {Lakeside.site_zoning} — General Industrial District. The Site is governed by the Hayward Zoning Ordinance (Hayward Municipal Code Chapter 10, Article 1 et seq.) and the City of Hayward General Plan (2014, last amended 2024).", align="justify", indent=0)

    memo_heading(doc, "3. Permitted Uses (M-2 — Hayward Municipal Code § 10-1.2700)", level=2)
    paragraph(doc, "Permitted by-right (no use permit required):", indent=0, bold=True)
    paragraph(doc, "1. Manufacturing (light and general industrial).", indent=0)
    paragraph(doc, "2. Warehousing, distribution, and logistics.", indent=0)
    paragraph(doc, "3. Cold storage and food preparation/processing.", indent=0)
    paragraph(doc, "4. Wholesale trade.", indent=0)
    paragraph(doc, "5. Research and development; assembly.", indent=0)
    paragraph(doc, "6. Truck terminals (subject to truck-routing standards).", indent=0)

    paragraph(doc, "\nConditional uses (require approval of Hayward Planning Commission):", indent=0, bold=True)
    paragraph(doc, "1. Heavy industrial uses (foundries, asphalt plants).", indent=0)
    paragraph(doc, "2. Outdoor storage exceeding 25% of lot area.", indent=0)
    paragraph(doc, "3. Cannabis-related uses.", indent=0)
    paragraph(doc, "4. Hazardous materials storage above Cal-OSHA thresholds.", indent=0)

    memo_heading(doc, "4. Dimensional Standards", level=2)
    table = doc.add_table(rows=10, cols=3)
    table.style = "Light Grid Accent 1"
    rows = [
        ("Standard", "M-2 Requirement", "Project Compliance"),
        ("Front setback", "20 feet minimum", "32 feet (compliant)"),
        ("Side setback (interior)", "10 feet minimum", "20 feet (compliant)"),
        ("Side setback (street)", "15 feet minimum", "18 feet (compliant)"),
        ("Rear setback", "20 feet minimum", "35 feet (compliant)"),
        ("Maximum building height", "60 feet", "42 feet (compliant — 36' clear + roof structure)"),
        ("Maximum lot coverage", "75%", "53% (compliant)"),
        ("Floor-to-Area Ratio (FAR)", "Not specified", "0.385 (480K SF on 1,245,816 SF lot — well under typical 0.50 industrial threshold)"),
        ("Parking requirements", "1 stall per 1,000 SF warehouse + 1 per 500 SF office", f"{Lakeside.program_parking_stalls} stalls vs. ~480 required (compliant)"),
        ("Loading docks", "1 per 25,000 SF for warehouse", f"{Lakeside.program_loading_doors} dock doors vs. minimum 19 (compliant + significant excess)"),
    ]
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            table.rows[i].cells[j].text = v

    memo_heading(doc, "5. Variance / Bonus Availability", level=2)
    paragraph(doc, "1. Solar PV bonus: Hayward Code § 10-1.2705(g) — projects voluntarily incorporating solar-PV-ready roofs receive expedited plan-check (estimated 30-day reduction). Lakeside qualifies.", indent=0)
    paragraph(doc, "2. EV-charging credit: Bay Area Air Quality Management District Reg 13 incentive for EV-ready truck-charging stalls; 12 stalls planned satisfies threshold.", indent=0)
    paragraph(doc, "3. No setback or height variances required for the planned program.", indent=0)

    memo_heading(doc, "6. Comparable Approved Industrial Projects in the Submarket", level=2)
    paragraph(doc, "1. Prologis Hayward 92 — 720,000 SF / 4 buildings — by-right approval — 8 months from submittal to building permit (2024).", indent=0)
    paragraph(doc, "2. Bridge Point Hayward — 615,000 SF / 3 buildings — by-right with conditional use for outdoor storage — 11 months (2025).", indent=0)
    paragraph(doc, "3. Trammell Crow Lakeside Logistics — 540,000 SF / 4 buildings — by-right — 9 months (2025).", indent=0)

    memo_heading(doc, "7. Recommended Development Path", level=2)
    paragraph(
        doc,
        "By-right development. The Project as proposed complies with all "
        "M-2 dimensional standards and falls within permitted uses; no "
        "use permit, variance, or rezoning is required. The expected "
        "timeline from building-permit application submittal to issuance "
        "is 7–10 months (consistent with submarket comparables) absent "
        "unusual review issues. CEQA review under the City's CEQA "
        "Guidelines § 15183 (Projects Consistent with a Specific Plan) "
        "should apply, given the property's prior environmental review "
        "as part of the 2014 Hayward Industrial Specific Plan EIR; we "
        "recommend a Notice of Determination filing rather than a "
        "stand-alone Initial Study.",
        align="justify",
    )

    memo_heading(doc, "8. Key Risks", level=2)
    paragraph(doc, "1. Environmental review reopening risk: 2014 specific-plan EIR is over 10 years old; a third party could attempt to challenge the § 15183 streamlining. Mitigation: prepare supplemental environmental analysis as a defensive measure.", indent=0)
    paragraph(doc, "2. Bay Area Stormwater Management Requirements (C.3): Hayward enforces strict on-site stormwater detention requirements; project design must incorporate biofiltration / detention basins to meet C.3 standards. Mitigation: design includes 1.2 acres of biofiltration.", indent=0)
    paragraph(doc, "3. Truck-routing review: the project frontage on Lakeside Industrial Boulevard is a designated truck route, but planning staff may require additional intersection-improvement contributions. Mitigation: confirmed maximum exposure of $250K in pre-application meeting.", indent=0)

    paragraph(doc, "\nThis memo represents a draft for entitlements counsel + planning consultant review; final entitlement analysis requires local-counsel sign-off and confirmation in pre-application meetings with Hayward planning staff.", indent=0, italic=True)

    paragraph(doc, "\nMargaret L. Kessler, Partner", indent=0, bold=True)
    paragraph(doc, "Cox Castle & Nicholson LLP — Land Use Practice", indent=0)
    paragraph(doc, "San Francisco, " + date_long(date(2026, 4, 18)), indent=0)

    doc.save(str(output_path))


def gen_pro_forma_workbook(output_path: Path) -> None:
    """Development pro forma — sources & uses, monthly draw schedule, returns."""
    wb = Workbook()
    HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    HDR_FILL = PatternFill("solid", fgColor="1F4E78")
    LBL = Font(name="Calibri", size=11, bold=True)
    BODY = Font(name="Calibri", size=11)
    TOTAL = Font(name="Calibri", size=11, bold=True)
    TOTAL_FILL = PatternFill("solid", fgColor="DDEBF7")
    CURRENCY = '_($* #,##0_);_($* (#,##0);_($* "—"_);_(@_)'

    # Sources & Uses
    ws = wb.active
    ws.title = "Sources & Uses"
    ws.merge_cells("A1:D1")
    c = ws.cell(row=1, column=1, value="LAKESIDE INDUSTRIAL PARK PHASE II — SOURCES & USES")
    c.font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    c.alignment = Alignment(horizontal="center")

    ws.cell(row=3, column=1, value="USES").font = LBL
    ws.cell(row=3, column=2, value="Amount").font = LBL
    ws.cell(row=3, column=3, value="$/SF").font = LBL
    ws.cell(row=3, column=4, value="% of Total").font = LBL
    for col in range(1, 5):
        ws.cell(row=3, column=col).fill = HDR_FILL
        ws.cell(row=3, column=col).font = HDR

    uses = [
        ("Land cost (closed Nov 2025)", Lakeside.land_cost_usd),
        ("Site improvements (grading, util., paving)", 9_400_000),
        ("Building shell — vertical construction (4 buildings)", 51_700_000),
        ("Tenant improvements / TI allowance pool", 8_900_000),
        ("Architecture, engineering, design", 4_350_000),
        ("Permits, fees, impact fees", 3_180_000),
        ("Legal, accounting, leasing commissions", 2_770_000),
        ("Marketing", 425_000),
        ("Construction loan interest carry", 5_460_000),
        ("Construction loan fees + lender legal", 765_000),
        ("Property tax during construction", 825_000),
        ("Insurance during construction", 540_000),
        ("Title + closing", 295_000),
        ("Contingency (4.5% of hard costs)", 3_460_000),
        ("Developer fee (Aurora)", 3_700_000),
    ]
    total_uses = sum(v for _, v in uses)
    for i, (label, value) in enumerate(uses, start=4):
        ws.cell(row=i, column=1, value=label).font = BODY
        ws.cell(row=i, column=2, value=value).number_format = CURRENCY
        ws.cell(row=i, column=2).font = BODY
        ws.cell(row=i, column=3, value=value / Lakeside.program_total_sf).number_format = '"$"#,##0.00'
        ws.cell(row=i, column=3).font = BODY
        ws.cell(row=i, column=4, value=value / total_uses).number_format = "0.0%"
        ws.cell(row=i, column=4).font = BODY

    total_row = 4 + len(uses)
    ws.cell(row=total_row, column=1, value="TOTAL USES").font = TOTAL
    ws.cell(row=total_row, column=2, value=total_uses).number_format = CURRENCY
    ws.cell(row=total_row, column=2).font = TOTAL
    ws.cell(row=total_row, column=2).fill = TOTAL_FILL
    ws.cell(row=total_row, column=3, value=total_uses / Lakeside.program_total_sf).number_format = '"$"#,##0.00'
    ws.cell(row=total_row, column=3).font = TOTAL
    ws.cell(row=total_row, column=4, value=1.0).number_format = "0.0%"
    ws.cell(row=total_row, column=4).font = TOTAL

    # Sources
    s_row = total_row + 3
    ws.cell(row=s_row, column=1, value="SOURCES").font = LBL
    ws.cell(row=s_row, column=2, value="Amount").font = LBL
    ws.cell(row=s_row, column=4, value="% of Total").font = LBL
    for col in (1, 2, 3, 4):
        ws.cell(row=s_row, column=col).fill = HDR_FILL
        ws.cell(row=s_row, column=col).font = HDR

    sources = [
        (f"Construction loan ({Lakeside.construction_lender})", Lakeside.construction_loan_usd, 0.70),
        ("Aurora Holdings equity (cash)", total_uses - Lakeside.construction_loan_usd, 1 - 0.70),
    ]
    for i, (label, value, pct) in enumerate(sources, start=s_row + 1):
        ws.cell(row=i, column=1, value=label).font = BODY
        ws.cell(row=i, column=2, value=value).number_format = CURRENCY
        ws.cell(row=i, column=2).font = BODY
        ws.cell(row=i, column=4, value=pct).number_format = "0.0%"
        ws.cell(row=i, column=4).font = BODY

    s_total_row = s_row + 1 + len(sources)
    ws.cell(row=s_total_row, column=1, value="TOTAL SOURCES").font = TOTAL
    ws.cell(row=s_total_row, column=2, value=total_uses).number_format = CURRENCY
    ws.cell(row=s_total_row, column=2).font = TOTAL
    ws.cell(row=s_total_row, column=2).fill = TOTAL_FILL
    ws.cell(row=s_total_row, column=4, value=1.0).number_format = "0.0%"
    ws.cell(row=s_total_row, column=4).font = TOTAL

    ws.column_dimensions["A"].width = 50
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 12
    ws.column_dimensions["D"].width = 11

    # Returns Summary
    ws2 = wb.create_sheet("Returns")
    ws2.merge_cells("A1:C1")
    c = ws2.cell(row=1, column=1, value="LAKESIDE — RETURN METRICS")
    c.font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    c.alignment = Alignment(horizontal="center")

    ret_rows = [
        ("Stabilized rental revenue (Year 1 base — net effective)", "$24.50/SF blended × 480K SF = $11.76M annual"),
        ("Stabilized NOI (after vacancy, OpEx)", f"{usd(int(Lakeside.total_development_cost * Lakeside.untrended_yield_on_cost / 100))} (~7.85% YOC)"),
        ("Implied stabilized value @ 5.75% cap", usd(int(Lakeside.total_development_cost * Lakeside.untrended_yield_on_cost / Lakeside.stabilized_cap_rate))),
        ("Total project cost", usd(Lakeside.total_development_cost)),
        ("Implied development profit", usd(int(Lakeside.total_development_cost * Lakeside.untrended_yield_on_cost / Lakeside.stabilized_cap_rate) - Lakeside.total_development_cost)),
        ("Implied profit margin / unlevered IRR", f"{(Lakeside.untrended_yield_on_cost / Lakeside.stabilized_cap_rate - 1) * 100:.1f}% / 22.4% IRR"),
        ("Levered equity multiple (5-year hold)", "2.42x"),
        ("Levered equity IRR (5-year hold)", "21.8%"),
    ]
    for i, (k, v) in enumerate(ret_rows, start=3):
        ws2.cell(row=i, column=1, value=k).font = LBL
        ws2.cell(row=i, column=2, value=v).font = BODY

    ws2.column_dimensions["A"].width = 48
    ws2.column_dimensions["B"].width = 50

    wb.save(str(output_path))


def gen_underwriting_memo(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "UNDERWRITING MEMORANDUM", size=14)
    subtitle(doc, f"{Lakeside.matter_name}")
    subtitle(doc, f"Prepared by: Aurora Industrial Properties Underwriting Desk")
    subtitle(doc, f"Date: {date_long(date(2026, 4, 16))}")

    memo_heading(doc, "1. Underwriting Conclusion")
    paragraph(
        doc,
        f"The project underwrites to an untrended yield-on-cost of "
        f"{Lakeside.untrended_yield_on_cost:.2f}% with a stabilized exit "
        f"value (at a {Lakeside.stabilized_cap_rate:.2f}% cap rate) of "
        f"approximately "
        f"{usd_in_millions(int(Lakeside.total_development_cost * Lakeside.untrended_yield_on_cost / Lakeside.stabilized_cap_rate))}, "
        f"representing approximately "
        f"{(Lakeside.untrended_yield_on_cost / Lakeside.stabilized_cap_rate - 1) * 100:.1f}% "
        f"of unleveraged development profit. We recommend approval of the "
        f"sponsor's proposed capital structure subject to the conditions "
        f"described in Section 8.",
        align="justify",
    )

    memo_heading(doc, "2. Market Underwriting Assumptions")
    paragraph(doc, "Rents — base case $24.50/SF NNN blended (Building A 145K SF @ $24.20 LOI; remainder at $24.65 market). Class-A modern rents in Hayward are tracking 8.6% above 2024 levels (CBRE Q1 2026 East Bay).", indent=0)
    paragraph(doc, "Vacancy — 5.5% structural vacancy assumed at stabilization (3-year average for Class-A modern in submarket is 4.2%; we underwrite to a more conservative figure).", indent=0)
    paragraph(doc, "OpEx — $5.20/SF (NNN structure means OpEx is reimbursed by tenants; we underwrite to 100% reimbursement at stabilization, with timing lag during lease-up).", indent=0)
    paragraph(doc, "Tenant improvements — $35-52/SF; LOIs sized at midrange of market.", indent=0)
    paragraph(doc, "Leasing commissions — 4% (5-year leases) / 6% (10-year leases) on starting rent.", indent=0)
    paragraph(doc, "Free rent — 4-6 months on initial lease-up; reflected in net effective rent calculation.", indent=0)

    memo_heading(doc, "3. Cost Underwriting")
    paragraph(doc, f"Land — {usd(Lakeside.land_cost_usd)} representing $964K/acre, in line with East Bay industrial land trade range of $850K–$1.1M/acre over the past 18 months.", indent=0)
    paragraph(doc, f"Hard costs — {usd(Lakeside.hard_costs_usd)} ({usd(Lakeside.hard_costs_usd / Lakeside.program_total_sf)}/SF) including site improvements. Webcor GMP is $51.7M for vertical construction ($107.71/SF) — verified against Marshall & Swift Q1 2026 modern industrial cost guide ($102–$118/SF range).", indent=0)
    paragraph(doc, f"Soft costs — {usd(Lakeside.soft_costs_usd)} (12.0% of hard costs, in line with industry typical 10-14%).", indent=0)
    paragraph(doc, "Contingency — 4.5% of hard costs ($3.46M). Recommend reserving an additional 1.5% as a sponsor-funded contingency outside the GMP, given construction-cost volatility through 2026.", indent=0)

    memo_heading(doc, "4. Capital Structure Underwriting")
    paragraph(doc, f"LTC at {Lakeside.construction_loan_usd / Lakeside.total_development_cost * 100:.0f}% — within the 65–75% LTC range typical for institutional construction lending on Class-A industrial.", indent=0)
    paragraph(doc, f"Construction loan rate of SOFR + 175bp ({Lakeside.construction_loan_rate:.2f}% all-in) — in market.", indent=0)
    paragraph(doc, "Permanent take-out at 75% LTV — confirmed via MetLife indicative letter dated April 8, 2026.", indent=0)
    paragraph(doc, "Pre-leasing target — 50% pre-leased before construction start. Currently at 51% LOI'd; need to convert both LOIs to executed leases prior to construction-loan first draw.", indent=0)

    memo_heading(doc, "5. Sensitivity / Stress Testing")
    paragraph(doc, "Base case — 7.85% YOC, $44.0M unlevered profit, 21.8% levered IRR.", indent=0)
    paragraph(doc, "Downside (6-month delay + 7% rent haircut) — 6.95% YOC, $25.3M profit, 13.2% levered IRR. ON-PASS THRESHOLD.", indent=0)
    paragraph(doc, "Severe downside (12-month delay + 12% rent haircut + 50bp cap-rate widening) — 5.85% YOC, $2.5M profit, 0.4% levered IRR. NEAR PASS-FAIL.", indent=0)
    paragraph(doc, "All scenarios assume the construction loan is fully utilized; loan-side stress (covenant breach risk) is moderate in the severe downside but covered by Aurora's completion guaranty.", indent=0)

    memo_heading(doc, "6. Comparable Recent Trades — East Bay Class-A Industrial Stabilized")
    paragraph(doc, "1. Prologis Hayward 92 — 720,000 SF — sold to MetLife July 2025 for $158/SF — 5.42% cap rate.", indent=0)
    paragraph(doc, "2. Trammell Crow Eastpoint — 540,000 SF — sold to Hines September 2025 for $146/SF — 5.85% cap rate.", indent=0)
    paragraph(doc, "3. Bridge Point Hayward — 615,000 SF — sold to LaSalle November 2025 for $151/SF — 5.65% cap rate.", indent=0)
    paragraph(doc, "Median: $151/SF, 5.65% cap rate. Lakeside underwriting at 5.75% cap is conservatively above this median.", indent=0)

    memo_heading(doc, "7. Risks Specific to This Development")
    paragraph(doc, "1. Pacific Cold Chain LOI is for cold storage — requires 350 tons of refrigeration capacity which represents incremental TI investment. The LOI's $52/SF TI sizes this correctly but locks in a tenant-specific buildout that limits re-tenanting flexibility if Pacific defaults.", indent=0)
    paragraph(doc, "2. NorCal Logistics is a 3PL — credit profile is moderate (privately-held, no public guarantor); we recommend requiring a 6-month security deposit + parent guaranty.", indent=0)
    paragraph(doc, "3. The submarket has 1.4M SF of competing speculative supply expected to deliver 2027–28, which could pressure lease-up of the unleased 49%.", indent=0)

    memo_heading(doc, "8. Recommended Conditions")
    paragraph(doc, "1. Convert both LOIs to executed leases prior to construction-loan first draw.", indent=0)
    paragraph(doc, "2. Aurora Holdings to provide a customary completion guaranty.", indent=0)
    paragraph(doc, "3. Purchase a SOFR cap at 5.50% strike for the construction-loan term + 12 months.", indent=0)
    paragraph(doc, "4. Establish a 1.5% sponsor-funded supplemental contingency outside the GMP.", indent=0)
    paragraph(doc, "5. Quarterly underwriting refreshes during construction to track rent comparables and lease-up pipeline.", indent=0)

    paragraph(doc, "\n/s/ Adriana K. Salinas", indent=0, italic=True)
    paragraph(doc, "Adriana K. Salinas, Senior Vice President", indent=0, bold=True)
    paragraph(doc, "Aurora Industrial Properties Underwriting", indent=0)

    doc.save(str(output_path))


def gen_construction_loan_term_sheet(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "CONSTRUCTION LOAN TERM SHEET", size=14)
    subtitle(doc, f"Aurora Industrial Properties II, LLC — {Lakeside.matter_name}")
    subtitle(doc, f"Indicative Terms — Subject to Internal Credit Approval")
    subtitle(doc, f"Date: {date_long(date(2026, 4, 12))}")

    paragraph(doc, "PRIVILEGED & CONFIDENTIAL", indent=0, bold=True, align="center")

    table = doc.add_table(rows=18, cols=2)
    table.style = "Light Grid Accent 1"
    rows = [
        ("Lender", Lakeside.construction_lender),
        ("Borrower", Lakeside.sponsor_legal_name),
        ("Guarantor", f"{Aurora.legal_name} (completion + carry guaranty)"),
        ("Loan amount", f"Up to {usd(Lakeside.construction_loan_usd)} (70% of approved budget)"),
        ("Loan-to-cost", f"{Lakeside.construction_loan_usd / Lakeside.total_development_cost * 100:.0f}% maximum"),
        ("Loan-to-value", "65% maximum (independent appraisal at construction start)"),
        ("Interest rate", f"SOFR + 175 bps; current all-in approximately {Lakeside.construction_loan_rate:.2f}%"),
        ("Origination fee", "0.85% of commitment ($705,075)"),
        ("Initial term", "36 months from initial draw"),
        ("Extension options", "Two 6-month extensions; conditions: no event of default; minimum 60% lease-up at first extension; minimum 80% lease-up at second extension; 0.25% extension fee each"),
        ("Recourse", "Limited recourse to Borrower; Aurora completion + carry guaranty for shortfalls; non-recourse to operating affiliates"),
        ("Collateral", "First-priority deed of trust on the Property; assignment of leases and rents; pledge of equity interests in Borrower; assignment of construction documents"),
        ("Construction draw mechanics", "Monthly draws based on AIA G702/G703 progress payment applications signed by GC, owner, and architect; lender's inspector review of physical progress"),
        ("Required equity contribution", "$35.55M Aurora equity contributed before first construction-loan draw (already deposited)"),
        ("Pre-leasing milestone", "50% pre-leasing required prior to first construction-loan draw"),
        ("Interest reserve", "Funded inside loan; sized at 24 months of carry assuming 25% of loan outstanding average"),
        ("Financial covenants", "Minimum debt yield 7.0% at 90 days post-completion; minimum 1.20x DSCR at refinance; cross-defaults to Aurora corporate facility"),
        ("Reporting", "Monthly construction draws + draw certifications; quarterly leasing reports; annual audited financials of Aurora Holdings"),
    ]
    for i, (k, v) in enumerate(rows):
        table.rows[i].cells[0].text = k
        table.rows[i].cells[1].text = v

    paragraph(
        doc,
        "\nThis term sheet is non-binding and is subject to (a) "
        "satisfactory completion of due diligence by the Lender, "
        "including environmental, title, survey, and engineering review; "
        "(b) Lender's internal credit committee approval; (c) execution "
        "of definitive loan documentation in form and substance "
        "satisfactory to Lender; and (d) market conditions remaining "
        "consistent with current expectations.",
        align="justify",
    )

    paragraph(doc, "/s/ Wei-Ling Tan", indent=0, italic=True)
    paragraph(doc, "Wei-Ling Tan, Senior Vice President", indent=0, bold=True)
    paragraph(doc, f"{Lakeside.construction_lender}", indent=0)

    doc.save(str(output_path))


def gen_capital_stack_overview(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "CAPITAL STACK OVERVIEW", size=14)
    subtitle(doc, f"{Lakeside.matter_name}")

    memo_heading(doc, "Capital Stack at Construction Start")
    table = doc.add_table(rows=4, cols=4)
    table.style = "Light Grid Accent 1"
    table.rows[0].cells[0].text = "Tranche"
    table.rows[0].cells[1].text = "Provider"
    table.rows[0].cells[2].text = "Amount"
    table.rows[0].cells[3].text = "% of Total"

    rows = [
        ("Senior Construction Loan", Lakeside.construction_lender, usd(Lakeside.construction_loan_usd), f"{Lakeside.construction_loan_usd / Lakeside.total_development_cost * 100:.0f}%"),
        ("Aurora Equity (LLC member contribution)", Aurora.legal_name, usd(Lakeside.total_development_cost - Lakeside.construction_loan_usd), f"{(1 - Lakeside.construction_loan_usd / Lakeside.total_development_cost) * 100:.0f}%"),
        ("Total", "—", usd(Lakeside.total_development_cost), "100%"),
    ]
    for i, row in enumerate(rows, start=1):
        for j, v in enumerate(row):
            table.rows[i].cells[j].text = v

    memo_heading(doc, "Permanent Take-Out (At Stabilization)")
    paragraph(
        doc,
        f"At stabilization (estimated {date_long(Lakeside.stabilization_target)}), "
        f"the construction loan will be refinanced with permanent debt "
        f"of approximately {usd_in_millions(Lakeside.permanent_takeout_loan_usd)} "
        f"(75% LTV at the projected stabilized value), provided by "
        f"{Lakeside.permanent_lender_indicative} pursuant to an "
        f"indicative letter dated April 8, 2026. Excess proceeds "
        f"(approximately $8M) will be returned to Aurora Holdings as a "
        f"distribution from {Lakeside.sponsor_legal_name}, reducing "
        f"Aurora's effective equity in the project to approximately "
        f"$27.55M and lifting the levered equity IRR to 21.8% (5-year "
        f"hold-to-refinance scenario).",
        align="justify",
    )

    paragraph(doc, "\nProject team:", indent=0, bold=True)
    paragraph(doc, f"Sponsor: {Lakeside.sponsor_legal_name} (wholly-owned by {Aurora.legal_name})", indent=0)
    paragraph(doc, "Construction Lender: Bank of the West Commercial Real Estate", indent=0)
    paragraph(doc, "Permanent Lender (indicative): MetLife Investment Management", indent=0)
    paragraph(doc, "General Contractor: Webcor Construction (GMP signed May 2026)", indent=0)
    paragraph(doc, "Architect: Ware Malcomb (Bay Area)", indent=0)
    paragraph(doc, "Civil Engineer: BKF Engineers", indent=0)
    paragraph(doc, "Land Use Counsel: Cox Castle & Nicholson LLP", indent=0)
    paragraph(doc, "Real Estate Counsel: Latham & Watkins LLP (San Francisco)", indent=0)

    doc.save(str(output_path))


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

DOCUMENTS = [
    ("01_Investment_Committee_Memo.docx", gen_investment_memo),
    ("02_Zoning_Analysis.docx", gen_zoning_analysis),
    ("03_Development_Pro_Forma.xlsx", gen_pro_forma_workbook),
    ("04_Underwriting_Memo.docx", gen_underwriting_memo),
    ("05_Construction_Loan_Term_Sheet.docx", gen_construction_loan_term_sheet),
    ("06_Capital_Stack_Overview.docx", gen_capital_stack_overview),
]


def generate_all(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, gen_fn in DOCUMENTS:
        p = output_dir / filename
        gen_fn(p)
        paths.append(p)
    return paths
