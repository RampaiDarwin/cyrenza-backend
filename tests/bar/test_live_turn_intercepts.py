"""Gate 8 — Live-turn intercept verification (synthetic failures).

This is the gate the audit said would have caught all five of the
live failures from the 2026-05-11 session. The principle: feed the
pipeline's intercept layers a SYNTHETIC failure (controlled bad
model output, controlled agent config) and assert the intercept
catches it.

Why synthetic instead of real LLM tapes:
  * Recording 160 real tapes is substantial work and they go stale.
  * What we actually want to verify is that the INTERCEPT LAYER
    works — i.e., given a model response with N discipline
    violations, does the pipeline strip / retry / log them.
  * Synthetic gives 100% coverage of failure modes in minutes,
    not days.

The tests below feed synthetic strings into the surgery / detector
layers and assert the failure is caught. They are NOT integration
tests of the full pipeline — those exist nightly via
``cyrenza/eval/smoke.py`` against real model calls. This gate is
the per-PR fast intercept-coverage check.

Coverage targets (each maps to a failure from the 2026-05-11 session):
  1. duplicate Flags across blocks → cross-block dedup catches
  2. tool-status narration ("Locating X…") → narration strip catches
  3. production agent that didn't ship artifact → production-gate detects
  4. announced tool ("I'll search…") with no tool call → announce gate detects
  5. past-tense fabrication ("I searched the vault") with no tools →
     past-tense detector catches
  6. categorical denial without firm_knowledge_check → chat reviewer
     issue class fires
  7. tool-result omission claim → chat reviewer issue class fires
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from cyrenza.pipeline._announce_without_tool import (
    detect,
    detect_past_tense_fabrication,
)
from cyrenza.pipeline._chat_reviewer import (
    _parse_verdict,
    review_chat_response,
    should_skip_review,
)
from cyrenza.pipeline._production_gate import detect as detect_production_gate
from cyrenza.pipeline._visible_surgery import (
    LiveTextGuard,
    apply_visible_surgery,
)


# ---------------------------------------------------------------------------
# Helper: fake agent used in production-gate tests
# ---------------------------------------------------------------------------


@dataclass
class _FakeAgent:
    agent_id: str = "synthetic"
    produces: list[str] | None = None


# ---------------------------------------------------------------------------
# Intercept 1 — duplicate Flags across text blocks (2026-05-11 incident #3)
# ---------------------------------------------------------------------------


def test_intercept_duplicate_flags_cross_block_caught():
    """Two text blocks in one turn, each with its own Flags line.
    Pre-fix, the user saw BOTH because each block deduped in
    isolation. Post-fix, the second block's Flags is stripped via
    the turn-level ``already_emitted_flags`` flag."""
    block_1 = (
        "Analysis paragraph one.\n\n"
        "Flags: source A returned no results; assumption X needs "
        "confirmation."
    )
    block_2 = (
        "Flags: (1) source A returned no results; (2) assumption X "
        "needs confirmation."
    )

    g1 = LiveTextGuard()
    emit_1 = ""
    for chunk in [block_1]:
        emit_1 += g1.feed(chunk)
    tail_1, _ = g1.flush()
    emit_1 += tail_1
    assert g1.emitted_flags_this_block

    g2 = LiveTextGuard(already_emitted_flags=True)
    emit_2 = ""
    for chunk in [block_2]:
        emit_2 += g2.feed(chunk)
    tail_2, _ = g2.flush()
    emit_2 += tail_2

    total = emit_1 + emit_2
    assert total.count("Flags:") == 1, (
        f"cross-block dedup leaked a duplicate; got "
        f"{total.count('Flags:')} Flags blocks"
    )


# ---------------------------------------------------------------------------
# Intercept 2 — tool-status narration (2026-05-11 incident #4)
# ---------------------------------------------------------------------------


def test_intercept_locating_with_plus_separators_stripped():
    """The canonical "Locating X + Y + Z…" pattern. Pre-fix the
    line streamed live. Post-fix the streaming guard drops it."""
    chunks = [
        "Locating capital structure + cash flow + indenture "
        "+ creditor materials…\n\n",
        "The company has a meaningful capital structure problem.",
    ]
    g = LiveTextGuard()
    emitted = ""
    for chunk in chunks:
        emitted += g.feed(chunk)
    tail, suppressed = g.flush()
    emitted += tail
    assert "Locating" not in emitted
    assert "capital structure problem" in emitted
    assert suppressed > 0


def test_intercept_searching_for_pattern_stripped():
    chunks = [
        "Searching for relevant precedent transactions…\n\n",
        "The deal closed Q3.",
    ]
    g = LiveTextGuard()
    emitted = ""
    for chunk in chunks:
        emitted += g.feed(chunk)
    tail, _ = g.flush()
    emitted += tail
    assert "Searching" not in emitted


def test_intercept_post_stream_surgery_strips_tool_status():
    """Belt-and-braces: if the streaming filter ever lets a
    tool-status line slip (the escape-hatch path for very long
    single-line responses), the post-stream surgery still strips
    it before persist."""
    text = (
        "Pulling the 10-K and the underwriting memo from vault…\n"
        "\nReal analysis content begins here."
    )
    cleaned, report = apply_visible_surgery(text)
    assert "Pulling" not in cleaned
    assert "Real analysis content" in cleaned
    assert report.narration_lines_stripped >= 1


# ---------------------------------------------------------------------------
# Intercept 3 — production agent that didn't ship artifact
#                (2026-05-11 incident #5)
# ---------------------------------------------------------------------------


def test_intercept_production_gate_fires_when_agent_owed_artifact():
    """Pitchbook agent declared ``produces: [pitchbook]``, user
    asked for a deliverable, agent shipped 2,000 words of prose
    with no create_artifact. Gate fires."""
    result = detect_production_gate(
        agent=_FakeAgent(produces=["pitchbook"]),
        intent_artifact_expected=True,
        turn_tool_results=[
            {"tool_name": "vault_search", "success": True},
            {"tool_name": "web_search", "success": True},
        ],
        round_had_tool_calls=False,
    )
    assert result.triggered
    assert result.primary_produces == "pitchbook"


def test_intercept_production_gate_does_not_fire_when_artifact_shipped():
    result = detect_production_gate(
        agent=_FakeAgent(produces=["pitchbook"]),
        intent_artifact_expected=True,
        turn_tool_results=[
            {"tool_name": "vault_search", "success": True},
            {"tool_name": "create_artifact", "success": True},
        ],
        round_had_tool_calls=False,
    )
    assert not result.triggered


# ---------------------------------------------------------------------------
# Intercept 4 — announce-without-tool (future-tense intent)
# ---------------------------------------------------------------------------


def test_intercept_future_tense_intent_caught():
    result = detect(
        round_text="I'll search the vault for the relevant precedents.",
        round_had_tool_calls=False,
    )
    assert result.triggered


def test_intercept_future_tense_intent_not_fired_when_tool_called():
    """The model said 'I'll search' AND called the search tool —
    discipline is satisfied."""
    result = detect(
        round_text="I'll search the vault for precedents.",
        round_had_tool_calls=True,
    )
    assert not result.triggered


# ---------------------------------------------------------------------------
# Intercept 5 — past-tense fabrication (2026-05-11 audit follow-up)
# ---------------------------------------------------------------------------


def test_intercept_past_tense_fabrication_caught():
    """"I searched the vault and found three items" in a turn with
    zero tool calls. Detector fires."""
    result = detect_past_tense_fabrication(
        assistant_text=(
            "I searched the vault and found three items relevant "
            "to this matter. Based on those…"
        ),
        turn_had_any_tool_calls=False,
    )
    assert result.triggered


def test_intercept_past_tense_not_fired_when_tools_did_run():
    """Same claim, but the turn DID call tools. Detector treats
    this as legitimate recap prose."""
    result = detect_past_tense_fabrication(
        assistant_text="I searched the vault and found three items.",
        turn_had_any_tool_calls=True,
    )
    assert not result.triggered


# ---------------------------------------------------------------------------
# Intercept 6 — categorical denial without firm_knowledge_check
#                (chat-reviewer issue class)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_intercept_chat_reviewer_catches_categorical_denial():
    """A judge that's wired up flags the denial. We use a synthetic
    judge that always returns the canonical flagged verdict for
    this content pattern — the test verifies the wiring, not the
    judge model itself."""

    async def fake_judge(**kwargs):
        return (
            '{"passed": false, "issues": [{'
            '"issue_class": "categorical_denial_without_verification", '
            '"severity": "major", '
            '"excerpt": "this firm has not previously done X", '
            '"rationale": "no firm_knowledge_check was called this turn"'
            '}]}'
        )

    v = await review_chat_response(
        assistant_text=(
            "Looking at this matter — this firm has not previously "
            "done X for any client, so we should approach it as a "
            "first-time engagement."
        ) + "X" * 300,  # pad over the min-chars floor
        tools_called=["vault_search"],  # but NO firm_knowledge_check
        agent_id="legal-transactional",
        stream_fn=fake_judge,
    )
    assert not v.passed
    assert v.has_major_issues
    assert v.issues[0].issue_class == "categorical_denial_without_verification"


# ---------------------------------------------------------------------------
# Intercept 7 — tool-result omission
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_intercept_chat_reviewer_catches_tool_result_omission():
    """The agent claims tool output without having called the tool."""

    async def fake_judge(**kwargs):
        return (
            '{"passed": false, "issues": [{'
            '"issue_class": "tool_result_omission", '
            '"severity": "major", '
            '"excerpt": "the comp set shows X", '
            '"rationale": "no capiq_query or web_search was called"'
            '}]}'
        )

    v = await review_chat_response(
        assistant_text=(
            "The comp set shows EV/EBITDA in the 8-10x range for "
            "specialty coatings assets, with strategics paying a "
            "premium for vertical integration."
        ) + "Y" * 300,
        tools_called=[],
        agent_id="finance-ma",
        stream_fn=fake_judge,
    )
    assert not v.passed
    assert v.issues[0].issue_class == "tool_result_omission"


# ---------------------------------------------------------------------------
# Skip / fail-open path coverage
# ---------------------------------------------------------------------------


def test_intercept_chat_reviewer_skips_short_responses():
    skip, reason = should_skip_review(
        assistant_text="Short.",
        artifact_was_produced=False,
        is_fast_path=False,
    )
    assert skip


def test_intercept_chat_reviewer_skips_when_artifact_already_reviewed():
    """The artifact reviewer ran on this turn — chat reviewer would
    just duplicate the signal."""
    skip, reason = should_skip_review(
        assistant_text="X" * 500,
        artifact_was_produced=True,
        is_fast_path=False,
    )
    assert skip
    assert reason == "artifact_path_already_reviewed"


@pytest.mark.asyncio
async def test_intercept_chat_reviewer_fail_open_on_judge_error():
    """If the haiku call fails for any reason, ship the turn rather
    than blocking on a transient infra problem."""

    async def broken_judge(**kwargs):
        raise RuntimeError("haiku down")

    v = await review_chat_response(
        assistant_text="X" * 500,
        tools_called=[],
        agent_id="x",
        stream_fn=broken_judge,
    )
    assert v.passed
    assert v.review_status == "not_reviewed"
