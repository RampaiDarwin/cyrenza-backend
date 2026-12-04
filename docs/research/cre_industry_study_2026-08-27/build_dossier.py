from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parent
REPORT = ROOT / "report-source.md"
LEDGER = ROOT / "source-ledger.md"
OUTPUT = ROOT / "Cyrenza_CRE_End_to_End_Industry_Dossier_2026-08-27.docx"

INK = "171914"
MUTED = "65635E"
PAPER = "F5F0E7"
PAPER_LIGHT = "FBF8F2"
RUST = "A13E28"
RUST_LIGHT = "F0DED6"
SAGE = "DDE5DA"
LINE = "D7D0C5"
WHITE = "FFFFFF"

BODY_SERIF = "Georgia"
UI_SANS = "Arial"


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=70, start=90, bottom=70, end=90) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for edge, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{edge}"))
        if node is None:
            node = OxmlElement(f"w:{edge}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def set_run_font(run, name: str, size: float | None = None, color: str | None = None) -> None:
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), name)
    if size is not None:
        run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = RGBColor.from_string(color)


def set_paragraph_border(paragraph, side: str, color: str, size: int = 8, space: int = 4) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = p_pr.find(qn("w:pBdr"))
    if p_bdr is None:
        p_bdr = OxmlElement("w:pBdr")
        p_pr.append(p_bdr)
    edge = p_bdr.find(qn(f"w:{side}"))
    if edge is None:
        edge = OxmlElement(f"w:{side}")
        p_bdr.append(edge)
    edge.set(qn("w:val"), "single")
    edge.set(qn("w:sz"), str(size))
    edge.set(qn("w:space"), str(space))
    edge.set(qn("w:color"), color)


def add_field(paragraph, instruction: str) -> None:
    run = paragraph.add_run()
    fld_char_begin = OxmlElement("w:fldChar")
    fld_char_begin.set(qn("w:fldCharType"), "begin")
    instr_text = OxmlElement("w:instrText")
    instr_text.set(qn("xml:space"), "preserve")
    instr_text.text = instruction
    fld_char_end = OxmlElement("w:fldChar")
    fld_char_end.set(qn("w:fldCharType"), "end")
    run._r.extend([fld_char_begin, instr_text, fld_char_end])


def add_hyperlink(paragraph, text: str, url: str) -> None:
    part = paragraph.part
    rel_id = part.relate_to(
        url,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), rel_id)
    new_run = OxmlElement("w:r")
    r_pr = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), RUST)
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    r_pr.extend([color, underline])
    new_run.append(r_pr)
    text_node = OxmlElement("w:t")
    text_node.text = text
    new_run.append(text_node)
    hyperlink.append(new_run)
    paragraph._p.append(hyperlink)


INLINE_PATTERN = re.compile(r"(\*\*.+?\*\*|\*.+?\*|\[S[^\]]+\])")


def add_inline(paragraph, text: str, base_size: float = 9.4) -> None:
    cursor = 0
    for match in INLINE_PATTERN.finditer(text):
        if match.start() > cursor:
            run = paragraph.add_run(text[cursor : match.start()])
            set_run_font(run, BODY_SERIF, base_size, INK)
        token = match.group(0)
        if token.startswith("**"):
            run = paragraph.add_run(token[2:-2])
            set_run_font(run, BODY_SERIF, base_size, INK)
            run.bold = True
        elif token.startswith("*"):
            run = paragraph.add_run(token[1:-1])
            set_run_font(run, BODY_SERIF, base_size, INK)
            run.italic = True
        else:
            run = paragraph.add_run(token)
            set_run_font(run, UI_SANS, max(7.2, base_size - 1.2), RUST)
            run.bold = True
        cursor = match.end()
    if cursor < len(text):
        run = paragraph.add_run(text[cursor:])
        set_run_font(run, BODY_SERIF, base_size, INK)


def configure_document(doc: Document) -> None:
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(1.8)
    section.bottom_margin = Cm(1.7)
    section.left_margin = Cm(1.85)
    section.right_margin = Cm(1.85)
    section.header_distance = Cm(0.8)
    section.footer_distance = Cm(0.8)
    section.different_first_page_header_footer = True

    normal = doc.styles["Normal"]
    normal.font.name = BODY_SERIF
    normal._element.rPr.rFonts.set(qn("w:ascii"), BODY_SERIF)
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), BODY_SERIF)
    normal.font.size = Pt(9.4)
    normal.font.color.rgb = RGBColor.from_string(INK)
    normal.paragraph_format.space_after = Pt(4.2)
    normal.paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    normal.paragraph_format.line_spacing = 1.08

    for style_name, size, color, before, after in (
        ("Title", 34, INK, 0, 12),
        ("Heading 1", 23, INK, 12, 9),
        ("Heading 2", 13, RUST, 11, 5),
        ("Heading 3", 10.5, INK, 8, 3),
    ):
        style = doc.styles[style_name]
        style.font.name = BODY_SERIF if style_name in {"Title", "Heading 1"} else UI_SANS
        style._element.rPr.rFonts.set(qn("w:ascii"), style.font.name)
        style._element.rPr.rFonts.set(qn("w:hAnsi"), style.font.name)
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor.from_string(color)
        style.font.bold = True
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.keep_together = True
        style.paragraph_format.page_break_before = False

    doc.styles["Heading 2"].font.all_caps = False
    doc.styles["Heading 3"].font.bold = True

    if "Small label" not in doc.styles:
        label = doc.styles.add_style("Small label", WD_STYLE_TYPE.PARAGRAPH)
        label.font.name = UI_SANS
        label._element.rPr.rFonts.set(qn("w:ascii"), UI_SANS)
        label._element.rPr.rFonts.set(qn("w:hAnsi"), UI_SANS)
        label.font.size = Pt(7.3)
        label.font.bold = True
        label.font.color.rgb = RGBColor.from_string(RUST)
        label.font.all_caps = True
        label.paragraph_format.space_after = Pt(3)

    if "Callout" not in doc.styles:
        callout = doc.styles.add_style("Callout", WD_STYLE_TYPE.PARAGRAPH)
        callout.font.name = BODY_SERIF
        callout._element.rPr.rFonts.set(qn("w:ascii"), BODY_SERIF)
        callout._element.rPr.rFonts.set(qn("w:hAnsi"), BODY_SERIF)
        callout.font.size = Pt(12.2)
        callout.font.italic = True
        callout.font.color.rgb = RGBColor.from_string(INK)
        callout.paragraph_format.left_indent = Cm(0.45)
        callout.paragraph_format.right_indent = Cm(0.3)
        callout.paragraph_format.space_before = Pt(8)
        callout.paragraph_format.space_after = Pt(9)

    doc.settings.odd_and_even_pages_header_footer = True
    for sec in doc.sections:
        configure_header_footer(sec)

    props = doc.core_properties
    props.title = "Commercial Real Estate, End to End"
    props.subject = "A foundational industry anatomy for Cyrenza, Inc."
    props.author = "Cyrenza, Inc."
    props.keywords = "commercial real estate, professional work, industry anatomy, Cyrenza"


def configure_header_footer(section) -> None:
    header = section.header
    p = header.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r = p.add_run("FOUNDATIONAL INDUSTRY DOSSIER  ·  27 AUGUST 2026")
    set_run_font(r, UI_SANS, 6.8, MUTED)
    r.bold = True
    set_paragraph_border(p, "bottom", LINE, size=5, space=3)
    even_header = section.even_page_header
    even_p = even_header.paragraphs[0]
    even_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    even_r = even_p.add_run("FOUNDATIONAL INDUSTRY DOSSIER  ·  27 AUGUST 2026")
    set_run_font(even_r, UI_SANS, 6.8, MUTED)
    even_r.bold = True
    set_paragraph_border(even_p, "bottom", LINE, size=5, space=3)

    configure_footer(section.footer)
    configure_footer(section.even_page_footer)


def configure_footer(footer) -> None:
    table = footer.add_table(rows=1, cols=3, width=Inches(6.8))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    left, center, right = table.rows[0].cells
    for cell in (left, center, right):
        set_cell_margins(cell, 0, 0, 0, 0)
    p_left = left.paragraphs[0]
    r = p_left.add_run("CYRENZA, INC.")
    set_run_font(r, UI_SANS, 6.7, MUTED)
    r.bold = True
    p_center = center.paragraphs[0]
    p_center.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p_center.add_run("COMMERCIAL REAL ESTATE, END TO END")
    set_run_font(r, UI_SANS, 6.7, MUTED)
    p_right = right.paragraphs[0]
    p_right.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r = p_right.add_run("PAGE ")
    set_run_font(r, UI_SANS, 6.7, MUTED)
    add_field(p_right, "PAGE")


def add_cover(doc: Document) -> None:
    p = doc.add_paragraph(style="Small label")
    p.paragraph_format.space_after = Pt(34)
    r = p.add_run("CYRENZA")
    set_run_font(r, UI_SANS, 9, RUST)
    r.bold = True

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run("COMMERCIAL")
    set_run_font(r, BODY_SERIF, 36, INK)
    r.bold = True
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run("REAL ESTATE,")
    set_run_font(r, BODY_SERIF, 36, INK)
    r.bold = True
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(14)
    r = p.add_run("END TO END")
    set_run_font(r, BODY_SERIF, 36, RUST)
    r.bold = True

    line = doc.add_paragraph()
    set_paragraph_border(line, "top", RUST, size=16, space=1)
    line.paragraph_format.space_after = Pt(15)

    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(18)
    r = p.add_run("A foundational industry anatomy for Cyrenza, Inc.")
    set_run_font(r, BODY_SERIF, 15.5, INK)
    r.italic = True

    table = doc.add_table(rows=2, cols=3)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    concepts = [
        ("PLACE", "land · building · systems"),
        ("RIGHTS", "title · lease · permission"),
        ("USE", "occupation · service · utility"),
        ("ECONOMICS", "income · cost · capital"),
        ("AUTHORITY", "mandate · judgment · decision"),
        ("EVIDENCE", "source · version · outcome"),
    ]
    for cell, (label, detail) in zip(
        [c for row in table.rows for c in row.cells], concepts, strict=True,
    ):
        set_cell_shading(cell, PAPER)
        set_cell_margins(cell, 110, 120, 110, 120)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run(label)
        set_run_font(r, UI_SANS, 7.3, RUST)
        r.bold = True
        p = cell.add_paragraph()
        p.paragraph_format.space_after = Pt(0)
        r = p.add_run(detail)
        set_run_font(r, BODY_SERIF, 8.0, INK)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(22)
    p.paragraph_format.space_after = Pt(3)
    r = p.add_run("PREPARED FOR")
    set_run_font(r, UI_SANS, 7.2, RUST)
    r.bold = True
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run("Darwin Rampai · Founder, Cyrenza, Inc.")
    set_run_font(r, BODY_SERIF, 10.5, INK)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run("Research date 27 August 2026 · Version 1.0")
    set_run_font(r, UI_SANS, 7.5, MUTED)

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.left_indent = Cm(0.35)
    p.paragraph_format.right_indent = Cm(0.35)
    p.paragraph_format.space_after = Pt(0)
    set_paragraph_border(p, "left", RUST, size=18, space=7)
    r = p.add_run(
        "Public-evidence foundation. No fabricated interviews, workflow-time estimates, "
        "willingness-to-pay claims or assertions of current Cyrenza capability."
    )
    set_run_font(r, BODY_SERIF, 8.4, MUTED)

    doc.add_page_break()


def add_contents(doc: Document, headings: list[str]) -> None:
    p = doc.add_paragraph(style="Small label")
    p.add_run("READING MAP")
    h = doc.add_paragraph()
    r = h.add_run("How to use this dossier")
    set_run_font(r, BODY_SERIF, 24, INK)
    r.bold = True
    p = doc.add_paragraph()
    add_inline(
        p,
        "The study begins with the industry rather than Cyrenza’s current architecture. "
        "It separates the physical asset, rights, use, operations, capital and institutional authority; "
        "then maps the professional work that connects them.",
        10.2,
    )

    p = doc.add_paragraph(style="Callout")
    p.add_run(
        "A Deal is an episode that changes a CRE position. It is not the whole position, "
        "the whole property, or the whole industry."
    )
    set_paragraph_border(p, "left", RUST, size=18, space=7)

    doc.add_paragraph("CONTENTS", style="Small label")
    table = doc.add_table(rows=0, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    for idx, heading in enumerate(headings, start=1):
        row = table.add_row()
        row.cells[0].width = Cm(1.1)
        row.cells[1].width = Cm(15.0)
        for cell in row.cells:
            set_cell_margins(cell, 48, 50, 48, 50)
        p1 = row.cells[0].paragraphs[0]
        p1.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        r = p1.add_run(f"{idx:02d}")
        set_run_font(r, UI_SANS, 7.5, RUST)
        r.bold = True
        p2 = row.cells[1].paragraphs[0]
        display_heading = re.sub(r"^\d+\.\s+", "", heading)
        r = p2.add_run(display_heading)
        set_run_font(r, BODY_SERIF, 8.8, INK)
    doc.add_page_break()


def markdown_table(lines: list[str], start: int) -> tuple[list[list[str]], int]:
    rows: list[list[str]] = []
    i = start
    while i < len(lines) and lines[i].strip().startswith("|"):
        row = [part.strip() for part in lines[i].strip().strip("|").split("|")]
        if not all(re.fullmatch(r":?-{3,}:?", part) for part in row):
            rows.append(row)
        i += 1
    return rows, i


def add_table(doc: Document, rows: list[list[str]]) -> None:
    if not rows:
        return
    width = max(len(r) for r in rows)
    table = doc.add_table(rows=0, cols=width)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    for r_idx, row_data in enumerate(rows):
        row = table.add_row()
        tr_pr = row._tr.get_or_add_trPr()
        cant_split = OxmlElement("w:cantSplit")
        tr_pr.append(cant_split)
        for c_idx in range(width):
            cell = row.cells[c_idx]
            set_cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
            if r_idx == 0:
                set_cell_shading(cell, INK)
            elif r_idx % 2 == 0:
                set_cell_shading(cell, PAPER_LIGHT)
            value = row_data[c_idx] if c_idx < len(row_data) else ""
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            add_inline(p, value, 7.4 if width >= 4 else 7.8)
            for run in p.runs:
                if r_idx == 0:
                    run.font.color.rgb = RGBColor.from_string(WHITE)
                    run.font.bold = True
                    set_run_font(run, UI_SANS, 7.1, WHITE)
        if r_idx == 0:
            set_repeat_table_header(row)
    table.rows[0]._tr.get_or_add_trPr()
    after = doc.add_paragraph()
    after.paragraph_format.space_after = Pt(2)


def add_markdown_body(doc: Document, markdown: str) -> None:
    lines = markdown.splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "# Executive conclusion")
    lines = lines[start:]
    i = 0
    while i < len(lines):
        raw = lines[i].rstrip()
        stripped = raw.strip()
        if not stripped or stripped == "---":
            i += 1
            continue
        if stripped.startswith("|"):
            rows, i = markdown_table(lines, i)
            add_table(doc, rows)
            continue
        if stripped.startswith("# "):
            p = doc.add_paragraph(stripped[2:], style="Heading 1")
            set_paragraph_border(p, "bottom", RUST, size=11, space=4)
            i += 1
            continue
        if stripped.startswith("## "):
            doc.add_paragraph(stripped[3:], style="Heading 2")
            i += 1
            continue
        if stripped.startswith("### "):
            doc.add_paragraph(stripped[4:], style="Heading 3")
            i += 1
            continue
        if stripped.startswith("> "):
            p = doc.add_paragraph(style="Callout")
            add_inline(p, stripped[2:], 12.2)
            set_paragraph_border(p, "left", RUST, size=18, space=7)
            i += 1
            continue
        if stripped.startswith("- "):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.72)
            p.paragraph_format.first_line_indent = Cm(-0.42)
            p.paragraph_format.space_after = Pt(1.8)
            bullet = p.add_run("•  ")
            set_run_font(bullet, UI_SANS, 8.7, INK)
            add_inline(p, stripped[2:], 9.1)
            i += 1
            continue
        numbered = re.match(r"^(\d+)\.\s+(.+)$", stripped)
        if numbered:
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.82)
            p.paragraph_format.first_line_indent = Cm(-0.55)
            p.paragraph_format.space_after = Pt(1.8)
            number = p.add_run(f"{numbered.group(1)}.  ")
            set_run_font(number, UI_SANS, 8.1, RUST)
            number.bold = True
            add_inline(p, numbered.group(2), 9.1)
            i += 1
            continue

        para_parts = [stripped]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if (
                not nxt
                or nxt == "---"
                or nxt.startswith("#")
                or nxt.startswith("|")
                or nxt.startswith("> ")
                or nxt.startswith("- ")
                or re.match(r"^\d+\.\s+", nxt)
            ):
                break
            para_parts.append(nxt)
            i += 1
        text = " ".join(para_parts)
        p = doc.add_paragraph()
        add_inline(p, text)


def parse_sources() -> list[tuple[str, str, str]]:
    sources: list[tuple[str, str, str]] = []
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        if not re.match(r"^\| S\d{2} \|", line):
            continue
        parts = [part.strip() for part in line.strip().strip("|").split("|")]
        if len(parts) >= 5:
            sources.append((parts[0], parts[1], parts[4]))
    return sources


def add_source_register(doc: Document) -> None:
    doc.add_page_break()
    p = doc.add_paragraph("Evidence register", style="Heading 1")
    set_paragraph_border(p, "bottom", RUST, size=11, space=4)
    p = doc.add_paragraph()
    add_inline(
        p,
        "Primary public evidence used in the dossier. Each source is applied within its stated "
        "jurisdiction, denominator and professional population. Vendor pages establish existing "
        "category boundaries, not independent product performance.",
    )
    for source_id, title, url in parse_sources():
        table = doc.add_table(rows=1, cols=2)
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        table.columns[0].width = Cm(1.15)
        table.columns[1].width = Cm(15.2)
        left, right = table.rows[0].cells
        set_cell_shading(left, RUST_LIGHT)
        set_cell_margins(left, 70, 70, 70, 70)
        set_cell_margins(right, 70, 95, 70, 95)
        p_left = left.paragraphs[0]
        r = p_left.add_run(source_id)
        set_run_font(r, UI_SANS, 7.1, RUST)
        r.bold = True
        p_right = right.paragraphs[0]
        p_right.paragraph_format.space_after = Pt(1)
        r = p_right.add_run(title.replace("*", ""))
        set_run_font(r, BODY_SERIF, 8.0, INK)
        r.bold = True
        p_url = right.add_paragraph()
        p_url.paragraph_format.space_after = Pt(0)
        add_hyperlink(p_url, url, url)
        for run in p_url.runs:
            set_run_font(run, UI_SANS, 6.6, RUST)


def fix_headers_after_sections(doc: Document) -> None:
    for section in doc.sections:
        configure_header_footer(section)


def main() -> None:
    report_text = REPORT.read_text(encoding="utf-8")
    h1s = [
        line[2:].strip()
        for line in report_text.splitlines()
        if line.startswith("# ") and line.strip() not in {"# COMMERCIAL REAL ESTATE, END TO END"}
    ]
    doc = Document()
    configure_document(doc)
    add_cover(doc)
    add_contents(doc, h1s)
    add_markdown_body(doc, report_text)
    add_source_register(doc)
    doc.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    main()
