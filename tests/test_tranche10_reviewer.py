"""Tranche 10 10A — reviewer agent + integration tests.

Covers:

* reviewer.yaml loads as a system agent and is excluded from routing
* Reviewer module short-circuits when feature disabled
* Output parsing — fenced JSON, missing fields, unknown severity
* Verdict computation: passed=False whenever blocking/major present
* build_retry_addendum filters minor issues
* End-to-end happy path with mocked LLM
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.tools.artifact_synthesis.reviewer import (
    RETRY_TRIGGER_SEVERITY,
    REVIEWER_AGENT_ID,
    SEVERITY_ORDER,
    ReviewerVerdict,
    ReviewIssue,
    _parse_reviewer_output,
    build_retry_addendum,
    review_artifact,
)

# ---------------------------------------------------------------
# Vocab + agent loading
# ---------------------------------------------------------------


def test_severity_order_is_low_to_high():
    assert SEVERITY_ORDER == ("minor", "major", "blocking")


def test_retry_trigger_severity_is_major():
    assert RETRY_TRIGGER_SEVERITY == "major"


def test_reviewer_agent_id_constant():
    assert REVIEWER_AGENT_ID == "system-reviewer"


def test_reviewer_yaml_loads_into_registry():
    from cyrenza.agents.registry import AgentRegistry
    r = AgentRegistry("cyrenza/agents/definitions")
    r.load()
    agent = r.get("system-reviewer")
    assert agent is not None
    assert agent.industry == "_system"
    assert agent.archetype == "reviewer"


def test_reviewer_excluded_from_tenant_routing_pool():
    from cyrenza.agents.registry import AgentRegistry
    r = AgentRegistry("cyrenza/agents/definitions")
    r.load()
    pool = r.get_for_tenant(enabled_industries=[])
    assert all(a.agent_id != "system-reviewer" for a in pool)
    # Direct lookup still works.
    assert r.get("system-reviewer") is not None


# ---------------------------------------------------------------
# Empty-text short-circuit (reviewer is always on — no flag)
# ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_reviewer_empty_text_short_circuits():
    """Empty / whitespace-only artifact text skips the LLM call and
    returns a passing verdict — the reviewer has nothing to review."""
    verdict = await review_artifact(
        artifact_text="   ", artifact_type="report", audience="board",
    )
    assert verdict.passed is True


# ---------------------------------------------------------------
# Output parsing
# ---------------------------------------------------------------


def test_parse_passing_verdict():
    raw = '```json\n{"passed": true, "issues": []}\n```'
    v = _parse_reviewer_output(raw, reviewer_model="opus")
    assert v.passed is True
    assert v.issues == []
    assert not v.parse_failed


def test_parse_blocking_issue_overrides_claimed_pass():
    """If the JSON says passed=true but lists a blocking issue,
    we authoritatively set passed=False."""
    raw = (
        "```json\n"
        '{"passed": true, "issues": ['
        '{"severity": "blocking", "location": "Section 2",'
        ' "description": "Math error", "suggested_fix": "Recompute."}'
        ']}\n```'
    )
    v = _parse_reviewer_output(raw, reviewer_model="opus")
    assert v.passed is False
    assert len(v.issues) == 1
    assert v.issues[0].severity == "blocking"


def test_parse_major_issue_blocks_passage():
    # A SPECIFIC, anchored major still blocks (location + a number).
    raw = (
        "```json\n"
        '{"passed": true, "issues": ['
        '{"severity": "major", "location": "Section 3 — Valuation",'
        ' "description": "States EBITDA margin of 23% but the source'
        ' file shows 21.3%."}'
        ']}\n```'
    )
    v = _parse_reviewer_output(raw, reviewer_model="opus")
    assert v.passed is False
    assert v.has_blocking_or_major


def test_generic_locationless_major_downgraded_to_minor():
    """2026-05-19 — a major with no location and a pure hedge
    description is non-actionable; it must be downgraded to minor so it
    neither blocks delivery nor triggers a synthesis retry."""
    raw = (
        "```json\n"
        '{"passed": true, "issues": ['
        '{"severity": "major", "description": "Needs more clarity."}'
        ']}\n```'
    )
    v = _parse_reviewer_output(raw, reviewer_model="opus")
    assert v.passed is True
    assert v.has_blocking_or_major is False
    assert v.issues[0].severity == "minor"


def test_generic_blocking_with_bare_label_location_downgraded():
    raw = (
        "```json\n"
        '{"passed": false, "issues": ['
        '{"severity": "blocking", "location": "General",'
        ' "description": "The document is unclear and lacks detail."}'
        ']}\n```'
    )
    v = _parse_reviewer_output(raw, reviewer_model="opus")
    assert v.issues[0].severity == "minor"
    assert v.has_blocking_or_major is False


def test_anchored_major_with_hedge_wording_not_downgraded():
    """Hedge phrasing does NOT matter when the issue is anchored — a
    quote / number / structural ref keeps it actionable and blocking."""
    raw = (
        "```json\n"
        '{"passed": true, "issues": ['
        '{"severity": "major", "location": "Assumptions table",'
        ' "description": "Terminal growth unclear: states 4.0% but'
        ' sources cite 2.5% nominal GDP."}'
        ']}\n```'
    )
    v = _parse_reviewer_output(raw, reviewer_model="opus")
    assert v.issues[0].severity == "major"
    assert v.has_blocking_or_major is True


def test_minor_generic_issue_left_untouched():
    """The guard only acts on blocking/major — minor stays minor."""
    raw = (
        "```json\n"
        '{"passed": true, "issues": ['
        '{"severity": "minor", "description": "could be clearer"}'
        ']}\n```'
    )
    v = _parse_reviewer_output(raw, reviewer_model="opus")
    assert v.issues[0].severity == "minor"
    assert v.passed is True


def test_parse_minor_only_keeps_passed_true():
    raw = (
        "```json\n"
        '{"passed": true, "issues": ['
        '{"severity": "minor", "description": "typo"}'
        ']}\n```'
    )
    v = _parse_reviewer_output(raw, reviewer_model="opus")
    assert v.passed is True
    assert v.has_blocking_or_major is False


def test_parse_unknown_severity_defaults_to_minor():
    raw = (
        "```json\n"
        '{"passed": true, "issues": ['
        '{"severity": "FATAL", "description": "x"}'
        ']}\n```'
    )
    v = _parse_reviewer_output(raw, reviewer_model="opus")
    assert v.issues[0].severity == "minor"


def test_parse_caps_issues_at_10():
    issues = ", ".join(
        '{"severity":"minor","description":"i"}' for _ in range(20)
    )
    raw = f'```json\n{{"passed": true, "issues": [{issues}]}}\n```'
    v = _parse_reviewer_output(raw, reviewer_model="opus")
    assert len(v.issues) == 10


def test_parse_garbage_returns_parse_failed():
    v = _parse_reviewer_output("sorry I cannot judge", reviewer_model="opus")
    assert v.parse_failed is True
    # Fail-open: parse failure doesn't block.
    assert v.passed is True


def test_parse_empty_string_returns_parse_failed():
    v = _parse_reviewer_output("", reviewer_model="opus")
    assert v.parse_failed is True


def test_parse_tolerates_trailing_comma():
    raw = (
        "```json\n"
        '{"passed": true, "issues": [],}\n```'
    )
    v = _parse_reviewer_output(raw, reviewer_model="opus")
    assert v.passed is True
    assert not v.parse_failed


# ---------------------------------------------------------------
# build_retry_addendum
# ---------------------------------------------------------------


def test_retry_addendum_filters_minor_issues():
    verdict = ReviewerVerdict(
        passed=False,
        issues=[
            ReviewIssue(
                severity="major", location="S1",
                description="Missing citation",
                suggested_fix="Add [source: ...]",
            ),
            ReviewIssue(severity="minor", description="typo"),
        ],
    )
    addendum = build_retry_addendum(verdict)
    assert "Missing citation" in addendum
    assert "typo" not in addendum
    assert "MAJOR" in addendum


def test_retry_addendum_empty_when_no_actionable():
    verdict = ReviewerVerdict(
        passed=True,
        issues=[ReviewIssue(severity="minor", description="typo")],
    )
    assert build_retry_addendum(verdict) == ""


def test_filtered_for_retry_only_keeps_blocking_and_major():
    verdict = ReviewerVerdict(
        passed=False,
        issues=[
            ReviewIssue(severity="blocking", description="x"),
            ReviewIssue(severity="major", description="y"),
            ReviewIssue(severity="minor", description="z"),
        ],
    )
    actionable = verdict.filtered_for_retry()
    assert len(actionable) == 2
    assert all(i.severity in {"blocking", "major"} for i in actionable)


# ---------------------------------------------------------------
# End-to-end with mocked LLM
# ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_review_artifact_full_path():
    fake_reply = (
        "```json\n"
        '{"passed": false, "issues": ['
        '{"severity": "major", "location": "Section 4",'
        ' "description": "Margin formula incorrect",'
        ' "suggested_fix": "Use EBITDA / revenue, not gross / revenue."}'
        ']}\n```'
    )
    with patch(
        "cyrenza.tools.artifact_synthesis.reviewer._call_reviewer",
        new=AsyncMock(return_value=(fake_reply, "claude-opus-4-6")),
    ):
        verdict = await review_artifact(
            artifact_text="Margin = gross / revenue = 38%.",
            artifact_type="valuation_memo",
            audience="board",
            sources_summary="EBITDA: $5.6M, Revenue: $14.8M.",
        )
    assert not verdict.passed
    assert len(verdict.issues) == 1
    assert verdict.issues[0].severity == "major"
    assert verdict.has_blocking_or_major


@pytest.mark.asyncio
async def test_review_artifact_fails_open_on_llm_outage():
    with patch(
        "cyrenza.tools.artifact_synthesis.reviewer._call_reviewer",
        new=AsyncMock(side_effect=RuntimeError("LLM down")),
    ):
        verdict = await review_artifact(
            artifact_text="content", artifact_type="report",
            audience="internal_peer",
        )
    # Fail-open — outage doesn't block delivery.
    assert verdict.passed is True
    assert verdict.parse_failed is True
