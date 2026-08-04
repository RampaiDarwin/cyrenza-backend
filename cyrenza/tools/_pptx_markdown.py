"""PPTXBuilder markdown renderer — body + table + inline runs.

Plan-3 Item #9 split: extracted from
:mod:`cyrenza.tools.pptx_builder` per Core Principle #5. The
``PPTXBuilder`` class kept these as instance methods which mixed
markdown parsing (a self-contained concern) with the slide-builder
class. This module pulls them out as module-level functions taking
the builder as their first argument — the builder owns colors,
font_family, and layout constants.

No behaviour change. The originals on ``PPTXBuilder`` become 1-line
dispatchers to the helpers here.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import structlog

if TYPE_CHECKING:  # pragma: no cover
    from cyrenza.tools.pptx_builder import PPTXBuilder

logger = structlog.get_logger(__name__)


_INLINE = re.compile(
    r"(\*\*\*(.+?)\*\*\*)"
    r"|(\*\*(.+?)\*\*)"
    r"|(\*(.+?)\*)"
    r"|(`(.+?)`)"
    r"|(\[([^\]]+)\]\([^)]+\))"
)

_PIPE_TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")


def render_markdown_body(
    builder: PPTXBuilder,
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
        origin_x = builder.MARGIN
    if origin_y is None:
        origin_y = builder.BODY_TOP
    if width is None:
        width = builder.CW
    if height is None:
        height = builder.SH - builder.BODY_TOP - builder._Inches(0.9)

    tb = slide.shapes.add_textbox(origin_x, origin_y, width, height)
    tf = tb.text_frame
    tf.word_wrap = True

    lines = (body or "").splitlines()
    first_para = True

    def _push_para(text: str, *, bold: bool = False, bullet: bool = False, size: int = 14) -> None:
        nonlocal first_para
        para = tf.paragraphs[0] if first_para else tf.add_paragraph()
        first_para = False
        display = ("• " + text) if bullet else text
        fmt_runs(builder, para, display, size=size, bold=bold)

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
            render_table(builder, slide, t_rows, origin_x, origin_y, width)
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


def render_table(
    builder: PPTXBuilder,
    slide,
    rows: list[list[str]],
    x,
    y,
    w,
) -> None:
    if not rows:
        return
    inches, points = builder._Inches, builder._Pt
    ncols = max(len(r) for r in rows)
    nrows = len(rows)
    # Python-pptx requires a rectangular table — pad short rows.
    rect = [r + [""] * (ncols - len(r)) for r in rows]
    try:
        tbl_shape = slide.shapes.add_table(
            nrows,
            ncols,
            x,
            y,
            w,
            inches(0.4) * nrows,
        )
        tbl = tbl_shape.table
        for ri, row in enumerate(rect):
            for ci, cell_text in enumerate(row):
                cell = tbl.cell(ri, ci)
                cell.text = cell_text
                for para in cell.text_frame.paragraphs:
                    for run in para.runs:
                        run.font.name = builder.font_family
                        run.font.size = points(11)
                        if ri == 0:
                            run.font.bold = True
                            run.font.color.rgb = builder.WHITE
                        else:
                            run.font.color.rgb = builder.DARK
                if ri == 0:
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = builder.primary_rgb
                elif ri % 2 == 1:
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = builder.STRIPE
    # rationale: rendering best-effort; partial slide content beats no deliverable
    except Exception as e:
        logger.warning("pptx_table_render_failed", error=str(e))


def fmt_runs(
    builder: PPTXBuilder,
    para,
    text: str,
    *,
    size: int = 14,
    bold: bool = False,
) -> None:
    """Add inline-markdown-formatted runs to a paragraph."""
    last = 0
    points = builder._Pt
    for m in _INLINE.finditer(text):
        if m.start() > last:
            r = para.add_run()
            r.text = text[last : m.start()]
            r.font.name = builder.font_family
            r.font.size = points(size)
            r.font.color.rgb = builder.DARK
            r.font.bold = bold
        if m.group(2):  # ***bold-italic***
            r = para.add_run()
            r.text = m.group(2)
            r.font.name = builder.font_family
            r.font.size = points(size)
            r.font.bold = True
            r.font.italic = True
            r.font.color.rgb = builder.DARK
        elif m.group(4):  # **bold**
            r = para.add_run()
            r.text = m.group(4)
            r.font.name = builder.font_family
            r.font.size = points(size)
            r.font.bold = True
            r.font.color.rgb = builder.DARK
        elif m.group(6):  # *italic*
            r = para.add_run()
            r.text = m.group(6)
            r.font.name = builder.font_family
            r.font.size = points(size)
            r.font.italic = True
            r.font.color.rgb = builder.DARK
        elif m.group(8):  # `code`
            r = para.add_run()
            r.text = m.group(8)
            r.font.name = "Courier New"
            r.font.size = points(size - 2)
            r.font.color.rgb = builder._RGBColor(0x88, 0x33, 0x33)
        elif m.group(10):  # [text](url)
            r = para.add_run()
            r.text = m.group(10)
            r.font.name = builder.font_family
            r.font.size = points(size)
            r.font.color.rgb = builder._RGBColor(0x1A, 0x73, 0xE8)
            r.font.underline = True
        last = m.end()
    if last < len(text):
        r = para.add_run()
        r.text = text[last:]
        r.font.name = builder.font_family
        r.font.size = points(size)
        r.font.color.rgb = builder.DARK
        r.font.bold = bold


__all__ = [
    "_INLINE",
    "_PIPE_TABLE_ROW",
    "fmt_runs",
    "render_markdown_body",
    "render_table",
]
