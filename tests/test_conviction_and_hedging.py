"""Capability 2 — conviction & hedging rules in the engine + quality gate.

Verifies:
  * ``_maybe_promote_on_low_conviction`` only fires when BOTH
    conditions hold: a recommendation-style section is present AND
    the reviewer scored conviction below the floor.
  * The promoted verdict surfaces a ``conviction_below_floor`` issue
    with ``major`` severity + the rationale the reviewer provided.
  * ``_conclusion_hedge_density`` counts hedge-word sentences inside
    Recommendation/Decision/Conclusion sections, and returns 0.0 when
    the artifact has no such section (no false-positives on pure
    descriptive memos).
"""

from __future__ import annotations

from cyrenza.tools.artifact_synthesis.engine import (
    _maybe_promote_on_low_conviction,
)
from cyrenza.tools.artifact_synthesis.quality_gate import (
    _CONCLUSION_HEDGE_DENSITY_WARN,
    _conclusion_hedge_density,
)
from cyrenza.tools.artifact_synthesis.reviewer import ReviewerVerdict
from cyrenza.tools.artifact_synthesis.spec import (
    SynthesisResult,
    SynthesizedSection,
)


def _verdict(conviction: int | None, rationale: str = "") -> ReviewerVerdict:
    return ReviewerVerdict(
        passed=True,
        issues=[],
        reviewer_model="claude-opus-4-6",
        parse_failed=False,
        conviction_score=conviction,
        conviction_rationale=rationale,
    )


# ---------------------------------------------------------------------------
# Conviction promotion
# ---------------------------------------------------------------------------


def test_conviction_not_promoted_when_score_meets_floor():
    content = "## Recommendation\nProceed with the acquisition at $42M."
    v = _verdict(conviction=7)
    assert _maybe_promote_on_low_conviction(content, v) is None


def test_conviction_not_promoted_when_no_recommendation_section():
    content = "## Market scan\nSector activity was up 12% YoY."
    v = _verdict(conviction=2)  # low but the artifact has no call to make
    assert _maybe_promote_on_low_conviction(content, v) is None


def test_conviction_not_promoted_when_score_absent():
    content = "## Recommendation\nProceed with the acquisition."
    v = _verdict(conviction=None)  # reviewer didn't score this dimension
    assert _maybe_promote_on_low_conviction(content, v) is None


def test_conviction_promoted_to_major_when_low_and_rec_present():
    content = "## Recommendation\nWe think it might be prudent to consider approval."
    v = _verdict(conviction=3, rationale="Hedged wording; no commitment.")
    patched = _maybe_promote_on_low_conviction(content, v)
    assert patched is not None
    assert patched.passed is False
    assert any(
        i.code == "conviction_below_floor" and i.severity == "major"
        for i in patched.issues
    )
    # Original reviewer metadata carried through
    assert patched.conviction_score == 3
    assert patched.conviction_rationale == "Hedged wording; no commitment."


def test_conviction_promotion_preserves_existing_issues():
    """Pre-existing reviewer issues should still appear on the patched
    verdict; the conviction issue is appended, not replacing."""
    from cyrenza.tools.artifact_synthesis.reviewer import ReviewIssue
    v = ReviewerVerdict(
        passed=False,
        issues=[ReviewIssue(severity="minor", description="typo in §3")],
        conviction_score=2,
        conviction_rationale="Laid out options without choosing one.",
    )
    patched = _maybe_promote_on_low_conviction(
        "## Decision\nWe could do X or Y.", v,
    )
    assert patched is not None
    assert len(patched.issues) == 2
    codes = {i.code for i in patched.issues}
    assert "conviction_below_floor" in codes


# ---------------------------------------------------------------------------
# Hedging density in conclusions
# ---------------------------------------------------------------------------


def _result(sections: list[SynthesizedSection]) -> SynthesisResult:
    return SynthesisResult(
        title="Test",
        sections=sections,
        model_used="test",
        input_tokens=0,
        output_tokens=0,
        latency_ms=0,
        quality_score=1.0,
    )


def test_hedge_density_zero_when_no_conclusion_section():
    r = _result([
        SynthesizedSection(
            heading="Market Scan",
            body="Rates might drift higher. Supply could tighten. Perhaps margins compress.",
        ),
    ])
    # "might / could / perhaps" are in a non-conclusion section —
    # ignored by the conclusion-specific check.
    assert _conclusion_hedge_density(r) == 0.0


def test_hedge_density_high_in_hedgy_recommendation():
    r = _result([
        SynthesizedSection(
            heading="Recommendation",
            body=(
                "We might approve. It could work. Perhaps proceed. "
                "The deal possibly clears DD."
            ),
        ),
    ])
    density = _conclusion_hedge_density(r)
    assert density > _CONCLUSION_HEDGE_DENSITY_WARN


def test_hedge_density_low_in_decisive_recommendation():
    r = _result([
        SynthesizedSection(
            heading="Recommendation",
            body=(
                "Approve at $42M with 65% LTV. Cap the earnout at $5M. "
                "Close by 30 June."
            ),
        ),
    ])
    density = _conclusion_hedge_density(r)
    assert density < 0.1


def test_hedge_density_handles_empty_sections_safely():
    r = _result([])
    assert _conclusion_hedge_density(r) == 0.0
    r2 = _result([
        SynthesizedSection(heading="Conclusion", body=""),
    ])
    assert _conclusion_hedge_density(r2) == 0.0
