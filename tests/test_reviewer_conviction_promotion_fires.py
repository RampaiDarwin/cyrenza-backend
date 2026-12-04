"""Phase B — conviction promotion fires on the consolidated reviewer path.

Before Phase B (2026-05-15), ``create_artifact`` called the
standalone helper ``run_reviewer_with_retry`` and skipped the
conviction-promotion logic in
:func:`cyrenza.tools.artifact_synthesis.engine._maybe_promote_on_low_conviction`.
That meant a verdict could ship with ``passed=True`` even when the
reviewer scored conviction below the floor — the audit's
"conviction-promotion only fires on the dead path" finding.

Phase B routes ``create_artifact`` through
:func:`synthesize_and_review` so the promotion runs on the live
path. These tests lock that contract:

  * the helper promotes ``passed=True`` → ``passed=False`` with a
    major ``conviction_below_floor`` issue when the conviction score
    is below the floor AND the content carries a recommendation /
    decision / verdict / conclusion / call-to-action heading;
  * the helper leaves the verdict untouched when the content has no
    recommendation surface (pure summary memo, market scan);
  * the helper leaves the verdict untouched when the conviction
    score is at or above the floor.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from cyrenza.observability import metrics
from cyrenza.tools.artifact_synthesis.engine import (
    _CONVICTION_FLOOR_FOR_RECOMMENDATIONS,
    _maybe_promote_on_low_conviction,
)
from cyrenza.tools.artifact_synthesis.reviewer import (
    ReviewerVerdict,
    ReviewIssue,
)


@dataclass
class _StubVerdict:
    """Minimal duck-typed verdict the helper reads through getattr.

    Mirrors the ``ReviewerVerdict`` shape closely enough that the
    helper's getattr calls succeed; we don't need the full reviewer
    plumbing for this unit test.
    """
    conviction_score: int | None = None
    conviction_rationale: str = ""
    issues: list[ReviewIssue] = field(default_factory=list)
    passed: bool = True
    parse_failed: bool = False
    raw_text: str = ""
    reviewer_model: str = "reviewer-opus"
    specificity_score: int | None = None
    specificity_rationale: str = ""


# Headings that should trigger the conviction surface — these match
# the ``_RECOMMENDATION_HEADING_MARKERS`` tuple inside engine.py.
_RECOMMENDATION_HEADINGS = (
    "## Recommendation\n\nWe should proceed.\n",
    "## Decision\n\nApprove.\n",
    "## Verdict\n\nUnfavourable.\n",
    "## Conclusion\n\nThe analysis supports approval.\n",
    "## Call to action\n\nClose the round by EoQ.\n",
    "## Proposed action\n\nRecommend a 4% cap.\n",
)


def test_promotes_when_conviction_below_floor_and_recommendation_present():
    """A verdict with conviction below the floor + content carrying a
    recommendation heading must be patched to ``passed=False`` with a
    major ``conviction_below_floor`` issue."""
    for heading_block in _RECOMMENDATION_HEADINGS:
        verdict = _StubVerdict(
            conviction_score=_CONVICTION_FLOOR_FOR_RECOMMENDATIONS - 1,
            conviction_rationale="hedge-heavy, no anchor",
        )
        patched = _maybe_promote_on_low_conviction(
            heading_block, verdict,
        )
        assert patched is not None, (
            f"Expected promotion on heading: {heading_block!r}"
        )
        assert isinstance(patched, ReviewerVerdict)
        assert patched.passed is False
        codes = [i.code for i in patched.issues]
        assert "conviction_below_floor" in codes
        # The promoted issue must be MAJOR — that's the severity the
        # retry path looks for.
        for issue in patched.issues:
            if issue.code == "conviction_below_floor":
                assert issue.severity == "major"
                assert issue.suggested_fix.startswith("Rewrite the recommendation")


def test_does_not_promote_when_no_recommendation_heading():
    """A low conviction score on content without a
    recommendation / decision surface must NOT trigger promotion —
    pure descriptive memos and market scans are exempt."""
    content_no_recommendation = (
        "## Market Overview\n\nThe sector is fragmented.\n\n"
        "## Findings\n\nRevenue grew 3% YoY.\n"
    )
    verdict = _StubVerdict(
        conviction_score=_CONVICTION_FLOOR_FOR_RECOMMENDATIONS - 2,
        conviction_rationale="hedge-heavy",
    )
    assert _maybe_promote_on_low_conviction(
        content_no_recommendation, verdict,
    ) is None


def test_does_not_promote_when_conviction_at_floor():
    """Conviction exactly at the floor must NOT trigger promotion —
    only strictly below the floor flips the verdict."""
    content_with_recommendation = (
        "## Recommendation\n\nWe recommend Option A.\n"
    )
    verdict = _StubVerdict(
        conviction_score=_CONVICTION_FLOOR_FOR_RECOMMENDATIONS,
    )
    assert _maybe_promote_on_low_conviction(
        content_with_recommendation, verdict,
    ) is None


def test_does_not_promote_when_conviction_above_floor():
    """A high-conviction verdict ships unchanged regardless of
    section structure."""
    content_with_recommendation = (
        "## Recommendation\n\nApprove the LBO at the proposed cap.\n"
    )
    verdict = _StubVerdict(
        conviction_score=_CONVICTION_FLOOR_FOR_RECOMMENDATIONS + 3,
    )
    assert _maybe_promote_on_low_conviction(
        content_with_recommendation, verdict,
    ) is None


def test_does_not_promote_when_no_conviction_score_present():
    """A verdict without a ``conviction_score`` must NOT trigger
    promotion — the score is the trigger; absence means the dimension
    didn't apply."""
    content_with_recommendation = (
        "## Decision\n\nApprove.\n"
    )
    verdict = _StubVerdict(conviction_score=None)
    assert _maybe_promote_on_low_conviction(
        content_with_recommendation, verdict,
    ) is None


def test_patched_verdict_preserves_original_issues():
    """When the promotion fires, the patched verdict must KEEP any
    pre-existing issues and append the conviction issue rather than
    replacing the list."""
    pre_existing = ReviewIssue(
        severity="major",
        location="Executive Summary",
        description="Buried lede",
        suggested_fix="Lead with the call.",
        code="lede_buried",
    )
    verdict = _StubVerdict(
        conviction_score=_CONVICTION_FLOOR_FOR_RECOMMENDATIONS - 1,
        conviction_rationale="hedge-heavy",
        issues=[pre_existing],
    )
    patched = _maybe_promote_on_low_conviction(
        "## Recommendation\n\nMaybe approve.\n", verdict,
    )
    assert patched is not None
    codes = [i.code for i in patched.issues]
    assert "lede_buried" in codes
    assert "conviction_below_floor" in codes


def test_live_path_promotion_message_includes_score():
    """The promoted issue description carries the actual score so the
    retry's REVIEWER_FEEDBACK addendum can tell the model exactly how
    far below the floor it landed."""
    verdict = _StubVerdict(
        conviction_score=2,
        conviction_rationale="Three hedges in three sentences.",
    )
    patched = _maybe_promote_on_low_conviction(
        "## Verdict\n\nWe should perhaps continue.\n", verdict,
    )
    assert patched is not None
    iss = next(
        i for i in patched.issues if i.code == "conviction_below_floor"
    )
    assert "2/10" in iss.description
    assert "Three hedges" in iss.description


def test_low_conviction_promotion_records_metric(monkeypatch):
    seen: list[int] = []
    monkeypatch.setattr(
        metrics,
        "record_artifact_conviction_penalty",
        lambda *, score: seen.append(score),
    )
    verdict = _StubVerdict(conviction_score=2)
    assert _maybe_promote_on_low_conviction(
        "## Decision\n\nApprove only if repriced.", verdict,
    ) is not None
    assert seen == [2]
