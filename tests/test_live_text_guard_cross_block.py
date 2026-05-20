"""Cross-block Flags-dedup tests for :class:`LiveTextGuard`.

The 2026-05-11 pitchbook-production incident shipped two complete
``Flags:`` blocks to the user — the live guard's per-block-isolated
dedup ran inside each text block, found one Flags in each, kept it,
and the FE rendered both. The fix is a cross-block flag passed at
construction: when True, the guard strips ANY Flags content in this
block (treating it as duplicate-by-construction since a prior block
already emitted one).

These tests pin the new behaviour so the regression doesn't come back.
"""
from __future__ import annotations

from cyrenza.pipeline._visible_surgery import LiveTextGuard


def _drive(guard: LiveTextGuard, chunks: list[str]) -> tuple[str, int]:
    """Feed a sequence of chunks then flush. Returns (emitted_text,
    suppressed_chars). Concatenates everything the guard yielded."""
    emitted = ""
    for chunk in chunks:
        emitted += guard.feed(chunk)
    tail, suppressed = guard.flush()
    return emitted + tail, suppressed


def test_first_block_keeps_first_flags_drops_duplicates():
    """Baseline: two Flags lines in the same text block. The guard
    keeps the first and drops the second. Unchanged from old
    behaviour."""
    guard = LiveTextGuard()
    text = (
        "Analysis text.\n\n"
        "Flags: alpha note one.\n\n"
        "Flags: alpha note two.\n"
    )
    out, _ = _drive(guard, [text])
    assert out.count("Flags:") == 1
    assert "alpha note one" in out
    assert "alpha note two" not in out


def test_first_block_marks_emitted_flags_this_block_true():
    """After flush, the guard exposes a flag the caller uses to
    decide whether to construct the NEXT block's guard with
    ``already_emitted_flags=True``."""
    guard = LiveTextGuard()
    _drive(guard, ["Body.\n\nFlags: note.\n"])
    assert guard.emitted_flags_this_block is True


def test_block_with_no_flags_marks_emitted_false():
    """A text block that didn't contain any Flags line doesn't
    advance the turn-level flag."""
    guard = LiveTextGuard()
    _drive(guard, ["Body text with no Flags whatsoever.\n"])
    assert guard.emitted_flags_this_block is False


def test_second_block_with_already_emitted_strips_all_flags():
    """The canonical regression: a SECOND text block in the same
    turn that contains a Flags line. The guard constructed with
    ``already_emitted_flags=True`` strips that line entirely."""
    guard = LiveTextGuard(already_emitted_flags=True)
    text = (
        "More analysis.\n\n"
        "Flags: (1) numbered duplicate of prior block's Flags.\n"
    )
    out, _ = _drive(guard, [text])
    # The body text survives; the Flags line and everything after
    # it is stripped.
    assert "More analysis." in out
    assert "Flags:" not in out


def test_second_block_with_no_flags_passes_through():
    """If a follow-up block has no Flags, the ``already_emitted``
    flag is a no-op — the text emits unchanged."""
    guard = LiveTextGuard(already_emitted_flags=True)
    text = "Continued analysis with no Flags pattern.\n"
    out, _ = _drive(guard, [text])
    assert out.strip() == "Continued analysis with no Flags pattern."


def test_pitchbook_two_block_scenario():
    """Reproduces the 2026-05-11 pitchbook incident shape: two text
    blocks, each carrying its own complete Flags block, with the
    second one using ``(1) (2) (3)`` enumeration. The user reported
    seeing BOTH on the FE.

    Now block 1 emits its Flags line; block 2 (constructed with
    ``already_emitted_flags=True`` after the loop sees block 1
    flushed) strips its Flags entirely. User sees one Flags only.
    """
    block_1 = (
        "Long analysis paragraph one.\n"
        "Long analysis paragraph two.\n\n"
        "Flags: the workspace search returned no coatings materials; "
        "'$250M asset' needs confirmation as TEV vs revenue vs EBITDA; "
        "if the audience is the sponsor IC the better deliverable is "
        "an LBO memo.\n"
    )
    block_2 = (
        "Flags: (1) the workspace search returned no coatings "
        "materials; (2) '$250M asset' needs confirmation as TEV vs "
        "revenue vs EBITDA; (3) if the audience is the sponsor IC "
        "the better deliverable is an LBO memo.\n"
    )

    # Block 1: fresh guard, dedup-in-block (only one Flags here, so
    # passes through; the guard sets emitted_flags_this_block).
    g1 = LiveTextGuard()
    out1, _ = _drive(g1, [block_1])
    assert g1.emitted_flags_this_block is True
    assert "the workspace search returned no coatings" in out1

    # Block 2: guard constructed with the turn-level flag set. The
    # entire Flags line + content gets stripped.
    g2 = LiveTextGuard(already_emitted_flags=True)
    out2, _ = _drive(g2, [block_2])
    assert "Flags:" not in out2
    assert "(1)" not in out2

    total_user_visible = out1 + out2
    assert total_user_visible.count("Flags:") == 1


def test_streaming_chunks_split_inside_flags_word():
    """The streaming guard's lookahead correctly stitches across
    chunk boundaries — e.g. a chunk ending in 'Fla' followed by
    'gs: …'. This test pins that the cross-block fix doesn't break
    the lookahead behaviour."""
    guard = LiveTextGuard()
    out, _ = _drive(
        guard,
        ["Body.\n\nFla", "gs: ", "note text.\n"],
    )
    assert "Flags: note text" in out
