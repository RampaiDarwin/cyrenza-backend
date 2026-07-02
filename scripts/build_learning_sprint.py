#!/usr/bin/env python
"""Build the Cyrenza Founder Learning Sprint as a B&W PDF.

Same professional layout as scripts/build_cre_landscape_paper.py. A dated
6-week curriculum taking two non-CRE-expert founders to domain + category
fluency (credible to a CRE buyer and an investor).

    .venv/bin/python -m scripts.build_learning_sprint
Output: docs/research/founder_learning_sprint.pdf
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
HAIR = "#BBBBBB"
BOXBG = "#F2F2F2"

OUT = pathlib.Path(__file__).resolve().parent.parent / "docs" / "research"
OUT.mkdir(parents=True, exist_ok=True)
PDF = OUT / "founder_learning_sprint.pdf"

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


def milestone(txt):
    P("<b>Milestone &#8212;</b> " + txt)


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
story.append(Paragraph("&#8212;&nbsp;&nbsp;CYRENZA&nbsp;&nbsp;&#8212;", META))
story.append(Spacer(1, 0.5 * cm))
story.append(Paragraph("The Founder Learning Sprint", TITLE))
story.append(Paragraph(
    "Six weeks from non-experts to credible &#8212; to a CRE buyer and to "
    "an investor", SUBTITLE))
story.append(Paragraph("Cyrenza, Inc.", AUTHORLINE))
story.append(Spacer(1, 0.2 * cm))
story.append(Paragraph("Internal &nbsp;|&nbsp; June 2026", META))
story.append(Spacer(1, 0.9 * cm))
story.append(Paragraph("THE GOAL", ABSTRACT_H))
story.append(Paragraph(
    "You are two capable founders &#8212; one technical, one commercial "
    "&#8212; building the AI platform for Commercial Real Estate without yet "
    "being CRE experts. That gap is closeable, fast, and it is the "
    "prerequisite for everything else: you cannot build the right product, "
    "sell credibly to a CRE professional, or survive investor diligence "
    "until you can speak the domain cold. This sprint is six weeks of "
    "deliberate learning across four domains &#8212; how CRE works, who buys "
    "and how, the AI/trust craft, and the business/thesis &#8212; each week "
    "owned, time-boxed, and ending in a checkable milestone. The rule "
    "throughout: real conversations beat passive reading, and every week "
    "produces an artifact. Do this, and in six weeks you walk into a deal "
    "desk or a partner meeting as people who understand the work, not "
    "tourists selling software.", ABSTRACT))
story.append(NextPageTemplate("body"))
story.append(PageBreak())

# ==========================================================================
# OPERATING PRINCIPLES
# ==========================================================================
H("How to run the sprint")
bullets([
    "<b>Interviews beat reading.</b> The fastest path to fluency (and to the "
    "buying signal) is talking to real CRE professionals. Reading sets up the "
    "questions; the conversations give the texture.",
    "<b>Both of you do Domains 1 and 4</b> (how CRE works; the business / "
    "thesis) &#8212; these are shared language. <b>Specialize on the middle:</b> "
    "Commercial owns Domain 2 (the buyer / the sale); Technical owns Domain 3 "
    "(the product / AI craft).",
    "<b>Time-box it.</b> Daily 30-minute standup; a one-hour Friday review "
    "against the week's milestone. If a milestone slips, it rolls &#8212; don't "
    "skip it.",
    "<b>Every week ships an artifact</b> (a glossary, a toil map, a one-page "
    "ICP, a punch list, a pitch outline). No passive weeks.",
])
callout("If you only had one week, do Week 2 &#8212; the customer interviews. "
        "Domain knowledge, the buyer, and product-fit all flow out of them. "
        "Everything else compounds off those conversations.")

# ==========================================================================
# THE SIX WEEKS
# ==========================================================================
H("The six weeks")

Hh("Week 1 &#8212; Domain immersion &nbsp;<font size=9>(Both)</font>")
P("Become conversant in how a CRE deal actually works and what it produces.")
bullets([
    "Read the Cyrenza CRE Landscape research paper cold &#8212; both of you.",
    "Obtain and study 2&#8211;3 <b>real</b> examples of each deliverable: a credit "
    "memo, an IC / investment memo, a rent roll, an ARGUS underwriting model.",
    "Work through the free <i>A.CRE (Adventures in CRE)</i> Excel underwriting "
    "models to feel how NOI, cap rate, DSCR, and returns are built.",
    "Build a 20-term glossary of the words you keep hitting (NOI, cap rate, "
    "DSCR, LTV, WALT/WALE, GLA, gross vs net lease, s25BB, reversion).",
])
milestone("Both founders can sketch the deal lifecycle, name each work "
          "product, and say what each persona (analyst, credit officer, "
          "valuer, asset manager, IC member) is measured on &#8212; without notes.")

Hh("Week 2 &#8212; The voice of the customer &nbsp;<font size=9>(Both; Commercial coordinates)</font>")
P("Replace assumptions with the texture only practitioners have &#8212; and "
  "surface the real buying signal.")
bullets([
    "Line up 10&#8211;12 CRE professionals: 2&#8211;3 analysts, a bank credit "
    "officer, a SACPVP valuer, a REIT / fund principal, a broker, an asset "
    "manager.",
    "Run 30&#8211;45 minute interviews. Ask each to walk you through their "
    "<b>last deal end-to-end</b>, and &#8212; the key question &#8212; "
    "<b>what they hate doing.</b>",
    "Record and transcribe every one. Tag the toil and the willingness-to-pay "
    "signals as you go.",
])
milestone("10+ interviews completed; a ranked <b>toil map</b> (the manual "
          "work they hate most) and a <b>buying-signal list</b> (who would pay, "
          "for what, and what blocks adoption).")

Hh("Week 3 &#8212; The buyer and the sale &nbsp;<font size=9>(Commercial leads)</font>")
P("Understand who signs, who uses, and how a CRE firm actually adopts software.")
bullets([
    "Dissect how Harvey, CoStar, and ARGUS sell and price (case studies, "
    "pricing, go-to-market).",
    "Map <b>who signs the check</b> (desk head / CFO / fund principal) versus "
    "<b>who uses it</b> (the analyst), per buyer type.",
    "Document the enterprise buying process: procurement, the security and "
    "<b>data-residency</b> review, the pilot, the annual contract.",
    "Draft the Cyrenza ICP (ideal customer profile) and a named design-partner "
    "shortlist from the Week-2 contacts.",
])
milestone("A one-page ICP, a buying-process map, and a named design-partner "
          "shortlist of five or more.")

Hh("Week 4 &#8212; The product and the AI craft &nbsp;<font size=9>(Technical leads)</font>")
P("Internalize why verification is the moat, and what infrastructure the "
  "trust domain will demand.")
bullets([
    "Articulate the <b>verification / trust moat</b>: why &#8220;cited and "
    "checkable&#8221; is the only adoptable form of AI where a wrong number "
    "ends careers.",
    "Read both Harvey engineering posts (the Vault presigned-upload one and "
    "the cloud-agent-infrastructure one) and the Cyrenza data-residency / ZDR "
    "note.",
    "Review your own reliability audit; turn it into a prioritized punch list.",
    "Map the multi-model / cost-routing strategy and the data-residency tiers "
    "(demo &#8594; ZDR-with-frontier &#8594; regional &#8594; single-tenant).",
])
milestone("Technical can articulate the verification moat and the multi-model "
          "/ ZDR roadmap; a prioritized reliability + data-residency punch list "
          "exists (what must be true before a pilot).")

Hh("Week 5 &#8212; The business, the thesis, the pricing &nbsp;<font size=9>(Both)</font>")
P("Own the narrative an investor will test &#8212; from memory.")
bullets([
    "Read Sequoia's <i>Services: The New Software</i> essay cold (you keep "
    "citing it &#8212; know the 6:1, autopilot-vs-copilot argument exactly).",
    "Internalize the locked pricing: value-based per-seat, $500&#8211;1,000 / "
    "seat / month, $150&#8211;250k blended ACV &#8212; <b>not</b> cost-plus.",
    "Map the category: Harvey / legal as the template; EliseAI, Basis, Juniper "
    "Square in CRE; the open deal-desk slot.",
    "Learn the unit economics (~90% gross margin) and the Harvey math to "
    "$100M; learn how vertical-AI raises (ARR / NRR / gross margin; the "
    "September window).",
])
milestone("Both founders can deliver, from memory, the services-as-software "
          "thesis, the pricing, and the path to $100M; a draft investor-"
          "narrative outline exists.")

Hh("Week 6 &#8212; Synthesis to first proof &nbsp;<font size=9>(Both)</font>")
P("Convert six weeks of learning into the first real move.")
bullets([
    "Lock the wedge ICP and define the narrow demo-floor (the minimum that "
    "must work flawlessly).",
    "Advance one or two Week-2 contacts toward a pilot or letter of intent.",
    "Tell the pitch once to a friendly investor or advisor; capture every "
    "question you could not answer.",
])
milestone("One design-partner conversation advanced to a pilot ask; the pitch "
          "delivered once to a real listener; a written list of the gaps this "
          "sprint did not close (the input to the next one).")

# ==========================================================================
# SUMMARY TABLE
# ==========================================================================
H("The sprint at a glance")
table(
    ["Wk", "Theme", "Lead", "Milestone"],
    [["1", "Domain immersion", "Both", "Sketch the lifecycle + work products + personas, no notes"],
     ["2", "Voice of the customer", "Both / Comm.", "10+ interviews; toil map + buying-signal list"],
     ["3", "The buyer &amp; the sale", "Commercial", "1-page ICP + buying-process map + design-partner shortlist"],
     ["4", "Product &amp; AI craft", "Technical", "Verification + multi-model/ZDR roadmap; reliability punch list"],
     ["5", "Business, thesis, pricing", "Both", "Thesis + pricing + $100M math from memory; pitch outline"],
     ["6", "Synthesis &#8594; first proof", "Both", "1 pilot ask advanced; pitch told once; gap list"]],
    [1.0 * cm, 3.6 * cm, 2.2 * cm, 8.6 * cm],
    caption="A six-week cadence. Milestones are checkable; if one slips it rolls "
            "rather than getting skipped.")
P("Six weeks will not make you CRE veterans. It will make you two founders who "
  "understand the work, can hold a real conversation with a credit officer or a "
  "fund principal, and can defend the thesis and the pricing in front of an "
  "investor. That is the bar this sprint is built to clear &#8212; and it is the "
  "bar between a tourist selling software and a partner selling the work.")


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
                             "Cyrenza, Inc. · Internal · June 2026")
    canvas.restoreState()


def _body_page(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(HAIR)
    canvas.setLineWidth(0.5)
    canvas.line(2.4 * cm, A4[1] - 1.6 * cm, A4[0] - 2.4 * cm, A4[1] - 1.6 * cm)
    canvas.setFont("Helvetica", 7.3)
    canvas.setFillColor(MIDGRAY)
    canvas.drawString(2.4 * cm, A4[1] - 1.45 * cm, "CYRENZA")
    canvas.drawRightString(A4[0] - 2.4 * cm, A4[1] - 1.45 * cm,
                           "The Founder Learning Sprint")
    canvas.setStrokeColor(HAIR)
    canvas.line(2.4 * cm, 1.5 * cm, A4[0] - 2.4 * cm, 1.5 * cm)
    canvas.setFont("Helvetica", 7.3)
    canvas.drawString(2.4 * cm, 1.15 * cm, "Cyrenza, Inc. · Internal")
    canvas.drawRightString(A4[0] - 2.4 * cm, 1.15 * cm, f"Page {doc.page}")
    canvas.restoreState()


doc = BaseDocTemplate(
    str(PDF), pagesize=A4,
    leftMargin=2.4 * cm, rightMargin=2.4 * cm,
    topMargin=2.0 * cm, bottomMargin=2.0 * cm,
    title="Cyrenza Founder Learning Sprint",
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
