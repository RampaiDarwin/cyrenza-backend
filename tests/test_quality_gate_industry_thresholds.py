"""CRE quality-gate threshold tests."""
from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from cyrenza.tools.artifact_synthesis.quality_gate import (
    _DEFAULT_GATE_THRESHOLDS,
    IndustryGateThresholds,
    evaluate,
    resolve_gate_thresholds,
)
from cyrenza.tools.artifact_synthesis.spec import (
    ArtifactSpec,
    Audience,
    Domain,
    Findings,
    SynthesisResult,
    SynthesizedSection,
)

# ---------------------------------------------------------------------------
# Threshold lookup (pure).
# ---------------------------------------------------------------------------


class TestResolveGateThresholds:

    def test_cre_uses_strict_thresholds(self):
        t = resolve_gate_thresholds("commercial_real_estate")
        assert t.narrative_ratio_min == 3.0
        assert t.hedge_uncited_density_max == 0.25
        assert t.provenance_coverage_min == 0.80

    def test_unknown_industry_falls_back_to_default(self):
        t = resolve_gate_thresholds("not_a_real_vertical")
        assert t == _DEFAULT_GATE_THRESHOLDS

    def test_none_industry_falls_back_to_default(self):
        assert resolve_gate_thresholds(None) == _DEFAULT_GATE_THRESHOLDS

    def test_empty_string_industry_falls_back_to_default(self):
        assert resolve_gate_thresholds("") == _DEFAULT_GATE_THRESHOLDS

    def test_provenance_coverage_min_is_constant_for_cre(self):
        assert resolve_gate_thresholds("commercial_real_estate").provenance_coverage_min == 0.80

    def test_thresholds_are_frozen(self):
        """The dataclass is frozen — callers can't mutate the table in
        place and corrupt the defaults for other verticals."""
        t = resolve_gate_thresholds("commercial_real_estate")
        with pytest.raises(FrozenInstanceError):
            t.narrative_ratio_min = 1.0  # type: ignore[misc]


# ---------------------------------------------------------------------------
# End-to-end CRE narrative-ratio behavior.
# ---------------------------------------------------------------------------


def _make_spec_with_domain(
    domain: str, narrative_word_count: int,
) -> ArtifactSpec:
    # Use a short word repeated to hit the exact word count; bypasses
    # the 50-word threshold that gates narrative-ratio checking when
    # the narrative is too short to matter.
    narrative = "word " * narrative_word_count
    return ArtifactSpec(
        title="Test",
        artifact_type="report",
        audience=Audience.EXECUTIVE,
        domain=domain,
        narrative=narrative.strip(),
        findings=Findings(),
        format="docx",
    )


def _make_result_with_body_words(body_word_count: int) -> SynthesisResult:
    # Plain ASCII word body — avoids triggering the non-English locale
    # short-circuit (which would skip checks 5/6/7).
    body_text = "content " * body_word_count
    return SynthesisResult(
        title="Test",
        sections=[
            SynthesizedSection(
                heading="Executive Summary",
                body=body_text.strip(),
                order=1,
            ),
        ],
        model_used="test-model",
        input_tokens=0,
        output_tokens=0,
        latency_ms=0.0,
        quality_score=0.0,
    )


def _has_narrative_ratio_issue(issues) -> bool:
    return any(i.code == "insufficient_depth_vs_narrative" for i in issues)


class TestNarrativeRatioPerIndustry:

    def test_cre_artifact_fails_2_5x_ratio(self):
        """CRE uses a strict 3.0x floor."""
        spec = _make_spec_with_domain(
            Domain.COMMERCIAL_REAL_ESTATE, narrative_word_count=100,
        )
        result = _make_result_with_body_words(250)
        report = evaluate(result, spec)
        assert _has_narrative_ratio_issue(report.issues)

    def test_cre_artifact_fails_below_floor(self):
        spec = _make_spec_with_domain(
            Domain.COMMERCIAL_REAL_ESTATE, narrative_word_count=100,
        )
        result = _make_result_with_body_words(180)
        report = evaluate(result, spec)
        assert _has_narrative_ratio_issue(report.issues)

    def test_general_domain_still_uses_3x_default(self):
        """Domain.GENERAL is not in the industry table — falls back."""
        spec = _make_spec_with_domain(
            Domain.GENERAL, narrative_word_count=100,
        )
        result = _make_result_with_body_words(250)
        report = evaluate(result, spec)
        assert _has_narrative_ratio_issue(report.issues)


# ---------------------------------------------------------------------------
# Regression guard for the CRE provenance floor.
# ---------------------------------------------------------------------------


class TestIndustryTableInvariants:

    def test_all_entries_are_industry_gate_thresholds(self):
        from cyrenza.tools.artifact_synthesis.quality_gate import (
            _GATE_THRESHOLDS_BY_INDUSTRY,
        )
        for industry, thresholds in _GATE_THRESHOLDS_BY_INDUSTRY.items():
            assert isinstance(thresholds, IndustryGateThresholds), (
                f"Industry {industry} has wrong type: {type(thresholds)}"
            )

    def test_live_vertical_covered(self):
        """The live CRE industry has an explicit gate entry."""
        from cyrenza.tools.artifact_synthesis.quality_gate import (
            _GATE_THRESHOLDS_BY_INDUSTRY,
        )
        assert "commercial_real_estate" in _GATE_THRESHOLDS_BY_INDUSTRY

    def test_no_industry_drops_below_provenance_floor(self):
        """CRE provenance coverage cannot fall below 0.80."""
        from cyrenza.tools.artifact_synthesis.quality_gate import (
            _GATE_THRESHOLDS_BY_INDUSTRY,
        )
        for industry, t in _GATE_THRESHOLDS_BY_INDUSTRY.items():
            assert t.provenance_coverage_min >= 0.80, (
                f"Industry {industry} has provenance floor "
                f"{t.provenance_coverage_min} — below the 0.80 moat bar"
            )
