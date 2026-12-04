"""OOXML primitives for partner-quality DOCX output (Phase G.1, 2026-05-16).

``python-docx`` doesn't expose Word footnotes, hyperlinks, page-number
field codes, paragraph borders, or bookmarks as first-class APIs.
Every renderer that wanted those primitives previously fell back to:

  * ``[1]`` bracket markers + a markdown ``## Sources`` appendix
    instead of real footnotes — readable but not how a partner's
    final draft looks.
  * Blue underlined text instead of clickable hyperlinks — links
    failed to click.
  * Empty footers (or hard-coded ``Page 1`` strings) instead of
    dynamic ``PAGE`` / ``NUMPAGES`` field codes.
  * ``"_" * 40`` text imitating a horizontal rule.
  * No bookmarks → TOC field codes resolved nowhere and cross-refs
    in the body had no anchor.

This module ships hand-rolled OOXML element builders for each of
those primitives. Every helper accepts a ``python-docx`` Document /
Paragraph / Run and mutates it in place; nothing reaches back into
the higher layers.

Style: pure helpers, no I/O, no settings reads. Anything stateful
(footnote counter, bookmark-id allocator) lives on the ``DocxChrome``
class so a single document gets a coherent monotonic numbering.

The footnote part is the most complex. Word stores footnotes in a
separate ``footnotes.xml`` part inside the .docx zip; the main
``document.xml`` carries ``w:footnoteReference`` elements pointing
at footnote IDs. ``python-docx`` ships an empty footnote part by
default — we replace it with our own DOM that contains: the two
required ``separator`` + ``continuationSeparator`` footnotes (IDs
-1 and 0 in Word's convention, but python-docx initialises 0 and 1
so we keep 0 and 1 as separators and number user footnotes from 2),
plus one footnote per registered reference.

We chose to start user-visible footnote IDs at 2 instead of 1 so we
don't collide with the ``continuationSeparator``. This matches
LibreOffice + Word's behaviour when you let them allocate IDs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from docx.oxml import OxmlElement
from docx.oxml.ns import nsmap, qn
from docx.shared import Pt, RGBColor

# IDs 0 + 1 are reserved by python-docx for separator / continuation
# separator footnotes. User-visible footnotes start at 2 so Word
# numbers them 1, 2, 3, ... in the rendered output. (Word renumbers
# at display time; the IDs are stable but the rendered counter is
# 1-based and unrelated to the ID.)
_FIRST_USER_FOOTNOTE_ID = 2


@dataclass
class DocxChrome:
    """Per-document state for native chrome primitives.

    One instance per :class:`docx.document.Document` — owns the
    footnote-id counter, the bookmark-id counter, and the running
    list of (footnote_id, footnote_text) pairs that the close step
    flushes into the ``footnotes.xml`` part.
    """

    doc: Any  # docx.document.Document; left untyped to avoid a hard import
    _next_footnote_id: int = _FIRST_USER_FOOTNOTE_ID
    _next_bookmark_id: int = 0
    _footnotes: list[tuple[int, str]] = field(default_factory=list)
    _heading_bookmarks: dict[str, str] = field(default_factory=dict)
    # Phase G.1 batch 2 (2026-05-17) — table-caption auto-numbering
    # state + per-caption bookmark keys for the list-of-tables.
    _next_table_number: int = 1
    _table_captions: list[tuple[int, str, str]] = field(default_factory=list)

    # ------------------------------------------------------------------
    # Footnotes.
    # ------------------------------------------------------------------

    def add_footnote_reference(self, paragraph: Any, footnote_text: str) -> int:
        """Append a footnote reference run to ``paragraph`` and queue
        the footnote body for ``flush_footnotes`` to write.

        Returns the footnote ID Word will use to render the marker.
        """
        fn_id = self._next_footnote_id
        self._next_footnote_id += 1
        self._footnotes.append((fn_id, footnote_text))

        run = paragraph.add_run()
        # Word style "FootnoteReference" gives the superscript +
        # smaller-size styling; if the document doesn't define it,
        # Word falls back to default footnote-reference styling.
        run_pr = run._element.get_or_add_rPr()
        rstyle = OxmlElement("w:rStyle")
        rstyle.set(qn("w:val"), "FootnoteReference")
        run_pr.append(rstyle)
        # Also explicitly mark vertical alignment = superscript so
        # readers without the style get the right shape.
        vert = OxmlElement("w:vertAlign")
        vert.set(qn("w:val"), "superscript")
        run_pr.append(vert)

        ref = OxmlElement("w:footnoteReference")
        ref.set(qn("w:id"), str(fn_id))
        run._element.append(ref)
        return fn_id

    def flush_footnotes(self) -> None:
        """Write every queued footnote into ``footnotes.xml``.

        Called once per document at the end of ``_create_docx``. If
        nothing was queued, this is a no-op (the empty default
        footnote part python-docx ships with stays as-is).
        """
        if not self._footnotes:
            return

        # python-docx exposes the footnotes part via the package
        # relationships. We grab it (creating if necessary) and
        # append new w:footnote elements directly to the root.
        part = _ensure_footnotes_part(self.doc)
        root = part.element  # <w:footnotes>

        for fn_id, fn_text in self._footnotes:
            fn = OxmlElement("w:footnote")
            fn.set(qn("w:id"), str(fn_id))
            para = OxmlElement("w:p")
            ppr = OxmlElement("w:pPr")
            pstyle = OxmlElement("w:pStyle")
            pstyle.set(qn("w:val"), "FootnoteText")
            ppr.append(pstyle)
            para.append(ppr)

            # Leading footnote-reference marker (the small superscript
            # at the start of the footnote body — required by spec).
            ref_run = OxmlElement("w:r")
            ref_rpr = OxmlElement("w:rPr")
            ref_style = OxmlElement("w:rStyle")
            ref_style.set(qn("w:val"), "FootnoteReference")
            ref_rpr.append(ref_style)
            ref_run.append(ref_rpr)
            fn_ref_mark = OxmlElement("w:footnoteRef")
            ref_run.append(fn_ref_mark)
            para.append(ref_run)

            # Single space separator.
            sep_run = OxmlElement("w:r")
            sep_text = OxmlElement("w:t")
            sep_text.set(qn("xml:space"), "preserve")
            sep_text.text = " "
            sep_run.append(sep_text)
            para.append(sep_run)

            # Body text run.
            body_run = OxmlElement("w:r")
            body_text = OxmlElement("w:t")
            body_text.set(qn("xml:space"), "preserve")
            body_text.text = fn_text
            body_run.append(body_text)
            para.append(body_run)

            fn.append(para)
            root.append(fn)

    # ------------------------------------------------------------------
    # Hyperlinks.
    # ------------------------------------------------------------------

    def add_hyperlink(
        self,
        paragraph: Any,
        url: str,
        text: str,
        *,
        color: str = "1a73e8",
        font_size_pt: int = 11,
        font_family: str = "Georgia",
    ) -> None:
        """Insert a clickable hyperlink run into ``paragraph``.

        Word's ``w:hyperlink`` element wraps one or more runs and
        carries the URL via a package relationship (rId). We add the
        relationship via python-docx's :class:`Part.relate_to` (or
        ``part.relate_to`` depending on docx version) and then assemble
        the OOXML by hand.
        """
        from docx.opc.constants import RELATIONSHIP_TYPE as RT

        part = paragraph.part
        # Reuse an existing relationship for the same URL if one
        # already exists — a memo that cites the same SEC EDGAR page
        # five times shouldn't create five identical relationships.
        r_id = part.relate_to(url, RT.HYPERLINK, is_external=True)

        hyperlink = OxmlElement("w:hyperlink")
        hyperlink.set(qn("r:id"), r_id)

        new_run = OxmlElement("w:r")
        run_pr = OxmlElement("w:rPr")
        # Hyperlink styling via direct formatting (the "Hyperlink"
        # paragraph style isn't always present in every template).
        rfonts = OxmlElement("w:rFonts")
        rfonts.set(qn("w:ascii"), font_family)
        rfonts.set(qn("w:hAnsi"), font_family)
        run_pr.append(rfonts)
        sz = OxmlElement("w:sz")
        sz.set(qn("w:val"), str(font_size_pt * 2))  # half-points
        run_pr.append(sz)
        color_el = OxmlElement("w:color")
        color_el.set(qn("w:val"), color.lstrip("#"))
        run_pr.append(color_el)
        u = OxmlElement("w:u")
        u.set(qn("w:val"), "single")
        run_pr.append(u)
        new_run.append(run_pr)

        text_el = OxmlElement("w:t")
        text_el.set(qn("xml:space"), "preserve")
        text_el.text = text
        new_run.append(text_el)

        hyperlink.append(new_run)
        paragraph._p.append(hyperlink)

    # ------------------------------------------------------------------
    # Page-number field codes (PAGE / NUMPAGES).
    # ------------------------------------------------------------------

    def add_page_numbers_to_footer(
        self,
        *,
        section_index: int = 0,
        prefix: str = "Page ",
        separator: str = " of ",
        color_hex: str = "999999",
        font_size_pt: int = 9,
        align_center: bool = True,
    ) -> None:
        """Add a "Page X of Y" footer to the given section using
        live ``PAGE`` + ``NUMPAGES`` field codes.

        Idempotent at the paragraph level: replaces the first
        paragraph of the footer rather than appending so repeated
        calls don't stack labels.
        """
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        section = self.doc.sections[section_index]
        footer = section.footer
        para = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
        # Wipe existing runs so we don't stack on a re-call.
        for run in list(para.runs):
            run._element.getparent().remove(run._element)
        if align_center:
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER

        # Prefix text run.
        prefix_run = para.add_run(prefix)
        prefix_run.font.size = Pt(font_size_pt)
        prefix_run.font.color.rgb = RGBColor.from_string(color_hex)

        # PAGE field.
        _append_field(para, "PAGE", font_size_pt=font_size_pt, color_hex=color_hex)

        # Separator.
        sep_run = para.add_run(separator)
        sep_run.font.size = Pt(font_size_pt)
        sep_run.font.color.rgb = RGBColor.from_string(color_hex)

        # NUMPAGES field.
        _append_field(
            para, "NUMPAGES",
            font_size_pt=font_size_pt, color_hex=color_hex,
        )

    # ------------------------------------------------------------------
    # Horizontal rules (paragraph border).
    # ------------------------------------------------------------------

    def add_horizontal_rule(
        self,
        *,
        color_hex: str = "999999",
        thickness_eighths: int = 6,
    ) -> None:
        """Append a real horizontal rule using ``w:pBdr`` rather
        than ``"_" * 40`` text.

        ``thickness_eighths`` is the line thickness in eighths of a
        point per the OOXML spec — default 6 = 0.75pt = the standard
        Word "thin line".
        """
        para = self.doc.add_paragraph()
        p_pr = para._p.get_or_add_pPr()
        paragraph_border = OxmlElement("w:pBdr")
        bottom = OxmlElement("w:bottom")
        bottom.set(qn("w:val"), "single")
        bottom.set(qn("w:sz"), str(thickness_eighths))
        bottom.set(qn("w:space"), "1")
        bottom.set(qn("w:color"), color_hex.lstrip("#"))
        paragraph_border.append(bottom)
        p_pr.append(paragraph_border)

    # ------------------------------------------------------------------
    # Heading bookmarks.
    # ------------------------------------------------------------------

    def add_heading_bookmark(self, heading_paragraph: Any, name: str) -> str:
        """Wrap ``heading_paragraph`` with a ``w:bookmarkStart`` +
        ``w:bookmarkEnd`` pair using a Word-safe identifier.

        Returns the bookmark name (already sanitised). Use the name
        for cross-references via :meth:`add_internal_link`.
        """
        safe = _safe_bookmark_name(name)
        # Allocate a unique numeric ID per bookmark.
        bm_id = self._next_bookmark_id
        self._next_bookmark_id += 1

        bm_start = OxmlElement("w:bookmarkStart")
        bm_start.set(qn("w:id"), str(bm_id))
        bm_start.set(qn("w:name"), safe)
        bm_end = OxmlElement("w:bookmarkEnd")
        bm_end.set(qn("w:id"), str(bm_id))

        # Insert at the start + end of the paragraph's content.
        heading_paragraph._p.insert(0, bm_start)
        heading_paragraph._p.append(bm_end)

        self._heading_bookmarks[name.strip().lower()] = safe
        return safe

    def add_internal_link(
        self,
        paragraph: Any,
        bookmark_name: str,
        text: str,
        *,
        color: str = "1a73e8",
        font_size_pt: int = 11,
        font_family: str = "Georgia",
    ) -> bool:
        """Append a ``w:hyperlink`` pointing at an internal bookmark.

        Returns ``True`` when the bookmark exists, ``False`` when it
        doesn't (caller can fall back to plain text). Bookmark lookup
        is case-insensitive against the original heading text.
        """
        key = bookmark_name.strip().lower()
        target = self._heading_bookmarks.get(key)
        if target is None:
            return False

        hyperlink = OxmlElement("w:hyperlink")
        hyperlink.set(qn("w:anchor"), target)
        new_run = OxmlElement("w:r")
        run_pr = OxmlElement("w:rPr")
        rfonts = OxmlElement("w:rFonts")
        rfonts.set(qn("w:ascii"), font_family)
        rfonts.set(qn("w:hAnsi"), font_family)
        run_pr.append(rfonts)
        sz = OxmlElement("w:sz")
        sz.set(qn("w:val"), str(font_size_pt * 2))
        run_pr.append(sz)
        color_el = OxmlElement("w:color")
        color_el.set(qn("w:val"), color.lstrip("#"))
        run_pr.append(color_el)
        u = OxmlElement("w:u")
        u.set(qn("w:val"), "single")
        run_pr.append(u)
        new_run.append(run_pr)
        text_el = OxmlElement("w:t")
        text_el.set(qn("xml:space"), "preserve")
        text_el.text = text
        new_run.append(text_el)
        hyperlink.append(new_run)
        paragraph._p.append(hyperlink)
        return True

    # ------------------------------------------------------------------
    # Phase G.1 batch 2 — section breaks, table captions, list-of-tables.
    # ------------------------------------------------------------------

    def add_section_break(
        self,
        *,
        section_type: str = "nextPage",
    ) -> None:
        """Phase G.1 batch 2 (2026-05-17) — emit a real Word section
        break (``w:sectPr`` inside a ``w:pPr``) so subsequent pages
        can carry their own header / footer / orientation.

        ``section_type`` is the OOXML ``w:type`` value: ``nextPage``
        (most common — break to a new page), ``continuous`` (no
        visual break but new section properties), ``oddPage``,
        ``evenPage``, ``nextColumn``.

        Pre-G.1-batch-2 the builder relied on ``doc.add_page_break``
        which only inserts ``w:br type="page"`` — visually a page
        break but NOT a section break, so per-chapter headers /
        footers / orientation flips weren't possible. This helper
        emits the proper section divider.
        """
        para = self.doc.add_paragraph()
        p_pr = para._p.get_or_add_pPr()
        sect_pr = OxmlElement("w:sectPr")
        sect_type = OxmlElement("w:type")
        sect_type.set(qn("w:val"), section_type)
        sect_pr.append(sect_type)
        p_pr.append(sect_pr)

    def add_table_caption(
        self,
        *,
        caption_text: str,
        bookmark_name: str | None = None,
    ) -> int:
        """Phase G.1 batch 2 — auto-numbered table caption.

        Emits a centered italic paragraph reading ``Table N: <caption>``
        styled like Word's built-in Caption style. Internally
        registers a bookmark (``_Toc_Table_<N>``) so
        :meth:`add_list_of_tables` can produce a click-through
        list. Returns the assigned table number.
        """
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Pt, RGBColor

        n = self._next_table_number
        self._next_table_number += 1
        bm_key = bookmark_name or f"_Toc_Table_{n}"

        para = self.doc.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER

        # Bookmark wrapper — list-of-tables links target this.
        bm_id = self._next_bookmark_id
        self._next_bookmark_id += 1
        bm_start = OxmlElement("w:bookmarkStart")
        bm_start.set(qn("w:id"), str(bm_id))
        bm_start.set(qn("w:name"), bm_key)
        para._p.insert(0, bm_start)

        label_run = para.add_run(f"Table {n}: ")
        label_run.italic = True
        label_run.font.size = Pt(10)
        label_run.font.color.rgb = RGBColor(0x66, 0x66, 0x66)

        caption_run = para.add_run(caption_text)
        caption_run.italic = True
        caption_run.font.size = Pt(10)
        caption_run.font.color.rgb = RGBColor(0x33, 0x33, 0x33)

        bm_end = OxmlElement("w:bookmarkEnd")
        bm_end.set(qn("w:id"), str(bm_id))
        para._p.append(bm_end)

        self._table_captions.append((n, caption_text, bm_key))
        return n

    def add_list_of_tables(
        self,
        *,
        heading: str = "List of Tables",
    ) -> None:
        """Phase G.1 batch 2 — emit a "List of Tables" surface
        listing every auto-numbered caption recorded via
        :meth:`add_table_caption`, each as a clickable internal
        hyperlink pointing at the caption's bookmark.

        No-op when no captions were registered. Typically called
        once at the front of the document (after the TOC) or in the
        appendix.
        """
        if not self._table_captions:
            return

        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Pt

        h = self.doc.add_heading(heading, level=2)
        for run in h.runs:
            # Match the body heading style — Phase G.1 keeps headings
            # branded; here we just ensure the heading reads as one.
            run.font.size = Pt(14)

        for n, caption_text, bm_key in self._table_captions:
            line_para = self.doc.add_paragraph()
            line_para.alignment = WD_ALIGN_PARAGRAPH.LEFT
            # Build the link manually — match add_internal_link's
            # styling but bypass the bookmark-name → key lookup
            # because we have the key directly.
            hyperlink = OxmlElement("w:hyperlink")
            hyperlink.set(qn("w:anchor"), bm_key)
            run = OxmlElement("w:r")
            run_pr = OxmlElement("w:rPr")
            color_el = OxmlElement("w:color")
            color_el.set(qn("w:val"), "1A73E8")
            run_pr.append(color_el)
            u = OxmlElement("w:u")
            u.set(qn("w:val"), "single")
            run_pr.append(u)
            sz = OxmlElement("w:sz")
            sz.set(qn("w:val"), "22")  # 11pt = 22 half-points
            run_pr.append(sz)
            run.append(run_pr)
            text_el = OxmlElement("w:t")
            text_el.set(qn("xml:space"), "preserve")
            text_el.text = f"Table {n}: {caption_text}"
            run.append(text_el)
            hyperlink.append(run)
            line_para._p.append(hyperlink)
            line_para.paragraph_format.space_after = Pt(2)


# ---------------------------------------------------------------------------
# Module-level helpers (no instance state).
# ---------------------------------------------------------------------------


def _append_field(
    paragraph: Any,
    instruction: str,
    *,
    font_size_pt: int = 9,
    color_hex: str = "999999",
) -> None:
    """Append a Word field-code triplet to ``paragraph``.

    Word field codes look like three runs:

      <w:r><w:fldChar w:fldCharType="begin"/></w:r>
      <w:r><w:instrText> {instruction} </w:instrText></w:r>
      <w:r><w:fldChar w:fldCharType="end"/></w:r>

    Word evaluates the field at open time + on update. We don't
    write a cached result run — readers will see ``{instruction}``
    text only until the field updates, which happens automatically
    on document open in modern Word + LibreOffice.
    """
    # Run 1: begin marker.
    r_begin = paragraph.add_run()
    r_begin.font.size = Pt(font_size_pt)
    r_begin.font.color.rgb = RGBColor.from_string(color_hex)
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    r_begin._r.append(fld_begin)

    # Run 2: instruction text.
    r_instr = paragraph.add_run()
    r_instr.font.size = Pt(font_size_pt)
    r_instr.font.color.rgb = RGBColor.from_string(color_hex)
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {instruction} "
    r_instr._r.append(instr)

    # Run 3: end marker.
    r_end = paragraph.add_run()
    r_end.font.size = Pt(font_size_pt)
    r_end.font.color.rgb = RGBColor.from_string(color_hex)
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    r_end._r.append(fld_end)


def _ensure_footnotes_part(doc: Any) -> Any:
    """Return the document's footnotes part, creating it if absent.

    ``python-docx`` doesn't expose footnote part management — we
    reach into the package + relationships directly. Most documents
    created from a fresh blank template don't have a footnotes part
    until something writes one, so we build it from scratch using
    the Word "blank footnotes" template (separator + continuation).
    """
    from docx.opc.constants import CONTENT_TYPE
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.opc.packuri import PackURI
    from docx.opc.part import XmlPart

    main_part = doc.part
    # Try to find an existing footnotes part among the relationships
    # of the main document part.
    for rel in main_part.rels.values():
        if rel.reltype == RT.FOOTNOTES:
            return rel.target_part

    # Create a brand-new footnotes part. XmlPart.load parses the
    # blob into an lxml element accessible via .element, which is
    # the surface flush_footnotes mutates. (The plain Part class
    # stores raw bytes and has no .element accessor.)
    partname = PackURI("/word/footnotes.xml")
    content_type = CONTENT_TYPE.WML_FOOTNOTES
    xml_bytes = _empty_footnotes_xml()
    package = main_part.package
    new_part = XmlPart.load(partname, content_type, xml_bytes, package)
    main_part.relate_to(new_part, RT.FOOTNOTES)
    return new_part


def _empty_footnotes_xml() -> bytes:
    """Return the bytes of an empty ``footnotes.xml`` containing only
    the two spec-required separator footnotes (id=0, id=1).

    Word + LibreOffice reject a footnotes part without these.
    """
    ns_w = nsmap["w"]
    return (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:footnotes xmlns:w="{ns_w}">'
        f'<w:footnote w:type="separator" w:id="0">'
        f'<w:p><w:r><w:separator/></w:r></w:p>'
        f"</w:footnote>"
        f'<w:footnote w:type="continuationSeparator" w:id="1">'
        f'<w:p><w:r><w:continuationSeparator/></w:r></w:p>'
        f"</w:footnote>"
        f"</w:footnotes>"
    ).encode()


_SAFE_BM_RE = None


def _safe_bookmark_name(name: str) -> str:
    """Return a Word-safe bookmark name.

    Bookmark rules (OOXML spec):
      * must start with a letter,
      * may contain letters, digits, underscores,
      * up to 40 characters,
      * unique within the document.

    We lower-case, replace non-conforming characters with ``_``,
    truncate to 40 chars, and prefix with ``h_`` so single-digit /
    short bookmarks remain valid.
    """
    import re

    global _SAFE_BM_RE
    if _SAFE_BM_RE is None:
        _SAFE_BM_RE = re.compile(r"[^A-Za-z0-9_]")
    cleaned = _SAFE_BM_RE.sub("_", name.strip())
    if not cleaned:
        cleaned = "section"
    cleaned = "h_" + cleaned.lower()
    return cleaned[:40]


# Patch the python-docx CONTENT_TYPE module if WML_FOOTNOTES is
# missing on the local version — defensive on older docx pins.
def _wml_footnotes_constant() -> str:
    return (
        "application/vnd.openxmlformats-officedocument.wordprocessingml"
        ".footnotes+xml"
    )


__all__ = ["DocxChrome", "_wml_footnotes_constant"]
