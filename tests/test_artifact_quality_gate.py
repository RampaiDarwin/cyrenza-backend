"""Tests for quality-gate V2 tightening (Remediation Phase 4: B4, B5).

Covers:
  * _headings_match_v2 rejects evasion surface (substring trick).
  * _headings_match_v2 still accepts the real V1-class matches
    (ampersand normalisation, section-number prefix, minor edits).
  * _NUMERIC_CLAIM_V2 catches bare-integer + context-noun claims
    V1 missed; every V1 shape continues to match under V2.
  * _NUMERIC_CLAIM_MIN_V2 lowers the short-circuit from 4 to 2.
  * evaluate()'s V1 verdict is unchanged; the V2 shadow never
    flips the returned QualityReport.passed.
"""

from __future__ import annotations

import pytest

from cyrenza.tools.artifact_synthesis.quality_gate import (
    _FILLER_EXCLUSIONS_BY_INDUSTRY,
    _FILLER_PATTERNS_BASE,
    _HEDGE_VERBS,
    _NUMERIC_CLAIM,
    _NUMERIC_CLAIM_MIN_V1,
    _NUMERIC_CLAIM_MIN_V2,
    _NUMERIC_CLAIM_V2,
    _count_numeric_claims,
    _count_numeric_claims_v2,
    _evaluate_v2_pass,
    _filler_hit_rate_per_1000,
    _filler_patterns_for_industry,
    _headings_match,
    _headings_match_v2,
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
# B4 heading-match V2
# ---------------------------------------------------------------------


class TestHeadingsMatchV2:
    """The V1 substring fallback let "Key" match "Key Findings &
    Recommendations". V2 replaces substring with token-set Jaccard
    OR Levenshtein ratio — both of which reject that evasion."""

    def test_rejects_trivial_substring_evasion(self):
        # This was the primary B4 bug: "Key" is a required heading;
        # the model wrote "Key Findings & Recommendations" and V1
        # let it through via `e in a`. V2 must reject.
        assert _headings_match("Key", "Key Findings & Recommendations")
        assert not _headings_match_v2("Key", "Key Findings & Recommendations")

    def test_accepts_exact_match(self):
        assert _headings_match_v2("Executive Summary", "Executive Summary")

    def test_accepts_ampersand_vs_and_normalisation(self):
        assert _headings_match_v2("Risks & Mitigants", "Risks and Mitigants")
        assert _headings_match_v2("Risks and Mitigants", "Risks & Mitigants")

    def test_accepts_leading_section_number(self):
        assert _headings_match_v2("Executive Summary", "1. Executive Summary")
        assert _headings_match_v2("Executive Summary", "1) Executive Summary")

    def test_accepts_token_reorder_via_jaccard(self):
        # Both have the same bag of significant tokens.
        assert _headings_match_v2(
            "Risks and Mitigants", "Mitigants and Risks",
        )

    def test_accepts_minor_typo_via_ratio(self):
        # Single-character drift should still pass at ratio >= 0.85.
        assert _headings_match_v2(
            "Executive Summary", "Executve Summary",
        )

    def test_rejects_unrelated_heading(self):
        assert not _headings_match_v2(
            "Executive Summary", "Appendix B: Raw Data",
        )

    def test_rejects_partial_overlap_below_jaccard_floor(self):
        assert not _headings_match_v2("Sources", "Sources of Revenue")

    def test_empty_inputs_are_not_matches(self):
        assert not _headings_match_v2("", "Executive Summary")
        assert not _headings_match_v2("Executive Summary", "")
        assert not _headings_match_v2("", "")


# ---------------------------------------------------------------------
# B5 numeric-claim regex V2
# ---------------------------------------------------------------------


class TestNumericClaimV2:
    """V2 catches bare-integer + domain-context claims that V1 let
    slip. Every V1 shape must keep counting under V2 (regression)."""

    @pytest.mark.parametrize(
        "text,expected_match",
        [
            # V2 additions.
            ("50 employees", True),
            ("across 12 markets", True),
            ("100 basis points", True),
            ("3 jurisdictions", True),
            ("the firm has 250 users", True),
            # Non-numeric — must NOT match.
            ("many employees were let go", False),
            ("several markets expanded", False),
        ],
    )
    def test_v2_bare_integer_context_noun(self, text, expected_match):
        matches = _NUMERIC_CLAIM_V2.findall(text)
        assert bool(matches) == expected_match, (
            f"Text: {text!r}; got matches: {matches!r}"
        )

    @pytest.mark.parametrize(
        "text",
        [
            "5%",
            "$4.2M",
            "8x EBITDA",
            "1,234,567",
            "2024 was a strong year",  # year shape
            "€500 million",
            "50 bps",
            "3.5x multiple",
        ],
    )
    def test_v2_keeps_v1_shapes(self, text):
        # Regression guard: V2 is strictly a superset of V1.
        assert _NUMERIC_CLAIM.search(text), f"V1 baseline missed: {text!r}"
        assert _NUMERIC_CLAIM_V2.search(text), f"V2 lost V1 shape: {text!r}"

    def test_count_comparison(self):
        text = (
            "Revenue was $5M with 20% margin across 12 markets with "
            "50 employees and 3 jurisdictions over 5 years."
        )
        v1 = _count_numeric_claims(text)
        v2 = _count_numeric_claims_v2(text)
        # V2 catches the bare-integer claims V1 missed.
        assert v2 > v1

    def test_threshold_lowered(self):
        assert _NUMERIC_CLAIM_MIN_V1 == 4
        assert _NUMERIC_CLAIM_MIN_V2 == 2
        assert _NUMERIC_CLAIM_MIN_V2 < _NUMERIC_CLAIM_MIN_V1


# ---------------------------------------------------------------------
# Shadow-diff integration with evaluate()
# ---------------------------------------------------------------------


def _make_spec(**overrides) -> ArtifactSpec:
    return ArtifactSpec(
        title="Test",
        artifact_type="report",
        audience=overrides.get("audience", Audience.EXECUTIVE),
        domain=Domain.GENERAL,
        narrative="short narrative " * 30,  # >= 50 words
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


class TestEvaluateShadow:
    def test_evaluate_returns_quality_report(self):
        body = "Solid body " * 500
        spec = _make_spec(audience=Audience.INTERNAL_PEER)
        result = _make_result([("Summary", body), ("Details", body)])
        report = evaluate(result, spec)
        # Canonical verdict is V1 — pass/fail must be derived from V1.
        assert hasattr(report, "passed")
        assert hasattr(report, "score")
        assert isinstance(report.score, float)

    def test_v2_passes_when_all_rules_satisfied(self):
        # A clean artifact: required headings match exactly, word
        # count well above floor, no numeric claims at all.
        from cyrenza.tools.artifact_synthesis.templates import (
            SectionSpec as TemplateSection,
        )
        spec = _make_spec(audience=Audience.INTERNAL_PEER)
        spec.resolved_template = [
            TemplateSection(heading="Summary", min_words=50, required=True),
            TemplateSection(heading="Findings", min_words=50, required=True),
        ]
        body = "Narrative body text expanding on analysis " * 200
        result = _make_result([
            ("Summary", body),
            ("Findings", body),
        ])
        full_text = "\n\n".join(s.body for s in result.sections)
        # V2 should pass a clean artifact.
        assert _evaluate_v2_pass(result, spec, full_text) is True

    def test_v2_rejects_heading_evasion(self):
        """Simulate a template where 'Key' is required. V1 accepts
        'Key Findings & Recommendations' (substring); V2 rejects."""
        spec = _make_spec(audience=Audience.INTERNAL_PEER)
        # Patch in a tiny resolved_template so the required heading
        # list is deterministic.
        from cyrenza.tools.artifact_synthesis.templates import (
            SectionSpec as TemplateSection,
        )
        spec.resolved_template = [
            TemplateSection(heading="Key", min_words=50, required=True),
        ]
        body = "Solid body " * 500
        result = _make_result([
            ("Key Findings & Recommendations", body),
        ])
        full_text = "\n\n".join(s.body for s in result.sections)
        # V2 rejects the evasion.
        assert _evaluate_v2_pass(result, spec, full_text) is False

    def test_shadow_never_overrides_v1_verdict(self):
        """evaluate()'s returned passed flag is V1, not V2. Even when
        V2 disagrees, the canonical verdict is unchanged."""
        spec = _make_spec(audience=Audience.INTERNAL_PEER)
        from cyrenza.tools.artifact_synthesis.templates import (
            SectionSpec as TemplateSection,
        )
        spec.resolved_template = [
            TemplateSection(heading="Key", min_words=50, required=True),
        ]
        body = "Solid body " * 500
        result = _make_result([
            ("Key Findings & Recommendations", body),
        ])
        report = evaluate(result, spec)
        # V1 accepts the substring match — missing_sections is NOT
        # in the issues list.
        codes = {i.code for i in report.issues}
        assert "missing_sections" not in codes


# ---------------------------------------------------------------------
# T12.P2 — per-section word floor
# ---------------------------------------------------------------------


class TestPerSectionWordFloor:
    """V1 checks the total word count. V2 requires each required
    section to clear its own declared min_words. A bloated Exec
    Summary compensating for a 30-word Methodology used to pass
    V1; V2 blocks."""

    def test_all_sections_above_floor_returns_empty(self):
        from cyrenza.tools.artifact_synthesis.templates import (
            SectionSpec as TemplateSection,
        )
        spec = _make_spec(audience=Audience.INTERNAL_PEER)
        spec.resolved_template = [
            TemplateSection(heading="Summary", min_words=50, required=True),
            TemplateSection(heading="Findings", min_words=50, required=True),
        ]
        body = "Solid analysis " * 60  # 120 words
        result = _make_result([
            ("Summary", body),
            ("Findings", body),
        ])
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
        body_long = "Solid analysis word " * 300   # 900 words
        body_thin = "Solid analysis word " * 20    # 60 words — below 200
        result = _make_result([
            ("Summary", body_long),
            ("Findings", body_thin),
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
        body_ok = "Solid analysis word " * 30  # 90 words — meets Summary
        thin = "minimal " * 5  # well below Extras min
        result = _make_result([
            ("Summary", body_ok),
            ("Extras", thin),
        ])
        assert _per_section_floor_failures(result, spec) == []

    def test_missing_section_not_flagged_here(self):
        # Missing sections are V1's job (missing_sections issue);
        # per-section floor shouldn't double-flag.
        from cyrenza.tools.artifact_synthesis.templates import (
            SectionSpec as TemplateSection,
        )
        spec = _make_spec(audience=Audience.INTERNAL_PEER)
        spec.resolved_template = [
            TemplateSection(heading="Summary", min_words=50, required=True),
            TemplateSection(heading="Findings", min_words=50, required=True),
        ]
        body = "Solid analysis " * 60
        result = _make_result([("Summary", body)])  # Findings missing
        assert _per_section_floor_failures(result, spec) == []


# ---------------------------------------------------------------------
# T12.P2 — hedge-verb uncited-density gate
# ---------------------------------------------------------------------


class TestHedgeVerbCitationGate:
    def test_empty_text_returns_zero(self):
        assert _hedge_verb_uncited_density("") == 0.0

    def test_no_hedge_verbs_returns_zero(self):
        text = (
            "This document contains opinions about nothing "
            "specific. Stay tuned."
        )
        assert _hedge_verb_uncited_density(text) == 0.0

    def test_hedge_verb_with_citation_is_cited(self):
        # "pursued" is a hedge verb. Marker in the same sentence →
        # cited → density 0.
        text = (
            "The company pursued aggressive international expansion "
            "[PROV:c1:f-1:5]."
        )
        assert _hedge_verb_uncited_density(text) == 0.0

    def test_hedge_verb_without_citation_counts(self):
        text = "The company pursued aggressive international expansion."
        assert _hedge_verb_uncited_density(text) == 1.0

    def test_estimate_flag_counts_as_cited(self):
        # The author explicitly flagged the claim as non-factual —
        # that's not a citation miss.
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
        # Two hedge sentences; one cited, one not → 0.5.
        text = (
            "The firm acquired a minority stake in the target. "
            "It expanded operations into new markets [PROV:a:b:1]."
        )
        density = _hedge_verb_uncited_density(text)
        assert 0.4 <= density <= 0.6

    def test_hedge_verbs_set_not_empty(self):
        # Regression: if someone accidentally empties the verb set
        # the rule becomes a no-op.
        assert len(_HEDGE_VERBS) > 20


# ---------------------------------------------------------------------
# T12.P2 — per-industry filler rate
# ---------------------------------------------------------------------


class TestPerIndustryFiller:
    def test_base_pattern_list_nonempty(self):
        assert len(_FILLER_PATTERNS_BASE) >= 30

    def test_unknown_industry_uses_full_base_list(self):
        assert _filler_patterns_for_industry("unknown") == _FILLER_PATTERNS_BASE

    def test_legal_excludes_legitimate_boilerplate(self):
        legal_list = _filler_patterns_for_industry("legal")
        # Exclusions apply.
        excluded = _FILLER_EXCLUSIONS_BY_INDUSTRY["legal"]
        patterns_text = {p.pattern for p in legal_list}
        for ex in excluded:
            assert ex not in patterns_text
        # Base patterns that aren't excluded remain.
        assert any(
            "it is important to note" in p.pattern for p in legal_list
        )

    def test_short_doc_vacuously_passes(self):
        # < 50 words — rate = 0 regardless of hits.
        text = "It is important to note that this is short."
        hits, rate = _filler_hit_rate_per_1000(text, "general")
        assert rate == 0.0

    def test_filler_rate_flags_over_threshold(self):
        # 200-word doc with 4 filler hits = 20 per 1000 words →
        # well over the 3/1000 threshold.
        body = "Solid analysis word " * 50  # 150+ words
        filler_line = (
            "It is important to note that needless to say "
            "at the end of the day in conclusion, this matters. "
        )
        text = body + filler_line
        _hits, rate = _filler_hit_rate_per_1000(text, "general")
        assert rate > 3.0

    def test_clean_doc_under_threshold(self):
        body = "Well-structured analysis drawing on six comparables. " * 100
        _hits, rate = _filler_hit_rate_per_1000(body, "general")
        assert rate < 3.0

    def test_legal_doc_allows_excluded_phrase(self):
        # In legal docs "as mentioned above" is routine; the
        # industry-exclusion should mean we don't count it.
        text = (
            "The court held that as mentioned above the defendant "
            "failed to meet the burden of proof. The plaintiff's "
            "arguments as stated earlier were considered. The panel "
            "reached its conclusion as mentioned earlier. "
        ) * 30
        _hits_legal, rate_legal = _filler_hit_rate_per_1000(text, "legal")
        _hits_gen, rate_gen = _filler_hit_rate_per_1000(text, "general")
        # Legal excludes "as mentioned (above|earlier)" and
        # "as stated (above|earlier)" — the legal rate must be
        # strictly lower.
        assert rate_legal < rate_gen


# ---------------------------------------------------------------------
# T12.P2 — V2 shadow pass integration
# ---------------------------------------------------------------------


class TestV2ShadowWithT12P2Rules:
    """End-to-end: _evaluate_v2_pass returns False on the three new
    failure modes. V1 verdict remains canonical — evaluate() only
    ticks the shadow-diff counter, never blocks."""

    def test_v2_rejects_per_section_thin(self):
        from cyrenza.tools.artifact_synthesis.templates import (
            SectionSpec as TemplateSection,
        )
        spec = _make_spec(audience=Audience.INTERNAL_PEER)
        spec.resolved_template = [
            TemplateSection(heading="Summary", min_words=50, required=True),
            TemplateSection(heading="Methodology", min_words=400, required=True),
        ]
        long_body = "Expanded analysis commentary " * 400  # 1600 words
        thin_body = "Thin content " * 10                   # 20 words
        result = _make_result([
            ("Summary", long_body),
            ("Methodology", thin_body),
        ])
        full_text = "\n\n".join(s.body for s in result.sections)
        assert _evaluate_v2_pass(result, spec, full_text) is False

    def test_v2_rejects_hedge_density(self):
        # Hand-craft a document dominated by uncited hedge-verb
        # sentences.
        from cyrenza.tools.artifact_synthesis.templates import (
            SectionSpec as TemplateSection,
        )
        spec = _make_spec(audience=Audience.INTERNAL_PEER)
        spec.resolved_template = [
            TemplateSection(heading="Summary", min_words=50, required=True),
        ]
        uncited_hedges = (
            "The firm acquired three competitors this year. "
            "It expanded operations across five regions. "
            "The company pursued an aggressive growth strategy. "
            "The board launched a new product line. "
            "Executives reported strong demand. "
        ) * 20
        result = _make_result([("Summary", uncited_hedges)])
        full_text = uncited_hedges
        assert _evaluate_v2_pass(result, spec, full_text) is False

    def test_v2_rejects_heavy_filler(self):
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
        # Pad with a bit of real content so word count is reasonable
        # but filler rate per 1000 remains high.
        text = filler * 20 + "Analysis detail. " * 30
        result = _make_result([("Summary", text)])
        full_text = text
        assert _evaluate_v2_pass(result, spec, full_text) is False

    def test_v2_accepts_clean_artifact(self):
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
        result = _make_result([
            ("Summary", body),
            ("Findings", body),
        ])
        full_text = "\n\n".join(s.body for s in result.sections)
        assert _evaluate_v2_pass(result, spec, full_text) is True

    def test_evaluate_does_not_block_on_v2_only_failure(self):
        # V1 passes, V2 fails — evaluate().passed must remain True.
        from cyrenza.tools.artifact_synthesis.templates import (
            SectionSpec as TemplateSection,
        )
        spec = _make_spec(audience=Audience.INTERNAL_PEER)
        spec.resolved_template = [
            TemplateSection(heading="Summary", min_words=50, required=True),
            TemplateSection(heading="Methodology", min_words=400, required=True),
        ]
        # Long enough to clear V1's total-word floor; thin
        # Methodology triggers V2's per-section floor only.
        long_body = "Expanded analysis commentary word " * 800
        thin_body = "Thin content word " * 10
        result = _make_result([
            ("Summary", long_body),
            ("Methodology", thin_body),
        ])
        report = evaluate(result, spec)
        # V1 has no per-section floor, so the report's passed stays
        # True (total word count is well above the audience floor,
        # required headings match, and so on).
        assert report.passed is True
