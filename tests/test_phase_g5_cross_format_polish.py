"""Phase G.5 (2026-05-16) — cross-format polish + multilingual smoke.

Closes Phase G with three verification dimensions:

  1. **Locale labels** — every renderer that draws an appendix
     heading, footer label, or sheet name picks up
     ``locale_dictionaries.appendix_labels(locale)`` rather than
     hard-coding English. We exercise the four-locale matrix
     (en / de / fr / ja) across DOCX / PDF / PPTX / XLSX.
  2. **HTML full document scaffold** — the HTML renderer wraps
     output in a valid HTML5 document with ``<!doctype html>``,
     ``<html lang="...">``, ``<head>`` + ``<title>``, ``<main>``
     + ``role="main"``, and ``<aside role="complementary"
     aria-labelledby="...">`` drawers.
  3. **Bellwether matrix** — a single content body produces a
     DOCX memo, a PDF litigation-brief shape, a PPTX pitchbook,
     and an XLSX comparable-deals model — all valid, all carry
     the expected native-chrome primitives.

Per the Phase G plan: this is the verification stage that gates
Phase H (Firm Knowledge re-architecture).
"""
from __future__ import annotations

import io
import zipfile
from xml.etree import ElementTree as ET

import pytest
from docx import Document
from pptx import Presentation
import openpyxl

from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
from cyrenza.tools.artifact_synthesis.locale_dictionaries import (
    appendix_labels,
)


# Common bellwether body — every test uses this so a locale-label
# regression in one format vs. another is immediately visible.
_BELLWETHER_BODY = (
    "# Executive Summary\n\n"
    "The Sea Point listing comparable analysis shows the asking "
    "price exceeds market by 8.4%, per the comparable sales data "
    "[PROV:chunk-abc:source-file-123:5] and the Q1 market report "
    "[WEB:0123456789ab:reuters.com:2026-04-15].\n\n"
    "# Findings\n\n"
    "- Comparable sales averaged R/sqm 28,400 over the last 90 days.\n"
    "- Listed unit asks R/sqm 30,800.\n"
    "- Median time on market for the cluster is 47 days.\n\n"
    "# Recommendation\n\n"
    "Reduce list price by 6-8% to align with the comparable "
    "envelope before the next valuation cycle."
)

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _read_docx_xml(blob: bytes, path: str) -> ET.Element:
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        return ET.fromstring(z.read(path))


def _docx_all_text(blob: bytes) -> str:
    """Pull every visible text run from a DOCX."""
    out: list[str] = []
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        with z.open("word/document.xml") as f:
            root = ET.fromstring(f.read())
    return "".join((t.text or "") for t in root.iter(f"{{{W_NS}}}t"))


def _docx_footer_xml(blob: bytes) -> str:
    """Return the first footer's raw XML for label assertions."""
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        footer_names = [n for n in z.namelist() if "footer" in n and n.endswith(".xml")]
        if not footer_names:
            return ""
        return z.read(footer_names[0]).decode("utf-8")


def _pptx_all_text(blob: bytes) -> str:
    prs = Presentation(io.BytesIO(blob))
    out: list[str] = []
    for slide in prs.slides:
        for shape in slide.shapes:
            if not getattr(shape, "has_text_frame", False):
                continue
            for para in shape.text_frame.paragraphs:
                out.append(para.text)
    return "\n".join(out)


def _xlsx_sheetnames(blob: bytes) -> list[str]:
    wb = openpyxl.load_workbook(io.BytesIO(blob))
    return list(wb.sheetnames)


def _pdf_text(blob: bytes) -> str:
    import fitz
    out: list[str] = []
    with fitz.open(stream=blob, filetype="pdf") as pdf:
        for page in pdf:
            out.append(page.get_text())
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Locale dictionary baseline.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("tag", ["en", "de", "fr", "es", "ja", "pt", "zh"])
def test_appendix_labels_present_for_every_shipped_locale(tag):
    labels = appendix_labels(tag)
    expected_keys = {
        "sources", "web_sources", "key_facts", "firm_prior_work",
        "consulted_specialists", "footnotes", "cover", "contents",
        "page", "of", "primary_source", "secondary_source", "untrusted",
    }
    missing = expected_keys - set(labels.keys())
    assert not missing, (
        f"Locale {tag!r} missing appendix labels: {sorted(missing)}"
    )
    # All values must be non-empty strings.
    for key, value in labels.items():
        assert isinstance(value, str) and value.strip(), (
            f"Locale {tag!r} key {key!r} value is empty: {value!r}"
        )


def test_appendix_labels_unknown_locale_falls_back_to_english():
    en_labels = appendix_labels("en")
    fallback = appendix_labels("xx-bogus")
    # Either equal or both have the same set of keys, since fallback
    # is the English dict.
    assert fallback == en_labels


# ---------------------------------------------------------------------------
# DOCX locale wiring.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("locale,page_word", [
    ("en", "Page "), ("de", "Seite "), ("fr", "Page "), ("ja", "ページ "),
])
def test_docx_page_footer_label_is_locale_aware(locale, page_word):
    """Page / of labels in the DOCX footer respect the tenant locale."""
    spec = RenderSpec(
        title="Memo", content="Simple body.", sections=[],
        professional_format=False,
        branding={"locale": locale},
    )
    blob = RENDERERS["docx"].render(spec)
    footer = _docx_footer_xml(blob)
    assert page_word in footer, (
        f"Locale {locale!r} expected {page_word!r} in footer XML"
    )


# ---------------------------------------------------------------------------
# PDF locale wiring.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("locale,footnotes_word", [
    ("en", "Footnotes"),
    ("de", "Fußnoten"),
    ("fr", "Notes de Bas de Page"),
    ("ja", "脚注"),
])
def test_pdf_footnotes_heading_is_locale_aware(locale, footnotes_word):
    """The PDF Footnotes appendix heading renders in the active
    tenant locale."""
    spec = RenderSpec(
        title="Memo",
        content=(
            "## Findings\n\nClaim [PROV:abc:def:1]."
        ),
        sections=[], professional_format=False,
        branding={"locale": locale},
    )
    blob = RENDERERS["pdf"].render(spec)
    text = _pdf_text(blob)
    assert footnotes_word in text, (
        f"PDF Footnotes heading missing for locale {locale!r}; "
        f"expected {footnotes_word!r}"
    )


# ---------------------------------------------------------------------------
# PPTX locale wiring.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("locale,sources_word", [
    ("en", "Sources"), ("de", "Quellen"), ("fr", "Sources"), ("ja", "出典"),
])
def test_pptx_sources_slide_heading_is_locale_aware(locale, sources_word):
    body = (
        "## Findings\n\nClaim per [PROV:abc:def:1]."
    )
    spec = RenderSpec(
        title="Deck", content=body, sections=[],
        professional_format=False, branding={"locale": locale},
    )
    blob = RENDERERS["pptx"].render(spec)
    text = _pptx_all_text(blob)
    assert sources_word in text, (
        f"PPTX Sources slide heading missing for locale {locale!r}; "
        f"expected {sources_word!r}"
    )


# ---------------------------------------------------------------------------
# XLSX locale wiring.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("locale,cover_word,sources_word", [
    ("en", "Cover", "Sources"),
    ("de", "Deckblatt", "Quellen"),
    ("fr", "Couverture", "Sources"),
    ("ja", "表紙", "出典"),
])
def test_xlsx_sheet_names_are_locale_aware(locale, cover_word, sources_word):
    """Cover + Sources sheet names render in the active locale.

    The auto-Cover trigger fires when ``len(sheets) > 1``; we use two
    data sheets so the auto-Cover lands at the front of the workbook.
    """
    table_data = {
        "sheets": [
            {
                "sheet_name": "KPIs",
                "headers": ["Metric", "Value"],
                "rows": [["Revenue", "$1,000,000"]],
            },
            {
                "sheet_name": "Assumptions",
                "headers": ["Driver", "Value"],
                "rows": [["Growth", "12%"]],
            },
        ],
    }
    spec = RenderSpec(
        title="Model",
        content=(
            "Per the credit report [PROV:abc:def:1] revenue increased."
        ),
        sections=[], table_data=table_data,
        branding={"locale": locale},
    )
    blob = RENDERERS["xlsx"].render(spec)
    names = _xlsx_sheetnames(blob)
    assert cover_word in names, (
        f"Cover sheet name wrong for locale {locale!r}; got names: {names}"
    )
    assert sources_word in names, (
        f"Sources sheet name wrong for locale {locale!r}; got names: {names}"
    )


# ---------------------------------------------------------------------------
# HTML full-document scaffold.
# ---------------------------------------------------------------------------


def test_html_renders_full_html5_document_scaffold():
    spec = RenderSpec(
        title="Memo", content="<p>Body</p>",
        sections=[], branding={"company_name": "Acme LLP"},
    )
    out = RENDERERS["html"].render(spec).decode("utf-8")
    assert out.startswith("<!doctype html>")
    assert '<html lang="en">' in out
    assert "<head>" in out and "</head>" in out
    assert '<title>Memo</title>' in out
    assert '<meta charset="utf-8">' in out
    assert '<meta name="viewport"' in out
    assert "<main" in out and "</main>" in out
    assert 'role="main"' in out
    assert 'role="banner"' in out  # the header section
    assert "Acme LLP" in out  # company name surfaces
    assert "<p>Body</p>" in out  # original body present
    assert out.rstrip().endswith("</html>")


@pytest.mark.parametrize("locale,lang_attr", [
    ("en", "en"), ("de", "de"), ("fr", "fr"),
    ("ja", "ja"), ("zh", "zh"),
])
def test_html_lang_attribute_matches_locale(locale, lang_attr):
    spec = RenderSpec(
        title="t", content="<p>Hi</p>", sections=[],
        branding={"locale": locale},
    )
    out = RENDERERS["html"].render(spec).decode("utf-8")
    assert f'<html lang="{lang_attr}">' in out


def test_html_aside_drawers_carry_aria_attributes():
    spec = RenderSpec(
        title="t",
        content=(
            "## Findings\n\nClaim "
            "[PROV:abc:def:1] "
            "and [WEB:0123456789ab:reuters.com:2026-05-01]."
        ),
        sections=[],
    )
    out = RENDERERS["html"].render(spec).decode("utf-8")
    # Both drawers must have role + aria-labelledby pointing at a
    # heading id inside the aside.
    assert 'role="complementary"' in out
    assert "aria-labelledby" in out
    assert 'id="prov-drawer-heading"' in out
    assert 'id="web-drawer-heading"' in out


@pytest.mark.parametrize("locale,sources_word", [
    ("en", "Sources"),
    ("de", "Quellen"),
    ("fr", "Sources"),
    ("ja", "出典"),
])
def test_html_drawer_headings_are_locale_aware(locale, sources_word):
    spec = RenderSpec(
        title="t",
        content="Claim [PROV:abc:def:1].",
        sections=[], branding={"locale": locale},
    )
    out = RENDERERS["html"].render(spec).decode("utf-8")
    # The Sources drawer heading must render in the active locale.
    assert sources_word in out, (
        f"HTML Sources drawer missing for locale {locale!r}"
    )


# ---------------------------------------------------------------------------
# Bellwether matrix — same content in all four formats.
# ---------------------------------------------------------------------------


def test_bellwether_matrix_all_four_formats_render_cleanly():
    """The same bellwether body must produce a valid DOCX + PDF +
    PPTX + XLSX. Each must end up at the partner-quality
    threshold (the chrome primitives we shipped over G.1-G.4
    all visible in the output)."""
    shared = {
        "title": "Sea Point CMA",
        "content": _BELLWETHER_BODY,
        "sections": [],
        "professional_format": False,
        "branding": {
            "primary_color": "1a73e8",
            "company_name": "Cyrenza Partners",
        },
    }

    # DOCX — footnotes appendix, page numbers, bookmarks
    docx_blob = RENDERERS["docx"].render(RenderSpec(**shared))
    assert docx_blob[:2] == b"PK"
    docx_xml = _read_docx_xml(docx_blob, "word/document.xml")
    # Heading bookmarks present.
    assert list(docx_xml.iter(f"{{{W_NS}}}bookmarkStart"))
    # Page numbers in footer.
    assert "PAGE" in _docx_footer_xml(docx_blob)
    # Native footnotes exist.
    assert any(
        n in str(zipfile.ZipFile(io.BytesIO(docx_blob)).namelist())
        for n in ["footnotes.xml"]
    )

    # PDF — outline tree, page numbers, footnotes appendix
    pdf_blob = RENDERERS["pdf"].render(RenderSpec(**shared))
    assert pdf_blob.startswith(b"%PDF-")
    pdf_text = _pdf_text(pdf_blob)
    assert "Footnotes" in pdf_text
    assert "Page" in pdf_text  # page number footer

    # PPTX — bullets are real OOXML, deck has sources slide
    pptx_blob = RENDERERS["pptx"].render(RenderSpec(**shared))
    assert pptx_blob[:2] == b"PK"
    pptx_text = _pptx_all_text(pptx_blob)
    assert "Sources" in pptx_text

    # XLSX — multi-sheet workbook so the auto-Cover triggers.
    xlsx_spec = RenderSpec(
        **shared,
        table_data={
            "sheets": [
                {
                    "sheet_name": "Comparables",
                    "headers": ["Property", "R/sqm", "Days on market"],
                    "rows": [
                        ["Unit 8A", "R/sqm 28,400", 47],
                        ["Unit 12B", "R/sqm 29,100", 32],
                    ],
                },
                {
                    "sheet_name": "Assumptions",
                    "headers": ["Driver", "Value"],
                    "rows": [["Growth rate", "12%"]],
                },
            ],
        },
    )
    xlsx_blob = RENDERERS["xlsx"].render(xlsx_spec)
    assert xlsx_blob[:2] == b"PK"
    sheets = _xlsx_sheetnames(xlsx_blob)
    assert "Cover" in sheets
    assert "Comparables" in sheets
    # Sources sheet appears because the body has [PROV:...].
    assert "Sources" in sheets


def test_bellwether_matrix_multilingual_smoke():
    """Same body in en / de / fr / ja must round-trip cleanly in
    all four formats. The fixture body is English; what we're
    verifying is that the locale-aware chrome paths (appendix
    headings, page footer labels, sheet names) don't crash on
    non-Latin locales + actually carry the locale-correct labels."""
    for locale in ("en", "de", "fr", "ja"):
        shared = {
            "title": "Sea Point CMA",
            "content": _BELLWETHER_BODY,
            "sections": [],
            "professional_format": False,
            "branding": {
                "primary_color": "1a73e8",
                "company_name": "Cyrenza Partners",
                "locale": locale,
            },
        }
        # DOCX — page footer label is locale-aware.
        docx_blob = RENDERERS["docx"].render(RenderSpec(**shared))
        assert docx_blob[:2] == b"PK"
        # PDF — Footnotes heading is locale-aware.
        pdf_blob = RENDERERS["pdf"].render(RenderSpec(**shared))
        assert pdf_blob.startswith(b"%PDF-")
        # PPTX — Sources slide heading is locale-aware.
        pptx_blob = RENDERERS["pptx"].render(RenderSpec(**shared))
        assert pptx_blob[:2] == b"PK"
        # XLSX — Cover + Sources sheet names are locale-aware.
        xlsx_spec = RenderSpec(
            **shared,
            table_data={
                "sheets": [
                    {
                        "sheet_name": "KPIs",
                        "headers": ["Metric", "Value"],
                        "rows": [["Revenue", "$1,000,000"]],
                    },
                    {
                        "sheet_name": "Inputs",
                        "headers": ["Driver", "Value"],
                        "rows": [["Growth", "12%"]],
                    },
                ],
            },
        )
        xlsx_blob = RENDERERS["xlsx"].render(xlsx_spec)
        assert xlsx_blob[:2] == b"PK"
        labels = appendix_labels(locale)
        # Every format's locale label must surface somewhere.
        if locale != "en":
            footer = _docx_footer_xml(docx_blob)
            assert labels["page"] in footer
            assert labels["of"] in footer
            pdf_text = _pdf_text(pdf_blob)
            assert labels["footnotes"] in pdf_text
            pptx_text = _pptx_all_text(pptx_blob)
            assert labels["sources"] in pptx_text
            xlsx_names = _xlsx_sheetnames(xlsx_blob)
            assert labels["cover"] in xlsx_names
            assert labels["sources"] in xlsx_names
