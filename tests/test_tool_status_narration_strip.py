"""Tests for tool-status narration stripping.

The 2026-05-11 restructuring-advisory + pitchbook-production incidents
both shipped a line like "Locating capital structure + cash flow +
indenture + creditor materials…" as the first visible text. The user
sees this and gets nothing — no actual findings, no tool result
content, just a verb-with-ellipsis announcement of work the agent
claims to be doing.

The fix has two layers, both pinned by these tests:

  1. **Post-stream surgery** — :func:`apply_visible_surgery` strips
     lines matching the new ``_TOOL_STATUS_NARRATION_RE`` so the
     persisted message_row content is clean on reload.

  2. **Live-stream guard** — :class:`LiveTextGuard` line-buffers the
     start of each text block; tool-status lines never hit the SSE
     wire in the first place, so the FE never renders them mid-
     stream and then has them "disappear" on reload.

The pattern: line starts with a tool-action verb (Locating, Searching,
Pulling, Fetching, Querying, …) AND ends with an ellipsis (… or ...).
That combination is unambiguously tool-use announcement and never
appears in legitimate content.
"""
from __future__ import annotations

from cyrenza.pipeline._visible_surgery import (
    LiveTextGuard,
    _TOOL_STATUS_NARRATION_RE,
    apply_visible_surgery,
)


# ---------------------------------------------------------------------------
# Regex coverage — pin every variation we want to strip
# ---------------------------------------------------------------------------


def test_regex_matches_locating_with_plus_separators():
    """The canonical regression. The original NARRATION_LINE_RE
    missed this because `+` breaks word-traversal in the subject
    regex. The new tool-status regex matches on verb + ellipsis."""
    line = (
        "Locating capital structure + cash flow + indenture + creditor "
        "materials…"
    )
    assert _TOOL_STATUS_NARRATION_RE.match(line)


def test_regex_matches_searching_for():
    line = "Searching for relevant precedent transactions…"
    assert _TOOL_STATUS_NARRATION_RE.match(line)


def test_regex_matches_pulling():
    line = "Pulling the 10-K and the related party disclosures…"
    assert _TOOL_STATUS_NARRATION_RE.match(line)


def test_regex_matches_querying():
    line = "Querying Capital IQ for the comparable transactions…"
    assert _TOOL_STATUS_NARRATION_RE.match(line)


def test_regex_matches_three_dot_ellipsis():
    """Some models emit `...` instead of the single character `…`."""
    line = "Fetching the underwriting memo from the deal folder..."
    assert _TOOL_STATUS_NARRATION_RE.match(line)


def test_regex_matches_looking_up():
    line = "Looking up the indenture covenants in the vault…"
    assert _TOOL_STATUS_NARRATION_RE.match(line)


def test_regex_does_not_match_normal_sentence_ending_in_period():
    """Real content doesn't end with an ellipsis. A sentence ending
    in `.` is not a tool-status announcement."""
    line = "Locating the breach was straightforward once we had the data."
    assert not _TOOL_STATUS_NARRATION_RE.match(line)


def test_regex_does_not_match_verb_without_ellipsis():
    """Same verb in a normal sentence — not a tool-status announcement."""
    line = "Pulling apart the model line by line revealed three errors"
    assert not _TOOL_STATUS_NARRATION_RE.match(line)


def test_regex_does_not_match_mid_paragraph_verb():
    """A sentence that just happens to contain a verb mid-paragraph
    should not be stripped."""
    line = "The team is searching for sources of capital, which is normal."
    assert not _TOOL_STATUS_NARRATION_RE.match(line)


# ---------------------------------------------------------------------------
# Post-stream surgery — line stripped from persisted text
# ---------------------------------------------------------------------------


def test_surgery_strips_tool_status_line_at_start():
    text = (
        "Locating capital structure + cash flow + indenture + creditor "
        "materials…\n"
        "\n"
        "The company has a meaningful capital structure problem...\n"
    )
    cleaned, report = apply_visible_surgery(text)
    assert "Locating" not in cleaned
    assert "capital structure problem" in cleaned
    assert report.narration_lines_stripped >= 1


def test_surgery_keeps_real_content_with_no_tool_status_line():
    text = "The company has a meaningful capital structure problem...\n"
    cleaned, _ = apply_visible_surgery(text)
    assert "capital structure problem" in cleaned


# ---------------------------------------------------------------------------
# Live-stream guard — line never hits the SSE wire
# ---------------------------------------------------------------------------


def _drive(guard: LiveTextGuard, chunks: list[str]) -> tuple[str, int]:
    emitted = ""
    for chunk in chunks:
        emitted += guard.feed(chunk)
    tail, suppressed = guard.flush()
    return emitted + tail, suppressed


def test_live_guard_drops_tool_status_line_before_wire():
    """The streaming case: model emits the tool-status line as the
    first text chunk(s) of a response. The guard must drop it before
    any text reaches the FE."""
    chunks = [
        "Locating capital structure + cash flow + indenture",
        " + creditor materials…\n\n",
        "The company has a meaningful capital structure problem.",
    ]
    guard = LiveTextGuard()
    emitted, suppressed = _drive(guard, chunks)
    assert "Locating" not in emitted
    assert "capital structure problem" in emitted
    assert suppressed > 0


def test_live_guard_passes_through_real_content_when_no_tool_status():
    """A normal response with no tool-status prefix streams through
    unmodified (modulo the existing Flags dedup behaviour)."""
    chunks = [
        "The company has a meaningful capital structure problem. ",
        "The covenants restrict additional indebtedness above 4.0x.",
    ]
    guard = LiveTextGuard()
    emitted, _ = _drive(guard, chunks)
    assert "capital structure problem" in emitted
    assert "covenants restrict" in emitted


def test_live_guard_stops_filtering_after_first_real_content_line():
    """Once a real-content line emits, the line filter switches off —
    a tool-action verb embedded later in the response (legitimate
    mid-paragraph use) doesn't get accidentally stripped."""
    chunks = [
        "Here is the analysis you asked for.\n\n",
        "Pulling apart the model revealed three errors.\n",
    ]
    guard = LiveTextGuard()
    emitted, _ = _drive(guard, chunks)
    assert "Pulling apart the model" in emitted


def test_live_guard_drops_tool_status_split_across_chunks():
    """The tool-status line streams across chunk boundaries. The
    line-buffer holds chars until newline, so the eventual line
    classification works correctly even when split."""
    chunks = ["Loc", "ating ", "the underwri", "ting memo from vault", "…\n"]
    guard = LiveTextGuard()
    emitted, suppressed = _drive(guard, chunks)
    assert "Locating" not in emitted
    assert suppressed > 0


def test_live_guard_drops_three_dot_variant():
    """Some models use `...` instead of `…`."""
    chunks = ["Pulling the indenture covenants from the deal folder...\n"]
    guard = LiveTextGuard()
    emitted, suppressed = _drive(guard, chunks)
    assert "Pulling" not in emitted
    assert suppressed > 0


def test_live_guard_emits_long_line_without_newline_via_escape_hatch():
    """If a line keeps streaming past 400 chars without a newline,
    the guard gives up and emits the buffer. Tool-status lines are
    always short; this is just defending against pathological
    no-newline responses."""
    long_text = "X" * 500  # No newline, no tool-status pattern
    guard = LiveTextGuard()
    emitted, _ = _drive(guard, [long_text])
    assert len(emitted) >= 500


def test_live_guard_handles_tool_status_line_then_real_content_same_chunk():
    """The tool-status line + real content arrive in a single chunk —
    a common streaming pattern. The tool-status line drops; real
    content emits."""
    chunks = [
        "Locating the underwriting memo…\n\nThe deal closes Q3.\n"
    ]
    guard = LiveTextGuard()
    emitted, _ = _drive(guard, chunks)
    assert "Locating" not in emitted
    assert "The deal closes Q3" in emitted
