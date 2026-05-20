"""Phase G.1 batch 2 (2026-05-17) — DOCX section breaks + table
captions + list-of-tables.

Closes the deferred-from-G.1 items:

  * ``DocxChrome.add_section_break(section_type='nextPage')`` emits
    a real ``w:sectPr`` instead of the bare ``w:br type="page"``
    page break the pre-batch-2 builder used.
  * ``DocxChrome.add_table_caption(caption_text=...)`` writes an
    auto-numbered "Table N: caption" paragraph above the table +
    registers a bookmark for cross-reference.
  * ``DocxChrome.add_list_of_tables()`` flushes every registered
    caption as a clickable internal hyperlink at end-of-doc.

Plus the wiring into ``_create_docx`` — markdown tables auto-derive
captions, cover→TOC + TOC→exec-summary transitions are real section
breaks, list-of-tables emitted before save.
"""
from __future__ import annotations

import io
import zipfile
from xml.etree import ElementTree as ET

from docx import Document

from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
from cyrenza.tools.artifact_renderers._docx_chrome import DocxChrome


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _save(doc) -> bytes:
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _read_doc_xml(blob: bytes) -> ET.Element:
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        return ET.fromstring(z.read("word/document.xml"))


# ---------------------------------------------------------------------------
# Section breaks.
# ---------------------------------------------------------------------------


def test_section_break_emits_real_sectPr_element():
    doc = Document()
    chrome = DocxChrome(doc=doc)
    doc.add_paragraph("Before.")
    chrome.add_section_break(section_type="nextPage")
    doc.add_paragraph("After.")
    blob = _save(doc)
    root = _read_doc_xml(blob)
    # At least one w:sectPr inside a w:pPr (NOT the document-final
    # sectPr that python-docx auto-emits).
    sect_prs = list(root.iter(f"{{{W_NS}}}sectPr"))
    assert len(sect_prs) >= 1
    # The section type 'nextPage' should be present.
    sect_types = [
        t.get(f"{{{W_NS}}}val")
        for t in root.iter(f"{{{W_NS}}}type")
    ]
    assert "nextPage" in sect_types


def test_section_break_accepts_continuous_type():
    doc = Document()
    chrome = DocxChrome(doc=doc)
    chrome.add_section_break(section_type="continuous")
    blob = _save(doc)
    root = _read_doc_xml(blob)
    sect_types = [
        t.get(f"{{{W_NS}}}val")
        for t in root.iter(f"{{{W_NS}}}type")
    ]
    assert "continuous" in sect_types


# ---------------------------------------------------------------------------
# Table captions.
# ---------------------------------------------------------------------------


def test_table_caption_assigns_monotonic_numbers():
    doc = Document()
    chrome = DocxChrome(doc=doc)
    n1 = chrome.add_table_caption(caption_text="Quarterly revenue")
    n2 = chrome.add_table_caption(caption_text="Headcount by region")
    n3 = chrome.add_table_caption(caption_text="Comp comps")
    assert (n1, n2, n3) == (1, 2, 3)


def test_table_caption_writes_label_text_to_document():
    doc = Document()
    chrome = DocxChrome(doc=doc)
    chrome.add_table_caption(caption_text="Quarterly revenue")
    blob = _save(doc)
    root = _read_doc_xml(blob)
    body_text = "".join(t.text or "" for t in root.iter(f"{{{W_NS}}}t"))
    assert "Table 1: " in body_text
    assert "Quarterly revenue" in body_text


def test_table_caption_registers_bookmark_for_cross_reference():
    doc = Document()
    chrome = DocxChrome(doc=doc)
    chrome.add_table_caption(caption_text="x")
    blob = _save(doc)
    root = _read_doc_xml(blob)
    bm_names = [
        b.get(f"{{{W_NS}}}name")
        for b in root.iter(f"{{{W_NS}}}bookmarkStart")
    ]
    assert any(name and name.startswith("_Toc_Table_") for name in bm_names)


# ---------------------------------------------------------------------------
# List of Tables.
# ---------------------------------------------------------------------------


def test_list_of_tables_no_op_when_no_captions():
    doc = Document()
    chrome = DocxChrome(doc=doc)
    chrome.add_list_of_tables()  # should not raise + should not add a heading
    blob = _save(doc)
    root = _read_doc_xml(blob)
    body_text = "".join(t.text or "" for t in root.iter(f"{{{W_NS}}}t"))
    assert "List of Tables" not in body_text


def test_list_of_tables_writes_clickable_link_per_caption():
    doc = Document()
    chrome = DocxChrome(doc=doc)
    chrome.add_table_caption(caption_text="Quarterly revenue")
    chrome.add_table_caption(caption_text="Headcount by region")
    chrome.add_list_of_tables()
    blob = _save(doc)
    root = _read_doc_xml(blob)
    body_text = "".join(t.text or "" for t in root.iter(f"{{{W_NS}}}t"))
    assert "List of Tables" in body_text
    assert "Table 1: Quarterly revenue" in body_text
    assert "Table 2: Headcount by region" in body_text
    # Each LoT line should be an internal hyperlink with w:anchor.
    anchors = [
        h.get(f"{{{W_NS}}}anchor")
        for h in root.iter(f"{{{W_NS}}}hyperlink")
        if h.get(f"{{{W_NS}}}anchor")
    ]
    assert len([a for a in anchors if a.startswith("_Toc_Table_")]) >= 2


def test_list_of_tables_custom_heading():
    doc = Document()
    chrome = DocxChrome(doc=doc)
    chrome.add_table_caption(caption_text="x")
    chrome.add_list_of_tables(heading="Tabelas")
    blob = _save(doc)
    body_text = "".join(
        t.text or "" for t in _read_doc_xml(blob).iter(f"{{{W_NS}}}t")
    )
    assert "Tabelas" in body_text


# ---------------------------------------------------------------------------
# End-to-end via the registered renderer.
# ---------------------------------------------------------------------------


def test_e2e_markdown_table_gets_auto_numbered_caption():
    """A markdown table in the body should land with an auto-numbered
    caption above + a LoT entry at end-of-doc."""
    body = (
        "## Findings\n\n"
        "| Metric | Q1 | Q2 |\n"
        "|--------|----|----|\n"
        "| Revenue | 10 | 12 |\n"
        "| Margin | 0.18 | 0.21 |\n"
    )
    spec = RenderSpec(
        title="Memo", content=body, sections=[],
        professional_format=False,
    )
    blob = RENDERERS["docx"].render(spec)
    body_text = "".join(
        t.text or "" for t in _read_doc_xml(blob).iter(f"{{{W_NS}}}t")
    )
    # Auto-numbered caption present.
    assert "Table 1: " in body_text
    # List of Tables surface emitted at the end.
    assert "List of Tables" in body_text


def test_e2e_professional_format_uses_section_breaks_not_page_breaks_for_cover_to_toc():
    """Cover → TOC → exec summary transitions should use w:sectPr
    (section breaks) so each surface can carry its own header /
    footer / orientation."""
    body = (
        "# Section A\n\nLong body content that triggers professional-"
        "format mode. " * 50
    )
    spec = RenderSpec(
        title="Big Memo", content=body, sections=[],
        professional_format=True,
    )
    blob = RENDERERS["docx"].render(spec)
    root = _read_doc_xml(blob)
    sect_prs = list(root.iter(f"{{{W_NS}}}sectPr"))
    # Professional-format mode adds Cover → TOC + TOC → ExecSummary
    # section breaks = 2 explicit + 1 trailing document sectPr.
    assert len(sect_prs) >= 2
    sect_types = [
        t.get(f"{{{W_NS}}}val")
        for t in root.iter(f"{{{W_NS}}}type")
    ]
    # At least two of them are nextPage.
    assert sect_types.count("nextPage") >= 2
