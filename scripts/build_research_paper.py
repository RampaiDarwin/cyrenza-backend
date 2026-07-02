#!/usr/bin/env python
"""Build the Cyrenza CRE + Insurance research paper as a B&W PDF.

Professional academic layout via ReportLab (Times-Roman), grayscale only.
Content synthesized from: docs/CYRENZA_NORTH_STAR.md, the repo GTM/strategy
docs, docs/demo/LIVE_VERIFICATION_LOG.md + PROOF_REGISTER.md, and fresh
2025-2026 web research (cited in References).

    .venv/bin/python -m scripts.build_research_paper
Output: docs/research/cyrenza_cre_insurance_research_paper.pdf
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
PDF = OUT / "cyrenza_cre_insurance_research_paper.pdf"

# --------------------------------------------------------------------------
# Styles
# --------------------------------------------------------------------------
ss = getSampleStyleSheet()


def _st(name, **kw):
    return ParagraphStyle(name, **kw)


TITLE = _st("CTitle", fontName="Times-Bold", fontSize=23, leading=27,
            alignment=TA_CENTER, textColor=BLACK, spaceAfter=8)
SUBTITLE = _st("CSub", fontName="Times-Italic", fontSize=13, leading=17,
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
BODYT = _st("BodyT", fontName="Times-Roman", fontSize=10.2, leading=14.2,
            alignment=TA_JUSTIFY, textColor=BLACK)
BULLET = _st("Bul", fontName="Times-Roman", fontSize=10.2, leading=13.6,
             alignment=TA_LEFT, textColor=BLACK)
CALL = _st("Call", fontName="Times-Italic", fontSize=10.6, leading=15,
           alignment=TA_LEFT, textColor=BLACK)
CELL = _st("Cell", fontName="Helvetica", fontSize=8.2, leading=10.4, textColor=BLACK)
CELLB = _st("CellB", fontName="Helvetica-Bold", fontSize=8.2, leading=10.4, textColor=BLACK)
CELLH = _st("CellH", fontName="Helvetica-Bold", fontSize=8.2, leading=10.4, textColor="#FFFFFF")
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


def bullets(items, style=BULLET):
    items2 = [ListItem(Paragraph(t, style), leftIndent=12, value=None) for t in items]
    story.append(ListFlowable(items2, bulletType="bullet", bulletChar="–",
                              bulletFontName="Times-Roman", bulletFontSize=10,
                              leftIndent=14, spaceAfter=6))


def callout(txt):
    box = Table([[Paragraph(txt, CALL)]], colWidths=[15.0 * cm])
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
    sstyle = [
        ("BACKGROUND", (0, 0), (-1, 0), BLACK),
        ("TEXTCOLOR", (0, 0), (-1, 0), "#FFFFFF"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ("LINEBELOW", (0, 0), (-1, 0), 0.5, BLACK),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, HAIR),
        ("BOX", (0, 0), (-1, -1), 0.6, BLACK),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), ["#FFFFFF", "#F6F6F6"]),
    ]
    t.setStyle(TableStyle(sstyle))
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
    "The Verification Layer for Professional AI Work Product", TITLE))
story.append(Paragraph(
    "A Cited-Extraction Wedge in Commercial Real Estate, and the Earned "
    "Path into Insurance", SUBTITLE))
story.append(Paragraph("Cyrenza, Inc.", AUTHORLINE))
story.append(Spacer(1, 0.2 * cm))
story.append(Paragraph("Research &amp; Strategy Paper &nbsp;|&nbsp; June 2026", META))
story.append(Spacer(1, 0.15 * cm))
story.append(Paragraph(
    "Confidential. Claims are tagged by evidence strength: "
    "[CERTAIN] hard evidence &middot; [LIKELY] strong inference &middot; "
    "[BET] a deliberate strategic wager.", META))
story.append(Spacer(1, 0.9 * cm))

# Abstract
story.append(Paragraph("ABSTRACT", ABSTRACT_H))
story.append(Paragraph(
    "Generative AI has crossed the threshold at which it can draft the work "
    "product of regulated professions &#8212; investment memos, credit "
    "memos, underwriting models, actuarial opinions. The barrier is no "
    "longer fluency; it is <i>trust</i>. Leading professional-AI tools "
    "hallucinate on 17&#8211;33% of queries in controlled study, and a 2025 "
    "government consulting report had to be partially refunded after it "
    "cited fabricated sources. This paper argues that the durable moat in "
    "professional AI is not generation speed but <i>verifiability</i>: work "
    "a firm can put its name on because every figure traces to a source and "
    "survives adversarial review. Cyrenza is built as that verification "
    "layer &#8212; a domain-agnostic engine of cited extraction, six-marker "
    "provenance, an adversarial reviewer, and a compounding firm-knowledge "
    "moat &#8212; launching as the AI platform for Commercial Real Estate "
    "(CRE), the one large professional vertical that is simultaneously "
    "document-grounded, un-owned by an incumbent, verification-native, and "
    "sellable cold. We map the CRE and insurance markets (the latter "
    "Cyrenza's earned second vertical), detail six architectural "
    "innovations and the live evidence for each, quantify where Cyrenza "
    "wins against point tools and incumbents, and state the honest current "
    "state: the engine is built and substantially proven on real "
    "infrastructure; the remaining gate is a capable-model run at scale. "
    "The paper is deliberately self-verifying &#8212; every external claim "
    "is referenced, and Cyrenza's own capability claims are tagged with "
    "the live test that backs them.", ABSTRACT))
story.append(NextPageTemplate("body"))
story.append(PageBreak())

# ==========================================================================
# 1. INTRODUCTION
# ==========================================================================
H("1.&nbsp;&nbsp;Introduction: The Services-as-Software Inflection")
P("In March 2026 Sequoia Capital crystallized a thesis that had been forming "
  "across the AI industry: <i>&ldquo;the next $1T company will be a software "
  "company masquerading as a services firm.&rdquo;</i> The argument is one "
  "of arithmetic &#8212; for every dollar spent on software, roughly six are "
  "spent on the human services that software was meant to assist [R1]. An AI "
  "that does not merely <i>assist</i> a professional but delivers the "
  "finished work product addresses the labor budget, not the tool budget: a "
  "market many times larger. Sequoia sizes the addressable services lines "
  "accordingly &#8212; insurance brokerage at $140&#8211;200B, claims "
  "adjusting at $50&#8211;80B, management consulting at $300&#8211;400B [R1].")
P("This is the macro wind at Cyrenza's back. But the same capability that "
  "makes services-as-software possible &#8212; an AI fluent enough to write "
  "a credit memo &#8212; creates the precise problem that gates its "
  "adoption in regulated, high-stakes work: the output is "
  "<i>plausible whether or not it is correct.</i> The thesis of this paper "
  "is that whoever solves trust, not fluency, captures the regulated "
  "professional-services markets. Cyrenza is engineered from the ground up "
  "around that bet.")

callout("The differentiator is not that the AI writes fast. It is that the "
        "output is <b>signable</b> &#8212; cited, reviewed, and verifiable "
        "&#8212; so a professional can put their name on it. Speed is "
        "commoditizing; verifiability is the moat.")

# ==========================================================================
# 2. THE PROBLEM
# ==========================================================================
H("2.&nbsp;&nbsp;The Problem: Plausible-but-Wrong Work Product")
P("The reliability gap in professional AI is now measured, not anecdotal. "
  "Stanford&rsquo;s RegLab evaluated the leading legal-research AI tools and "
  "found hallucination on 17&#8211;33% of queries even for purpose-built, "
  "retrieval-grounded products &#8212; roughly 17% for one market leader and "
  "33% for another, with general-purpose models far worse [R2]. The failure "
  "is not theoretical: in 2025 a major consulting firm partially refunded an "
  "Australian government contract after a 237-page report was found to "
  "contain fabricated academic citations and an invented court quotation "
  "[R3].")
P("In CRE and insurance the cost of a plausible-but-wrong number is not "
  "embarrassment &#8212; it is a mispriced loan, a deficient reserve, or a "
  "regulatory finding. Two forces are converting verification from a "
  "preference into a requirement:")
bullets([
    "<b>Fraud and underwriting scrutiny.</b> Fannie Mae named mortgage "
    "fraud its top risk factor in late-2024 filings; the mechanism was "
    "borrowers overstating property income (NOI) to induce larger loans "
    "[R4]. Fannie and Freddie tightened underwriting effective Oct&#8211;Aug "
    "2024 &#8212; mandating source-document inspection, tenant-payment "
    "confirmation, broker disintermediation, and appraisal independence [R5]. "
    "This is, precisely, a demand that NOI tie back to verifiable source "
    "documents.",
    "<b>AI governance regulation.</b> The NAIC AI model bulletin (adopted "
    "Dec 2023; ~24 states by 2025) requires insurers to maintain documented, "
    "auditable AI governance [R6]. Colorado&rsquo;s SB 21-169 and Regulation "
    "10-1-1 go further &#8212; binding documentation, bias testing, and "
    "annual attestation [R7]. The EU AI Act classifies life/health insurance "
    "pricing AI as high-risk from August 2026, while EIOPA has signalled "
    "that <i>explainable</i> models earn lighter treatment [R8] &#8212; "
    "regulators are explicitly rewarding auditability.",
])
P("[CERTAIN] The market is moving toward AI work product that is "
  "source-linked and auditable by construction. The question is who builds "
  "the layer that makes it so.")

# ==========================================================================
# 3. IDENTITY & THESIS
# ==========================================================================
H("3.&nbsp;&nbsp;Identity: The Trust Layer, with a CRE Face")
P("Cyrenza is the trust / verification layer for professional AI work "
  "product &#8212; AI work a firm can put its name on &#8212; launching as "
  "the global AI platform for Commercial Real Estate and expanding one "
  "<i>earned</i> vertical at a time. The architecture separates soul from "
  "face:")
bullets([
    "<b>Soul (what we are):</b> a domain-agnostic verification engine &#8212; "
    "cited extraction, adversarial review, six-marker provenance, and a "
    "compounding firm-knowledge moat.",
    "<b>Face (what we sell first):</b> the AI platform for commercial real "
    "estate &#8212; deal documents in, a cited and reviewed credit or "
    "investment memo out.",
    "<b>Global by architecture:</b> ~80% of a CRE deliverable (rent roll, "
    "lease abstract, DCF, memo structure) is identical worldwide; only a "
    "thin local overlay (valuation standard, lease conventions) changes. "
    "Going global is adding an overlay, never a rebuild.",
])
P("The discipline that makes this credible is a single rule: <i>advance only "
  "on proof.</i> Cyrenza is run as a ladder of proof-gates, not a list of "
  "builds &#8212; no phase advances until the prior one is demonstrated "
  "against real infrastructure and, ultimately, a real customer. This is a "
  "direct correction of the failure mode that nearly sank the first version "
  "of the product: breadth-first, depth-never.")

# ==========================================================================
# 4. MARKET I — CRE
# ==========================================================================
H("4.&nbsp;&nbsp;Market Landscape I &#8212; Commercial Real Estate")
P("CRE is a $327&#8201;trillion asset class &#8212; the largest in the world "
  "[R9] &#8212; run on documents: leases, rent rolls, operating statements, "
  "offering memoranda. Adoption intent is high and execution is low, which "
  "is the shape of an open market. JLL surveys find 89% of CRE leaders "
  "believe AI can address major industry challenges and 90% are piloting AI "
  "&#8212; but only 5% have achieved all their AI goals [R10]. Analysts burn "
  "60&#8211;80% of their time on document extraction and reconciliation "
  "before a deal even reaches committee [R11].")
Hh("4.1&nbsp;&nbsp;The competitive field: fragmented, no champion")
P("There is no &ldquo;Harvey of CRE.&rdquo; The field is point tools, most "
  "competing on extraction <i>accuracy</i> rather than end-to-end "
  "<i>verifiability</i>:")
table(
    ["Player", "What it does", "Funding / status", "Provenance posture"],
    [
        ["Harvey (legal)", "Legal AI agents; reference comp", "$11B val., Mar 2026; ~$1.2B raised [R12]", "Citation-grounded (legal)"],
        ["Rogo (finance)", "Agentic IB/finance work", "$750M val., Jan 2026 [R13]", "Workflow-embedded"],
        ["Hebbia", "Agentic document analysis", "$700M val., 2024 [R14]", "Answer-with-sources"],
        ["Blooma.ai", "CRE lender underwriting auto", "$15M Series A (2021) [R15]", "Accuracy-led"],
        ["Clik.ai", "Doc &#8594; cash-flow models", "Not disclosed [R16]", "Accuracy-led (99%)"],
        ["RealQuant", "AI-for-Excel CRE underwriting", "Not disclosed [R17]", "Cell-level citations"],
        ["Prophia", "Lease abstraction at scale", "~$20M total [R18]", "AI + human verification"],
        ["Diald", "AI due diligence / memos", "$3.75M (Dec 2025) [R19]", "Source aggregation"],
        ["Altus / ARGUS Assist", "AI over ARGUS valuations", "TSX:AIF; ISO 42001 by 2026 [R20]", "Transparent / traceable"],
        ["CoStar", "Data + (Matterport) AI", "Acq. Matterport Feb 2025 [R21]", "Data layer"],
    ],
    [3.0 * cm, 4.4 * cm, 4.2 * cm, 3.4 * cm],
    "Table 1. The CRE AI field. Funding figures are as reported; see References. "
    "Verification is an emerging checkbox (RealQuant, Prophia, Altus) &#8212; "
    "no player yet owns end-to-end, adversarially-reviewed provenance across "
    "the whole deal lifecycle.",
)
P("[LIKELY] The white space is depth, not novelty. Three players already "
  "market verification (RealQuant&rsquo;s &ldquo;cell-level citations,&rdquo; "
  "Prophia&rsquo;s human-verified abstracts, Altus&rsquo;s ISO-42001 "
  "&ldquo;transparent, traceable, accountable&rdquo;). The win is not being "
  "first to the word <i>trust</i>; it is depth &#8212; adversarial review "
  "plus full six-marker provenance across the entire document-to-deliverable "
  "chain, on any document stack, with no incumbent license required. "
  "Altus&rsquo;s reach is gated behind an ARGUS licence; Cyrenza&rsquo;s is "
  "not.")

# ==========================================================================
# 5. MARKET II — INSURANCE
# ==========================================================================
H("5.&nbsp;&nbsp;Market Landscape II &#8212; Insurance")
P("Insurance is Cyrenza&rsquo;s <i>destination</i> &#8212; the deepest "
  "verification moat, with a regulated tailwind &#8212; but a deliberate "
  "&ldquo;move two,&rdquo; not move one (Section 8). The AI-in-insurance "
  "market is growing at a 27&#8211;34% CAGR toward the low hundreds of "
  "billions by the mid-2030s (vendor estimates diverge by ~2.5&#215; on the "
  "base year, so the growth rate is the defensible figure, not any single "
  "level) [R22]. Insurtech funding rose ~19.5% in 2025 to ~$5.08B &#8212; "
  "its first annual increase since 2021 &#8212; and AI deals were 57% of "
  "transactions by mid-2025 [R23].")
P("Crucially for Cyrenza&rsquo;s thesis, auditability is <i>under-occupied</i> "
  "even here. Of the leading insurance-AI players, only two lead with "
  "explainability as headline positioning:")
table(
    ["Player", "Focus", "Funding", "Explainability posture"],
    [
        ["Sixfold", "AI underwriting", "$30M Series B, Jan 2026; &gt;$50M total [R24]", "Headline: auto audit-ready rationale"],
        ["Akur8", "Actuarial pricing", "$180M total; Series C 2024 [R25]", "Headline: white-box, auditable"],
        ["Federato", "Underwriting RiskOps", "$80M total; Series C 2024 [R26]", "Not emphasized"],
        ["Cytora", "Risk digitization", "Acq. Applied Systems 2025 [R27]", "Not emphasized"],
        ["Gradient AI", "Risk prediction", "$56M Series C, 2024 [R28]", "Not emphasized"],
        ["Shift Technology", "Fraud detection", "$1B val. (2021, stale) [R29]", "Evidence trails (implicit)"],
        ["EvolutionIQ", "Claims guidance", "Acq. CCC $730M, Jan 2025 [R30]", "Not emphasized"],
    ],
    [2.8 * cm, 3.0 * cm, 5.4 * cm, 3.8 * cm],
    "Table 2. Insurance AI leaders. Only Sixfold and Akur8 make "
    "auditability a headline; the rest treat it as implicit. Guidewire "
    "(the dominant P&amp;C core-system vendor) is a strategic investor in "
    "Sixfold, Akur8, and Indico &#8212; hedging across the stack [R24,R25]. "
    "That under-occupied audit axis is the white space Cyrenza&rsquo;s "
    "verification engine is built to exploit.",
)
P("The regulatory direction reinforces it: EIOPA proposes lighter treatment "
  "for explainable models [R8]; Colorado mandates documentation and "
  "attestation [R7]; Solvency II and IFRS 17 require that reported figures "
  "be traceable to underlying data [R31]. Auditable, cited work product is "
  "shifting from differentiator to table stakes &#8212; but the market has "
  "not fully priced it in. [LIKELY]")

# ==========================================================================
# 6. ARCHITECTURE / INNOVATIONS
# ==========================================================================
H("6.&nbsp;&nbsp;The Cyrenza Architecture: Six Innovations")
P("Cyrenza&rsquo;s engine is one agentic pipeline &#8212; stream the model, "
  "call tools, synthesize a cited artifact, review it, persist it &#8212; "
  "hardened by six innovations that together constitute the verification "
  "moat. Each is implemented in code; Section 10 gives the live evidence.")
Hh("6.1&nbsp;&nbsp;Six-marker provenance")
P("Every citable claim in a deliverable routes through a single marker "
  "registry with six source types: vault chunks [PROV], web pages [WEB], "
  "structured facts [FACT], agent-to-agent consultations [CONSULT], "
  "firm-prior work [FIRM], and domain-native data providers (Capital IQ, "
  "Westlaw, CoStar). At render time markers become native footnotes; an "
  "orphaned marker becomes a visible sentinel, never a silent gap. The "
  "model copies a tool&rsquo;s citation token verbatim rather than "
  "reconstructing it &#8212; eliminating a class of fabricated references "
  "by construction.")
Hh("6.2&nbsp;&nbsp;Post-synthesis resolution gates")
P("After synthesis, every [PROV] marker is validated against the vector "
  "store (does the chunk exist; does its source match?) and every [FIRM] "
  "marker against the tenant&rsquo;s artifact table. A fabricated citation "
  "flips the artifact&rsquo;s review status to <i>failed</i> &#8212; the "
  "single most important trust control in the pipeline. This gate has "
  "fired live, twice, catching invented chunk and firm-artifact ids "
  "(Section 10).")
Hh("6.3&nbsp;&nbsp;The adversarial reviewer")
P("Every artifact is read by a specialist reviewer agent selected in tier "
  "order &#8212; archetype specialist, then vertical, then generic &#8212; "
  "before delivery. The reviewer fails <i>open</i> (an outage never blocks "
  "delivery) but a genuine blocking verdict triggers one escalated-tier "
  "retry. It also enforces Verification-Before-Denial: a categorical claim "
  "that the firm has not done X, made without a firm-knowledge check, is "
  "flagged.")
Hh("6.4&nbsp;&nbsp;The compounding firm-knowledge moat")
P("Every artifact a firm produces is auto-indexed into that tenant&rsquo;s "
  "private corpus, classified by provenance and firm-knowledge class. The "
  "next memo can retrieve and cite the last one via a [FIRM] marker &#8212; "
  "&ldquo;have we underwritten this sponsor / market / asset before?&rdquo; "
  "Each deal makes the next one better and harder for a competitor to "
  "replicate, because the corpus is the firm&rsquo;s own accumulated "
  "judgment. This is the asset a horizontal tool structurally cannot copy.")
Hh("6.5&nbsp;&nbsp;Sacred-tier, provable context")
P("Context assembly seats the documents the current task is about "
  "<i>before</i> any budget contest, so the rent roll a memo is built from "
  "can never lose a context slot to a stale memory; firm work product "
  "out-weights personal memory; and the whole selection is scored by a "
  "dedicated context-quality eval &#8212; a harness that turns "
  "&ldquo;best context&rdquo; into a measured number rather than a claim.")
Hh("6.6&nbsp;&nbsp;Cost &amp; isolation: caching and walls")
P("The stable agent prompt and per-turn context carry ephemeral cache "
  "breakpoints, so a multi-round synthesis reuses the expensive prefix at a "
  "fraction of the token cost &#8212; the economics that make a "
  "frontier-model deployment affordable. Tenant isolation is enforced at "
  "the database layer (row-level security), and ethical walls are "
  "deny-by-default exclusion sets applied before content reaches the prompt "
  "&#8212; a confidentiality guarantee professional-services buyers require "
  "and most horizontal tools do not make.")

# ==========================================================================
# 7. CRE WEDGE
# ==========================================================================
H("7.&nbsp;&nbsp;The CRE Wedge: The Cited-Extraction Spine")
P("The wedge is not the memo alone &#8212; it is the cited-extraction spine "
  "the memo sits on: <b>Lease Abstract &#8594; Rent-Roll Normalization "
  "&#8594; Underwriting Model &#8594; Credit / Investment Memo.</b> The "
  "spine is the wedge because it is the only CRE deliverable with objective "
  "ground truth (the lease PDF, the rent roll), which makes it both the most "
  "verification-native (there is something real to cite against) and the "
  "most cold-sellable (provable to a stranger in ninety seconds). It is also "
  "the input to every downstream deliverable, and it is where the analyst "
  "hours go.")
table(
    ["Deliverable", "What it produces", "Status"],
    [
        ["Lease Abstract", "Lease/amendment &#8594; clause-level abstract, every clause cited to its source page", "Live"],
        ["Rent-Roll Normalization", "Any format &#8594; standard schedule + WALT/occupancy, every cell traced, variances flagged", "Live"],
        ["Underwriting Model", "Abstracts + rent roll + T-12 &#8594; cited NOI / cap / DSCR / debt-yield / IRR, conflicts surfaced", "Live"],
        ["Credit Memo (lender)", "Sizing discipline, covenant design, stress tests, recommendation + conditions precedent", "Live (lead)"],
        ["IC / Investment Memo", "Equity thesis: mark-to-market, lease-up, capex, IRR, sensitivity, recommendation", "Live"],
    ],
    [3.6 * cm, 9.4 * cm, 2.0 * cm],
    "Table 3. The Tier-1 CRE wedge cluster. The credit memo leads: its "
    "numbers (DSCR/LTV/debt-yield) are standardized and checkable, its buyer "
    "(a bank property-finance desk) is regulated and fraud-pressured, and it "
    "is the slice already proven (Section 10).",
)
P("Why this is defensible: raw extraction is commoditizing (Clik, LeaseLens, "
  "Blooma). The moat is the cited tie-out, the cross-source reconciliation, "
  "and the adversarial reviewer on top &#8212; not the extraction itself "
  "[CERTAIN]. A rent-roll figure that disagrees with the underlying lease "
  "is surfaced to a variance register with both values and both sources, "
  "rather than silently resolved &#8212; the error-and-fraud layer the "
  "post-2024 underwriting rules now demand.")

# ==========================================================================
# 8. INSURANCE — SECOND VERTICAL
# ==========================================================================
H("8.&nbsp;&nbsp;Insurance: The Earned Second Vertical")
P("The founder&rsquo;s conviction in insurance is correct about the "
  "destination and wrong about the timing. Insurance is the deepest "
  "verification moat &#8212; the cost of a wrong number is bad-faith "
  "liability, a deficient reserve, a market-conduct finding &#8212; and it "
  "carries a regulated tailwind that makes auditable work product "
  "<i>mandatory</i>, not optional. But as move one it is premature: the "
  "go-to-market is partnership-gated, the &ldquo;auditable, source-linked&rdquo; "
  "message is already claimed by funded incumbents (Sixfold, Akur8), and the "
  "depth is not authorable cold by a non-specialist founder. CRE is the "
  "winnable beachhead that builds the engine; insurance is what the engine "
  "earns.")
P("The capability is not hypothetical. Cyrenza has already designed "
  "26 specialist insurance agents &#8212; a production-grade suite spanning "
  "actuarial modeling (Solvency II / IFRS 17 / RBC), claims analytics and "
  "review, fraud insights, reserve analysis, catastrophe-model commentary, "
  "and lines from cyber and marine to D&amp;O, energy, environmental, and "
  "agriculture. They are archived, not immature: the technology is ready; "
  "the market entry is sequenced.")
callout("The bridge is specific: an <b>insurance-cost-aware CRE underwrite.</b> "
        "Insurance cost has doubled to ~2.4% of commercial-property income "
        "in five years (apartments to 3.0%; catastrophe-exposed metros "
        "3&#8211;4&#215; higher), and US multifamily premiums surged ~45% in "
        "2024 [R32]. Insurance is now a first-order CRE underwriting variable "
        "&#8212; the same catastrophe models that drive premiums are what a "
        "CRE underwriter needs to forecast NOI and debt-serviceability. "
        "Cyrenza enters insurance through the deliverable it already owns.")

# ==========================================================================
# 9. WHERE CYRENZA WINS
# ==========================================================================
H("9.&nbsp;&nbsp;Where Cyrenza Wins")
P("Cyrenza&rsquo;s defensibility rests on four moats, each verifiable in "
  "code rather than asserted in a deck:")
bullets([
    "<b>End-to-end provenance, adversarially reviewed.</b> Competitors cite "
    "at the extraction step or answer-with-sources; none combine six-marker "
    "provenance, post-synthesis resolution gates that fail fabricated "
    "citations, and a specialist adversarial reviewer across the whole "
    "document-to-deliverable chain.",
    "<b>The compounding firm-knowledge corpus.</b> A horizontal tool can "
    "match a feature; it cannot replicate a firm&rsquo;s accumulated, "
    "cited deal history. The moat deepens with every artifact and is "
    "specific to each tenant.",
    "<b>Database-layer confidentiality.</b> Row-level tenant isolation plus "
    "deny-by-default ethical walls &#8212; a requirement for "
    "professional-services data that &ldquo;secure platform&rdquo; marketing "
    "does not satisfy.",
    "<b>Focus as a structural advantage.</b> One vertical, one wedge, a "
    "ladder of proofs. The competitor risk (a funded finance player pivoting "
    "to CRE) is real, but Cyrenza&rsquo;s depth in the cited spine and the "
    "SA proving ground &#8212; uncontested, IVS-aligned, transferable "
    "&#8212; is a head start on the exact axis that matters.",
])
P("Against the most credible incumbent, Altus / ARGUS Assist, the contrast "
  "is sharpest: Altus publishes Cyrenza&rsquo;s own thesis (outputs that "
  "&ldquo;look plausible while quietly encoding assumptions that won&rsquo;t "
  "survive scrutiny from a lender, auditor, or LP&rdquo;) but delivers it "
  "locked inside the ARGUS valuation workflow, for ARGUS licensees [R20]. "
  "Cyrenza is document-to-deliverable across the whole deal lifecycle, on "
  "any stack, no licence required, and strongest exactly where ARGUS is "
  "thin.")

# ==========================================================================
# 10. PROOF
# ==========================================================================
H("10.&nbsp;&nbsp;Proof &amp; Honest Current State")
P("A verification company should publish a verifiable paper. Cyrenza "
  "maintains a live verification log that promotes a capability to "
  "&ldquo;verified&rdquo; only on observed behavior against the running "
  "stack &#8212; never on code reading alone. As of June 2026, 15 of 19 "
  "load-bearing claims are verified live:")
bullets([
    "<b>Verified live:</b> signup/login and re-login continuity; tenant "
    "isolation under row-level security; the SSE streaming protocol and "
    "mid-stream resume; agentic RAG producing a cited artifact; the "
    "resolution gates firing on fabricated citations (twice); document "
    "indexing on local embeddings; memory write and semantic recall; "
    "tool-use streaming; and an end-to-end catalog-workflow run.",
    "<b>Proven exemplars:</b> five register-grade CRE deliverables baked "
    "against real documents &#8212; a lease abstract (89 footnotes), a debt "
    "placement memo (130), a development feasibility memo (137), an asset "
    "business plan (105), and a gold-standard credit memo (88 footnotes, "
    "4 source files, zero fabricated references). The credit-memo exemplar "
    "came from a turn in which the agent&rsquo;s first attempt was "
    "gate-failed and voluntarily re-baked clean &#8212; the fail-visible "
    "loop working end to end.",
    "<b>Honest gaps:</b> the firm-knowledge compounding loop is mechanism-"
    "verified (a second memo retrieved and cited the first) but a fully "
    "gate-clean two-memo run, and the headline economics, await a "
    "capable (frontier) model at adequate quota; the streamed front-end walk "
    "awaits the production UI. These are demonstrations pending an input, "
    "not unbuilt capability.",
])
P("The candid framing the company holds internally: the engine is real and "
  "substantially proven on real infrastructure; the differentiator "
  "(cited artifact + reviewer + provenance) is proven as code and, "
  "increasingly, live. The make-or-break gate is a capable-model run at "
  "scale &#8212; the one input still being provisioned.")

# ==========================================================================
# 11. GTM & ECONOMICS
# ==========================================================================
H("11.&nbsp;&nbsp;Go-to-Market, Buyers &amp; Economics")
P("South Africa is the proving ground; the architecture is global. SA is "
  "the only &ldquo;Transparent&rdquo;-tier CRE market in Sub-Saharan Africa, "
  "IVS-aligned and uncontested &#8212; the core transfers, the field is "
  "open. Buyers: big-four bank property-finance desks (Standard Bank, RMB, "
  "Nedbank, Absa, Investec) for the credit memo; JSE-listed REITs and LP "
  "funds for the IC memo. The US is the scale engine &#8212; private "
  "acquisitions principals (cold-closable) graduating to lenders and debt "
  "funds at higher contract value. A named early channel is the AI-for-CRE "
  "Collective (~700 paying members), entered by contributing one documented "
  "workflow rather than competing as tool number 651.")
P("The pricing model is value-anchored (analyst-time saved, risk reduced), "
  "not calibrated to data-subscription benchmarks, across Solo, Team, Firm, "
  "and Enterprise tiers. Modelled gross margins are healthy at realistic "
  "utilization, and a design-partner cohort trades first-year discounts for "
  "case studies and references. Two honest caveats: pricing/ACV remains the "
  "single biggest unvalidated assumption (to be tested with three SA buyers "
  "before the roadmap commits), and the capable-model cost is the clock that "
  "the caching work (Section 6.6) is designed to slow.")

# ==========================================================================
# 12. RISKS
# ==========================================================================
H("12.&nbsp;&nbsp;Risks &amp; Open Questions")
bullets([
    "<b>Proof risk.</b> If the engine is never proven on a real CRE memo "
    "with a capable model at scale, the thesis is unrealized. This is the "
    "gate everything else depends on, and the current focus.",
    "<b>Runway risk.</b> The proof that constitutes the fundraise must "
    "arrive before capital runs out; the frontier-model cost is the "
    "binding constraint.",
    "<b>Breadth risk.</b> Re-opening verticals, agents, or geographies "
    "before the first proof exists is the original failure mode &#8212; "
    "explicitly guarded against.",
    "<b>Competitive clock.</b> A funded finance player (e.g. Rogo) could "
    "pivot to CRE; a point tool (Diald) already names a memo product. The "
    "answer is depth on the verification axis and speed to the first "
    "validated customer.",
    "<b>Pricing.</b> Unvalidated; to be settled with real buyers, not "
    "modelled in isolation.",
])

# ==========================================================================
# 13. CONCLUSION
# ==========================================================================
H("13.&nbsp;&nbsp;Conclusion")
P("The services-as-software wave makes it possible to sell finished "
  "professional work product, not just tools &#8212; a market many times "
  "the size of software. The gate on that market in regulated, high-stakes "
  "domains is trust, and trust is an engineering problem: cited extraction, "
  "provenance that resolves, adversarial review, a compounding firm-memory, "
  "and confidentiality enforced at the data layer. Cyrenza is built as that "
  "engine and pointed at the one large vertical &#8212; commercial real "
  "estate &#8212; that is document-grounded, un-owned, verification-native, "
  "and sellable cold, with insurance as the earned second act its 26 "
  "designed agents already anticipate. The strategy is set, the engine is "
  "built and substantially proven, and the remaining gate is singular and "
  "known. The company&rsquo;s discipline &#8212; advance only on proof "
  "&#8212; is the same discipline it sells: work you can put your name on.")

# ==========================================================================
# REFERENCES
# ==========================================================================
story.append(PageBreak())
H("References")
refs = [
    "[R1] J. Bek, &ldquo;Services: The New Software,&rdquo; Sequoia Capital, Mar 5, 2026. sequoiacap.com/article/services-the-new-software/",
    "[R2] V. Magesh et al., &ldquo;Hallucination-Free? Assessing the Reliability of Leading AI Legal Research Tools,&rdquo; Stanford RegLab, 2024&#8211;25. reglab.stanford.edu",
    "[R3] &ldquo;Deloitte to partially refund Australian government over AI errors,&rdquo; Oct 2025. theregister.com / cfodive.com",
    "[R4] &ldquo;Fannie Mae discloses probe, says mortgage fraud is top risk,&rdquo; The Real Deal, Nov 2024. therealdeal.com",
    "[R5] &ldquo;Fannie Mae and Freddie Mac tighten lending regulations,&rdquo; LightBox; Multifamily Dive, 2024. lightboxre.com / multifamilydive.com",
    "[R6] NAIC Model Bulletin on the Use of AI Systems by Insurers, adopted Dec 2023; state-adoption map. content.naic.org",
    "[R7] Colorado SB 21-169 and Regulation 10-1-1. doi.colorado.gov / natlawreview.com",
    "[R8] EU AI Act Annex III 5(c); EIOPA Opinion on AI governance, Aug 2025. artificialintelligenceact.eu / eiopa.europa.eu",
    "[R9] CoStar Group press room, 2025 (property as the world&rsquo;s largest asset class). costargroup.com",
    "[R10] JLL, &ldquo;The Future of AI in CRE&rdquo; / &ldquo;Real estate&rsquo;s AI reality check.&rdquo; jll.com",
    "[R11] Blooma / AcquiOS / LenderBox (vendor productivity data; directional). blooma.ai / acquios.ai / lenderbox.ai",
    "[R12] &ldquo;Legal AI startup Harvey raises $200M at $11B valuation,&rdquo; CNBC, Mar 2026. cnbc.com",
    "[R13] &ldquo;Rogo raises $75M Series C at $750M,&rdquo; Jan 2026. fintech.global / axios.com",
    "[R14] &ldquo;AI startup Hebbia raised $130M at $700M,&rdquo; Jul 2024. finance.yahoo.com / sacra.com",
    "[R15] &ldquo;Blooma raises $15M Series A,&rdquo; Jun 2021. businesswire.com",
    "[R16] Clik.ai automated underwriting (extraction accuracy). clik.ai",
    "[R17] RealQuant (cell-level citations for CRE underwriting). realquant.ai",
    "[R18] Prophia lease abstraction (AI + expert validation). prophia.com",
    "[R19] &ldquo;Diald AI early-stage funding ($3.75M),&rdquo; Dec 2025. commercialobserver.com / businesswire.com",
    "[R20] &ldquo;Altus Group unveils ARGUS Assist&rdquo;; ISO 42001 commitment. altusgroup.com",
    "[R21] &ldquo;CoStar Group completes acquisition of Matterport,&rdquo; Feb 2025. costargroup.com",
    "[R22] AI-in-insurance market estimates (Mordor, Fortune Business Insights, Precedence, SNS) &#8212; ranges diverge; growth 27&#8211;34% CAGR. globenewswire.com / fortunebusinessinsights.com",
    "[R23] Insurtech funding 2025 (~$5.08B, +19.5%); AI-deal share. insuretechtrends.com / riskandinsurance.com / cbinsights.com",
    "[R24] &ldquo;Sixfold raises $30M Series B,&rdquo; Jan 2026 (audit-ready underwriting rationale). sixfold.ai / ffnews.com",
    "[R25] &ldquo;Akur8 secures $120M Series C&rdquo; ($180M total; white-box pricing). akur8.com",
    "[R26] &ldquo;Federato raises to $80M (Series C),&rdquo; Nov 2024. federato.ai / reinsurancene.ws",
    "[R27] Cytora acquired by Applied Systems, 2025. crunchbase.com / cytora.com",
    "[R28] &ldquo;Gradient AI secures $56M Series C,&rdquo; Jul 2024. businesswire.com / gradientai.com",
    "[R29] &ldquo;Shift Technology raises $220M at $1B,&rdquo; 2021 (valuation stale). techcrunch.com",
    "[R30] &ldquo;CCC acquires EvolutionIQ for $730M,&rdquo; Dec 2024 / Jan 2025. businesswire.com / cccis.com",
    "[R31] Insurance data lineage for IFRS 17 / Solvency II auditability. alation.com / actuary.org (cite primary standards for formal use)",
    "[R32] MSCI (insurance ~2.4% of commercial-property income); Moody&rsquo;s / CBC (US multifamily premiums +45% in 2024). msci.com / cbcworldwide.com",
]
for r in refs:
    story.append(Paragraph(r, REF))
story.append(Spacer(1, 10))
story.append(Paragraph(
    "Note on sourcing rigor: market-size figures from commercial research "
    "publishers diverge widely and are presented as ranges, not facts. "
    "Several valuations (e.g. Shift, Tractable) are pre-2024 and flagged as "
    "stale. The &ldquo;$60B insurtech&rdquo; figure circulating in trade "
    "press is cumulative since 2012, not annual. Cyrenza capability claims "
    "are backed by the live verification log (Section 10).", FOOT))


# --------------------------------------------------------------------------
# Page furniture: header rule + footer with page numbers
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
    # header
    canvas.setStrokeColor(HAIR)
    canvas.setLineWidth(0.5)
    canvas.line(2.4 * cm, A4[1] - 1.6 * cm, A4[0] - 2.4 * cm, A4[1] - 1.6 * cm)
    canvas.setFont("Helvetica", 7.3)
    canvas.setFillColor(MIDGRAY)
    canvas.drawString(2.4 * cm, A4[1] - 1.45 * cm,
                      "CYRENZA RESEARCH")
    canvas.drawRightString(A4[0] - 2.4 * cm, A4[1] - 1.45 * cm,
                           "The Verification Layer for Professional AI Work Product")
    # footer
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
    title="Cyrenza CRE + Insurance Research Paper",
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
