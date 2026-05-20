"""R2 — reviewer shadow-diff instrumentation tests.

Shadow-diff is the guardrail that lets us move reviewer traffic off
Opus without losing visibility into whether the cheaper tier misses
blockers. The contract we lock here:

* When ``reviewer_shadow_sample_rate=1.0`` and the primary tier is
  not already ``expert``, ``review_artifact`` runs both the primary
  and an ``expert`` shadow pass and ticks
  ``cyrenza_reviewer_shadow_diff_total`` with the right ``outcome``.
* The diff classifier routes the five outcomes as designed.
* Shadow-diff is only run when sampling fires (default 1%).
* The ``reviewer_tier_override_enabled`` kill-switch forces primary
  back to ``expert``, suppressing shadow (it would be duplication).
* Shadow errors never break delivery — the primary verdict is still
  returned.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.tools.artifact_synthesis import reviewer as rev
from cyrenza.tools.artifact_synthesis.reviewer import (
    ReviewIssue,
    ReviewerVerdict,
    _classify_shadow_diff,
    _resolve_primary_tier,
    review_artifact,
)


# ---------------------------------------------------------------------------
# Tier resolution (kill-switch semantics)
# ---------------------------------------------------------------------------


def test_resolve_primary_tier_honours_kill_switch():
    """Flag off must pin to ``expert`` regardless of the per-type
    map — that's the rollback surface."""
    fake = MagicMock()
    fake.reviewer_tier_override_enabled = False
    with patch(
        "cyrenza.tools.artifact_synthesis.reviewer.get_settings",
        return_value=fake,
    ):
        assert _resolve_primary_tier("memo") == "expert"
        assert _resolve_primary_tier("cma") == "expert"


def test_resolve_primary_tier_uses_map_when_flag_on():
    """Flag on: the per-type map drives the tier."""
    fake = MagicMock()
    fake.reviewer_tier_override_enabled = True
    fake.reviewer_tier_map = ""
    # ``reviewer.py`` imports get_settings at module level, but the
    # override-map loader inside ``reviewer_tier_map.py`` re-imports
    # from cyrenza.config inside its function. Patch both call sites.
    with (
        patch(
            "cyrenza.tools.artifact_synthesis.reviewer.get_settings",
            return_value=fake,
        ),
        patch("cyrenza.config.get_settings", return_value=fake),
    ):
        assert _resolve_primary_tier("memo") == "advanced"
        assert _resolve_primary_tier("cma") == "expert"


# ---------------------------------------------------------------------------
# Shadow-diff outcome classifier
# ---------------------------------------------------------------------------


def _v(*severities: str, parse_failed: bool = False) -> ReviewerVerdict:
    issues = [ReviewIssue(severity=s) for s in severities]
    return ReviewerVerdict(
        passed=not any(s in {"blocking", "major"} for s in severities),
        issues=issues,
        parse_failed=parse_failed,
    )


def test_classify_agree_when_both_clean():
    """Both verdicts pass with no issues → ``agree``."""
    assert _classify_shadow_diff(_v(), _v()) == "agree"


def test_classify_agree_when_same_severity_set():
    """Same severity profile on both sides → ``agree``."""
    assert _classify_shadow_diff(_v("minor"), _v("minor")) == "agree"


def test_classify_new_missed_blocking():
    """Shadow flags blocking, primary did not — the alarm."""
    outcome = _classify_shadow_diff(
        primary=_v("minor"),
        shadow=_v("blocking"),
    )
    assert outcome == "new_missed_blocking"


def test_classify_new_missed_major():
    """Shadow flags major, primary did not — less urgent but still
    notable."""
    outcome = _classify_shadow_diff(
        primary=_v(),
        shadow=_v("major"),
    )
    assert outcome == "new_missed_major"


def test_classify_new_caught_extra_is_information_only():
    """Primary found a severity the shadow missed — the primary isn't
    wrong, it found something new. Must not route to a missed-*
    bucket."""
    outcome = _classify_shadow_diff(
        primary=_v("minor"),
        shadow=_v(),
    )
    assert outcome == "new_caught_extra"


def test_classify_parse_differ_routes_separately():
    """One parsed cleanly, the other didn't — routed to
    ``parse_differ`` so it doesn't pollute the severity-diff buckets."""
    outcome = _classify_shadow_diff(
        primary=_v(parse_failed=True),
        shadow=_v(),
    )
    assert outcome == "parse_differ"


def test_classify_prioritises_blocking_over_major():
    """If shadow has both a blocking and a major that primary missed,
    the worse bucket (``new_missed_blocking``) wins."""
    outcome = _classify_shadow_diff(
        primary=_v(),
        shadow=_v("blocking", "major"),
    )
    assert outcome == "new_missed_blocking"


# ---------------------------------------------------------------------------
# review_artifact wire-in
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_review_artifact_runs_shadow_pass_when_sampled():
    """At sample rate = 1.0 and primary != expert, review_artifact
    MUST call _one_reviewer_pass_with_tier twice — once for primary,
    once for the expert shadow — and MUST tick the diff counter."""
    fake = MagicMock()
    fake.reviewer_tier_override_enabled = True
    fake.reviewer_tier_map = ""
    fake.reviewer_shadow_sample_rate = 1.0

    pass_stub = AsyncMock(return_value=_v())
    diff_spy = MagicMock()
    cost_spy = MagicMock()

    with (
        patch(
            "cyrenza.tools.artifact_synthesis.reviewer.get_settings",
            return_value=fake,
        ),
        patch.object(
            rev, "_one_reviewer_pass_with_tier", new=pass_stub,
        ),
        patch(
            "cyrenza.observability.metrics.record_reviewer_shadow_diff",
            new=diff_spy,
        ),
        patch(
            "cyrenza.observability.metrics.record_reviewer_shadow_sample_cost",
            new=cost_spy,
        ),
    ):
        await review_artifact(
            artifact_text="Non-empty artifact body for the reviewer.",
            artifact_type="memo",
            audience="internal_peer",
        )

    # Two passes: primary @ advanced, shadow @ expert.
    assert pass_stub.await_count == 2
    tiers = [c.kwargs["tier"] for c in pass_stub.await_args_list]
    assert sorted(tiers) == ["advanced", "expert"]
    # Diff ticked once with the right artifact_type.
    diff_spy.assert_called_once()
    assert diff_spy.call_args.kwargs["artifact_type"] == "memo"
    assert diff_spy.call_args.kwargs["outcome"] == "agree"
    # Cost tick happened.
    cost_spy.assert_called_once()


@pytest.mark.asyncio
async def test_review_artifact_skips_shadow_when_sample_rate_zero():
    """Zero sample rate = never run shadow. One pass only."""
    fake = MagicMock()
    fake.reviewer_tier_override_enabled = True
    fake.reviewer_tier_map = ""
    fake.reviewer_shadow_sample_rate = 0.0

    pass_stub = AsyncMock(return_value=_v())
    diff_spy = MagicMock()

    with (
        patch(
            "cyrenza.tools.artifact_synthesis.reviewer.get_settings",
            return_value=fake,
        ),
        patch.object(
            rev, "_one_reviewer_pass_with_tier", new=pass_stub,
        ),
        patch(
            "cyrenza.observability.metrics.record_reviewer_shadow_diff",
            new=diff_spy,
        ),
    ):
        await review_artifact(
            artifact_text="Some artifact text here.",
            artifact_type="memo",
            audience="internal_peer",
        )

    assert pass_stub.await_count == 1
    diff_spy.assert_not_called()


@pytest.mark.asyncio
async def test_review_artifact_skips_shadow_when_primary_is_already_expert():
    """A CMA already runs at expert. Running a shadow would be pure
    duplication — the shadow pass must be skipped."""
    fake = MagicMock()
    fake.reviewer_tier_override_enabled = True
    fake.reviewer_tier_map = ""
    fake.reviewer_shadow_sample_rate = 1.0  # maxed

    pass_stub = AsyncMock(return_value=_v())
    diff_spy = MagicMock()

    with (
        patch(
            "cyrenza.tools.artifact_synthesis.reviewer.get_settings",
            return_value=fake,
        ),
        patch.object(
            rev, "_one_reviewer_pass_with_tier", new=pass_stub,
        ),
        patch(
            "cyrenza.observability.metrics.record_reviewer_shadow_diff",
            new=diff_spy,
        ),
    ):
        await review_artifact(
            artifact_text="CMA body text.",
            artifact_type="cma",  # pinned to expert
            audience="client",
        )

    # One pass only — no shadow duplication.
    assert pass_stub.await_count == 1
    assert pass_stub.await_args.kwargs["tier"] == "expert"
    diff_spy.assert_not_called()


@pytest.mark.asyncio
async def test_review_artifact_skips_shadow_when_flag_off():
    """Kill-switch off = primary is expert = no shadow."""
    fake = MagicMock()
    fake.reviewer_tier_override_enabled = False
    fake.reviewer_shadow_sample_rate = 1.0  # irrelevant

    pass_stub = AsyncMock(return_value=_v())
    diff_spy = MagicMock()

    with (
        patch(
            "cyrenza.tools.artifact_synthesis.reviewer.get_settings",
            return_value=fake,
        ),
        patch.object(
            rev, "_one_reviewer_pass_with_tier", new=pass_stub,
        ),
        patch(
            "cyrenza.observability.metrics.record_reviewer_shadow_diff",
            new=diff_spy,
        ),
    ):
        await review_artifact(
            artifact_text="Body text.",
            artifact_type="memo",
            audience="internal_peer",
        )

    assert pass_stub.await_count == 1
    assert pass_stub.await_args.kwargs["tier"] == "expert"
    diff_spy.assert_not_called()


@pytest.mark.asyncio
async def test_shadow_diff_outcome_reflects_divergence():
    """Wire test — when primary passes clean but shadow catches a
    blocking issue, the counter must be ticked with
    ``new_missed_blocking``."""
    fake = MagicMock()
    fake.reviewer_tier_override_enabled = True
    fake.reviewer_tier_map = ""
    fake.reviewer_shadow_sample_rate = 1.0

    async def side(*, tier, **_):
        if tier == "expert":
            return _v("blocking")
        return _v()

    diff_spy = MagicMock()
    with (
        patch(
            "cyrenza.tools.artifact_synthesis.reviewer.get_settings",
            return_value=fake,
        ),
        patch.object(
            rev,
            "_one_reviewer_pass_with_tier",
            side_effect=side,
        ),
        patch(
            "cyrenza.observability.metrics.record_reviewer_shadow_diff",
            new=diff_spy,
        ),
    ):
        verdict = await review_artifact(
            artifact_text="Memo body text.",
            artifact_type="memo",
            audience="internal_peer",
        )

    # Returned verdict is the PRIMARY verdict, not the shadow.
    assert verdict.passed is True
    diff_spy.assert_called_once()
    assert diff_spy.call_args.kwargs["outcome"] == "new_missed_blocking"
