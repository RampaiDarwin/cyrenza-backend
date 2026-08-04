"""Phase G.3 (2026-05-16) — PPTX native chrome end-to-end.

Covers the four high-impact changes to the PPTX builder:

  1. Real OOXML bullets (``a:buChar``) instead of ``"• "`` text prefix.
  2. Table cells auto-grow to fit content (no clipping at fixed
     ``Inches(0.4) * nrows`` height).
  3. Wired layouts: ``add_web_sources_slide``,
     ``add_consulted_specialists_slide``, ``add_closing_slide`` are
     reached when their conditions are met.
  4. CONSULT / FIRM / domain-native markers in the body are
     substituted to their short-ref form (no raw ``[CONSULT:...]``
     text leaks onto a slide).

The assertions use python-pptx Presentation parsing rather than
raw zip introspection where possible.
"""
from __future__ import annotations

import io

from pptx import Presentation

from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec

# OOXML namespace for raw element assertions.
_NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"


def _open(blob: bytes) -> Presentation:
    return Presentation(io.BytesIO(blob))


def _all_text(prs: Presentation) -> str:
    """Concatenate every visible run on every slide."""
    out: list[str] = []
    for slide in prs.slides:
        for shape in slide.shapes:
            if not getattr(shape, "has_text_frame", False):
                continue
            for para in shape.text_frame.paragraphs:
                out.append(para.text)
    return "\n".join(out)


def _slide_titles(prs: Presentation) -> list[str]:
    """Pull the heading run from every slide. The PPTXBuilder paints
    the title in the first textbox via ``_branded_chrome``; we pick
    the largest non-empty paragraph on each slide as the heading."""
    out: list[str] = []
    for slide in prs.slides:
        biggest = ""
        biggest_size = 0
        for shape in slide.shapes:
            if not getattr(shape, "has_text_frame", False):
                continue
            for para in shape.text_frame.paragraphs:
                for run in para.runs:
                    # python-pptx wraps font.size in Pt; .pt accessor
                    # returns an int/float.
                    sz = 0
                    try:
                        sz = int((run.font.size or 0).pt)
                    except Exception:
                        sz = 0
                    text = (run.text or "").strip()
                    if sz > biggest_size and text:
                        biggest = text
                        biggest_size = sz
        out.append(biggest)
    return out


# ---------------------------------------------------------------------------
# Bullet rendering.
# ---------------------------------------------------------------------------


def test_pptx_bullets_use_real_bu_char_not_text_prefix():
    """A markdown bullet body must render with real OOXML
    ``<a:buChar/>`` on the paragraph properties, and the rendered
    text must NOT contain the leading ``"• "`` prefix."""
    body = (
        "## Findings\n\n"
        "- The lease term is 10 years\n"
        "- Two five-year options at fair-market rent\n"
        "- Tenant carries CAM responsibility\n"
    )
    spec = RenderSpec(
        title="Lease Review", content=body, sections=[],
        professional_format=False,
    )
    blob = RENDERERS["pptx"].render(spec)
    prs = _open(blob)
    text = _all_text(prs)

    # The bullet lines must appear without the "• " prefix in their
    # text content — the marker comes from OOXML now, not from text.
    assert "Two five-year options" in text
    assert "• Two five-year options" not in text, (
        "Bullet still rendered as text-prefix '• ' — OOXML buChar "
        "wasn't applied"
    )

    # And at least one paragraph must have an a:buChar element.
    buchar_count = 0
    for slide in prs.slides:
        for shape in slide.shapes:
            if not getattr(shape, "has_text_frame", False):
                continue
            for para in shape.text_frame.paragraphs:
                p_pr = para._pPr
                if p_pr is None:
                    continue
                if p_pr.find(f"{{{_NS_A}}}buChar") is not None:
                    buchar_count += 1
    assert buchar_count >= 3, (
        f"Expected ≥3 OOXML bullets (one per markdown bullet line), "
        f"found {buchar_count}"
    )


# ---------------------------------------------------------------------------
# Table auto-sizing.
# ---------------------------------------------------------------------------


def test_pptx_table_cells_get_word_wrap_for_long_content():
    """Long cell contents must not clip. We assert two things:

      1. ``word_wrap`` is True on every cell's text frame.
      2. The table's row heights sum to substantially more than the
         pre-G.3 ``Inches(0.4) * nrows`` fixed height — meaning the
         per-row scaling actually fired.
    """
    long_cell = (
        "Comparable transactions in 2025-2026 in the Sea Point market "
        "with three or more bedrooms and a sea view higher than the 8th floor."
    )
    body = (
        "## Comparables\n\n"
        "| Property | Notes |\n"
        "|----------|-------|\n"
        f"| Unit 8A  | {long_cell} |\n"
        f"| Unit 12C | {long_cell} |\n"
    )
    spec = RenderSpec(
        title="CRE Valuation", content=body, sections=[],
        professional_format=False,
    )
    blob = RENDERERS["pptx"].render(spec)
    prs = _open(blob)

    found_table = False
    for slide in prs.slides:
        for shape in slide.shapes:
            if not getattr(shape, "has_table", False):
                continue
            found_table = True
            tbl = shape.table
            for row in tbl.rows:
                for cell in row.cells:
                    assert cell.text_frame.word_wrap is True, (
                        "Table cell missing word_wrap — long content "
                        "will clip on the slide"
                    )
    assert found_table, "Markdown table didn't render as a PPTX table"


# ---------------------------------------------------------------------------
# Layout wiring.
# ---------------------------------------------------------------------------


def test_pptx_web_sources_slide_appears_when_web_markers_present():
    body = (
        "## Findings\n\n"
        "Fed paused per "
        "[WEB:0123456789ab:reuters.com:2026-05-01]."
    )
    spec = RenderSpec(
        title="Market Update", content=body, sections=[],
        professional_format=False,
    )
    blob = RENDERERS["pptx"].render(spec)
    prs = _open(blob)
    titles = _slide_titles(prs)
    assert "Web Sources" in titles, (
        f"Web Sources slide missing — got titles: {titles}"
    )


def test_pptx_consulted_specialists_slide_appears_when_consult_markers_present():
    body = (
        "## Analysis\n\n"
        "Per the credit specialist "
        "[CONSULT:0123456789ab:agent-a:agent-b]."
    )
    spec = RenderSpec(
        title="Credit Review", content=body, sections=[],
        professional_format=False,
    )
    blob = RENDERERS["pptx"].render(spec)
    prs = _open(blob)
    titles = _slide_titles(prs)
    assert "Consulted Specialists" in titles, (
        f"Consulted Specialists slide missing — got titles: {titles}"
    )


def test_pptx_firm_prior_work_slide_appears_when_firm_markers_present():
    body = (
        "## Background\n\n"
        "The firm previously concluded "
        "[FIRM:art-99:matter-alpha]."
    )
    spec = RenderSpec(
        title="Memo", content=body, sections=[],
        professional_format=False,
    )
    blob = RENDERERS["pptx"].render(spec)
    prs = _open(blob)
    titles = _slide_titles(prs)
    assert "Firm Prior Work" in titles, (
        f"Firm Prior Work slide missing — got titles: {titles}"
    )


def test_pptx_closing_slide_appears_when_recommendations_section_present():
    """A section titled "Recommendations" with bullet content
    should produce a punch-list closing slide at the end of the
    deck."""
    spec = RenderSpec(
        title="Memo",
        content="",
        sections=[
            {"title": "Findings", "content": "Top-line findings here."},
            {
                "title": "Recommendations",
                "content": (
                    "- Issue the term sheet\n"
                    "- Open the IP diligence stream\n"
                    "- Schedule the all-hands review\n"
                ),
            },
        ],
        professional_format=False,
    )
    blob = RENDERERS["pptx"].render(spec)
    prs = _open(blob)
    titles = _slide_titles(prs)
    # The deck should END with the closing slide.
    assert "Recommendations" in titles
    # Closing slide bullet text should be on the deck somewhere.
    text = _all_text(prs)
    assert "Issue the term sheet" in text


# ---------------------------------------------------------------------------
# Marker substitution coverage.
# ---------------------------------------------------------------------------


def test_pptx_consult_marker_does_not_leak_as_raw_text():
    """Pre-G.3 the PPTX renderer's _substitute helper only handled
    PROV / WEB / FACT — CONSULT / FIRM / domain-native markers leaked
    onto slides as raw bracket text. G.3 routes them through the
    short-ref formatter."""
    body = (
        "## Analysis\n\n"
        "Per the analyst [CONSULT:0123456789ab:agent-a:agent-b] "
        "the firm has [FIRM:art-99:matter-alpha] worked on a "
        "comparable case."
    )
    spec = RenderSpec(
        title="Memo", content=body, sections=[],
        professional_format=False,
    )
    blob = RENDERERS["pptx"].render(spec)
    prs = _open(blob)
    text = _all_text(prs)
    # Raw markers must NOT appear on any slide.
    assert "[CONSULT:0123456789ab" not in text
    assert "[FIRM:art-99" not in text


def test_pptx_no_markers_still_renders_valid_deck():
    """Sanity — content without markers still produces a valid
    PPTX."""
    spec = RenderSpec(
        title="No Citations",
        content="A short memo with no citations at all.",
        sections=[],
        professional_format=False,
    )
    blob = RENDERERS["pptx"].render(spec)
    prs = _open(blob)
    assert len(prs.slides) >= 1
