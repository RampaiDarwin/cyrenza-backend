"""ReportLab primitives for partner-quality PDF output (Phase G.2,
2026-05-16).

The pre-G.2 PDF builder leaned on ``HRFlowable`` + plain ``Paragraph``
flowables and rendered citation markers, headings, and links as
inert blue underlined text. There was no document outline, no
clickable internal navigation, no page numbers, no per-page chrome,
and a static TOC of headings duplicated as flat text.

This module provides:

  * :class:`PdfChrome` — per-document state owning the bookmark
    allocator, footnote-id allocator, and the page-callback that
    paints headers + footers including ``Page X of Y``.
  * :func:`page_chrome_callback` — closure returned from
    :meth:`PdfChrome.page_callback` for use with
    ``SimpleDocTemplate.build(onFirstPage=..., onLaterPages=...)``.
  * Outline-entry tracking — :meth:`PdfChrome.add_outline_entry`
    records the (level, title, key) triple; :func:`render_outline`
    applies the entries to the canvas at after-page-flush time.
  * Footnote bridge — :meth:`PdfChrome.alloc_footnote` allocates an
    id + records the body; :meth:`PdfChrome.render_footnotes_section`
    produces a list of flowables for the Footnotes appendix with
    internal anchor names so the inline superscripts click through.

Design notes:

  * ReportLab uses two layers — high-level Platypus flowables + a
    low-level Canvas. Outline entries, bookmark keys, and headers /
    footers live on the canvas. We register a canvas callback via
    ``onFirstPage`` / ``onLaterPages`` so every page gets the chrome
    even though the flowables don't know about pagination.
  * Internal anchors use ReportLab's ``<a name="..."/>`` +
    ``<link href="#name">`` mini-language inside ``Paragraph`` XML.
    That's the framework's native way to make a piece of text both
    a target and a clickable jump; no canvas reach-through needed.
  * External hyperlinks use the same ``<link href="...">`` tag in
    a ``Paragraph``. ReportLab handles the rendering + click target.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

# Use the same color palette as the rest of the PDF builder so the
# chrome reads as part of the document, not bolted on.
_DEFAULT_FOOTER_GRAY = "#999999"
_DEFAULT_HEADER_GRAY = "#666666"


@dataclass
class _OutlineEntry:
    """One PDF outline (bookmark-tree) entry to flush at page-paint
    time. The ``key`` is a stable canvas-bookmark name we use as the
    outline target."""
    level: int
    title: str
    key: str


@dataclass
class _Footnote:
    """One queued footnote — id matches the superscript that points
    at it; body is the citation text that will land in the appendix."""
    fn_id: int
    body: str


@dataclass
class PdfChrome:
    """Per-document state for PDF chrome primitives.

    One instance per :class:`SimpleDocTemplate`. Owns:

      * Outline entries (heading → bookmark tree).
      * Footnote allocator (numbered superscripts + appendix bodies).
      * Page-chrome callback configuration (brand-coloured header +
        ``Page X of Y`` footer).
    """

    title: str = ""
    company_name: str = ""
    primary_color_hex: str = "#1a1a2e"
    footer_text: str | None = None
    body_font: str = "Helvetica"
    page_word: str = "Page"  # Phase G.5 — locale-aware page-number label.
    _next_bookmark_id: int = 0
    _next_footnote_id: int = 1
    _outline: list[_OutlineEntry] = field(default_factory=list)
    _footnotes: list[_Footnote] = field(default_factory=list)
    _bookmark_keys: dict[str, str] = field(default_factory=dict)
    _outline_flushed: bool = False

    # ------------------------------------------------------------------
    # Outline + bookmark allocation.
    # ------------------------------------------------------------------

    def alloc_bookmark_key(self, name: str) -> str:
        """Return a unique canvas-safe bookmark key for ``name``.

        Bookmark keys are opaque to readers — they're the targets of
        ``<link href="#key">`` jumps and ``addOutlineEntry`` calls.
        Sanitisation: lowercase, alphanumerics + underscore, prefixed
        with ``b_`` + a monotonic id so name collisions across two
        headings titled "Findings" don't clash.
        """
        bm_id = self._next_bookmark_id
        self._next_bookmark_id += 1
        safe = _slugify(name)
        key = f"b_{bm_id}_{safe}"[:80]
        # Remember the LAST key for a given human-readable name so
        # cross-reference helpers can resolve "Findings" → most recent
        # key.
        self._bookmark_keys[name.strip().lower()] = key
        return key

    def add_outline_entry(self, level: int, title: str, key: str) -> None:
        """Queue an outline-tree entry. The canvas callback flushes
        these via ``canvas.addOutlineEntry`` after the bookmark is
        actually painted (otherwise the outline points nowhere)."""
        self._outline.append(_OutlineEntry(level=level, title=title, key=key))

    def lookup_bookmark_key(self, name: str) -> str | None:
        """Resolve a human-readable name to the most recently
        allocated bookmark key. Returns None when the name was never
        used. Case-insensitive."""
        return self._bookmark_keys.get(name.strip().lower())

    # ------------------------------------------------------------------
    # Footnote allocation.
    # ------------------------------------------------------------------

    def alloc_footnote(self, body: str) -> int:
        """Allocate a new footnote id + queue the body for rendering
        in the Footnotes appendix. Returns the id (used in the
        inline superscript marker + the appendix anchor name)."""
        fn_id = self._next_footnote_id
        self._next_footnote_id += 1
        self._footnotes.append(_Footnote(fn_id=fn_id, body=body))
        return fn_id

    @property
    def has_footnotes(self) -> bool:
        return bool(self._footnotes)

    def footnote_bodies(self) -> list[tuple[int, str]]:
        """Return the queued footnotes as a list of ``(id, body)`` —
        the renderer iterates this to produce anchored appendix
        entries."""
        return [(fn.fn_id, fn.body) for fn in self._footnotes]

    # ------------------------------------------------------------------
    # Page-chrome callback.
    # ------------------------------------------------------------------

    def page_callback(
        self,
        *,
        show_header: bool = True,
        show_footer: bool = True,
        show_page_numbers: bool = True,
    ) -> Callable[..., None]:
        """Return a callback suitable for ``SimpleDocTemplate.build``'s
        ``onFirstPage`` + ``onLaterPages`` arguments.

        The callback paints:

          * Optional header: title + company name (when configured),
            in muted grey at the top of every page.
          * Optional footer: ``Page X of Y`` centered, with the
            tenant footer text on a second line when set.

        The page-chrome paint happens AFTER each page's flowables
        are laid out, so it never collides with body content.
        """
        from reportlab.lib.colors import HexColor
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.units import inch

        page_width, page_height = letter
        header_y = page_height - 0.4 * inch
        footer_y = 0.4 * inch
        title = self.title
        company = self.company_name
        footer_text = self.footer_text
        # ReportLab's HexColor requires the ``#`` prefix; tenant brand
        # strings often come in bare hex form. Normalise here so the
        # callback doesn't crash for tenants that pass ``"1a73e8"``.
        _raw = self.primary_color_hex or "#1a1a2e"
        primary = _raw if _raw.startswith("#") else f"#{_raw}"

        # Closure refs — captured at callback-creation time. The
        # outline list MUST be read at paint time (not capture time)
        # because _emit_heading queues entries DURING doc.build, after
        # this closure is already constructed. We close over the
        # PdfChrome instance itself and reach back to its _outline
        # attribute at paint.
        chrome_ref = self

        def _paint(canvas, doc) -> None:  # noqa: ANN001 — reportlab signature
            # Flush outline entries once on first invocation so the
            # reader's sidebar bookmark tree is populated. Each entry
            # is attached to the FIRST page so jumps land on page 1;
            # this is the pragmatic choice for a single-pass layout
            # where the heading's true page number isn't yet known
            # at outline-flush time. (Per-heading bookmarkPage calls
            # would require routing the canvas through every
            # Paragraph flowable, which ReportLab doesn't expose.)
            if not chrome_ref._outline_flushed and chrome_ref._outline:
                for entry in chrome_ref._outline:
                    try:
                        canvas.bookmarkPage(entry.key)
                        canvas.addOutlineEntry(
                            entry.title, entry.key, entry.level - 1,
                            closed=False,
                        )
                    # rationale: outline metadata best-effort —
                    # corrupt entry shouldn't blow up the render.
                    except Exception:
                        continue
                chrome_ref._outline_flushed = True

            canvas.saveState()
            # Phase G.5 — header/footer text uses the CJK font when
            # the locale demands one so ページ / 出典 don't render as
            # missing glyphs.
            chrome_font = chrome_ref.body_font or "Helvetica"
            if show_header and (title or company):
                canvas.setFont(chrome_font, 8)
                canvas.setFillColor(HexColor(_DEFAULT_HEADER_GRAY))
                if title:
                    from reportlab.pdfbase.pdfmetrics import stringWidth

                    available = (page_width - 1.5 * inch) * (0.65 if company else 1)
                    heading = title
                    while heading and stringWidth(heading, chrome_font, 8) > available:
                        heading = heading[:-1]
                    if heading != title:
                        heading = heading.rstrip()[:-3].rstrip() + "..."
                    canvas.drawString(0.75 * inch, header_y, heading)
                if company:
                    canvas.drawRightString(
                        page_width - 0.75 * inch, header_y, company[:60],
                    )
                # Thin brand-colored underline below the header.
                canvas.setStrokeColor(HexColor(primary))
                canvas.setLineWidth(0.5)
                canvas.line(
                    0.75 * inch, header_y - 4,
                    page_width - 0.75 * inch, header_y - 4,
                )

            if show_footer:
                canvas.setFont(chrome_font, 8)
                canvas.setFillColor(HexColor(_DEFAULT_FOOTER_GRAY))
                if show_page_numbers:
                    page_num = canvas.getPageNumber()
                    # Phase G.5 — page-number label uses locale word.
                    page_label = chrome_ref.page_word or "Page"
                    canvas.drawCentredString(
                        page_width / 2.0, footer_y,
                        f"{page_label} {page_num}",
                    )
                if footer_text:
                    canvas.drawCentredString(
                        page_width / 2.0, footer_y - 10,
                        footer_text[:120],
                    )

            canvas.restoreState()

        return _paint

    def apply_outline(self, canvas) -> None:  # noqa: ANN001
        """Flush queued outline entries onto the canvas.

        Called from ``onLaterPages`` after we've painted the first
        page; ReportLab's outline API attaches entries to the
        current page so the canonical pattern is to call this once
        per build but defer to a wrapper that only fires on first
        call. We don't track call-count here — the caller is
        responsible for calling exactly once."""
        for entry in self._outline:
            try:
                canvas.addOutlineEntry(
                    entry.title, entry.key, entry.level - 1, closed=False,
                )
            # rationale: outline metadata is best-effort — corrupt entry
            # shouldn't blow up the PDF render.
            except Exception:
                continue


# ---------------------------------------------------------------------------
# Module-level helpers.
# ---------------------------------------------------------------------------


def _slugify(name: str) -> str:
    """Slug a heading name for use inside a canvas-bookmark key.

    ReportLab is permissive about bookmark key contents but
    whitespace + punctuation produces unreadable .pdf metadata,
    so we strip to alphanumerics + underscore. Empty input → 's'."""
    import re

    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", (name or "").strip())
    cleaned = cleaned.strip("_").lower()
    return cleaned or "s"


def hyperlink_xml(url: str, text: str, *, color_hex: str = "#1a73e8") -> str:
    """Return the ReportLab ``<link href="...">`` snippet for an
    external hyperlink. The returned string MUST be embedded inside
    a Paragraph's XML body."""
    safe_url = (url or "").replace("&", "&amp;").replace('"', "&quot;")
    return (
        f'<link href="{safe_url}">'
        f'<font color="{color_hex}"><u>{text}</u></font>'
        f"</link>"
    )


def internal_link_xml(
    bookmark_key: str, text: str, *, color_hex: str = "#1a73e8",
) -> str:
    """Return the ReportLab snippet for an internal anchor jump."""
    safe = (bookmark_key or "").replace("&", "&amp;").replace('"', "&quot;")
    return (
        f'<link href="#{safe}">'
        f'<font color="{color_hex}"><u>{text}</u></font>'
        f"</link>"
    )


def anchor_target_xml(bookmark_key: str, text: str = "") -> str:
    """Return an ``<a name="...">`` anchor target for a Paragraph
    body. Pair with a canvas ``bookmarkPage`` to make the anchor
    PDF-navigable.

    Inserted at the start of the heading text so the jump lands at
    the heading position, not the bottom of the paragraph.
    """
    safe = (bookmark_key or "").replace("&", "&amp;").replace('"', "&quot;")
    safe_text = (text or "").replace("&", "&amp;")
    return f'<a name="{safe}"/>{safe_text}'


def footnote_super_xml(
    fn_id: int, *, color_hex: str = "#1a73e8",
) -> str:
    """Return the inline superscript snippet for a footnote
    reference. Wraps the digit in a ``<link>`` so a reader can
    click the marker to jump to the appendix entry."""
    return (
        f'<super><link href="#fn_{fn_id}">'
        f'<font color="{color_hex}">{fn_id}</font>'
        f"</link></super>"
    )


# ---------------------------------------------------------------------------
# Phase G.5 (2026-05-16) — CJK font embedding via ReportLab CID fonts.
# ---------------------------------------------------------------------------


# Map of BCP-47 short tag → ReportLab built-in CID font name. These
# ship with reportlab itself (no system-font install needed) and
# cover the three CJK languages we localise.
_CJK_CID_FONTS: dict[str, str] = {
    "ja": "HeiseiMin-W3",
    "zh": "STSong-Light",
    "ko": "HYSMyeongJo-Medium",
}


def register_locale_font(locale: str | None) -> str | None:
    """Register the ReportLab CID font for ``locale`` (when CJK) and
    return the font name to use for body text.

    Returns ``None`` for non-CJK locales — the caller should fall
    back to its default font (Helvetica). Idempotent: each font is
    registered at most once per process via a module-level set.
    """
    tag = (locale or "").strip().lower().split("-")[0]
    font_name = _CJK_CID_FONTS.get(tag)
    if not font_name:
        return None
    global _registered_cjk_fonts
    if font_name in _registered_cjk_fonts:
        return font_name
    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        pdfmetrics.registerFont(UnicodeCIDFont(font_name))
        _registered_cjk_fonts.add(font_name)
        return font_name
    # rationale: font registration is best-effort; CJK text without
    # the right font shows missing glyphs but the PDF still renders.
    except Exception:
        return None


_registered_cjk_fonts: set[str] = set()


__all__ = [
    "PdfChrome",
    "anchor_target_xml",
    "footnote_super_xml",
    "hyperlink_xml",
    "internal_link_xml",
    "register_locale_font",
]
