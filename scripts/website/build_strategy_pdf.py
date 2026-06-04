"""
How We Sell Cyrenza — Internal Strategy Document
Professional PDF with cover, contents, body, page numbers, running header.
"""
from datetime import date

from reportlab.lib.colors import HexColor, white
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    HRFlowable,
    KeepTogether,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

# --- Typography ---------------------------------------------------------
# Helvetica family is robust and built into PDF. We register the Helvetica
# Neue family from the system for a cleaner display weight where possible,
# but fall back to Helvetica if registration fails.

BODY_FONT = "Helvetica"
BODY_BOLD = "Helvetica-Bold"
BODY_ITALIC = "Helvetica-Oblique"
DISPLAY_FONT = "Helvetica-Bold"

# Optional registration of Avenir for display weight if present
try:
    pdfmetrics.registerFont(TTFont("AvenirNext-Demi",
        "/System/Library/Fonts/Avenir Next.ttc"))
    DISPLAY_FONT = "AvenirNext-Demi"
except Exception:
    pass


# --- Palette -----------------------------------------------------------
NAVY      = HexColor("#0A1F44")
INK       = HexColor("#1A1A1A")
SLATE     = HexColor("#3C3C3C")
MID_GREY  = HexColor("#6B6B6B")
RULE_GREY = HexColor("#CCCCCC")
ACCENT    = HexColor("#9B7B2E")  # Muted bronze
PALE_BG   = HexColor("#F5F2EC")  # Subtle warm panel for callouts
TABLE_HDR = HexColor("#0A1F44")
TABLE_ALT = HexColor("#F5F5F5")


# --- Layout ------------------------------------------------------------
PAGE_W, PAGE_H = LETTER
M_LEFT   = 1.10 * inch
M_RIGHT  = 1.10 * inch
M_TOP    = 1.05 * inch
M_BOT    = 1.00 * inch
FRAME_W  = PAGE_W - M_LEFT - M_RIGHT
FRAME_H  = PAGE_H - M_TOP - M_BOT


# --- Paragraph styles --------------------------------------------------
def make_styles():
    base = getSampleStyleSheet()

    s = {}

    s["CoverTitle"] = ParagraphStyle(
        "CoverTitle", parent=base["Title"],
        fontName=DISPLAY_FONT, fontSize=36, leading=42,
        textColor=NAVY, alignment=TA_LEFT, spaceAfter=10,
    )
    s["CoverSubtitle"] = ParagraphStyle(
        "CoverSubtitle", parent=base["Normal"],
        fontName=BODY_FONT, fontSize=14, leading=20,
        textColor=SLATE, alignment=TA_LEFT, spaceAfter=4,
    )
    s["CoverEyebrow"] = ParagraphStyle(
        "CoverEyebrow", parent=base["Normal"],
        fontName=BODY_BOLD, fontSize=10, leading=12,
        textColor=ACCENT, alignment=TA_LEFT, spaceAfter=20,
    )
    s["CoverMeta"] = ParagraphStyle(
        "CoverMeta", parent=base["Normal"],
        fontName=BODY_FONT, fontSize=9.5, leading=14,
        textColor=MID_GREY, alignment=TA_LEFT,
    )

    s["TocTitle"] = ParagraphStyle(
        "TocTitle", parent=base["Heading1"],
        fontName=DISPLAY_FONT, fontSize=22, leading=26,
        textColor=NAVY, alignment=TA_LEFT, spaceAfter=18,
    )
    s["TocItem"] = ParagraphStyle(
        "TocItem", parent=base["Normal"],
        fontName=BODY_FONT, fontSize=10.5, leading=18,
        textColor=INK, alignment=TA_LEFT,
    )
    s["TocItemMuted"] = ParagraphStyle(
        "TocItemMuted", parent=base["Normal"],
        fontName=BODY_FONT, fontSize=10.5, leading=18,
        textColor=MID_GREY, alignment=TA_LEFT,
    )

    s["H1"] = ParagraphStyle(
        "H1", parent=base["Heading1"],
        fontName=DISPLAY_FONT, fontSize=20, leading=26,
        textColor=NAVY, alignment=TA_LEFT,
        spaceBefore=4, spaceAfter=10,
    )
    s["Eyebrow"] = ParagraphStyle(
        "Eyebrow", parent=base["Normal"],
        fontName=BODY_BOLD, fontSize=8.5, leading=10,
        textColor=ACCENT, alignment=TA_LEFT,
        spaceBefore=0, spaceAfter=4,
    )
    s["H2"] = ParagraphStyle(
        "H2", parent=base["Heading2"],
        fontName=DISPLAY_FONT, fontSize=14, leading=18,
        textColor=NAVY, alignment=TA_LEFT,
        spaceBefore=14, spaceAfter=6,
    )
    s["H3"] = ParagraphStyle(
        "H3", parent=base["Heading3"],
        fontName=BODY_BOLD, fontSize=11, leading=14,
        textColor=INK, alignment=TA_LEFT,
        spaceBefore=10, spaceAfter=3,
    )
    s["Body"] = ParagraphStyle(
        "Body", parent=base["BodyText"],
        fontName=BODY_FONT, fontSize=10.5, leading=15.5,
        textColor=INK, alignment=TA_JUSTIFY,
        spaceBefore=0, spaceAfter=8,
    )
    s["BodyTight"] = ParagraphStyle(
        "BodyTight", parent=base["BodyText"],
        fontName=BODY_FONT, fontSize=10.5, leading=15.5,
        textColor=INK, alignment=TA_JUSTIFY,
        spaceBefore=0, spaceAfter=4,
    )
    s["Bullet"] = ParagraphStyle(
        "Bullet", parent=base["BodyText"],
        fontName=BODY_FONT, fontSize=10.5, leading=15,
        textColor=INK, alignment=TA_LEFT,
        leftIndent=14, bulletIndent=2, spaceAfter=3,
    )
    s["Numbered"] = ParagraphStyle(
        "Numbered", parent=base["BodyText"],
        fontName=BODY_FONT, fontSize=10.5, leading=15,
        textColor=INK, alignment=TA_LEFT,
        leftIndent=18, bulletIndent=2, spaceAfter=3,
    )
    s["Pull"] = ParagraphStyle(
        "Pull", parent=base["BodyText"],
        fontName=BODY_ITALIC, fontSize=12, leading=18,
        textColor=NAVY, alignment=TA_LEFT,
        leftIndent=14, rightIndent=14,
        borderColor=ACCENT, borderWidth=0,
        spaceBefore=8, spaceAfter=10,
    )
    s["Callout"] = ParagraphStyle(
        "Callout", parent=base["BodyText"],
        fontName=BODY_FONT, fontSize=10, leading=14,
        textColor=INK, alignment=TA_LEFT,
        backColor=PALE_BG,
        borderPadding=(8, 10, 8, 10),
        leftIndent=0, rightIndent=0,
        spaceBefore=6, spaceAfter=10,
    )
    s["CalloutLabel"] = ParagraphStyle(
        "CalloutLabel", parent=base["Normal"],
        fontName=BODY_BOLD, fontSize=8.5, leading=10,
        textColor=ACCENT, alignment=TA_LEFT, spaceAfter=2,
    )
    s["TableCell"] = ParagraphStyle(
        "TableCell", parent=base["BodyText"],
        fontName=BODY_FONT, fontSize=9.5, leading=13,
        textColor=INK, alignment=TA_LEFT,
    )
    s["TableHead"] = ParagraphStyle(
        "TableHead", parent=base["BodyText"],
        fontName=BODY_BOLD, fontSize=9.5, leading=13,
        textColor=white, alignment=TA_LEFT,
    )
    s["Footer"] = ParagraphStyle(
        "Footer", parent=base["Normal"],
        fontName=BODY_FONT, fontSize=8, leading=10,
        textColor=MID_GREY, alignment=TA_LEFT,
    )
    return s


STYLES = make_styles()


# --- Page templates ----------------------------------------------------
def cover_page(canvas_, doc):
    canvas_.saveState()
    # Faint accent bar down the left edge
    canvas_.setFillColor(NAVY)
    canvas_.rect(0, 0, 0.35 * inch, PAGE_H, stroke=0, fill=1)
    canvas_.setFillColor(ACCENT)
    canvas_.rect(0.35 * inch, 0, 0.06 * inch, PAGE_H, stroke=0, fill=1)
    canvas_.restoreState()


def content_page(canvas_, doc):
    canvas_.saveState()

    # Running header — title + classification, separated by hairline
    canvas_.setFont(BODY_FONT, 8.5)
    canvas_.setFillColor(MID_GREY)
    canvas_.drawString(M_LEFT, PAGE_H - 0.55 * inch,
                       "How We Sell Cyrenza")

    canvas_.setFont(BODY_BOLD, 8.5)
    canvas_.setFillColor(ACCENT)
    canvas_.drawRightString(PAGE_W - M_RIGHT, PAGE_H - 0.55 * inch,
                            "INTERNAL  ·  STRATEGY")

    canvas_.setStrokeColor(RULE_GREY)
    canvas_.setLineWidth(0.4)
    canvas_.line(M_LEFT, PAGE_H - 0.65 * inch,
                 PAGE_W - M_RIGHT, PAGE_H - 0.65 * inch)

    # Footer — version left, page number right
    canvas_.setFont(BODY_FONT, 8)
    canvas_.setFillColor(MID_GREY)
    canvas_.drawString(M_LEFT, 0.55 * inch,
                       "v1.0  ·  May 2026")
    canvas_.drawRightString(PAGE_W - M_RIGHT, 0.55 * inch,
                            f"{doc.page}")

    canvas_.restoreState()


# --- Helpers -----------------------------------------------------------
def hr(width_pts=None, color=RULE_GREY, thickness=0.4, before=4, after=8):
    return HRFlowable(width=width_pts or "100%", thickness=thickness,
                      color=color, spaceBefore=before, spaceAfter=after,
                      lineCap="round")


def numbered(items, style_key="Numbered"):
    out = []
    for i, item in enumerate(items, 1):
        out.append(Paragraph(f"{i}. {item}", STYLES[style_key]))
    return out


def bullets(items, style_key="Bullet"):
    out = []
    for item in items:
        out.append(Paragraph(f"•&nbsp;&nbsp;{item}", STYLES[style_key]))
    return out


def callout(label, text):
    return [
        Paragraph(label.upper(), STYLES["CalloutLabel"]),
        Paragraph(text, STYLES["Callout"]),
    ]


def section_heading(eyebrow, h1):
    return [
        Paragraph(eyebrow.upper(), STYLES["Eyebrow"]),
        Paragraph(h1, STYLES["H1"]),
        hr(thickness=0.6, color=ACCENT, before=0, after=14),
    ]


def two_col_table(rows, col_widths=None):
    table_rows = []
    for left, right in rows:
        table_rows.append([
            Paragraph(left, STYLES["TableCell"]),
            Paragraph(right, STYLES["TableCell"]),
        ])
    cw = col_widths or [FRAME_W * 0.32, FRAME_W * 0.68]
    t = Table(table_rows, colWidths=cw, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -2), 0.3, RULE_GREY),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


def heading_table(headers, rows, col_widths=None):
    table_rows = [[Paragraph(h, STYLES["TableHead"]) for h in headers]]
    for r in rows:
        table_rows.append([Paragraph(c, STYLES["TableCell"]) for c in r])
    cw = col_widths or [FRAME_W / len(headers)] * len(headers)
    t = Table(table_rows, colWidths=cw, hAlign="LEFT", repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), TABLE_HDR),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [white, TABLE_ALT]),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    return t


# --- Build document ----------------------------------------------------
def build(output_path):
    doc = BaseDocTemplate(
        output_path, pagesize=LETTER,
        leftMargin=M_LEFT, rightMargin=M_RIGHT,
        topMargin=M_TOP, bottomMargin=M_BOT,
        title="How We Sell Cyrenza — Internal Strategy",
        author="Cyrenza", subject="Internal positioning and website framing",
    )

    cover_frame = Frame(M_LEFT, M_BOT, FRAME_W, FRAME_H,
                        leftPadding=0, rightPadding=0,
                        topPadding=0, bottomPadding=0, id="cover")
    body_frame = Frame(M_LEFT, M_BOT, FRAME_W, FRAME_H,
                       leftPadding=0, rightPadding=0,
                       topPadding=0, bottomPadding=0, id="body")

    doc.addPageTemplates([
        PageTemplate(id="Cover", frames=cover_frame, onPage=cover_page),
        PageTemplate(id="Content", frames=body_frame, onPage=content_page),
    ])

    story = []

    # ---------------- COVER ------------------------------------------
    story.append(Spacer(1, 2.4 * inch))
    story.append(Paragraph("INTERNAL  ·  STRATEGY", STYLES["CoverEyebrow"]))
    story.append(Paragraph("How We Sell Cyrenza", STYLES["CoverTitle"]))
    story.append(Paragraph(
        "Framing, positioning, and website strategy for cyrenza.com",
        STYLES["CoverSubtitle"]))
    story.append(Spacer(1, 2.6 * inch))
    story.append(hr(width_pts=3.5 * inch, color=ACCENT,
                    thickness=1.0, before=0, after=14))
    story.append(Paragraph("Version 1.1", STYLES["CoverMeta"]))
    story.append(Paragraph(date.today().strftime("%B %Y"),
                           STYLES["CoverMeta"]))
    story.append(Spacer(1, 0.06 * inch))
    story.append(Paragraph("Cyrenza  ·  Confidential — Internal Use Only",
                           STYLES["CoverMeta"]))

    story.append(NextPageTemplate("Content"))
    story.append(PageBreak())

    # ---------------- DOCUMENT INFO ----------------------------------
    story.extend(section_heading("Document", "Document information"))
    story.append(two_col_table([
        ("Title", "How We Sell Cyrenza"),
        ("Subtitle", "Framing, positioning, and website strategy for cyrenza.com"),
        ("Version", "1.0"),
        ("Status", "Active — under iteration"),
        ("Audience", "Cyrenza founders, leadership, marketing, design, "
                     "and any contributor to cyrenza.com or sales collateral"),
        ("Distribution", "Internal only. Not for circulation outside Cyrenza."),
        ("Owner", "Office of the CEO"),
        ("Supersedes", "All prior positioning notes and homepage copy briefs."),
    ]))

    story.append(Spacer(1, 0.25 * inch))

    story.extend(callout(
        "How to read this document",
        "This document captures decisions, not options. Where alternatives "
        "exist, the rationale for the chosen path is in the body text. "
        "Three open decisions are listed in the final section; everything "
        "else is settled and ready to brief into design and copy."
    ))

    story.append(PageBreak())

    # ---------------- CONTENTS ---------------------------------------
    story.append(Paragraph("Contents", STYLES["TocTitle"]))

    toc_items = [
        ("01", "Executive summary"),
        ("02", "The strategic premise"),
        ("03", "Who we are versus what we sell"),
        ("04", "The atomic unit — Specialist + Deliverable"),
        ("05", "Commercial model — verticals are sold individually"),
        ("06", "The site redesign logic"),
        ("07", "Homepage strategy"),
        ("08", "Platform pages strategy"),
        ("09", "Solutions pages strategy"),
        ("10", "Workforce page (replacing Knowledge Workers)"),
        ("11", "Artifacts page strategy"),
        ("12", "Trust, security, pricing, story"),
        ("13", "What we no longer sell by"),
        ("14", "The five highest-leverage moves"),
        ("15", "Open decisions"),
    ]
    for num, title in toc_items:
        row = Table(
            [[Paragraph(f"<font color='#9B7B2E'>{num}</font>",
                        STYLES["TocItem"]),
              Paragraph(title, STYLES["TocItem"])]],
            colWidths=[0.6 * inch, FRAME_W - 0.6 * inch], hAlign="LEFT")
        row.setStyle(TableStyle([
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ("LINEBELOW", (0, 0), (-1, -1), 0.25, RULE_GREY),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(row)

    story.append(PageBreak())

    # ---------------- 01 EXECUTIVE SUMMARY ---------------------------
    story.extend(section_heading("01", "Executive summary"))

    story.append(Paragraph(
        "Cyrenza occupies a unique position in the enterprise AI category. "
        "Where Harvey owns legal, Hebbia owns finance, and Glean owns "
        "horizontal enterprise search, Cyrenza is the only platform "
        "delivering vertical depth across <b>multiple</b> industries, "
        "with audited deliverables, source-cited provenance, and "
        "compounding firm knowledge.",
        STYLES["Body"]))

    story.append(Paragraph(
        "The product is not a chatbot. It is not an artifact generator. "
        "It is a <b>workforce of named specialists</b>, each one paired "
        "with the deliverable they produce — every claim cited, every "
        "draft reviewed, every output your firm can defend.",
        STYLES["Body"]))

    story.append(Paragraph(
        "This document settles the framing, retires positioning that no "
        "longer fits the product, and prescribes the structure for "
        "cyrenza.com going forward.",
        STYLES["Body"]))

    story.append(Spacer(1, 6))
    story.append(Paragraph("The framing in one paragraph", STYLES["H3"]))
    story.append(Paragraph(
        "Cyrenza is sold as a workforce of industry-trained specialists "
        "paired with the deliverables they produce. Specialists and "
        "deliverables appear together on every page. Counts (of agents, "
        "of artifact types) are demoted from headline claims to implicit "
        "evidence. Breadth is shown through specificity, not arithmetic.",
        STYLES["Body"]))

    story.append(Spacer(1, 6))
    story.append(Paragraph("What this changes", STYLES["H3"]))
    story.extend(bullets([
        "The homepage hero stops cycling abstract verbs and starts "
        "cycling concrete specialist-and-deliverable pairs.",
        "The platform pages stop being skeletons and start describing "
        "what was actually built (Verification-Before-Denial, "
        "six-marker citation, ethical walls, region pinning, locales).",
        "The solutions pages keep their punchy heroes and add a "
        "named-pair grid for each vertical, framed as that vertical's "
        "bundle.",
        "The Knowledge Workers page is rebuilt as a Workforce catalog "
        "of pair-cards, default-filtered to the buyer's vertical and "
        "filterable by deliverable, and tools.",
        "The Artifacts page leads with three rendered examples with "
        "click-through provenance markers.",
        "The Encyclopedia page is renamed Firm Knowledge and tells "
        "the compounding-moat story.",
    ]))

    story.append(Spacer(1, 6))
    story.append(Paragraph("What's new in v1.1", STYLES["H3"]))
    story.append(Paragraph(
        "Section 5 (<i>Commercial model — verticals are sold "
        "individually</i>) is added to the document. It states "
        "explicitly the commercial fact that customers do not buy "
        "&ldquo;all of Cyrenza&rdquo; &mdash; they license one or "
        "more vertical bundles, and each bundle scopes which "
        "specialists, reviewers, tools, and frameworks the tenant "
        "receives. Sections 7, 9, 10, and 12 are updated to reflect "
        "this scoping.",
        STYLES["Body"]))

    story.append(PageBreak())

    # ---------------- 02 STRATEGIC PREMISE ---------------------------
    story.extend(section_heading("02", "The strategic premise"))

    story.append(Paragraph(
        "Multi-vertical depth is structurally hard to sell. Cyrenza has "
        "to thread a narrow needle: read as deeper than Harvey or Hebbia "
        "in any single vertical, while reading as broader than Glean "
        "across departments — without the message diluting in either "
        "direction.",
        STYLES["Body"]))

    story.append(Paragraph("The competitive map", STYLES["H3"]))
    story.append(heading_table(
        ["Company", "Position", "How they sell"],
        [
            ["Harvey",
             "Single-vertical (Legal)",
             "Aspirational craft elevation. Modules. AmLaw 100 logos."],
            ["Legora",
             "Single-vertical (Legal)",
             "ROI quantified per 100 lawyers. Collaborative aOS framing."],
            ["Hebbia",
             "Single-vertical (Finance)",
             "Institutional scale. $30T AUM, 1.5B pages, 200K prompts/day."],
            ["Glean",
             "Horizontal (every dept)",
             "Analyst-validated. Hours-saved metrics. Connector counts."],
            ["Cyrenza",
             "Vertical depth × 8 industries",
             "Specialist-and-deliverable pairs. Audited work product. "
             "Compounding firm knowledge."],
        ],
        col_widths=[FRAME_W * 0.20, FRAME_W * 0.30, FRAME_W * 0.50],
    ))

    story.append(Spacer(1, 12))

    story.append(Paragraph("Why none of their playbooks copy across", STYLES["H3"]))
    story.extend(bullets([
        "<b>Harvey's craftsmanship language</b> ('Practice Made Perfect') "
        "is legal-coded. It does not translate to underwriting, "
        "talent ops, or CRE.",
        "<b>Hebbia's institutional scale claim</b> reads finance-only. "
        "Adopting it would lock seven of our verticals out.",
        "<b>Glean's horizontal framing</b> ('Work AI for all') would "
        "erase the specialist edge that is Cyrenza's actual moat.",
        "<b>Legora's per-100-lawyer ROI math</b> is the right shape "
        "but the wrong unit. Our equivalent is per-deliverable, "
        "per-firm, per-vertical.",
    ]))

    story.append(Spacer(1, 8))

    story.extend(callout(
        "The principle",
        "We sell the <b>pair</b> — a named specialist and the named "
        "deliverable they produce. Not the agent fleet. Not the "
        "deliverable catalog. The joined unit. Breadth becomes "
        "implicit through specificity at the pair level."
    ))

    story.append(PageBreak())

    # ---------------- 03 WHO WE ARE vs WHAT WE SELL ------------------
    story.extend(section_heading("03", "Who we are versus what we sell"))

    story.append(Paragraph(
        "The website today reflects engineering reality through abstract "
        "counts. Going forward it should reflect the buyer-relevant view "
        "through paired specificity. The two columns below are both "
        "true. Only the right one belongs on the marketing surface.",
        STYLES["Body"]))

    story.append(Spacer(1, 4))
    story.append(heading_table(
        ["Engineering reality (back of house)",
         "Buyer-relevant claim (marketing surface)"],
        [
            ["~200 production specialist agents across 8 industries",
             "Industry-trained specialists who produce real work product"],
            ["35 specialist reviewers (1 generic + 8 vertical + "
             "26 archetype)",
             "Every draft is reviewed by a domain specialist before it "
             "reaches you"],
            ["260+ artifact template specs",
             "The deliverables your firm actually ships — credit memos, "
             "contract redlines, CMAs, broker submissions, IC packs"],
            ["Six citation marker types — PROV / WEB / FACT / CONSULT / "
             "FIRM / domain-native",
             "Every claim cited. Every source auditable. Click any "
             "number, see where it came from."],
            ["Verification-Before-Denial guardrail + firm-knowledge "
             "auto-ingest",
             "The longer you use Cyrenza, the more it knows your firm"],
            ["Ethical walls + RLS + region pinning + jurisdiction "
             "retention",
             "Compliance-grade infrastructure that survives a CISO "
             "review"],
            ["7 languages, multi-region routing",
             "Built for global firms"],
            ["70 Alembic migrations, 310 test files",
             "(Not surfaced. Engineering pride, not buyer signal.)"],
        ],
        col_widths=[FRAME_W * 0.45, FRAME_W * 0.55],
    ))

    story.append(Spacer(1, 12))

    story.append(Paragraph("The one-sentence test", STYLES["H3"]))
    story.append(Paragraph(
        "Before any claim ships on cyrenza.com, ask: <i>would a "
        "managing partner, CFO, or head of underwriting care?</i> If "
        "the answer is no, the claim belongs in engineering "
        "documentation, not on a sales page.",
        STYLES["Body"]))

    story.append(PageBreak())

    # ---------------- 04 ATOMIC UNIT --------------------------------
    story.extend(section_heading(
        "04", "The atomic unit — Specialist + Deliverable"))

    story.append(Paragraph(
        "Cyrenza's product unit is the <b>pair</b>: a named specialist "
        "and the named deliverable they produce. Neither half stands "
        "alone.",
        STYLES["Body"]))

    story.append(Paragraph(
        "Strip the specialist and Cyrenza is a doc generator (Lexion, "
        "Spellbook). Strip the deliverable and Cyrenza is a chatbot — "
        "the framing we have explicitly rejected. The pair is "
        "what makes Cyrenza Cyrenza.",
        STYLES["Body"]))

    story.append(Paragraph("Worked examples — the pair on every page",
                           STYLES["H3"]))

    story.append(heading_table(
        ["Specialist", "Deliverable", "What's in it"],
        [
            ["Credit Analyst",
             "Credit Memo",
             "DSCR, covenant pack, Capital IQ comp set, SEC-filed "
             "leverage history, IC-ready summary"],
            ["Contract Reviewer",
             "Clause-level Redline",
             "Playbook deviation flags, Shepardize-verified citations, "
             "9-dimension risk classification"],
            ["CMA Specialist",
             "Comparative Market Analysis",
             "Adjustment grid, sea-view premium, R/sqm comparables, "
             "list-to-sale ratio"],
            ["Underwriter",
             "Broker Submission",
             "Line-of-business fraud scoring, 7-step coverage analysis, "
             "4-tier triage, NCCI references"],
            ["LBO Modeler",
             "LBO Model",
             "Sources/uses, debt schedule, sensitivity tables, returns "
             "waterfall"],
            ["Strategy Consultant",
             "Issue Tree + Transformation Roadmap",
             "TAM/SAM/SOM triangulation, RACI plan, 100-day plan"],
            ["Quality of Earnings Analyst",
             "QofE Memo",
             "EBITDA bridge, working-capital normalisation, run-rate "
             "adjustments"],
        ],
        col_widths=[FRAME_W * 0.22, FRAME_W * 0.26, FRAME_W * 0.52],
    ))

    story.append(Spacer(1, 10))
    story.extend(callout(
        "The pair rule",
        "Whenever a specialist is named, the deliverable they produce "
        "is named in the same breath. Whenever a deliverable is named, "
        "the specialist who produces it is named. If a page says "
        "&ldquo;agent&rdquo; without a deliverable, or &ldquo;deliverable&rdquo; "
        "without an agent, that is the place to revise."
    ))

    story.append(PageBreak())

    # ---------------- 05 COMMERCIAL MODEL ----------------------------
    story.extend(section_heading(
        "05", "Commercial model — verticals are sold individually"))

    story.append(Paragraph(
        "Cyrenza is one platform packaged into eight vertical bundles. "
        "Customers do not buy &ldquo;all of Cyrenza.&rdquo; They license "
        "the verticals their firm operates in &mdash; one, two, or all "
        "eight. Every page on cyrenza.com must reflect this commercial "
        "fact. Pages that imply universal access without naming bundle "
        "scope create false expectations and damage close rates in "
        "procurement.",
        STYLES["Body"]))

    story.append(Paragraph("What a vertical bundle includes",
                           STYLES["H3"]))
    story.append(Paragraph(
        "When a customer licenses a single vertical (Finance, for "
        "example), their tenant is provisioned with everything in "
        "that bundle and nothing from the others. Specifically:",
        STYLES["Body"]))

    story.extend(bullets([
        "Every <b>specialist</b> in that vertical (e.g. ~30 specialists "
        "for Finance; ~28 for Legal; ~26 for Insurance &mdash; counts "
        "vary by vertical).",
        "Every <b>specialist reviewer</b> for that vertical (the "
        "vertical reviewer plus the archetype reviewers, e.g. for "
        "Finance: <i>reviewer_finance</i>, "
        "<i>reviewer_finance_credit</i>, <i>reviewer_finance_ma</i>, "
        "<i>reviewer_finance_ecm_dcm</i>, <i>reviewer_finance_research</i>).",
        "Every <b>domain-native data tool</b> relevant to that "
        "vertical (Capital IQ for Finance; Westlaw for Legal; "
        "CoStar for CRE).",
        "Every <b>connector</b> relevant to that vertical (QuickBooks "
        "for Finance; Clio for Legal; HubSpot + GA4 for Marketing; "
        "BambooHR for Business).",
        "Every <b>compliance framework</b> the agents are tuned to "
        "(GAAP / IFRS / SOX / FINRA for Finance; ABA Model Rules / "
        "BSA-AML / GDPR / CCPA / HIPAA / FCPA for Legal; etc.).",
        "Every <b>artifact template</b> belonging to that vertical "
        "(Credit Memo, DCF, QofE for Finance; Contract Redline, "
        "Discovery Plan, Case Memo for Legal; etc.).",
        "<b>Standard platform infrastructure</b> shared across all "
        "bundles: Vault, Sessions, Firm Knowledge, six-marker "
        "citation, model routing.",
    ]))

    story.append(Paragraph(
        "A customer who licenses Finance does not get Legal "
        "specialists, even though the Legal agents are built. They "
        "are not loaded into the tenant. The router does not see "
        "them. The catalog page does not show them.",
        STYLES["Body"]))

    story.append(Paragraph("Multi-vertical customers stack bundles",
                           STYLES["H3"]))
    story.append(Paragraph(
        "A Fortune 500 corporate function with both legal and finance "
        "teams licenses both bundles. Their tenant sees ~28 + ~30 "
        "specialists, plus their reviewers, tools, and frameworks. "
        "They still do not get Insurance, Marketing, or any other "
        "vertical unless those bundles are also licensed. Bundles "
        "are additive, not all-or-nothing &mdash; firms grow into the "
        "platform vertical by vertical.",
        STYLES["Body"]))

    story.append(Paragraph("Why this shapes every page",
                           STYLES["H3"]))
    story.append(heading_table(
        ["Page", "What changes under vertical packaging"],
        [
            ["Homepage",
             "The hero promises a workforce <b>for your industry</b>, "
             "not all 195 specialists to a single buyer. The pair "
             "rotation cycles through verticals as a way of saying "
             "&ldquo;Cyrenza becomes whichever of these you license.&rdquo;"],
            ["Industry picker",
             "Self-selection step. Buyer clicks their vertical and the "
             "downstream funnel narrows to that bundle. The picker is "
             "the most important component on the homepage."],
            ["Solutions pages",
             "Each one is a <b>&ldquo;what you get when you license "
             "this vertical&rdquo;</b> sales page. The pair grid is "
             "the inventory of that bundle."],
            ["Workforce / catalog",
             "Default view filters to the buyer's selected vertical. "
             "The all-verticals view is for browsing only, not the "
             "purchase context."],
            ["Pricing tiers",
             "Tiers are scoped by bundle count: single-vertical, "
             "multi-vertical, all-verticals. See Section 12 for the "
             "tier copy."],
            ["Artifacts page",
             "Each rendered example is captioned with its vertical "
             "bundle (&ldquo;Produced inside the Finance bundle&rdquo;)."],
            ["Trust / Security",
             "Region pinning, ethical walls, jurisdiction retention "
             "are bundle-scoped &mdash; Enterprise tier (all-verticals) "
             "unlocks them by default; lower tiers add them as needed."],
        ],
        col_widths=[FRAME_W * 0.20, FRAME_W * 0.80],
    ))

    story.append(Spacer(1, 10))
    story.extend(callout(
        "The packaging rule",
        "Every page must answer the buyer's implicit question: "
        "<i>&ldquo;If I license [my vertical], what do I get?&rdquo;</i> "
        "Pages that gesture at universal access without naming bundle "
        "scope mislead the buyer and break in procurement. The pair "
        "rule (Section 4) and the packaging rule are paired &mdash; "
        "every pair belongs to a bundle, every bundle is what a "
        "customer actually buys."
    ))

    story.append(PageBreak())

    # ---------------- 06 SITE REDESIGN LOGIC -------------------------
    story.extend(section_heading("06", "The site redesign logic"))

    story.append(Paragraph(
        "The current information architecture has three taxonomies: "
        "Platform (modules), Solutions (verticals), and Knowledge "
        "Workers (the agent catalog). The IA is correct. The narrative "
        "threading it is broken — each page is anchored on an abstract "
        "product surface rather than on the buyer's job to be done.",
        STYLES["Body"]))

    story.append(Paragraph(
        "The redesign keeps the IA. It changes the narrative on every "
        "page so a single principle threads through: every page leads "
        "with paired specialists and deliverables, not with abstractions.",
        STYLES["Body"]))

    story.append(Paragraph("The page-by-page rule", STYLES["H3"]))
    story.append(heading_table(
        ["Page family", "What it should sell"],
        [
            ["Homepage",
             "The platform thesis — eight industries, one workforce, "
             "real work product. Concrete pairs cycling in the hero."],
            ["Industry picker",
             "The breadth claim, shown through eight tiles, not stated "
             "as a count."],
            ["Solutions pages (×8)",
             "The pair grid for each vertical. Named specialists, "
             "named deliverables, named tools, named compliance "
             "frameworks."],
            ["Platform pages",
             "The capabilities that make the pairs auditable and "
             "compounding — Verification-Before-Denial, six-marker "
             "citation, firm-knowledge auto-ingest, ethical walls."],
            ["Workforce page",
             "Full pair catalog. Filter by industry, deliverable type, "
             "or tools used. The count is implicit in the scroll."],
            ["Trust",
             "Lead with what is unique (Verification-Before-Denial, "
             "six-source provenance, ethical walls, region pinning) "
             "before the table-stakes certifications."],
            ["Pricing",
             "Three tier columns (Starter / Business / Enterprise) "
             "with included features. No dollar amounts."],
            ["Story",
             "The mid-market expertise-gap thesis. Add founder name, "
             "founding date, geography."],
        ],
        col_widths=[FRAME_W * 0.28, FRAME_W * 0.72],
    ))

    story.append(PageBreak())

    # ---------------- 07 HOMEPAGE STRATEGY ---------------------------
    story.extend(section_heading("07", "Homepage strategy"))

    story.append(Paragraph(
        "The homepage sells the <b>platform thesis</b> to executive "
        "buyers — managing partners, CIOs, COOs, heads of innovation. "
        "It does not try to sell into a single vertical. That is the "
        "solutions pages' job.",
        STYLES["Body"]))

    story.append(Paragraph("Hero — replace verb cycling with pair cycling",
                           STYLES["H3"]))

    story.extend(callout(
        "Hero copy",
        "<b>Cyrenza is your Credit Analyst writing your credit memo.</b><br/>"
        "<font color='#6B6B6B'>"
        "&hellip; your Contract Reviewer redlining your NDA.<br/>"
        "&hellip; your CMA Specialist building your comparative market analysis.<br/>"
        "&hellip; your Underwriter scoring your submission by line of business.<br/>"
        "&hellip; your Strategy Consultant building your issue tree."
        "</font><br/><br/>"
        "<b>Eight industries. One workforce. Real work product.</b><br/>"
        "Talk to Sales  ·  Pick your industry &rarr;"
    ))

    story.append(Paragraph("Section flow — six sections, not nine",
                           STYLES["H3"]))
    story.extend(numbered([
        "<b>Hero.</b> Pair cycling, single concrete claim, two CTAs.",
        "<b>Industry picker.</b> Eight tiles linking to solutions pages. "
        "Breadth is implicit in the picker.",
        "<b>Three pillars.</b> Specialists, not chatbots. Deliverables, "
        "with sources. Your firm's knowledge, compounding.",
        "<b>Watch the work get done.</b> Ninety-second video of one "
        "specialist building one deliverable end-to-end with "
        "provenance click-through.",
        "<b>Trust strip.</b> Lead with the unique controls. Tablestakes "
        "certifications below.",
        "<b>CTA + footer.</b> Talk to Sales.",
    ]))

    story.append(Paragraph("What gets retired from the current homepage",
                           STYLES["H3"]))
    story.extend(bullets([
        "Verb-cycling animation as the headline claim.",
        "&ldquo;10 dedicated Knowledge Workers per industry&rdquo; — "
        "factually outdated and a count we no longer lead with.",
        "Two duplicate trust sections. Consolidate into one.",
        "Sentence-case-without-punctuation headings such as "
        "&ldquo;How It Works Three Steps&rdquo; and "
        "&ldquo;Industry Native Not Industry Labeled&rdquo;.",
        "The standalone &ldquo;AI built for your industry&rdquo; tail "
        "section. Redundant after the industry picker.",
    ]))

    story.append(PageBreak())

    # ---------------- 08 PLATFORM PAGES ------------------------------
    story.extend(section_heading("08", "Platform pages strategy"))

    story.append(Paragraph(
        "The platform pages are the heaviest under-sell on cyrenza.com "
        "today. Each page carries a single H1, a single subhead, and a "
        "&ldquo;Ready to start?&rdquo; footer. None of them describe what "
        "was actually built. The fix is to anchor each page on a "
        "buyer-relevant capability, name what makes it defensible, and "
        "show the pair it serves.",
        STYLES["Body"]))

    story.append(heading_table(
        ["Page", "New positioning"],
        [
            ["Sessions",
             "Every conversation produces work product, not transcripts. "
             "Streaming SSE pipeline with in-flight provenance markers, "
             "agent-to-agent consultation (CONSULT), multi-round tool "
             "loops, end-of-turn audit."],
            ["Vault",
             "Your firm's documents, retrieval-grade and ethically "
             "walled. Tenant isolation via RLS, signed URLs, hybrid "
             "(semantic + filename) search, region-pinned storage, "
             "jurisdiction-aware retention."],
            ["Artifacts",
             "260+ deliverables. Every claim cited. Every draft "
             "reviewed. Six-marker citation system, format advisor, "
             "integrity gate, locale-aware rendering in seven languages."],
            ["Firm Knowledge (renamed from Encyclopedia)",
             "The longer you use Cyrenza, the more it knows your firm. "
             "Auto-ingest of every artifact into tenant RAG with "
             "weighted boost, Verification-Before-Denial guardrail, "
             "FIRM citation marker, document graph + POV synthesis."],
            ["Sources",
             "Capital IQ. Westlaw. CoStar. SEC EDGAR. Your connectors. "
             "One pane. Sync-time connectors organised by industry "
             "plus read-time domain-native tools and the MCP Bridge."],
            ["Models",
             "Anthropic, OpenAI, Google. The right model for every "
             "task. Tiered routing with automatic fallback, prompt "
             "caching, per-tenant provider override for region or "
             "sovereignty."],
        ],
        col_widths=[FRAME_W * 0.30, FRAME_W * 0.70],
    ))

    story.append(Spacer(1, 10))
    story.append(Paragraph("Cleanups", STYLES["H3"]))
    story.extend(bullets([
        "<b>Sources and Integrations are merged or differentiated.</b> "
        "Today they overlap and confuse. Either present one combined "
        "&ldquo;Connect&rdquo; surface, or split clearly into "
        "&ldquo;Sources&rdquo; (Data In) and &ldquo;Adapters&rdquo; "
        "(Data Out).",
        "<b>The repeated &ldquo;Decomposing revenue variance by "
        "driver / Working now&hellip;&rdquo; placeholder</b> appears "
        "on six platform pages and reads as a CMS bug. Either rotate "
        "per-page examples or remove.",
        "<b>Encyclopedia</b> is renamed <b>Firm Knowledge</b>. The "
        "current name is passive. The capability is active.",
    ]))

    story.append(PageBreak())

    # ---------------- 09 SOLUTIONS PAGES -----------------------------
    story.extend(section_heading("09", "Solutions pages strategy"))

    story.append(Paragraph(
        "The solutions pages are the strongest assets on cyrenza.com. "
        "Every vertical hero passes the &ldquo;could a competitor say "
        "this&rdquo; test. Keep them. The fix is structural depth, not "
        "rewriting the hero.",
        STYLES["Body"]))

    story.append(Paragraph(
        "Each solutions page is implicitly a <b>&ldquo;what you get "
        "when you license this vertical&rdquo;</b> sales page. The "
        "pair grid is the inventory of that bundle. The tools, "
        "connectors, frameworks, and reviewers listed are what the "
        "customer's tenant is provisioned with on day one. This is "
        "the page a buyer reads and asks for a quote against.",
        STYLES["Body"]))

    story.append(Paragraph("Hero copy to keep", STYLES["H3"]))

    story.append(heading_table(
        ["Vertical", "Hero — keep verbatim"],
        [
            ["Legal", "AI that reviews clauses, not just documents"],
            ["Finance", "AI that builds DCFs, not summaries"],
            ["Insurance",
             "AI that scores fraud by line of business, not by keyword"],
            ["Commercial Real Estate",
             "AI that underwrites the waterfall, not just the NOI"],
            ["Residential Real Estate",
             "AI that builds the CMA, not just the comp list"],
            ["Consulting",
             "AI that builds the issue tree, not just the slide deck"],
            ["Marketing",
             "AI that models your media mix, not just your content "
             "calendar"],
            ["Business Operations",
             "AI that maps your value stream, not just your tasks"],
        ],
        col_widths=[FRAME_W * 0.32, FRAME_W * 0.68],
    ))

    story.append(Spacer(1, 12))

    story.append(Paragraph("Three changes to extend the pair frame inside "
                           "every solutions page",
                           STYLES["H3"]))
    story.extend(numbered([
        "<b>Replace the &ldquo;10 Knowledge Workers&rdquo; line</b> with a "
        "named-pair grid for that vertical. Five to seven specialists "
        "with their deliverables, plus a link to the full Workforce "
        "catalog for the rest.",
        "<b>Add a &ldquo;What you can audit&rdquo; section</b> showing "
        "the citation marker types relevant to that vertical. Finance "
        "shows PROV / CAPIQ / WEB / FACT / FIRM. Legal shows PROV / "
        "WESTLAW / WEB / FIRM.",
        "<b>Add a &ldquo;Tools your specialists use&rdquo; section</b> "
        "naming the domain-native tools (Capital IQ, Westlaw, CoStar) "
        "and connectors (QuickBooks, Clio) for that vertical, plus the "
        "compliance frameworks the agents are tuned to (NCCI, USPAP, "
        "Shepardize/KeyCite, BSA/AML, etc.)",
    ]))

    story.append(Paragraph("IA fix — real-estate URL parallelism",
                           STYLES["H3"]))
    story.append(Paragraph(
        "<b>/solutions/real-estate</b> is residential-only today, while "
        "<b>/solutions/commercial-real-estate</b> covers CRE. Buyers "
        "searching for &ldquo;AI for real estate&rdquo; land on the "
        "residential page and miss CRE. Either rename to "
        "<b>/solutions/residential-real-estate</b> for parallelism, or "
        "fold both into <b>/solutions/real-estate</b> with two clearly "
        "labelled tabs.",
        STYLES["Body"]))

    story.append(PageBreak())

    # ---------------- 10 WORKFORCE PAGE ------------------------------
    story.extend(section_heading(
        "10", "Workforce page (replacing Knowledge Workers)"))

    story.append(Paragraph(
        "The current Knowledge Workers page is a flat list of agent "
        "names organised by vertical. It is a reference page, not a "
        "selling page. The rebuild turns it into the catalog of pairs.",
        STYLES["Body"]))

    story.append(Paragraph("Page rules", STYLES["H3"]))
    story.extend(bullets([
        "<b>Rename to Workforce</b> (or simply &ldquo;Specialists&rdquo;). "
        "Drop &ldquo;Knowledge Worker&rdquo; — see Section 14.",
        "<b>Format every entry as a pair card</b>: specialist name, "
        "deliverable, tools, reviewer, one-sentence sample of "
        "what's in the output.",
        "<b>Add filters</b>: by industry, by deliverable type, "
        "by tools used. Buyers do not shop by vertical alone — they "
        "shop by their next deliverable.",
        "<b>Do not state a total count.</b> The count is implicit in "
        "the catalog scale. A buyer who counts cards sees the "
        "depth. A buyer who does not, sees it visually.",
    ]))

    story.append(Paragraph("Sample card layout", STYLES["H3"]))
    story.extend(callout(
        "Card example",
        "<b>Credit Analyst</b><br/>"
        "<font color='#6B6B6B'>Industry: Finance  ·  Reviewed by: "
        "Finance Credit Reviewer</font><br/><br/>"
        "<b>Deliverable: Credit Memo</b><br/>"
        "<i>DSCR, covenant pack, Capital IQ comp set, SEC-filed "
        "leverage history, IC-ready summary.</i><br/><br/>"
        "<font color='#6B6B6B'>Tools: Capital IQ  ·  SEC EDGAR  ·  "
        "Vault  ·  Web Search  ·  Calculator</font>"
    ))

    story.append(PageBreak())

    # ---------------- 11 ARTIFACTS PAGE ------------------------------
    story.extend(section_heading("11", "Artifacts page strategy"))

    story.append(Paragraph(
        "The Artifacts page is currently sold as &ldquo;storage for "
        "AI-generated outputs.&rdquo; That undersells the most defensible "
        "feature on the platform. The rebuild leads with three "
        "rendered examples and the audit trail behind them.",
        STYLES["Body"]))

    story.append(Paragraph("Page rules", STYLES["H3"]))
    story.extend(bullets([
        "<b>Above the fold:</b> three rendered examples — a credit "
        "memo, a contract redline, a CMA — shown as actual document "
        "screenshots with provenance markers visibly highlighted.",
        "<b>Each example carries a caption:</b> &ldquo;Produced by "
        "[Specialist]. Reviewed by [Reviewer]. N citations across "
        "M source types.&rdquo; The pair appears in every caption.",
        "<b>Click-through demo:</b> hovering or clicking a citation "
        "marker opens the source — vault chunk, web page, "
        "structured fact, firm-prior artifact, agent consultation, "
        "or domain-native data point.",
        "<b>Six citation marker types are listed</b>, each with a "
        "one-line explanation: PROV (vault) · WEB (web) · FACT "
        "(structured) · CONSULT (agent-to-agent) · FIRM "
        "(firm-prior) · domain-native (Capital IQ, Westlaw, CoStar).",
        "<b>Locale rendering is named</b> — seven languages, "
        "locale-aware decimal and currency formatting.",
    ]))

    story.append(Paragraph("What the page replaces", STYLES["H3"]))
    story.append(Paragraph(
        "The current page sells &ldquo;versioning, search, export.&rdquo; "
        "Those are infrastructure features and they belong in a footer "
        "feature list, not in the hero. The hero is the audit trail.",
        STYLES["Body"]))

    story.append(PageBreak())

    # ---------------- 12 TRUST / SECURITY / PRICING / STORY ----------
    story.extend(section_heading(
        "12", "Trust, security, pricing, story"))

    story.append(Paragraph("Trust / Security", STYLES["H2"]))
    story.append(Paragraph(
        "Lead with what is uniquely Cyrenza. The table-stakes "
        "certifications belong below the fold.",
        STYLES["Body"]))

    story.append(Paragraph("Lead with", STYLES["H3"]))
    story.extend(bullets([
        "Verification-Before-Denial guardrail and the "
        "<b>firm_knowledge_check</b> tool",
        "Six-source citation provenance with audit-grade marker "
        "registry",
        "Ethical walls (Chinese walls) with deny-by-default exclusion "
        "sets",
        "Region pinning and jurisdiction-aware retention "
        "(GDPR, CCPA, HIPAA, PIPEDA, POPIA, LGPD, PDPA)",
        "Tenant-scoped row-level security on every data table",
        "Envelope-encrypted credentials with KMS-backed key rotation",
    ]))

    story.append(Paragraph("Then table-stakes", STYLES["H3"]))
    story.extend(bullets([
        "AES-256 at rest, TLS 1.3 in transit, 90-day key rotation",
        "OIDC/OAuth 2.0 SSO, SCIM 2.0, MFA, RBAC + ABAC",
        "Annual third-party penetration testing",
        "RTO 15 minutes, RPO 5 minutes",
        "<b>Decision needed:</b> SOC 2 Type II / ISO 27001 / FedRAMP "
        "status. Surface what we have today and the timeline for "
        "what we are pursuing.",
    ]))

    story.append(Spacer(1, 6))
    story.append(Paragraph("Pricing", STYLES["H2"]))
    story.append(Paragraph(
        "The current /pricing page has no content beyond &ldquo;Talk to "
        "Sales.&rdquo; The SLA document already names three tiers — "
        "<b>Starter, Business, Enterprise</b> — at 99.5%, 99.9%, "
        "and 99.95% uptime respectively. Surface them.",
        STYLES["Body"]))

    story.append(Paragraph("Show three columns with included features",
                           STYLES["H3"]))
    story.append(Paragraph(
        "Tiers are scoped by <b>bundle count</b>. Cyrenza is sold by "
        "vertical bundle (see Section 5); the tier names describe how "
        "many bundles a customer licenses.",
        STYLES["Body"]))
    story.append(heading_table(
        ["Tier", "Includes"],
        [
            ["Starter",
             "<b>One vertical bundle</b> of the customer's choice. The "
             "vertical's full specialist roster (~14&ndash;30 specialists "
             "depending on vertical), specialist reviewers, "
             "domain-native tools, connectors, and frameworks. "
             "99.5% uptime. Standard support."],
            ["Business",
             "<b>Two or three vertical bundles</b>, customer's choice. "
             "Stacked specialist rosters across the selected verticals. "
             "All bundle-scoped tools and connectors. 99.9% uptime. "
             "Priority support. Firm-knowledge auto-ingest. "
             "Multi-vertical reviewer routing."],
            ["Enterprise",
             "<b>All eight vertical bundles</b>. Dedicated tenant. "
             "Ethical walls. Region pinning. Jurisdiction retention. "
             "Custom reviewer overrides. Custom prompt overrides. "
             "99.95% uptime. Named CSM. SAML/SSO + SCIM."],
        ],
        col_widths=[FRAME_W * 0.20, FRAME_W * 0.80],
    ))

    story.append(Spacer(1, 4))
    story.append(Paragraph(
        "<b>No dollar amounts on the page.</b> Match the category "
        "convention — Harvey, Hebbia, Legora, Glean all hide pricing.",
        STYLES["Body"]))

    story.append(Spacer(1, 6))
    story.append(Paragraph("Story", STYLES["H2"]))
    story.append(Paragraph(
        "<b>/company/story</b> has the right narrative bones — "
        "Observation &rarr; Hypothesis &rarr; Approach &rarr; "
        "Where We Are Now. Three additions:",
        STYLES["Body"]))
    story.extend(bullets([
        "Founder name and founding date",
        "Geography (cities the company operates from)",
        "<b>/company/about</b> overlaps with /company/story and adds "
        "nothing. Either kill it or repurpose as a leadership and "
        "team page.",
    ]))

    story.append(PageBreak())

    # ---------------- 13 WHAT WE NO LONGER SELL BY -------------------
    story.extend(section_heading("13", "What we no longer sell by"))

    story.append(Paragraph(
        "Three claims to retire from cyrenza.com. They all carry a "
        "maintenance cost or signal cost we are no longer willing to "
        "pay.",
        STYLES["Body"]))

    story.append(Spacer(1, 4))
    story.append(Paragraph(
        "1. Agent counts as a headline claim", STYLES["H3"]))
    story.append(Paragraph(
        "&ldquo;80 agents&rdquo; is wrong. The real number is closer "
        "to two hundred and growing. Counts decay with every YAML "
        "commit, invite competitor escalation, and tell the buyer "
        "what we built rather than what they get. Counts move to the "
        "Workforce catalog where they are implicit in the scroll.",
        STYLES["Body"]))

    story.append(Paragraph(
        "2. Deliverable counts as a headline claim", STYLES["H3"]))
    story.append(Paragraph(
        "&ldquo;260+ artifact types&rdquo; is true but unfocused. We "
        "lead with named deliverables, paired with their specialists. "
        "The total count is supporting evidence on the Artifacts page, "
        "not a hero claim.",
        STYLES["Body"]))

    story.append(Paragraph(
        "3. &ldquo;Not adapted, engineered&rdquo;", STYLES["H3"]))
    story.append(Paragraph(
        "This phrase appears in the footer of every page on cyrenza.com "
        "today. It is unsupported by detail and reads as defensive "
        "marketing. Replace with a concrete claim — &ldquo;trained on "
        "each industry's terminology, workflows, and compliance "
        "frameworks&rdquo; — or remove.",
        STYLES["Body"]))

    story.append(Spacer(1, 8))

    story.extend(callout(
        "What replaces these",
        "Pairs. Always pairs. Specialists named with their deliverables. "
        "Breadth shown through the rotation in the hero, the eight-tile "
        "industry picker, and the catalog scroll on the Workforce page. "
        "Numbers buyers care about — 99.95% Enterprise SLA, RPO 5 "
        "minutes, seven languages, six citation source types — surface "
        "where they earn their position."
    ))

    story.append(PageBreak())

    # ---------------- 14 FIVE HIGHEST-LEVERAGE MOVES -----------------
    story.extend(section_heading(
        "14", "The five highest-leverage moves"))

    story.append(Paragraph(
        "If only five things ship from this document, these are them. "
        "In priority order.",
        STYLES["Body"]))

    moves = [
        ("Rewrite the homepage hero around specialist-deliverable pairs.",
         "Drop verb cycling as the headline. Replace with concrete pair "
         "rotation. The pair is the unit; the rotation makes breadth "
         "implicit. Single highest-impact change on the site."),
        ("Rebuild the platform pages.",
         "Each page describes a real capability — Verification-Before-"
         "Denial, six-marker citation, firm-knowledge auto-ingest, "
         "ethical walls, region pinning. Today they are skeletons. "
         "After this they become the proof layer for the homepage "
         "claims."),
        ("Ship a 90-second demo video.",
         "One specialist, one deliverable, end-to-end, with provenance "
         "click-through. Lives on the homepage, every solutions page, "
         "and the Artifacts page. Without it, every other change is "
         "half-effective."),
        ("Surface pricing tiers on /pricing.",
         "Three columns: Starter, Business, Enterprise. Included "
         "features per column. No dollar amounts. Empty pricing pages "
         "signal &ldquo;we have not decided yet&rdquo; — that signal "
         "kills mid-funnel deals."),
        ("Update every count on every page in one pass.",
         "Either restate to current reality (with a content owner who "
         "ships an update on every release) or remove. The legacy "
         "&ldquo;80 across 8&rdquo; claim under-sells us by a multiple "
         "wherever it appears."),
    ]

    for i, (title, body) in enumerate(moves, 1):
        story.append(KeepTogether([
            Paragraph(f"{i:02d}  &nbsp;&nbsp;{title}", STYLES["H3"]),
            Paragraph(body, STYLES["Body"]),
        ]))

    story.append(PageBreak())

    # ---------------- 15 OPEN DECISIONS ------------------------------
    story.extend(section_heading("15", "Open decisions"))

    story.append(Paragraph(
        "Three decisions are still open. Each blocks specific copy. "
        "Owner and target date are placeholders to be assigned in the "
        "first leadership review of this document.",
        STYLES["Body"]))

    story.append(heading_table(
        ["#", "Decision", "Why it matters"],
        [
            ["01",
             "Is &ldquo;Knowledge Worker&rdquo; the right umbrella "
             "term, or do we switch to &ldquo;Specialist&rdquo; / use "
             "the actual job title (Credit Analyst, Underwriter)?",
             "Determines page titles, navigation labels, and every "
             "instance of agent-noun copy. Job-title framing reads "
             "harder &mdash; <i>your Credit Analyst</i> beats <i>your "
             "Credit Analysis Knowledge Worker</i>."],
            ["02",
             "Which five to eight marquee pairs lead the homepage "
             "rotation?",
             "Need one per vertical, biased toward pairs that have a "
             "working video or live demo. The five chosen become the "
             "first impression every prospect has of Cyrenza."],
            ["03",
             "Which single pair gets the 90-second demo video?",
             "Whichever pair has the most defensible end-to-end run "
             "today. The CMA pair is the codebase test and works "
             "end-to-end; the Credit Memo pair is the highest-ACV "
             "buyer signal. Pick one and instrument."],
            ["04",
             "SOC 2 Type II / ISO 27001 / FedRAMP — what we have, "
             "what we are pursuing, and on what timeline.",
             "Determines whether the Trust page leads with "
             "certifications or with unique controls. Either is "
             "defensible &mdash; the choice has to match reality."],
            ["05",
             "First vertical to lead with in outbound and conferences.",
             "Eight verticals at once is untenable in market. Picking "
             "the lead vertical determines logo strategy, conference "
             "calendar, and which solutions page gets the most "
             "investment first."],
        ],
        col_widths=[FRAME_W * 0.07, FRAME_W * 0.45, FRAME_W * 0.48],
    ))

    story.append(Spacer(1, 14))
    story.append(hr(thickness=0.6, color=ACCENT, before=0, after=12))
    story.append(Paragraph("End of document", STYLES["Footer"]))

    # Build it
    doc.build(story)


if __name__ == "__main__":
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else \
        "/Users/tumelorampai/Cyrenza-Backend-v4/" \
        "How_We_Sell_Cyrenza_Internal_Strategy_v1.1.pdf"
    build(out)
    print(f"wrote: {out}")
