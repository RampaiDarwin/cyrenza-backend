"""Per-industry quality-gate threshold tests (T-AE Phase 0 P0.3).

Verifies the per-industry calibration in
``cyrenza.tools.artifact_synthesis.quality_gate``:

  * Legal / Insurance narrative ratio floor is 2.0 (was 3.0 globally).
  * Finance / CRE narrative ratio floor is 3.0 (strictest — these
    artifacts are expected to be substantially denser than the
    input narrative).
  * Residential / Consulting / Marketing / Business ratio floor is 2.5.
  * Legal / Insurance hedge-uncited density ceiling is 0.45 (was 0.30
    globally). Legal prose is structurally hedge-heavy; the old 0.30
    ceiling flagged legitimate professional writing.
  * CRE / Finance hedge ceiling stays at 0.25 (strictest — numeric
    artifacts with low tolerance for unsupported hedges).
  * Others stay at 0.30.
  * Provenance coverage minimum is 0.80 for EVERY vertical — the core
    quality bar that makes the provenance moat meaningful.
  * Unknown / unrecognised domain falls back to the mid-tier default
    (3.0 / 0.30 / 0.80 / 3.0).

The end-to-end tests assemble a synthesis result with a specific
narrative ratio and verify the industry's floor is applied — a 2.5x
ratio passes Legal (floor 2.0) but fails Finance (floor 3.0).
"""
from __future__ import annotations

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

    def test_legal_raises_hedge_ceiling_drops_narrative_floor(self):
        t = resolve_gate_thresholds("legal")
        assert t.narrative_ratio_min == 2.0
        assert t.hedge_uncited_density_max == 0.45
        assert t.provenance_coverage_min == 0.80  # unchanged

    def test_insurance_matches_legal(self):
        """Insurance and legal share the hedge-heavy professional-prose
        profile — they should resolve to the same thresholds."""
        assert resolve_gate_thresholds("insurance") == resolve_gate_thresholds(
            "legal"
        )

    def test_finance_strictest_on_hedges_and_narrative(self):
        t = resolve_gate_thresholds("finance")
        assert t.narrative_ratio_min == 3.0
        assert t.hedge_uncited_density_max == 0.25
        assert t.provenance_coverage_min == 0.80

    def test_cre_matches_finance(self):
        assert resolve_gate_thresholds(
            "commercial_real_estate"
        ) == resolve_gate_thresholds("finance")

    @pytest.mark.parametrize("industry", [
        "residential_real_estate",
        "consulting",
        "marketing",
        "business",
    ])
    def test_mid_tier_industries_use_2_5_narrative_and_0_30_hedge(
        self, industry,
    ):
        t = resolve_gate_thresholds(industry)
        assert t.narrative_ratio_min == 2.5
        assert t.hedge_uncited_density_max == 0.30

    def test_unknown_industry_falls_back_to_default(self):
        t = resolve_gate_thresholds("not_a_real_vertical")
        assert t == _DEFAULT_GATE_THRESHOLDS

    def test_none_industry_falls_back_to_default(self):
        assert resolve_gate_thresholds(None) == _DEFAULT_GATE_THRESHOLDS

    def test_empty_string_industry_falls_back_to_default(self):
        assert resolve_gate_thresholds("") == _DEFAULT_GATE_THRESHOLDS

    def test_provenance_coverage_min_is_constant_across_all_industries(self):
        """The provenance moat — 0.80 on every vertical without exception."""
        for industry in (
            "legal", "finance", "insurance", "commercial_real_estate",
            "residential_real_estate", "consulting", "marketing", "business",
        ):
            assert resolve_gate_thresholds(industry).provenance_coverage_min == 0.80

    def test_thresholds_are_frozen(self):
        """The dataclass is frozen — callers can't mutate the table in
        place and corrupt the defaults for other verticals."""
        t = resolve_gate_thresholds("legal")
        with pytest.raises(Exception):  # FrozenInstanceError or AttributeError
            t.narrative_ratio_min = 1.0  # type: ignore[misc]


# ---------------------------------------------------------------------------
# End-to-end narrative ratio — the legal spec should PASS at 2.5x where
# the finance spec FAILS at the same ratio.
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

    def test_legal_artifact_passes_2_5x_ratio(self):
        """Legal floor is 2.0x — a 2.5x ratio must NOT flag."""
        spec = _make_spec_with_domain(Domain.LEGAL, narrative_word_count=100)
        result = _make_result_with_body_words(250)  # 2.5x
        report = evaluate(result, spec)
        assert not _has_narrative_ratio_issue(report.issues), (
            f"Legal 2.5x ratio should pass but got issue: "
            f"{[i.code for i in report.issues]}"
        )

    def test_finance_artifact_fails_2_5x_ratio(self):
        """Finance floor is 3.0x — a 2.5x ratio MUST flag."""
        spec = _make_spec_with_domain(Domain.FINANCE, narrative_word_count=100)
        result = _make_result_with_body_words(250)  # 2.5x
        report = evaluate(result, spec)
        assert _has_narrative_ratio_issue(report.issues), (
            f"Finance 2.5x ratio should fail but issues were: "
            f"{[i.code for i in report.issues]}"
        )

    def test_cre_artifact_fails_2_5x_ratio(self):
        """CRE mirrors finance — 3.0x floor."""
        spec = _make_spec_with_domain(
            Domain.COMMERCIAL_REAL_ESTATE, narrative_word_count=100,
        )
        result = _make_result_with_body_words(250)
        report = evaluate(result, spec)
        assert _has_narrative_ratio_issue(report.issues)

    def test_insurance_artifact_passes_2_5x_ratio(self):
        """Insurance mirrors legal — 2.0x floor."""
        spec = _make_spec_with_domain(
            Domain.INSURANCE, narrative_word_count=100,
        )
        result = _make_result_with_body_words(250)
        report = evaluate(result, spec)
        assert not _has_narrative_ratio_issue(report.issues)

    def test_legal_artifact_fails_below_floor(self):
        """Even on a permissive industry, below-floor still flags."""
        spec = _make_spec_with_domain(Domain.LEGAL, narrative_word_count=100)
        result = _make_result_with_body_words(180)  # 1.8x < 2.0 legal floor
        report = evaluate(result, spec)
        assert _has_narrative_ratio_issue(report.issues)

    def test_consulting_artifact_passes_2_6x(self):
        """Consulting floor is 2.5x — 2.6x passes."""
        spec = _make_spec_with_domain(
            Domain.CONSULTING, narrative_word_count=100,
        )
        result = _make_result_with_body_words(260)
        report = evaluate(result, spec)
        assert not _has_narrative_ratio_issue(report.issues)

    def test_consulting_artifact_fails_2_4x(self):
        """Consulting 2.4x is below the 2.5x floor — flags."""
        spec = _make_spec_with_domain(
            Domain.CONSULTING, narrative_word_count=100,
        )
        result = _make_result_with_body_words(240)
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
# Regression guard — the per-industry table must not accidentally grow
# an inconsistent entry that silently loosens the core provenance moat.
# ---------------------------------------------------------------------------


class TestIndustryTableInvariants:

    def test_all_entries_are_IndustryGateThresholds(self):
        from cyrenza.tools.artifact_synthesis.quality_gate import (
            _GATE_THRESHOLDS_BY_INDUSTRY,
        )
        for industry, thresholds in _GATE_THRESHOLDS_BY_INDUSTRY.items():
            assert isinstance(thresholds, IndustryGateThresholds), (
                f"Industry {industry} has wrong type: {type(thresholds)}"
            )

    def test_every_vertical_covered(self):
        """Every production industry must have an explicit entry — no
        silent fallback to the default for shipping verticals."""
        from cyrenza.tools.artifact_synthesis.quality_gate import (
            _GATE_THRESHOLDS_BY_INDUSTRY,
        )
        for industry in (
            "legal", "finance", "insurance", "commercial_real_estate",
            "residential_real_estate", "consulting", "marketing", "business",
        ):
            assert industry in _GATE_THRESHOLDS_BY_INDUSTRY, (
                f"Production industry {industry!r} missing from gate table"
            )

    def test_no_industry_drops_below_provenance_floor(self):
        """Loosening provenance coverage below 0.80 for ANY vertical
        would undermine the four-marker moat. Tripwire."""
        from cyrenza.tools.artifact_synthesis.quality_gate import (
            _GATE_THRESHOLDS_BY_INDUSTRY,
        )
        for industry, t in _GATE_THRESHOLDS_BY_INDUSTRY.items():
            assert t.provenance_coverage_min >= 0.80, (
                f"Industry {industry} has provenance floor "
                f"{t.provenance_coverage_min} — below the 0.80 moat bar"
            )
