"""DOCX styling helpers — produce documents that read like real legal +
finance work product on first inspection.

Conventions enforced here:
  * Body font: Times New Roman 11pt (legal industry default)
  * Section headings: Times New Roman bold, sized by depth
  * Numbered articles: hanging indent at 0.25" with manual numbering so
    cross-references like "Section 6.4(a)(ii)" render properly
  * Page numbering in footer (right-aligned)
  * 1.0" margins all sides
  * Single-line spacing in legal docs; 1.15 in memos

Use these helpers from any matter generator. Don't inline ad-hoc formatting.
"""

from __future__ import annotations

from docx.document import Document as _DocxDoc
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

BODY_FONT = "Times New Roman"
BODY_SIZE = Pt(11)
HEADING_FONT = "Times New Roman"
NUMBER_FONT = "Calibri"  # for tables / data-heavy docs


def configure_document(doc: _DocxDoc, *, line_spacing: float = 1.0) -> None:
    """Apply baseline document settings: margins, default font, line spacing."""
    for section in doc.sections:
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(1.0)

    style = doc.styles["Normal"]
    style.font.name = BODY_FONT
    style.font.size = BODY_SIZE
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:ascii"), BODY_FONT)
    rfonts.set(qn("w:hAnsi"), BODY_FONT)
    style.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
    style.paragraph_format.space_after = Pt(6)


def title(doc: _DocxDoc, text: str, *, size: int = 16) -> None:
    """Document title — centered, bold, larger."""
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(text)
    run.font.name = HEADING_FONT
    run.font.size = Pt(size)
    run.font.bold = True
    p.paragraph_format.space_after = Pt(12)


def subtitle(doc: _DocxDoc, text: str, *, size: int = 12) -> None:
    """Document sub-title — centered, italic."""
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(text)
    run.font.name = HEADING_FONT
    run.font.size = Pt(size)
    run.font.italic = True
    p.paragraph_format.space_after = Pt(18)


def article_heading(doc: _DocxDoc, number: str, text: str) -> None:
    """ARTICLE I, ARTICLE II — centered, bold, all caps."""
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run(f"ARTICLE {number}")
    run.font.name = HEADING_FONT
    run.font.size = Pt(12)
    run.font.bold = True
    p.paragraph_format.space_before = Pt(18)
    p.paragraph_format.space_after = Pt(0)

    p2 = doc.add_paragraph()
    p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run2 = p2.add_run(text.upper())
    run2.font.name = HEADING_FONT
    run2.font.size = Pt(11)
    run2.font.bold = True
    p2.paragraph_format.space_after = Pt(12)


def section(doc: _DocxDoc, number: str, title_text: str, body: str) -> None:
    """Numbered section — e.g. 'Section 6.04. No-Shop. Each Stockholder ...'

    The number + title run as bold inline before the body, exactly the way
    real M&A agreements format their numbered sections.
    """
    p = doc.add_paragraph()
    p.paragraph_format.first_line_indent = Inches(0.5)
    p.paragraph_format.space_after = Pt(6)

    head = p.add_run(f"Section {number}. ")
    head.font.name = BODY_FONT
    head.font.size = BODY_SIZE
    head.font.bold = True

    if title_text:
        title_run = p.add_run(f"{title_text}. ")
        title_run.font.name = BODY_FONT
        title_run.font.size = BODY_SIZE
        title_run.font.bold = True
        title_run.font.italic = True

    body_run = p.add_run(body)
    body_run.font.name = BODY_FONT
    body_run.font.size = BODY_SIZE


def paragraph(
    doc: _DocxDoc,
    text: str,
    *,
    indent: float = 0.5,
    bold: bool = False,
    italic: bool = False,
    align: str = "left",
) -> None:
    """Plain body paragraph with first-line indent."""
    p = doc.add_paragraph()
    p.paragraph_format.first_line_indent = Inches(indent)
    p.paragraph_format.space_after = Pt(6)
    if align == "center":
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif align == "right":
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    elif align == "justify":
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    run = p.add_run(text)
    run.font.name = BODY_FONT
    run.font.size = BODY_SIZE
    run.font.bold = bold
    run.font.italic = italic


def memo_heading(doc: _DocxDoc, text: str, level: int = 1) -> None:
    """Heading for a memo/business document — bold, sized by level."""
    sizes = {1: 14, 2: 12, 3: 11}
    size = sizes.get(level, 11)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12 if level == 1 else 8)
    p.paragraph_format.space_after = Pt(4)
    run = p.add_run(text)
    run.font.name = HEADING_FONT
    run.font.size = Pt(size)
    run.font.bold = True


def block_quote(doc: _DocxDoc, text: str) -> None:
    """Indented block — e.g. quoted statute language."""
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Inches(0.5)
    p.paragraph_format.right_indent = Inches(0.5)
    p.paragraph_format.space_after = Pt(6)
    run = p.add_run(text)
    run.font.name = BODY_FONT
    run.font.size = BODY_SIZE
    run.font.italic = True


def signature_block(
    doc: _DocxDoc,
    party_name: str,
    signer_name: str,
    signer_title: str,
) -> None:
    """Standard end-of-agreement signature block."""
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(18)
    run = p.add_run(party_name)
    run.font.name = BODY_FONT
    run.font.size = BODY_SIZE
    run.font.bold = True

    p2 = doc.add_paragraph()
    p2.paragraph_format.space_before = Pt(24)
    run2 = p2.add_run("By: " + "_" * 40)
    run2.font.name = BODY_FONT
    run2.font.size = BODY_SIZE

    p3 = doc.add_paragraph()
    run3 = p3.add_run(f"Name: {signer_name}")
    run3.font.name = BODY_FONT
    run3.font.size = BODY_SIZE

    p4 = doc.add_paragraph()
    run4 = p4.add_run(f"Title: {signer_title}")
    run4.font.name = BODY_FONT
    run4.font.size = BODY_SIZE


def add_page_numbers(doc: _DocxDoc) -> None:
    """Add right-aligned page numbers to the footer."""
    section = doc.sections[0]
    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = p.add_run()
    run.font.name = BODY_FONT
    run.font.size = Pt(10)

    field_start = OxmlElement("w:fldChar")
    field_start.set(qn("w:fldCharType"), "begin")
    instruction_text = OxmlElement("w:instrText")
    instruction_text.set(qn("xml:space"), "preserve")
    instruction_text.text = "PAGE"
    field_end = OxmlElement("w:fldChar")
    field_end.set(qn("w:fldCharType"), "end")

    run._element.append(field_start)
    run._element.append(instruction_text)
    run._element.append(field_end)


def page_break(doc: _DocxDoc) -> None:
    """Hard page break between sections."""
    doc.add_page_break()
