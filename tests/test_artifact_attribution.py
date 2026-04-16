"""Q1 fix — agent self-attribution must NOT appear in rendered artifacts.

The agent is an internal tool. The firm (branding.company_name) is the
author of the deliverable. `agent_name` is preserved in
`ArtifactRow.metadata_` for audit/debug, but never rendered onto the
document body or document-metadata.
"""

from __future__ import annotations

import io
import zipfile

import pytest

from cyrenza.tools.create_artifact import _create_docx, _create_pdf, _create_pptx


AGENT = "Cy Test Agent"
FIRM = "Acme Realty"
BRANDING = {"company_name": FIRM, "primary_color": "#1a1a2e"}
SECTIONS = [
    {"title": "Executive Summary", "content": "Overview of findings."},
    {"title": "Analysis", "content": "Detailed analysis paragraph."},
]


# --------------------------------------------------------------------------
# DOCX
# --------------------------------------------------------------------------


def _docx_parts(data: bytes) -> tuple[str, str]:
    """Return (word/document.xml, docProps/core.xml) text."""
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        body = zf.read("word/document.xml").decode("utf-8")
        core = zf.read("docProps/core.xml").decode("utf-8")
    return body, core


def test_docx_cover_has_no_agent_byline():
    # Long content + no sections triggers the professional cover page path
    # in _create_docx (see the `_use_professional` gate).
    long_content = "# Heading\n\n" + ("Paragraph of cover body text. " * 60)
    data = _create_docx(
        title="Investment Memo",
        content=long_content,
        sections=[],
        branding=BRANDING,
        agent_name=AGENT,
    )
    body, _ = _docx_parts(data)
    assert "Prepared by" not in body, "agent byline phrase leaked into DOCX body"
    assert AGENT not in body, "agent_name leaked into DOCX body"
    # Firm branding SHOULD appear on the cover (company paragraph survives).
    assert FIRM in body, "firm branding missing from DOCX cover body"


def test_docx_core_author_is_firm_not_agent():
    data = _create_docx(
        title="Investment Memo",
        content="# Heading\n\nBody.",
        sections=SECTIONS,
        branding=BRANDING,
        agent_name=AGENT,
    )
    _, core = _docx_parts(data)
    assert f">{FIRM}<" in core, f"core.author should be {FIRM!r}"
    assert AGENT not in core, "agent_name leaked into DOCX core properties"


# --------------------------------------------------------------------------
# PDF
# --------------------------------------------------------------------------


def _pdf_text_and_info(data: bytes) -> tuple[str, dict]:
    import pdfplumber

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        text = "\n".join((p.extract_text() or "") for p in pdf.pages)
        info = dict(pdf.metadata or {})
    return text, info


def test_pdf_cover_has_no_agent_name():
    data = _create_pdf(
        title="Investment Memo",
        content="# Heading\n\nBody paragraph for the PDF.",
        sections=SECTIONS,
        branding=BRANDING,
        agent_name=AGENT,
    )
    text, _ = _pdf_text_and_info(data)
    assert AGENT not in text, "agent_name leaked into PDF body text"
    assert FIRM in text, "firm branding missing from PDF body text"


def test_pdf_author_metadata_is_firm():
    data = _create_pdf(
        title="Investment Memo",
        content="# Heading\n\nBody.",
        sections=SECTIONS,
        branding=BRANDING,
        agent_name=AGENT,
    )
    _, info = _pdf_text_and_info(data)
    author = info.get("Author") or info.get("/Author") or ""
    assert author == FIRM, f"PDF Author should be {FIRM!r}, got {author!r}"


# --------------------------------------------------------------------------
# PPTX
# --------------------------------------------------------------------------


def test_pptx_cover_slide_has_no_prepared_by():
    from pptx import Presentation

    data = _create_pptx(
        title="Investment Memo",
        content="# Heading\n\n## Section 1\n\nBody.",
        sections=SECTIONS,
        branding=BRANDING,
        agent_name=AGENT,
    )
    prs = Presentation(io.BytesIO(data))
    slide1 = prs.slides[0]
    collected: list[str] = []
    for shape in slide1.shapes:
        if shape.has_text_frame:
            for para in shape.text_frame.paragraphs:
                for run in para.runs:
                    collected.append(run.text)
    joined = " | ".join(collected)
    assert "Prepared by" not in joined, f"'Prepared by' leaked into PPTX cover: {joined}"
    assert AGENT not in joined, f"agent_name leaked into PPTX cover: {joined}"
    assert FIRM in joined, "firm branding missing from PPTX cover"


# --------------------------------------------------------------------------
# Missing branding — no crash, falls back to "Cyrenza"
# --------------------------------------------------------------------------


def test_empty_branding_renders_cleanly():
    # DOCX
    docx_bytes = _create_docx(
        title="Memo",
        content="# Heading\n\nBody.",
        sections=SECTIONS,
        branding={},
        agent_name=AGENT,
    )
    body, core = _docx_parts(docx_bytes)
    assert "Prepared by " not in body
    assert AGENT not in body
    assert AGENT not in core
    assert ">Cyrenza<" in core  # fallback author

    # PDF
    pdf_bytes = _create_pdf(
        title="Memo",
        content="# Heading\n\nBody.",
        sections=SECTIONS,
        branding={},
        agent_name=AGENT,
    )
    text, info = _pdf_text_and_info(pdf_bytes)
    assert AGENT not in text
    author = info.get("Author") or info.get("/Author") or ""
    assert author == "Cyrenza"

    # PPTX — just needs to not crash.
    pptx_bytes = _create_pptx(
        title="Memo",
        content="# Heading\n\n## Sec\n\nBody.",
        sections=SECTIONS,
        branding={},
        agent_name=AGENT,
    )
    assert len(pptx_bytes) > 1000
