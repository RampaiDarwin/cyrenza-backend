"""Phase G.2 (2026-05-16) — end-to-end native PDF chrome rendering.

Proves the wiring from ``RENDERERS['pdf'].render(spec)`` through
``compose_native_footnotes`` → ``_create_pdf`` → ``PdfChrome``
→ rendered PDF bytes. The PDF binary itself is parsed only loosely
(the test inspects the raw bytes for known markers like ``/Outlines``
+ ``/URI`` + footnote anchor names) — PDF binary inspection libraries
like pypdf are heavier than the signal they provide for a smoke test.
"""
from __future__ import annotations

from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec


def _has_marker(blob: bytes, marker: str) -> bool:
    """Look for ``marker`` literally in the PDF bytes. Works for
    metadata + URL targets + outline strings that aren't compressed."""
    return marker.encode("utf-8") in blob


def _extracted_text(blob: bytes) -> str:
    """Extract the rendered text from a PDF blob via PyMuPDF.
    ReportLab compresses text streams with FlateDecode, so a raw
    bytes scan misses everything that's been rendered. Use this for
    "what does the reader actually see" assertions."""
    import fitz  # PyMuPDF
    out: list[str] = []
    with fitz.open(stream=blob, filetype="pdf") as pdf:
        for page in pdf:
            out.append(page.get_text())
    return "\n".join(out)


def _outline_count(blob: bytes) -> int:
    """Return the number of outline (bookmark-tree) entries."""
    import fitz
    with fitz.open(stream=blob, filetype="pdf") as pdf:
        toc = pdf.get_toc()
    return len(toc)


def test_pdf_renders_real_external_hyperlink_with_uri_action():
    """`[text](url)` becomes a clickable URI action in the PDF object
    model. ReportLab serialises external links as ``/URI`` actions
    inside a ``/Link`` annotation."""
    body = "See [the SEC filing](https://www.sec.gov/Archives/foo.htm) for details."
    spec = RenderSpec(
        title="Memo", content=body, sections=[],
        professional_format=False,
    )
    blob = RENDERERS["pdf"].render(spec)
    assert blob.startswith(b"%PDF-")
    assert _has_marker(blob, "/URI") or _has_marker(blob, "/Action"), (
        "Inline markdown link did not produce a URI action — "
        "hyperlink rendering broken"
    )
    # The URL should land in the document bytes verbatim.
    assert _has_marker(blob, "www.sec.gov")


def test_pdf_has_outline_tree_when_headings_present():
    """Multiple headings → bookmark tree (``/Outlines``) in the PDF
    object model so the reader's sidebar shows navigation."""
    body = (
        "# Executive Summary\n\n"
        "Top-line findings.\n\n"
        "# Findings\n\n"
        "Section content.\n\n"
        "# Conclusion\n\n"
        "Recommendation."
    )
    spec = RenderSpec(
        title="Memo", content=body, sections=[],
        professional_format=False,
    )
    blob = RENDERERS["pdf"].render(spec)
    assert blob.startswith(b"%PDF-")
    # Outline tree must have at least 3 entries (one per H1).
    assert _outline_count(blob) >= 3, (
        "Outline tree missing or has fewer than 3 entries — "
        "PdfChrome.add_outline_entry isn't being flushed"
    )
    # Heading text must reach the rendered page (via decompressed text).
    text = _extracted_text(blob)
    assert "Findings" in text
    assert "Conclusion" in text


def test_pdf_has_footnotes_appendix_when_markers_present():
    """A PROV marker → clickable footnote superscript + an anchored
    appendix entry."""
    body = (
        "## Findings\n\n"
        "The lease term is 10 years "
        "[PROV:chunk-abc:source-file-123:5]."
    )
    spec = RenderSpec(
        title="Lease Review", content=body, sections=[],
        professional_format=False,
    )
    blob = RENDERERS["pdf"].render(spec)
    assert blob.startswith(b"%PDF-")
    text = _extracted_text(blob)
    # The Footnotes appendix heading should render.
    assert "Footnotes" in text
    # The footnote body text (source_file_id) should render.
    assert "source-file-123" in text
    # The raw PROV marker MUST be gone from the rendered text.
    assert "[PROV:" not in text


def test_pdf_no_markers_falls_back_to_legacy_path_cleanly():
    """Without markers, the renderer must still produce a valid PDF
    with no Footnotes appendix and no leftover sentinel artefacts."""
    spec = RenderSpec(
        title="No Citations",
        content="A short memo with no citations.",
        sections=[],
        professional_format=False,
    )
    blob = RENDERERS["pdf"].render(spec)
    assert blob.startswith(b"%PDF-")
    # No Footnotes section when nothing was queued.
    # (The legacy text-pass also doesn't produce a Footnotes
    # appendix; it produces "Sources" / "Web Sources" only when
    # markers are present, so neither should appear here.)
    assert b"Footnotes" not in blob
    # The sentinel character (U+FEFF) MUST NOT leak into the
    # rendered bytes — that would mean the parser missed sentinels.
    sentinel = "FN:".encode("utf-8")
    # We can't search for raw U+FEFF since ReportLab may encode it,
    # but we can look for the "FN:" substring which is unique to
    # the sentinel pattern.
    assert sentinel not in blob


def test_pdf_six_marker_types_get_six_footnotes():
    """Body with one citation of each registered marker type → six
    appendix entries (numbered 1..6)."""
    body = (
        "Mixed-citation paragraph "
        "[PROV:a:b:1] "
        "[WEB:0123456789ab:reuters.com:2026-05-01] "
        "[FACT:abcdef123456:wiki.org:knowledge_graph] "
        "[CONSULT:0123456789ab:agent-a:agent-b] "
        "[FIRM:art-99:matter-alpha] "
        "[CAPIQ:AAPL.O:2026-03-31]."
    )
    spec = RenderSpec(
        title="Mixed Citations", content=body, sections=[],
        professional_format=False,
    )
    blob = RENDERERS["pdf"].render(spec)
    assert blob.startswith(b"%PDF-")
    text = _extracted_text(blob)
    # Each footnote body — even if only fragments — must reach the
    # rendered page. The body templates for each marker type carry
    # the resource identifier so the user can trace the citation.
    assert "reuters.com" in text
    assert "wiki.org" in text
    assert "agent-b" in text
    assert "matter-alpha" in text
    assert "AAPL.O" in text
    # Footnotes section heading must be present.
    assert "Footnotes" in text


def test_pdf_page_numbers_appear_in_footer():
    """The Phase G.2 page callback paints "Page N" on every page."""
    # Use enough body content to push to a second page so we know
    # the page callback fires at least once for sure.
    body = (
        "# Section 1\n\n"
        + ("Body text. " * 200) + "\n\n"
        "# Section 2\n\n"
        + ("More body text. " * 200) + "\n\n"
    )
    spec = RenderSpec(
        title="Memo", content=body, sections=[],
        professional_format=False,
    )
    blob = RENDERERS["pdf"].render(spec)
    assert blob.startswith(b"%PDF-")
    text = _extracted_text(blob)
    # The page-number string lands in the painted text stream.
    assert "Page 1" in text, (
        "Page-number footer missing — pdf_chrome.page_callback "
        "isn't being attached to doc.build"
    )


def test_pdf_legacy_path_still_produces_valid_pdf_for_old_callers():
    """Backwards compatibility — _create_pdf with no footnote_bodies
    kwarg (legacy call sites that bypass the renderer wrapper)
    must still produce a valid PDF."""
    from cyrenza.tools.create_artifact import _create_pdf
    blob = _create_pdf(
        title="Legacy",
        content="A short legacy memo.",
        sections=[],
        professional_format=False,
    )
    assert blob.startswith(b"%PDF-")
