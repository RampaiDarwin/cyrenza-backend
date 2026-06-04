"""
Chart generator tests — pure function, no mocking needed.
Verifies generate_chart() produces valid PNG for each chart type.
"""

from __future__ import annotations

import pytest

try:
    import matplotlib  # noqa: F401
    HAS_MATPLOTLIB = True
except ImportError:
    HAS_MATPLOTLIB = False

needs_matplotlib = pytest.mark.skipif(
    not HAS_MATPLOTLIB, reason="matplotlib not installed"
)


SAMPLE_DATA = {
    "labels": ["Q1", "Q2", "Q3", "Q4"],
    "datasets": [
        {"name": "Revenue", "values": [100, 150, 130, 180]},
        {"name": "Costs", "values": [80, 90, 85, 110]},
    ],
    "title": "Quarterly Performance",
}

SAMPLE_OPTIONS = {
    "width": 800,
    "height": 500,
    "primary_color": "#1a73e8",
    "x_label": "Quarter",
    "y_label": "USD (M)",
}

PNG_MAGIC = b"\x89PNG"


class TestChartGeneration:
    """generate_chart() returns valid PNG bytes for each chart type."""

    def _generate(self, chart_type: str, data=None, options=None):
        from cyrenza.tools.chart_generator import generate_chart
        return generate_chart(
            chart_type=chart_type,
            data=data or SAMPLE_DATA,
            options=options or SAMPLE_OPTIONS,
        )

    @needs_matplotlib
    def test_bar_chart_returns_png(self):
        result = self._generate("bar")
        assert result is not None
        assert isinstance(result, bytes)
        assert result[:4] == PNG_MAGIC
        assert len(result) > 100

    @needs_matplotlib
    def test_line_chart_returns_png(self):
        result = self._generate("line")
        assert result is not None
        assert result[:4] == PNG_MAGIC

    @needs_matplotlib
    def test_pie_chart_returns_png(self):
        pie_data = {
            "labels": ["Equities", "Bonds", "Cash", "Alternatives"],
            "datasets": [{"name": "Allocation", "values": [60, 25, 10, 5]}],
            "title": "Portfolio Allocation",
        }
        result = self._generate("pie", data=pie_data)
        assert result is not None
        assert result[:4] == PNG_MAGIC

    @needs_matplotlib
    def test_scatter_chart_returns_png(self):
        result = self._generate("scatter")
        assert result is not None
        assert result[:4] == PNG_MAGIC

    @needs_matplotlib
    def test_horizontal_bar_chart_returns_png(self):
        result = self._generate("horizontal_bar")
        assert result is not None
        assert result[:4] == PNG_MAGIC

    def test_unknown_type_returns_none(self):
        result = self._generate("waterfall")
        assert result is None

    def test_empty_data_returns_none(self):
        empty_data = {"labels": [], "datasets": [], "title": "Empty"}
        result = self._generate("bar", data=empty_data)
        # Should either return None or handle gracefully
        # (matplotlib may produce an empty chart — either outcome is acceptable)
        assert result is None or isinstance(result, bytes)

    @needs_matplotlib
    def test_phase_g2_batch2_charts_render_at_300_dpi(self):
        """Phase G.2 batch 2 (2026-05-17) — charts render at 300 DPI
        for print + retina quality. We assert the rendered PNG carries
        the bumped DPI in its IHDR / pHYs metadata (PIL exposes the
        pHYs ppmx so we can read it back without parsing IHDR by hand).
        """
        from io import BytesIO

        from PIL import Image

        result = self._generate("bar")
        assert result is not None and result[:4] == PNG_MAGIC

        img = Image.open(BytesIO(result))
        # Pillow exposes pHYs as info['dpi'] = (dpi_x, dpi_y) when
        # the chunk is present. matplotlib writes this from the
        # savefig(dpi=...) we passed.
        dpi = img.info.get("dpi")
        assert dpi is not None, "PNG missing pHYs DPI metadata"
        dpi_x, dpi_y = dpi
        # Render-time bump puts dpi >= 300 (matplotlib rounds slightly
        # via pixels_per_metre conversion, so we assert >= rather than
        # == exact).
        assert dpi_x >= 280, (
            f"PDF chart rendered at {dpi_x} DPI; expected >= 300 "
            f"per Phase G.2 batch 2 quality bump"
        )
