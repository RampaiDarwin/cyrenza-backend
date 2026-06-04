"""
Cyrenza.com Frontend Implementation Brief — page-by-page directives
for the frontend team. Pairs with the strategy PDF.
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
BODY_FONT = "Helvetica"
BODY_BOLD = "Helvetica-Bold"
BODY_ITALIC = "Helvetica-Oblique"
DISPLAY_FONT = "Helvetica-Bold"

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
ACCENT    = HexColor("#9B7B2E")
PALE_BG   = HexColor("#F5F2EC")
PANEL_BG  = HexColor("#FAFAF7")
KEEP_BG   = HexColor("#EAF3EE")  # green-tinted for KEEP
CHANGE_BG = HexColor("#FCEFE4")  # warm-tinted for CHANGE
ADD_BG    = HexColor("#E8F0FB")  # blue-tinted for ADD
REMOVE_BG = HexColor("#F8E5E5")  # red-tinted for REMOVE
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
        fontName=DISPLAY_FONT, fontSize=32, leading=38,
        textColor=NAVY, alignment=TA_LEFT, spaceAfter=10,
    )
    s["CoverSubtitle"] = ParagraphStyle(
        "CoverSubtitle", parent=base["Normal"],
        fontName=BODY_FONT, fontSize=13, leading=18,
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
    s["TocSection"] = ParagraphStyle(
        "TocSection", parent=base["Normal"],
        fontName=BODY_BOLD, fontSize=10, leading=14,
        textColor=ACCENT, alignment=TA_LEFT,
        spaceBefore=10, spaceAfter=4,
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
    s["PageH1"] = ParagraphStyle(
        "PageH1", parent=base["Heading2"],
        fontName=DISPLAY_FONT, fontSize=15, leading=20,
        textColor=NAVY, alignment=TA_LEFT,
        spaceBefore=2, spaceAfter=2,
    )
    s["PageURL"] = ParagraphStyle(
        "PageURL", parent=base["Normal"],
        fontName=BODY_FONT, fontSize=9, leading=11,
        textColor=MID_GREY, alignment=TA_LEFT,
        spaceAfter=4,
    )
    s["StatusPill"] = ParagraphStyle(
        "StatusPill", parent=base["Normal"],
        fontName=BODY_BOLD, fontSize=8.5, leading=10,
        textColor=ACCENT, alignment=TA_LEFT,
        spaceAfter=8,
    )
    s["H3"] = ParagraphStyle(
        "H3", parent=base["Heading3"],
        fontName=BODY_BOLD, fontSize=10.5, leading=14,
        textColor=INK, alignment=TA_LEFT,
        spaceBefore=10, spaceAfter=3,
    )
    s["H3Section"] = ParagraphStyle(
        "H3Section", parent=base["Heading3"],
        fontName=BODY_BOLD, fontSize=10, leading=12,
        textColor=NAVY, alignment=TA_LEFT,
        spaceBefore=8, spaceAfter=4,
    )
    s["Body"] = ParagraphStyle(
        "Body", parent=base["BodyText"],
        fontName=BODY_FONT, fontSize=10.5, leading=15,
        textColor=INK, alignment=TA_JUSTIFY,
        spaceBefore=0, spaceAfter=6,
    )
    s["BodyTight"] = ParagraphStyle(
        "BodyTight", parent=base["BodyText"],
        fontName=BODY_FONT, fontSize=10, leading=14,
        textColor=INK, alignment=TA_LEFT,
        spaceBefore=0, spaceAfter=4,
    )
    s["Bullet"] = ParagraphStyle(
        "Bullet", parent=base["BodyText"],
        fontName=BODY_FONT, fontSize=10, leading=14,
        textColor=INK, alignment=TA_LEFT,
        leftIndent=14, bulletIndent=2, spaceAfter=2,
    )
    s["Numbered"] = ParagraphStyle(
        "Numbered", parent=base["BodyText"],
        fontName=BODY_FONT, fontSize=10, leading=14,
        textColor=INK, alignment=TA_LEFT,
        leftIndent=18, bulletIndent=2, spaceAfter=2,
    )
    s["CalloutLabel"] = ParagraphStyle(
        "CalloutLabel", parent=base["Normal"],
        fontName=BODY_BOLD, fontSize=8.5, leading=10,
        textColor=ACCENT, alignment=TA_LEFT, spaceAfter=2,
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
    s["TableCell"] = ParagraphStyle(
        "TableCell", parent=base["BodyText"],
        fontName=BODY_FONT, fontSize=9.5, leading=13,
        textColor=INK, alignment=TA_LEFT,
    )
    s["TableCellSmall"] = ParagraphStyle(
        "TableCellSmall", parent=base["BodyText"],
        fontName=BODY_FONT, fontSize=9, leading=12,
        textColor=INK, alignment=TA_LEFT,
    )
    s["TableHead"] = ParagraphStyle(
        "TableHead", parent=base["BodyText"],
        fontName=BODY_BOLD, fontSize=9.5, leading=13,
        textColor=white, alignment=TA_LEFT,
    )
    s["BlockHeader"] = ParagraphStyle(
        "BlockHeader", parent=base["Normal"],
        fontName=BODY_BOLD, fontSize=9, leading=11,
        textColor=NAVY, alignment=TA_LEFT, spaceAfter=2,
    )
    s["BlockBody"] = ParagraphStyle(
        "BlockBody", parent=base["Normal"],
        fontName=BODY_FONT, fontSize=9.5, leading=13,
        textColor=INK, alignment=TA_LEFT,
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
    canvas_.setFillColor(NAVY)
    canvas_.rect(0, 0, 0.35 * inch, PAGE_H, stroke=0, fill=1)
    canvas_.setFillColor(ACCENT)
    canvas_.rect(0.35 * inch, 0, 0.06 * inch, PAGE_H, stroke=0, fill=1)
    canvas_.restoreState()


def content_page(canvas_, doc):
    canvas_.saveState()
    canvas_.setFont(BODY_FONT, 8.5)
    canvas_.setFillColor(MID_GREY)
    canvas_.drawString(M_LEFT, PAGE_H - 0.55 * inch,
                       "Cyrenza.com Frontend Implementation Brief")
    canvas_.setFont(BODY_BOLD, 8.5)
    canvas_.setFillColor(ACCENT)
    canvas_.drawRightString(PAGE_W - M_RIGHT, PAGE_H - 0.55 * inch,
                            "INTERNAL  ·  FOR FRONTEND TEAM")
    canvas_.setStrokeColor(RULE_GREY)
    canvas_.setLineWidth(0.4)
    canvas_.line(M_LEFT, PAGE_H - 0.65 * inch,
                 PAGE_W - M_RIGHT, PAGE_H - 0.65 * inch)

    canvas_.setFont(BODY_FONT, 8)
    canvas_.setFillColor(MID_GREY)
    canvas_.drawString(M_LEFT, 0.55 * inch,
                       "v1.1  ·  May 2026  ·  Pairs with: How We Sell Cyrenza v1.1 (strategy)")
    canvas_.drawRightString(PAGE_W - M_RIGHT, 0.55 * inch,
                            f"{doc.page}")
    canvas_.restoreState()


# --- Helpers -----------------------------------------------------------
def hr(width_pts=None, color=RULE_GREY, thickness=0.4, before=4, after=8):
    return HRFlowable(width=width_pts or "100%", thickness=thickness,
                      color=color, spaceBefore=before, spaceAfter=after,
                      lineCap="round")


def numbered(items, style_key="Numbered"):
    return [Paragraph(f"{i}. {x}", STYLES[style_key])
            for i, x in enumerate(items, 1)]


def bullets(items, style_key="Bullet"):
    return [Paragraph(f"•&nbsp;&nbsp;{x}", STYLES[style_key])
            for x in items]


def callout(label, text):
    return [
        Paragraph(label.upper(), STYLES["CalloutLabel"]),
        Paragraph(text, STYLES["Callout"]),
    ]


def section_heading(eyebrow, h1):
    return [
        Paragraph(eyebrow.upper(), STYLES["Eyebrow"]),
        Paragraph(h1, STYLES["H1"]),
        hr(thickness=0.6, color=ACCENT, before=0, after=12),
    ]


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
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


# Coloured block for KEEP / CHANGE / ADD / REMOVE / ACCEPTANCE
BLOCK_COLOURS = {
    "KEEP":       KEEP_BG,
    "CHANGE":     CHANGE_BG,
    "ADD":        ADD_BG,
    "REMOVE":     REMOVE_BG,
    "ACCEPTANCE": PANEL_BG,
    "ASSETS":     PANEL_BG,
    "OPEN":       PALE_BG,
    "COMPONENTS": PANEL_BG,
}


def block(label, items, bg=None):
    """A label-coloured directive block.
    items: list of strings, each a bullet item.
    """
    bg = bg or BLOCK_COLOURS.get(label, PANEL_BG)
    inner = [Paragraph(label.upper(), STYLES["BlockHeader"])]
    for it in items:
        inner.append(Paragraph(f"•&nbsp;&nbsp;{it}", STYLES["BlockBody"]))
    cell = Table([[c] for c in inner],
                 colWidths=[FRAME_W],
                 hAlign="LEFT")
    cell.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (0, 0), 8),
        ("TOPPADDING", (0, 1), (-1, -1), 1),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -2), 1),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    return cell


def page_brief(slug, url, status, hero_current, hero_new,
               keep, change, add, remove, components,
               assets, acceptance, open_items=None):
    """Build a single page brief block."""
    elems = []
    elems.append(Paragraph(slug, STYLES["PageH1"]))
    elems.append(Paragraph(url, STYLES["PageURL"]))
    elems.append(Paragraph(f"STATUS · {status}", STYLES["StatusPill"]))

    if hero_current or hero_new:
        elems.append(Paragraph("Hero — current → new", STYLES["H3Section"]))
        if hero_current:
            elems.append(Paragraph(
                f"<font color='#9B7B2E'>Current —</font> {hero_current}",
                STYLES["BodyTight"]))
        if hero_new:
            elems.append(Paragraph(
                f"<font color='#9B7B2E'>New —</font> {hero_new}",
                STYLES["BodyTight"]))

    if keep:
        elems.append(Spacer(1, 4))
        elems.append(block("KEEP", keep))
    if change:
        elems.append(Spacer(1, 4))
        elems.append(block("CHANGE", change))
    if add:
        elems.append(Spacer(1, 4))
        elems.append(block("ADD", add))
    if remove:
        elems.append(Spacer(1, 4))
        elems.append(block("REMOVE", remove))
    if components:
        elems.append(Spacer(1, 4))
        elems.append(block("COMPONENTS", components))
    if assets:
        elems.append(Spacer(1, 4))
        elems.append(block("ASSETS NEEDED", assets))
    if acceptance:
        elems.append(Spacer(1, 4))
        elems.append(block("ACCEPTANCE", acceptance))
    if open_items:
        elems.append(Spacer(1, 4))
        elems.append(block("OPEN", open_items))

    elems.append(hr(thickness=0.4, color=RULE_GREY, before=12, after=12))
    return elems


# --- Build document ----------------------------------------------------
def build(output_path):
    doc = BaseDocTemplate(
        output_path, pagesize=LETTER,
        leftMargin=M_LEFT, rightMargin=M_RIGHT,
        topMargin=M_TOP, bottomMargin=M_BOT,
        title="Cyrenza.com Frontend Implementation Brief",
        author="Cyrenza",
        subject="Per-page implementation directives for the frontend team",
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
    story.append(Paragraph("INTERNAL  ·  FOR FRONTEND TEAM",
                           STYLES["CoverEyebrow"]))
    story.append(Paragraph("Cyrenza.com",
                           STYLES["CoverTitle"]))
    story.append(Paragraph("Frontend Implementation Brief",
                           STYLES["CoverTitle"]))
    story.append(Spacer(1, 14))
    story.append(Paragraph(
        "Page-by-page directives for what to keep, change, add, and remove.",
        STYLES["CoverSubtitle"]))
    story.append(Paragraph(
        "Pairs with: <b>How We Sell Cyrenza</b> — Internal Strategy v1.0",
        STYLES["CoverSubtitle"]))
    story.append(Spacer(1, 2.0 * inch))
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

    # ---------------- HOW TO USE -------------------------------------
    story.extend(section_heading("Document", "How to use this brief"))

    story.append(Paragraph(
        "This document is the per-page implementation plan for "
        "cyrenza.com. It is the <b>what to ship</b>. The <b>why</b> "
        "lives in the strategy document <i>How We Sell Cyrenza — "
        "Internal Strategy v1.0</i>, which should be read first.",
        STYLES["Body"]))

    story.append(Paragraph("Reading the page briefs", STYLES["H3"]))
    story.append(Paragraph(
        "Every page brief in this document follows the same structure:",
        STYLES["Body"]))

    story.extend(bullets([
        "<b>STATUS</b> — Major rebuild · Moderate update · Light copy "
        "fixes · Cleanup only · No copy changes.",
        "<b>HERO — current &rarr; new</b> — the current hero (verbatim "
        "from the live site) and the directive for what should replace it.",
        "<b>KEEP</b> (green) — what stays untouched. Do not edit.",
        "<b>CHANGE</b> (warm) — what is rewritten or restructured.",
        "<b>ADD</b> (blue) — what is new on the page.",
        "<b>REMOVE</b> (red) — what is deleted from the page.",
        "<b>COMPONENTS</b> — new or modified components needed.",
        "<b>ASSETS NEEDED</b> — copy, video, imagery, icons, "
        "illustrations, etc. — the dependency list.",
        "<b>ACCEPTANCE</b> — what &lsquo;done&rsquo; looks like before "
        "shipping.",
        "<b>OPEN</b> — items blocked on a product or marketing decision. "
        "Do not invent answers; flag and wait.",
    ]))

    story.append(Paragraph("Quality bar", STYLES["H3"]))
    story.extend(bullets([
        "Every count in the live site that says &ldquo;80&rdquo; / "
        "&ldquo;10 per industry&rdquo; / &ldquo;Knowledge Workers&rdquo; "
        "is a known issue. See <b>Cross-cutting rules</b> on the next "
        "page for the global fix.",
        "Where copy is provided in quotes, ship it verbatim.",
        "Where copy is described but not provided, request it from the "
        "brief author before shipping placeholder.",
        "If a directive contradicts the strategy PDF, the strategy PDF "
        "wins — flag the conflict.",
        "Never ship a page that omits the strategy PDF's <b>pair rule</b>: "
        "every specialist must appear with its deliverable.",
    ]))

    story.append(PageBreak())

    # ---------------- CROSS-CUTTING RULES ----------------------------
    story.extend(section_heading("Global", "Cross-cutting rules — apply to every page"))

    story.append(Paragraph(
        "These are universal. Apply them on every page in this brief, "
        "even when not repeated in the page-level directives below.",
        STYLES["Body"]))

    story.append(Paragraph("01. Retire agent-count headlines",
                           STYLES["H3Section"]))
    story.append(Paragraph(
        "Remove every instance of &ldquo;80 AI Knowledge Workers&rdquo;, "
        "&ldquo;10 dedicated Knowledge Workers per industry&rdquo;, "
        "&ldquo;8 Verticals. 80 Specialists.&rdquo;, and any sibling "
        "phrasing. The strategy doc Section 12 lays out the rationale. "
        "Replace with the relevant pair-based phrasing per page.",
        STYLES["BodyTight"]))

    story.append(Paragraph("02. Retire &lsquo;Not adapted, engineered&rsquo;",
                           STYLES["H3Section"]))
    story.append(Paragraph(
        "Remove this phrase from every footer and every body section "
        "where it appears. If a replacement is needed, use: "
        "&ldquo;Trained on each industry's terminology, workflows, "
        "and compliance frameworks.&rdquo; Otherwise, remove cleanly.",
        STYLES["BodyTight"]))

    story.append(Paragraph(
        "03. Replace the duplicated revenue-variance placeholder",
        STYLES["H3Section"]))
    story.append(Paragraph(
        "The string &ldquo;Decomposing revenue variance by driver / "
        "Working now&hellip;&rdquo; appears as the same hero example "
        "on Sessions, Vault, Artifacts, Sources, Integrations, and "
        "Models. Replace each with a page-relevant pair-based example "
        "(see per-page briefs).",
        STYLES["BodyTight"]))

    story.append(Paragraph("04. Fix title-case-without-punctuation headings",
                           STYLES["H3Section"]))
    story.append(Paragraph(
        "Section headings such as &ldquo;How It Works Three Steps&rdquo;, "
        "&ldquo;Industry Native Not Industry Labeled&rdquo;, &ldquo;Trust "
        "Architecture Enterprise Security&rdquo;, &ldquo;What Gets Done "
        "Real Deliverables&rdquo;, and &ldquo;Integration Ready Your "
        "Existing Tools&rdquo; are unreadable as written. Replace with "
        "punctuated, sentence-case alternatives across the site.",
        STYLES["BodyTight"]))

    story.append(Paragraph(
        "05. Two-CTA convention everywhere", STYLES["H3Section"]))
    story.append(Paragraph(
        "Every page must offer two CTAs. <b>Primary:</b> Talk to Sales. "
        "<b>Secondary:</b> Pick your industry &rarr; (where applicable) "
        "or See it work &rarr; (where a video exists).",
        STYLES["BodyTight"]))

    story.append(Paragraph(
        "06. The pair rule (from the strategy PDF)",
        STYLES["H3Section"]))
    story.append(Paragraph(
        "Whenever a specialist is named, the deliverable they produce "
        "is named in the same breath. Whenever a deliverable is named, "
        "the specialist who produces it is named. If either appears "
        "alone, that is a place to revise.",
        STYLES["BodyTight"]))

    story.append(Paragraph(
        "07. Footer normalisation", STYLES["H3Section"]))
    story.append(Paragraph(
        "Footer copyright stays as &ldquo;© 2026 Cyrenza AI&rdquo; (the "
        "year is correct). Footer tagline either becomes the new "
        "house line — &ldquo;Eight industries. One workforce. Real work "
        "product.&rdquo; — or is removed. Do not retain &ldquo;not "
        "adapted, engineered&rdquo;.",
        STYLES["BodyTight"]))

    story.append(Paragraph(
        "08. Navigation rename — pending decision",
        STYLES["H3Section"]))
    story.append(Paragraph(
        "Top-nav item <b>Knowledge Workers</b> is to be renamed "
        "<b>Workforce</b> pending Open Decision #01 in the strategy PDF. "
        "Hold this change until confirmed. The page rebuild itself "
        "(Section <b>17</b> of this brief) ships independently — only "
        "the nav label is held.",
        STYLES["BodyTight"]))

    story.append(Paragraph(
        "09. Vertical packaging — never imply universal access",
        STYLES["H3Section"]))
    story.append(Paragraph(
        "Cyrenza is sold by vertical bundle (see strategy PDF "
        "Section 5). Customers license one or more verticals; their "
        "tenant is provisioned with that vertical's specialists, "
        "reviewers, tools, connectors, and frameworks &mdash; and "
        "nothing from other verticals. <b>No page may imply that a "
        "single buyer receives all 195 specialists.</b> Pages must "
        "make clear that the buyer picks a vertical (or stacks "
        "verticals) and gets that bundle's contents. The phrasing "
        "&ldquo;your industry&rsquo;s specialists&rdquo;, &ldquo;in "
        "your bundle&rdquo;, or &ldquo;when you license [vertical]&rdquo; "
        "is acceptable. Phrasing that gestures at universal access "
        "without naming bundle scope is not.",
        STYLES["BodyTight"]))

    story.append(PageBreak())

    # ---------------- CONTENTS / INDEX --------------------------------
    story.append(Paragraph("Page index", STYLES["TocTitle"]))

    pi_rows = [
        # (section number, title, status)
        ("HOMEPAGE", None, None),
        ("01", "/ — Homepage", "Major rebuild"),
        ("PLATFORM PAGES", None, None),
        ("02", "/platform/sessions", "Major rebuild"),
        ("03", "/platform/records/vault", "Major rebuild"),
        ("04", "/platform/records/artifacts", "Major rebuild"),
        ("05", "/platform/records/encyclopedia → /platform/firm-knowledge", "Major rebuild + URL change"),
        ("06", "/platform/records/sources", "Major rebuild"),
        ("07", "/platform/integrations", "Moderate update / merge"),
        ("08", "/platform/models", "Major rebuild"),
        ("SOLUTIONS PAGES", None, None),
        ("09", "/solutions/legal", "Light copy fixes"),
        ("10", "/solutions/finance", "Light copy fixes"),
        ("11", "/solutions/insurance", "Light copy fixes"),
        ("12", "/solutions/commercial-real-estate", "Light copy fixes"),
        ("13", "/solutions/real-estate (residential)", "Light copy fixes + URL parallelism"),
        ("14", "/solutions/consulting", "Light copy fixes"),
        ("15", "/solutions/marketing", "Light copy fixes"),
        ("16", "/solutions/business", "Light copy fixes"),
        ("WORKFORCE / KNOWLEDGE WORKERS", None, None),
        ("17", "/knowledge-workers → /workforce", "Major rebuild + URL change"),
        ("TRUST · PRICING · COMPANY", None, None),
        ("18", "/security → /trust (or kept as /security)", "Major rebuild"),
        ("19", "/pricing", "Major rebuild"),
        ("20", "/company/story", "Light copy fixes"),
        ("21", "/company/about", "Decision: kill or repurpose"),
        ("LEGAL HUB", None, None),
        ("22", "/legal (index) and 11 sub-pages", "Cleanup only / no copy changes"),
        ("CROSS-PAGE", None, None),
        ("23", "Cross-page asset list", "—"),
        ("24", "Open decisions log", "—"),
        ("25", "Definition of done", "—"),
    ]
    for num, title, status in pi_rows:
        if title is None:
            story.append(Paragraph(num, STYLES["TocSection"]))
            continue
        row = Table(
            [[Paragraph(f"<font color='#9B7B2E'>{num}</font>",
                        STYLES["TocItem"]),
              Paragraph(title, STYLES["TocItem"]),
              Paragraph(status, STYLES["TocItem"])]],
            colWidths=[0.55 * inch, FRAME_W * 0.65, FRAME_W * 0.30 - 0.55 * inch],
            hAlign="LEFT")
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

    # ============================================================
    # PAGE BRIEFS
    # ============================================================

    # ---- 01 Homepage -----------------------------------------------
    story.extend(section_heading("01", "Homepage  ·  /"))

    story.extend(page_brief(
        slug="Homepage",
        url="https://www.cyrenza.com/",
        status="MAJOR REBUILD",
        hero_current=(
            "<i>&ldquo;Your AI workforce is researching modeling reviewing "
            "reporting advising underwriting analyzing drafting forecasting "
            "auditing valuating processing documenting benchmarking "
            "optimizing projecting assessing strategizing.&rdquo;</i> "
            "Subhead: &ldquo;10 dedicated Knowledge Workers per industry "
            "&hellip;&rdquo;"
        ),
        hero_new=(
            "<b>Cycling specialist-and-deliverable pair as the H1</b>, "
            "rotating every ~3 seconds through five to seven concrete pairs:<br/><br/>"
            "&ldquo;Cyrenza is your <b>Credit Analyst</b> writing your <b>credit memo</b>.&rdquo;<br/>"
            "&ldquo;&hellip; your <b>Contract Reviewer</b> redlining your <b>NDA</b>.&rdquo;<br/>"
            "&ldquo;&hellip; your <b>CMA Specialist</b> building your <b>comparative market analysis</b>.&rdquo;<br/>"
            "&ldquo;&hellip; your <b>Underwriter</b> scoring your <b>submission by line of business</b>.&rdquo;<br/>"
            "&ldquo;&hellip; your <b>Strategy Consultant</b> building your <b>issue tree</b>.&rdquo;<br/><br/>"
            "Static line under the rotation: <b>&ldquo;One platform, "
            "packaged by industry. Pick yours.&rdquo;</b><br/>"
            "Primary CTA: &ldquo;Talk to Sales&rdquo;. Secondary CTA: "
            "&ldquo;Pick your industry &rarr;&rdquo;.<br/><br/>"
            "<i>Note:</i> the rotation cycles across verticals to "
            "show what Cyrenza becomes depending on which bundle the "
            "customer licenses &mdash; not to imply that a single "
            "buyer receives every specialist. The static line and "
            "the &ldquo;Pick your industry&rdquo; CTA make this "
            "explicit. (See cross-cutting rule 09.)"
        ),
        keep=[
            "The 8-tile industry picker component (rework copy/imagery, "
            "but keep the layout primitive).",
            "&ldquo;Talk to Sales&rdquo; CTA convention.",
            "The strong line &ldquo;Not Assistants. Not Copilots. "
            "Workers.&rdquo; — repurpose as the lead-in to the three "
            "pillars section.",
        ],
        change=[
            "Reduce sections from 9 to 6: Hero → Industry picker → "
            "Three pillars → Watch the work get done → Trust strip → "
            "CTA + footer.",
            "Replace the verb-cycling animation with the pair-cycling "
            "animation described above.",
            "Three pillars section: <b>Specialists, not chatbots</b> · "
            "<b>Deliverables, with sources</b> · <b>Your firm's "
            "knowledge, compounding</b>. Each pillar gets a single "
            "supporting sentence and one visual element.",
        ],
        add=[
            "Pair-rotation hero component (new).",
            "&ldquo;Watch the work get done&rdquo; section with a 90-second "
            "video embed (placeholder image until video ready — see "
            "Open Decision #03).",
            "Trust strip below the video — <b>four to six unique "
            "controls</b> (Verification-Before-Denial, six-source "
            "citation, ethical walls, region pinning, audit-grade "
            "provenance) plus a small row of table-stakes badges.",
        ],
        remove=[
            "&ldquo;How It Works Three Steps&rdquo; section (replaced by "
            "the demo video).",
            "&ldquo;Industry Native Not Industry Labeled&rdquo; section "
            "(redundant once the pair-rotation hero is in place).",
            "Either &ldquo;Trust Architecture Enterprise Security&rdquo; "
            "or &ldquo;Privacy &amp; Security Trust Architecture&rdquo; — "
            "they are duplicates. Consolidate into the Trust strip.",
            "&ldquo;AI built for your industry&rdquo; tail section "
            "(redundant with the industry picker).",
            "&ldquo;Got questions? We've got answers.&rdquo; FAQ "
            "section unless 8+ buyer-relevant questions exist; otherwise "
            "redirect those into the relevant solutions pages.",
        ],
        components=[
            "<b>NEW</b> · Pair-rotation hero (typewriter or fade "
            "transitions; respects prefers-reduced-motion).",
            "<b>NEW</b> · Video embed component (16:9, lazy-loaded, "
            "captioned, with a static poster frame fallback).",
            "<b>NEW</b> · Trust strip (4–6 cards with icon + label + "
            "1-line description; mobile collapses to carousel).",
            "<b>MODIFIED</b> · Industry tile component (add 1-line "
            "vertical-specific tagline below each industry name).",
        ],
        assets=[
            "Copy: 5–7 specialist-deliverable pair lines for hero "
            "rotation (request from brief author before placeholder).",
            "Video: 90-second demo (TBD — see Open Decision #03).",
            "Static poster frame for the video block.",
            "Trust strip iconography (6 line icons; one per unique control).",
            "8 tagline lines for the industry picker tiles (one per "
            "vertical) — request from brief author.",
        ],
        acceptance=[
            "Hero rotation passes the &ldquo;could a competitor say "
            "this&rdquo; test on every line.",
            "Page contains exactly six sections.",
            "No mention of &ldquo;80&rdquo;, &ldquo;10 per industry&rdquo;, "
            "or &ldquo;Knowledge Workers&rdquo; on the page.",
            "Both CTAs (Talk to Sales, Pick your industry) appear in "
            "the hero and in the closing CTA section.",
            "Video block present, even if placeholder.",
            "Trust strip leads with at least three unique-to-Cyrenza "
            "controls before any table-stakes badge.",
            "Lighthouse: ≥90 performance, ≥95 accessibility on mobile.",
            "Copy reviewed against strategy PDF Sections 4, 5, and 7.",
        ],
        open_items=[
            "Pair selection for the hero rotation — Open Decision "
            "#02 in strategy PDF.",
            "Demo video produced or placeholder still — Open "
            "Decision #03 in strategy PDF.",
            "Industry-tile taglines — request copy from brief author.",
        ],
    ))

    story.append(PageBreak())

    # ---- 02 Sessions -----------------------------------------------
    story.extend(section_heading("02", "Sessions  ·  /platform/sessions"))

    story.extend(page_brief(
        slug="Sessions",
        url="https://www.cyrenza.com/platform/sessions",
        status="MAJOR REBUILD",
        hero_current=(
            "&ldquo;Sessions — Collaborate with AI Knowledge Workers&rdquo; / "
            "&ldquo;Start focused work sessions with AI Knowledge Workers "
            "to get tasks done faster.&rdquo;"
        ),
        hero_new=(
            "<b>H1:</b> &ldquo;Every conversation produces work product, "
            "not transcripts.&rdquo;<br/>"
            "<b>Subhead:</b> &ldquo;A Cyrenza session is a working "
            "engagement with one of our specialists — drafting, citing, "
            "and reviewing the deliverable in real time. Watch the "
            "credit memo, the contract review, or the CMA take shape "
            "as the specialist works.&rdquo;"
        ),
        keep=[
            "URL slug. The Sessions concept is correct; the page just "
            "underdescribes it.",
            "Top-nav and footer scaffolding.",
        ],
        change=[
            "Replace the &ldquo;Decomposing revenue variance by driver "
            "/ Working now&hellip;&rdquo; placeholder with a real "
            "pair-relevant example: a screenshot or short clip of a "
            "Credit Analyst session in flight, with provenance markers "
            "appearing inline as the model writes.",
            "Lift the page from one H1 + one footer to a full product "
            "page (see ADD).",
        ],
        add=[
            "<b>How a session works</b> section: streaming SSE pipeline, "
            "in-flight provenance markers (PROV / WEB / FACT / CONSULT "
            "/ FIRM), agent-to-agent consultation, multi-round tool "
            "loops, end-of-turn audit.",
            "<b>What gets produced</b> section: every session yields a "
            "named deliverable (link to /platform/records/artifacts).",
            "<b>Built-in safeguards</b> section: Verification-Before-"
            "Denial, prompt injection detection, output review by a "
            "domain specialist.",
            "Closing CTA section.",
        ],
        remove=[
            "&ldquo;80 AI Knowledge Workers purpose-built for 8 "
            "industry verticals — not adapted, engineered&rdquo; "
            "footer line.",
            "Generic &ldquo;Ready to start collaborating?&rdquo; CTA — "
            "replace with the standard two-CTA pattern.",
        ],
        components=[
            "<b>NEW</b> · Live-session preview panel (animated screen-"
            "capture or Lottie loop showing a specialist drafting an "
            "artifact with citation markers appearing inline).",
            "<b>REUSED</b> · Two-CTA section.",
        ],
        assets=[
            "Animated preview of a session in flight (Credit Analyst "
            "writing a credit memo is the recommended example).",
            "Diagram or icon set illustrating the SSE event flow "
            "(thinking → text → tool → text).",
            "1-paragraph copy block describing the agentic loop in "
            "buyer-friendly terms — request from brief author.",
        ],
        acceptance=[
            "Page describes streaming output, provenance markers, "
            "and reviewer pass — none of which are mentioned today.",
            "No agent-count claims.",
            "Live-session preview present (animated or static).",
            "Two-CTA convention applied.",
        ],
    ))

    story.append(PageBreak())

    # ---- 03 Vault --------------------------------------------------
    story.extend(section_heading("03", "Vault  ·  /platform/records/vault"))

    story.extend(page_brief(
        slug="Vault",
        url="https://www.cyrenza.com/platform/records/vault",
        status="MAJOR REBUILD",
        hero_current=(
            "&ldquo;Vault — Secure Document Storage&rdquo; / &ldquo;Securely "
            "store and organize all your documents with AI-powered "
            "search.&rdquo;"
        ),
        hero_new=(
            "<b>H1:</b> &ldquo;Your firm's documents — retrieval-grade "
            "and ethically walled.&rdquo;<br/>"
            "<b>Subhead:</b> &ldquo;Vault holds the source material your "
            "specialists cite. Tenant-isolated, RLS-enforced, hybrid "
            "semantic + filename search, signed-URL downloads, and "
            "deny-by-default exclusion sets for ethical walls. Your "
            "specialists can read it. Other tenants cannot.&rdquo;"
        ),
        keep=[
            "URL slug. Vault is the right name.",
        ],
        change=[
            "Hero rewritten as above.",
            "Replace the revenue-variance placeholder with a "
            "vault-relevant visual: an upload + auto-ingest flow, or a "
            "search returning ranked chunks with provenance.",
        ],
        add=[
            "<b>What lives in Vault</b> section: PDF, DOCX, XLSX, CSV, "
            "scanned files (with OCR), connector imports.",
            "<b>How specialists use Vault</b>: vault_search → "
            "vault_fetch_chunks → analyse → cite. Show the "
            "PROV citation back to a specific chunk and page.",
            "<b>Tenant isolation</b>: every row, every file, every "
            "vector tagged with tenant_id and enforced via Postgres "
            "row-level security.",
            "<b>Ethical walls</b>: per-matter / per-deal / per-property "
            "exclusion sets. A user on side A of a wall cannot see "
            "side B's documents — enforced at read time, not redaction "
            "time.",
            "<b>Region pinning + jurisdiction retention</b>: where the "
            "data lives is configurable per tenant for sovereignty; "
            "retention windows respect GDPR / HIPAA / POPIA / etc.",
            "<b>Operations</b>: signed-URL downloads (short TTL), "
            "byte-budget enforcement on embeddings, reconciler keeps "
            "vault state and RAG index in sync.",
        ],
        remove=[
            "Repeated &ldquo;80 AI Knowledge Workers&rdquo; footer line.",
            "Generic &ldquo;AI-powered search&rdquo; lone claim.",
        ],
        components=[
            "<b>NEW</b> · Vault feature grid (one card per "
            "capability above).",
            "<b>NEW</b> · Animated retrieval visual (search query → "
            "ranked chunks → cited in artifact).",
        ],
        assets=[
            "Iconography for each Vault capability.",
            "Short copy blocks per capability — request from brief "
            "author or draft.",
            "Optional: a vault-search demo loop (8-12 seconds).",
        ],
        acceptance=[
            "Page describes RLS, hybrid search, ethical walls, region "
            "pinning, and signed URLs — none of which are on the page "
            "today.",
            "No mention of generic &ldquo;AI-powered search&rdquo; "
            "without the underlying claim.",
            "Two-CTA convention applied.",
        ],
    ))

    story.append(PageBreak())

    # ---- 04 Artifacts ----------------------------------------------
    story.extend(section_heading("04", "Artifacts  ·  /platform/records/artifacts"))

    story.extend(page_brief(
        slug="Artifacts",
        url="https://www.cyrenza.com/platform/records/artifacts",
        status="MAJOR REBUILD",
        hero_current=(
            "&ldquo;Artifacts: AI-Generated Deliverables&rdquo; / "
            "&ldquo;Access AI-generated reports, analyses, and "
            "deliverables in one place.&rdquo;"
        ),
        hero_new=(
            "<b>H1:</b> &ldquo;Every claim cited. Every draft "
            "reviewed.&rdquo;<br/>"
            "<b>Subhead:</b> &ldquo;Cyrenza's deliverables are real "
            "DOCX, XLSX, and PPTX. Each numeric claim carries an "
            "inline citation. Click any number, see where it came "
            "from. Every artifact is reviewed by a domain specialist "
            "before it reaches you.&rdquo;"
        ),
        keep=[
            "URL slug.",
            "The fact that the page exists in the platform IA — this "
            "is the proof page.",
        ],
        change=[
            "Demote the storage / versioning / search framing — those "
            "are infrastructure features, not the hero.",
            "Hero is now the audit trail.",
        ],
        add=[
            "<b>Above the fold:</b> three rendered examples — a credit "
            "memo, a contract redline, a CMA — shown as actual document "
            "screenshots with provenance markers visibly highlighted.",
            "<b>Each example carries the pair caption:</b> &ldquo;Produced "
            "by [Specialist Name]. Reviewed by [Reviewer Name]. N "
            "citations across M source types.&rdquo;",
            "<b>Citation marker explainer:</b> six markers, one row "
            "each. PROV (vault) · WEB (web) · FACT (structured) · "
            "CONSULT (agent-to-agent) · FIRM (firm-prior) · "
            "domain-native (Capital IQ, Westlaw, CoStar).",
            "<b>Click-through demo:</b> hover or click a citation in "
            "the example and a side panel opens showing the source.",
            "<b>Locale rendering:</b> seven languages supported "
            "(de, en, es, fr, ja, pt, zh) with locale-aware decimal "
            "and currency formatting.",
            "<b>Quality gate:</b> one-paragraph explainer of the "
            "reviewer pass + integrity gate + orphan-marker check.",
        ],
        remove=[
            "Hero framing as &ldquo;storage&rdquo; or "
            "&ldquo;versioning&rdquo; — move those to a footer "
            "feature list, not the hero.",
            "Repeated agent-count footer line.",
        ],
        components=[
            "<b>NEW</b> · Rendered artifact preview cards (3, with "
            "interactive citation markers).",
            "<b>NEW</b> · Side panel for source preview on citation "
            "click.",
            "<b>NEW</b> · Six-marker explainer table.",
        ],
        assets=[
            "Three artifact screenshots (credit memo, contract redline, "
            "CMA) at high resolution with markers visible. Coordinate "
            "with backend team to generate from real outputs.",
            "Six citation marker icons (one per type).",
            "Source-preview side panel mock content (a vault chunk, a "
            "web page, a FACT, etc.).",
            "Captions for each example following the pair format.",
        ],
        acceptance=[
            "Three rendered artifact examples appear above the fold.",
            "Each example carries the pair caption.",
            "Six markers explained with examples.",
            "Click-through demo functional or clearly marked as "
            "&ldquo;demo&rdquo; until live.",
            "Reviewer + integrity gate + locale support all surfaced.",
        ],
        open_items=[
            "Final selection of the three example artifacts — "
            "coordinate with brief author and backend team.",
        ],
    ))

    story.append(PageBreak())

    # ---- 05 Encyclopedia → Firm Knowledge --------------------------
    story.extend(section_heading(
        "05", "Encyclopedia &rarr; Firm Knowledge  ·  URL change"))

    story.extend(page_brief(
        slug="Firm Knowledge (renamed from Encyclopedia)",
        url="https://www.cyrenza.com/platform/records/encyclopedia → /platform/firm-knowledge",
        status="MAJOR REBUILD + URL CHANGE",
        hero_current=(
            "&ldquo;Encyclopedia – Your Knowledge Base&rdquo; / "
            "&ldquo;Build a living knowledge base that grows with your "
            "organization.&rdquo;"
        ),
        hero_new=(
            "<b>H1:</b> &ldquo;The longer you use Cyrenza, the more it "
            "knows your firm.&rdquo;<br/>"
            "<b>Subhead:</b> &ldquo;Every artifact your specialists "
            "produce is auto-ingested into your tenant's knowledge "
            "base. Future deliverables are informed by every prior "
            "matter, deal, and engagement — and never leave your "
            "tenant.&rdquo;"
        ),
        keep=[
            "Nothing on the page today — full rebuild.",
        ],
        change=[
            "Rename URL slug from <b>encyclopedia</b> to <b>firm-knowledge</b>. "
            "Add a 301 redirect from the old path.",
            "Rename the navigation label and any internal links.",
            "Replace the &ldquo;Knowledge Base&rdquo; framing with the "
            "compounding-moat story.",
        ],
        add=[
            "<b>How firm knowledge compounds</b>: every artifact → "
            "auto-ingest → tenant RAG → weighted in retrieval for "
            "future work.",
            "<b>Verification-Before-Denial</b>: dedicated section on "
            "the firm_knowledge_check tool. Specialists must check "
            "firm priors before stating &ldquo;we have not done X&rdquo;. "
            "Prior work is cited via the FIRM marker.",
            "<b>Stays in your tenant</b>: cross-tenant isolation "
            "diagram. Customer Data is never used to train foundation "
            "models (already in legal docs — surface here).",
            "<b>Firm POV synthesis</b>: cluster of similar prior "
            "artifacts → synthesised firm-position document for "
            "specialists to read in context.",
            "<b>Document graph</b>: entities (matters, deals, "
            "properties, clients) connected across artifacts.",
            "<b>House style learning</b>: per-tenant prompt overrides "
            "tuned by the user-edit clustering pipeline.",
        ],
        remove=[
            "&ldquo;Encyclopedia&rdquo; name everywhere on the site.",
            "Generic &ldquo;build a knowledge base&rdquo; framing.",
            "Repeated agent-count footer line.",
        ],
        components=[
            "<b>NEW</b> · Compounding-moat diagram (artifacts → "
            "ingest → next session retrieves them with weighted "
            "boost).",
            "<b>NEW</b> · Tenant-isolation diagram (cross-tenant "
            "boundary explicit).",
            "<b>NEW</b> · FIRM citation example block.",
        ],
        assets=[
            "Compounding-moat illustration.",
            "Tenant-isolation illustration.",
            "Sample FIRM-cited artifact excerpt.",
            "Copy block on Verification-Before-Denial — request from "
            "brief author.",
        ],
        acceptance=[
            "Page is renamed to /platform/firm-knowledge.",
            "Old /platform/records/encyclopedia URL 301-redirects to "
            "the new path.",
            "Top-nav and any internal links updated.",
            "Verification-Before-Denial mentioned by name.",
            "FIRM marker explained with an example.",
        ],
    ))

    story.append(PageBreak())

    # ---- 06 Sources ------------------------------------------------
    story.extend(section_heading("06", "Sources  ·  /platform/records/sources"))

    story.extend(page_brief(
        slug="Sources",
        url="https://www.cyrenza.com/platform/records/sources",
        status="MAJOR REBUILD",
        hero_current=(
            "&ldquo;Sources – Connected Data&rdquo; / &ldquo;Connect "
            "and manage data sources for AI Workers to reference. "
            "Bring in data from databases, APIs, file systems, and "
            "third-party services.&rdquo;"
        ),
        hero_new=(
            "<b>H1:</b> &ldquo;Capital IQ. Westlaw. CoStar. SEC EDGAR. "
            "Your connectors. One pane.&rdquo;<br/>"
            "<b>Subhead:</b> &ldquo;Cyrenza specialists pull from the "
            "data your industry actually uses. Sync-time connectors "
            "for QuickBooks, Clio, HubSpot, BambooHR, Google "
            "Analytics. Read-time domain-native tools for Capital IQ, "
            "Westlaw, CoStar. Web search routed by intent. MCP Bridge "
            "for anything else.&rdquo;"
        ),
        keep=[
            "URL slug.",
        ],
        change=[
            "Hero rewritten with named sources, not generic &ldquo;data"
            "bases, APIs, file systems.&rdquo;",
            "Resolve the overlap with /platform/integrations — see "
            "Section 07 of this brief for the merge/differentiate "
            "decision.",
        ],
        add=[
            "<b>Three layers of sources</b> section: (1) Vault (your "
            "documents), (2) Connectors (sync-time data into Vault), "
            "(3) Domain-native tools (read-time per-call data — "
            "Capital IQ, Westlaw, CoStar).",
            "<b>Industry-organised connector list</b>: Finance "
            "(QuickBooks), Legal (Clio), Marketing (Google Analytics, "
            "HubSpot), Business (BambooHR), CRE-specific connectors.",
            "<b>Web search</b>: intent-routed (general via Parallel AI "
            "+ Serper; regulatory via SEC EDGAR + Federal Register). "
            "Each result carries a trust tier and citation marker.",
            "<b>MCP Bridge</b>: connect any MCP-compatible server.",
            "<b>Citation</b>: every source emits its own citation "
            "marker (PROV / WEB / FACT / CAPIQ / WESTLAW / COSTAR).",
        ],
        remove=[
            "Repeated agent-count footer line.",
            "&ldquo;Working now&hellip;&rdquo; placeholder.",
        ],
        components=[
            "<b>NEW</b> · Three-layer sources diagram.",
            "<b>NEW</b> · Connector logo grid (industry-grouped).",
            "<b>NEW</b> · Citation marker example callouts.",
        ],
        assets=[
            "Logos for each connector (QuickBooks, Clio, GA4, HubSpot, "
            "BambooHR, etc.) — coordinate licensing.",
            "Logos / trademarks for Capital IQ, Westlaw, CoStar — "
            "use only with permission, follow each provider's brand "
            "guidelines.",
            "MCP icon.",
        ],
        acceptance=[
            "Page names actual data providers, not generic categories.",
            "Distinction between sync-time (connectors) and "
            "read-time (domain-native tools) is clear.",
            "MCP Bridge mentioned.",
            "No overlap with /platform/integrations (see Section 07).",
        ],
    ))

    story.append(PageBreak())

    # ---- 07 Integrations -------------------------------------------
    story.extend(section_heading("07", "Integrations  ·  /platform/integrations"))

    story.extend(page_brief(
        slug="Integrations",
        url="https://www.cyrenza.com/platform/integrations",
        status="MODERATE UPDATE / DECIDE: MERGE OR DIFFERENTIATE",
        hero_current=(
            "&ldquo;Integrations: Your Tools, Connected&rdquo; / "
            "&ldquo;Integrate with Slack, Microsoft 365, Google "
            "Workspace, Salesforce, and hundreds more.&rdquo;"
        ),
        hero_new=(
            "If kept separate from Sources:<br/>"
            "<b>H1:</b> &ldquo;Where your work product lands.&rdquo;<br/>"
            "<b>Subhead:</b> &ldquo;Push deliverables to Slack, Google "
            "Sheets, and the systems your team already uses. HMAC-"
            "signed webhooks for any other destination.&rdquo;"
        ),
        keep=[
            "URL slug if the merge decision goes against this page; "
            "otherwise this page is consolidated into /platform/records/sources.",
        ],
        change=[
            "<b>DECISION REQUIRED.</b> Today /sources and /integrations "
            "overlap and confuse. Two paths: <b>(A)</b> Merge into "
            "/platform/sources covering both Data In and Data Out; "
            "<b>(B)</b> Differentiate cleanly — /sources is Data In, "
            "/integrations is Data Out only (Adapters: Slack, Google "
            "Sheets, webhooks).",
        ],
        add=[
            "If (B) is chosen: <b>Adapters</b> section listing Slack, "
            "Google Sheets. <b>Webhooks</b> section: HMAC-SHA256 "
            "signed delivery, ±300s replay window, X-Webhook-* "
            "headers.",
            "If (B) is chosen: <b>Word add-in</b> mention as a coming "
            "Office surface (per backend code in routers/word_addin.py).",
        ],
        remove=[
            "Claim of &ldquo;hundreds of integrations&rdquo; without a "
            "concrete list. Either name the integrations or remove "
            "the volume claim.",
            "Generic &ldquo;Slack, Microsoft 365, Google Workspace, "
            "Salesforce&rdquo; line — these are aspirational unless "
            "actually shipped.",
            "Repeated agent-count footer line.",
        ],
        components=[
            "Decision-dependent.",
        ],
        assets=[
            "Adapter logos (Slack, Google Sheets) if (B) chosen.",
            "Webhook sequence diagram.",
        ],
        acceptance=[
            "Decision (A) or (B) recorded in this brief's open-decisions log.",
            "If (A) merged: 301 redirect from /platform/integrations to "
            "/platform/records/sources.",
            "If (B) split: the two pages have zero overlap — Sources "
            "covers Data In, Integrations covers Data Out.",
        ],
        open_items=[
            "Sources vs Integrations: merge or differentiate? Decision "
            "owner: brief author.",
        ],
    ))

    story.append(PageBreak())

    # ---- 08 Models -------------------------------------------------
    story.extend(section_heading("08", "Models  ·  /platform/models"))

    story.extend(page_brief(
        slug="Models",
        url="https://www.cyrenza.com/platform/models",
        status="MAJOR REBUILD",
        hero_current=(
            "&ldquo;Model Support Multi-Model Architecture&rdquo; / "
            "&ldquo;Cyrenza operates across multiple leading AI "
            "models. The platform handles model selection automatically, "
            "matching each task to the most capable model.&rdquo;"
        ),
        hero_new=(
            "<b>H1:</b> &ldquo;Anthropic, OpenAI, Google. The right "
            "model for every task.&rdquo;<br/>"
            "<b>Subhead:</b> &ldquo;Cyrenza routes each step to the "
            "model class best suited for it. Tiered selection, "
            "automatic provider fallback, prompt-cache reuse, and "
            "region-pinned routing where compliance demands it.&rdquo;"
        ),
        keep=[
            "URL slug.",
        ],
        change=[
            "Replace the headline &ldquo;Model Support Multi-Model "
            "Architecture&rdquo; (unreadable as written) with the new "
            "H1.",
            "Replace the revenue-variance placeholder with a "
            "model-routing diagram.",
        ],
        add=[
            "<b>Named providers and models</b>: Anthropic (Opus 4.7, "
            "Sonnet 4.6, Haiku 4.5), OpenAI (GPT-5.4 family, o3, "
            "o4-mini), Google (Gemini 2.5 Pro, Flash, Flash Lite). "
            "Match the subprocessor list — these are already disclosed "
            "in the legal hub, so naming them on the marketing page "
            "is consistent.",
            "<b>Tiered routing table</b>: basic / standard / advanced "
            "/ expert / frontier — what each tier is used for.",
            "<b>Automatic fallback</b>: if a provider fails, Cyrenza "
            "fails over to the next provider chain. The buyer never "
            "sees an outage.",
            "<b>Region pinning</b>: per-tenant provider override for "
            "compliance / sovereignty. EU tenants can pin to EU-region "
            "endpoints.",
            "<b>Prompt caching</b>: claims about model behaviour are "
            "cached so repeated context is reused, lowering cost and "
            "latency.",
        ],
        remove=[
            "Vague &ldquo;leading AI models&rdquo; without naming "
            "them.",
            "Repeated agent-count footer line.",
        ],
        components=[
            "<b>NEW</b> · Tier-mapping table.",
            "<b>NEW</b> · Provider fallback chain visual.",
            "<b>NEW</b> · Region-pinning explainer.",
        ],
        assets=[
            "Provider logos (Anthropic, OpenAI, Google) — use under "
            "each provider's brand guidelines.",
            "Tier-mapping table contents — pull from backend "
            "llm/registry.py and confirm with brief author.",
        ],
        acceptance=[
            "Provider names and model names appear on the page (already "
            "in the subprocessor list — no new disclosure).",
            "Tier table present.",
            "Fallback chain explained.",
            "Region pinning surfaced.",
        ],
    ))

    story.append(PageBreak())

    # ============================================================
    # SOLUTIONS PAGES — Sections 09–16
    # ============================================================

    # ---- Common note -----------------------------------------------
    story.extend(section_heading(
        "09–16", "Solutions pages — common pattern"))

    story.append(Paragraph(
        "The eight solutions pages are the strongest assets on cyrenza.com. "
        "Heroes are differentiated, sharp, and pass the &ldquo;could a "
        "competitor say this&rdquo; test. <b>Keep every hero verbatim.</b> "
        "Apply three structural fixes consistently across all eight pages, "
        "then handle vertical-specific items per Section 09–16 below.",
        STYLES["Body"]))

    story.append(Paragraph("Three changes that apply to every solutions page",
                           STYLES["H3"]))
    story.extend(numbered([
        "<b>Replace the &ldquo;10 Knowledge Workers&rdquo; line</b> with "
        "a named-pair grid for that vertical. Five to seven specialists "
        "with their deliverables. Link to the full Workforce catalog "
        "for the rest. Do not state a count.",
        "<b>Add a &ldquo;What you can audit&rdquo; section</b> showing "
        "the citation marker types relevant to that vertical "
        "(e.g. Finance: PROV / CAPIQ / WEB / FACT / FIRM).",
        "<b>Add a &ldquo;Tools your specialists use&rdquo; section</b> "
        "naming the connectors and domain-native tools, plus the "
        "compliance frameworks that vertical's reviewers enforce.",
    ]))

    story.append(Paragraph("Acceptance for every solutions page",
                           STYLES["H3"]))
    story.extend(bullets([
        "Hero left intact verbatim.",
        "Pair grid replaces the &ldquo;10 Knowledge Workers&rdquo; line.",
        "&ldquo;What you can audit&rdquo; section present with the "
        "right marker subset.",
        "&ldquo;Tools your specialists use&rdquo; section present with "
        "named providers/frameworks.",
        "Two-CTA convention applied.",
        "&ldquo;80 AI Knowledge Workers&rdquo; footer line removed.",
        "<b>The page reads as a &ldquo;what you get when you license "
        "this vertical&rdquo; bundle page</b> &mdash; the pair grid "
        "is the inventory of the bundle, the tools are what the "
        "tenant is provisioned with on day one. (See cross-cutting "
        "rule 09.)",
    ]))

    story.append(PageBreak())

    # ---- 09 Legal --------------------------------------------------
    story.extend(section_heading("09", "Legal  ·  /solutions/legal"))

    story.extend(page_brief(
        slug="Legal",
        url="https://www.cyrenza.com/solutions/legal",
        status="LIGHT COPY FIXES",
        hero_current=(
            "&ldquo;AI that reviews clauses, not just documents.&rdquo; / "
            "&ldquo;10 Knowledge Workers engineered for precision legal "
            "analysis&hellip;&rdquo;"
        ),
        hero_new=(
            "<b>Hero stays verbatim.</b> Replace only the "
            "&ldquo;10 Knowledge Workers&rdquo; subhead phrasing with: "
            "&ldquo;Specialists engineered for precision legal "
            "analysis. From playbook deviation tracking to "
            "Shepardised case law research, they produce work "
            "product your general counsel can actually use.&rdquo;"
        ),
        keep=[
            "Hero, all five existing use-case sections, all technical "
            "specifics (faithfulness 0.9, 1024-token chunks, IRR ≥85%, "
            "7-year audit logs).",
        ],
        change=[
            "Replace &ldquo;10 Specialized Knowledge Workers&rdquo; "
            "section heading with &ldquo;Your legal workforce&rdquo;.",
        ],
        add=[
            "<b>Pair grid (5–7 rows)</b>: Contract Reviewer → "
            "clause-level redline · Discovery Specialist → privilege "
            "log + relevance review · Case Law Researcher → "
            "Shepardised case memo · Compliance Advisor → multi-"
            "framework gap analysis · Litigation Strategist → motion "
            "draft + 24-hour turnaround.",
            "<b>What you can audit</b> section: PROV (vault clauses), "
            "WESTLAW (Shepardised citations), WEB (regulatory pages), "
            "FIRM (firm prior matters).",
            "<b>Tools your specialists use</b>: Westlaw, SEC EDGAR, "
            "Federal Register, Clio, Vault. Frameworks: ABA Model "
            "Rules, BSA/AML, GDPR, CCPA, HIPAA, FCPA.",
            "<b>Reviewers</b>: reviewer_legal · reviewer_legal_litigation "
            "· reviewer_legal_ip · reviewer_legal_regulatory · "
            "reviewer_legal_transactional.",
        ],
        remove=[
            "&ldquo;80 AI Knowledge Workers&rdquo; footer line.",
            "Generic &ldquo;Legal analysis at the speed of business&rdquo; "
            "line if it appears (overused phrase).",
        ],
        components=[
            "<b>SHARED</b> · Pair grid component (used on all 8 "
            "solutions pages).",
        ],
        assets=[
            "5–7 pair entries with deliverable summaries — confirmable "
            "from the backend's agent YAML files.",
            "Westlaw/Clio/SEC EDGAR/Federal Register logos under "
            "each provider's brand guidelines.",
        ],
        acceptance=[
            "Hero unchanged verbatim.",
            "Pair grid present.",
            "Audit + tools + reviewers sections present.",
        ],
    ))

    # ---- 10 Finance ------------------------------------------------
    story.extend(section_heading("10", "Finance  ·  /solutions/finance"))

    story.extend(page_brief(
        slug="Finance",
        url="https://www.cyrenza.com/solutions/finance",
        status="LIGHT COPY FIXES",
        hero_current=(
            "&ldquo;AI that builds DCFs, not summaries.&rdquo; / "
            "&ldquo;10 Knowledge Workers engineered for institutional-"
            "grade financial analysis&hellip;&rdquo;"
        ),
        hero_new=(
            "<b>Hero stays verbatim.</b> Replace the &ldquo;10 Knowledge "
            "Workers&rdquo; phrasing with: &ldquo;Specialists engineered "
            "for institutional-grade financial analysis. From WACC "
            "calculations to QofE bridges, they produce work product "
            "your investment committee has actually seen before.&rdquo;"
        ),
        keep=[
            "Hero, all five existing use-case sections, all "
            "specifics (SEC filings 0.95 floor, equity research 0.60, "
            "$50K human review threshold, 7-year retention).",
        ],
        change=[
            "&ldquo;Specialized for Finance&rdquo; section heading "
            "stays; replace the count claim within it.",
        ],
        add=[
            "<b>Pair grid (5–7 rows)</b>: Credit Analyst → credit "
            "memo · LBO Modeler → LBO model · Quality of Earnings "
            "Analyst → QofE memo · Valuation Analyst → DCF + "
            "comp set · M&amp;A Diligence Analyst → diligence pack.",
            "<b>What you can audit</b>: PROV · CAPIQ · WEB · FACT · "
            "FIRM.",
            "<b>Tools</b>: Capital IQ · SEC EDGAR · Federal Register "
            "· Vault · QuickBooks (where in scope). Frameworks: GAAP, "
            "IFRS, SOX, FINRA.",
            "<b>Reviewers</b>: reviewer_finance · reviewer_finance_credit "
            "· reviewer_finance_ma · reviewer_finance_ecm_dcm · "
            "reviewer_finance_research.",
        ],
        remove=[
            "&ldquo;Round-the-clock financial intelligence&rdquo; "
            "(could apply to any vertical — too generic).",
            "&ldquo;Your AI analysts build models&rdquo; — drop the "
            "anthropomorphism in favour of pair-named copy.",
            "&ldquo;80 AI Knowledge Workers&rdquo; footer line.",
        ],
        components=[
            "<b>SHARED</b> · Pair grid component.",
        ],
        assets=[
            "Pair entries.",
            "Capital IQ / SEC EDGAR / Federal Register logos.",
        ],
        acceptance=[
            "Hero unchanged verbatim.",
            "Pair grid + audit + tools + reviewers sections present.",
        ],
    ))

    # ---- 11 Insurance ----------------------------------------------
    story.extend(section_heading("11", "Insurance  ·  /solutions/insurance"))

    story.extend(page_brief(
        slug="Insurance",
        url="https://www.cyrenza.com/solutions/insurance",
        status="LIGHT COPY FIXES",
        hero_current=(
            "&ldquo;AI that scores fraud by line of business, not by "
            "keyword&rdquo; / &ldquo;10 Knowledge Workers engineered "
            "for insurance operations&hellip;&rdquo;"
        ),
        hero_new=(
            "<b>Hero stays verbatim.</b> Replace the count phrasing "
            "with: &ldquo;Specialists engineered for insurance "
            "operations — from FNOL intake through reserve "
            "adequacy.&rdquo;"
        ),
        keep=[
            "Hero. Numerical claims (99.9% calculation precision, "
            ">95% first-submission approval, 7-step coverage analysis, "
            "5-component risk analysis, 4-tier triage, 640-token "
            "chunks).",
        ],
        change=[
            "Replace count claim, fix any &ldquo;Working now&hellip;&rdquo; "
            "placeholder visible on the page.",
        ],
        add=[
            "<b>Pair grid</b>: Underwriter → submission package · "
            "Claims Reviewer → coverage determination · Fraud "
            "Investigator → line-of-business fraud score · "
            "Actuarial Analyst → reserve analysis · Reinsurance "
            "Researcher → treaty memo.",
            "<b>What you can audit</b>: PROV · WEB · FACT · FIRM.",
            "<b>Tools and frameworks</b>: Vault · web search "
            "(regulatory). Frameworks: NAIC, NCCI, ISO forms, IFRS 17.",
            "<b>Reviewers</b>: reviewer_insurance · reviewer_insurance_p_c "
            "· reviewer_insurance_l_h · reviewer_insurance_claims · "
            "reviewer_insurance_reinsurance.",
        ],
        remove=[
            "&ldquo;Processing claims through adjudication&rdquo; "
            "placeholder text.",
            "&ldquo;Working now&hellip;&rdquo; placeholder.",
            "Agent-count footer line.",
        ],
        components=["<b>SHARED</b> · Pair grid."],
        assets=["Pair entries."],
        acceptance=[
            "Hero unchanged.",
            "All placeholder copy replaced.",
            "Pair + audit + tools + reviewers sections present.",
        ],
    ))

    # ---- 12 CRE ----------------------------------------------------
    story.extend(section_heading(
        "12", "Commercial Real Estate  ·  /solutions/commercial-real-estate"))

    story.extend(page_brief(
        slug="Commercial Real Estate",
        url="https://www.cyrenza.com/solutions/commercial-real-estate",
        status="LIGHT COPY FIXES",
        hero_current=(
            "&ldquo;AI that underwrites the waterfall, not just the "
            "NOI&rdquo; / &ldquo;10 Knowledge Workers engineered for "
            "institutional commercial real estate&hellip;&rdquo;"
        ),
        hero_new=(
            "<b>Hero stays verbatim.</b> Replace the count phrasing "
            "with: &ldquo;Specialists engineered for institutional "
            "commercial real estate — from USPAP-compliant valuations "
            "to CMBS structuring and lease abstraction by property "
            "type.&rdquo;"
        ),
        keep=[
            "Hero. 99%+ lease abstraction accuracy, 0.78 similarity / "
            "680-token chunks, $100 pro-forma tolerance, 10-year audit "
            "retention.",
        ],
        change=[
            "Replace count phrasing.",
        ],
        add=[
            "<b>Pair grid</b>: CRE Underwriter → underwriting + "
            "waterfall · Lease Abstractor → lease abstract · USPAP "
            "Valuer → three-approach valuation · Capital Markets "
            "Advisor → debt placement memo · Investment Memo "
            "Specialist → IC pack.",
            "<b>What you can audit</b>: PROV · COSTAR · WEB · FACT · "
            "FIRM.",
            "<b>Tools and frameworks</b>: CoStar · Vault · web search. "
            "Frameworks: USPAP, GAAP, NAREIT, ARGUS conventions.",
            "<b>Reviewers</b>: reviewer_commercial_real_estate · "
            "reviewer_commercial_real_estate_underwriting · "
            "reviewer_commercial_real_estate_debt · "
            "reviewer_commercial_real_estate_asset_mgmt.",
        ],
        remove=[
            "&ldquo;analyze deals the way your acquisitions team "
            "does&rdquo; — vague comparison; replace with pair grid.",
            "&ldquo;available whenever you need it&rdquo; — generic.",
            "Agent-count footer line.",
        ],
        components=["<b>SHARED</b> · Pair grid."],
        assets=[
            "Pair entries.",
            "CoStar logo (with permission).",
        ],
        acceptance=[
            "Hero unchanged.",
            "Pair + audit + tools + reviewers sections present.",
        ],
    ))

    # ---- 13 Real Estate (residential) ------------------------------
    story.extend(section_heading(
        "13", "Real Estate / Residential  ·  /solutions/real-estate"))

    story.extend(page_brief(
        slug="Residential Real Estate",
        url="https://www.cyrenza.com/solutions/real-estate (residential — see URL parallelism note)",
        status="LIGHT COPY FIXES + URL PARALLELISM",
        hero_current=(
            "&ldquo;AI that builds the CMA, not just the comp list&rdquo; / "
            "&ldquo;10 Knowledge Workers engineered for residential real "
            "estate&hellip;&rdquo;"
        ),
        hero_new=(
            "<b>Hero stays verbatim.</b> Replace the count phrasing "
            "with: &ldquo;Specialists engineered for residential real "
            "estate — from adjustment-grid valuations to rental yield "
            "analysis and market cycle classification.&rdquo;"
        ),
        keep=[
            "Hero. True cost modelling at 110–115% of purchase price. "
            "0.75 similarity, 620-token chunks. DOM/list-to-sale/"
            "inventory metrics. DTI ratios (28%/36%). 5-year audit "
            "retention.",
            "Fair Housing Guardrails section — keep prominent. The "
            "compliance story is genuinely differentiating.",
        ],
        change=[
            "<b>URL parallelism — DECISION REQUIRED.</b> Today the "
            "URL is /solutions/real-estate while the CRE page is "
            "/solutions/commercial-real-estate. Two paths: <b>(A)</b> "
            "rename to /solutions/residential-real-estate (parallel "
            "with CRE), with 301 from /solutions/real-estate; or "
            "<b>(B)</b> fold both into /solutions/real-estate with "
            "two clearly labelled tabs. Recommendation in strategy "
            "PDF: option (A).",
        ],
        add=[
            "<b>Pair grid</b>: CMA Specialist → comparative market "
            "analysis · Property Valuer → adjustment-grid valuation "
            "· Rental Yield Analyst → rental yield report · Buyer-side "
            "Agent → buyer counselling memo · Listing Agent → "
            "listing presentation.",
            "<b>What you can audit</b>: PROV · WEB · FACT · FIRM.",
            "<b>Tools and frameworks</b>: Vault · MLS data · web "
            "search. Frameworks: Fair Housing Act, USPAP, NAR Code "
            "of Ethics.",
            "<b>Reviewers</b>: reviewer_residential_real_estate · "
            "reviewer_residential_real_estate_listing · "
            "reviewer_residential_real_estate_buyer_side · "
            "reviewer_residential_real_estate_tx_coord.",
        ],
        remove=[
            "&ldquo;Cy Agent Listing &amp; Optimization Agent&rdquo; "
            "phrasing — confirm whether this is an agent name or "
            "marketing copy with brief author.",
            "Agent-count footer line.",
        ],
        components=["<b>SHARED</b> · Pair grid."],
        assets=["Pair entries."],
        acceptance=[
            "URL parallelism decision recorded and implemented.",
            "Hero unchanged verbatim.",
            "Fair Housing Guardrails section retained and prominent.",
            "Pair + audit + tools + reviewers sections present.",
        ],
        open_items=[
            "URL parallelism: rename to /solutions/residential-real-estate, "
            "or fold both into /solutions/real-estate. Decision owner: "
            "brief author.",
        ],
    ))

    # ---- 14 Consulting ---------------------------------------------
    story.extend(section_heading(
        "14", "Consulting  ·  /solutions/consulting"))

    story.extend(page_brief(
        slug="Consulting",
        url="https://www.cyrenza.com/solutions/consulting",
        status="LIGHT COPY FIXES",
        hero_current=(
            "&ldquo;AI that builds the issue tree, not just the slide "
            "deck&rdquo; / &ldquo;10 Knowledge Workers engineered for "
            "management consulting&hellip;&rdquo;"
        ),
        hero_new=(
            "<b>Hero stays verbatim.</b> Replace the count phrasing "
            "with: &ldquo;Specialists engineered for management "
            "consulting — from TAM/SAM/SOM triangulation to competitive "
            "battlecards and transformation roadmaps.&rdquo;"
        ),
        keep=[
            "Hero. ±15% TAM/SAM/SOM validation. +5–10% win-rate "
            "improvement. >40% proposal win-rate target. 75-token "
            "overlap. 20+ peer groups. 730-day retention.",
        ],
        change=[
            "Replace count phrasing.",
        ],
        add=[
            "<b>Pair grid</b>: Strategy Consultant → issue tree + "
            "transformation roadmap · Market Research Specialist → "
            "TAM/SAM/SOM analysis · Competitive Intelligence Analyst "
            "→ battlecard · Benchmark Analyst → peer benchmark "
            "study · Client Proposal Specialist → engagement proposal.",
            "<b>What you can audit</b>: PROV · WEB · FACT · FIRM.",
            "<b>Tools and frameworks</b>: Vault · web search. "
            "Frameworks: Porter's Five Forces, PESTEL, McKinsey 7S, "
            "Where-to-Play / How-to-Win, RACI.",
            "<b>Reviewers</b>: reviewer_consulting · "
            "reviewer_consulting_strategy · reviewer_consulting_ops · "
            "reviewer_consulting_digital.",
        ],
        remove=[
            "&ldquo;Deliver deeper insights, faster&rdquo; — applies "
            "to any vertical.",
            "Agent-count footer line.",
        ],
        components=["<b>SHARED</b> · Pair grid."],
        assets=["Pair entries."],
        acceptance=[
            "Hero unchanged.",
            "Pair + audit + tools + reviewers sections present.",
        ],
    ))

    # ---- 15 Marketing ----------------------------------------------
    story.extend(section_heading(
        "15", "Marketing  ·  /solutions/marketing"))

    story.extend(page_brief(
        slug="Marketing",
        url="https://www.cyrenza.com/solutions/marketing",
        status="LIGHT COPY FIXES",
        hero_current=(
            "&ldquo;AI that models your media mix, not just your "
            "content calendar&rdquo; / &ldquo;10 Knowledge Workers "
            "engineered for performance marketing and brand "
            "strategy&rdquo;"
        ),
        hero_new=(
            "<b>Hero stays verbatim.</b> Replace count phrasing with: "
            "&ldquo;Specialists engineered for performance marketing "
            "and brand strategy.&rdquo;"
        ),
        keep=[
            "Hero. 0.72 similarity, max expansions 4, 0.25 recency "
            "weight. 95% statistical confidence on A/B. AARRR / NRR "
            "/ LTV:CAC / MMM / MTA framework references. FTC, "
            "CAN-SPAM, GDPR enforcement.",
        ],
        change=[
            "Replace count phrasing. Resolve the contradiction "
            "between &ldquo;80 AI Knowledge Workers&rdquo; and "
            "&ldquo;10 Knowledge Workers&rdquo; by removing both.",
        ],
        add=[
            "<b>Pair grid</b>: Brand Strategist → brand strategy "
            "document · Media Spend Analyst → media-mix model · "
            "Growth Intelligence Specialist → growth model · Campaign "
            "Planner → campaign plan · Performance Reporter → "
            "performance report.",
            "<b>What you can audit</b>: PROV · WEB · FACT · FIRM.",
            "<b>Tools</b>: Google Analytics · HubSpot · Vault · "
            "web search.",
            "<b>Reviewers</b>: reviewer_marketing · "
            "reviewer_marketing_brand · reviewer_marketing_performance.",
        ],
        remove=[
            "Both the &ldquo;80&rdquo; and &ldquo;10&rdquo; counts.",
            "Agent-count footer line.",
        ],
        components=["<b>SHARED</b> · Pair grid."],
        assets=["Pair entries.", "GA4 / HubSpot logos."],
        acceptance=[
            "Hero unchanged.",
            "Both count claims removed.",
            "Pair + audit + tools + reviewers sections present.",
        ],
    ))

    # ---- 16 Business -----------------------------------------------
    story.extend(section_heading(
        "16", "Business Operations  ·  /solutions/business"))

    story.extend(page_brief(
        slug="Business Operations",
        url="https://www.cyrenza.com/solutions/business",
        status="LIGHT COPY FIXES",
        hero_current=(
            "&ldquo;AI that maps your value stream, not just your "
            "tasks&rdquo; / &ldquo;10 Knowledge Workers engineered "
            "for business operations&hellip;&rdquo;"
        ),
        hero_new=(
            "<b>Hero stays verbatim.</b> Replace count phrasing with: "
            "&ldquo;Specialists engineered for business operations — "
            "from Lean Six Sigma process analysis to vendor risk "
            "scoring and procurement strategy.&rdquo;"
        ),
        keep=[
            "Hero. >10% addressable spend savings. 70–85% utilisation. "
            "$1M / $100K / $500K human-review thresholds. 0.6 "
            "confidence escalation.",
        ],
        change=[
            "Replace count phrasing.",
        ],
        add=[
            "<b>Pair grid</b>: Process Improvement Specialist → "
            "value-stream map · Vendor Risk Analyst → vendor risk "
            "score · Compliance Intelligence Officer → compliance "
            "gap analysis · Procurement Researcher → procurement "
            "analysis · Business Intelligence Analyst → KPI "
            "scorecard memo.",
            "<b>What you can audit</b>: PROV · WEB · FACT · FIRM.",
            "<b>Tools and frameworks</b>: BambooHR · Vault · web "
            "search. Frameworks: Lean Six Sigma, Kraljic portfolio, "
            "RFM, COBIT.",
            "<b>Reviewers</b>: reviewer_business · reviewer_business_ops "
            "· reviewer_business_finance_acct · reviewer_business_hr_people.",
        ],
        remove=[
            "&ldquo;your team can focus on what matters&rdquo; — generic.",
            "Both &ldquo;80&rdquo; and &ldquo;10&rdquo; counts.",
        ],
        components=["<b>SHARED</b> · Pair grid."],
        assets=["Pair entries.", "BambooHR logo."],
        acceptance=[
            "Hero unchanged.",
            "Pair + audit + tools + reviewers sections present.",
        ],
    ))

    story.append(PageBreak())

    # ============================================================
    # SECTION 17 — WORKFORCE PAGE
    # ============================================================
    story.extend(section_heading(
        "17", "Workforce  ·  /knowledge-workers &rarr; /workforce"))

    story.extend(page_brief(
        slug="Workforce (renamed from Knowledge Workers)",
        url="https://www.cyrenza.com/knowledge-workers → /workforce (pending Open Decision #01)",
        status="MAJOR REBUILD + URL CHANGE (PENDING)",
        hero_current=(
            "&ldquo;AI Knowledge Workers&rdquo; / &ldquo;80 specialized "
            "agents within 8 industry verticals&rdquo; — flat list of "
            "80 agent names organised by vertical."
        ),
        hero_new=(
            "<b>H1:</b> &ldquo;The Cyrenza workforce.&rdquo;<br/>"
            "<b>Subhead:</b> &ldquo;Pick your industry to see the "
            "specialists in that bundle. Filter by deliverable or by "
            "tools used.&rdquo;<br/><br/>"
            "<i>Note:</i> The page is a <b>catalog of vertical "
            "bundles</b>, not a master list of every specialist a "
            "single customer receives. The default view prompts the "
            "buyer to pick their vertical first; the cross-vertical "
            "view is for browsing only. (See cross-cutting rule 09.)"
        ),
        keep=[
            "The page itself — this is the catalog.",
            "All vertical groupings.",
        ],
        change=[
            "Reformat from a flat name list to a grid of <b>pair "
            "cards</b>, grouped by vertical bundle. Each card shows "
            "specialist name, deliverable, tools, reviewer, and one "
            "sample-output sentence.",
            "<b>Default view = vertical picker.</b> Landing on "
            "/workforce shows eight vertical-bundle cards (one per "
            "industry). Clicking a vertical drills into that bundle's "
            "specialists. The full cross-vertical grid is accessible "
            "via a &ldquo;See all verticals&rdquo; link but is not "
            "the default.",
            "Add filters within a vertical: by deliverable type, by "
            "tools used.",
            "<b>URL change pending Open Decision #01.</b> If "
            "&ldquo;Knowledge Worker&rdquo; nomenclature is dropped, "
            "rename to /workforce with 301 from old path.",
        ],
        add=[
            "Vertical-picker landing layout (default view).",
            "Drill-down view per vertical with bundle inventory.",
            "Filter UI (deliverable · tools) scoped to the selected "
            "vertical.",
            "Pair card component (one per specialist).",
            "Total-count is implicit in the catalog scroll. <b>Do not</b> "
            "state a number anywhere on the page.",
        ],
        remove=[
            "&ldquo;80 specialized agents within 8 industry "
            "verticals&rdquo; H1.",
            "Any sub-counts (&ldquo;Business (10 agents)&rdquo;, etc.) "
            "in the section headings.",
            "Agent-count footer line.",
        ],
        components=[
            "<b>NEW</b> · Pair card (specialist + deliverable + tools "
            "+ reviewer + sample output).",
            "<b>NEW</b> · Filter bar with three independent filter "
            "groups.",
            "<b>NEW</b> · Vertical section anchors that work with "
            "filters (e.g. show only Finance and only deliverable "
            "type = memo).",
        ],
        assets=[
            "Pair card content per specialist — this is the largest "
            "asset request in the brief. Coordinate with brief "
            "author. Source-of-truth is the backend agent YAML files.",
            "Optional: a portrait silhouette / icon per specialist "
            "for visual identification.",
        ],
        acceptance=[
            "URL changed (or held pending Open Decision #01).",
            "Default landing is the vertical-picker view, not the "
            "all-verticals grid.",
            "Pair cards present for every specialist in production "
            "within their vertical bundle.",
            "Filters operate correctly within a vertical.",
            "No total count on the page.",
            "Two-CTA convention applied.",
        ],
        open_items=[
            "URL change pending Open Decision #01 (Knowledge Worker "
            "vs Specialist nomenclature).",
            "Pair card content per specialist — bulk content request.",
        ],
    ))

    story.append(PageBreak())

    # ============================================================
    # SECTION 18 — TRUST / SECURITY
    # ============================================================
    story.extend(section_heading("18", "Trust / Security  ·  /security"))

    story.extend(page_brief(
        slug="Trust (kept at /security or renamed to /trust)",
        url="https://www.cyrenza.com/security",
        status="MAJOR REBUILD",
        hero_current=(
            "&ldquo;Your Data. Our Responsibility.&rdquo; / &ldquo;Enterprise-"
            "grade security for the most sensitive professional work&rdquo;"
        ),
        hero_new=(
            "<b>H1:</b> &ldquo;Audit-grade infrastructure for regulated "
            "work.&rdquo;<br/>"
            "<b>Subhead:</b> &ldquo;Cyrenza is built for firms whose "
            "outputs face procurement reviews, regulator audits, and "
            "client scrutiny. Six-source citation provenance. Ethical "
            "walls. Region-pinned data routing. Verification-Before-"
            "Denial. We assume the auditor will read every line.&rdquo;"
        ),
        keep=[
            "Existing certifications list (GDPR, CCPA/CPRA, HIPAA, "
            "EU/UK/Swiss transfers).",
            "Existing controls (AES-256 at rest, TLS 1.3 in transit, "
            "90-day key rotation, OIDC/OAuth 2.0 SSO, SCIM 2.0, MFA, "
            "RBAC/ABAC, annual third-party pen-testing).",
        ],
        change=[
            "<b>Reorder</b>: lead with what is unique to Cyrenza, then "
            "table-stakes. Today the page leads with table-stakes.",
            "Add SOC 2 / ISO 27001 / FedRAMP <b>only as accurately "
            "as the company can defend</b> — see Open Decision #04.",
        ],
        add=[
            "<b>Lead controls</b> (above the fold): Verification-Before-"
            "Denial guardrail · six-source citation provenance · "
            "ethical walls (Chinese walls) · region pinning · "
            "jurisdiction-aware retention · tenant RLS on every data "
            "table · envelope-encrypted credentials with KMS-backed "
            "key rotation.",
            "<b>Customer Data is never used to train foundation "
            "models</b> — surface this from the legal hub onto the "
            "marketing page.",
            "<b>Subprocessor list link</b> visible on the page (today "
            "it is one click deeper than it should be).",
        ],
        remove=[
            "Lone &ldquo;80 AI Knowledge Workers&rdquo; references.",
            "&ldquo;Trust Architecture Enterprise Security&rdquo; / "
            "&ldquo;Privacy &amp; Security Trust Architecture&rdquo; "
            "duplicate sections (consolidate from homepage as well).",
        ],
        components=[
            "<b>NEW</b> · Unique-control card grid (lead).",
            "<b>SHARED</b> · Certification badge row (table-stakes "
            "below the fold).",
        ],
        assets=[
            "Iconography for the unique controls.",
            "Certification badges (real, not aspirational).",
            "Confirmed wording on SOC 2 / ISO 27001 / FedRAMP — see "
            "Open Decision #04.",
        ],
        acceptance=[
            "Page leads with unique controls before any table-stakes "
            "badge.",
            "&ldquo;No training on Customer Data&rdquo; surfaced.",
            "Subprocessor link prominent.",
            "FAQ section, if kept, has real answers (not omitted).",
        ],
        open_items=[
            "SOC 2 / ISO 27001 / FedRAMP status and timeline — Open "
            "Decision #04.",
            "Page renamed to /trust or kept at /security — brief "
            "author decision.",
        ],
    ))

    story.append(PageBreak())

    # ============================================================
    # SECTION 19 — PRICING
    # ============================================================
    story.extend(section_heading("19", "Pricing  ·  /pricing"))

    story.extend(page_brief(
        slug="Pricing",
        url="https://www.cyrenza.com/pricing",
        status="MAJOR REBUILD",
        hero_current=(
            "&ldquo;Pricing built around your needs&rdquo; / &ldquo;Every "
            "organization is different. We work with you to build a "
            "plan that matches your scale, workflows, and goals.&rdquo; "
            "— No tiers. No features. Single CTA."
        ),
        hero_new=(
            "<b>H1:</b> &ldquo;Pricing that matches your scale.&rdquo;<br/>"
            "<b>Subhead:</b> &ldquo;Three tiers, custom packaging by "
            "vertical. Talk to Sales for a quote — every plan is "
            "annual prepay.&rdquo;"
        ),
        keep=[
            "&ldquo;Talk to Sales&rdquo; CTA gating — match category "
            "convention.",
        ],
        change=[
            "From &ldquo;empty page with one CTA&rdquo; to a "
            "three-column tier comparison.",
        ],
        add=[
            "<b>Three tier columns</b> &mdash; <b>Starter / Business / "
            "Enterprise</b> &mdash; scoped by <b>bundle count</b>. "
            "Cyrenza is sold by vertical bundle (strategy PDF "
            "Section 5); tiers describe how many bundles a customer "
            "licenses.",
            "<b>Starter</b>: <i>One vertical bundle</i> of the "
            "customer's choice. The full specialist roster for that "
            "vertical (~14&ndash;30 specialists), all specialist "
            "reviewers, all bundle-scoped domain-native tools, "
            "connectors, frameworks, and artifact templates. "
            "99.5% uptime. Standard support.",
            "<b>Business</b>: <i>Two or three vertical bundles</i>, "
            "customer's choice. Stacked specialist rosters across the "
            "selected verticals. All bundle-scoped tools and "
            "connectors. 99.9% uptime. Priority support. "
            "Firm-knowledge auto-ingest. Multi-vertical reviewer "
            "routing.",
            "<b>Enterprise</b>: <i>All eight vertical bundles</i>. "
            "Dedicated tenant. Ethical walls. Region pinning. "
            "Jurisdiction retention. Custom reviewer overrides. "
            "Custom prompt overrides. 99.95% uptime. Named CSM. "
            "SAML/SSO + SCIM.",
            "<b>Vertical-pick widget</b> visible on the Starter and "
            "Business columns: a small dropdown / pill row showing "
            "the eight verticals so buyers immediately understand "
            "they are picking, not paying for everything.",
            "<b>Per-column &ldquo;Talk to Sales&rdquo; CTA</b> for "
            "lead routing by tier.",
            "<b>Footnote</b> linking to /legal/support-and-service-"
            "level-terms for the SLA detail.",
        ],
        remove=[
            "Empty &ldquo;Talk to Sales&rdquo;-only layout.",
        ],
        components=[
            "<b>NEW</b> · Tier comparison table (three columns, "
            "feature rows, per-column CTA).",
        ],
        assets=[
            "Tier feature checklist — request final per-tier "
            "feature breakdown from brief author.",
        ],
        acceptance=[
            "Three tier columns present.",
            "Bundle scoping made explicit on Starter and Business "
            "(vertical-pick widget visible).",
            "No copy implies a single buyer receives all 195 "
            "specialists.",
            "No dollar amounts shown.",
            "Per-tier CTAs route correctly.",
            "Link to SLA terms visible.",
        ],
        open_items=[
            "Final feature inclusion list per tier — brief author "
            "to confirm.",
        ],
    ))

    story.append(PageBreak())

    # ============================================================
    # SECTION 20 — STORY
    # ============================================================
    story.extend(section_heading("20", "Story  ·  /company/story"))

    story.extend(page_brief(
        slug="Our Story",
        url="https://www.cyrenza.com/company/story",
        status="LIGHT COPY FIXES",
        hero_current=(
            "&ldquo;Our Story&rdquo; / mid-market expertise-gap "
            "narrative across 8 sections (Observation → Bigger "
            "Picture)."
        ),
        hero_new=(
            "<b>Hero stays.</b> Three additions to the body."
        ),
        keep=[
            "All eight existing narrative sections — the Observation → "
            "Hypothesis → Approach → How It Actually Works → What "
            "Specialization Actually Means → Relationship Between AI "
            "and Judgment → Where We Are Now → Bigger Picture flow "
            "is sound.",
        ],
        change=[
            "Replace the &ldquo;80 specialized agents across 8 "
            "verticals&rdquo; line in the Approach section with the "
            "new pair-based phrasing (without a count).",
            "Replace the placeholder &ldquo;Working now&hellip;&rdquo; "
            "string if it appears.",
        ],
        add=[
            "<b>Founder name and founding date.</b> The page is "
            "currently anonymous — add &ldquo;Founded by [name] in "
            "[year].&rdquo;",
            "<b>Geography.</b> Where the company operates from "
            "(Cape Town, London, etc.).",
            "<b>Optional</b>: investor or advisor backing if any are "
            "named publicly.",
        ],
        remove=[
            "&ldquo;Working now&hellip;&rdquo; placeholder.",
            "Agent-count line.",
        ],
        components=["No new components."],
        assets=[
            "Founder name + headshot.",
            "Geography + optional founding-team headshots.",
        ],
        acceptance=[
            "Founder, year, geography all present.",
            "No placeholder copy.",
            "Pair-based language in the Approach section.",
        ],
    ))

    # ============================================================
    # SECTION 21 — ABOUT
    # ============================================================
    story.extend(section_heading("21", "About  ·  /company/about"))

    story.extend(page_brief(
        slug="About",
        url="https://www.cyrenza.com/company/about",
        status="DECISION: KILL OR REPURPOSE",
        hero_current=(
            "&ldquo;AI Knowledge Workers for the enterprises that need "
            "them most&rdquo; / &ldquo;Eighty domain specialists across "
            "eight industries&hellip;&rdquo; — content largely overlaps "
            "with /company/story."
        ),
        hero_new=(
            "<b>DECISION REQUIRED.</b> Today /company/about and "
            "/company/story repeat each other. Two paths:<br/>"
            "<b>(A) Kill /company/about</b> and 301 to /company/story. "
            "Cleanest. The Story page tells the company narrative.<br/>"
            "<b>(B) Repurpose</b> /company/about as a real "
            "<b>Leadership &amp; Team</b> page — photos, names, roles, "
            "office locations."
        ),
        keep=[
            "Decision-dependent.",
        ],
        change=[
            "Decision-dependent.",
        ],
        add=[
            "If (B): leadership headshots and bios; office locations; "
            "open roles teaser linking to careers (if a careers page "
            "exists).",
        ],
        remove=[
            "If (A): the entire page.",
            "Either way: the &ldquo;Eighty domain specialists&rdquo; "
            "count.",
        ],
        components=[
            "If (B): leadership card grid.",
        ],
        assets=[
            "If (B): headshots, bios, office addresses.",
        ],
        acceptance=[
            "Decision (A) or (B) recorded.",
            "If (A): 301 redirect from /company/about to /company/story.",
            "If (B): real content shipped, not placeholder.",
        ],
        open_items=[
            "Kill or repurpose /company/about — brief author decision.",
        ],
    ))

    story.append(PageBreak())

    # ============================================================
    # SECTION 22 — LEGAL HUB
    # ============================================================
    story.extend(section_heading("22", "Legal hub  ·  /legal and 11 sub-pages"))

    story.append(Paragraph(
        "The legal hub is the strongest non-product asset on the site. "
        "Every legal sub-page — Privacy, DPA, Security Addendum, "
        "Platform Agreement, AUP, SLA, Data Transfers, AI Policy, "
        "Subprocessors, Cookies, Law Enforcement Requests — reads as "
        "substantive and Cyrenza-specific, not boilerplate. <b>Make "
        "no copy changes.</b> The directives below are about hygiene "
        "and integration with the marketing surface.",
        STYLES["Body"]))

    story.append(Paragraph("Hygiene checklist", STYLES["H3"]))
    story.extend(bullets([
        "<b>Last-updated dates</b> on every legal document. They are "
        "all currently dated <b>February 22–23, 2026</b>. Review on "
        "a quarterly cadence and update where contents change. If a "
        "document has not been substantively reviewed in the last "
        "12 months, schedule a counsel review.",
        "<b>Subprocessor list</b> on /legal/subprocessors must remain "
        "current. Today it lists GCP, Stripe, Auth0 (Okta), Google "
        "Vertex, OpenAI, Anthropic, xAI, PagerDuty. Add or remove "
        "providers as they change. The Models page (Section 08) "
        "must remain consistent with this list.",
        "<b>SLA tier names</b> (Starter / Business / Enterprise) on "
        "/legal/support-and-service-level-terms must match the "
        "/pricing page (Section 19). If one changes, update both.",
        "<b>&ldquo;No training on Customer Data&rdquo; clause</b> "
        "from the DPA must be surfaced on /security and /platform/"
        "firm-knowledge — keep all three consistent.",
        "<b>Footer link to /legal</b> on every page — not just the "
        "homepage.",
    ]))

    story.append(Paragraph("Acceptance", STYLES["H3"]))
    story.extend(bullets([
        "Every legal sub-page renders with a visible last-updated date.",
        "Footer on every site page links to /legal.",
        "Subprocessor list mirrored to the Models page.",
        "SLA tier names mirrored to the Pricing page.",
        "&ldquo;No training on Customer Data&rdquo; visible on three "
        "specific pages: /security, /platform/firm-knowledge, /legal/"
        "ai-policy.",
    ]))

    story.append(PageBreak())

    # ============================================================
    # SECTION 23 — CROSS-PAGE ASSET LIST
    # ============================================================
    story.extend(section_heading("23", "Cross-page asset list"))

    story.append(Paragraph(
        "Consolidated list of net-new assets the rebuild requires. "
        "Owners and dates are placeholders to be assigned in the "
        "first frontend planning session.",
        STYLES["Body"]))

    story.append(heading_table(
        ["Asset", "Used on", "Status / owner"],
        [
            ["90-second demo video — one specialist building one "
             "deliverable end-to-end with provenance click-through",
             "Homepage, every solutions page, Artifacts page",
             "TBD — Open Decision #03 (which pair)"],
            ["Pair-rotation hero copy (5–7 specialist→deliverable lines)",
             "Homepage",
             "TBD — Open Decision #02"],
            ["Industry-tile taglines (8 lines, one per vertical)",
             "Homepage industry picker",
             "Request from brief author"],
            ["Three rendered artifact screenshots (credit memo, "
             "contract redline, CMA) with markers visible",
             "Artifacts page",
             "Coordinate with backend team to generate from real "
             "outputs"],
            ["Pair card content per specialist (~200 cards)",
             "Workforce page",
             "Source-of-truth: backend agent YAML files. Pull and "
             "format."],
            ["Iconography — six citation marker icons",
             "Artifacts page, Sessions page, Solutions pages",
             "Design"],
            ["Iconography — unique-controls (six icons)",
             "Trust page, Homepage trust strip",
             "Design"],
            ["Connector logos (QuickBooks, Clio, GA4, HubSpot, "
             "BambooHR, etc.)",
             "Sources page, Solutions pages",
             "Coordinate brand permissions"],
            ["Domain-native data provider logos (Capital IQ, Westlaw, "
             "CoStar)",
             "Sources page, Solutions pages",
             "Use under each provider's brand guidelines"],
            ["Provider logos (Anthropic, OpenAI, Google)",
             "Models page, Subprocessors page",
             "Per provider brand guidelines"],
            ["Compounding-moat illustration",
             "Firm Knowledge page",
             "Design"],
            ["Tenant-isolation diagram",
             "Firm Knowledge page, Trust page",
             "Design"],
            ["Founder headshot + bio",
             "Story page, About page (if repurposed)",
             "Brief author"],
        ],
        col_widths=[FRAME_W * 0.42, FRAME_W * 0.36, FRAME_W * 0.22],
    ))

    story.append(PageBreak())

    # ============================================================
    # SECTION 24 — OPEN DECISIONS LOG
    # ============================================================
    story.extend(section_heading("24", "Open decisions log"))

    story.append(Paragraph(
        "These items block specific page work. Frontend should not "
        "ship the dependent pages until each is resolved. Owner field "
        "to be filled in by leadership.",
        STYLES["Body"]))

    story.append(heading_table(
        ["#", "Decision", "Blocks"],
        [
            ["01",
             "Knowledge Worker vs Specialist nomenclature. (Strategy "
             "PDF Open Decision #01.)",
             "Top-nav rename · /knowledge-workers URL · header copy "
             "across the site"],
            ["02",
             "Which 5–8 marquee pairs lead the homepage rotation. "
             "(Strategy PDF Open Decision #02.)",
             "Homepage hero implementation"],
            ["03",
             "Which single pair gets the 90-second demo video. "
             "(Strategy PDF Open Decision #03.)",
             "Homepage video block · Artifacts page video · Solutions "
             "page videos"],
            ["04",
             "SOC 2 Type II / ISO 27001 / FedRAMP — what we have, "
             "what we are pursuing, on what timeline. (Strategy PDF "
             "Open Decision #04.)",
             "Trust page certification copy"],
            ["05",
             "First vertical to lead with in outbound and conferences. "
             "(Strategy PDF Open Decision #05.)",
             "Homepage industry-picker order, solutions-page priority"],
            ["06",
             "Sources vs Integrations — merge or differentiate.",
             "Sections 06 and 07 of this brief"],
            ["07",
             "Real-estate URL parallelism — rename to "
             "/solutions/residential-real-estate, or fold both into "
             "/solutions/real-estate.",
             "Section 13 of this brief"],
            ["08",
             "Trust page name — keep /security or rename to /trust.",
             "Section 18 of this brief"],
            ["09",
             "Kill /company/about (301 to /company/story) or "
             "repurpose as Leadership &amp; Team page.",
             "Section 21 of this brief"],
            ["10",
             "Final per-tier feature inclusion list for /pricing.",
             "Section 19 of this brief"],
        ],
        col_widths=[FRAME_W * 0.07, FRAME_W * 0.55, FRAME_W * 0.38],
    ))

    story.append(PageBreak())

    # ============================================================
    # SECTION 25 — DEFINITION OF DONE
    # ============================================================
    story.extend(section_heading("25", "Definition of done"))

    story.append(Paragraph(
        "A page is &ldquo;done&rdquo; when every box below is "
        "checked. Frontend should treat each page as a single "
        "deliverable that does not ship piecemeal.",
        STYLES["Body"]))

    story.append(Paragraph("Per-page checklist", STYLES["H3"]))
    story.extend(bullets([
        "STATUS milestone hit (Major rebuild · Moderate update · etc.).",
        "Hero copy ships exactly as specified in the brief, or with "
        "a written deviation approved by brief author.",
        "Pair rule honoured — every specialist named with its "
        "deliverable, every deliverable named with its specialist.",
        "All counts retired (no &ldquo;80&rdquo;, no &ldquo;10 per "
        "industry&rdquo;) unless explicitly required by the page brief.",
        "&ldquo;Not adapted, engineered&rdquo; phrase removed from "
        "footer and body.",
        "Two-CTA convention applied (Talk to Sales primary).",
        "Lighthouse mobile: ≥90 performance, ≥95 accessibility.",
        "All copy reviewed against the strategy PDF.",
        "Open items, if any, listed and assigned an owner.",
        "Live URL behaviour: previous URL 301-redirects to new where "
        "URL changed (Encyclopedia → Firm Knowledge, Knowledge "
        "Workers → Workforce, etc.).",
    ]))

    story.append(Paragraph("Site-wide checklist", STYLES["H3"]))
    story.extend(bullets([
        "Top navigation reflects rename decisions (or holds, per "
        "Open Decisions log).",
        "Footer links to /legal on every page.",
        "Footer copyright reads © 2026 Cyrenza AI.",
        "All eight solutions page heroes verbatim.",
        "Subprocessor list, SLA tier names, and AI-policy claims "
        "consistent across legal hub and marketing pages.",
        "No &ldquo;Working now&hellip;&rdquo; placeholder copy "
        "anywhere on the site.",
    ]))

    story.append(Spacer(1, 14))
    story.append(hr(thickness=0.6, color=ACCENT, before=0, after=12))
    story.append(Paragraph("End of brief", STYLES["Footer"]))

    doc.build(story)


if __name__ == "__main__":
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else \
        "/Users/tumelorampai/Cyrenza-Backend-v4/" \
        "Cyrenza_Frontend_Implementation_Brief_v1.1.pdf"
    build(out)
    print(f"wrote: {out}")
