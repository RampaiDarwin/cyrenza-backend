"""PPTXBuilder — presentation-grade .pptx generator.

Design
------
The builder produces a fully-branded slide deck ready for board or client
consumption. Every non-cover slide carries the tenant's logo, a footer
with company + section + page numbers, and optional speaker notes. Section
dividers mark transitions between top-level sections.

The builder is deliberately stateful: section/page tracking happens inside
the instance so the caller can walk through `add_cover → add_toc →
add_section_divider → add_content_slide × N` without threading counters
manually.

Inputs
------
- `branding` — dict with the tenant's visual identity (logo_url, colors,
  font_family, company_name, header/footer text, optional master_pptx_url).
- `master_bytes` — optional raw .pptx bytes to load as the base Presentation,
  preserving the tenant's own theme and layouts. If loading fails, we fall
  back to a default blank Presentation and log a warning.

Output
------
`to_bytes()` returns the binary .pptx payload the existing store_artifact
path writes to the vault.

Layouts
-------
- Cover + section dividers: blank layout, fully painted.
- Content slides: `slide_layouts[1]` (Title + Content) when available,
  otherwise blank.
- Chart / split / appendix slides: blank layout; positioning is explicit.

Speaker notes
-------------
Two input channels:
1. Structured — callers pass `notes=...` directly.
2. Embedded — `<!-- Note: ... -->` blocks stripped from `body_markdown` and
   concatenated into the notes text before the body is rendered.
"""

from __future__ import annotations

import io
import re
from datetime import date as _date
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# Markdown helpers (lifted from the original _create_pptx)
# ---------------------------------------------------------------------------

_INLINE = re.compile(
    r"(\*\*\*(.+?)\*\*\*)"
    r"|(\*\*(.+?)\*\*)"
    r"|(\*(.+?)\*)"
    r"|(`(.+?)`)"
    r"|(\[([^\]]+)\]\([^)]+\))"
)

# `<!-- Note: ... -->` blocks (greedy up to the closing `-->`)
_NOTE_COMMENT = re.compile(
    r"<!--\s*Note:\s*(.+?)\s*-->",
    re.DOTALL | re.IGNORECASE,
)

_PIPE_TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")


# ---------------------------------------------------------------------------
# Phase G.3 (2026-05-16) — OOXML primitive helpers.
# ---------------------------------------------------------------------------

# Drawing-ml namespace — every PPTX paragraph property element lives here.
_NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"


def _apply_bullet(paragraph: Any, *, level: int = 0) -> None:
    """Attach a proper OOXML bullet character to ``paragraph``.

    PPTX paragraphs carry their bullet rendering on a ``<a:pPr>`` element
    via ``<a:buChar char="•"/>`` (or other buN elements for numbered
    bullets). python-pptx exposes ``paragraph.level`` for indentation
    but does NOT expose a way to set the bullet character — without
    the buChar element, a paragraph either inherits the slide-master
    bullet (which is often non-existent on blank layouts) or shows no
    bullet at all. The pre-G.3 builder side-stepped this by prefixing
    the body text with ``"• "``, which got the marker visible but
    broke wrapping + indentation + made copy-paste leak the prefix.

    The bullet character is the Unicode U+2022 BULLET that Word and
    Office use by default. Level 0 → flush against the textbox left
    edge; level 1+ adds ~0.3" of indent per level. Word indents at
    0.3 / 0.5 / 0.75 / 1.0 — we follow a similar progression.
    """
    from lxml import etree

    p_pr = paragraph._pPr
    if p_pr is None:
        # _pPr is lazy; force creation via `paragraph.level` which
        # python-pptx populates the element under the hood.
        paragraph.level = level
        p_pr = paragraph._pPr
    else:
        # Set level explicitly so indent honours the caller's request.
        p_pr.set("lvl", str(level))

    # Drop any inherited buNone / buAutoNum so our buChar takes.
    for tag in ("buNone", "buAutoNum"):
        for child in p_pr.findall(f"{{{_NS_A}}}{tag}"):
            p_pr.remove(child)

    # buChar element. Element order inside pPr matters for OOXML
    # validation; insert at end which is safe for buN elements.
    bu_char_existing = p_pr.find(f"{{{_NS_A}}}buChar")
    if bu_char_existing is not None:
        p_pr.remove(bu_char_existing)
    bu_char = etree.SubElement(p_pr, f"{{{_NS_A}}}buChar")
    bu_char.set("char", "•")


def _table_set_text_to_shape(table: Any) -> None:
    """Phase G.3 — apply MSO_AUTO_SIZE.TEXT_TO_SHAPE to every cell so
    text doesn't clip when a cell carries a multi-line phrase.

    The previous builder allocated a fixed ``Inches(0.4) * nrows``
    table height and then crammed runs of arbitrary length inside
    each cell. Long phrases ("Comparable transactions in 2025-2026
    in the Sea Point market...") clipped at the cell border. By
    flipping every cell's text frame to TEXT_TO_SHAPE the cell grows
    to fit; combined with auto-fit on the table itself this gives
    each row the height it actually needs.
    """
    from pptx.enum.text import MSO_AUTO_SIZE

    try:
        for row in table.rows:
            for cell in row.cells:
                tf = cell.text_frame
                tf.word_wrap = True
                try:
                    tf.auto_size = MSO_AUTO_SIZE.TEXT_TO_SHAPE
                # rationale: auto-size is best-effort — some PPTX
                # renderers don't honour the attr, fall back to
                # word_wrap-only behavior.
                except Exception:
                    pass
    # rationale: table render best-effort; clipping is preferable to a
    # missing table.
    except Exception:
        return


def strip_notes_from_body(body: str) -> tuple[str, str]:
    """Extract `<!-- Note: ... -->` blocks out of a markdown body.

    Returns (cleaned_body, concatenated_notes). Multiple notes in one body
    are joined with newlines. The body is returned with the comment markers
    removed and surrounding whitespace collapsed.
    """
    if not body:
        return "", ""
    notes = [m.group(1).strip() for m in _NOTE_COMMENT.finditer(body)]
    cleaned = _NOTE_COMMENT.sub("", body).strip()
    # Collapse any double-blank lines produced by note removal.
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned, "\n".join(n for n in notes if n)


def merge_notes(*parts: str) -> str:
    """Join several notes strings with a blank line, dropping empties."""
    return "\n\n".join(p.strip() for p in parts if p and p.strip())


# ---------------------------------------------------------------------------
# PPTXBuilder
# ---------------------------------------------------------------------------


class PPTXBuilder:
    """Build a branded .pptx deck section-by-section.

    Typical flow:
        b = PPTXBuilder(branding)
        b.add_cover("Investment Memorandum — Project Atlas")
        b.add_toc(["Exec Summary", "Thesis", "Financials", ...])
        for i, s in enumerate(sections, 1):
            b.add_section_divider(s["title"], i)
            b.add_content_slide(s["title"], s["content"], notes=s.get("notes",""))
        pptx_bytes = b.to_bytes()
    """

    # Class-level tenant-logo in-memory cache keyed by (tenant_id_or_empty, url).
    # Simple dict — per-process lifetime. Prevents refetching a tenant's logo
    # on every artifact within the same worker.
    _logo_cache: dict[str, bytes | None] = {}

    def __init__(
        self,
        branding: dict[str, Any] | None = None,
        *,
        master_bytes: bytes | None = None,
        tenant_id: str = "",
    ):
        from pptx import Presentation
        from pptx.util import Inches, Pt
        from pptx.dml.color import RGBColor

        self._Inches = Inches
        self._Pt = Pt
        self._RGBColor = RGBColor
        self.branding = branding or {}
        self.tenant_id = tenant_id or ""

        # Load either the tenant master or the default blank Presentation.
        self.prs = self._load_presentation(master_bytes)
        self.prs.slide_width = Inches(13.333)
        self.prs.slide_height = Inches(7.5)

        # Primary brand color for bars, dividers, accents.
        self.primary_rgb = RGBColor(0x1A, 0x73, 0xE8)
        pc = self.branding.get("primary_color")
        if pc:
            try:
                h = pc.lstrip("#")
                self.primary_rgb = RGBColor(int(h[:2], 16), int(h[2:4], 16), int(h[4:6], 16))
            except (ValueError, IndexError):
                pass

        self.font_family = self.branding.get("font_family") or "Calibri"
        self.company_name = (
            self.branding.get("company_name")
            or self.branding.get("header_text")
            or ""
        )

        # Colors.
        self.DARK = RGBColor(0x33, 0x33, 0x33)
        self.WHITE = RGBColor(0xFF, 0xFF, 0xFF)
        self.LIGHT = RGBColor(0x99, 0x99, 0x99)
        self.STRIPE = RGBColor(0xF0, 0xF4, 0xFF)
        self.CODE_BG = RGBColor(0xF5, 0xF5, 0xF5)

        # Layout.
        self.SW = self.prs.slide_width
        self.SH = self.prs.slide_height
        self.MARGIN = Inches(0.75)
        self.CW = self.SW - 2 * self.MARGIN
        self.TITLE_BAR_H = Inches(1.2)
        self.BODY_TOP = self.MARGIN + self.TITLE_BAR_H + Inches(0.2)
        self.MAX_BLOCKS = 6

        # Section + page tracking.
        self._current_section: str = ""
        # List of (slide, "content" | "divider" | "cover" | "chart" | "appendix" | "toc" | "split")
        self._slide_kinds: list[tuple[Any, str]] = []

        # Fetch logo once.
        self._logo_bytes: bytes | None = self._resolve_logo()

    # -------------------------------------------------------------------
    # Public API
    # -------------------------------------------------------------------

    def add_cover(
        self,
        title: str,
        *,
        subtitle: str = "",
        agent_name: str = "",
    ) -> None:
        """Cover slide — brand bar, large title, optional subtitle, author/date.
        Logo centered beneath the title when available."""
        slide = self._add_slide(kind="cover", layout=self._blank_layout())
        SW, SH = self.SW, self.SH
        Inches, Pt = self._Inches, self._Pt

        # Full-slide colored top band.
        self._rect(slide, 0, 0, SW, Inches(2.8), self.primary_rgb)

        # Title.
        title_tb = slide.shapes.add_textbox(
            Inches(0.75), Inches(0.9), SW - Inches(1.5), Inches(1.5),
        )
        tf = title_tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.alignment = self._align("CENTER")
        r = p.add_run()
        r.text = title
        r.font.name = self.font_family
        r.font.size = Pt(36)
        r.font.bold = True
        r.font.color.rgb = self.WHITE

        # Logo centered below the title bar, ~1.2in tall.
        if self._logo_bytes:
            try:
                logo_h = Inches(1.2)
                # Maintain aspect ratio — python-pptx will compute width from height.
                pic = slide.shapes.add_picture(
                    io.BytesIO(self._logo_bytes),
                    (SW - Inches(2.5)) / 2,  # placeholder; re-centered below
                    Inches(3.1),
                    height=logo_h,
                )
                # Re-center now that we know its computed width.
                pic.left = int((SW - pic.width) / 2)
            # rationale: rendering best-effort; partial slide content beats no deliverable
            except Exception as e:
                logger.warning("pptx_logo_cover_failed", error=str(e))

        # Subtitle / byline / date block.
        byline_tb = slide.shapes.add_textbox(
            Inches(0.75), SH - Inches(2.3), SW - Inches(1.5), Inches(1.8),
        )
        tf2 = byline_tb.text_frame
        tf2.word_wrap = True
        lines: list[tuple[str, int, bool]] = []
        if subtitle:
            lines.append((subtitle, 20, False))
        # Note: agent_name intentionally not rendered — the firm is the author
        # of the deliverable, not the internal agent. agent_name is preserved
        # in ArtifactRow.metadata_ for internal audit/debug.
        if self.company_name:
            lines.append((self.company_name, 14, True))
        lines.append((_date.today().isoformat(), 12, False))

        for i, (text, size, bold) in enumerate(lines):
            para = tf2.paragraphs[0] if i == 0 else tf2.add_paragraph()
            para.alignment = self._align("CENTER")
            r2 = para.add_run()
            r2.text = text
            r2.font.name = self.font_family
            r2.font.size = Pt(size)
            r2.font.bold = bold
            r2.font.color.rgb = self.DARK

    def add_toc(self, section_headings: list[str]) -> None:
        """Table of contents slide."""
        slide = self._add_slide(kind="toc", layout=self._blank_layout())
        self._branded_chrome(slide, title="Contents", render_footer=True)
        Inches, Pt = self._Inches, self._Pt

        tb = slide.shapes.add_textbox(
            self.MARGIN, self.BODY_TOP, self.CW, self.SH - self.BODY_TOP - Inches(0.75),
        )
        tf = tb.text_frame
        tf.word_wrap = True
        for i, heading in enumerate(section_headings, start=1):
            para = tf.paragraphs[0] if i == 1 else tf.add_paragraph()
            r = para.add_run()
            r.text = f"{i}.  {heading}"
            r.font.name = self.font_family
            r.font.size = Pt(20)
            r.font.color.rgb = self.DARK
            para.space_after = Pt(10)

    def add_section_divider(self, section_name: str, section_number: int) -> None:
        """Full-color divider slide. Also sets the current section for
        subsequent footers."""
        self._current_section = section_name
        slide = self._add_slide(kind="divider", layout=self._blank_layout())
        SW, SH = self.SW, self.SH
        Inches, Pt = self._Inches, self._Pt

        # Paint the whole slide with primary color.
        self._rect(slide, 0, 0, SW, SH, self.primary_rgb)

        # Section number — small, top-left.
        num_tb = slide.shapes.add_textbox(
            Inches(0.75), Inches(0.75), Inches(4.0), Inches(0.8),
        )
        p = num_tb.text_frame.paragraphs[0]
        r = p.add_run()
        r.text = f"SECTION {section_number:02d}"
        r.font.name = self.font_family
        r.font.size = Pt(18)
        r.font.bold = True
        r.font.color.rgb = self.WHITE

        # Section name — large, middle.
        name_tb = slide.shapes.add_textbox(
            Inches(0.75), (SH - Inches(1.6)) / 2, SW - Inches(1.5), Inches(1.6),
        )
        tf = name_tb.text_frame
        tf.word_wrap = True
        p2 = tf.paragraphs[0]
        p2.alignment = self._align("LEFT")
        r2 = p2.add_run()
        r2.text = section_name
        r2.font.name = self.font_family
        r2.font.size = Pt(48)
        r2.font.bold = True
        r2.font.color.rgb = self.WHITE

        # Date — bottom-left, small.
        date_tb = slide.shapes.add_textbox(
            Inches(0.75), SH - Inches(0.9), Inches(4.0), Inches(0.4),
        )
        p3 = date_tb.text_frame.paragraphs[0]
        r3 = p3.add_run()
        r3.text = _date.today().isoformat()
        r3.font.name = self.font_family
        r3.font.size = Pt(11)
        r3.font.color.rgb = self.WHITE

        # Logo top-right for brand anchor even on dividers.
        self._render_logo(slide)

    def add_content_slide(
        self,
        heading: str,
        body_markdown: str,
        *,
        notes: str = "",
    ) -> None:
        """Content slide. Body can be any markdown — tables, lists, code,
        inline emphasis. Notes from embedded `<!-- Note: -->` blocks merge
        with the caller-supplied notes."""
        # Pull embedded notes out before rendering so they never appear on the slide.
        cleaned_body, embedded_notes = strip_notes_from_body(body_markdown)
        final_notes = merge_notes(notes, embedded_notes)

        slide = self._add_slide(
            kind="content",
            layout=self._content_layout(),
        )
        self._branded_chrome(slide, title=heading, render_footer=True)
        self._render_markdown_body(slide, cleaned_body)
        self._set_speaker_notes(slide, final_notes)

    def add_native_chart_slide(
        self,
        heading: str,
        *,
        chart_type: str,
        categories: list[str],
        series: list[dict],
        caption: str = "",
        notes: str = "",
    ) -> None:
        """Phase G.3 batch 2 (2026-05-17) — embed a NATIVE python-pptx
        chart (real ``chart_part`` in the .pptx zip) rather than a
        pre-rendered image.

        Native charts beat image-based charts on:
          * Sharpness at any zoom level — vector data, not a rasterised
            PNG. Looks crisp at 200% zoom + on retina displays.
          * Editability — a partner can right-click → Edit Data and
            tweak the numbers without round-tripping to matplotlib.
          * File size — typically 30-50% smaller than image charts
            because the data points compress better than the rendered
            pixels.

        Parameters
        ----------
        chart_type:
            One of ``bar`` / ``column`` / ``line`` / ``pie``.
        categories:
            X-axis labels (or pie-slice names).
        series:
            List of ``{"name": "Revenue", "values": [1, 2, 3, ...]}``
            dicts. One series per dataset.

        The image-based ``add_chart_slide`` stays as the fallback
        path for callers that produce chart bytes via matplotlib
        (e.g. complex chart types we don't expose here, or rendered
        screenshots from another system).
        """
        Inches, Pt = self._Inches, self._Pt
        try:
            from pptx.chart.data import CategoryChartData
            from pptx.enum.chart import XL_CHART_TYPE
        # rationale: python-pptx native chart subpackage missing on
        # exotic installs — fall through to a graceful no-op so
        # the deck still renders without the chart slide.
        except Exception as e:
            logger.warning(
                "pptx_native_chart_subpackage_unavailable",
                error=str(e),
            )
            return

        xl_chart_type = {
            "bar": XL_CHART_TYPE.BAR_CLUSTERED,
            "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
            "line": XL_CHART_TYPE.LINE,
            "pie": XL_CHART_TYPE.PIE,
        }.get((chart_type or "").lower())
        if xl_chart_type is None:
            logger.warning(
                "pptx_native_chart_unknown_type",
                chart_type=chart_type,
            )
            return

        slide = self._add_slide(kind="chart", layout=self._blank_layout())
        self._branded_chrome(slide, title=heading, render_footer=True)

        chart_data = CategoryChartData()
        chart_data.categories = list(categories)
        for s in series:
            s_name = str(s.get("name") or "Series")
            s_values = list(s.get("values") or [])
            chart_data.add_series(s_name, s_values)

        try:
            slide.shapes.add_chart(
                xl_chart_type,
                self.MARGIN,
                self.BODY_TOP,
                self.CW,
                self.SH - self.BODY_TOP - Inches(1.1),
                chart_data,
            )
        # rationale: native chart embed best-effort; on failure we
        # log + skip the chart rather than abort the whole deck.
        except Exception as e:
            logger.warning("pptx_native_chart_embed_failed", error=str(e))
            return

        if caption:
            cap_tb = slide.shapes.add_textbox(
                self.MARGIN,
                self.SH - Inches(1.0),
                self.CW,
                Inches(0.4),
            )
            p = cap_tb.text_frame.paragraphs[0]
            p.alignment = self._align("CENTER")
            r = p.add_run()
            r.text = caption
            r.font.name = self.font_family
            r.font.size = Pt(11)
            r.font.italic = True
            r.font.color.rgb = self.LIGHT

        self._set_speaker_notes(slide, notes)

    def add_chart_slide(
        self,
        heading: str,
        image_bytes: bytes,
        caption: str = "",
        *,
        notes: str = "",
    ) -> None:
        """Embed a chart image full-slide with a caption."""
        Inches, Pt = self._Inches, self._Pt
        slide = self._add_slide(kind="chart", layout=self._blank_layout())
        self._branded_chrome(slide, title=heading, render_footer=True)

        try:
            pic = slide.shapes.add_picture(
                io.BytesIO(image_bytes),
                self.MARGIN,
                self.BODY_TOP,
                width=self.CW,
                height=self.SH - self.BODY_TOP - Inches(1.1),
            )
            # Caption below the chart.
            if caption:
                cap_tb = slide.shapes.add_textbox(
                    self.MARGIN,
                    self.SH - Inches(1.0),
                    self.CW,
                    Inches(0.4),
                )
                p = cap_tb.text_frame.paragraphs[0]
                p.alignment = self._align("CENTER")
                r = p.add_run()
                r.text = caption
                r.font.name = self.font_family
                r.font.size = Pt(11)
                r.font.italic = True
                r.font.color.rgb = self.LIGHT
        # rationale: rendering best-effort; partial slide content beats no deliverable
        except Exception as e:
            logger.warning("pptx_chart_embed_failed", error=str(e))

        self._set_speaker_notes(slide, notes)

    def add_split_slide(
        self,
        heading: str,
        left_md: str,
        right_md: str,
        *,
        notes: str = "",
    ) -> None:
        """Two-column layout."""
        Inches = self._Inches
        slide = self._add_slide(kind="split", layout=self._blank_layout())
        self._branded_chrome(slide, title=heading, render_footer=True)

        gap = Inches(0.25)
        col_w = (self.CW - gap) / 2

        self._render_markdown_body(
            slide, left_md,
            origin_x=self.MARGIN, origin_y=self.BODY_TOP,
            width=col_w, height=self.SH - self.BODY_TOP - Inches(0.9),
        )
        self._render_markdown_body(
            slide, right_md,
            origin_x=self.MARGIN + col_w + gap, origin_y=self.BODY_TOP,
            width=col_w, height=self.SH - self.BODY_TOP - Inches(0.9),
        )
        self._set_speaker_notes(slide, notes)

    def add_appendix(
        self,
        heading: str,
        body_markdown: str,
        *,
        notes: str = "",
    ) -> None:
        """Appendix slide — same structure as content, flagged via 'APPENDIX'
        prefix in the title for distinct rendering downstream and to the viewer."""
        cleaned, embedded = strip_notes_from_body(body_markdown)
        final_notes = merge_notes(notes, embedded)
        slide = self._add_slide(kind="appendix", layout=self._content_layout())
        self._branded_chrome(slide, title=f"APPENDIX — {heading}", render_footer=True)
        self._render_markdown_body(slide, cleaned)
        self._set_speaker_notes(slide, final_notes)

    # -------------------------------------------------------------------
    # T12.P3 — specialised slide types for the structured appendix data.
    # These bypass the generic markdown path so the layout can be tuned
    # to the content type. Key Facts gets a reference layout (single
    # column, ample spacing); Sources gets a two-column vault vs web
    # split so reviewers can scan provenance quickly.
    # -------------------------------------------------------------------

    def add_key_facts_slide(
        self,
        facts: list[str],
        *,
        heading: str = "Key Facts",
        notes: str = "",
    ) -> None:
        """Reference slide for structured facts (FACT markers).
        ``facts`` is a pre-formatted list of lines, each already
        containing the short-ref prefix (``[F1] google.com
        (knowledge graph)``). Rendered as a single-column list with
        one entry per line and generous line-height so the reader
        can scan the fact list during Q&A."""
        if not facts:
            return
        Inches, Pt = self._Inches, self._Pt
        slide = self._add_slide(
            kind="content", layout=self._blank_layout(),
        )
        self._branded_chrome(slide, title=heading, render_footer=True)

        tb = slide.shapes.add_textbox(
            self.MARGIN, self.BODY_TOP, self.CW,
            self.SH - self.BODY_TOP - Inches(0.9),
        )
        tf = tb.text_frame
        tf.word_wrap = True
        for i, line in enumerate(facts):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            self._fmt_runs(para, line, size=14)
            para.space_after = Pt(10)

        self._set_speaker_notes(slide, notes)

    def add_sources_slide(
        self,
        vault_entries: list[str],
        web_entries: list[str] | None = None,
        *,
        heading: str = "Sources",
        notes: str = "",
    ) -> None:
        """Vault citations slide — single-column list of vault PROV
        markers. Entries are already formatted lines (``[1] source_file_id=...,
        chunk_id=..., page=...``). Each marker type now gets its own
        dedicated appendix slide (Sources / Web Sources / Key Facts /
        Consulted Specialists) — matching the appendix shape used by
        DOCX, PDF, HTML, Markdown, and XLSX renderers.

        Back-compat: legacy callers passed a second ``web_entries`` list
        for the old 2-column design. When present here, web entries are
        redirected to :meth:`add_web_sources_slide` so the deck still
        ends with separated appendix slides."""
        # Back-compat: legacy 2-column callers passed (vault, web).
        # Redirect web entries to the dedicated Web Sources slide.
        web_entries = list(web_entries or [])
        if web_entries:
            self.add_web_sources_slide(web_entries)
        if not vault_entries:
            return
        # Single-column vault-only Sources slide.
        Inches, Pt = self._Inches, self._Pt
        slide = self._add_slide(
            kind="content", layout=self._blank_layout(),
        )
        self._branded_chrome(slide, title=heading, render_footer=True)
        tb = slide.shapes.add_textbox(
            self.MARGIN, self.BODY_TOP, self.CW,
            self.SH - self.BODY_TOP - Inches(0.9),
        )
        tf = tb.text_frame
        tf.word_wrap = True
        for i, line in enumerate(vault_entries):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            self._fmt_runs(para, line, size=12)
            para.space_after = Pt(8)
        self._set_speaker_notes(slide, notes)

    def add_web_sources_slide(
        self,
        entries: list[str],
        *,
        heading: str = "Web Sources",
        notes: str = "",
    ) -> None:
        """Web citations slide — TWO-COLUMN entry layout. Each entry is
        a pre-formatted line such as ``[W1] reuters.com — Title
        (2026-04-18) — primary source``. Entries split between left and
        right columns so a single slide holds roughly twice as many
        web sources as a single-column Sources slide. Empty list is a
        no-op."""
        if not entries:
            return
        Inches, Pt = self._Inches, self._Pt
        slide = self._add_slide(
            kind="content", layout=self._blank_layout(),
        )
        self._branded_chrome(slide, title=heading, render_footer=True)
        gap = Inches(0.3)
        col_w = (self.CW - gap) / 2
        col_h = self.SH - self.BODY_TOP - Inches(0.9)
        # Right column gets the ceiling of the half so an odd-count list
        # places the extra entry on the left.
        half = (len(entries) + 1) // 2
        left_col = entries[:half]
        right_col = entries[half:]

        def _render_col(items: list[str], x) -> None:
            if not items:
                return
            tb = slide.shapes.add_textbox(x, self.BODY_TOP, col_w, col_h)
            tf = tb.text_frame
            tf.word_wrap = True
            for i, line in enumerate(items):
                para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                self._fmt_runs(para, line, size=11)
                para.space_after = Pt(6)

        _render_col(left_col, self.MARGIN)
        _render_col(right_col, self.MARGIN + col_w + gap)
        self._set_speaker_notes(slide, notes)

    def add_consulted_specialists_slide(
        self,
        entries: list[str],
        *,
        heading: str = "Consulted Specialists",
        notes: str = "",
    ) -> None:
        """Cross-agent consultation slide — single-column list of
        ``[CONSULT:...]`` marker resolutions. Entries pre-formatted as
        ``[C1] {to_agent} (requested by {from_agent}): "{sub_question}"
        — {duration_ms}ms — confidence {0.83}``. Empty list is a no-op."""
        if not entries:
            return
        Inches, Pt = self._Inches, self._Pt
        slide = self._add_slide(
            kind="content", layout=self._blank_layout(),
        )
        self._branded_chrome(slide, title=heading, render_footer=True)
        tb = slide.shapes.add_textbox(
            self.MARGIN, self.BODY_TOP, self.CW,
            self.SH - self.BODY_TOP - Inches(0.9),
        )
        tf = tb.text_frame
        tf.word_wrap = True
        for i, line in enumerate(entries):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            self._fmt_runs(para, line, size=12)
            para.space_after = Pt(8)
        self._set_speaker_notes(slide, notes)

    def add_closing_slide(
        self,
        recommendations: list[str],
        *,
        heading: str = "Recommendations",
        next_steps: list[str] | None = None,
        notes: str = "",
    ) -> None:
        """Closing slide — recommendations as top-line bullets with
        an optional "next steps" list beneath. Rendered with a
        primary-color accent bar at the bottom to signal deck
        termination."""
        if not recommendations:
            return
        Inches, Pt = self._Inches, self._Pt
        slide = self._add_slide(
            kind="content", layout=self._blank_layout(),
        )
        self._branded_chrome(slide, title=heading, render_footer=True)

        tb = slide.shapes.add_textbox(
            self.MARGIN, self.BODY_TOP, self.CW,
            self.SH - self.BODY_TOP - Inches(1.4),
        )
        tf = tb.text_frame
        tf.word_wrap = True
        # Phase G.3 — closing-slide recommendations use real OOXML
        # bullets instead of "• " text prefix.
        for i, rec in enumerate(recommendations):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            _apply_bullet(para, level=0)
            self._fmt_runs(para, rec, size=16, bold=True)
            para.space_after = Pt(12)
        if next_steps:
            para = tf.add_paragraph()
            r = para.add_run()
            r.text = "Next steps"
            r.font.name = self.font_family
            r.font.size = Pt(14)
            r.font.bold = True
            r.font.color.rgb = self.primary_rgb
            para.space_before = Pt(14)
            for step in next_steps:
                sp = tf.add_paragraph()
                self._fmt_runs(sp, "→ " + step, size=12)
                sp.space_after = Pt(6)

        # Accent bar at the very bottom to close the deck.
        self._rect(
            slide, 0, self.SH - Inches(0.25), self.SW,
            Inches(0.25), self.primary_rgb,
        )

        self._set_speaker_notes(slide, notes)

    def to_bytes(self) -> bytes:
        """Finalize: apply page-N-of-M footers (we only know M now) and serialize."""
        self._finalize_footers()
        buf = io.BytesIO()
        self.prs.save(buf)
        return buf.getvalue()

    # -------------------------------------------------------------------
    # Internals
    # -------------------------------------------------------------------

    def _load_presentation(self, master_bytes: bytes | None):
        from pptx import Presentation

        if master_bytes:
            try:
                return Presentation(io.BytesIO(master_bytes))
            # rationale: rendering best-effort; partial slide content beats no deliverable
            except Exception as e:
                logger.warning("pptx_master_load_failed", error=str(e))
        # Try tenant-supplied master URL.
        master_url = (self.branding or {}).get("master_pptx_url")
        if master_url:
            raw = self._fetch_asset(master_url)
            if raw:
                try:
                    return Presentation(io.BytesIO(raw))
                # rationale: rendering best-effort; partial slide content beats no deliverable
                except Exception as e:
                    logger.warning("pptx_master_load_failed", url=master_url, error=str(e))
        return Presentation()

    def _blank_layout(self):
        # Blank layout is always index 6 in the default python-pptx template.
        # Tenant masters may not have 7 layouts, so guard.
        try:
            return self.prs.slide_layouts[6]
        except IndexError:
            return self.prs.slide_layouts[-1]

    def _content_layout(self):
        # Prefer Title + Content (index 1) — the most common layout across
        # tenant masters and python-pptx defaults alike.
        try:
            return self.prs.slide_layouts[1]
        except IndexError:
            return self._blank_layout()

    def _add_slide(self, *, kind: str, layout) -> Any:
        slide = self.prs.slides.add_slide(layout)
        self._slide_kinds.append((slide, kind))
        return slide

    def _rect(self, slide, x, y, w, h, rgb) -> None:
        from pptx.enum.shapes import MSO_SHAPE

        shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, x, y, w, h)
        shape.fill.solid()
        shape.fill.fore_color.rgb = rgb
        shape.line.fill.background()

    def _align(self, name: str):
        from pptx.enum.text import PP_ALIGN

        return getattr(PP_ALIGN, name)

    def _branded_chrome(self, slide, *, title: str, render_footer: bool) -> None:
        """Apply the common skeleton to a non-cover slide: title bar, logo,
        (page-number placeholder handled in _finalize_footers)."""
        Inches, Pt = self._Inches, self._Pt

        # Title bar — colored rectangle + title text.
        self._rect(slide, 0, 0, self.SW, self.TITLE_BAR_H, self.primary_rgb)
        tb = slide.shapes.add_textbox(
            self.MARGIN, Inches(0.15), self.CW - Inches(1.0),  # leave room for logo
            Inches(0.9),
        )
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        r = p.add_run()
        r.text = title
        r.font.name = self.font_family
        r.font.size = Pt(24)
        r.font.bold = True
        r.font.color.rgb = self.WHITE

        # Logo — top-right, small.
        self._render_logo(slide)

        # Footer placeholder — we fill in page N of M at finalize.
        if render_footer:
            self._render_footer(slide, page_token=_PAGE_TOKEN)

    def _render_logo(self, slide) -> None:
        if not self._logo_bytes:
            return
        Inches = self._Inches
        try:
            LOGO_H = Inches(0.5)
            LOGO_PAD = Inches(0.3)
            # Placeholder width; python-pptx respects aspect ratio when only height is given.
            pic = slide.shapes.add_picture(
                io.BytesIO(self._logo_bytes),
                self.SW - LOGO_PAD - Inches(1.0),
                LOGO_PAD,
                height=LOGO_H,
            )
            # Now re-align left edge given actual width.
            pic.left = int(self.SW - LOGO_PAD - pic.width)
        # rationale: rendering best-effort; partial slide content beats no deliverable
        except Exception as e:
            logger.warning("pptx_logo_render_failed", error=str(e))

    def _render_footer(self, slide, *, page_token: str) -> None:
        """Write the footer with a `{page_token}` placeholder we replace at
        finalize time once the total slide count is known."""
        Inches, Pt = self._Inches, self._Pt
        tb = slide.shapes.add_textbox(
            Inches(0.5),
            self.SH - Inches(0.4),
            self.SW - Inches(1.0),
            Inches(0.3),
        )
        p = tb.text_frame.paragraphs[0]
        p.alignment = self._align("CENTER")
        bits: list[str] = []
        if self.company_name:
            bits.append(self.company_name)
        if self._current_section:
            bits.append(self._current_section)
        bits.append(page_token)
        footer_text = "  |  ".join(bits)
        r = p.add_run()
        r.text = footer_text
        r.font.name = self.font_family
        r.font.size = Pt(9)
        r.font.color.rgb = self.LIGHT

    def _finalize_footers(self) -> None:
        """Walk every slide, replace `_PAGE_TOKEN` with `Page N of M`. Dividers
        + covers don't carry the placeholder so they're naturally skipped."""
        total = len(self.prs.slides)
        for idx, slide in enumerate(self.prs.slides, start=1):
            for shape in slide.shapes:
                if not shape.has_text_frame:
                    continue
                for para in shape.text_frame.paragraphs:
                    for run in para.runs:
                        if _PAGE_TOKEN in (run.text or ""):
                            run.text = run.text.replace(
                                _PAGE_TOKEN, f"Page {idx} of {total}"
                            )

    def _set_speaker_notes(self, slide, notes: str) -> None:
        if not notes or not notes.strip():
            return
        try:
            # Accessing notes_slide lazily creates the notes part.
            slide.notes_slide.notes_text_frame.text = notes.strip()
        # rationale: rendering best-effort; partial slide content beats no deliverable
        except Exception as e:
            logger.warning("pptx_notes_write_failed", error=str(e))

    def _resolve_logo(self) -> bytes | None:
        """Fetch the branding logo once; cache across instances."""
        url = (self.branding or {}).get("logo_url")
        if not url:
            return None
        cache_key = f"{self.tenant_id}|{url}"
        if cache_key in self._logo_cache:
            return self._logo_cache[cache_key]
        raw = self._fetch_asset(url)
        self._logo_cache[cache_key] = raw
        return raw

    def _fetch_asset(self, url: str) -> bytes | None:
        """Fetch bytes for a logo or master reference. Accepts:
          * http(s)://...
          * vault://{file_id}
          * local filesystem paths (tests)
        Returns None on any failure — callers must tolerate a missing asset.
        """
        if not url:
            return None
        try:
            if url.startswith("vault://"):
                return self._fetch_vault(url[len("vault://"):])
            if url.startswith(("http://", "https://")):
                return self._fetch_http(url)
            # Local path (tests + dev).
            from pathlib import Path
            p = Path(url)
            if p.exists() and p.is_file():
                return p.read_bytes()
            return None
        # rationale: rendering best-effort; partial slide content beats no deliverable
        except Exception as e:
            logger.warning("pptx_asset_fetch_failed", url=url[:120], error=str(e))
            return None

    def _fetch_http(self, url: str) -> bytes | None:
        try:
            import httpx

            with httpx.Client(timeout=3.0) as client:
                resp = client.get(url)
                if resp.status_code == 200:
                    return resp.content
                logger.warning(
                    "pptx_asset_http_status",
                    url=url[:120], status=resp.status_code,
                )
                return None
        # rationale: rendering best-effort; partial slide content beats no deliverable
        except Exception as e:
            logger.warning("pptx_asset_http_error", url=url[:120], error=str(e))
            return None

    def _fetch_vault(self, file_id: str) -> bytes | None:
        """Pull raw bytes for a vault file by id. Best-effort — returns None if
        vault is unavailable or the id is unknown."""
        try:
            from cyrenza.vault.storage import read_file_bytes

            # read_file_bytes accepts a storage_path. We can't easily resolve
            # file_id → storage_path without a DB session here. The intended
            # usage is `vault://<storage_path>` — callers that want file_id
            # resolution should pre-resolve in the tool layer. Accept both.
            return read_file_bytes(file_id)
        # rationale: rendering best-effort; partial slide content beats no deliverable
        except Exception as e:
            logger.warning("pptx_asset_vault_error", ref=file_id[:120], error=str(e))
            return None

    # -------------------------------------------------------------------
    # Markdown body rendering
    # -------------------------------------------------------------------

    def _render_markdown_body(
        self,
        slide,
        body: str,
        *,
        origin_x=None,
        origin_y=None,
        width=None,
        height=None,
    ) -> None:
        """Render a markdown body onto a slide. Handles inline formatting,
        bullet lists, pipe tables, and code blocks. Falls back to a textbox
        when structural elements are absent."""
        if origin_x is None:
            origin_x = self.MARGIN
        if origin_y is None:
            origin_y = self.BODY_TOP
        if width is None:
            width = self.CW
        if height is None:
            height = self.SH - self.BODY_TOP - self._Inches(0.9)

        tb = slide.shapes.add_textbox(origin_x, origin_y, width, height)
        tf = tb.text_frame
        tf.word_wrap = True

        lines = (body or "").splitlines()
        first_para = True

        def _push_para(
            text: str, *,
            bold: bool = False, bullet: bool = False, size: int = 14,
            level: int = 0,
        ) -> None:
            """Phase G.3 — emit real OOXML bullets via ``a:buChar`` on
            the paragraph's properties instead of a text ``"• "`` prefix.
            Real bullets indent correctly, survive copy-paste, and
            inherit the paragraph's font + colour automatically. The
            ``level`` arg drives the indentation depth for nested
            lists (0 = top-level, 1 = first sub-bullet, ...).
            """
            nonlocal first_para
            para = tf.paragraphs[0] if first_para else tf.add_paragraph()
            first_para = False
            if bullet:
                _apply_bullet(para, level=level)
            self._fmt_runs(para, text, size=size, bold=bold)

        i = 0
        while i < len(lines):
            line = lines[i].rstrip()
            if not line:
                i += 1
                continue
            # Pipe table detection: two consecutive `|...|` rows = start.
            if _PIPE_TABLE_ROW.match(line) and i + 1 < len(lines) and _PIPE_TABLE_ROW.match(lines[i + 1]):
                # Collect table rows.
                t_rows: list[list[str]] = []
                while i < len(lines) and _PIPE_TABLE_ROW.match(lines[i]):
                    row = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                    # Skip the alignment separator row (`:---|:---`).
                    if not all(re.match(r"^:?-+:?$", c) for c in row if c):
                        t_rows.append(row)
                    i += 1
                # Render as a slide table IF we have room.
                self._render_table(slide, t_rows, origin_x, origin_y, width)
                # Continue below the table — leave existing textbox for any trailing paragraphs.
                continue
            if line.startswith("### "):
                _push_para(line[4:].strip(), bold=True, size=16)
            elif line.startswith("## "):
                _push_para(line[3:].strip(), bold=True, size=18)
            elif line.startswith("- ") or line.startswith("* "):
                _push_para(line[2:].strip(), bullet=True, size=13)
            elif re.match(r"^\d+\.\s", line):
                _push_para(line.split(". ", 1)[1].strip(), bullet=True, size=13)
            else:
                _push_para(line, size=13)
            i += 1

    def _render_table(self, slide, rows: list[list[str]], x, y, w) -> None:
        """Phase G.3 — replaces the fixed ``Inches(0.4) * nrows``
        height with a per-row height that scales with cell content
        length, then flips every cell to ``MSO_AUTO_SIZE.TEXT_TO_SHAPE``
        so long phrases (multi-line comparable descriptions, full
        sentences in a "Notes" column) grow the cell to fit rather
        than clipping at the previous fixed-height border.
        """
        if not rows:
            return
        Inches, Pt = self._Inches, self._Pt
        ncols = max(len(r) for r in rows)
        nrows = len(rows)
        # Python-pptx requires a rectangular table — pad short rows.
        rect = [r + [""] * (ncols - len(r)) for r in rows]

        # Estimate per-row height. Header row gets a fixed 0.45". Body
        # rows scale with the longest cell in the row using a rough
        # heuristic: ~50 chars/line at 11pt + a 0.34" base. The PPTX
        # auto-size we apply after still grows cells with more text.
        col_width_pt = (w / max(ncols, 1)) / 12700  # EMU → pt
        chars_per_line = max(int(col_width_pt / 5.5), 12)
        row_heights: list[float] = []
        for ri, row in enumerate(rect):
            if ri == 0:
                row_heights.append(0.45)
                continue
            max_chars = max((len(c) for c in row), default=0)
            lines = max(1, (max_chars + chars_per_line - 1) // chars_per_line)
            row_heights.append(0.32 + 0.22 * lines)
        total_h = sum(row_heights)

        try:
            tbl_shape = slide.shapes.add_table(
                nrows, ncols, x, y, w, Inches(total_h),
            )
            tbl = tbl_shape.table
            # Set per-row heights so the auto-size has a sensible
            # starting point even on renderers that don't honour it.
            for ri, h in enumerate(row_heights):
                try:
                    tbl.rows[ri].height = Inches(h)
                # rationale: best-effort; row.height isn't always
                # writable on every python-pptx version.
                except Exception:
                    pass
            for ri, row in enumerate(rect):
                for ci, cell_text in enumerate(row):
                    cell = tbl.cell(ri, ci)
                    cell.text = cell_text
                    for para in cell.text_frame.paragraphs:
                        for run in para.runs:
                            run.font.name = self.font_family
                            run.font.size = Pt(11)
                            if ri == 0:
                                run.font.bold = True
                                run.font.color.rgb = self.WHITE
                            else:
                                run.font.color.rgb = self.DARK
                    if ri == 0:
                        cell.fill.solid()
                        cell.fill.fore_color.rgb = self.primary_rgb
                    elif ri % 2 == 1:
                        cell.fill.solid()
                        cell.fill.fore_color.rgb = self.STRIPE
            # Phase G.3 — flip cell text frames to TEXT_TO_SHAPE so
            # any cell that still overflows expands rather than
            # clipping at the row border.
            _table_set_text_to_shape(tbl)
        # rationale: rendering best-effort; partial slide content beats no deliverable
        except Exception as e:
            logger.warning("pptx_table_render_failed", error=str(e))

    def _fmt_runs(self, para, text: str, *, size: int = 14, bold: bool = False) -> None:
        """Add inline-markdown-formatted runs to a paragraph."""
        last = 0
        Pt = self._Pt
        for m in _INLINE.finditer(text):
            if m.start() > last:
                r = para.add_run()
                r.text = text[last: m.start()]
                r.font.name = self.font_family
                r.font.size = Pt(size)
                r.font.color.rgb = self.DARK
                r.font.bold = bold
            if m.group(2):  # ***bold-italic***
                r = para.add_run()
                r.text = m.group(2)
                r.font.name = self.font_family
                r.font.size = Pt(size)
                r.font.bold = True
                r.font.italic = True
                r.font.color.rgb = self.DARK
            elif m.group(4):  # **bold**
                r = para.add_run()
                r.text = m.group(4)
                r.font.name = self.font_family
                r.font.size = Pt(size)
                r.font.bold = True
                r.font.color.rgb = self.DARK
            elif m.group(6):  # *italic*
                r = para.add_run()
                r.text = m.group(6)
                r.font.name = self.font_family
                r.font.size = Pt(size)
                r.font.italic = True
                r.font.color.rgb = self.DARK
            elif m.group(8):  # `code`
                r = para.add_run()
                r.text = m.group(8)
                r.font.name = "Courier New"
                r.font.size = Pt(size - 2)
                r.font.color.rgb = self._RGBColor(0x88, 0x33, 0x33)
            elif m.group(10):  # [text](url)
                r = para.add_run()
                r.text = m.group(10)
                r.font.name = self.font_family
                r.font.size = Pt(size)
                r.font.color.rgb = self._RGBColor(0x1A, 0x73, 0xE8)
                r.font.underline = True
            last = m.end()
        if last < len(text):
            r = para.add_run()
            r.text = text[last:]
            r.font.name = self.font_family
            r.font.size = Pt(size)
            r.font.color.rgb = self.DARK
            r.font.bold = bold


# Token replaced at _finalize_footers time with "Page N of M". Chosen to be
# unlikely to appear in legitimate content.
_PAGE_TOKEN = "\u2063Page \u2063"  # invisible-separator-wrapped sentinel
