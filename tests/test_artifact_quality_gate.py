"""Quality-gate tests — single-path V2 behaviour.

The gate has one verdict. The rules:
  * Required sections must match (token-set Jaccard OR Levenshtein
    ratio — no substring fallback).
  * Audience word floor must be met.
  * Every required section must clear its own min_words.
  * Narrative ratio must be ≥ 3x.
  * Numeric-claim coverage must hit 80% provenance (triggers at ≥ 2).
  * Hedge-verb sentence uncited density must be ≤ 30%.
  * Per-industry filler density must be ≤ 3 per 1000 words.
  * No empty sections.
"""

from __future__ import annotations

import pytest

from cyrenza.tools.artifact_synthesis.quality_gate import (
    _FILLER_EXCLUSIONS_BY_INDUSTRY,
    _FILLER_PATTERNS_BASE,
    _HEDGE_VERBS,
    _NUMERIC_CLAIM,
    _NUMERIC_CLAIM_MIN,
    _count_numeric_claims,
    _filler_hit_rate_per_1000,
    _filler_patterns_for_industry,
    _headings_match,
    _hedge_verb_uncited_density,
    _per_section_floor_failures,
    evaluate,
)
from cyrenza.tools.artifact_synthesis.spec import (
    ArtifactSpec,
    Audience,
    Domain,
    Findings,
    SynthesisResult,
    SynthesizedSection,
)


# ---------------------------------------------------------------------
# Heading match
# ---------------------------------------------------------------------


class TestHeadingsMatch:
    """No substring evasion — 'Key' does NOT match 'Key Findings...'."""

    def test_rejects_substring_evasion(self):
        assert not _headings_match(
            "Key", "Key Findings & Recommendations",
        )

    def test_accepts_exact_match(self):
        assert _headings_match("Executive Summary", "Executive Summary")

    def test_accepts_ampersand_vs_and(self):
        assert _headings_match("Risks & Mitigants", "Risks and Mitigants")
        assert _headings_match("Risks and Mitigants", "Risks & Mitigants")

    def test_accepts_leading_section_number(self):
        assert _headings_match("Executive Summary", "1. Executive Summary")
        assert _headings_match("Executive Summary", "1) Executive Summary")

    def test_accepts_token_reorder_via_jaccard(self):
        assert _headings_match(
            "Risks and Mitigants", "Mitigants and Risks",
        )

    def test_accepts_minor_typo_via_ratio(self):
        assert _headings_match("Executive Summary", "Executve Summary")

    def test_rejects_unrelated_heading(self):
        assert not _headings_match(
            "Executive Summary", "Appendix B: Raw Data",
        )

    def test_rejects_partial_overlap_below_jaccard_floor(self):
        assert not _headings_match("Sources", "Sources of Revenue")

    def test_empty_inputs_are_not_matches(self):
        assert not _headings_match("", "Executive Summary")
        assert not _headings_match("Executive Summary", "")
        assert not _headings_match("", "")


# ---------------------------------------------------------------------
# Numeric-claim regex
# ---------------------------------------------------------------------


class TestNumericClaimRegex:

    @pytest.mark.parametrize(
        "text",
        [
            "5%", "$4.2M", "8x EBITDA", "1,234,567",
            "2024", "€500 million", "50 bps", "3.5x",
            "50 employees", "12 markets", "100 basis points",
            "3 jurisdictions", "250 users",
        ],
    )
    def test_matches_numeric_shape(self, text):
        assert _NUMERIC_CLAIM.search(text), (
            f"Regex missed numeric claim: {text!r}"
        )

    @pytest.mark.parametrize(
        "text",
        [
            "many employees", "several markets", "some users",
            "no numbers at all",
        ],
    )
    def test_rejects_non_numeric(self, text):
        assert not _NUMERIC_CLAIM.search(text)

    def test_min_threshold_is_two(self):
        assert _NUMERIC_CLAIM_MIN == 2


# ---------------------------------------------------------------------
# Per-section word floor
# ---------------------------------------------------------------------


def _make_spec(**overrides) -> ArtifactSpec:
    return ArtifactSpec(
        title="Test",
        artifact_type="report",
        audience=overrides.get("audience", Audience.EXECUTIVE),
        domain=overrides.get("domain", Domain.GENERAL),
        narrative="short narrative " * 30,
        findings=Findings(),
        format="docx",
    )


def _make_result(sections: list[tuple[str, str]]) -> SynthesisResult:
    return SynthesisResult(
        title="Test",
        sections=[
            SynthesizedSection(heading=h, body=b, order=i + 1)
            for i, (h, b) in enumerate(sections)
        ],
        model_used="test-model",
        input_tokens=0,
        output_tokens=0,
        latency_ms=0.0,
        quality_score=0.0,
    )


class TestPerSectionWordFloor:

    def test_all_sections_above_floor_passes(self):
        from cyrenza.tools.artifact_synthesis.templates import (
            SectionSpec as TemplateSection,
        )
        spec = _make_spec(audience=Audience.INTERNAL_PEER)
        spec.resolved_template = [
            TemplateSection(heading="Summary", min_words=50, required=True),
            TemplateSection(heading="Findings", min_words=50, required=True),
        ]
        body = "Solid analysis " * 60
        result = _make_result([("Summary", body), ("Findings", body)])
        assert _per_section_floor_failures(result, spec) == []

    def test_one_section_below_floor_flagged(self):
        from cyrenza.tools.artifact_synthesis.templates import (
            SectionSpec as TemplateSection,
        )
        spec = _make_spec(audience=Audience.INTERNAL_PEER)
        spec.resolved_template = [
            TemplateSection(heading="Summary", min_words=50, required=True),
            TemplateSection(heading="Findings", min_words=200, required=True),
        ]
        result = _make_result([
            ("Summary", "Solid analysis word " * 300),
            ("Findings", "Solid analysis word " * 20),
        ])
        failures = _per_section_floor_failures(result, spec)
        assert len(failures) == 1
        heading, actual, required = failures[0]
        assert heading == "Findings"
        assert actual < required

    def test_optional_sections_not_gated(self):
        from cyrenza.tools.artifact_synthesis.templates import (
            SectionSpec as TemplateSection,
        )
        spec = _make_spec(audience=Audience.INTERNAL_PEER)
        spec.resolved_template = [
            TemplateSection(heading="Summary", min_words=50, required=True),
            TemplateSection(heading="Extras", min_words=500, required=False),
        ]
        result = _make_result([
            ("Summary", "Solid analysis word " * 30),
            ("Extras", "thin " * 5),
        ])
        assert _per_section_floor_failures(result, spec) == []

    def test_missing_section_not_double_flagged(self):
        from cyrenza.tools.artifact_synthesis.templates import (
            SectionSpec as TemplateSection,
        )
        spec = _make_spec(audience=Audience.INTERNAL_PEER)
        spec.resolved_template = [
            TemplateSection(heading="Summary", min_words=50, required=True),
            TemplateSection(heading="Findings", min_words=50, required=True),
        ]
        result = _make_result([("Summary", "Solid analysis " * 60)])
        assert _per_section_floor_failures(result, spec) == []


# ---------------------------------------------------------------------
# Hedge-verb citation gate
# ---------------------------------------------------------------------


class TestHedgeVerbCitationGate:

    def test_empty_text_returns_zero(self):
        assert _hedge_verb_uncited_density("") == 0.0

    def test_no_hedge_verbs_returns_zero(self):
        text = "This document contains opinions. Stay tuned."
        assert _hedge_verb_uncited_density(text) == 0.0

    def test_hedge_verb_with_citation_is_cited(self):
        text = (
            "The company pursued aggressive international expansion "
            "[PROV:c1:f-1:5]."
        )
        assert _hedge_verb_uncited_density(text) == 0.0

    def test_hedge_verb_without_citation_counts(self):
        text = "The company pursued aggressive international expansion."
        assert _hedge_verb_uncited_density(text) == 1.0

    def test_estimate_flag_counts_as_cited(self):
        text = (
            "The company pursued international expansion "
            "[ESTIMATE: 15% impact]."
        )
        assert _hedge_verb_uncited_density(text) == 0.0

    def test_web_marker_counts_as_cited(self):
        text = (
            "Reuters reported record earnings last quarter "
            "[WEB:abc123def456:reuters.com:2026-04-18]."
        )
        assert _hedge_verb_uncited_density(text) == 0.0

    def test_mixed_density(self):
        text = (
            "The firm acquired a minority stake in the target. "
            "It expanded operations into new markets [PROV:a:b:1]."
        )
        density = _hedge_verb_uncited_density(text)
        assert 0.4 <= density <= 0.6

    def test_hedge_verbs_set_nonempty(self):
        assert len(_HEDGE_VERBS) > 20


# ---------------------------------------------------------------------
# Per-industry filler
# ---------------------------------------------------------------------


class TestPerIndustryFiller:

    def test_base_pattern_list_nonempty(self):
        assert len(_FILLER_PATTERNS_BASE) >= 30

    def test_unknown_industry_uses_full_base(self):
        assert _filler_patterns_for_industry("unknown") == _FILLER_PATTERNS_BASE

    def test_legal_excludes_boilerplate(self):
        legal = _filler_patterns_for_industry("legal")
        excluded = _FILLER_EXCLUSIONS_BY_INDUSTRY["legal"]
        patterns = {p.pattern for p in legal}
        for ex in excluded:
            assert ex not in patterns
        assert any(
            "it is important to note" in p.pattern for p in legal
        )

    def test_short_doc_vacuously_passes(self):
        _hits, rate = _filler_hit_rate_per_1000(
            "Short text.", "general",
        )
        assert rate == 0.0

    def test_heavy_filler_flagged(self):
        body = "Solid analysis word " * 50
        filler = (
            "It is important to note that needless to say "
            "at the end of the day in conclusion, this matters. "
        )
        _hits, rate = _filler_hit_rate_per_1000(body + filler, "general")
        assert rate > 3.0

    def test_clean_doc_under_threshold(self):
        body = "Well-structured analysis drawing on six comparables. " * 100
        _hits, rate = _filler_hit_rate_per_1000(body, "general")
        assert rate < 3.0

    def test_legal_allows_excluded_phrase(self):
        text = (
            "The court held that as mentioned above the defendant "
            "failed to meet the burden. The plaintiff's arguments "
            "as stated earlier were considered. The panel reached "
            "its conclusion as mentioned earlier. "
        ) * 30
        _h_legal, rate_legal = _filler_hit_rate_per_1000(text, "legal")
        _h_gen, rate_gen = _filler_hit_rate_per_1000(text, "general")
        assert rate_legal < rate_gen


# ---------------------------------------------------------------------
# evaluate() end-to-end
# ---------------------------------------------------------------------


class TestEvaluate:

    def test_clean_artifact_passes(self):
        from cyrenza.tools.artifact_synthesis.templates import (
            SectionSpec as TemplateSection,
        )
        spec = _make_spec(audience=Audience.INTERNAL_PEER)
        spec.resolved_template = [
            TemplateSection(heading="Summary", min_words=50, required=True),
            TemplateSection(heading="Findings", min_words=50, required=True),
        ]
        body = (
            "The analysis shows a clear picture across all dimensions. "
            "Detailed narrative continues with substantive content "
            "throughout the discussion. "
        ) * 80
        result = _make_result([("Summary", body), ("Findings", body)])
        report = evaluate(result, spec)
        assert report.passed is True

    def test_heading_evasion_rejected(self):
        from cyrenza.tools.artifact_synthesis.templates import (
            SectionSpec as TemplateSection,
        )
        spec = _make_spec(audience=Audience.INTERNAL_PEER)
        spec.resolved_template = [
            TemplateSection(heading="Key", min_words=50, required=True),
        ]
        body = "Solid body " * 500
        result = _make_result([
            ("Key Findings & Recommendations", body),
        ])
        report = evaluate(result, spec)
        assert report.passed is False
        codes = {i.code for i in report.issues}
        assert "missing_sections" in codes

    def test_per_section_thin_rejected(self):
        from cyrenza.tools.artifact_synthesis.templates import (
            SectionSpec as TemplateSection,
        )
        spec = _make_spec(audience=Audience.INTERNAL_PEER)
        spec.resolved_template = [
            TemplateSection(heading="Summary", min_words=50, required=True),
            TemplateSection(heading="Methodology", min_words=400, required=True),
        ]
        result = _make_result([
            ("Summary", "Expanded analysis commentary word " * 800),
            ("Methodology", "Thin content word " * 10),
        ])
        report = evaluate(result, spec)
        assert report.passed is False
        codes = {i.code for i in report.issues}
        assert "per_section_floor" in codes

    def test_hedge_uncited_rejected(self):
        from cyrenza.tools.artifact_synthesis.templates import (
            SectionSpec as TemplateSection,
        )
        spec = _make_spec(audience=Audience.INTERNAL_PEER)
        spec.resolved_template = [
            TemplateSection(heading="Summary", min_words=50, required=True),
        ]
        hedges = (
            "The firm acquired three competitors this year. "
            "It expanded operations across five regions. "
            "The company pursued an aggressive growth strategy. "
            "The board launched a new product line. "
            "Executives reported strong demand. "
        ) * 20
        result = _make_result([("Summary", hedges)])
        report = evaluate(result, spec)
        assert report.passed is False
        codes = {i.code for i in report.issues}
        assert "claim_uncited" in codes

    def test_heavy_filler_rejected(self):
        from cyrenza.tools.artifact_synthesis.templates import (
            SectionSpec as TemplateSection,
        )
        spec = _make_spec(audience=Audience.INTERNAL_PEER)
        spec.resolved_template = [
            TemplateSection(heading="Summary", min_words=50, required=True),
        ]
        filler = (
            "It is important to note that this is relevant. "
            "Needless to say the analysis follows. "
            "At the end of the day we arrive at a conclusion. "
            "In conclusion, the path forward is clear. "
        )
        text = filler * 20 + "Analysis detail. " * 30
        result = _make_result([("Summary", text)])
        report = evaluate(result, spec)
        assert report.passed is False
        codes = {i.code for i in report.issues}
        assert "filler_density" in codes
