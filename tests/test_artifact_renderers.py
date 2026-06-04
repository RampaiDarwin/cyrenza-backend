"""Renderer protocol tests (Tranche 7).

Each registered format is exercised through the uniform
``Renderer.render(RenderSpec)`` interface. Complex binary formats
(docx/pdf/pptx/xlsx) are validated for non-empty byte output and
magic-byte prefixes where applicable. Text formats round-trip
through UTF-8.
"""

from __future__ import annotations

import pytest

from cyrenza.tools.artifact_renderers import (
    RENDERERS,
    Renderer,
    RenderSpec,
    supported_formats,
)


def _spec(**overrides) -> RenderSpec:
    base = dict(
        title="Test Artifact",
        content=(
            "This is a test artifact with some substantive content. "
            "It includes a paragraph, some numbers like $1,234.56 "
            "[PROV:c1:f-test:1], and more structure.\n\n"
            "Second paragraph for structure."
        ),
        sections=None,
        branding=None,
        charts=[],
        table_data=None,
        agent_name="test-agent",
        professional_format=True,
    )
    base.update(overrides)
    return RenderSpec(**base)


# ---------------------------------------------------------------
# Protocol + registry invariants
# ---------------------------------------------------------------


def test_all_nine_formats_registered():
    assert set(supported_formats()) == {
        "csv", "docx", "html", "json", "markdown",
        "pdf", "pptx", "txt", "xlsx",
    }


def test_every_renderer_conforms_to_protocol():
    for fmt, renderer in RENDERERS.items():
        assert isinstance(renderer, Renderer), f"{fmt} renderer fails Protocol check"
        assert renderer.format == fmt
        assert callable(renderer.render)


# ---------------------------------------------------------------
# Text formats — deterministic byte output
# ---------------------------------------------------------------


def test_markdown_renderer_round_trip():
    spec = _spec(content="# Heading\n\nBody text.")
    out = RENDERERS["markdown"].render(spec)
    assert isinstance(out, bytes)
    assert out.decode("utf-8") == "# Heading\n\nBody text."


def test_html_renderer_round_trip():
    """Phase G.5 — HTML renderer wraps the fragment in a full
    HTML5 document. The original body content must reach the
    rendered output unchanged inside <main>."""
    spec = _spec(content="<p>Hello</p>")
    out = RENDERERS["html"].render(spec).decode("utf-8")
    assert out.startswith("<!doctype html>")
    assert '<html lang="' in out
    assert "<main" in out
    assert "<p>Hello</p>" in out
    assert out.rstrip().endswith("</html>")


def test_txt_renderer_round_trip():
    spec = _spec(content="Plain text only.")
    out = RENDERERS["txt"].render(spec)
    assert out.decode("utf-8") == "Plain text only."


# ---------------------------------------------------------------
# Structured formats — byte floors + magic-byte checks
# ---------------------------------------------------------------


def test_csv_renderer_produces_nonempty_bytes():
    spec = _spec(table_data={
        "headers": ["Name", "Revenue"],
        "rows": [["Acme", "$100"], ["Corp", "$200"]],
    })
    out = RENDERERS["csv"].render(spec)
    assert isinstance(out, bytes)
    assert len(out) > 0
    text = out.decode("utf-8")
    assert "Name" in text and "Revenue" in text
    assert "Acme" in text


def test_json_renderer_produces_json_bytes():
    import json as _json
    spec = _spec(content="Report summary.", table_data={
        "headers": ["k"], "rows": [["v1"], ["v2"]],
    })
    out = RENDERERS["json"].render(spec)
    assert isinstance(out, bytes)
    parsed = _json.loads(out.decode("utf-8"))
    assert isinstance(parsed, dict)


def test_docx_renderer_produces_zip_magic():
    """DOCX is a zip (PK\\x03\\x04 prefix)."""
    out = RENDERERS["docx"].render(_spec())
    assert out[:4] == b"PK\x03\x04"
    assert len(out) > 1000  # non-trivial content


def test_xlsx_renderer_produces_zip_magic():
    out = RENDERERS["xlsx"].render(_spec(table_data={
        "headers": ["A", "B"], "rows": [["1", "2"]],
    }))
    assert out[:4] == b"PK\x03\x04"
    assert len(out) > 1000


def test_pptx_renderer_produces_zip_magic():
    out = RENDERERS["pptx"].render(_spec())
    assert out[:4] == b"PK\x03\x04"
    assert len(out) > 1000


def test_pdf_renderer_produces_pdf_magic():
    out = RENDERERS["pdf"].render(_spec())
    assert out[:4] == b"%PDF"
    assert len(out) > 1000


# ---------------------------------------------------------------
# Dispatch semantics — unknown format handling happens in create_artifact
# but the registry should at least report unknowns cleanly.
# ---------------------------------------------------------------


def test_unknown_format_not_in_registry():
    assert RENDERERS.get("pptx-lol") is None
    assert RENDERERS.get("") is None


def test_sections_passthrough_to_complex_renderers():
    """Renderers receiving ``sections`` should still emit bytes — the
    hand-authored sections legacy path goes through the same
    renderer.render(...) dispatch as the Phase-1 structured path."""
    spec = _spec(
        sections=[
            {"heading": "Intro", "content": "Intro text."},
            {"heading": "Body", "content": "Body text."},
        ],
        professional_format=False,
    )
    docx_out = RENDERERS["docx"].render(spec)
    assert docx_out[:4] == b"PK\x03\x04"
    pdf_out = RENDERERS["pdf"].render(spec)
    assert pdf_out[:4] == b"%PDF"
