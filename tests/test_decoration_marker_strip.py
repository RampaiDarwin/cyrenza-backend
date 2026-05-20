"""Decoration markers (`[CONFIDENCE:...]`, `[ESTIMATE]`, `[UNVERIFIED]`,
`[VERIFY]`, `[SPECIALIST REVIEW]`) are stripped server-side from the
streaming citation buffer before any text reaches the FE.

This is the belt-and-suspenders for the May 2026 cleanup. The system
prompt forbids emitting these markers, but the model has training-prior
bias toward this kind of markup and leaks them despite the prohibition.
The buffer-level strip ensures the user never sees them.

Citation markers (`[PROV:...]`, `[WEB:...]`, `[FACT:...]`, `[FIRM:...]`,
`[CONSULT:...]`, domain-native) MUST flow through untouched — they are
the trust contract.
"""
from __future__ import annotations

import pytest

from cyrenza.pipeline.prov_streaming import (
    StreamCitationBuffer,
    _strip_decoration_markers,
)


# =============================================================================
# Direct strip function — covers the regex + whitespace cleanup
# =============================================================================


def test_strips_confidence_markers_all_levels() -> None:
    cases = [
        ("Result is solid [CONFIDENCE:high:direct evidence].", "Result is solid."),
        ("This holds [CONFIDENCE:medium:partial support] in most cases.",
         "This holds in most cases."),
        ("Likely true [CONFIDENCE:low:domain priors only] but worth verifying.",
         "Likely true but worth verifying."),
        ("Cannot answer [CONFIDENCE:uncertain:would need disclosure schedule] yet.",
         "Cannot answer yet."),
    ]
    for raw, expected in cases:
        assert _strip_decoration_markers(raw) == expected, (
            f"input: {raw!r}\nexpected: {expected!r}\ngot: {_strip_decoration_markers(raw)!r}"
        )


def test_strips_confidence_marker_with_colons_in_reason() -> None:
    """Reason field can contain colons (the existing citation parser
    already supports this; the strip regex must too)."""
    raw = "Per Strine [CONFIDENCE:high:Ancestry.com 2012; Section 122(18) post-2024 does not retroactively cure].",
    assert _strip_decoration_markers(raw[0]) == "Per Strine."


def test_strips_estimate_unverified_verify_specialist_review() -> None:
    cases = [
        ("Approximately 18% [ESTIMATE].", "Approximately 18%."),
        ("Not yet confirmed [UNVERIFIED].", "Not yet confirmed."),
        ("Pending review [VERIFY] before signing.", "Pending review before signing."),
        ("This area requires [SPECIALIST REVIEW] before action.",
         "This area requires before action."),
    ]
    for raw, expected in cases:
        assert _strip_decoration_markers(raw) == expected


def test_preserves_citation_markers() -> None:
    """The trust contract — every citation marker must pass through
    untouched. A regression that strips these would silently delete
    every source attribution in the platform."""
    cases = [
        "Per [PROV:abc123:f-001:14] the indemnity cap is 1×.",
        "Web search confirmed this [WEB:e88d4a1c54f2:jonesday.com:2026-05-09].",
        "The fact aggregate shows [FACT:fact-123:src-007:knowledge_graph] 18%.",
        "Our prior position [FIRM:art-aurora-001:Project_Aurora] holds.",
        "The specialist confirmed [CONSULT:c-7f3a:credit:bankruptcy] the treatment.",
        "Capital IQ shows [CAPIQ:abcd:MERCURY:2026-05] $441.7M.",
        "Westlaw returned [WESTLAW:abcd:revlon-line] a controlling cite.",
        "CoStar listing [COSTAR:abcd:1230-Sea-Point] has the comp.",
    ]
    for raw in cases:
        # Citation markers stay; decoration markers don't appear here.
        assert _strip_decoration_markers(raw) == raw, (
            f"citation marker stripped (REGRESSION): {raw!r}"
        )


def test_preserves_ordinary_brackets() -> None:
    """Defined terms and ordinary bracket usage must pass through."""
    cases = [
        "The Contract [defined as set forth in Section 2.7] applies.",
        "Per [Schedule A] item 3.",
        "[Note: this is editorial.]",
        "Section 14(e)[1] applies.",
    ]
    for raw in cases:
        assert _strip_decoration_markers(raw) == raw


def test_collapses_double_space_left_by_strip() -> None:
    raw = "Solid result [CONFIDENCE:high:direct evidence] in this case."
    out = _strip_decoration_markers(raw)
    assert "  " not in out, f"double space leaked: {out!r}"
    assert out == "Solid result in this case."


def test_tidies_punctuation_after_strip() -> None:
    """When a marker was at the end of a sentence, the strip must not
    leave a floating space before the period."""
    raw = "Section 2.7 controls [CONFIDENCE:high:unambiguous]."
    assert _strip_decoration_markers(raw) == "Section 2.7 controls."


def test_strips_multiple_markers_in_one_line() -> None:
    raw = (
        "Result A is solid [CONFIDENCE:high:direct evidence], "
        "Result B is partial [CONFIDENCE:medium:three of five comps], "
        "Result C is open [CONFIDENCE:uncertain:need disclosure]."
    )
    expected = (
        "Result A is solid, "
        "Result B is partial, "
        "Result C is open."
    )
    assert _strip_decoration_markers(raw) == expected


def test_empty_and_unchanged_inputs() -> None:
    assert _strip_decoration_markers("") == ""
    assert _strip_decoration_markers("Plain prose without any markers.") == \
        "Plain prose without any markers."


# =============================================================================
# Streaming buffer integration — ensures the strip happens BEFORE
# citation processing and survives split-across-chunks delivery.
# =============================================================================


def test_buffer_strips_confidence_marker() -> None:
    buf = StreamCitationBuffer()
    clean, _ = buf.feed("Result is solid [CONFIDENCE:high:direct evidence].")
    assert "[CONFIDENCE" not in clean
    assert clean == "Result is solid."


def test_buffer_strips_marker_split_across_chunks() -> None:
    """The hold-back logic must catch a marker that arrives split, so
    the opening bracket doesn't leak through before the closing arrives."""
    buf = StreamCitationBuffer()
    out_a, _ = buf.feed("Result is solid [CONFI")
    # The "[CONFI" prefix must be held back, not yielded as raw text
    assert "[CONFI" not in out_a, (
        f"opening bracket leaked across chunk boundary: {out_a!r}"
    )
    out_b, _ = buf.feed("DENCE:high:direct evidence].")
    assert "[CONFIDENCE" not in out_b
    full_clean = out_a + out_b
    assert full_clean == "Result is solid."


def test_buffer_preserves_citation_in_same_stream() -> None:
    """In a chunk that has BOTH a decoration marker and a citation
    marker, the citation must survive while the decoration is stripped."""
    buf = StreamCitationBuffer()
    clean, _ = buf.feed(
        "Per Ancestry [CONFIDENCE:high:Strine 2012] the rule is "
        "[WEB:e88d4a1c54f2:jonesday.com:2026-05-09] not absolute."
    )
    assert "[CONFIDENCE" not in clean
    # Web citation gets transformed to the footnote form by the buffer
    assert "[^W1]" in clean


def test_buffer_handles_multiple_decoration_kinds() -> None:
    buf = StreamCitationBuffer()
    clean, _ = buf.feed(
        "Estimate is 18% [ESTIMATE] and likely [CONFIDENCE:medium:three comps]. "
        "Pending [UNVERIFIED]."
    )
    assert "[ESTIMATE]" not in clean
    assert "[CONFIDENCE" not in clean
    assert "[UNVERIFIED]" not in clean
    # Make sure the readable prose survives
    assert "Estimate is 18%" in clean
    assert "Pending" in clean
