"""Phase G.3 batch 2 (2026-05-17) — PPTX native chart_part charts.

Closes the deferred-from-G.3 item:

  * ``PPTXBuilder.add_native_chart_slide(chart_type=..., categories=...,
    series=...)`` emits a native python-pptx chart (real ``chart_part``
    in the .pptx zip) instead of a pre-rendered image.
  * ``_create_pptx`` auto-routes structured chart specs (chart_type +
    categories + series) to the native path; opaque image bytes still
    fall through to the legacy ``add_chart_slide`` for back-compat.

Asserts via raw zip inspection that the chart parts land at
``ppt/charts/chart{N}.xml`` (the canonical native-chart location).
"""
from __future__ import annotations

import io
import zipfile

import pytest

from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
from cyrenza.tools.pptx_builder import PPTXBuilder


def _chart_part_names(blob: bytes) -> list[str]:
    """Return every chart{N}.xml entry inside the .pptx zip."""
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        return sorted(
            n for n in z.namelist()
            if n.startswith("ppt/charts/chart") and n.endswith(".xml")
        )


# ---------------------------------------------------------------------------
# Native chart builder primitive.
# ---------------------------------------------------------------------------


def test_add_native_chart_slide_emits_real_chart_part_in_zip():
    builder = PPTXBuilder({})
    builder.add_cover(title="Test", agent_name="")
    builder.add_native_chart_slide(
        "Quarterly Revenue",
        chart_type="bar",
        categories=["Q1", "Q2", "Q3", "Q4"],
        series=[
            {"name": "Revenue", "values": [100, 150, 130, 180]},
            {"name": "Cost", "values": [80, 90, 85, 110]},
        ],
        caption="USD millions",
    )
    blob = builder.to_bytes()
    parts = _chart_part_names(blob)
    assert len(parts) == 1, (
        f"Expected 1 native chart part; got {parts}"
    )
    # Chart XML carries the series names as plain text — assert one.
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        chart_xml = z.read(parts[0]).decode("utf-8")
    assert "Revenue" in chart_xml
    assert "Cost" in chart_xml


def test_add_native_chart_slide_accepts_line_pie_column():
    for chart_type in ("line", "pie", "column"):
        builder = PPTXBuilder({})
        builder.add_cover(title="T", agent_name="")
        builder.add_native_chart_slide(
            f"{chart_type} test",
            chart_type=chart_type,
            categories=["A", "B", "C"],
            series=[{"name": "X", "values": [1, 2, 3]}],
        )
        blob = builder.to_bytes()
        assert _chart_part_names(blob), (
            f"chart_type={chart_type!r} produced no chart part"
        )


def test_add_native_chart_slide_unknown_type_is_silent_no_op():
    """Unknown chart type → log + skip; the rest of the deck still
    renders cleanly."""
    builder = PPTXBuilder({})
    builder.add_cover(title="T", agent_name="")
    builder.add_native_chart_slide(
        "Bad type",
        chart_type="waterfall",
        categories=["A"],
        series=[{"name": "x", "values": [1]}],
    )
    blob = builder.to_bytes()
    # No chart parts, but deck still parses.
    assert _chart_part_names(blob) == []
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        # Cover slide still there.
        assert any(n.startswith("ppt/slides/slide") for n in z.namelist())


# ---------------------------------------------------------------------------
# Renderer-level routing.
# ---------------------------------------------------------------------------


def test_renderer_routes_structured_chart_spec_to_native_path():
    spec = RenderSpec(
        title="Q3 Memo",
        content="## Findings\n\nQuarterly performance.",
        sections=[],
        charts=[
            {
                "chart_type": "bar",
                "categories": ["Q1", "Q2", "Q3"],
                "series": [
                    {"name": "Revenue", "values": [10, 12, 14]},
                ],
                "caption": "Revenue by quarter (USD M)",
            },
        ],
        professional_format=False,
    )
    blob = RENDERERS["pptx"].render(spec)
    parts = _chart_part_names(blob)
    assert len(parts) == 1, (
        "Structured chart spec should route to add_native_chart_slide; "
        f"chart parts present: {parts}"
    )


def test_renderer_falls_back_to_image_chart_when_spec_is_opaque_bytes():
    """Back-compat — a chart entry that only has 'bytes' (image) still
    routes through the image-based add_chart_slide, no native chart
    part emitted."""
    fake_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
    spec = RenderSpec(
        title="t", content="body", sections=[],
        charts=[{"bytes": fake_png, "caption": "screenshot"}],
        professional_format=False,
    )
    blob = RENDERERS["pptx"].render(spec)
    # No native chart part — only an image-embedded chart slide.
    assert _chart_part_names(blob) == []
    # Sanity: deck still parses + has at least one slide.
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        slides = [
            n for n in z.namelist()
            if n.startswith("ppt/slides/slide") and n.endswith(".xml")
        ]
        assert len(slides) >= 1


def test_renderer_mixed_charts_route_each_to_the_right_path():
    fake_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100
    spec = RenderSpec(
        title="t", content="body", sections=[],
        charts=[
            {
                "chart_type": "line",
                "categories": ["a", "b", "c"],
                "series": [{"name": "x", "values": [1, 2, 3]}],
                "caption": "native chart",
            },
            {"bytes": fake_png, "caption": "image chart"},
            {
                "chart_type": "pie",
                "categories": ["red", "green", "blue"],
                "series": [{"name": "x", "values": [40, 35, 25]}],
            },
        ],
        professional_format=False,
    )
    blob = RENDERERS["pptx"].render(spec)
    # Two native charts (line + pie); the PNG goes through the image
    # path so no extra chart_part.
    assert len(_chart_part_names(blob)) == 2
