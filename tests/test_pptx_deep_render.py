"""T12.P3 — PPTX deep-render tests.

Verifies the three new specialised slide types fire end-to-end:

  * ``add_key_facts_slide`` — emitted when the artifact body carries
    ``[FACT:...]`` markers (T11.P5 grammar).
  * ``add_sources_slide`` — emitted when vault ``[PROV:...]`` or web
    ``[WEB:...]`` markers exist; two-column layout (vault left,
    web right).
  * Inline marker substitution — ``[PROV:c1:f-1:5]`` rendered inside
    a section body becomes ``[V1]`` on the slide (same compact ref
    the DOCX/PDF renderers produce).

These are behaviour tests — they load the generated .pptx through
python-pptx and introspect the slide tree rather than byte-compare.
The byte goldens live in tests/golden_fixtures/expected/ and are
regenerated via GOLDEN_UPDATE=1 when the renderer changes
intentionally.
"""

from __future__ import annotations

import io

from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
from tests.golden_fixtures.specs import CMA_SEA_POINT, FINANCE_MEMO


def _load(raw: bytes):
    from pptx import Presentation
    return Presentation(io.BytesIO(raw))


def _slide_text(slide) -> str:
    parts: list[str] = []
    for shape in slide.shapes:
        if shape.has_text_frame:
            for para in shape.text_frame.paragraphs:
                for run in para.runs:
                    if run.text:
                        parts.append(run.text)
    return " ".join(parts)


def _find_slide_by_title(prs, title_substr: str):
    for slide in prs.slides:
        text = _slide_text(slide)
        # Title is rendered as a run near the top; substring match is
        # sufficient because the deck has O(10) slides.
        if title_substr in text:
            return slide
    return None


class TestKeyFactsSlide:
    """CMA_SEA_POINT and FINANCE_MEMO both carry [FACT:...] markers.
    The deep render must emit a Key Facts slide for each."""

    def test_cma_emits_key_facts_slide(self):
        raw = RENDERERS["pptx"].render(CMA_SEA_POINT)
        prs = _load(raw)
        slide = _find_slide_by_title(prs, "Key Facts")
        assert slide is not None, (
            "Expected a Key Facts slide on the CMA deck (fixture "
            "has a [FACT:a1b2c3d4e5f6:google.com:knowledge_graph] "
            "marker)."
        )
        # The fact entry must carry the short-ref.
        body = _slide_text(slide)
        assert "[F1]" in body or "F1" in body

    def test_finance_memo_emits_key_facts_slide(self):
        raw = RENDERERS["pptx"].render(FINANCE_MEMO)
        prs = _load(raw)
        slide = _find_slide_by_title(prs, "Key Facts")
        assert slide is not None
        body = _slide_text(slide)
        # Two FACT markers in the finance memo — deadbeefdead
        # (answer_box) is one of them.
        assert "F1" in body


class TestSourcesSlide:
    """Sources slide is emitted when vault PROV markers are present;
    Web Sources slide is emitted when WEB markers are present.

    Wave 2 / G5c renderer revision: each marker type now gets its own
    appendix slide (Sources, Web Sources, Key Facts, Consulted
    Specialists) — matching the appendix shape used by DOCX, PDF, HTML,
    Markdown, and XLSX renderers. The original "two-column vault+web on
    one Sources slide" pre-G5c design was inconsistent with the other
    formats; the new split is uniform across the renderer fleet."""

    def test_cma_emits_sources_slide(self):
        raw = RENDERERS["pptx"].render(CMA_SEA_POINT)
        prs = _load(raw)
        # Sources slide carries vault entries
        sources_slide = _find_slide_by_title(prs, "Sources")
        assert sources_slide is not None
        # Web Sources slide carries web entries (separate slide post-G5c)
        web_slide = _find_slide_by_title(prs, "Web Sources")
        assert web_slide is not None, (
            "PPTX must emit a dedicated Web Sources slide when [WEB:...] "
            "markers exist (G5c separated the appendices to match other formats)"
        )
        web_body = _slide_text(web_slide)
        # Web Sources slide must surface the web domains for scanning
        assert "reuters.com" in web_body
        assert "bloomberg.com" in web_body

    def test_finance_memo_sources_slide_has_web_only(self):
        raw = RENDERERS["pptx"].render(FINANCE_MEMO)
        prs = _load(raw)
        # Web entries land on the dedicated Web Sources slide
        web_slide = _find_slide_by_title(prs, "Web Sources")
        assert web_slide is not None
        web_body = _slide_text(web_slide)
        assert "federalreserve.gov" in web_body
        assert "bloomberg.com" in web_body
        assert "cnbc.com" in web_body


class TestInlineMarkerSubstitution:
    """Before T12.P3 the PPTX renderer did not run
    apply_provenance_text_pass, so markers like [PROV:c1:f-1:5] or
    [WEB:3f1c3b95dec2:reuters.com:2026-04-18] leaked into slide
    text as raw strings. T12.P3 routes section bodies through
    replace_markers so they render as [V1] / [W1] / [F1] inline."""

    def test_raw_prov_marker_absent_from_slide_text(self):
        raw = RENDERERS["pptx"].render(CMA_SEA_POINT)
        prs = _load(raw)
        all_text = " ".join(_slide_text(s) for s in prs.slides)
        # Raw PROV marker must not leak.
        assert "[PROV:c1:f-1:5]" not in all_text
        assert "[PROV:c2:f-1:6]" not in all_text
        # Vault short_refs are bare digits ([1]/[2]) per
        # ProvenanceRecord.short_ref. They appear on the Sources
        # slide in the Vault column — the signal that substitution
        # ran end-to-end.
        assert "[1]" in all_text

    def test_raw_web_marker_absent_from_slide_text(self):
        raw = RENDERERS["pptx"].render(CMA_SEA_POINT)
        prs = _load(raw)
        all_text = " ".join(_slide_text(s) for s in prs.slides)
        assert "[WEB:3f1c3b95dec2:reuters.com:2026-04-18]" not in all_text
        assert "[WEB:abc123def456:bloomberg.com:2026-04-18]" not in all_text
        # Compact ref instead.
        assert "[W1]" in all_text or "W1" in all_text

    def test_raw_fact_marker_absent_from_slide_text(self):
        raw = RENDERERS["pptx"].render(FINANCE_MEMO)
        prs = _load(raw)
        all_text = " ".join(_slide_text(s) for s in prs.slides)
        assert (
            "[FACT:deadbeefdead:federalreserve.gov:answer_box]"
            not in all_text
        )
        assert "F1" in all_text


class TestWebSourceMetadataJoin:
    """When RenderSpec.web_source_metadata has a title for a url_hash
    referenced by a [WEB:...] marker, the Web Sources slide must
    surface ``domain — title (date)`` instead of the domain-only
    fallback. This is the T12.P1 thread carrying through to PPTX,
    now landing on the dedicated Web Sources slide post-G5c."""

    def test_cma_web_sources_show_title_when_metadata_present(self):
        raw = RENDERERS["pptx"].render(CMA_SEA_POINT)
        prs = _load(raw)
        slide = _find_slide_by_title(prs, "Web Sources")
        assert slide is not None
        body = _slide_text(slide)
        # Reuters fixture metadata carries a title.
        assert (
            "Cape Town luxury property holds firm in Q1" in body
        ), "Web Sources slide must pick up web_source_metadata title"


class TestDeckStructure:
    """Deck shape sanity checks — cover + TOC + per-section content
    + specialised slides at the end."""

    def test_deck_has_cover_toc_content_and_specialised_slides(self):
        raw = RENDERERS["pptx"].render(CMA_SEA_POINT)
        prs = _load(raw)
        slides = list(prs.slides)
        # Cover, TOC, N*(divider + content) = 2 + 4*2 = 10
        # + KeyFacts + Sources = 12.
        # Floor test — we may tune structure but must keep all
        # signal-bearing slides.
        assert len(slides) >= 10, (
            f"Expected at least 10 slides in a CMA deck with 4 "
            f"sections + Key Facts + Sources; got {len(slides)}"
        )
        # The last-3 slides should include Key Facts and Sources.
        tail_titles = [
            _slide_text(s)[:80] for s in slides[-4:]
        ]
        joined = " ".join(tail_titles)
        assert "Key Facts" in joined
        assert "Sources" in joined
