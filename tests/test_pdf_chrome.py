"""Phase G.2 (2026-05-16) — PDF chrome primitive tests.

Covers the five high-impact ``PdfChrome`` primitives:

  1. Outline-entry tracking + bookmark-key allocation.
  2. Footnote allocator (monotonic ids + appendix body queue).
  3. Page-chrome callback paints headers + footers + page numbers.
  4. ``hyperlink_xml`` / ``internal_link_xml`` / ``anchor_target_xml``
     produce valid ReportLab Paragraph snippets.
  5. ``footnote_super_xml`` produces a clickable superscript.
"""
from __future__ import annotations

from cyrenza.tools.artifact_renderers._pdf_chrome import (
    PdfChrome,
    anchor_target_xml,
    footnote_super_xml,
    hyperlink_xml,
    internal_link_xml,
)

# ---------------------------------------------------------------------------
# Outline + bookmark allocation.
# ---------------------------------------------------------------------------


def test_alloc_bookmark_key_returns_unique_keys_for_each_name():
    chrome = PdfChrome()
    k1 = chrome.alloc_bookmark_key("Findings")
    k2 = chrome.alloc_bookmark_key("Findings")  # same name, different heading
    k3 = chrome.alloc_bookmark_key("Conclusion")
    assert k1 != k2, "Two headings titled 'Findings' must get distinct keys"
    assert k3 != k1
    assert all(k.startswith("b_") for k in (k1, k2, k3))


def test_alloc_bookmark_key_sanitises_special_chars():
    chrome = PdfChrome()
    k = chrome.alloc_bookmark_key("Section 1.2: M&A Strategy / Risks")
    # No spaces, slashes, periods, ampersands, or colons.
    assert all(c.isalnum() or c == "_" for c in k)


def test_lookup_bookmark_key_returns_last_allocation_for_a_name():
    chrome = PdfChrome()
    k1 = chrome.alloc_bookmark_key("Findings")
    k2 = chrome.alloc_bookmark_key("Findings")
    assert chrome.lookup_bookmark_key("Findings") == k2
    assert chrome.lookup_bookmark_key("findings") == k2  # case-insensitive
    assert chrome.lookup_bookmark_key("Nothing") is None


def test_add_outline_entry_tracks_for_later_flush():
    chrome = PdfChrome()
    k1 = chrome.alloc_bookmark_key("Executive Summary")
    chrome.add_outline_entry(1, "Executive Summary", k1)
    k2 = chrome.alloc_bookmark_key("Findings")
    chrome.add_outline_entry(1, "Findings", k2)
    assert len(chrome._outline) == 2
    assert chrome._outline[0].level == 1
    assert chrome._outline[1].title == "Findings"


# ---------------------------------------------------------------------------
# Footnote allocator.
# ---------------------------------------------------------------------------


def test_alloc_footnote_returns_monotonic_ids_starting_at_1():
    chrome = PdfChrome()
    a = chrome.alloc_footnote("First citation.")
    b = chrome.alloc_footnote("Second citation.")
    c = chrome.alloc_footnote("Third citation.")
    assert (a, b, c) == (1, 2, 3)
    assert chrome.has_footnotes is True


def test_footnote_bodies_returns_id_body_pairs_in_order():
    chrome = PdfChrome()
    chrome.alloc_footnote("alpha")
    chrome.alloc_footnote("beta")
    chrome.alloc_footnote("gamma")
    bodies = chrome.footnote_bodies()
    assert bodies == [(1, "alpha"), (2, "beta"), (3, "gamma")]


def test_has_footnotes_false_when_nothing_queued():
    chrome = PdfChrome()
    assert chrome.has_footnotes is False
    assert chrome.footnote_bodies() == []


# ---------------------------------------------------------------------------
# Page-chrome callback (smoke — runs against a real ReportLab canvas).
# ---------------------------------------------------------------------------


def test_page_callback_runs_without_error_against_real_canvas():
    """The callback paints onto a real ReportLab canvas without
    raising. We don't try to scrape the painted text — that path
    has integration coverage in the e2e PDF test."""
    import io

    from reportlab.pdfgen.canvas import Canvas

    chrome = PdfChrome(
        title="Q3 Memo", company_name="Cyrenza", primary_color_hex="#1a73e8",
        footer_text="Confidential — for internal distribution only",
    )
    cb = chrome.page_callback()
    buf = io.BytesIO()
    c = Canvas(buf)
    # Simulate a "doc" object — reportlab passes the SimpleDocTemplate.
    # Our callback ignores doc apart from canvas.
    cb(c, None)
    c.showPage()
    c.save()
    out = buf.getvalue()
    assert out.startswith(b"%PDF-"), "Canvas must produce a real PDF"


def test_page_callback_respects_show_flags():
    """When show_header / show_footer / show_page_numbers are False,
    the callback still runs cleanly (used for cover pages where
    chrome should be suppressed)."""
    import io

    from reportlab.pdfgen.canvas import Canvas

    chrome = PdfChrome(title="x", company_name="y")
    cb = chrome.page_callback(
        show_header=False, show_footer=False, show_page_numbers=False,
    )
    buf = io.BytesIO()
    c = Canvas(buf)
    cb(c, None)
    c.showPage()
    c.save()
    assert buf.getvalue().startswith(b"%PDF-")


# ---------------------------------------------------------------------------
# Inline XML helpers.
# ---------------------------------------------------------------------------


def test_hyperlink_xml_renders_clickable_link_snippet():
    snippet = hyperlink_xml("https://sec.gov/edgar", "SEC EDGAR")
    assert 'href="https://sec.gov/edgar"' in snippet
    assert "SEC EDGAR" in snippet
    assert "<u>" in snippet  # underlined


def test_hyperlink_xml_escapes_ampersand_and_quote():
    snippet = hyperlink_xml(
        'https://example.com/?a=1&b="x"', "Click",
    )
    assert "&amp;" in snippet
    assert "&quot;" in snippet


def test_internal_link_xml_uses_anchor_hash():
    snippet = internal_link_xml("b_0_findings", "Findings")
    assert 'href="#b_0_findings"' in snippet


def test_anchor_target_xml_wraps_heading_text():
    snippet = anchor_target_xml("b_0_findings", "Findings")
    assert '<a name="b_0_findings"/>' in snippet
    assert snippet.endswith("Findings")


def test_footnote_super_xml_is_clickable_superscript():
    snippet = footnote_super_xml(7)
    # ReportLab paragraph mini-language: <super><link href="#fn_7">7</link></super>
    assert "<super>" in snippet
    assert 'href="#fn_7"' in snippet
    assert ">7<" in snippet
