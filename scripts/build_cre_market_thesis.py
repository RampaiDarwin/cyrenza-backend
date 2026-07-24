#!/usr/bin/env python
"""Build the Cyrenza CRE Market, Stack & Product thesis as a B&W PDF.

Professional academic layout via ReportLab (Times-Roman), grayscale only —
same house style as scripts/build_research_paper.py. Content from the v2
strategy paper (docs/strategy/cyrenza_cre_market_and_product_thesis.md):
two research rounds (competitors + data/software stack) + market sizing +
the two-track global strategy + what Cyrenza becomes.

    .venv/bin/python -m scripts.build_cre_market_thesis
Output: docs/research/cyrenza_cre_market_and_product_thesis.pdf
"""
from __future__ import annotations

import pathlib

from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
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
HAIR = "#BBBBBB"
BOXBG = "#F2F2F2"

OUT = pathlib.Path(__file__).resolve().parent.parent / "docs" / "research"
OUT.mkdir(parents=True, exist_ok=True)
PDF = OUT / "cyrenza_cre_market_and_product_thesis.pdf"


def _st(name, **kw):
    return ParagraphStyle(name, **kw)


TITLE = _st("CTitle", fontName="Times-Bold", fontSize=22, leading=26,
            alignment=TA_CENTER, textColor=BLACK, spaceAfter=8)
SUBTITLE = _st("CSub", fontName="Times-Italic", fontSize=12.5, leading=16,
               alignment=TA_CENTER, textColor=DKGRAY, spaceAfter=22)
AUTHORLINE = _st("CAuth", fontName="Times-Roman", fontSize=11, leading=15,
                 alignment=TA_CENTER, textColor=BLACK)
META = _st("CMeta", fontName="Helvetica", fontSize=8.5, leading=12,
           alignment=TA_CENTER, textColor=MIDGRAY)
ABSTRACT_H = _st("AbsH", fontName="Times-Bold", fontSize=11, leading=14,
                 alignment=TA_CENTER, textColor=BLACK, spaceBefore=10, spaceAfter=6)
ABSTRACT = _st("Abs", fontName="Times-Roman", fontSize=9.6, leading=13.6,
               alignment=TA_JUSTIFY, textColor=DKGRAY, leftIndent=18, rightIndent=18)
H1 = _st("H1", fontName="Times-Bold", fontSize=13.5, leading=16,
         textColor=BLACK, spaceBefore=15, spaceAfter=6, keepWithNext=True)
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


def H(txt):  # noqa: N802 — mini-DSL, mirrors build_research_paper
    story.append(Paragraph(txt, H1))


def Hh(txt):  # noqa: N802
    story.append(Paragraph(txt, H2))


def P(txt):  # noqa: N802
    story.append(Paragraph(txt, BODY))


def bullets(items, style=BULLET):
    items2 = [ListItem(Paragraph(t, style), leftIndent=12, value=None) for t in items]
    story.append(ListFlowable(items2, bulletType="bullet", bulletChar="–",
                              bulletFontName="Times-Roman", bulletFontSize=10,
                              leftIndent=14, spaceAfter=6))


def callout(txt):
    box = Table([[Paragraph(txt, CALL)]], colWidths=[15.6 * cm])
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


D = "&#8212;"   # em dash
AR = "&#8594;"  # arrow

# ==========================================================================
# TITLE PAGE
# ==========================================================================
story.append(Spacer(1, 2.0 * cm))
story.append(Paragraph("&#8212;&nbsp;&nbsp;CYRENZA RESEARCH&nbsp;&nbsp;&#8212;", META))
story.append(Spacer(1, 0.5 * cm))
story.append(Paragraph("The CRE Market, the Stack, and What Cyrenza Becomes", TITLE))
story.append(Paragraph(
    "The Competitive Field, the Data &amp; Software Layers, and a Two-Track "
    "Path from South Africa to the Global Market", SUBTITLE))
story.append(Paragraph("Cyrenza, Inc.", AUTHORLINE))
story.append(Spacer(1, 0.2 * cm))
story.append(Paragraph("Research &amp; Strategy Paper &nbsp;|&nbsp; v2 &nbsp;|&nbsp; June 2026", META))
story.append(Spacer(1, 0.15 * cm))
story.append(Paragraph(
    "Confidential. Confidence is tagged inline: [CERTAIN] hard evidence &middot; "
    "[LIKELY] strong inference &middot; [BET] a deliberate strategic wager. "
    "Competitor profiles are from companies&rsquo; own primary sources; "
    "market-size figures are directional ranges.", META))
story.append(Spacer(1, 0.8 * cm))

story.append(Paragraph("ABSTRACT", ABSTRACT_H))
story.append(Paragraph(
    "Cyrenza is not &ldquo;an AI platform for all of commercial real "
    "estate.&rdquo; That position is taken &#8212; a vertical AI platform "
    "(Cadastral) was just acquired by a $5.6B legal-AI company (Legora) &#8212; "
    "and the obvious tagline, <i>&ldquo;we verify,&rdquo;</i> is already the "
    "marketing line of at least four funded competitors. This paper, built "
    "from two research rounds plus the live data stack, argues a sharper "
    "thesis: CRE is at least three different buyers; the underwriting-AI "
    "category is crowded and well-capitalized (PropTech took $16.7B of "
    "funding in 2025); and the CoStar/ARGUS/Yardi data-and-software world is "
    "a four-layer stack Cyrenza mostly <i>integrates</i> rather than "
    "competes with. The durable edge is not the verification <i>slogan</i> "
    "but verification <i>depth</i> (rebuilding an NOI and catching what the "
    "documents hide, where the field merely extracts and cites) and a "
    "<i>compounding firm-memory moat</i> no competitor claims. Because CoStar "
    "is itself going global and AI-heavy, the &ldquo;no incumbent&rdquo; "
    "opening exists only in genuinely emerging markets. Cyrenza therefore "
    "wins on two tracks &#8212; repeating the South African wedge across "
    "CoStar-absent emerging markets, and entering developed markets on depth "
    "and the compounding moat rather than head-on &#8212; becoming, in "
    "aggregate, the trust-and-data layer for the four-fifths of the world&rsquo;s "
    "CRE the incumbents were never built to serve. South Africa is the first "
    "domino, not the destination. No pivot: one company, one engine, one "
    "shape (the deal desk), pointed at the world.", ABSTRACT))
story.append(NextPageTemplate("body"))
story.append(PageBreak())

# ==========================================================================
# 1. HOW CRE WORK GETS DONE
# ==========================================================================
H("1.&nbsp;&nbsp;How CRE Work Actually Gets Done")
P("Commercial real estate is a set of distinct jobs done by distinct people; "
  "an AI product must choose whose day it changes. &ldquo;Everyone&rsquo;s&rdquo; "
  "is not an answer. There are three core buyers, plus an adjacent fourth:")
bullets([
    "<b>The acquirer / broker</b> &#8212; buys or sells a building; must decide "
    "if the price is fair and get a lender to fund most of it. Lives in the "
    "offering memorandum (OM), rent roll, T-12 operating statement, and an "
    "Excel model.",
    "<b>The lender&rsquo;s credit team</b> &#8212; decides whether to lend; must "
    "ensure the asset earns what the seller claims so the loan does not go "
    "bad. Lives in the same documents plus loan docs, appraisals, and sponsor "
    "financials; produces a credit memo for committee.",
    "<b>The owner / asset-manager</b> &#8212; already owns buildings; tracks "
    "portfolio performance over time, inside the operations system.",
    "<b>The lawyers (adjacent)</b> &#8212; title, leases, and contracts &#8212; "
    "Legora / Cadastral&rsquo;s native turf.",
])
P("The lifecycle runs sourcing &#8594; screen &#8594; <b>underwrite (rebuild NOI, "
  "model, value)</b> &#8594; <b>debt / credit</b> &#8594; due diligence &#8594; close "
  "&#8594; asset management. The expensive, error-prone bottleneck is "
  "<i>underwrite-and-verify</i>: reconciling T-12s, operating statements, and "
  "rent rolls is, per industry sources, manual and error-prone work that can "
  "take &ldquo;hours, days, weeks, or even months&rdquo; [R11]. Every broker "
  "formats documents differently, the seller&rsquo;s pro-forma is optimistic "
  "by construction, and the numbers frequently do not tie.")
callout("The industry names the blocker plainly: <i>&ldquo;AI adoption rises "
        "but trust still lags&rdquo;</i> and <i>&ldquo;AI is rewiring "
        "underwriting &#8212; but can real estate trust it?&rdquo;</i> [R10]. The "
        "constraint is not capability; it is output a firm can lend or buy "
        "against. Whoever solves <b>trust</b>, not speed, takes the market.")

# ==========================================================================
# 2. COMPETITIVE LANDSCAPE
# ==========================================================================
H("2.&nbsp;&nbsp;The Competitive Landscape: Crowded, and Sorted by Buyer")
P("The field is busy and well-funded, and it sorts cleanly by which buyer it "
  "serves &#8212; proof that &ldquo;CRE&rdquo; is not one market. The broad "
  "&ldquo;platform for all of CRE&rdquo; position is no longer open: "
  "<b>Cadastral</b>, an AI agent platform marketing 300+ CRE workflows and an "
  "&ldquo;AI analyst in a box,&rdquo; raised $9.5M (Navitas; JLL Spark, "
  "AvalonBay, Equity Residential) and in June 2026 was <b>acquired by Legora, "
  "a $5.6B legal-AI company</b> [R1]. (A widely-repeated &ldquo;50 firms / "
  "40%-per-month&rdquo; traction claim was actively refuted in verification "
  "&#8212; do not rely on it.)".replace("&#8212;", D))
table(
    ["Player", "Buyer it serves", "What it does", "Verification posture"],
    [
        ["Cadastral / Legora", "All segments (broad)", "300+ CRE workflows; &ldquo;AI analyst in a box&rdquo;; now inside $5.6B Legora", "Broad agentic"],
        ["Aloan", "Lenders (banks, CDFIs)", "Rent-roll / NOI / DSCR modules alongside the LOS", "<b>Explicit</b>: cites every figure to source page, examiner-auditable"],
        ["LenderBox", "Lenders, private credit", "70+ doc types; &ldquo;weeks to 35 min&rdquo;", "<b>Explicit</b>: audit-trail, citation"],
        ["RealQuant", "Underwriters", "AI-for-Excel underwriting", "<b>Explicit</b>: source-citation / provenance"],
        ["Blooma", "Lenders", "Deal screening, portfolio monitoring", "Not claimed (insights/analytics)"],
        ["Leni", "Investors / asset mgrs", "Agentic multi-agent analysis, memos", "Claims anti-hallucination"],
        ["Primer, Built AI, Clik.ai", "Acquisition teams", "Doc &#8594; Excel model / cash flows", "Extraction-led"],
        ["Archer, RedIQ, IntellCRE", "Multifamily / brokers", "Underwriting, concession-detection, auto-comps", "Mixed (RedIQ catches concessions)"],
    ],
    [3.0 * cm, 3.2 * cm, 5.0 * cm, 4.4 * cm],
    "Table 1. The AI-for-CRE field, by buyer. Profiles from companies&rsquo; "
    "own sites [R2]. At least three lender-side players <i>explicitly</i> own "
    "&ldquo;verification / cite-to-source&rdquo;; the acquisition side is "
    "extraction-led. The verification <i>slogan</i> is crowded.",
)
P("[LIKELY] The strategic read: Cyrenza cannot differentiate by <i>claiming</i> "
  "verification, by extracting documents, or by &ldquo;underwriting faster&rdquo; "
  "&#8212; those are table stakes now. PropTech funding hit $16.7B in 2025 (+68% "
  "YoY) and AI-proptech is growing ~42%/yr [R3], so the category will only get "
  "more crowded. As a tier-1 VC frames it, <i>&ldquo;models win demos; wedges "
  "win markets&rdquo;</i> [R4]. What is <i>not</i> crowded: genuine "
  "reconstruction depth, the compounding firm-memory moat, and the "
  "geographies the entire field ignores.")

# ==========================================================================
# 3. THE DATA & SOFTWARE STACK
# ==========================================================================
H("3.&nbsp;&nbsp;The Data &amp; Software Stack: Rails, Not Rivals")
P("The instinct after the competitor scan is to see CoStar, ARGUS, and Yardi "
  "as <i>more</i> competitors. They are not. They are a four-layer stack &#8212; "
  "rails Cyrenza reads from and plugs into, competing in almost none of it."
  .replace("&#8212;", D))
table(
    ["Layer", "Incumbents", "Cyrenza relationship"],
    [
        ["1. Market data &amp; listings", "<b>CoStar</b> (~90% US listing/info, ~95% auction [R5]); CompStak (crowdsourced verified comps); Cherre; Reonomy", "<b>Do not compete.</b> Consume where present; build the firm&rsquo;s own verified comp set where absent (SA, non-disclosure states)"],
        ["2. Underwriting / valuation", "<b>ARGUS</b> (Altus; the valuation standard, now cloud ARGUS Intelligence); Rockport VAL; Excel", "Partial overlap (the &lsquo;model&rsquo; skill). ARGUS models whatever you type &#8212; it does <b>not</b> verify inputs. Cyrenza sits upstream"],
        ["3. Operations / accounting", "<b>Yardi</b>, MRI (enterprise PM where data originates); RealPage (multifamily; DOJ pricing settlement Nov 2025 [R6])", "Never replace; integrate. In a deal the buyer gets only a PDF <i>export</i> &#8212; structure and trust lost in transit"],
        ["4. Deal / leasing pipeline", "<b>Dealpath</b> ($10T+ transacted; now ships &lsquo;AI Extract&rsquo; for OMs); VTS (leasing); Northspyre", "Closest shape, but they <i>track / extract</i>; they do not reconstruct or reconcile"],
    ],
    [3.4 * cm, 5.6 * cm, 6.6 * cm],
    "Table 2. The CRE stack [R5&#8212;R9]. CoStar is strong in US/Canada/UK/France "
    "and expanding into Germany/Spain/Australia, and is itself betting big on "
    "AI &#8212; so the &ldquo;no incumbent&rdquo; opening exists only in genuinely "
    "emerging markets.",
)
callout("The position no incumbent owns: a deal&rsquo;s numbers start clean in "
        "Yardi, are <b>exported to a PDF (losing structure and trust)</b>, and "
        "reach a buyer/lender who cannot see the source system. Verifying that "
        "messy export is the <b>transaction-verification layer</b> &#8212; CoStar "
        "has <i>market</i> data, Yardi has the <i>seller&rsquo;s</i> truth, "
        "ARGUS <i>models</i> without checking, Dealpath <i>extracts</i> without "
        "reconciling. That structural slot is more defensible than the word "
        "&ldquo;verify.&rdquo;")

# ==========================================================================
# 4. THE MARKET: SIZE, MONEY, DEMAND
# ==========================================================================
H("4.&nbsp;&nbsp;The Market: Size, Money, and Demand")
P("Why this is worth winning, and why globally:")
bullets([
    "<b>Demand is real and stated.</b> Per Deloitte, &gt;50% of CRE firms "
    "plan to invest in AI-based underwriting within two years; early adopters "
    "report up to 30% cost savings and faster cycles [R3].",
    "<b>Capital is flooding in.</b> PropTech funding reached $16.7B in 2025 "
    "(+68% YoY); January 2026 alone ~$1.7B (+176% YoY); AI-centered proptech "
    "grew ~42%/yr versus ~24% for non-AI [R3].",
    "<b>The market is large and growing</b> (figures are directional and "
    "diverge by source): global PropTech ~$40&#8212;47B in 2025 heading to "
    "$100&#8212;200B+ by the mid-2030s; AI-in-proptech put at ~$160B by 2033 [R7].",
    "<b>The willingness-to-pay gradient is the reason to go global.</b> "
    "Developed markets (US/UK/Europe/Australia) pay a large premium over "
    "emerging markets for the same software &#8212; the basis of &ldquo;prove "
    "cheaply where it is hard, monetize where it pays.&rdquo;",
])
P("The prize is global and the money concentrates in developed markets, but "
  "the category there is crowded and CoStar is arming itself with AI. So the "
  "<i>path</i> matters as much as the destination.")

# ==========================================================================
# 5. THE GLOBAL STRATEGY
# ==========================================================================
H("5.&nbsp;&nbsp;The Global Strategy: Two Tracks")
P("<b>South Africa is domino #1, not the endgame.</b> Why start there: it is "
  "uncontested (no CoStar, no CRE-underwriting-AI incumbent), the data is the "
  "messiest (load-shedding opex, municipal rates and recoveries, no comp "
  "database &#8212; so verification matters <i>most</i>), and it is "
  "capital-efficient to win. And a thesis that travels: <b>if verification "
  "holds on South Africa&rsquo;s chaos, it holds anywhere.</b> SA is the "
  "hardest proving ground, which makes everywhere else easier &#8212; and it "
  "produces reference customers and a data moat before a dollar of expensive "
  "US competition is engaged.".replace("&#8212;", D))
Hh("5.1&nbsp;&nbsp;Track A &#8212; Emerging markets (CoStar-absent): repeat the wedge")
P("SA &#8594; the rest of Africa &#8594; the Middle East &#8594; Latin America. These "
  "markets share SA&rsquo;s profile: no CoStar, fragmented data, real CRE "
  "activity, and rising proptech adoption (UAE &gt;$30B urban development, "
  "Saudi Vision 2030 / NEOM; Brazil and Mexico adopting; commercial &amp; "
  "industrial is the fastest-growing, most lucrative MEA segment) [R8]. Seed "
  "capital goes far in emerging proptech. In each, Cyrenza becomes the "
  "verified-data and verification layer that does not otherwise exist &#8212; a "
  "CompStak-style verified comp set built from the firms&rsquo; own deals, "
  "with the deal desk on top. In aggregate this is a large, defensible "
  "business in the long tail the US incumbents will never prioritize.")
Hh("5.2&nbsp;&nbsp;Track B &#8212; Developed markets (CoStar + crowd present): enter on depth")
P("Here Cyrenza cannot win on &ldquo;no incumbent&rdquo; or &ldquo;we "
  "verify.&rdquo; It enters on three things the field does not own:")
bullets([
    "<b>Reconstruction depth</b> &#8212; rebuild-and-catch (the post-sale tax "
    "trap the seller&rsquo;s own &ldquo;actual&rdquo; figures hid) versus the "
    "field&rsquo;s extract-and-cite. Aimed at the industry&rsquo;s stated "
    "blocker (trust), not at speed.",
    "<b>The compounding firm-memory moat</b> &#8212; <i>no competitor sells "
    "&ldquo;the tool gets smarter about your firm every deal.&rdquo;</i> The "
    "one moat a fresh rival cannot copy, and the one that converts a tool "
    "into an institution.",
    "<b>The underserved mid-market</b> &#8212; too small for ARGUS/CoStar "
    "economics, ignored by the institutional-and-lender-focused crowd, still "
    "drowning in Excel. A large, winnable beachhead inside developed markets.",
])
Hh("5.3&nbsp;&nbsp;The global flywheel")
P("Every market&rsquo;s deals build that market&rsquo;s verified comp set. "
  "Across Track A and the mid-market of Track B, Cyrenza accumulates verified "
  "CRE data in exactly the places CoStar does not serve &#8212; becoming, in "
  "aggregate, the trust-and-data layer for the four-fifths of the world&rsquo;s "
  "CRE CoStar was never built for, plus the depth layer everywhere. The "
  "endgame is not &ldquo;beat CoStar in Manhattan&rdquo; but &ldquo;own the "
  "verified-deal-data and verification layer the incumbents structurally "
  "cannot.&rdquo;")

# ==========================================================================
# 6. WHAT CYRENZA BECOMES
# ==========================================================================
H("6.&nbsp;&nbsp;What Cyrenza Becomes")
Hh("6.1&nbsp;&nbsp;As a business")
bullets([
    "<b>What we are:</b> the verification-and-intelligence layer for CRE "
    "deals &#8212; the <b>deal desk</b> &#8212; not a data vendor, ops system, or "
    "broad platform.",
    "<b>Who pays:</b> the acquirer/borrower (easiest first door) and the "
    "lender&rsquo;s credit team (the budget). Same engine; earn the lender by "
    "first being the tool borrowers use to survive the lender&rsquo;s scrutiny.",
    "<b>The path:</b> SA proves &#8594; emerging markets expand (Track A) &#8594; "
    "developed-market depth-entry (Track B).",
    "<b>The moat (not the pitch):</b> the firm&rsquo;s accumulated structured "
    "verified deal-data graph + underwriting memory (compounding, un-copyable) "
    "and the verified-data network across the markets incumbents ignore. "
    "Value-based per-seat pricing, SA discounted off the global premium.",
    "<b>The tailwinds:</b> stated demand, record funding, and regulators now "
    "policing CRE-data concentration (RealPage, CoStar) &#8212; which favors a "
    "transparency / verification posture.",
])
Hh("6.2&nbsp;&nbsp;As a platform")
bullets([
    "<b>Verification spine</b> &#8212; rebuild + tie-out (NOI reconstruction; "
    "rent-roll &#8596; lease &#8596; T-12 reconciliation; catching what "
    "documents hide). Depth, not source-linking.",
    "<b>Structured deal-data graph</b> &#8212; the vault as entities (units, "
    "leases, comps, deals), not PDFs &#8594; cross-document verification + the "
    "firm&rsquo;s own verified comp set (fills CoStar&rsquo;s gaps; the only "
    "comp set where CoStar is absent).",
    "<b>Firm-knowledge underwriting memory</b> &#8212; cap-rate standards, "
    "vacancy haircuts, deals walked-from, realized-versus-projected &#8594; "
    "Cyrenza becomes <i>this firm&rsquo;s</i> analyst and compounds with use.",
    "<b>Transaction-layer position + integrations</b> &#8212; sit where data "
    "moves between parties; consume CoStar where present, pull from "
    "Yardi/ARGUS, run alongside the LOS. All-AWS / Bedrock per the "
    "infrastructure charter.",
])
Hh("6.3&nbsp;&nbsp;As a product")
bullets([
    "<b>The deal desk: one concierge, ~6 deep skills.</b> Drop a deal in, "
    "talk to one thing. Behind it: normalize the rent roll, abstract the "
    "leases, <b>rebuild + tie out the NOI</b> (the wedge skill), build the "
    "model, write the memo / IC deck, monitor post-close. <b>Not 160 "
    "agents</b> (the dead eight-vertical idea), <b>not Cadastral&rsquo;s "
    "300-workflow sprawl</b> &#8212; focused depth on the deal.",
    "<b>The differentiator the user feels:</b> the field returns &ldquo;the "
    "data we extracted, with sources.&rdquo; Cyrenza returns &ldquo;here is "
    "the real number, here is where the seller&rsquo;s version is wrong, here "
    "is what it does to your value, and here is how it compares to your last "
    "three deals.&rdquo; Extraction &#8594; reconstruction &#8594; judgment.",
    "<b>The impact:</b> the analyst moves from data-janitor (days re-keying) "
    "to judgment (hours); verification catches what a tired human misses; the "
    "firm&rsquo;s intelligence compounds instead of walking out with each "
    "hire. The pitch is not &ldquo;faster memos&rdquo; &#8212; it is &ldquo;your "
    "firm&rsquo;s underwriting intelligence stops evaporating.&rdquo;",
])
callout("<b>What this paper does not change:</b> no pivot. Same company, same "
        "CRE focus, same verification engine and firm-knowledge / vault "
        "foundations &#8212; pointed at one shape (the deal desk) and one "
        "destination (the global market, reached on two tracks). The research "
        "did not say reposition; it said win on depth, the compounding moat, "
        "and ground the incumbents ignore.")

# ==========================================================================
# 7. OPEN QUESTIONS
# ==========================================================================
H("7.&nbsp;&nbsp;Open Questions for the Founder")
bullets([
    "<b>&ldquo;Basis&rdquo;</b> &#8212; which company? Two searches could not "
    "confirm a CRE &ldquo;Basis&rdquo; (the name collides with an "
    "accounting-AI firm and a CRE term; possibly Prophia or a specific niche "
    "player). Name it and it gets a profile.",
    "<b>Track-A sequencing</b> &#8212; after SA, Africa-first (proximity, similar "
    "profile) or a leap to MEA (UAE / Saudi capital + commercial-and-"
    "industrial growth)?",
    "<b>Track-B first beachhead</b> &#8212; US mid-market multifamily (where "
    "RedIQ / Archer already sit) or the UK (CoStar present, but the "
    "verification-depth gap is the same)?",
])

# ==========================================================================
# REFERENCES
# ==========================================================================
story.append(PageBreak())
H("References")
refs = [
    "[R1] &ldquo;Legora acquires Cadastral to bring AI-native legal intelligence to commercial real estate,&rdquo; Legora newsroom, Jun 2026 (verified 3-0); &ldquo;Cadastral Raises $9.5M,&rdquo; PRNewswire. legora.com / prnewswire.com",
    "[R2] Company primary sources (positioning from own sites; independent verification incomplete): aloan.ai; lenderbox.ai; blooma.ai (+ businesswire Series A 2021); leni.co; realquant.ai; proprise.ai (Primer); builtai.co; clik.ai; archer.re; intellcre.com.",
    "[R3] PropTech funding 2025 ($16.7B, +68% YoY) and Deloitte AI-underwriting adoption (&gt;50% within 2 yrs). commercialobserver.com; multifamilydive.com; proplab.app.",
    "[R4] &ldquo;The Biggest Vertical AI Markets Are Hiding in Plain Sight,&rdquo; Sapphire Ventures (&ldquo;models win demos; wedges win markets&rdquo;). sapphireventures.com",
    "[R5] CoStar v. CREXi, 9th Cir. opinion, Jun 23 2025 (CREXi alleges ~90% listing/info, ~95% auction share); SCOTUS declines review, Mar 2026. law.justia.com (23-55662); therealdeal.com.",
    "[R6] DOJ proposed settlement with RealPage on algorithmic pricing, Nov 2025. propublica.org; wsgr.com; multifamilydive.com.",
    "[R7] Global PropTech and AI-in-real-estate market-size ranges (directional). fortunebusinessinsights.com; precedenceresearch.com; statista.com; blott.com.",
    "[R8] Emerging-markets CRE / proptech (MEA &amp; Africa, LatAm). oxfordbusinessgroup.com; grandviewresearch.com (MEA proptech); marketdataforecast.com (Africa real estate).",
    "[R9] Data &amp; software stack: ARGUS / Altus (altusgroup.com); Yardi / MRI / RealPage (doorloop.com; yardi.com); Dealpath / VTS (dealpath.com); CompStak verified comps (compstak.com); CoStar global expansion + AI (costar.com; costargroup.com; en.wikipedia.org/wiki/CoStar_Group; tikr.com).",
    "[R10] CRE AI-trust sentiment: &ldquo;AI adoption rises but trust still lags&rdquo; (credaily.com); &ldquo;AI is rewiring underwriting &#8212; but can real estate trust it?&rdquo; (anchin.com).".replace("&#8212;", D),
    "[R11] CRE document-extraction pain (T-12s / rent rolls; hours-to-months, error-prone). docsumo.com; thefractionalanalyst.com.",
]
for r in refs:
    story.append(Paragraph(r, REF))
story.append(Spacer(1, 10))
story.append(Paragraph(
    "Note on sourcing rigor: the Cadastral/Legora facts are independently "
    "verified (3-0 adversarial votes); competitor profiles are from "
    "companies&rsquo; own primary sources and should be validated in a pilot, "
    "not treated as settled fact; market-size figures from research publishers "
    "diverge widely and are presented as directional ranges. One item is "
    "unresolved: a CRE company named &ldquo;Basis&rdquo; could not be confirmed.",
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
                           "The CRE Market, the Stack & What Cyrenza Becomes")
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
    title="Cyrenza: The CRE Market, the Stack, and What We Become",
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
