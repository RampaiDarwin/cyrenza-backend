"""Tests for past-tense fabrication detector.

The existing announce-without-tool detector catches FUTURE-leaning
intent ("I'll search the vault…") with no tool call. It misses the
mirror failure: the agent claims to have ALREADY done tool work in
a turn where no tool was called. The user reads "I found three
items in the vault" and assumes the work happened — it didn't.

Conservative gate: the past-tense detector only fires when the FULL
turn (across every round of the agentic loop) had zero tool calls.
An earlier round that called vault_search and a later round that
recaps ("I found three items") is honest — the work happened in
the earlier round. Only an entire turn with no tools at all
guarantees the claim is fabricated.
"""
from __future__ import annotations

from cyrenza.pipeline._announce_without_tool import (
    MAX_PAST_TENSE_REMEDIATION_RETRIES,
    PAST_TENSE_FABRICATION_RE,
    build_past_tense_remediation_messages,
    detect_past_tense_fabrication,
)


# ---------------------------------------------------------------------------
# Regex coverage
# ---------------------------------------------------------------------------


def test_regex_matches_searched_the_vault():
    assert PAST_TENSE_FABRICATION_RE.search(
        "I searched the vault for relevant precedents."
    )


def test_regex_matches_found_items_in_vault():
    assert PAST_TENSE_FABRICATION_RE.search(
        "I found three items in the vault that match this matter."
    )


def test_regex_matches_checked_firm_history():
    assert PAST_TENSE_FABRICATION_RE.search(
        "I checked the firm history for prior work on this client."
    )


def test_regex_matches_pulled_documents():
    assert PAST_TENSE_FABRICATION_RE.search(
        "I pulled the relevant documents from the deal folder."
    )


def test_regex_matches_we_subject():
    """'We' is as valid a subject as 'I' for fabrication."""
    assert PAST_TENSE_FABRICATION_RE.search(
        "We retrieved the indenture from the matter library."
    )


def test_regex_matches_looked_up_prior_work():
    assert PAST_TENSE_FABRICATION_RE.search(
        "I looked up the prior work on this client."
    )


def test_regex_does_not_match_future_tense():
    """Future tense is the OTHER detector's job. This one is past-only."""
    assert not PAST_TENSE_FABRICATION_RE.search(
        "I'll search the vault for relevant materials."
    )


def test_regex_does_not_match_generic_past_tense():
    """A normal past-tense sentence without a tool-domain anchor
    doesn't fire — 'I reviewed the contract' is legitimate analysis
    prose, not a tool fabrication."""
    assert not PAST_TENSE_FABRICATION_RE.search(
        "I reviewed the analysis and noted three key issues."
    )


def test_regex_matches_with_intermediate_clause():
    """The regex allows up to ~40 chars between verb and subject so
    'I searched our internal vault for…' still matches even with a
    word or two between."""
    assert PAST_TENSE_FABRICATION_RE.search(
        "I searched our internal vault for indemnification clauses."
    )


# ---------------------------------------------------------------------------
# Detector function — gates correctly on turn_had_any_tool_calls
# ---------------------------------------------------------------------------


def test_detector_fires_when_no_tools_called_this_turn():
    """Canonical failure mode — assistant claims past work, no
    tool ever fired this turn."""
    result = detect_past_tense_fabrication(
        assistant_text="I searched the vault and found three relevant precedents.",
        turn_had_any_tool_calls=False,
    )
    assert result.triggered
    assert "searched" in result.matched_phrase.lower()


def test_detector_does_not_fire_when_tools_called_this_turn():
    """If any tool fired this turn, a past-tense recap is honest
    — the work happened. The detector treats this as legitimate."""
    result = detect_past_tense_fabrication(
        assistant_text="I searched the vault and found three relevant precedents.",
        turn_had_any_tool_calls=True,
    )
    assert not result.triggered


def test_detector_does_not_fire_on_empty_text():
    result = detect_past_tense_fabrication(
        assistant_text="",
        turn_had_any_tool_calls=False,
    )
    assert not result.triggered


def test_detector_does_not_fire_on_legitimate_past_tense():
    """A sentence with past-tense verbs that don't reference tool
    domains is fine."""
    result = detect_past_tense_fabrication(
        assistant_text="I reviewed the analysis and noted three key issues.",
        turn_had_any_tool_calls=False,
    )
    assert not result.triggered


def test_detector_fires_with_full_turn_text_including_legitimate_analysis():
    """The text might contain LOTS of legitimate analysis plus ONE
    fabricated past-tense claim. The detector fires on the claim
    even when surrounded by valid content."""
    text = (
        "The capital structure is straightforward — three tranches "
        "of senior debt with a revolving credit facility. The "
        "covenants restrict additional indebtedness above 4.0x. "
        "I checked the vault for the most recent amendment and "
        "found that the lender consent is required for any "
        "additional draws."
    )
    result = detect_past_tense_fabrication(
        assistant_text=text,
        turn_had_any_tool_calls=False,
    )
    assert result.triggered


# ---------------------------------------------------------------------------
# Remediation messages — output shape + content
# ---------------------------------------------------------------------------


def test_remediation_has_assistant_then_user_shape():
    msgs = build_past_tense_remediation_messages(
        round_thinking="thinking…",
        round_thinking_signature="sig",
        round_text="I searched the vault and found three items.",
    )
    assert len(msgs) == 2
    assert msgs[0]["role"] == "assistant"
    assert msgs[1]["role"] == "user"


def test_remediation_message_explains_the_failure():
    """The remediation must NAME the failure mode so the model
    understands WHY it's being asked to retry."""
    msgs = build_past_tense_remediation_messages(
        round_thinking="",
        round_thinking_signature=None,
        round_text="I checked the firm history.",
    )
    user_text = msgs[1]["content"]
    assert "past-tense" in user_text.lower() or "claimed" in user_text.lower()


def test_remediation_offers_two_paths():
    """User-facing remediation should explicitly offer: (a) call the
    tool you claimed; (b) remove the claim."""
    msgs = build_past_tense_remediation_messages(
        round_thinking="",
        round_thinking_signature=None,
        round_text="I found three items in the vault.",
    )
    user_text = msgs[1]["content"]
    assert "CALL the tool" in user_text
    assert "REMOVE the claim" in user_text


def test_remediation_handles_empty_round_text():
    """No round_text on the assistant turn — fallback to a single
    space block so providers don't reject an empty content array."""
    msgs = build_past_tense_remediation_messages(
        round_thinking="",
        round_thinking_signature=None,
        round_text="",
    )
    assert len(msgs[0]["content"]) >= 1


def test_retry_budget_is_one():
    assert MAX_PAST_TENSE_REMEDIATION_RETRIES == 1
