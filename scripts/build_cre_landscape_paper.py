#!/usr/bin/env python
"""Build the Cyrenza CRE Landscape & AI-Partner Thesis research paper as a B&W PDF.

Same professional academic layout as scripts/build_research_paper.py
(Times-Roman, grayscale only). Content from docs/research/
cre_landscape_and_ai_thesis.md — the merged deep-research output (verified
US/global claims + a dedicated SA pass + session competitive/pricing data).

    .venv/bin/python -m scripts.build_cre_landscape_paper
Output: docs/research/cre_landscape_and_ai_thesis.pdf
"""
from __future__ import annotations

import pathlib

from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    KeepTogether,
    ListFlowable,
    ListItem,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

BLACK = "#000000"
DKGRAY = "#222222"
MIDGRAY = "#555555"
LTGRAY = "#999999"
HAIR = "#BBBBBB"
BOXBG = "#F2F2F2"

OUT = pathlib.Path(__file__).resolve().parent.parent / "docs" / "research"
OUT.mkdir(parents=True, exist_ok=True)
PDF = OUT / "cre_landscape_and_ai_thesis.pdf"

ss = getSampleStyleSheet()


def _st(name, **kw):
    return ParagraphStyle(name, **kw)


TITLE = _st("CTitle", fontName="Times-Bold", fontSize=22, leading=26,
            alignment=TA_CENTER, textColor=BLACK, spaceAfter=8)
SUBTITLE = _st("CSub", fontName="Times-Italic", fontSize=12.5, leading=16.5,
               alignment=TA_CENTER, textColor=DKGRAY, spaceAfter=24)
AUTHORLINE = _st("CAuth", fontName="Times-Roman", fontSize=11, leading=15,
                 alignment=TA_CENTER, textColor=BLACK)
META = _st("CMeta", fontName="Helvetica", fontSize=8.5, leading=12,
           alignment=TA_CENTER, textColor=MIDGRAY)
ABSTRACT_H = _st("AbsH", fontName="Times-Bold", fontSize=11, leading=14,
                 alignment=TA_CENTER, textColor=BLACK, spaceBefore=10, spaceAfter=6)
ABSTRACT = _st("Abs", fontName="Times-Roman", fontSize=9.6, leading=13.6,
               alignment=TA_JUSTIFY, textColor=DKGRAY, leftIndent=18, rightIndent=18)
H1 = _st("H1", fontName="Times-Bold", fontSize=13.5, leading=16,
         textColor=BLACK, spaceBefore=16, spaceAfter=6, keepWithNext=True)
H2 = _st("H2", fontName="Times-Bold", fontSize=11.2, leading=14,
         textColor=BLACK, spaceBefore=10, spaceAfter=3, keepWithNext=True)
BODY = _st("Body", fontName="Times-Roman", fontSize=10.2, leading=14.2,
           alignment=TA_JUSTIFY, textColor=BLACK, spaceAfter=6)
BULLET = _st("Bul", fontName="Times-Roman", fontSize=10.2, leading=13.6,
             alignment=TA_LEFT, textColor=BLACK)
CALL = _st("Call", fontName="Times-Italic", fontSize=10.6, leading=15,
           alignment=TA_LEFT, textColor=BLACK)
CELL = _st("Cell", fontName="Helvetica", fontSize=8.0, leading=10.2, textColor=BLACK)
CELLH = _st("CellH", fontName="Helvetica-Bold", fontSize=8.0, leading=10.2, textColor="#FFFFFF")
REF = _st("Ref", fontName="Times-Roman", fontSize=8.4, leading=11.4,
          alignment=TA_LEFT, textColor=DKGRAY, spaceAfter=2.5)
FOOT = _st("Foot", fontName="Times-Italic", fontSize=8.4, leading=11,
           alignment=TA_LEFT, textColor=MIDGRAY, spaceBefore=2)

story = []


def H(txt):  # noqa: N802 — mini-DSL house style
    story.append(Paragraph(txt, H1))


def Hh(txt):  # noqa: N802 — mini-DSL house style
    story.append(Paragraph(txt, H2))


def P(txt):  # noqa: N802 — mini-DSL house style
    story.append(Paragraph(txt, BODY))


def bullets(items):
    items2 = [ListItem(Paragraph(t, BULLET), leftIndent=12, value=None) for t in items]
    story.append(ListFlowable(items2, bulletType="bullet", bulletChar="&#8211;",
                              bulletFontName="Times-Roman", bulletFontSize=10,
                              leftIndent=14, spaceAfter=6))


def callout(txt):
    box = Table([[Paragraph(txt, CALL)]], colWidths=[15.4 * cm])
    box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BOXBG),
        ("BOX", (0, 0), (-1, -1), 0.75, BLACK),
        ("LINEBEFORE", (0, 0), (0, -1), 2.4, BLACK),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 9),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
    ]))
    story.append(Spacer(1, 3))
    story.append(box)
    story.append(Spacer(1, 7))


def table(headers, rows, colw, caption=None):
    data = [[Paragraph(h, CELLH) for h in headers]]
    for r in rows:
        data.append([Paragraph(str(c), CELL) for c in r])
    t = Table(data, colWidths=colw, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BLACK),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ("LINEBELOW", (0, 0), (-1, 0), 0.5, BLACK),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, HAIR),
        ("BOX", (0, 0), (-1, -1), 0.6, BLACK),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), ["#FFFFFF", "#F6F6F6"]),
    ]))
    blk = [t]
    if caption:
        blk.append(Spacer(1, 2))
        blk.append(Paragraph(caption, FOOT))
    blk.append(Spacer(1, 8))
    story.append(KeepTogether(blk))


# ==========================================================================
# TITLE PAGE
# ==========================================================================
story.append(Spacer(1, 2.0 * cm))
story.append(Paragraph("&#8212;&nbsp;&nbsp;CYRENZA RESEARCH&nbsp;&nbsp;&#8212;", META))
story.append(Spacer(1, 0.5 * cm))
story.append(Paragraph(
    "The Commercial Real Estate Landscape &amp; the AI-Partner Thesis", TITLE))
story.append(Paragraph(
    "How CRE works, why, and where AI creates value &#8212; the United "
    "States, the world, and South Africa", SUBTITLE))
story.append(Paragraph("Cyrenza, Inc.", AUTHORLINE))
story.append(Spacer(1, 0.2 * cm))
story.append(Paragraph("Research &amp; Strategy Paper &nbsp;|&nbsp; June 2026", META))
story.append(Spacer(1, 0.15 * cm))
story.append(Paragraph(
    "Confidential. Evidence tags: [CERTAIN] verified (adversarial 3-vote) "
    "&middot; [LIKELY] extracted, verification incomplete &middot; "
    "[EST] estimated / thin data.", META))
story.append(Spacer(1, 0.9 * cm))

story.append(Paragraph("ABSTRACT", ABSTRACT_H))
story.append(Paragraph(
    "Commercial Real Estate is a $3.5-trillion-of-US-GDP, 20.4-million-job "
    "industry [CERTAIN] that runs on manual analytical labour &#8212; "
    "analysts and valuers hand-building rent rolls, lease abstracts, "
    "underwriting models, credit memos, and investment-committee memos in "
    "Excel and Word, deal by deal. The software that supports this work is a "
    "fraction of what is actually spent: the services-to-software spend "
    "ratio is approximately 6:1 [CERTAIN]. The prize, therefore, is not "
    "selling a tool (a per-seat copilot) but doing the work (an "
    "output-priced autopilot) &#8212; and the work budget dwarfs the tool "
    "budget. Because a wrong number in CRE misprices an asset by millions "
    "and ends careers, the work can only be sold if it is verifiable: every "
    "figure traceable to its source and able to survive adversarial review. "
    "That verification layer is the durable moat, and it is the seat no "
    "incumbent yet holds &#8212; the operational AI layers (leasing, "
    "accounting, fund administration) are taken; the deal-desk analytical "
    "layer is open. This paper maps the whole CRE industry and its capital "
    "lifecycle across the United States and South Africa, contrasts the two "
    "markets, quantifies where AI partners with the professional, and lays "
    "out the Harvey-for-legal playbook applied to CRE. Its strategic "
    "conclusion: build and prove the verification engine in South Africa, "
    "where it is cheap to reach; monetize the same engine in the US and "
    "globally, where willingness-to-pay is roughly five times higher.",
    ABSTRACT))
story.append(NextPageTemplate("body"))
story.append(PageBreak())

# ==========================================================================
# 1. INDUSTRY MAP
# ==========================================================================
H("1.&nbsp;&nbsp;The industry map &#8212; how the money moves")
P("CRE is not one business; it is a stack of specialist businesses arranged "
  "around a single asset. The fastest way to see the whole industry is to "
  "read the revenue lines of <b>CBRE &#8212; the world's largest CRE "
  "services firm, $35.8bn total / $20.9bn net revenue in 2024</b> [CERTAIN] "
  "&#8212; because CBRE does almost all of it.")
table(
    ["Segment / line", "2024 net rev", "What the work is", "Revenue model"],
    [["Facilities management", "$6,907M (19.3%)", "Running occupiers' building portfolios", "Recurring outsourcing fee"],
     ["Project / dev. mgmt", "$3,433M + $388M", "Fit-outs, construction oversight", "Fee % of project"],
     ["<b>Advisory leasing</b>", "$3,932M (11.0%)", "Matching tenants to space", "<b>Commission on lease value</b>"],
     ["Property management", "$2,123M (5.9%)", "Day-to-day building operation", "% of collections"],
     ["<b>Capital markets &#8212; sales</b>", "$1,774M (5.0%)", "<b>Investment-sales brokerage</b>", "<b>Commission on sale price</b>"],
     ["<b>Mortgage origination</b>", "$596M (1.7%)", "<b>Placing CRE debt</b>", "Origination fee"],
     ["<b>Valuation</b>", "$751M (2.1%)", "Independent appraisal of value", "Fee per instruction"],
     ["Loan servicing", "$331M (0.9%)", "Administering loans post-close", "Recurring servicing fee"]],
    [3.7 * cm, 2.7 * cm, 5.4 * cm, 4.0 * cm],
    caption="Table 1. CBRE 2024 net-revenue lines [CERTAIN, CBRE 10-K]. The bold lines "
            "are the deal/capital wedge Cyrenza targets &#8212; all fee-on-transaction.")
P("Two structural truths leap out. <b>(1)</b> The industry is splitting into "
  "<i>resilient</i> recurring revenue (facilities, property management, "
  "servicing, valuation) versus <i>transactional</i> deal revenue (sales, "
  "leasing, origination, carry), and CBRE is deliberately shifting toward "
  "the resilient kind. <b>(2)</b> The deal/capital lines &#8212; leasing, "
  "investment sales, debt origination, valuation &#8212; are fee-on-"
  "transaction: the firm eats only when a deal closes, so anything that "
  "lets a team do <i>more deals with the same headcount</i> is worth real "
  "money to them.")
P("<b>The named players.</b> The top brokerage tier is a concentrated "
  "oligopoly &#8212; CBRE (~$191bn investment sales), Newmark ($70.4bn), "
  "Colliers ($69.5bn), Cushman &amp; Wakefield ($59.8bn), and JLL [LIKELY]. "
  "Around them sit the <i>investors</i> (REITs, private-equity real-estate "
  "funds, open/closed-end funds, family offices, pension and sovereign LPs); "
  "the <i>lenders</i> (money-center and regional banks, debt funds, "
  "life-cos, agencies for multifamily, and the ~$1.8tn US CMBS market); and "
  "the <i>service layer</i> (appraisers, environmental and title, CRE "
  "lawyers, property and asset managers, developers). Every deal pulls in "
  "five to ten of these counterparties.")
callout("CBRE alone nets ~$21bn &#8212; overwhelmingly labour, not software. "
        "Multiplied across the oligopoly, the buy-side, and the lenders, the "
        "CRE services / labour pool dwarfs the ~$50bn global CRE-software "
        "market. That gap is the services-as-software opportunity.")

# ==========================================================================
# 2. PEOPLE + LIFECYCLE
# ==========================================================================
H("2.&nbsp;&nbsp;The people and the deal lifecycle")
P("The career ladder mirrors investment banking: <b>Analyst &#8594; "
  "Associate &#8594; VP &#8594; Director &#8594; MD / Partner</b>, plus the "
  "specialists &#8212; broker, underwriter, credit officer, asset manager, "
  "appraiser / valuer &#8212; and the <i>Investment Committee</i> and the "
  "lender's <i>credit committee</i> that gate the capital. Analysts and "
  "associates build the models and memos; VPs and MDs run relationships and "
  "sign off. Everyone is accountable for a number, and a wrong number is "
  "catastrophic &#8212; which is why fast-but-unverifiable AI is useless to "
  "them and cited-and-checkable AI is adoptable.")
table(
    ["Lifecycle stage", "Analytical work product", "Who builds it", "Where the toil is"],
    [["Sourcing / screening", "Quick-look / deal-screen memo", "Analyst", "Reading teasers, sanity-checking stated NOI"],
     ["Underwriting", "<b>Underwriting model</b> (cash flow, returns)", "Analyst / Associate", "Re-keying rent rolls + financials into Excel"],
     ["Diligence", "<b>Lease abstracts, rent-roll normalization</b>, T-12", "Analyst (often offshored)", "~4&#8211;8 hrs/lease, ~10% error (manual)"],
     ["Valuation", "<b>Independent appraisal</b> (income-cap / DCF)", "External valuer", "On-site inspection + manual comp-pull"],
     ["Debt", "<b>Credit memo</b> (DSCR, LTV, covenants)", "Bank credit analyst", "Re-deriving the borrower's numbers"],
     ["IC approval", "<b>IC / investment memo</b> (30&#8211;40 pp)", "Associate / VP", "Assembling everything into a cited narrative"],
     ["Asset mgmt", "Asset / business plan, reforecasts", "Asset manager", "Re-pulling actuals vs underwriting"]],
    [3.0 * cm, 5.0 * cm, 3.0 * cm, 4.8 * cm],
    caption="Table 2. The deal/capital lifecycle and its work products [process LIKELY, "
            "Street of Walls]. The bold deliverables are Cyrenza's wedge.")
P("The investment-committee memo is typically <b>30&#8211;40 pages</b> "
  "covering executive summary, market, financials, risks, valuation, exit, "
  "and recommendation [LIKELY] &#8212; exactly the cited, multi-section "
  "deliverable Cyrenza's synthesis engine produces.")

# ==========================================================================
# 3. BROKEN WORK
# ==========================================================================
H("3.&nbsp;&nbsp;Where the work is broken, slow, and expensive")
bullets([
    "<b>Diligence is manual and offshored.</b> Lease abstraction runs ~4&#8211;8 "
    "hours and ~$90&#8211;250 per lease by paralegals (or ~$50&#8211;100 offshore); "
    "AI tools already undercut this to ~$15/lease. A single deal can carry "
    "dozens to hundreds of leases.",
    "<b>Re-keying is everywhere.</b> Rent rolls and financials arrive as "
    "PDFs and get hand-re-entered into the underwriting model &#8212; the most "
    "repeated, error-prone task on the desk.",
    "<b>The bottleneck is analyst-hours, not capital.</b> A team underwrites "
    "only as many deals as its analysts can model. That throughput cap is "
    "the real constraint AI relieves.",
    "<b>The cost of a wrong number is the whole deal</b> &#8212; an overstated "
    "NOI or a missed lease clause misprices an asset by millions. This is "
    "why verification is the product, not a feature.",
])

# ==========================================================================
# 4. INCUMBENT TOOLS
# ==========================================================================
H("4.&nbsp;&nbsp;The incumbent tools &#8212; and the gaps AI fills")
table(
    ["Tool", "What it is", "~Cost", "What it does NOT do"],
    [["<b>CoStar</b>", "The comps / lease / market <b>data</b> spine (US/UK/EU/AU)", "ACV ~$15,130 ($3k&#8211;$23k)", "Doesn't do the analytical work; <b>no Africa coverage</b>"],
     ["<b>ARGUS (Altus)</b>", "The CRE cash-flow / valuation modelling standard", "Per-seat SaaS / platform", "Doesn't read your documents or draft your memo"],
     ["Dealpath", "Deal / pipeline management", "Enterprise", "Workflow tracking, not analysis"],
     ["MRI / Yardi", "Property-management systems of record", "Enterprise", "Operations / accounting, not deal analysis"],
     ["Cherre / Bloomberg / Cap IQ", "Data aggregation / capital-markets data", "Enterprise", "Data feeds, not work product"],
     ["<b>Excel + Word</b>", "Where the model, rent roll, and memo are <i>built</i>", "&#8212;", "Everything manual; no extraction, no citation"]],
    [3.0 * cm, 4.6 * cm, 2.9 * cm, 5.3 * cm],
    caption="Table 3. Incumbents sell data and modelling shells; none do the work "
            "end-to-end with a verifiable output. That is the open lane.")

# ==========================================================================
# 5. THE AI THESIS
# ==========================================================================
H("5.&nbsp;&nbsp;The AI-partner thesis")
P("<b>The number behind the thesis.</b> Sequoia's services-as-software "
  "essay puts the services-to-software spend ratio at <b>~6:1</b> [CERTAIN]. "
  "The business-model shift is from selling tools (copilot, per-seat) to "
  "selling the work itself (autopilot, priced on output) &#8212; and the work "
  "budget dwarfs the tool budget. The recommended go-to-market is to wedge "
  "via the outsourced, intelligence-heavy task and expand into the larger "
  "insourced pool. That is, verbatim, the wedge-then-expand plan.")
P("<b>Where AI genuinely partners with (not replaces) the professional:</b>")
bullets([
    "<b>Extraction &amp; abstraction</b> &#8212; lease abstracts, rent-roll "
    "normalization, OM and financial parsing. Pure toil; highest-confidence "
    "automation; immediate ROI against the $90&#8211;250 manual cost.",
    "<b>Underwriting support</b> &#8212; building the cash-flow model from "
    "extracted inputs; running base / downside / upside.",
    "<b>Drafting cited memos</b> &#8212; credit memos, IC memos, valuation-"
    "support narratives, every number footnoted to its source.",
    "<b>Valuation support</b> &#8212; income-cap + DCF + comps assembled for a "
    "registered valuer or credit team to review and sign (decision support, "
    "not a signed opinion).",
    "<b>Deal screening</b> &#8212; triage a teaser into a go / no-go in minutes.",
])
P("The measurable value is the loaded cost of the hours replaced plus the "
  "deals-per-analyst lift &#8212; and adoption proof exists next door: Harvey "
  "self-reports <b>20+ hours saved per user per month</b> [LIKELY]. "
  "<b>Why verification is non-negotiable:</b> the professional is personally "
  "accountable for the number, so an AI memo is usable only if every figure "
  "is traceable and checkable. In a trust domain, cited-and-checkable beats "
  "fast-and-confident every time &#8212; the moat a thin model-wrapper cannot "
  "copy.")

# ==========================================================================
# 6. HARVEY PLAYBOOK
# ==========================================================================
H("6.&nbsp;&nbsp;The Harvey-for-CRE playbook")
P("<b>How Harvey won legal:</b> wedge on the high-toil, high-stakes "
  "drafting / research task; demand-grade trust (lawyers cannot use an "
  "un-checkable answer); land the top of the market (60+ of the AmLaw 100 "
  "[LIKELY]); expand from one task to &#8220;your AI legal team&#8221;; price "
  "per-seat into firms whose people bill enormous hourly rates. Result: "
  "$300M ARR and an $11bn valuation in roughly 3.5 years.")
P("<b>The analogous CRE path:</b> the wedge is the cited-extraction spine "
  "(lease abstract &#8594; rent roll &#8594; underwriting &#8594; credit / IC "
  "memo &#8594; valuation support); the trust requirement is identical; the "
  "expansion runs across the industry map of Table 1. <b>The differences "
  "that change the playbook:</b> CRE's data is messier and less centralized "
  "than case law &#8212; there is no legal-research-grade corpus, and no CoStar at "
  "all in South Africa &#8212; so whoever manufactures the structured-data "
  "layer owns a moat legal AI never had; CRE is numbers-first, so the "
  "verification problem is quantitative; and buyers are more fragmented than "
  "the AmLaw concentration.")
P("<b>The field:</b> the CRE-AI unicorns own the <i>operational</i> layers "
  "&#8212; EliseAI ($2.2bn, leasing / ops), Basis ($1.15bn, accounting), "
  "Juniper Square ($1.1bn, fund administration); CoStar is building AI on "
  "its data moat. <b>What is still open:</b> the deal-desk analytical and "
  "verification layer &#8212; the cited underwriting / credit / IC / valuation "
  "work product &#8212; has no breakout owner. That is the seat.")

# ==========================================================================
# 7. THE NUMBERS
# ==========================================================================
H("7.&nbsp;&nbsp;The numbers (the prize)")
table(
    ["Metric", "Figure", "Source / confidence"],
    [["US CRE contribution to GDP (2025)", "$3.5 trillion; 20.4M jobs", "NAIOP [CERTAIN]"],
     ["US CRE debt originated (2024)", "$498bn (+16%; 2022 peak $816bn)", "MBA [CERTAIN]"],
     ["Largest services firm (CBRE) net rev", "$20.9bn (mostly labour)", "CBRE 10-K [CERTAIN]"],
     ["<b>Services : software spend ratio</b>", "<b>~6 : 1</b>", "Sequoia [CERTAIN]"],
     ["Global CRE-software market", "~$26bn (2024) &#8594; ~$50bn (2032)", "Verified Mkt Research [EST]"],
     ["CRE-AI unicorns (2025)", "EliseAI $2.2B, Basis $1.15B, Juniper Sq $1.1B", "Press [LIKELY]"],
     ["CoStar (the data incumbent)", "~$13&#8211;17bn mkt cap; $3.2bn rev", "Market data [LIKELY]"],
     ["Proptech VC (2025)", "$16.7bn (+68% YoY); AI-native $4.5bn", "Commercial Observer [LIKELY]"]],
    [6.6 * cm, 5.4 * cm, 3.8 * cm],
    caption="Table 4. The CRE software market is ~$50bn, but the services / labour "
            "pool AI can capture is multiples larger (the 6:1 ratio).")

# ==========================================================================
# 8. SOUTH AFRICA
# ==========================================================================
H("8.&nbsp;&nbsp;South Africa &#8212; the proving ground")
P("South Africa is a superb design partner and proving ground but a "
  "marginal primary-revenue market, and one number forces that conclusion: "
  "<b>willingness-to-pay is roughly 5x compressed</b>. The SA analyst or "
  "valuer Cyrenza displaces earns ~$27&#8211;28k, not the ~$150k a US analyst "
  "costs [CERTAIN, Macdonald &amp; Co]. Price SA as a design partner; "
  "monetize the same engine globally.")
bullets([
    "<b>There is no CoStar in SA</b> (Africa is not on its roadmap). Data is "
    "fragmented across the Deeds Office, Rode, Lightstone (residential-"
    "strong), SAPOA (office-only), MSCI (institutional-only), and broker "
    "Excel. Harder product &#8212; but whoever builds the SA data layer owns it.",
    "<b>Anchor SA TAM on MSCI's ~R400bn of professionally-managed property</b>, "
    "not the &gt;R350bn listed-cap (Vukile ~65% Iberia, Growthpoint ~24% "
    "Australia &#8212; the listed sector is partly offshore).",
    "<b>A US model misprices every SA deal</b> without: gross / semi-gross "
    "leases (landlord absorbs opex, not triple-net); fixed ~8%/yr escalations "
    "(not CPI &#8212; year-5 ~36% above year-1); load-shedding diesel opex "
    "(Growthpoint R47m/6mo); ~9&#8211;11% cap rates as baseline (not distress); "
    "the REIT s25BB regime (75% income test + 60% gearing cap + a separate "
    "JSE 75% distribution rule).",
    "<b>MDA / MRI is the system of record at ~70% of SA's listed REITs</b> "
    "&#8212; the integration target.",
    "<b>The valuation + rent-roll + lease-abstract triplet is the highest-"
    "value document set</b>: SA lends on LTV struck off a mandatory "
    "independent SACPVP / IVS valuation built from the rent roll and leases. "
    "LTV, lending, and trust all converge there &#8212; that is the wedge.",
    "<b>Supply constraint = adoption argument:</b> only ~1,500 senior valuers "
    "exist in the entire country (2,452 registered).",
    "<b>Demand is real and funded:</b> Growthpoint already automates "
    "(1,100+ municipal invoices/mo via RPA partner 1ai); REdimension Capital "
    "closed a ~$14m proptech fund (Hyprop, Growthpoint, Burstone, RMB). The "
    "deal-desk analytical AI layer has no SA incumbent &#8212; greenfield.",
])

# ==========================================================================
# 9. US vs SA
# ==========================================================================
H("9.&nbsp;&nbsp;United States vs South Africa &#8212; the contrast that runs the strategy")
table(
    ["Dimension", "United States / global", "South Africa"],
    [["Market scale", "$3.5T GDP; $498bn debt/yr", "~R400bn institutional stock"],
     ["Willingness-to-pay", "High (analyst ~$150k)", "<b>~5x lower</b> (analyst ~$28k)"],
     ["Data substrate", "CoStar + ARGUS (rich, paid)", "<b>No CoStar</b> &#8212; build-your-own"],
     ["Lender market", "Fragmented; banks + debt funds + CMBS", "Concentrated bank club; <b>no CMBS</b>"],
     ["Leases", "Triple-net common", "Gross / semi-gross; fixed ~8% escalations"],
     ["Valuation regime", "50-state, USPAP, MAI", "National SACPVP, IVS, <b>mandatory</b>"],
     ["Regulator surface", "50+ state commissions", "2 national bodies (cleaner to target)"],
     ["Cap rates", "~4&#8211;7% prime", "~9&#8211;11% baseline"],
     ["AI incumbents (deal desk)", "Several point tools; slot open", "<b>None &#8212; greenfield</b>"]],
    [3.6 * cm, 6.1 * cm, 6.1 * cm],
    caption="Table 5. Build &amp; prove in SA (cheap, IVS-standardised, MDA-centric, "
            "2 national rulebooks); monetize in the US/global (5x WTP, richer data).")
P("The thing that makes SA hard to monetize (no CoStar, fragmented data) is "
  "the thing that, once solved, becomes the defensible data moat.")

# ==========================================================================
# 10. CONCLUSION
# ==========================================================================
H("10.&nbsp;&nbsp;The Cyrenza conclusion")
bullets([
    "<b>Sell the work, not the seat.</b> The 6:1 services-to-software ratio is "
    "the whole reason this is a big company. Price on output, anchored to the "
    "loaded cost of the hours replaced &#8212; not on a software licence.",
    "<b>The wedge is the cited-extraction spine</b> (lease abstract &#8594; rent "
    "roll &#8594; underwriting &#8594; credit / IC memo &#8594; valuation "
    "support): highest-toil, highest-stakes, most-verifiable, and convergent "
    "with the mandatory-valuation trust gate.",
    "<b>Verification is the moat.</b> Where a wrong number ends careers, "
    "&#8220;cited and checkable&#8221; is the only adoptable form of AI. "
    "Cyrenza's provenance + resolution gates are the product, not a feature.",
    "<b>Geography: SA proves, global pays.</b> Don't price SA like the US; do "
    "use it to build the product the US will pay 5x for.",
    "<b>The slot is open.</b> EliseAI / Basis / Juniper Square own ops, "
    "accounting, and admin; the deal-desk analytical and verification layer "
    "has no owner. That is the Harvey-of-CRE seat &#8212; and it is empty.",
])
callout("CRE + finance is not two markets; it is one capital lifecycle. The "
        "deal/capital side of CRE <i>is</i> finance work &#8212; debt placement, "
        "credit, structured finance, CMBS &#8212; and the credit memo and "
        "underwriting model are the same artifacts a finance desk produces.")

# ==========================================================================
# REFERENCES
# ==========================================================================
story.append(PageBreak())
H("References")
refs = [
    "[R1] CBRE Group, 2024 Annual Report / Form 10-K. ir.cbre.com. [CERTAIN]",
    "[R2] CBRE Group, Q4 &amp; Full-Year 2024 Financial Results. ir.cbre.com. [CERTAIN]",
    "[R3] Mortgage Bankers Association, 2024 Commercial Real Estate / Multifamily Finance Annual Origination Volume Summation (CRE lending $498bn, +16%). mba.org. [CERTAIN]",
    "[R4] NAIOP Research Foundation, Economic Impacts of Commercial Real Estate, 2026 edition ($3.5T GDP, 20.4M jobs). naiop.org. [CERTAIN]",
    "[R5] NAIOP, Contributions of CRE to the U.S. Economy, 2024 ($2.5T GDP, 15M jobs). naiop.org. [CERTAIN]",
    "[R6] Sequoia Capital, &#8220;Services: The New Software&#8221; (services-to-software spend ~6:1; autopilot vs copilot). sequoiacap.com. [CERTAIN]",
    "[R7] CommercialSearch, Top Commercial Real Estate Brokerage Firms (CBRE / Newmark / Colliers / Cushman investment-sales volumes). commercialsearch.com. [LIKELY]",
    "[R8] Street of Walls, Private Equity Investment Process &amp; the Preliminary Investment Memorandum (30&#8211;40 pp). streetofwalls.com. [LIKELY]",
    "[R9] Vendr, CoStar buyer-guide (average contract value $15,130; $3k&#8211;$23k). vendr.com. [LIKELY]",
    "[R10] Harvey AI, product site (20+ hours saved/user/month; AmLaw adoption). harvey.ai. [LIKELY]",
    "[R11] Lextract, AI lease-abstraction pricing ($15/lease, 126 fields). lextract.io.",
    "[R12] Macdonald &amp; Company, 2024/25 South Africa Real Estate Salary Survey (analyst / valuer ~ZAR 510&#8211;530k). macdonaldandcompany.com. [CERTAIN]",
    "[R13] SACPVP, Annual Report 2023/24 (2,452 registered valuers, ~1,500 senior) and South African Valuation Standards (SAVS adopts IVS). sacpvp.co.za. [CERTAIN]",
    "[R14] SARS, Interpretation Note 97 (Issue 3) &#8212; Taxation of REITs (s25BB 75% income test). sars.gov.za. [CERTAIN]",
    "[R15] JSE Listings Requirements (REIT: GAV &#8805; R300m, gearing &#8804; 60%, 75% income, 75% distribution). jse.co.za. [CERTAIN]",
    "[R16] Absa / MSCI South Africa Annual Property Index 2025 (~R400bn institutional). cib.absa.africa. [CERTAIN]",
    "[R17] Nedbank CIB Property Finance &#8212; &#8220;Africa's largest commercial real estate financier, &gt;US$10.3bn.&#8221; Farmers Review Africa, May 2025. [CERTAIN]",
    "[R18] Property Wheel, Growthpoint automates municipal invoice processing with 1ai (1,100+ invoices/mo, ~160 hrs). Oct 2024. [CERTAIN]",
    "[R19] allAfrica, REdimension Capital ~ZAR 250m (~US$14m) proptech fund close. Sept 2025. [CERTAIN]",
    "[R20] Bizcommunity / News24, Growthpoint diesel R47m/6mo; Emira R16.6m/6mo (load-shedding opex). Feb 2023. [CERTAIN]",
    "[R21] WatchProp / Rode Report Q4 2025 (SA cap rates ~9&#8211;11%, escalations ~8%). [CERTAIN]",
    "[R22] Moneyweb, SA REITs 2024 review (SA Listed Property +29%; office vacancies CT 6.5% / JHB 16.7%). [LIKELY]",
]
for r in refs:
    story.append(Paragraph(r, REF))
story.append(Spacer(1, 6))
story.append(Paragraph(
    "Methodology &amp; sourcing note: the US/global findings come from a "
    "deep-research fan-out (~113 agents, ~500 searches / fetches) whose "
    "adversarial-verification and synthesis steps were interrupted by a "
    "usage limit; the verified-set claims (tagged [CERTAIN]) passed a "
    "3-vote check, the [LIKELY] claims were extracted but not yet verified, "
    "and one refuted claim was excluded. The South-African findings come "
    "from a dedicated research pass (~50 searches, ~30 fetches) against "
    "SA-authoritative primary sources. Thinnest evidentiary areas, flagged "
    "[EST]: SA bank CRE-debt total, SA DSCR conventions, SA commercial fee "
    "percentages, SA CRE-software TAM, and the SA practitioner headcount.",
    FOOT))


# --------------------------------------------------------------------------
# Page furniture
# --------------------------------------------------------------------------
def _title_page(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(BLACK)
    canvas.setLineWidth(1.1)
    canvas.line(3.0 * cm, A4[1] - 2.2 * cm, A4[0] - 3.0 * cm, A4[1] - 2.2 * cm)
    canvas.setLineWidth(0.5)
    canvas.line(3.0 * cm, 2.0 * cm, A4[0] - 3.0 * cm, 2.0 * cm)
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(MIDGRAY)
    canvas.drawCentredString(A4[0] / 2, 1.55 * cm,
                             "Cyrenza, Inc. · Confidential Research Paper · June 2026")
    canvas.restoreState()


def _body_page(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(HAIR)
    canvas.setLineWidth(0.5)
    canvas.line(2.4 * cm, A4[1] - 1.6 * cm, A4[0] - 2.4 * cm, A4[1] - 1.6 * cm)
    canvas.setFont("Helvetica", 7.3)
    canvas.setFillColor(MIDGRAY)
    canvas.drawString(2.4 * cm, A4[1] - 1.45 * cm, "CYRENZA RESEARCH")
    canvas.drawRightString(A4[0] - 2.4 * cm, A4[1] - 1.45 * cm,
                           "The CRE Landscape & the AI-Partner Thesis")
    canvas.setStrokeColor(HAIR)
    canvas.line(2.4 * cm, 1.5 * cm, A4[0] - 2.4 * cm, 1.5 * cm)
    canvas.setFont("Helvetica", 7.3)
    canvas.drawString(2.4 * cm, 1.15 * cm, "Cyrenza, Inc. · Confidential")
    canvas.drawRightString(A4[0] - 2.4 * cm, 1.15 * cm, f"Page {doc.page}")
    canvas.restoreState()


doc = BaseDocTemplate(
    str(PDF), pagesize=A4,
    leftMargin=2.4 * cm, rightMargin=2.4 * cm,
    topMargin=2.0 * cm, bottomMargin=2.0 * cm,
    title="Cyrenza CRE Landscape & AI-Partner Thesis",
    author="Cyrenza, Inc.",
)
title_frame = Frame(3.0 * cm, 2.2 * cm, A4[0] - 6.0 * cm, A4[1] - 4.6 * cm, id="title")
body_frame = Frame(2.4 * cm, 1.8 * cm, A4[0] - 4.8 * cm, A4[1] - 3.9 * cm, id="body")
doc.addPageTemplates([
    PageTemplate(id="title", frames=[title_frame], onPage=_title_page),
    PageTemplate(id="body", frames=[body_frame], onPage=_body_page),
])
doc.build(story)
print(f"WROTE {PDF}  ({PDF.stat().st_size:,} bytes)")
