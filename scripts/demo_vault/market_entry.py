"""Matter 6 — Aurora Southeast Asia Market Entry Strategy (Project Asteria)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import docx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .facts import Aurora, MarketEntry, date_long, usd, usd_in_millions
from .styles import (
    add_page_numbers,
    configure_document,
    memo_heading,
    paragraph,
    subtitle,
    title,
)


def gen_engagement_letter(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "STRATEGY ENGAGEMENT LETTER", size=14)
    subtitle(doc, f"{MarketEntry.matter_name}")
    subtitle(doc, f"Project Code: {MarketEntry.project_code}")

    paragraph(
        doc,
        f"This Engagement Letter, dated {date_long(date(2026, 3, 14))}, "
        f"is between {Aurora.legal_name} (\"Aurora\" or the \"Client\") "
        f"and {MarketEntry.consulting_firm} (the \"Firm\") to provide "
        f"strategic advisory services in connection with Aurora's "
        f"evaluation of market entry into Southeast Asia.",
        align="justify",
    )

    memo_heading(doc, "1. Scope of Engagement")
    paragraph(doc, f"The Firm will deliver four primary work-products over a {MarketEntry.engagement_term_weeks}-week engagement:", indent=0)
    paragraph(doc, "1. Market Diagnostic — sizing, growth, segmentation, and competitive intensity for industrial coatings + building-products distribution in Indonesia, Vietnam, and the Philippines.", indent=0)
    paragraph(doc, "2. Entry-Mode Comparison — greenfield vs. JV vs. acquisition vs. distribution-partnership analysis with quantitative trade-offs.", indent=0)
    paragraph(doc, "3. Financial Business Case — 5-year P&L projection, capital requirements, IRR / payback analysis, and sensitivity testing.", indent=0)
    paragraph(doc, "4. Implementation Roadmap — entry-mode selection, milestones, organizational requirements, and risk mitigations for the recommended approach.", indent=0)

    memo_heading(doc, "2. Engagement Team")
    paragraph(doc, f"Senior Partner (Project Sponsor): {MarketEntry.consulting_partner}", indent=0)
    paragraph(doc, f"Lead Principal: {MarketEntry.consulting_principal}", indent=0)
    paragraph(doc, "Senior Consultants: 2 (Singapore-based + New York-based)", indent=0)
    paragraph(doc, "Analysts: 3 (split between Singapore and New York)", indent=0)
    paragraph(doc, "Industry expert: Dr. Tomás R. Salgado (specialty chemicals + Asia, retired Vice President of BASF Asia)", indent=0)

    memo_heading(doc, "3. Aurora Project Team")
    paragraph(doc, f"Executive Sponsor: {MarketEntry.sponsor_executive}, COO", indent=0)
    paragraph(doc, f"Project Lead: {MarketEntry.project_lead}, VP Strategic Development", indent=0)
    paragraph(doc, "Steering Committee: CEO + COO + CFO + CHRO (monthly cadence)", indent=0)

    memo_heading(doc, "4. Fees")
    paragraph(doc, f"Engagement fee: {usd(MarketEntry.engagement_fee_usd)} fixed, payable monthly in arrears across the 14-week engagement. Out-of-pocket disbursements at cost (estimated $85K-$125K, principally Asia-based travel and local-market research subscriptions).", align="justify")

    memo_heading(doc, "5. Confidentiality")
    paragraph(doc, "All Engagement materials and findings are confidential and proprietary to Aurora. The Firm shall not reference Aurora as a client without Aurora's prior written consent.", align="justify")

    paragraph(doc, "/s/ Hiroshi T. Yamamoto", indent=0, italic=True)
    paragraph(doc, f"{MarketEntry.consulting_partner}", indent=0, bold=True)
    paragraph(doc, f"{MarketEntry.consulting_firm}", indent=0)

    paragraph(doc, "\nACCEPTED:", indent=0, bold=True)
    paragraph(doc, "/s/ Margaret R. Whitfield", indent=0, italic=True)
    paragraph(doc, f"{Aurora.ceo_name}, CEO", indent=0, bold=True)
    paragraph(doc, f"{Aurora.legal_name}", indent=0)

    doc.save(str(output_path))


def gen_market_diagnostic(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "SOUTHEAST ASIA MARKET DIAGNOSTIC", size=14)
    subtitle(doc, f"Industrial Coatings + Building-Products Distribution Markets")
    subtitle(doc, f"Project Asteria — Phase 1 Deliverable")
    subtitle(doc, f"Bridgewater Strategy Partners — May 2026")

    memo_heading(doc, "Executive Summary")
    paragraph(
        doc,
        f"The combined industrial coatings + building-products "
        f"distribution market across Indonesia, Vietnam, and the "
        f"Philippines is approximately "
        f"{usd_in_millions(MarketEntry.indonesia_market_size_usd + MarketEntry.vietnam_market_size_usd + MarketEntry.philippines_market_size_usd)} "
        f"in 2026, growing at 7.8% CAGR (versus 4.2% in mature North "
        f"American markets). Indonesia represents 58% of the market by "
        f"size; Vietnam 27%; Philippines 15%. Each market has distinct "
        f"characteristics requiring market-specific strategic choices.",
        align="justify",
    )

    memo_heading(doc, "1. Market Sizing")
    table = doc.add_table(rows=4, cols=4)
    table.style = "Light Grid Accent 1"
    table.rows[0].cells[0].text = "Market"
    table.rows[0].cells[1].text = "2026 Size"
    table.rows[0].cells[2].text = "5-Year CAGR"
    table.rows[0].cells[3].text = "2031 Projected"

    rows = [
        ("Indonesia", usd_in_millions(MarketEntry.indonesia_market_size_usd), "8.4%", usd_in_millions(int(MarketEntry.indonesia_market_size_usd * 1.084 ** 5))),
        ("Vietnam", usd_in_millions(MarketEntry.vietnam_market_size_usd), "9.2%", usd_in_millions(int(MarketEntry.vietnam_market_size_usd * 1.092 ** 5))),
        ("Philippines", usd_in_millions(MarketEntry.philippines_market_size_usd), "5.6%", usd_in_millions(int(MarketEntry.philippines_market_size_usd * 1.056 ** 5))),
    ]
    for i, row in enumerate(rows, start=1):
        for j, v in enumerate(row):
            table.rows[i].cells[j].text = v

    memo_heading(doc, "2. Demand Drivers")
    paragraph(doc, "Indonesia: infrastructure investment under Strategic National Projects (Proyek Strategis Nasional) FY2024-2029 includes $42B of bridges, ports, and industrial estates; specialty coatings demand correlated to infrastructure cycle. Marine + offshore segment growing 12%+ annualized due to LNG export buildout.", align="justify")
    paragraph(doc, "Vietnam: manufacturing FDI accelerating (China-plus-one supply-chain diversification driving $24B FDI in 2025; specialty industrial coatings demand from electronics manufacturing + footwear + textiles capital expansion. Strong USD-pegged FDI capital projects).", align="justify")
    paragraph(doc, "Philippines: BPO + light manufacturing growth; more fragmented industrial base; building-products distribution opportunity strong but specialty coatings demand more concentrated in shipbuilding (Aurora's marine coatings exposure).", align="justify")

    memo_heading(doc, "3. Competitive Landscape")
    paragraph(doc, "Indonesia — dominated by domestic players (Avian Brands, Mowilex) at the volume end and global leaders (PPG Asia, Akzo Nobel, Nippon Paint) at the specialty end. Specialty coatings imports represent 22% of the market.", indent=0)
    paragraph(doc, "Vietnam — fragmented domestic competition; Akzo and PPG have local manufacturing. Specialty imports grow rapidly as multinational customer base develops.", indent=0)
    paragraph(doc, "Philippines — Boysen and Davies dominate domestic; Akzo and PPG modestly present. Specialty coatings 38% imported.", indent=0)

    memo_heading(doc, "4. Customer Segmentation")
    paragraph(doc, "Tier 1 (Aurora target customers): Global-scale industrial OEMs and infrastructure contractors with multi-country operations who require consistent product specs across geographies. Examples: Indorama Ventures (Thailand/Indonesia), Hoa Phat Group (Vietnam), Megawide Construction (Philippines). Highly attractive but require local presence + technical sales support.", align="justify")
    paragraph(doc, "Tier 2: Mid-market regional industrial customers who buy through distributors but seek differentiated products. Reachable via distribution partnerships.", align="justify")
    paragraph(doc, "Tier 3: Domestic-only manufacturers; price-sensitive; less attractive for Aurora's premium positioning.", align="justify")

    memo_heading(doc, "5. Regulatory Environment")
    paragraph(doc, "Indonesia: foreign-investment via local entity required (PT PMA structure); minimum 51% local equity for chemical manufacturing; tax incentives in designated SEZ.", indent=0)
    paragraph(doc, "Vietnam: more open; 100% foreign ownership permitted in many manufacturing sectors; REACH-style chemical regulation in 2024 increased compliance complexity.", indent=0)
    paragraph(doc, "Philippines: 100% foreign ownership permitted in most sectors. Construction sector reservation rules apply but do not affect industrial coatings.", indent=0)

    memo_heading(doc, "6. Phase 1 Conclusions for Phase 2 (Entry-Mode Comparison)")
    paragraph(doc, "1. Indonesia is the most strategically attractive single market by size and growth, but most regulatorily complex.", indent=0)
    paragraph(doc, "2. Vietnam offers strongest 5-year ROI on a single-market basis given growth rate, regulatory openness, and available local M&A targets.", indent=0)
    paragraph(doc, "3. Philippines should be addressed via distribution partnership rather than direct investment given concentrated end markets.", indent=0)
    paragraph(doc, "4. Recommend Phase 2 evaluation of: (a) Indonesia JV with infrastructure-focused local partner; (b) Vietnam acquisition of regional specialty coatings manufacturer; (c) Philippines distribution partnership with established specialty distributor.", indent=0)

    paragraph(doc, "\nDr. Tomás R. Salgado, Industry Expert", indent=0, italic=True)
    paragraph(doc, f"{MarketEntry.consulting_principal}, Lead Principal", indent=0, italic=True)
    paragraph(doc, f"{MarketEntry.consulting_firm}", indent=0, bold=True)

    doc.save(str(output_path))


def gen_entry_mode_comparison(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "ENTRY-MODE COMPARISON", size=14)
    subtitle(doc, "Project Asteria — Phase 2 Deliverable")

    memo_heading(doc, "Recommendation")
    paragraph(
        doc,
        "After analysis of four candidate entry modes (greenfield, JV, "
        "acquisition, and distribution partnership) across each of the "
        "three target markets, we recommend a portfolio approach: "
        "(a) Indonesia — establish a 65/35 joint venture with PT Avian "
        "Brands or a similar specialty-chemicals affiliate of an "
        "infrastructure-conglomerate; (b) Vietnam — acquire Saigon "
        "Coatings Co., Ltd. (revenue ~$72M, EBITDA ~$11M, multiple of "
        "8.0x); (c) Philippines — establish a distribution partnership "
        "with Davies Paint subsidiary Davies Specialty Products, Inc.",
        align="justify",
    )

    memo_heading(doc, "Indonesia — Entry-Mode Trade-offs")
    paragraph(doc, "Greenfield: 3-year setup; high control; high risk; ~$45M setup capital before EBITDA-positive Year 4. NOT RECOMMENDED.", indent=0)
    paragraph(doc, "Acquisition: $80-$120M for a well-positioned local manufacturer; faster time-to-market (12 months); cultural/integration risk significant. STRONG OPTION but limited target inventory.", indent=0)
    paragraph(doc, "Joint Venture (RECOMMENDED): regulatory-aligned (51% local equity); leverages local partner's customer relationships and government access; setup capital $35-45M; Aurora retains technology IP through licensing structure; 14-month time-to-market.", indent=0)
    paragraph(doc, "Distribution Partnership: insufficient — Aurora needs local manufacturing presence to compete on Tier 1 customer technical specifications.", indent=0)

    memo_heading(doc, "Vietnam — Entry-Mode Trade-offs")
    paragraph(doc, "Greenfield: 3-year setup; full control; ~$50M; viable but slow.", indent=0)
    paragraph(doc, "Acquisition (RECOMMENDED): three identified targets; Saigon Coatings is the most attractive (existing relationships with Vietnam Industrial Group, Hoa Phat; modern facility in Bien Hoa Industrial Zone; clean financials; family-owned with motivated seller). $58M-$72M EV range. 6-month integration timeline.", indent=0)
    paragraph(doc, "Joint Venture: less applicable (regulatory regime open to 100% foreign ownership).", indent=0)
    paragraph(doc, "Distribution Partnership: viable as bridging strategy but does not develop Aurora's manufacturing presence.", indent=0)

    memo_heading(doc, "Philippines — Entry-Mode Trade-offs")
    paragraph(doc, "Distribution Partnership (RECOMMENDED): $4-$6M setup; leverages Davies Specialty Products' established channel; modest revenue contribution but strategic toehold; attractive ROI given low capital outlay.", indent=0)
    paragraph(doc, "Greenfield / Acquisition: market size insufficient for the capital outlay required.", indent=0)

    memo_heading(doc, "Capital Allocation Across Modes")
    table = doc.add_table(rows=5, cols=4)
    table.style = "Light Grid Accent 1"
    table.rows[0].cells[0].text = "Market / Mode"
    table.rows[0].cells[1].text = "Setup Capital (5-Yr)"
    table.rows[0].cells[2].text = "Year-5 Revenue"
    table.rows[0].cells[3].text = "Year-5 EBITDA"
    rows = [
        ("Indonesia — JV (65% Aurora)", "$42M", "$78M", "$13M"),
        ("Vietnam — Acquisition (100%)", "$67M", "$148M", "$24M"),
        ("Philippines — Distribution Partnership", "$5M", "$22M", "$3M"),
        ("TOTAL", "$114M", "$248M", "$40M"),
    ]
    for i, row in enumerate(rows, start=1):
        for j, v in enumerate(row):
            table.rows[i].cells[j].text = v

    paragraph(
        doc,
        "\nFinancial business case detail in Phase 3 deliverable. "
        "Total capital requirement of approximately $114M is well "
        "within Aurora's strategic-capital budget ($250M earmarked "
        "for international expansion across the FY2026-FY2030 "
        "planning horizon).",
        align="justify",
    )

    paragraph(doc, "\n/s/ Aaliyah J. Edwards", indent=0, italic=True)
    paragraph(doc, f"{MarketEntry.consulting_principal}", indent=0, bold=True)
    paragraph(doc, f"{MarketEntry.consulting_firm}", indent=0)

    doc.save(str(output_path))


def gen_business_case_workbook(output_path: Path) -> None:
    """Financial business case for the recommended approach."""
    wb = Workbook()
    HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    HDR_FILL = PatternFill("solid", fgColor="1F4E78")
    LBL = Font(name="Calibri", size=11, bold=True)
    BODY = Font(name="Calibri", size=11)
    TOTAL = Font(name="Calibri", size=11, bold=True)
    TOTAL_FILL = PatternFill("solid", fgColor="DDEBF7")
    CURRENCY = '_($* #,##0_);_($* (#,##0);_($* "—"_);_(@_)'

    ws = wb.active
    ws.title = "5-Year Combined P&L"
    ws.merge_cells("A1:G1")
    c = ws.cell(row=1, column=1, value="PROJECT ASTERIA — 5-YEAR COMBINED P&L PROJECTION ($ thousands)")
    c.font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    c.alignment = Alignment(horizontal="center")

    headers = ["", "Year 1", "Year 2", "Year 3", "Year 4", "Year 5", "Total"]
    for col, h in enumerate(headers, start=1):
        cell = ws.cell(row=3, column=col, value=h)
        cell.font = HDR
        cell.fill = HDR_FILL
        cell.alignment = Alignment(horizontal="center")

    rows = [
        ("REVENUE", None, None, None, None, None),
        ("Indonesia (JV — Aurora 65% share)", 5_200, 18_500, 38_100, 56_800, 78_200),
        ("Vietnam (acquisition target — full)", 78_400, 92_500, 110_300, 128_400, 148_200),
        ("Philippines (distribution partnership share)", 1_200, 4_800, 9_700, 15_400, 22_300),
        ("Total revenue", None, None, None, None, None),
        ("", None, None, None, None, None),
        ("GROSS PROFIT", None, None, None, None, None),
        ("Total gross profit (avg 38.5% margin)", 32_400, 44_800, 60_400, 77_400, 95_500),
        ("", None, None, None, None, None),
        ("OPERATING EXPENSES", None, None, None, None, None),
        ("Selling, general & administrative", -18_700, -22_800, -28_100, -33_200, -38_900),
        ("Operating expenses — total", None, None, None, None, None),
        ("", None, None, None, None, None),
        ("OPERATING INCOME / EBITDA", None, None, None, None, None),
        ("Total EBITDA", None, None, None, None, None),
        ("EBITDA margin", None, None, None, None, None),
    ]

    for i, (label, *vals) in enumerate(rows, start=4):
        ws.cell(row=i, column=1, value=label).font = LBL if "Total" in label or "EBITDA" in label or "MARGIN" in label.upper() else BODY
        is_subtotal_row = "Total revenue" == label or "Total gross profit" in label or "Operating expenses — total" == label or "Total EBITDA" == label
        if "Total revenue" == label:
            for col_idx in range(2, 7):
                col = get_column_letter(col_idx)
                f = f"=SUM({col}5:{col}7)"
                c = ws.cell(row=i, column=col_idx, value=f)
                c.number_format = CURRENCY
                c.font = TOTAL
                c.fill = TOTAL_FILL
        elif label == "Operating expenses — total":
            for col_idx in range(2, 7):
                col = get_column_letter(col_idx)
                f = f"={col}{i-1}"
                c = ws.cell(row=i, column=col_idx, value=f)
                c.number_format = CURRENCY
                c.font = TOTAL
                c.fill = TOTAL_FILL
        elif label == "Total EBITDA":
            for col_idx in range(2, 7):
                col = get_column_letter(col_idx)
                f = f"={col}11+{col}15"
                c = ws.cell(row=i, column=col_idx, value=f)
                c.number_format = CURRENCY
                c.font = TOTAL
                c.fill = TOTAL_FILL
        elif label == "EBITDA margin":
            for col_idx in range(2, 7):
                col = get_column_letter(col_idx)
                f = f"={col}{i-1}/{col}8"
                c = ws.cell(row=i, column=col_idx, value=f)
                c.number_format = "0.0%"
                c.font = TOTAL
        else:
            for col_idx, v in enumerate(vals, start=2):
                if v is None:
                    continue
                cell = ws.cell(row=i, column=col_idx, value=v * 1000)
                cell.number_format = CURRENCY
                cell.font = BODY

    # Total column
    total_col = 7
    for r in [5, 6, 7, 11, 15]:  # data rows
        ws.cell(row=r, column=total_col, value=f"=SUM(B{r}:F{r})").number_format = CURRENCY
        ws.cell(row=r, column=total_col).font = LBL

    ws.column_dimensions["A"].width = 50
    for letter in "BCDEFG":
        ws.column_dimensions[letter].width = 13

    # Returns sheet
    ws2 = wb.create_sheet("Investment Summary")
    ws2.merge_cells("A1:C1")
    c = ws2.cell(row=1, column=1, value="PROJECT ASTERIA — INVESTMENT RETURNS SUMMARY")
    c.font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    c.alignment = Alignment(horizontal="center")

    summary = [
        ("Total invested capital (Year 1)", "$114.0M"),
        ("Year-5 revenue", "$248.7M"),
        ("Year-5 EBITDA", "$56.6M"),
        ("Year-5 EBITDA margin", "22.8%"),
        ("Cumulative 5-year EBITDA", "$176.4M"),
        ("Implied multiple paid (acquisition portion)", "8.0x EBITDA"),
        ("Implied 5-year multiple of money", "1.55x"),
        ("Project IRR (5-year hold + Year-5 stabilized exit at 9.5x)", "23.4%"),
        ("Hurdle rate (Aurora cost of capital)", "11.0%"),
        ("Recommendation", "PROCEED — exceeds hurdle by 1,240 bps"),
    ]
    for i, (k, v) in enumerate(summary, start=3):
        ws2.cell(row=i, column=1, value=k).font = LBL
        ws2.cell(row=i, column=2, value=v).font = BODY

    ws2.column_dimensions["A"].width = 56
    ws2.column_dimensions["B"].width = 32

    wb.save(str(output_path))


def gen_implementation_roadmap(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "IMPLEMENTATION ROADMAP", size=14)
    subtitle(doc, "Project Asteria — Phase 4 Deliverable")
    subtitle(doc, "5-Year Strategic Roadmap for Southeast Asia Market Entry")

    memo_heading(doc, "Year 1 (FY2027) — Foundation")
    paragraph(doc, "Q1 2027 — Indonesia: Identify 3-5 JV partner candidates; conduct preliminary partnership discussions; engage Indonesian counsel.", indent=0)
    paragraph(doc, "Q1 2027 — Vietnam: Engage M&A advisors (PwC Vietnam Strategic Advisory + V&Y Global Law Firm); prepare LOI for Saigon Coatings.", indent=0)
    paragraph(doc, "Q1 2027 — Philippines: Negotiate distribution agreement with Davies Specialty Products.", indent=0)
    paragraph(doc, "Q2 2027 — Indonesia: Sign JV term sheet; commence regulatory approvals (BKPM filing).", indent=0)
    paragraph(doc, "Q2 2027 — Vietnam: Execute Saigon Coatings SPA; commence integration planning.", indent=0)
    paragraph(doc, "Q3 2027 — Vietnam: Close Saigon Coatings acquisition.", indent=0)
    paragraph(doc, "Q4 2027 — Indonesia: Establish Indonesian JV entity; commence operations.", indent=0)

    memo_heading(doc, "Year 2 (FY2028) — Build")
    paragraph(doc, "Vietnam: Complete integration milestones (technology transfer, ERP migration, key-talent retention); achieve 100% of integration KPIs.", indent=0)
    paragraph(doc, "Indonesia: Operating commencement; pilot product launches with two anchor customers.", indent=0)
    paragraph(doc, "Philippines: Steady-state distribution; modest revenue growth.", indent=0)

    memo_heading(doc, "Year 3-5 (FY2029-FY2031) — Scale")
    paragraph(doc, "Year 3: Indonesia capacity expansion; Vietnam new product launches; full P&L integration into Aurora consolidated reporting.", indent=0)
    paragraph(doc, "Year 4-5: Stabilization at 22.8% EBITDA margin; consider follow-on M&A in Thailand and Malaysia (separate Phase 2 strategic decision).", indent=0)

    memo_heading(doc, "Organizational Requirements")
    paragraph(doc, "Aurora SEA Regional Head — to be hired Q1 2027. Initial location: Singapore. Reports to COO. Recommended profile: 15+ years specialty industrial experience in SEA markets; multilingual; senior executive at global player (e.g. PPG, Akzo, Nippon).", indent=0)
    paragraph(doc, "Country Heads — Indonesia, Vietnam, Philippines: hire by Q3 2027 for Indonesia and Vietnam; Philippines via partnership not direct headcount.", indent=0)
    paragraph(doc, "Singapore regional headquarters: 12-15 FTE total (regional finance, supply chain, technical services, business development). Setup cost approximately $4M Year 1.", indent=0)

    memo_heading(doc, "Risks and Mitigations")
    paragraph(doc, "1. JV partner selection (Indonesia): mitigation via 90-day partnership-fit process and structured operational pilot before deep capital commitment.", indent=0)
    paragraph(doc, "2. Acquisition integration (Vietnam): mitigation via 100-day plan, retention-based earn-out structure, and dedicated integration program management office.", indent=0)
    paragraph(doc, "3. Currency exposure (IDR, VND volatility): mitigation via natural hedging through local-cost-base operations + Aurora corporate hedging program.", indent=0)
    paragraph(doc, "4. Regulatory complexity (Indonesia): mitigation via local counsel engagement + relationship building with Indonesia Investment Coordinating Board (BKPM).", indent=0)
    paragraph(doc, "5. Talent acquisition: mitigation via early hiring of Regional Head; competitive compensation packages benchmarked against Akzo / PPG Asia compensation structures.", indent=0)

    memo_heading(doc, "Decision Points for Aurora Board")
    paragraph(doc, "Q4 2026: Approval of overall Project Asteria strategy and capital allocation.", indent=0)
    paragraph(doc, "Q1 2027: Approval of Vietnam acquisition (definitive SPA).", indent=0)
    paragraph(doc, "Q2 2027: Approval of Indonesia JV terms.", indent=0)
    paragraph(doc, "Q3 2027: First-year operating budgets and Year-2 milestones.", indent=0)

    paragraph(doc, "\n/s/ Hiroshi T. Yamamoto", indent=0, italic=True)
    paragraph(doc, f"{MarketEntry.consulting_partner}", indent=0, bold=True)
    paragraph(doc, f"{MarketEntry.consulting_firm}", indent=0)

    doc.save(str(output_path))


def gen_executive_briefing(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "EXECUTIVE BRIEFING — PROJECT ASTERIA", size=14)
    subtitle(doc, "Aurora Holdings Board of Directors")
    subtitle(doc, "Briefing date: November 8, 2026")

    memo_heading(doc, "Decision Sought")
    paragraph(doc, f"Approval of Project Asteria — Aurora's 5-year, $114M capital commitment to enter Southeast Asian specialty industrial markets through a portfolio of three entry approaches: Indonesia (joint venture), Vietnam (acquisition), and Philippines (distribution partnership). Expected 23.4% project IRR over the 5-year planning horizon.", align="justify")

    memo_heading(doc, "Strategic Logic")
    paragraph(doc, "1. Aurora's North American specialty industrial markets are mature; 4.2% organic growth ceiling.", indent=0)
    paragraph(doc, "2. Southeast Asia represents the highest-growth large region globally for specialty industrial chemistry; 7.8% CAGR over the medium-term.", indent=0)
    paragraph(doc, "3. Asia represents <2% of Aurora's current revenue; meaningful underweight against industry peers (PPG 18%, Akzo 24%, Nippon 31%).", indent=0)
    paragraph(doc, "4. China-plus-one supply-chain shifts continue to drive industrial CAPEX into Vietnam and Indonesia; Aurora is well-positioned to capture coatings and adhesives spend on these new investments.", indent=0)

    memo_heading(doc, "Key Risks Surfaced for Board Consideration")
    paragraph(doc, "1. Execution complexity across three simultaneous market entries. Mitigation: portfolio approach is sequenced — Vietnam acquisition Year 1; Indonesia JV Year 1-2; Philippines partnership Year 1.", indent=0)
    paragraph(doc, "2. Capital commitment — $114M is meaningful but well within Aurora's $250M international growth budget.", indent=0)
    paragraph(doc, "3. Regional Head hiring — critical-path dependency. Mitigation: search firm engagement Q4 2026; back-up plan is interim secondment from existing Aurora leadership.", indent=0)

    memo_heading(doc, "Recommendation")
    paragraph(doc, "APPROVE Project Asteria as the recommended strategic path. Authorize CEO and COO to execute the engagement letters, term sheets, and definitive agreements consistent with the parameters described in the Phase 1-4 deliverables.", align="justify")

    paragraph(doc, "\n/s/ Jonathan T. Marsh", indent=0, italic=True)
    paragraph(doc, f"{Aurora.coo_name}", indent=0, bold=True)
    paragraph(doc, "Chief Operating Officer", indent=0)

    doc.save(str(output_path))


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

DOCUMENTS = [
    ("01_Engagement_Letter_Bridgewater.docx", gen_engagement_letter),
    ("02_Phase1_Market_Diagnostic.docx", gen_market_diagnostic),
    ("03_Phase2_Entry_Mode_Comparison.docx", gen_entry_mode_comparison),
    ("04_Phase3_Financial_Business_Case.xlsx", gen_business_case_workbook),
    ("05_Phase4_Implementation_Roadmap.docx", gen_implementation_roadmap),
    ("06_Board_Executive_Briefing.docx", gen_executive_briefing),
]


def generate_all(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, gen_fn in DOCUMENTS:
        p = output_dir / filename
        gen_fn(p)
        paths.append(p)
    return paths
