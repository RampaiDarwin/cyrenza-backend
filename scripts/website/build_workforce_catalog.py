"""
Cyrenza Workforce Catalog — comprehensive specialist-and-deliverable
catalog for the 160 customer-facing agents across 8 vertical bundles.

Pulls metadata directly from cyrenza/agents/definitions/*.yaml and
cyrenza/tools/artifact_synthesis/catalog/*.yaml so the catalog stays
in lockstep with what is actually shipped.
"""
from __future__ import annotations

import os
import re
from datetime import date
from pathlib import Path

import yaml
from reportlab.lib.colors import HexColor, white
from reportlab.lib.enums import TA_JUSTIFY, TA_LEFT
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

# --- Repo paths --------------------------------------------------------
REPO = Path("/Users/tumelorampai/Cyrenza-Backend-v4")
AGENT_ROOT = REPO / "cyrenza" / "agents" / "definitions"
CATALOG_ROOT = REPO / "cyrenza" / "tools" / "artifact_synthesis" / "catalog"

VERTICALS = [
    ("legal", "Legal"),
    ("finance", "Finance"),
    ("insurance", "Insurance"),
    ("commercial_real_estate", "Commercial Real Estate"),
    ("residential_real_estate", "Residential Real Estate"),
    ("consulting", "Consulting"),
    ("marketing", "Marketing"),
    ("business", "Business Operations"),
]


# --- Typography --------------------------------------------------------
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


NAVY      = HexColor("#0A1F44")
INK       = HexColor("#1A1A1A")
SLATE     = HexColor("#3C3C3C")
MID_GREY  = HexColor("#6B6B6B")
RULE_GREY = HexColor("#CCCCCC")
ACCENT    = HexColor("#9B7B2E")
PALE_BG   = HexColor("#F5F2EC")
PANEL_BG  = HexColor("#FAFAF7")
TABLE_HDR = HexColor("#0A1F44")
TABLE_ALT = HexColor("#F5F5F5")
ARCH_BG   = HexColor("#EAF1F8")  # archetype pill bg


PAGE_W, PAGE_H = LETTER
M_LEFT   = 0.95 * inch
M_RIGHT  = 0.95 * inch
M_TOP    = 1.05 * inch
M_BOT    = 1.00 * inch
FRAME_W  = PAGE_W - M_LEFT - M_RIGHT
FRAME_H  = PAGE_H - M_TOP - M_BOT


def make_styles():
    base = getSampleStyleSheet()
    s = {}
    s["CoverTitle"] = ParagraphStyle(
        "CoverTitle", parent=base["Title"],
        fontName=DISPLAY_FONT, fontSize=32, leading=38,
        textColor=NAVY, alignment=TA_LEFT, spaceAfter=10)
    s["CoverSubtitle"] = ParagraphStyle(
        "CoverSubtitle", parent=base["Normal"],
        fontName=BODY_FONT, fontSize=13, leading=18,
        textColor=SLATE, alignment=TA_LEFT, spaceAfter=4)
    s["CoverEyebrow"] = ParagraphStyle(
        "CoverEyebrow", parent=base["Normal"],
        fontName=BODY_BOLD, fontSize=10, leading=12,
        textColor=ACCENT, alignment=TA_LEFT, spaceAfter=20)
    s["CoverMeta"] = ParagraphStyle(
        "CoverMeta", parent=base["Normal"],
        fontName=BODY_FONT, fontSize=9.5, leading=14,
        textColor=MID_GREY, alignment=TA_LEFT)
    s["TocTitle"] = ParagraphStyle(
        "TocTitle", parent=base["Heading1"],
        fontName=DISPLAY_FONT, fontSize=22, leading=26,
        textColor=NAVY, alignment=TA_LEFT, spaceAfter=18)
    s["TocItem"] = ParagraphStyle(
        "TocItem", parent=base["Normal"],
        fontName=BODY_FONT, fontSize=10.5, leading=18,
        textColor=INK, alignment=TA_LEFT)
    s["H1"] = ParagraphStyle(
        "H1", parent=base["Heading1"],
        fontName=DISPLAY_FONT, fontSize=20, leading=26,
        textColor=NAVY, alignment=TA_LEFT,
        spaceBefore=4, spaceAfter=10)
    s["Eyebrow"] = ParagraphStyle(
        "Eyebrow", parent=base["Normal"],
        fontName=BODY_BOLD, fontSize=8.5, leading=10,
        textColor=ACCENT, alignment=TA_LEFT, spaceAfter=4)
    s["H2"] = ParagraphStyle(
        "H2", parent=base["Heading2"],
        fontName=DISPLAY_FONT, fontSize=14, leading=18,
        textColor=NAVY, alignment=TA_LEFT,
        spaceBefore=14, spaceAfter=6)
    s["H3"] = ParagraphStyle(
        "H3", parent=base["Heading3"],
        fontName=BODY_BOLD, fontSize=10.5, leading=14,
        textColor=INK, alignment=TA_LEFT,
        spaceBefore=10, spaceAfter=3)
    s["Body"] = ParagraphStyle(
        "Body", parent=base["BodyText"],
        fontName=BODY_FONT, fontSize=10, leading=14,
        textColor=INK, alignment=TA_JUSTIFY,
        spaceBefore=0, spaceAfter=6)
    s["BodyTight"] = ParagraphStyle(
        "BodyTight", parent=base["BodyText"],
        fontName=BODY_FONT, fontSize=9.5, leading=13,
        textColor=INK, alignment=TA_LEFT,
        spaceBefore=0, spaceAfter=4)
    s["Bullet"] = ParagraphStyle(
        "Bullet", parent=base["BodyText"],
        fontName=BODY_FONT, fontSize=10, leading=14,
        textColor=INK, alignment=TA_LEFT,
        leftIndent=14, bulletIndent=2, spaceAfter=2)
    s["TableCell"] = ParagraphStyle(
        "TableCell", parent=base["BodyText"],
        fontName=BODY_FONT, fontSize=9, leading=12,
        textColor=INK, alignment=TA_LEFT)
    s["TableCellSm"] = ParagraphStyle(
        "TableCellSm", parent=base["BodyText"],
        fontName=BODY_FONT, fontSize=8.5, leading=11,
        textColor=INK, alignment=TA_LEFT)
    s["TableCellMono"] = ParagraphStyle(
        "TableCellMono", parent=base["BodyText"],
        fontName="Courier", fontSize=8, leading=10,
        textColor=SLATE, alignment=TA_LEFT)
    s["TableHead"] = ParagraphStyle(
        "TableHead", parent=base["BodyText"],
        fontName=BODY_BOLD, fontSize=9, leading=11,
        textColor=white, alignment=TA_LEFT)
    s["BundleStat"] = ParagraphStyle(
        "BundleStat", parent=base["Normal"],
        fontName=DISPLAY_FONT, fontSize=24, leading=28,
        textColor=NAVY, alignment=TA_LEFT, spaceAfter=2)
    s["BundleStatLabel"] = ParagraphStyle(
        "BundleStatLabel", parent=base["Normal"],
        fontName=BODY_FONT, fontSize=8.5, leading=10,
        textColor=MID_GREY, alignment=TA_LEFT, spaceAfter=4)
    s["AgentName"] = ParagraphStyle(
        "AgentName", parent=base["Normal"],
        fontName=BODY_BOLD, fontSize=10.5, leading=13,
        textColor=NAVY, alignment=TA_LEFT, spaceAfter=2)
    s["AgentID"] = ParagraphStyle(
        "AgentID", parent=base["Normal"],
        fontName="Courier", fontSize=8, leading=10,
        textColor=MID_GREY, alignment=TA_LEFT, spaceAfter=2)
    s["AgentDesc"] = ParagraphStyle(
        "AgentDesc", parent=base["Normal"],
        fontName=BODY_FONT, fontSize=9, leading=12,
        textColor=INK, alignment=TA_LEFT, spaceAfter=3)
    s["AgentMeta"] = ParagraphStyle(
        "AgentMeta", parent=base["Normal"],
        fontName=BODY_FONT, fontSize=8, leading=10,
        textColor=MID_GREY, alignment=TA_LEFT, spaceAfter=1)
    s["Footer"] = ParagraphStyle(
        "Footer", parent=base["Normal"],
        fontName=BODY_FONT, fontSize=8, leading=10,
        textColor=MID_GREY, alignment=TA_LEFT)
    return s


STYLES = make_styles()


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
                       "Cyrenza Workforce Catalog")
    canvas_.setFont(BODY_BOLD, 8.5)
    canvas_.setFillColor(ACCENT)
    canvas_.drawRightString(PAGE_W - M_RIGHT, PAGE_H - 0.55 * inch,
                            "INTERNAL  ·  REFERENCE")
    canvas_.setStrokeColor(RULE_GREY)
    canvas_.setLineWidth(0.4)
    canvas_.line(M_LEFT, PAGE_H - 0.65 * inch,
                 PAGE_W - M_RIGHT, PAGE_H - 0.65 * inch)
    canvas_.setFont(BODY_FONT, 8)
    canvas_.setFillColor(MID_GREY)
    canvas_.drawString(M_LEFT, 0.55 * inch,
                       "v1.0  ·  May 2026  ·  Pairs with: How We Sell Cyrenza v1.1 + Frontend Brief v1.1")
    canvas_.drawRightString(PAGE_W - M_RIGHT, 0.55 * inch, f"{doc.page}")
    canvas_.restoreState()


def hr(width_pts=None, color=RULE_GREY, thickness=0.4, before=4, after=8):
    return HRFlowable(width=width_pts or "100%", thickness=thickness,
                      color=color, spaceBefore=before, spaceAfter=after,
                      lineCap="round")


def section_heading(eyebrow, h1):
    return [
        Paragraph(eyebrow.upper(), STYLES["Eyebrow"]),
        Paragraph(h1, STYLES["H1"]),
        hr(thickness=0.6, color=ACCENT, before=0, after=12),
    ]


def heading_table(headers, rows, col_widths=None,
                  header_style="TableHead",
                  cell_style="TableCell",
                  zebra=True):
    table_rows = [[Paragraph(h, STYLES[header_style]) for h in headers]]
    for r in rows:
        table_rows.append([Paragraph(str(c), STYLES[cell_style]) for c in r])
    cw = col_widths or [FRAME_W / len(headers)] * len(headers)
    t = Table(table_rows, colWidths=cw, hAlign="LEFT", repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), TABLE_HDR),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if zebra:
        style.append(("ROWBACKGROUNDS", (0, 1), (-1, -1),
                      [white, TABLE_ALT]))
    t.setStyle(TableStyle(style))
    return t


# --- Data loaders ------------------------------------------------------
def load_agents_for(vertical: str) -> list[dict]:
    out = []
    for f in sorted((AGENT_ROOT / vertical).glob("*.yaml")):
        try:
            data = yaml.safe_load(f.read_text())
            if not isinstance(data, dict):
                continue
            if data.get("status") and data.get("status") != "active":
                # only ship active agents in the catalog
                continue
            out.append({
                "agent_id": data.get("agent_id", f.stem),
                "name": clean_name(data.get("name", data.get("agent_id", f.stem))),
                "industry": data.get("industry", vertical),
                "archetype": data.get("archetype", ""),
                "description": short_description(data.get("description", "")),
                "tools": data.get("tools", []) or [],
                "tags": data.get("tags", []) or [],
                # NEW: declared produces list (Issue 1 fix). Falls back
                # to empty list, in which case the heuristic kicks in.
                "produces": data.get("produces", []) or [],
            })
        except yaml.YAMLError:
            # skip unparseable
            continue
    return out


def clean_name(n: str) -> str:
    """Strip the redundant 'Cyrenza ... Agent' wrapper for catalog display."""
    n = re.sub(r"^Cyrenza\s+", "", n).strip()
    n = re.sub(r"\s*Agent$", "", n).strip()
    return n


def short_description(d: str, max_len: int = 200) -> str:
    """Trim the often-long description to a one-liner."""
    if not d:
        return ""
    d = re.sub(r"\s+", " ", d).strip()
    # Often the description is "X + Y + Z" style; take up to first
    # period or up to max_len.
    period = d.find(". ")
    if 0 < period < max_len:
        return d[: period + 1]
    if len(d) <= max_len:
        return d
    cut = d.rfind(", ", 0, max_len)
    if cut == -1:
        cut = d.rfind(" ", 0, max_len)
    if cut == -1:
        cut = max_len
    return d[:cut].rstrip(", ") + "…"


def load_catalog_for(vertical: str) -> dict:
    f = CATALOG_ROOT / f"{vertical}.yaml"
    if not f.exists():
        return {"document_types": [], "description": "", "sub_domains": []}
    data = yaml.safe_load(f.read_text())
    return data or {}


def humanise(s: str) -> str:
    return s.replace("_", " ").replace("-", " ")


def archetype_label(arch: str) -> str:
    return arch.replace("_", " ").title() if arch else "—"


# --- Pair derivation ---------------------------------------------------
TOOL_TO_LABEL = {
    "create_artifact": None,  # implicit
    "rag_query": None,
    "vault_search": None,
    "vault_fetch_file": None,
    "vault_fetch_chunks": None,
    "vault_fetch_folder": None,
    "vault_analyze_folder": None,
    "vault_analyze_corpus": None,
    "document_extract": None,
    "delegate_to_agent": None,
    "remember": None,
    "firm_knowledge_check": None,
    "tool_audit": None,
    "chart_generator": None,
    "calculator": None,
    "web_search": "Web Search",
    "web_fetch": "Web Fetch",
    "capiq_query": "Capital IQ",
    "westlaw_query": "Westlaw",
    "costar_query": "CoStar",
    "batch_process": "Batch IDP",
    "create_watcher": "Watchers",
}


def headline_tools(tools: list) -> list[str]:
    """Return the buyer-relevant tools for the agent — the
    domain-native data tools and external sources, not the platform
    primitives. Handles both string and dict tool entries."""
    out = []
    for t in tools or []:
        if isinstance(t, dict):
            # Tool entry can be a config dict — pull the name field
            tname = t.get("name") or t.get("tool") or t.get("id")
        else:
            tname = t
        if not tname:
            continue
        label = TOOL_TO_LABEL.get(str(tname))
        if label:
            out.append(label)
    return out


def derive_deliverables(agent: dict, catalog_types: list[dict],
                        max_pairs: int = 3) -> tuple[list[str], str]:
    """Return (deliverable names list, source label).

    If the agent's YAML declares a `produces:` list, use that as the
    authoritative answer and return source='declared'. Otherwise fall
    back to the historical string-overlap heuristic, returning
    source='heuristic'. The Workforce Catalog labels which source
    each row came from, so reviewers can prioritise heuristic rows
    for curation.
    """
    declared = agent.get("produces") or []

    # Build an artifact_id → display name lookup from the catalog.
    name_by_id: dict[str, str] = {}
    for c in catalog_types:
        cid = str(c.get("id", "")).lower()
        cname = c.get("name") or humanise(cid)
        if cid:
            name_by_id[cid] = cname

    if declared:
        out: list[str] = []
        seen: set[str] = set()
        for aid in declared:
            aid_lc = str(aid).lower()
            if aid_lc in seen:
                continue
            seen.add(aid_lc)
            # Prefer the catalog's display name; fall back to a
            # humanised version of the id when the artifact is
            # cross-vertical (and so absent from this catalog).
            out.append(name_by_id.get(aid_lc, humanise(aid_lc).title()))
            if len(out) >= max_pairs:
                break
        return out, "declared"

    # --- heuristic fallback (legacy path) ---
    aid = agent["agent_id"].lower()
    name_lc = agent["name"].lower()
    tags_lc = [str(t).lower() for t in agent.get("tags", [])]

    tokens = set()
    for s in [aid, name_lc] + tags_lc:
        for tok in re.split(r"[_\-\s]+", s):
            if len(tok) >= 3 and tok not in {"and", "the", "for", "agent",
                                              "ops", "research"}:
                tokens.add(tok)

    scored: list[tuple[float, dict]] = []
    for c in catalog_types:
        cid = str(c.get("id", "")).lower()
        cname = str(c.get("name", "")).lower()
        ctok = set(re.split(r"[_\-\s]+", cid)) | \
               set(re.split(r"[_\-\s]+", cname))
        ctok = {t for t in ctok if len(t) >= 3}
        overlap = tokens & ctok
        if not overlap:
            continue
        score = len(overlap) + (0.5 if cid in aid else 0)
        scored.append((score, c))

    scored.sort(key=lambda x: -x[0])
    seen = set()
    out = []
    for _, c in scored:
        nm = c.get("name") or humanise(str(c.get("id", "")))
        if nm in seen:
            continue
        seen.add(nm)
        out.append(nm)
        if len(out) >= max_pairs:
            break
    return out, ("heuristic" if out else "none")


# --- Build -------------------------------------------------------------
def build(output_path: str):
    doc = BaseDocTemplate(
        output_path, pagesize=LETTER,
        leftMargin=M_LEFT, rightMargin=M_RIGHT,
        topMargin=M_TOP, bottomMargin=M_BOT,
        title="Cyrenza Workforce Catalog",
        author="Cyrenza",
        subject="Comprehensive specialist + deliverable catalog "
                "for the 160 customer-facing agents")

    cover_frame = Frame(M_LEFT, M_BOT, FRAME_W, FRAME_H, id="cover")
    body_frame = Frame(M_LEFT, M_BOT, FRAME_W, FRAME_H, id="body")
    doc.addPageTemplates([
        PageTemplate(id="Cover", frames=cover_frame, onPage=cover_page),
        PageTemplate(id="Content", frames=body_frame, onPage=content_page),
    ])

    story = []

    # ---- Cover ------------------------------------------------------
    story.append(Spacer(1, 2.2 * inch))
    story.append(Paragraph("INTERNAL  ·  REFERENCE",
                           STYLES["CoverEyebrow"]))
    story.append(Paragraph("Cyrenza Workforce Catalog",
                           STYLES["CoverTitle"]))
    story.append(Spacer(1, 14))
    story.append(Paragraph(
        "The complete specialist + deliverable inventory across the "
        "eight vertical bundles.",
        STYLES["CoverSubtitle"]))
    story.append(Paragraph(
        "Pairs with: <b>How We Sell Cyrenza v1.1</b> + "
        "<b>Frontend Implementation Brief v1.1</b>",
        STYLES["CoverSubtitle"]))
    story.append(Spacer(1, 1.8 * inch))
    story.append(hr(width_pts=3.5 * inch, color=ACCENT,
                    thickness=1.0, before=0, after=14))
    story.append(Paragraph("Version 1.0", STYLES["CoverMeta"]))
    story.append(Paragraph(date.today().strftime("%B %Y"),
                           STYLES["CoverMeta"]))
    story.append(Spacer(1, 0.06 * inch))
    story.append(Paragraph(
        "Generated from cyrenza/agents/definitions/*.yaml + "
        "cyrenza/tools/artifact_synthesis/catalog/*.yaml",
        STYLES["CoverMeta"]))
    story.append(Paragraph("Cyrenza  ·  Confidential — Internal Use Only",
                           STYLES["CoverMeta"]))

    story.append(NextPageTemplate("Content"))
    story.append(PageBreak())

    # ---- How to use -------------------------------------------------
    story.extend(section_heading("Document", "How to use this catalog"))
    story.append(Paragraph(
        "This is the canonical inventory of the Cyrenza workforce. "
        "Every active customer-facing specialist appears here, paired "
        "with the deliverables most likely to be produced from that "
        "specialist's archetype, domain, and tooling. Cross-reference "
        "uses:",
        STYLES["Body"]))
    story.append(Paragraph("Where this doc is referenced", STYLES["H3"]))
    story.append(Paragraph(
        "• <b>Strategy PDF v1.1, Sections 4 + 5 + 9</b> — pair "
        "examples and per-vertical bundle inventory.<br/>"
        "• <b>Frontend Brief v1.1, Section 17</b> — Workforce page "
        "pair-card source-of-truth.<br/>"
        "• <b>Frontend Brief v1.1, Sections 9–16</b> — Solutions-page "
        "pair-grid source-of-truth.",
        STYLES["Body"]))

    story.append(Paragraph("How to read each bundle section",
                           STYLES["H3"]))
    story.append(Paragraph(
        "Each of the eight vertical bundles is presented as:",
        STYLES["Body"]))
    story.append(Paragraph(
        "• <b>Bundle dashboard</b> — counts of specialists, "
        "deliverables, reviewers, and headline tools.<br/>"
        "• <b>Specialist roster</b> — every active specialist with "
        "agent_id, archetype, one-line description, headline tools, "
        "and likely deliverables.<br/>"
        "• <b>Deliverable catalog</b> — every artifact type the "
        "bundle ships, with audience and length band.<br/>"
        "• <b>Reviewers</b> — the vertical and archetype reviewers "
        "that audit this bundle's outputs.",
        STYLES["Body"]))

    story.append(Paragraph("Source of truth", STYLES["H3"]))
    story.append(Paragraph(
        "Each agent's deliverables come from the explicit "
        "<b><font face='Courier'>produces:</font></b> field in its "
        "YAML &mdash; not from runtime inference. The CI gate "
        "<i>tests/test_agent_produces_resolves.py</i> guarantees "
        "every entry in every <font face='Courier'>produces:</font> "
        "list resolves to a real <i>template_spec</i> on every "
        "build. A trailing &ldquo;<font color='#9B7B2E'>~</font>&rdquo; "
        "marker in the deliverables column flags any row that fell "
        "back to the legacy heuristic (which should be empty for the "
        "active roster as of this build).",
        STYLES["Body"]))
    story.append(Paragraph(
        "<b>Regenerate after any change to:</b> "
        "<i>cyrenza/agents/definitions/*.yaml</i> &middot; "
        "<i>cyrenza/tools/artifact_synthesis/catalog/*.yaml</i> &middot; "
        "<i>cyrenza/tools/artifact_synthesis/template_specs/*.yaml</i>. "
        "Run from repo root: <font face='Courier'>make website-docs</font>.",
        STYLES["Body"]))

    story.append(PageBreak())

    # ---- Pre-load all data and totals --------------------------------
    bundles = []
    for slug, label in VERTICALS:
        agents = load_agents_for(slug)
        catalog = load_catalog_for(slug)
        catalog_types = catalog.get("document_types", []) or []
        bundles.append({
            "slug": slug, "label": label,
            "agents": agents, "catalog": catalog,
            "doc_types": catalog_types,
        })

    total_agents = sum(len(b["agents"]) for b in bundles)
    total_artifacts = sum(len(b["doc_types"]) for b in bundles)

    # ---- Workforce-wide overview ------------------------------------
    story.extend(section_heading("Overview", "The Cyrenza workforce"))
    story.append(Paragraph(
        f"The catalog covers <b>{total_agents} customer-facing "
        f"specialists</b> across <b>8 vertical bundles</b>, producing "
        f"<b>{total_artifacts} distinct artifact types</b>, audited by "
        f"<b>35 specialist reviewers</b> (1 generic + 8 vertical + "
        f"26 archetype). Customers license one or more bundles; each "
        f"bundle's full roster is loaded into the customer's tenant.",
        STYLES["Body"]))

    overview_rows = []
    for b in bundles:
        overview_rows.append([
            f"<b>{b['label']}</b>",
            str(len(b["agents"])),
            str(len(b["doc_types"])),
            f"/solutions/{b['slug'].replace('_', '-')}",
        ])

    story.append(Paragraph("Bundle headline numbers", STYLES["H3"]))
    story.append(heading_table(
        ["Bundle", "Specialists", "Deliverables", "URL"],
        overview_rows,
        col_widths=[FRAME_W * 0.35, FRAME_W * 0.18,
                    FRAME_W * 0.18, FRAME_W * 0.29]))

    story.append(Spacer(1, 16))
    story.append(Paragraph(
        "<i>Counts are pulled live from the codebase. They will drift "
        "as agents and artifact types are added or retired — re-run "
        "the generator on each release to keep this catalog "
        "in lockstep with the production routes.</i>",
        STYLES["BodyTight"]))

    story.append(PageBreak())

    # ---- Per-bundle sections ----------------------------------------
    REVIEWERS_BY_VERTICAL = {
        "legal": [
            "reviewer_legal", "reviewer_legal_litigation",
            "reviewer_legal_ip", "reviewer_legal_regulatory",
            "reviewer_legal_transactional",
        ],
        "finance": [
            "reviewer_finance", "reviewer_finance_credit",
            "reviewer_finance_ma", "reviewer_finance_ecm_dcm",
            "reviewer_finance_research",
        ],
        "insurance": [
            "reviewer_insurance", "reviewer_insurance_p_c",
            "reviewer_insurance_l_h", "reviewer_insurance_claims",
            "reviewer_insurance_reinsurance",
        ],
        "commercial_real_estate": [
            "reviewer_commercial_real_estate",
            "reviewer_commercial_real_estate_underwriting",
            "reviewer_commercial_real_estate_debt",
            "reviewer_commercial_real_estate_asset_mgmt",
        ],
        "residential_real_estate": [
            "reviewer_residential_real_estate",
            "reviewer_residential_real_estate_listing",
            "reviewer_residential_real_estate_buyer_side",
            "reviewer_residential_real_estate_tx_coord",
        ],
        "consulting": [
            "reviewer_consulting", "reviewer_consulting_strategy",
            "reviewer_consulting_ops", "reviewer_consulting_digital",
        ],
        "marketing": [
            "reviewer_marketing", "reviewer_marketing_brand",
            "reviewer_marketing_performance",
        ],
        "business": [
            "reviewer_business", "reviewer_business_ops",
            "reviewer_business_finance_acct",
            "reviewer_business_hr_people",
        ],
    }

    section_num = 0
    for b in bundles:
        section_num += 1
        slug = b["slug"]
        label = b["label"]
        agents = b["agents"]
        doc_types = b["doc_types"]
        reviewers = REVIEWERS_BY_VERTICAL.get(slug, [])

        # ---- Bundle title page ----
        story.extend(section_heading(
            f"{section_num:02d}",
            f"{label} bundle"))

        # Bundle dashboard — four stat tiles
        # tile-style table
        stat_tiles = Table([[
            [Paragraph(f"<b>{len(agents)}</b>",
                       STYLES["BundleStat"]),
             Paragraph("specialists",
                       STYLES["BundleStatLabel"])],
            [Paragraph(f"<b>{len(doc_types)}</b>",
                       STYLES["BundleStat"]),
             Paragraph("deliverables",
                       STYLES["BundleStatLabel"])],
            [Paragraph(f"<b>{len(reviewers)}</b>",
                       STYLES["BundleStat"]),
             Paragraph("specialist reviewers",
                       STYLES["BundleStatLabel"])],
            [Paragraph(f"<b>/{slug.replace('_', '-')}</b>",
                       STYLES["BundleStatLabel"]),
             Paragraph("solutions URL",
                       STYLES["BundleStatLabel"])],
        ]], colWidths=[FRAME_W / 4] * 4, hAlign="LEFT")
        stat_tiles.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BOX", (0, 0), (-1, -1), 0.4, RULE_GREY),
            ("INNERGRID", (0, 0), (-1, -1), 0.4, RULE_GREY),
            ("LEFTPADDING", (0, 0), (-1, -1), 12),
            ("TOPPADDING", (0, 0), (-1, -1), 14),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 14),
        ]))
        story.append(stat_tiles)

        # Bundle description from catalog
        catalog_desc = b["catalog"].get("description", "")
        if catalog_desc:
            story.append(Spacer(1, 12))
            story.append(Paragraph(catalog_desc, STYLES["Body"]))

        sub_domains = b["catalog"].get("sub_domains") or []
        if sub_domains:
            sd = ", ".join(humanise(str(s)) for s in sub_domains)
            story.append(Paragraph(
                f"<b>Sub-domains:</b> {sd}", STYLES["BodyTight"]))

        # ---- Specialist roster ----
        story.append(Spacer(1, 14))
        story.append(Paragraph("Specialist roster", STYLES["H2"]))
        story.append(Paragraph(
            f"{len(agents)} active specialists in this bundle. Each is "
            "shown with its agent_id, archetype, one-line description, "
            "headline tools, and likely deliverables.",
            STYLES["BodyTight"]))

        roster_rows = []
        archetypes_seen = set()
        for a in agents:
            arch = archetype_label(a["archetype"])
            archetypes_seen.add(arch)
            tools_lbl = headline_tools(a["tools"])
            tools_text = ", ".join(tools_lbl) if tools_lbl else "—"
            deliverables, source = derive_deliverables(
                a, doc_types, max_pairs=3)
            if deliverables:
                del_text = " · ".join(deliverables)
                if source == "heuristic":
                    del_text += " <font color='#9B7B2E' size='7'>~</font>"
            else:
                del_text = "<i>(see deliverable catalog)</i>"
            roster_rows.append([
                Paragraph(
                    f"<b>{a['name']}</b><br/>"
                    f"<font color='#6B6B6B' size='7'>"
                    f"<i>{a['agent_id']}</i></font>",
                    STYLES["TableCellSm"]),
                Paragraph(arch, STYLES["TableCellSm"]),
                Paragraph(a["description"] or "—",
                          STYLES["TableCellSm"]),
                Paragraph(del_text, STYLES["TableCellSm"]),
                Paragraph(tools_text, STYLES["TableCellSm"]),
            ])

        roster_table = Table(
            [[Paragraph(h, STYLES["TableHead"]) for h in
              ["Specialist", "Archetype", "Focus",
               "Likely deliverables", "Domain tools"]]] + roster_rows,
            colWidths=[FRAME_W * 0.20, FRAME_W * 0.10,
                       FRAME_W * 0.34, FRAME_W * 0.22,
                       FRAME_W * 0.14],
            repeatRows=1, hAlign="LEFT")
        roster_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), TABLE_HDR),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1),
             [white, TABLE_ALT]),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(Spacer(1, 4))
        story.append(roster_table)

        # ---- Deliverable catalog ----
        story.append(PageBreak())
        story.append(Paragraph(
            f"{label} bundle &mdash; deliverable catalog",
            STYLES["H2"]))
        story.append(Paragraph(
            f"{len(doc_types)} artifact types ship in this bundle. "
            "Each row maps to one template_spec under "
            "<i>cyrenza/tools/artifact_synthesis/template_specs/</i>, "
            "and is exposed to specialists as a "
            "<i>create_artifact</i> artifact_type value.",
            STYLES["BodyTight"]))

        catalog_rows = []
        for c in doc_types:
            cid = str(c.get("id", ""))
            name = c.get("name") or humanise(cid)
            audience = humanise(str(c.get("default_audience",
                                          "—")))
            length_band = c.get("length_band", "")
            sections = c.get("typical_sections") or []
            sec_summary = "; ".join(sections[:4])
            if len(sections) > 4:
                sec_summary += f"; … +{len(sections) - 4} more"
            catalog_rows.append([
                Paragraph(f"<b>{name}</b>", STYLES["TableCellSm"]),
                Paragraph(f"<font face='Courier' size='7'>{cid}</font>",
                          STYLES["TableCellSm"]),
                Paragraph(audience, STYLES["TableCellSm"]),
                Paragraph(str(length_band) or "—",
                          STYLES["TableCellSm"]),
                Paragraph(sec_summary or "—",
                          STYLES["TableCellSm"]),
            ])

        catalog_table = Table(
            [[Paragraph(h, STYLES["TableHead"]) for h in
              ["Artifact", "id", "Audience", "Length",
               "Typical sections"]]] + catalog_rows,
            colWidths=[FRAME_W * 0.20, FRAME_W * 0.18,
                       FRAME_W * 0.12, FRAME_W * 0.10,
                       FRAME_W * 0.40],
            repeatRows=1, hAlign="LEFT")
        catalog_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), TABLE_HDR),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1),
             [white, TABLE_ALT]),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(Spacer(1, 4))
        story.append(catalog_table)

        # ---- Reviewers ----
        if reviewers:
            story.append(Spacer(1, 14))
            story.append(Paragraph(
                f"{label} bundle &mdash; reviewers",
                STYLES["H2"]))
            story.append(Paragraph(
                "Every artifact produced inside this bundle is "
                "audited by one of the following specialist reviewers "
                "(selected by archetype, falling back to the vertical "
                "reviewer, then to the generic reviewer).",
                STYLES["BodyTight"]))
            story.append(heading_table(
                ["Reviewer agent_id"],
                [[r] for r in reviewers],
                col_widths=[FRAME_W],
                cell_style="TableCellMono"))

        story.append(PageBreak())

    # ---- Footer note ------------------------------------------------
    story.extend(section_heading("End", "Generated artefact"))
    story.append(Paragraph(
        f"Generator: <i>/tmp/build_workforce_catalog.py</i><br/>"
        f"Sources: {AGENT_ROOT.relative_to(REPO)} + "
        f"{CATALOG_ROOT.relative_to(REPO)}<br/>"
        f"Generated: {date.today().isoformat()}<br/>"
        f"Active specialists: {total_agents}<br/>"
        f"Active artifact types: {total_artifacts}",
        STYLES["Body"]))
    story.append(Spacer(1, 16))
    story.append(hr(thickness=0.6, color=ACCENT, before=0, after=12))
    story.append(Paragraph("End of catalog", STYLES["Footer"]))

    doc.build(story)


if __name__ == "__main__":
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else \
        str(REPO / "Cyrenza_Workforce_Catalog_v1.1.pdf")
    build(out)
    print(f"wrote: {out}")
