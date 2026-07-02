"""Phase G.1 (2026-05-16) — end-to-end native-footnote rendering.

Proves the wiring from ``RENDERERS['docx'].render(spec)`` through
``compose_native_footnotes`` → ``_create_docx`` → ``DocxChrome``
→ ``footnotes.xml``. A document with mixed PROV / WEB / FACT /
FIRM / CONSULT markers in the body should land with:

  * No bracket-marker tokens (``[1]``, ``[W1]``, ``[F1]``, etc.) in
    the visible body — those were the pre-G.1 fallback.
  * Real ``w:footnoteReference`` elements in document.xml.
  * Real ``w:footnote`` bodies in footnotes.xml carrying the
    citation text.
  * No ``## Sources`` / ``## Web Sources`` / etc. appendix
    paragraphs — the footnote bodies are the citation surface.
"""
from __future__ import annotations

import io
import zipfile
from xml.etree import ElementTree as ET

from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _read_xml(blob: bytes, path: str) -> ET.Element:
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        with z.open(path) as f:
            return ET.fromstring(f.read())


def _all_visible_text(blob: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        with z.open("word/document.xml") as f:
            root = ET.fromstring(f.read())
    return "".join(t.text or "" for t in root.iter(f"{{{W_NS}}}t"))


def test_prov_marker_lands_as_native_footnote_not_bracket():
    """Single PROV citation → one footnote reference + one footnote
    body. The body must contain the source_file_id; the visible text
    must NOT contain the ``[PROV:...]`` raw marker or the ``[1]``
    bracket fallback."""
    body = (
        "## Findings\n\n"
        "The lease term is 10 years with two five-year options "
        "[PROV:chunk-abc:source-file-123:5]."
    )
    spec = RenderSpec(
        title="Lease Review",
        content=body,
        sections=[],
        professional_format=False,
    )
    blob = RENDERERS["docx"].render(spec)

    # 1) footnotes.xml exists + has a user footnote (id >= 2).
    fn_root = _read_xml(blob, "word/footnotes.xml")
    user_fns = [
        fn for fn in fn_root.findall(f"{{{W_NS}}}footnote")
        if int(fn.get(f"{{{W_NS}}}id", "0")) >= 2
    ]
    assert len(user_fns) == 1, f"Expected 1 user footnote, got {len(user_fns)}"

    # 2) The footnote body must carry the source_file_id.
    body_text = "".join(
        t.text or "" for t in user_fns[0].iter(f"{{{W_NS}}}t")
    )
    assert "source-file-123" in body_text

    # 3) document.xml must reference the footnote.
    doc_root = _read_xml(blob, "word/document.xml")
    refs = list(doc_root.iter(f"{{{W_NS}}}footnoteReference"))
    assert refs, "No w:footnoteReference in body"

    # 4) The visible body must NOT contain the raw marker, the
    # ``[1]`` bracket fallback, OR a ``## Sources`` appendix.
    visible = _all_visible_text(blob)
    assert "[PROV:" not in visible, (
        "Raw PROV marker leaked into visible text — sentinel split "
        "broken"
    )
    assert "[1]" not in visible, (
        "Bracket-marker fallback still rendered — the native-footnote "
        "path should have replaced [1] with a w:footnoteReference"
    )
    assert "Sources" not in visible, (
        "Sources appendix appended even though native footnotes are "
        "active — the footnote bodies ARE the citation surface"
    )


def test_six_marker_types_each_get_own_footnote():
    """Body with one citation of each registered marker type → six
    native footnotes. Marker formats match the regexes in
    ``cyrenza.tools.artifact_synthesis.provenance``:

      * PROV    [PROV:chunk_id:source_file_id:page]
      * WEB     [WEB:<12-hex>:domain:YYYY-MM-DD]
      * FACT    [FACT:<6-24-hex>:source_id:kind]
      * CONSULT [CONSULT:<12-hex>:from:to]
      * FIRM    [FIRM:artifact_id:matter_or_topic]
      * CAPIQ   [CAPIQ:resource_id:YYYY-MM-DD]
    """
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
        title="Mixed Citations",
        content=body,
        sections=[],
        professional_format=False,
    )
    blob = RENDERERS["docx"].render(spec)
    fn_root = _read_xml(blob, "word/footnotes.xml")
    user_fns = [
        fn for fn in fn_root.findall(f"{{{W_NS}}}footnote")
        if int(fn.get(f"{{{W_NS}}}id", "0")) >= 2
    ]
    assert len(user_fns) == 6, (
        f"Expected 6 native footnotes (one per marker type), got "
        f"{len(user_fns)}"
    )


def test_no_markers_falls_back_to_legacy_path():
    """Without any markers the renderer should still produce a valid
    docx — and the footnotes.xml part either doesn't exist or
    contains only the spec-required separator footnotes."""
    spec = RenderSpec(
        title="No Citations",
        content="A short memo with no citations at all.",
        sections=[],
        professional_format=False,
    )
    blob = RENDERERS["docx"].render(spec)
    # docx must still be a valid zip.
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        names = z.namelist()
    assert "word/document.xml" in names
    # No user footnotes (id >= 2) should exist.
    if "word/footnotes.xml" in names:
        fn_root = _read_xml(blob, "word/footnotes.xml")
        user_fns = [
            fn for fn in fn_root.findall(f"{{{W_NS}}}footnote")
            if int(fn.get(f"{{{W_NS}}}id", "0")) >= 2
        ]
        assert not user_fns


def test_page_numbers_always_in_footer():
    """Phase G.1 — every DOCX gets Page X of Y, brand or no brand."""
    spec = RenderSpec(
        title="Memo", content="Body.", sections=[],
        professional_format=False,
    )
    blob = RENDERERS["docx"].render(spec)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        footer_names = [
            n for n in z.namelist()
            if "footer" in n and n.endswith(".xml")
        ]
        assert footer_names, "No footer part written"
        footer_xml = z.read(footer_names[0]).decode("utf-8")
    assert "PAGE" in footer_xml
    assert "NUMPAGES" in footer_xml


def test_headings_get_bookmarks_for_toc_resolution():
    """Phase G.1 — every heading carries a w:bookmarkStart so TOC
    field codes have something to resolve to."""
    body = (
        "# Executive Summary\n\n"
        "Top-line findings.\n\n"
        "# Detailed Findings\n\n"
        "Section content.\n\n"
        "# Conclusion\n\n"
        "Recommendation."
    )
    spec = RenderSpec(
        title="Memo", content=body, sections=[],
        professional_format=False,
    )
    blob = RENDERERS["docx"].render(spec)
    doc_root = _read_xml(blob, "word/document.xml")
    bookmarks = list(doc_root.iter(f"{{{W_NS}}}bookmarkStart"))
    assert len(bookmarks) >= 3, (
        f"Expected ≥3 heading bookmarks, got {len(bookmarks)}"
    )


def test_horizontal_rule_emits_pBdr_not_underscores():  # noqa: N802 — names the OOXML element under test
    """A `---` line in markdown must render as a real horizontal
    rule (w:pBdr) rather than the underscore-text hack."""
    body = (
        "Top paragraph.\n\n"
        "---\n\n"
        "Bottom paragraph."
    )
    spec = RenderSpec(
        title="Memo", content=body, sections=[],
        professional_format=False,
    )
    blob = RENDERERS["docx"].render(spec)
    doc_root = _read_xml(blob, "word/document.xml")
    # At least one w:bottom element from a w:pBdr.
    bottoms = list(doc_root.iter(f"{{{W_NS}}}bottom"))
    assert bottoms, "No w:bottom (paragraph border) emitted for ---"
    # And the visible text must not carry the underscore hack.
    visible = _all_visible_text(blob)
    assert "____________" not in visible


def test_inline_hyperlinks_emit_real_w_hyperlink():
    """`[text](url)` inline markdown must produce a clickable
    w:hyperlink with an external relationship."""
    body = "See [the SEC filing](https://www.sec.gov/Archives/edgar/data/123/foo.htm) for details."
    spec = RenderSpec(
        title="Memo", content=body, sections=[],
        professional_format=False,
    )
    blob = RENDERERS["docx"].render(spec)
    doc_root = _read_xml(blob, "word/document.xml")
    # Body must contain w:hyperlink, not just blue underlined text.
    hyperlinks = list(doc_root.iter(f"{{{W_NS}}}hyperlink"))
    assert hyperlinks, "Inline markdown link did not emit w:hyperlink"
    # The link text must be present in the body.
    visible = _all_visible_text(blob)
    assert "the SEC filing" in visible
