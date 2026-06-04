"""Matter 14 — Aurora 2026 Brand Refresh & Campaign Activation."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import docx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .facts import Marketing, date_long, usd
from .styles import (
    add_page_numbers,
    configure_document,
    memo_heading,
    paragraph,
    subtitle,
    title,
)


def gen_brand_strategy_brief(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "BRAND STRATEGY BRIEF — AURORA 2026 REFRESH", size=14)
    subtitle(doc, f"{Marketing.matter_name}")
    subtitle(doc, f"Sponsored by: {Marketing.cmo}, CMO")

    memo_heading(doc, "1. Strategic Context")
    paragraph(
        doc,
        f"Aurora's brand has organically expanded across three distinct "
        f"divisions (Aurora Industrials, Aurora Industrial Properties, "
        f"Aurora Capital Strategy) without a unifying narrative or "
        f"positioning. Aided brand awareness in Aurora's primary "
        f"target segments — specialty industrial buyers and commercial-"
        f"development decision makers — sits at "
        f"{Marketing.aided_brand_awareness_baseline}% (below industry "
        f"average of 39% for similarly-scaled diversified industrial "
        f"holdings). NPS at {Marketing.nps_baseline} indicates room for "
        f"growth in customer advocacy and association with quality.",
        align="justify",
    )

    memo_heading(doc, "2. Brand Positioning")
    paragraph(doc, "TARGET POSITION: Aurora is the integrated industrial holding company that compounds operating excellence with strategic capital allocation. We sit at the intersection of operating proprietorship and disciplined investment — a rare combination in our industry.", indent=0, bold=True)
    paragraph(doc, "DIFFERENTIATORS:", indent=0)
    paragraph(doc, "1. We operate the businesses we own; we don't extract them.", indent=0)
    paragraph(doc, "2. We invest behind the strongest competitive positions — backed by our proprietary capital.", indent=0)
    paragraph(doc, "3. We hold for the long term; our planning horizon is 10-20 years not 3-5.", indent=0)
    paragraph(doc, "4. We are private and family-rooted; this gives us patience and conviction.", indent=0)

    memo_heading(doc, "3. Audience Strategy")
    paragraph(doc, "Audience 1: Industrial customers (B2B specialty industrial buyers — chemical engineers, plant managers, procurement directors at OEMs, contractors, distributors).", indent=0)
    paragraph(doc, "Audience 2: Capital-allocation decision makers (CRE investors, real estate operators, institutional capital partners).", indent=0)
    paragraph(doc, "Audience 3: Talent (senior managers, technical specialists, and rising leaders considering Aurora vs. peers).", indent=0)
    paragraph(doc, "Audience 4: Adjacent stakeholders (regulators, industry associations, board candidates).", indent=0)

    memo_heading(doc, "4. Campaign Plan")
    paragraph(doc, f"Campaign name: \"{Marketing.campaign_name}\"", indent=0)
    paragraph(doc, f"Budget: {usd(Marketing.campaign_budget)}", indent=0)
    paragraph(doc, f"Creative agency: {Marketing.creative_agency}", indent=0)
    paragraph(doc, f"Media agency: {Marketing.media_agency}", indent=0)
    paragraph(doc, f"PR agency: {Marketing.pr_agency}", indent=0)
    paragraph(doc, "Channels: Trade publications (Industrial Distribution, Coatings World, Construction Executive); industry events (NACE, ABA Industrial Conference); B2B social (LinkedIn primary; X secondary); content syndication (Industry Week, Industrial Distribution).", indent=0)

    memo_heading(doc, "5. Success Metrics")
    paragraph(doc, f"Aided brand awareness: {Marketing.aided_brand_awareness_baseline}% → {Marketing.aided_brand_awareness_target}% by EOY 2026 (+{Marketing.aided_brand_awareness_target - Marketing.aided_brand_awareness_baseline}pts).", indent=0)
    paragraph(doc, f"NPS: {Marketing.nps_baseline} → {Marketing.nps_target} (+{Marketing.nps_target - Marketing.nps_baseline}pts).", indent=0)
    paragraph(doc, "Inbound qualified leads (industrial customers): +35% YoY.", indent=0)
    paragraph(doc, "Aurora job applications quality (target-school candidates): +28%.", indent=0)

    paragraph(doc, "/s/ Renaud Q. Vallieres", indent=0, italic=True)
    paragraph(doc, f"{Marketing.brand_director}, Brand Director", indent=0, bold=True)
    paragraph(doc, f"{Aurora.legal_name}", indent=0)

    doc.save(str(output_path))


def gen_creative_brief(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "CREATIVE BRIEF — AURORA BUILT CAMPAIGN", size=14)
    subtitle(doc, f"For: {Marketing.creative_agency}")
    subtitle(doc, f"From: {Marketing.cmo}, Aurora CMO")
    subtitle(doc, f"Date: {date_long(date(2026, 4, 8))}")

    memo_heading(doc, "Campaign Snapshot")
    paragraph(doc, f"Campaign Name: \"{Marketing.campaign_name}\"", indent=0)
    paragraph(doc, f"Duration: H2 2026 (June 1 — December 31)", indent=0)
    paragraph(doc, f"Budget: {usd(Marketing.campaign_budget)} (creative + media + PR)", indent=0)
    paragraph(doc, f"Creative Lead: TBD by Wieden+Kennedy", indent=0)

    memo_heading(doc, "The Challenge")
    paragraph(doc, "Aurora's three divisions operate at high quality but lack a unifying brand presence. Customers know specific Aurora subsidiary brands (Polaris, Aurora Industrial Properties) but don't recognize Aurora Holdings as a coherent entity. We need to introduce Aurora as a meaningful brand — not just a holding company name.", align="justify")

    memo_heading(doc, "The Audience")
    paragraph(doc, "Primary: Senior decision-makers (VPs, plant managers, procurement directors) at industrial customers. They are mid-career professionals who care about reliability, technical capability, and supplier longevity. They subscribe to industry publications, attend major trade shows, and are skeptical of marketing.", align="justify")
    paragraph(doc, "Secondary: Real estate investors and capital partners considering Aurora as a co-investor or counterparty.", align="justify")

    memo_heading(doc, "The Insight")
    paragraph(doc, "In the specialty industrial market, customers don't buy from companies — they buy from operators. The brands that win are the ones whose ownership structure and operational philosophy create reliability across decades. Aurora's family-rooted, long-horizon holding structure is structurally different from public-company peers, and this difference is meaningful to customers.", align="justify")

    memo_heading(doc, "The Single Idea")
    paragraph(doc, "Aurora Built. The integrated industrial holding company that builds, operates, and holds for the long term.", indent=0, bold=True)

    memo_heading(doc, "Key Messages")
    paragraph(doc, "1. We don't extract — we build.", indent=0)
    paragraph(doc, "2. We are private and patient — long-horizon by design.", indent=0)
    paragraph(doc, "3. We unify across industries because the operational disciplines transfer.", indent=0)
    paragraph(doc, "4. We invest behind the strongest competitive positions.", indent=0)

    memo_heading(doc, "Creative Considerations")
    paragraph(doc, "1. Tone: confident, deliberate, understated. Aurora doesn't need to shout.", indent=0)
    paragraph(doc, "2. Visual identity: industrial sophistication. Reference architectural photography (think CRE asset photography), not consumer-product photography.", indent=0)
    paragraph(doc, "3. Avoid: overuse of \"innovation,\" \"transformation,\" or other consultant-speak. Aurora's customers find that empty.", indent=0)
    paragraph(doc, "4. Tagline: \"Aurora Built.\" Use this consistently across all touchpoints.", indent=0)
    paragraph(doc, "5. Channels: this campaign launches with print + digital trade media, then expands to LinkedIn-led B2B social, industry-event sponsorship (3 events H2 2026), and CEO thought-leadership pieces.", indent=0)

    memo_heading(doc, "Deliverables Required")
    paragraph(doc, "1. Brand book + brand guidelines (style guide, color palette, photography direction).", indent=0)
    paragraph(doc, "2. Master campaign film (60-second; for trade events + CEO thought leadership).", indent=0)
    paragraph(doc, "3. Print campaign (4 executions for industry trade publications).", indent=0)
    paragraph(doc, "4. Digital banner + LinkedIn ad (8 variations).", indent=0)
    paragraph(doc, "5. Industry-event collateral (booth design, brochures, swag).", indent=0)

    memo_heading(doc, "Timeline")
    paragraph(doc, "1. Week 1-3: Strategic framework + concept development (April 8 - April 28).", indent=0)
    paragraph(doc, "2. Week 4-6: Concept refinement + master film direction (April 29 - May 19).", indent=0)
    paragraph(doc, "3. Week 7-10: Production (May 20 - June 16).", indent=0)
    paragraph(doc, "4. Week 11-12: Final delivery + market launch preparation (June 17 - July 1).", indent=0)
    paragraph(doc, "5. Launch: July 1, 2026.", indent=0)

    paragraph(doc, "/s/ Stephanie L. Aldrin", indent=0, italic=True)
    paragraph(doc, f"{Marketing.cmo}, Chief Marketing Officer", indent=0, bold=True)
    paragraph(doc, f"Aurora Holdings, Inc.", indent=0)

    doc.save(str(output_path))


def gen_campaign_performance_dashboard(output_path: Path) -> None:
    """Performance dashboard — XLSX with channel-level metrics."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Campaign Performance"

    HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    HDR_FILL = PatternFill("solid", fgColor="1F4E78")
    LBL = Font(name="Calibri", size=11, bold=True)
    BODY = Font(name="Calibri", size=10)
    CURRENCY = '"$"#,##0'
    PERCENT = "0.0%"

    ws.merge_cells("A1:G1")
    ws.cell(row=1, column=1, value=f"\"AURORA BUILT\" CAMPAIGN — PERFORMANCE DASHBOARD").font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    ws.cell(row=1, column=1).alignment = Alignment(horizontal="center")

    ws.merge_cells("A2:G2")
    ws.cell(row=2, column=1, value="Q3 2026 — 90 Days Post-Launch (July 1 — September 30, 2026)").font = Font(name="Calibri", size=10, italic=True)

    headers = ["Channel", "Spend", "Impressions", "Clicks", "CTR", "Engagement", "Notes"]
    for col, h in enumerate(headers, start=1):
        c = ws.cell(row=4, column=col, value=h)
        c.font = HDR
        c.fill = HDR_FILL

    channels = [
        ("LinkedIn Sponsored Content (B2B)", 1_240_000, 8_400_000, 47_200, 0.562, "12,400 follows + 3,200 demo requests", "Strongest channel; high-quality engagement from VP-level industrials"),
        ("Trade Print Publications", 480_000, 1_200_000, "n/a", "n/a", "Brand awareness lift +6.2% in surveyed audience", "Industrial Distribution, Construction Executive, Coatings World"),
        ("Industry Trade Event Sponsorships", 920_000, 245_000, "n/a", "n/a", "1,840 booth visits / 72 qualified leads", "NACE Conference, ABA Industrial Conference, Specialty Coatings Expo"),
        ("Industry Webinars (Aurora-led)", 145_000, 12_400, 2_100, 0.169, "1,420 attendees / 285 follow-up requests", "Aurora-hosted thought leadership"),
        ("Programmatic B2B Display", 285_000, 24_500_000, 73_500, 0.300, "Brand recall +4.8% vs control", "Geo-targeted to industrial markets"),
        ("PR + Earned Media", 320_000, 18_400_000, "n/a", "n/a", "47 quality mentions in tier-1 trade pubs", "Edelman PR; CEO thought-leadership cadence"),
        ("CEO Speaking Opportunities", 75_000, 8_400, 0, 0, "8 keynotes; 2,400 in-person attendees", "Whitfield CEO speaking events"),
        ("Subtotal Spend", 3_465_000, None, None, None, None, "23% of campaign budget through Q3"),
    ]
    for i, channel in enumerate(channels, start=5):
        for j, v in enumerate(channel, start=1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.font = LBL if "Subtotal" in str(channel[0]) else BODY
            if j == 2:
                cell.number_format = CURRENCY
            elif j in (3, 4):
                if isinstance(v, (int, float)):
                    cell.number_format = '#,##0'
            elif j == 5:
                if isinstance(v, (int, float)):
                    cell.number_format = PERCENT
            cell.alignment = Alignment(wrap_text=True, vertical="top")

    # Brand metrics
    metrics_row = 5 + len(channels) + 2
    ws.cell(row=metrics_row, column=1, value="BRAND METRICS PROGRESS").font = Font(name="Calibri", size=12, bold=True, color="1F4E78")
    ws.cell(row=metrics_row + 1, column=1, value="Metric").font = LBL
    ws.cell(row=metrics_row + 1, column=2, value="Baseline").font = LBL
    ws.cell(row=metrics_row + 1, column=3, value="Q3 2026").font = LBL
    ws.cell(row=metrics_row + 1, column=4, value="Target (EOY 2026)").font = LBL
    ws.cell(row=metrics_row + 1, column=5, value="On Track?").font = LBL

    metric_rows = [
        ("Aided brand awareness", f"{Marketing.aided_brand_awareness_baseline}%", "32%", f"{Marketing.aided_brand_awareness_target}%", "Yes"),
        ("Net Promoter Score", str(Marketing.nps_baseline), "45", str(Marketing.nps_target), "Yes"),
        ("Inbound qualified leads (YoY)", "Baseline", "+24%", "+35%", "Yes"),
        ("Time-to-fill key roles", "87 days", "82 days", "65 days", "Slightly behind"),
        ("Industry trade-press mentions", "12 / quarter", "47 / quarter", "60 / quarter", "Yes"),
    ]
    for i, row in enumerate(metric_rows, start=metrics_row + 2):
        for j, v in enumerate(row, start=1):
            ws.cell(row=i, column=j, value=v).font = BODY

    widths = [40, 14, 16, 14, 10, 38, 50]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "B5"

    wb.save(str(output_path))


def gen_pr_plan(output_path: Path) -> None:
    doc = docx.Document()
    configure_document(doc)
    add_page_numbers(doc)

    title(doc, "PUBLIC RELATIONS STRATEGY", size=14)
    subtitle(doc, f"Aurora 2026 Brand Refresh — PR Workstream")
    subtitle(doc, f"Prepared by: {Marketing.pr_agency}")

    memo_heading(doc, "Strategic Objectives")
    paragraph(doc, "1. Establish Aurora Holdings as a known and credible voice in specialty industrial sectors.", indent=0)
    paragraph(doc, "2. Secure 60+ tier-1 trade-press mentions in 2026.", indent=0)
    paragraph(doc, "3. Position Margaret R. Whitfield as a recognized thought leader in industrial-holding company discourse.", indent=0)
    paragraph(doc, "4. Build a steady drumbeat of news around Aurora's strategic initiatives (Polaris acquisition, Lakeside development, Project Asteria, HR transformation).", indent=0)

    memo_heading(doc, "PR Approach")
    paragraph(doc, "Three-pronged: (1) earned media; (2) thought leadership; (3) executive visibility.", align="justify")

    memo_heading(doc, "Earned Media Strategy")
    paragraph(doc, "Tier 1 priorities: WSJ, Bloomberg, Reuters, Industry Week, Industrial Distribution, Coatings World, Engineering News-Record, Construction Executive.", indent=0)
    paragraph(doc, "Tier 2: Forbes, Fortune, Barron's, Quartz, Axios, regional business journals.", indent=0)
    paragraph(doc, "Cadence: 4-6 proactive press outreach moments per quarter; 100% response rate to journalist inquiries within 4 hours.", indent=0)

    memo_heading(doc, "Thought Leadership Topics — H2 2026 Cadence")
    paragraph(doc, "1. \"Why Long-Horizon Capital Wins in Specialty Industrials\" — CEO byline, July 2026 (Industry Week).", indent=0)
    paragraph(doc, "2. \"The Case for Sectoral Diversification at Family-Rooted Holding Companies\" — CFO byline, August 2026 (Wall Street Journal Op-Ed pursuit).", indent=0)
    paragraph(doc, "3. \"What We Learned in 12 Years of Specialty Industrial M&A\" — CEO byline, September 2026 (Forbes Innovation submission).", indent=0)
    paragraph(doc, "4. \"Building East Bay's Next Industrial Hub: A Decade-Long Investment Thesis\" — COO + Asset Mgmt CEO bylines, October 2026 (Industrial Real Estate, Bisnow).", indent=0)
    paragraph(doc, "5. \"How Aurora Built Its 2027 HR Transformation\" — CHRO byline, November 2026 (HR Executive, SHRM).", indent=0)
    paragraph(doc, "6. Year-end roundup: \"Aurora 2026 in Review and What's Next\" — CEO byline, December 2026 (multiple outlets).", indent=0)

    memo_heading(doc, "Executive Visibility")
    paragraph(doc, "1. Margaret R. Whitfield — CEO speaking opportunities: 12 keynote engagements in 2026 (current: 8). Target additions: ABA Industrial Conference (June); Aspen Ideas Festival (July); SXSW Industrial track (March 2027).", indent=0)
    paragraph(doc, "2. David A. Reyes — CFO targeted thought leadership and investor-event appearances (PE Industry Insights forum, October).", indent=0)
    paragraph(doc, "3. Jonathan T. Marsh — COO industrial-development panels (BAREIT and Bisnow West Coast forums).", indent=0)

    memo_heading(doc, "Crisis Communications Preparedness")
    paragraph(doc, "1. Cabrera FLSA litigation — preparedness strategy in place (drafted holding statements; key spokespersons identified; legal coordination protocol established).", indent=0)
    paragraph(doc, "2. Project Cardinal HR investigation — drafted holding statements for internal-only communications and limited-disclosure scenarios; communications strategy approved by GC.", indent=0)
    paragraph(doc, "3. Polaris acquisition closing — drafted positive announcement for closing day.", indent=0)
    paragraph(doc, "4. Quarterly war-game on hypothetical scenarios.", indent=0)

    paragraph(doc, "/s/ Renaud Q. Vallieres + Edelman team", indent=0, italic=True)
    paragraph(doc, f"{Marketing.brand_director} + {Marketing.pr_agency}", indent=0, bold=True)

    doc.save(str(output_path))


def gen_customer_segmentation(output_path: Path) -> None:
    """Customer segmentation analysis — XLSX."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Customer Segmentation"

    HDR = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    HDR_FILL = PatternFill("solid", fgColor="1F4E78")
    LBL = Font(name="Calibri", size=11, bold=True)
    BODY = Font(name="Calibri", size=10)

    ws.merge_cells("A1:H1")
    ws.cell(row=1, column=1, value="AURORA INDUSTRIAL CUSTOMER SEGMENTATION — Q2 2026").font = Font(name="Calibri", size=14, bold=True, color="1F4E78")
    ws.cell(row=1, column=1).alignment = Alignment(horizontal="center")

    headers = ["Segment", "Size (Customers)", "Annual Spend Avg", "Total Revenue Contribution", "Growth Trajectory", "Churn Risk", "Strategic Importance", "Recommendation"]
    for col, h in enumerate(headers, start=1):
        c = ws.cell(row=3, column=col, value=h)
        c.font = HDR
        c.fill = HDR_FILL
        c.alignment = Alignment(horizontal="center", wrap_text=True)

    segments = [
        ("Anchor Industrial Customers (top 10)", 10, "$28.3M", "$283M (60% of revenue)", "+8.6% YoY", "Low (long contracts; deep technical specs)", "CRITICAL", "Dedicated account team; quarterly executive check-ins; strategic planning partnership"),
        ("Mid-Market Industrial (next 90)", 90, "$3.2M", "$288M (61% of revenue) — overlapping segment", "+11.2% YoY", "Medium (relationships less institutional)", "HIGH", "Sales-led; quarterly health checks; cross-sell adhesives into coatings customers"),
        ("Distributors / Channel Partners (50)", 50, "$1.8M", "$90M (19% of revenue)", "+5.4% YoY", "Medium-High (commodity pressure)", "MEDIUM", "Refresh distribution agreements; specialty product focus; consolidate where appropriate"),
        ("Long-Tail (1,200 small accounts)", 1_200, "$25K", "$30M (6% of revenue)", "+4.8% YoY", "High (price-sensitive)", "LOW", "Self-service portal; channel via distributors; reduce direct-sales touchpoints"),
        ("Strategic Future Customers (target list)", 80, "—", "—", "Acquisition opportunity", "—", "STRATEGIC", "Targeted pursuit by senior sales leadership; investor-relationship-style engagement"),
    ]
    for i, seg in enumerate(segments, start=4):
        for j, v in enumerate(seg, start=1):
            cell = ws.cell(row=i, column=j, value=v)
            cell.font = BODY
            cell.alignment = Alignment(wrap_text=True, vertical="top")

    widths = [38, 16, 18, 30, 20, 32, 18, 50]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    wb.save(str(output_path))


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

DOCUMENTS = [
    ("01_Brand_Strategy_Brief.docx", gen_brand_strategy_brief),
    ("02_Creative_Brief_Aurora_Built.docx", gen_creative_brief),
    ("03_Campaign_Performance_Dashboard.xlsx", gen_campaign_performance_dashboard),
    ("04_PR_Strategy_Plan.docx", gen_pr_plan),
    ("05_Customer_Segmentation_Analysis.xlsx", gen_customer_segmentation),
]


def generate_all(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, gen_fn in DOCUMENTS:
        p = output_dir / filename
        gen_fn(p)
        paths.append(p)
    return paths


# Aurora reference (used in CMO sign-off)
from .facts import Aurora
