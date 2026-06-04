"""Matter 16 — Consulting Research Pack (Specialty Industrial Coatings industry)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import docx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .facts import ConsultingResearch, date_long, usd, usd_in_millions
from .styles import (
    add_page_numbers,
    configure_document,
    memo_heading,
    paragraph,
    subtitle,
    title,
)


def gen_industry_intelligence_report(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "INDUSTRY INTELLIGENCE REPORT", size=14)
    subtitle(doc, f"{ConsultingResearch.matter_name}")
    subtitle(doc, "Specialty Industrial Coatings — Q2 2026")
    subtitle(doc, "Aurora Strategy + Bridgewater Strategy Partners")

    memo_heading(doc, "Executive Summary")
    paragraph(
        doc,
        f"The global specialty industrial coatings industry is "
        f"approximately {usd_in_millions(ConsultingResearch.industry_market_size_global)} "
        f"and growing at a {ConsultingResearch.industry_growth_cagr}% CAGR, "
        f"outpacing the broader paints and coatings market (3.6% CAGR). Industry "
        f"dynamics favor scaled players with technical product portfolios, "
        f"strong customer relationships in specialty end markets, and "
        f"international presence. The industry is consolidating slowly; "
        f"M&A activity is concentrated among the top-10 players acquiring "
        f"specialty niche players. Disruption from sustainable / "
        f"low-emission coatings remains a multi-decade trend rather than "
        f"near-term threat. Aurora's positioning at the high end of the "
        f"specialty market is structurally favorable.",
        align="justify",
    )

    memo_heading(doc, "Market Sizing & Segmentation")
    paragraph(doc, "Geographic split: North America 32% ($45.4B); Europe 28% ($39.8B); Asia-Pacific 31% ($44.1B); Latin America 6% ($8.5B); MENA 3% ($4.3B).", indent=0)
    paragraph(doc, "Application split: Industrial maintenance / heavy-duty 28%; building products 24%; automotive (industrial) 18%; aerospace + defense 12%; marine 10%; specialty (custom) 8%.", indent=0)
    paragraph(doc, "Growth drivers: infrastructure investment (IIJA, EU Green Deal, China BRI); reshoring of manufacturing; sustainability requirements for emissions-compliant products; M&A consolidation among end customers.", indent=0)

    memo_heading(doc, "Competitive Landscape")
    paragraph(doc, f"Top 10 players represent ~58% of global market; specialty + niche players represent the remaining ~42%. Industry remains fragmented at the specialty end, where Aurora's Polaris is positioned.", align="justify")
    paragraph(doc, "Tier 1 (Big 5): PPG, Sherwin-Williams, AkzoNobel, Nippon Paint, BASF Coatings. Combined revenue ~$58B.", indent=0)
    paragraph(doc, "Tier 2 (Specialty leaders): RPM International, Axalta, Asian Paints, Hempel, Jotun. Combined revenue ~$28B.", indent=0)
    paragraph(doc, "Tier 3 (Specialty niches): Carpenter Industrial, Vexcon Chemicals, North American Coatings, MAPEI, plus 200+ regional/specialty players. Combined revenue ~$60B.", indent=0)

    memo_heading(doc, "M&A Activity")
    paragraph(doc, "2025 M&A activity: 47 announced transactions in specialty coatings + adhesives globally. Strategic buyers (Tier 1 + 2) acquired 32; financial sponsors (PE) acquired 15. Average multiple: 9.4x EBITDA for specialty assets; 7.6x for commodity-volume assets. Aurora's Polaris acquisition at 9.35x EBITDA is in line with the specialty average.", align="justify")
    paragraph(doc, "Notable 2025 transactions: PPG's acquisition of Hoja Industrial Coatings (Mexico, $385M); RPM's acquisition of Northgate Specialty (Canada, $290M); Sherwin's acquisition of Hempel's North American specialty division ($1.2B); Aurora's pending Polaris transaction ($487M).", indent=0)

    memo_heading(doc, "Key Industry Trends")
    paragraph(doc, "1. Sustainability requirements (low-VOC, water-based, biobased products): customers increasingly require demonstrably-sustainable formulations; this trend benefits Tier 1-2 with R&D investment ability.", indent=0)
    paragraph(doc, "2. Digital sales + customer engagement: industrial OEMs increasingly use digital channels for procurement, particularly for repeat orders.", indent=0)
    paragraph(doc, "3. Cost inflation: raw-material cost pressure (TiO2, polymers, solvents) has been pass-through-able for specialty products; commodity coatings face margin compression.", indent=0)
    paragraph(doc, "4. Regulatory environment: REACH, PFAS regulations, and emerging chemical regulations in North America are reshaping product formulations.", indent=0)
    paragraph(doc, "5. China supply-chain reset: continued plus-one diversification creating opportunities for non-China specialty manufacturers.", indent=0)

    memo_heading(doc, "Aurora Implications")
    paragraph(doc, "1. Polaris's positioning at the high end of the specialty market is well-aligned with industry growth dynamics.", indent=0)
    paragraph(doc, "2. Aurora's investment in Project Asteria (Southeast Asia entry) is well-timed to capture China-plus-one shifts.", indent=0)
    paragraph(doc, "3. Continued bolt-on M&A opportunity in specialty niches; valuations at 8-9x EBITDA remain attractive for disciplined buyers.", indent=0)
    paragraph(doc, "4. Sustainability investment is required to maintain Tier 2 specialty positioning over the next 5-10 years.", indent=0)

    paragraph(doc, "/s/ Tomás R. Salgado, Industry Expert", indent=0, italic=True)
    paragraph(doc, "with Bridgewater Strategy Partners team", indent=0, italic=True)

    doc.save(str(output_path))


def gen_competitor_profile(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "COMPETITOR PROFILE", size=14)
    subtitle(doc, "Sherwin-Williams Industrial Coatings Division")

    memo_heading(doc, "Company Overview")
    paragraph(doc, "Sherwin-Williams is the largest paints and coatings company in North America by revenue. Industrial Coatings Division: ~$2.6B revenue (FY2025), 11.4% of total Sherwin-Williams revenue. Mature, high-margin business representing the company's specialty engagement with large industrial customers.", align="justify")
    paragraph(doc, "Headquarters: Cleveland, Ohio. CEO: Heidi G. Petz. President of Industrial Coatings Division: Justin Binns.", indent=0)

    memo_heading(doc, "Strategic Position")
    paragraph(doc, "Sherwin's Industrial Coatings division operates with three sub-segments: General Industrial (40% of division revenue, $1.05B), Coil Coatings (35%, $920M), and Industrial Wood (25%, $660M). The division has consistently delivered 16-17% operating margins, supporting Sherwin's premium valuation.", align="justify")

    memo_heading(doc, "Competitive Strengths")
    paragraph(doc, "1. Customer-relationship infrastructure — 60+ years of operations; deep procurement-team relationships at major industrial OEMs.", indent=0)
    paragraph(doc, "2. Distribution scale — Sherwin's 4,800-store network supports rapid product delivery and technical service.", indent=0)
    paragraph(doc, "3. R&D capability — $40M annual R&D investment; 18+ active patents in specialty industrial chemistries.", indent=0)
    paragraph(doc, "4. Technical sales force — 120 dedicated industrial-segment sales engineers; specialized by end market.", indent=0)
    paragraph(doc, "5. Vertical integration — Sherwin manufactures key resin intermediates internally, providing cost advantage.", indent=0)

    memo_heading(doc, "Competitive Weaknesses")
    paragraph(doc, "1. Commodity exposure in retail-coatings business creates margin volatility at the consolidated level.", indent=0)
    paragraph(doc, "2. Limited international footprint outside North America (35% of total revenue).", indent=0)
    paragraph(doc, "3. Sustainability-product portfolio is moderately strong but lags Akzo + Hempel.", indent=0)
    paragraph(doc, "4. Industrial Wood segment shows pressure from low-cost imports; growth slowing.", indent=0)

    memo_heading(doc, "Recent Strategic Moves")
    paragraph(doc, "1. (2025) Hempel North American specialty acquisition ($1.2B) — strengthened marine + offshore exposure.", indent=0)
    paragraph(doc, "2. (2024) Productivity initiative \"Sherwin 2027\" launched targeting 200bp margin expansion through 2027.", indent=0)
    paragraph(doc, "3. (2024) Investment in low-VOC and water-based product portfolio expansion.", indent=0)
    paragraph(doc, "4. Continued bolt-on M&A in specialty niches; deal cadence ~3-5 transactions per year.", indent=0)

    memo_heading(doc, "Implications for Aurora / Polaris")
    paragraph(doc, "1. Sherwin is a primary indirect competitor in the General Industrial sub-segment.", indent=0)
    paragraph(doc, "2. Sherwin's distribution scale advantage is mitigated for Polaris's specialty positioning where technical specifications drive specification.", indent=0)
    paragraph(doc, "3. Sherwin is unlikely to specifically target Polaris in M&A but is a relevant strategic acquirer of larger specialty assets.", indent=0)
    paragraph(doc, "4. Aurora's Project Asteria entry into SEA is competing with Sherwin's longer-term international expansion.", indent=0)

    paragraph(doc, "/s/ Aaliyah J. Edwards, Principal", indent=0, italic=True)
    paragraph(doc, "Bridgewater Strategy Partners", indent=0, bold=True)

    doc.save(str(output_path))


def gen_customer_survey(output_path: Path) -> None:
    """Customer survey results — XLSX with NPS + satisfaction by segment."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Customer Survey Results"

    HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    HDR_FILL = PatternFill("solid", fgColor="1F4E78")
    LBL = Font(name="Calibri", size=11, bold=True)
    BODY = Font(name="Calibri", size=10)

    ws.merge_cells("A1:F1")
    ws.cell(row=1, column=1, value=f"AURORA 2026 INDUSTRIAL CUSTOMER SATISFACTION SURVEY").font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    ws.cell(row=1, column=1).alignment = Alignment(horizontal="center")

    ws.merge_cells("A2:F2")
    ws.cell(row=2, column=1, value=f"Survey N = {ConsultingResearch.customer_survey_n} | Field period: April 1 — May 15, 2026").font = Font(name="Calibri", size=10, italic=True)

    headers = ["Customer Segment", "N", "NPS", "Satisfaction Score (1-10)", "Net Loyalty %", "Top Pain Point"]
    for col, h in enumerate(headers, start=1):
        c = ws.cell(row=4, column=col, value=h)
        c.font = HDR
        c.fill = HDR_FILL

    segments = [
        ("Anchor Industrial (top 10 customers)", 10, 67, 8.4, 90, "Slow technical-service response on non-routine issues"),
        ("Mid-Market Industrial", 78, 52, 7.9, 71, "Pricing competitiveness vs. Sherwin / PPG"),
        ("Distributor Channel", 38, 38, 7.4, 58, "Delivery reliability + lead times"),
        ("Long-Tail / Small Accounts", 286, 32, 6.9, 49, "Limited account-management touchpoints"),
        ("OVERALL", 412, 47, 7.6, 67, "—"),
    ]
    for i, seg in enumerate(segments, start=5):
        for j, v in enumerate(seg, start=1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.font = LBL if "OVERALL" in str(seg[0]) else BODY
            if "OVERALL" in str(seg[0]):
                cell.fill = PatternFill("solid", fgColor="DDEBF7")

    # Detailed responses
    detail_row = 5 + len(segments) + 2
    ws.cell(row=detail_row, column=1, value="DETAILED FEEDBACK — ANCHOR INDUSTRIAL CUSTOMERS").font = LBL
    ws.cell(row=detail_row, column=1).fill = PatternFill("solid", fgColor="DDEBF7")

    headers2 = ["Customer", "NPS", "Top Strength", "Top Improvement Opportunity"]
    for col, h in enumerate(headers2, start=1):
        c = ws.cell(row=detail_row + 1, column=col, value=h)
        c.font = HDR
        c.fill = HDR_FILL

    customers = [
        ("Calpine Petrochemicals", 9, "Product reliability + technical specification breadth", "Faster response on non-standard inquiries"),
        ("Western Industrial Coatings", 8, "Account-team relationships + responsiveness", "Pricing flexibility for volume increases"),
        ("Bridgemark Manufacturing", 9, "Quality consistency + on-time delivery", "More R&D collaboration on next-generation products"),
        ("Concordia Industrial Group", 7, "Strategic-account dedicated team", "More flexibility on payment terms"),
        ("Henley Marine Coatings", 8, "Specialty product breadth + custom formulation", "Better integrated digital ordering experience"),
        ("Apex Aerospace Manufacturing", 9, "Aerospace-grade quality + certifications", "Lead-time predictability for surge orders"),
        ("Pacific Western Distributors", 7, "Distribution support + co-marketing", "More joint sales-call support"),
        ("Texas Coatings Distributors", 6, "Local relationship + depth of inventory", "Better margin support on commodity pricing pressure"),
        ("Northeastern Building Products", 7, "Reliability + good account team", "Faster sample turnaround for new specifications"),
        ("Bayside Marine Outfitters", 8, "Marine-specific product knowledge", "More frequent on-site visits"),
    ]
    for i, customer in enumerate(customers, start=detail_row + 2):
        for j, v in enumerate(customer, start=1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.font = BODY

    widths = [40, 8, 38, 50]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    wb.save(str(output_path))


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

DOCUMENTS = [
    ("01_Industry_Intelligence_Report.docx", gen_industry_intelligence_report),
    ("02_Competitor_Profile_Sherwin_Williams.docx", gen_competitor_profile),
    ("03_Customer_Survey_Results.xlsx", gen_customer_survey),
]


def generate_all(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, gen_fn in DOCUMENTS:
        p = output_dir / filename
        gen_fn(p)
        paths.append(p)
    return paths
