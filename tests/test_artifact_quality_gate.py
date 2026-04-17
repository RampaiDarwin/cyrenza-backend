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
    _NUMERIC_CLAIM,
    _NUMERIC_CLAIM_MIN_V1,
    _NUMERIC_CLAIM_MIN_V2,
    _NUMERIC_CLAIM_V2,
    _count_numeric_claims,
    _count_numeric_claims_v2,
    _evaluate_v2_pass,
    _headings_match,
    _headings_match_v2,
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
