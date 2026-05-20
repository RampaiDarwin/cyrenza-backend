"""Tests for the chat-path reviewer (Gate 9).

The reviewer is fail-open: any judge error → ``not_reviewed`` verdict
that lets the response ship. The tests below pin every branch of
that fail-open contract + the verdict parsing + the remediation
message shape.

We don't make real LLM calls here. The ``stream_fn`` parameter is
injected with controlled responses to exercise each code path.
"""
from __future__ import annotations

import pytest

from cyrenza.pipeline._chat_reviewer import (
    ChatReviewIssue,
    ChatReviewVerdict,
    ISSUE_CLASSES,
    MAX_CHAT_REVIEWER_RETRIES,
    SEVERITY_MAJOR,
    SEVERITY_MINOR,
    _build_judge_user_prompt,
    _extract_json_payload,
    _parse_verdict,
    build_chat_remediation_messages,
    review_chat_response,
    should_skip_review,
)


# ---------------------------------------------------------------------------
# should_skip_review — pre-flight gate
# ---------------------------------------------------------------------------


def test_skip_review_empty_text():
    skip, reason = should_skip_review(
        assistant_text="",
        artifact_was_produced=False,
        is_fast_path=False,
    )
    assert skip
    assert reason == "text_too_short"


def test_skip_review_tiny_text():
    """Below the min-chars floor, there isn't enough content for the
    failure classes we're checking to plausibly fit."""
    skip, reason = should_skip_review(
        assistant_text="OK.",
        artifact_was_produced=False,
        is_fast_path=False,
    )
    assert skip


def test_skip_review_fast_path():
    """Fast-path single-turn responses don't have tool access, so
    they can't violate the tool-result-omission class. Skip."""
    skip, reason = should_skip_review(
        assistant_text="X" * 500,
        artifact_was_produced=False,
        is_fast_path=True,
    )
    assert skip
    assert reason == "fast_path"


def test_skip_review_artifact_path():
    """The artifact reviewer already inspected the work product on
    this turn. The chat reviewer would duplicate signal."""
    skip, reason = should_skip_review(
        assistant_text="X" * 500,
        artifact_was_produced=True,
        is_fast_path=False,
    )
    assert skip
    assert reason == "artifact_path_already_reviewed"


def test_do_not_skip_review_normal_chat_turn():
    skip, reason = should_skip_review(
        assistant_text="X" * 500,
        artifact_was_produced=False,
        is_fast_path=False,
    )
    assert not skip
    assert reason == ""


# ---------------------------------------------------------------------------
# JSON extraction
# ---------------------------------------------------------------------------


def test_extract_json_raw():
    payload = _extract_json_payload('{"passed": true, "issues": []}')
    assert payload == {"passed": True, "issues": []}


def test_extract_json_fenced():
    raw = (
        "Here is my verdict:\n"
        "```json\n"
        '{"passed": false, "issues": [{"issue_class": "unverified_factual_claim", "severity": "major", "excerpt": "X", "rationale": "Y"}]}\n'
        "```\n"
        "Hope this helps."
    )
    payload = _extract_json_payload(raw)
    assert payload is not None
    assert payload["passed"] is False
    assert len(payload["issues"]) == 1


def test_extract_json_with_trailing_commentary():
    raw = (
        '{"passed": true, "issues": []}\n'
        "(The response is clean.)"
    )
    payload = _extract_json_payload(raw)
    assert payload == {"passed": True, "issues": []}


def test_extract_json_returns_none_on_garbage():
    assert _extract_json_payload("not json at all") is None
    assert _extract_json_payload("") is None


def test_extract_json_returns_none_on_array():
    """A top-level array isn't a verdict object."""
    assert _extract_json_payload("[1, 2, 3]") is None


# ---------------------------------------------------------------------------
# Verdict parsing
# ---------------------------------------------------------------------------


def test_parse_verdict_passed_empty():
    v = _parse_verdict({"passed": True, "issues": []}, judge_model="haiku")
    assert v.passed
    assert v.review_status == "passed"
    assert v.issues == []
    assert v.judge_model == "haiku"


def test_parse_verdict_one_major_issue():
    v = _parse_verdict({
        "passed": False,
        "issues": [{
            "issue_class": "tool_result_omission",
            "severity": "major",
            "excerpt": "the vault contained 3 items",
            "rationale": "no vault_search was called this turn",
        }],
    }, judge_model="haiku")
    assert not v.passed
    assert v.review_status == "failed"
    assert v.has_major_issues
    assert len(v.issues) == 1
    assert v.issues[0].issue_class == "tool_result_omission"


def test_parse_verdict_drops_unknown_issue_class():
    """Forward-compat: a future judge might return an issue class
    we don't recognize. Drop it rather than failing."""
    v = _parse_verdict({
        "passed": False,
        "issues": [
            {"issue_class": "something_new", "severity": "major", "excerpt": "x", "rationale": "y"},
            {"issue_class": "unverified_factual_claim", "severity": "minor", "excerpt": "a", "rationale": "b"},
        ],
    }, judge_model="haiku")
    assert len(v.issues) == 1
    assert v.issues[0].issue_class == "unverified_factual_claim"


def test_parse_verdict_defaults_invalid_severity_to_minor():
    v = _parse_verdict({
        "passed": False,
        "issues": [{
            "issue_class": "unverified_factual_claim",
            "severity": "catastrophic",  # not in the enum
            "excerpt": "x", "rationale": "y",
        }],
    }, judge_model="haiku")
    assert v.issues[0].severity == SEVERITY_MINOR


def test_parse_verdict_self_contradiction_resolves_to_failed():
    """If passed=True but issues are non-empty, the structured signal
    wins — treat as failed."""
    v = _parse_verdict({
        "passed": True,
        "issues": [{
            "issue_class": "prose_tool_announcement",
            "severity": "minor",
            "excerpt": "x", "rationale": "y",
        }],
    }, judge_model="haiku")
    assert not v.passed
    assert v.review_status == "failed"


# ---------------------------------------------------------------------------
# review_chat_response — fail-open contract
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_review_with_no_stream_fn_returns_not_reviewed():
    """When the caller doesn't inject a judge (most test paths and
    the dev-mode default), the reviewer fail-opens immediately."""
    v = await review_chat_response(
        assistant_text="x" * 500,
        tools_called=["vault_search"],
        agent_id="test-agent",
        stream_fn=None,
    )
    assert v.passed
    assert v.review_status == "not_reviewed"


@pytest.mark.asyncio
async def test_review_judge_exception_returns_not_reviewed():
    """The judge raised — fail-open, log, ship."""
    async def boom(**kwargs):
        raise RuntimeError("provider down")

    v = await review_chat_response(
        assistant_text="x" * 500,
        tools_called=[],
        agent_id="test-agent",
        stream_fn=boom,
    )
    assert v.passed
    assert v.review_status == "not_reviewed"


@pytest.mark.asyncio
async def test_review_judge_returns_garbage_returns_not_reviewed():
    """The judge returned unparseable text — fail-open."""
    async def garbage(**kwargs):
        return "I am not a JSON response, I'm a model that didn't follow the spec."

    v = await review_chat_response(
        assistant_text="x" * 500,
        tools_called=[],
        agent_id="test-agent",
        stream_fn=garbage,
    )
    assert v.passed
    assert v.review_status == "not_reviewed"


@pytest.mark.asyncio
async def test_review_judge_clean_verdict_returns_passed():
    async def clean(**kwargs):
        return '{"passed": true, "issues": []}'

    v = await review_chat_response(
        assistant_text="x" * 500,
        tools_called=["vault_search"],
        agent_id="test-agent",
        stream_fn=clean,
    )
    assert v.passed
    assert v.review_status == "passed"


@pytest.mark.asyncio
async def test_review_judge_flagged_returns_failed():
    async def flagged(**kwargs):
        return (
            '{"passed": false, "issues": [{'
            '"issue_class": "tool_result_omission", '
            '"severity": "major", '
            '"excerpt": "the vault contained three items", '
            '"rationale": "no vault_search was called"}]}'
        )

    v = await review_chat_response(
        assistant_text="The vault contained three items relevant to this matter.",
        tools_called=[],  # no tools called, but claim made
        agent_id="test-agent",
        stream_fn=flagged,
    )
    assert not v.passed
    assert v.has_major_issues
    assert v.issues[0].issue_class == "tool_result_omission"


# ---------------------------------------------------------------------------
# Judge user-prompt assembly
# ---------------------------------------------------------------------------


def test_judge_user_prompt_includes_tools_called():
    prompt = _build_judge_user_prompt(
        assistant_text="The analysis shows X.",
        tools_called=["vault_search", "web_search"],
        agent_id="finance-credit",
    )
    assert "vault_search" in prompt
    assert "web_search" in prompt
    assert "finance-credit" in prompt


def test_judge_user_prompt_renders_no_tools():
    prompt = _build_judge_user_prompt(
        assistant_text="The analysis shows X.",
        tools_called=[],
        agent_id="finance-credit",
    )
    assert "(none)" in prompt


def test_judge_user_prompt_dedups_tools():
    """Same tool called N times should appear once in the list."""
    prompt = _build_judge_user_prompt(
        assistant_text="x",
        tools_called=["vault_search", "vault_search", "vault_search"],
        agent_id="x",
    )
    assert prompt.count("vault_search") == 1


# ---------------------------------------------------------------------------
# Remediation messages
# ---------------------------------------------------------------------------


def test_remediation_messages_have_assistant_then_user_shape():
    verdict = ChatReviewVerdict(
        passed=False,
        issues=[ChatReviewIssue(
            issue_class="tool_result_omission",
            severity="major",
            excerpt="x", rationale="y",
        )],
        review_status="failed",
        judge_model="haiku",
    )
    msgs = build_chat_remediation_messages(
        round_thinking="",
        round_thinking_signature=None,
        assistant_text="The vault contained three items.",
        verdict=verdict,
    )
    assert len(msgs) == 2
    assert msgs[0]["role"] == "assistant"
    assert msgs[1]["role"] == "user"


def test_remediation_user_message_names_each_major_issue():
    """The user-turn nudge has to NAME the specific violations so
    the model has something concrete to fix."""
    verdict = ChatReviewVerdict(
        passed=False,
        issues=[
            ChatReviewIssue(
                issue_class="tool_result_omission",
                severity="major",
                excerpt="a", rationale="vault claim with no tool",
            ),
            ChatReviewIssue(
                issue_class="unverified_factual_claim",
                severity="major",
                excerpt="b", rationale="date without citation",
            ),
        ],
        review_status="failed",
        judge_model="haiku",
    )
    msgs = build_chat_remediation_messages(
        round_thinking="",
        round_thinking_signature=None,
        assistant_text="x",
        verdict=verdict,
    )
    user_text = msgs[1]["content"]
    assert "tool_result_omission" in user_text
    assert "unverified_factual_claim" in user_text


def test_remediation_skips_minor_issues_in_summary():
    """Minor issues are logged but don't trigger remediation; the
    summary in the user-turn nudge focuses on majors only."""
    verdict = ChatReviewVerdict(
        passed=False,
        issues=[ChatReviewIssue(
            issue_class="prose_tool_announcement",
            severity="minor",
            excerpt="x", rationale="stray narration line",
        )],
        review_status="failed",
        judge_model="haiku",
    )
    msgs = build_chat_remediation_messages(
        round_thinking="",
        round_thinking_signature=None,
        assistant_text="x",
        verdict=verdict,
    )
    user_text = msgs[1]["content"]
    # Minor-only verdict produces an empty major-issues block.
    assert "prose_tool_announcement" not in user_text


def test_retry_budget_is_one():
    assert MAX_CHAT_REVIEWER_RETRIES == 1


# ---------------------------------------------------------------------------
# Issue class constants
# ---------------------------------------------------------------------------


def test_issue_classes_are_complete():
    """Pin the canonical issue-class list so downstream callers
    don't drift."""
    assert ISSUE_CLASSES == (
        "tool_result_omission",
        "categorical_denial_without_verification",
        "unverified_factual_claim",
        "prose_tool_announcement",
    )
