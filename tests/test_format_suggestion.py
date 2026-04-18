"""T12.P7 — content-driven format suggestion + optional-section picker.

Deterministic heuristics with tight thresholds so the FE banner
fires only on content shapes that genuinely warrant a different
format. Tests lock in the three core rules + the optional-section
filter contract.
"""

from __future__ import annotations

import pytest

from cyrenza.tools._artifact_advisor import (
    FormatSuggestion,
    pick_optional_sections,
    suggest_better_format,
)


class _Sec:
    """Lightweight SectionSpec stand-in — pick_optional_sections only
    reads .heading and .required."""

    def __init__(self, heading: str, required: bool = True):
        self.heading = heading
        self.required = required


class TestFormatSuggestionTableHeavy:
    def test_docx_with_25_table_rows_suggests_xlsx(self):
        rows = [["r", "s", "t"] for _ in range(25)]
        sug = suggest_better_format(
            current_format="docx",
            findings={}, table_data={"headers": ["a", "b", "c"], "rows": rows},
            charts=[],
        )
        assert isinstance(sug, FormatSuggestion)
        assert sug.from_format == "docx"
        assert sug.to_format == "xlsx"
        assert "row" in sug.reason.lower()

    def test_pdf_with_many_rows_also_suggests_xlsx(self):
        rows = [["r"] for _ in range(50)]
        sug = suggest_better_format(
            current_format="pdf", findings={},
            table_data={"headers": ["a"], "rows": rows}, charts=[],
        )
        assert sug is not None
        assert sug.to_format == "xlsx"

    def test_few_rows_no_suggestion(self):
        rows = [["r"] for _ in range(5)]
        sug = suggest_better_format(
            current_format="docx", findings={},
            table_data={"headers": ["a"], "rows": rows}, charts=[],
        )
        assert sug is None

    def test_xlsx_with_many_rows_no_suggestion(self):
        # Already in the right format.
        rows = [["r"] for _ in range(100)]
        sug = suggest_better_format(
            current_format="xlsx", findings={"tables": [{}]},
            table_data={"rows": rows}, charts=[],
        )
        assert sug is None


class TestFormatSuggestionChartHeavy:
    def test_docx_with_three_charts_suggests_pptx(self):
        charts = [
            {"bytes": b"x", "caption": "Chart 1"},
            {"bytes": b"y", "caption": "Chart 2"},
            {"bytes": b"z", "caption": "Chart 3"},
        ]
        sug = suggest_better_format(
            current_format="docx",
            findings={}, table_data=None, charts=charts,
        )
        assert sug is not None
        assert sug.to_format == "pptx"
        assert "chart" in sug.reason.lower()

    def test_pdf_with_three_charts_suggests_pptx(self):
        charts = [{} for _ in range(3)]
        sug = suggest_better_format(
            current_format="pdf", findings={}, table_data=None, charts=charts,
        )
        assert sug is not None
        assert sug.to_format == "pptx"

    def test_two_charts_no_suggestion(self):
        charts = [{}, {}]
        sug = suggest_better_format(
            current_format="docx", findings={}, table_data=None, charts=charts,
        )
        assert sug is None


class TestFormatSuggestionNarrativeVsXlsx:
    def test_xlsx_with_text_findings_no_tables_suggests_docx(self):
        sug = suggest_better_format(
            current_format="xlsx",
            findings={
                "key_metrics": [{"name": "m", "value": "v"}],
                "recommendations": [{"action": "a"}],
            },
            table_data=None, charts=[],
        )
        assert sug is not None
        assert sug.to_format == "docx"
        assert "narrative" in sug.reason.lower()

    def test_xlsx_with_tables_no_suggestion(self):
        sug = suggest_better_format(
            current_format="xlsx",
            findings={"tables": [{"rows": [["x"]]}]},
            table_data={"rows": [["x"]]},
            charts=[],
        )
        assert sug is None


class TestFormatSuggestionSuggestionSerialisation:
    def test_as_dict_has_from_to_reason(self):
        sug = FormatSuggestion(
            from_format="docx", to_format="xlsx", reason="test",
        )
        d = sug.as_dict()
        assert d == {"from": "docx", "to": "xlsx", "reason": "test"}


class TestOptionalSectionPicker:
    def test_no_optional_sections_returns_unchanged(self):
        sections = [_Sec("Summary"), _Sec("Findings")]
        picked = pick_optional_sections(sections, {"risks": [{"r": "r"}]})
        assert len(picked) == 2
        assert [s.heading for s in picked] == ["Summary", "Findings"]

    def test_optional_risk_section_included_when_risks_present(self):
        sections = [
            _Sec("Summary"),
            _Sec("Risk Assessment", required=False),
        ]
        picked = pick_optional_sections(
            sections, {"risks": [{"r": "r1"}]},
        )
        assert len(picked) == 2
        assert "Risk Assessment" in [s.heading for s in picked]

    def test_optional_risk_section_dropped_when_no_risks(self):
        sections = [
            _Sec("Summary"),
            _Sec("Risk Assessment", required=False),
        ]
        picked = pick_optional_sections(sections, {"key_metrics": []})
        assert len(picked) == 1
        assert [s.heading for s in picked] == ["Summary"]

    def test_required_sections_always_survive(self):
        sections = [
            _Sec("Summary"),  # required
            _Sec("Appendix", required=False),
        ]
        picked = pick_optional_sections(sections, {})  # empty findings
        assert "Summary" in [s.heading for s in picked]
        assert "Appendix" not in [s.heading for s in picked]

    def test_original_order_preserved(self):
        sections = [
            _Sec("A"),
            _Sec("Risk Assessment", required=False),
            _Sec("B"),
        ]
        picked = pick_optional_sections(
            sections, {"risks": [{"r": "r"}]},
        )
        headings = [s.heading for s in picked]
        assert headings == ["A", "Risk Assessment", "B"]

    def test_recommendations_keyword_matched(self):
        sections = [
            _Sec("Summary"),
            _Sec("Recommendations", required=False),
        ]
        picked = pick_optional_sections(
            sections, {"recommendations": [{"action": "a"}]},
        )
        assert "Recommendations" in [s.heading for s in picked]

    def test_empty_input_tolerant(self):
        assert pick_optional_sections([], None) == []
        assert pick_optional_sections([], {}) == []


class TestOptionalSectionLLMPicker:
    """The LLM-driven variant reads findings + section guidance and
    returns the model's picks. Fails open to the heuristic when the
    LLM fails (any exception, bad JSON, empty response)."""

    @pytest.mark.asyncio
    async def test_llm_success_returns_llm_picks(self, monkeypatch):
        from cyrenza.tools import _artifact_advisor as mod

        async def fake_pick(**kwargs):
            return ["Recommendations"]

        monkeypatch.setattr(mod, "_llm_pick_headings", fake_pick)
        sections = [
            _Sec("Summary"),
            _Sec("Risk Assessment", required=False),
            _Sec("Recommendations", required=False),
        ]
        picked = await mod.pick_optional_sections_llm(
            sections, {"risks": [{"r": "r"}]},
        )
        headings = [s.heading for s in picked]
        assert "Summary" in headings           # required always survives
        assert "Recommendations" in headings   # LLM picked
        assert "Risk Assessment" not in headings

    @pytest.mark.asyncio
    async def test_llm_returns_none_falls_back_to_heuristic(
        self, monkeypatch,
    ):
        from cyrenza.tools import _artifact_advisor as mod

        async def fake_pick(**kwargs):
            return None

        monkeypatch.setattr(mod, "_llm_pick_headings", fake_pick)
        sections = [
            _Sec("Summary"),
            _Sec("Risk Assessment", required=False),
        ]
        picked = await mod.pick_optional_sections_llm(
            sections, {"risks": [{"r": "r"}]},
        )
        # Heuristic keyword matches "Risk Assessment" → kept.
        assert "Risk Assessment" in [s.heading for s in picked]

    @pytest.mark.asyncio
    async def test_llm_exception_falls_back(self, monkeypatch):
        from cyrenza.tools import _artifact_advisor as mod

        async def fake_pick(**kwargs):
            raise RuntimeError("provider down")

        monkeypatch.setattr(mod, "_llm_pick_headings", fake_pick)
        sections = [
            _Sec("Summary"),
            _Sec("Risk Assessment", required=False),
        ]
        picked = await mod.pick_optional_sections_llm(
            sections, {"risks": [{"r": "r"}]},
        )
        # Heuristic fallback still produces a valid template.
        assert "Summary" in [s.heading for s in picked]

    @pytest.mark.asyncio
    async def test_no_optional_sections_returns_unchanged(
        self, monkeypatch,
    ):
        from cyrenza.tools import _artifact_advisor as mod
        sections = [_Sec("Summary"), _Sec("Findings")]
        picked = await mod.pick_optional_sections_llm(
            sections, {"risks": [{"r": "r"}]},
        )
        assert [s.heading for s in picked] == ["Summary", "Findings"]
