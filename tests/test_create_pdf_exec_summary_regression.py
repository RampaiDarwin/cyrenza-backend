"""Regression: the PDF executive-summary branch must not ``NameError``.

Before the fix, ``_create_pdf`` rendered the executive summary from inside
the cover/TOC block and called the nested ``_parse_content_to_story`` helper
*before* that helper was defined further down the same function — a guaranteed
``NameError`` whenever a professional PDF carried an executive summary. The fix
moved the exec-summary render below the helper definitions.

This drives a professional document (``sections=[]`` + ``content`` well over the
500-char professional threshold, with an explicit ``## Executive Summary``
section) through the real renderer and asserts it produces a valid PDF without
raising.
"""

from __future__ import annotations

from cyrenza.tools.create_artifact import _create_pdf

_PARA = (
    "The subject opportunity is evaluated across pricing, comparable "
    "evidence, and risk; the analysis below supports the recommendation. "
)
_CONTENT = (
    "## Executive Summary\n\n"
    + _PARA * 4
    + "\n\n## Findings\n\n"
    + _PARA * 4
    + "\n\n## Recommendation\n\n"
    + _PARA * 4
)


def test_pdf_executive_summary_branch_renders_without_nameerror() -> None:
    assert len(_CONTENT.strip()) > 500  # ensure the professional path is taken
    pdf = _create_pdf(
        title="Atlantic Quarter Valuation",
        content=_CONTENT,
        sections=[],
        branding={"company_name": "Cy Realty", "primary_color": "#1a73e8"},
        professional_format=True,
    )
    assert isinstance(pdf, (bytes, bytearray))
    assert bytes(pdf[:4]) == b"%PDF"
    assert len(pdf) > 1000
