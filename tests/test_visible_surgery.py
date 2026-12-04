"""Post-stream surgery on visible response text — discipline backstop.

Pins the four cleanup patterns added 2026-05-11 to undo the
GPT-5.4 fallback model's tendency to violate Phase H.8 (don't
narrate tool calls in prose, don't echo tool args as JSON, don't
write stock continuity openers, don't double-write Flags).

The surgery is the LAST line of defence; the prompt is supposed to
prevent these patterns at the source. When the model disregards
the prompt anyway, these tests pin that the user never sees the
slop.
"""

from __future__ import annotations

from cyrenza.pipeline._visible_surgery import (
    apply_visible_surgery,
)


class TestInlineJsonStrip:
    def test_strips_json_fence_with_file_id(self):
        text = (
            "Here is the analysis.\n\n"
            "```json\n"
            '{"file_id": "abc-123", "max_rows": 500}\n'
            "```\n\n"
            "The result shows a clear pattern."
        )
        cleaned, report = apply_visible_surgery(text)
        assert "file_id" not in cleaned
        assert "max_rows" not in cleaned
        assert "Here is the analysis" in cleaned
        assert "clear pattern" in cleaned
        assert report.inline_args_fences_stripped == 1

    def test_strips_multiple_json_fences(self):
        text = (
            "Step one.\n\n"
            "```json\n"
            '{"folder_id": "fld-abc"}\n'
            "```\n\n"
            "Step two.\n\n"
            "```\n"
            '{"top_k": 10, "min_score": 0.3}\n'
            "```\n\n"
            "Final analysis."
        )
        cleaned, report = apply_visible_surgery(text)
        assert "folder_id" not in cleaned
        assert "top_k" not in cleaned
        assert "min_score" not in cleaned
        assert "Final analysis" in cleaned
        assert report.inline_args_fences_stripped == 2

    def test_leaves_non_tool_json_alone(self):
        """A JSON snippet that's part of the actual analysis (no
        tool-arg keys) stays put."""
        text = (
            "The deal structure breaks down as:\n\n"
            "```json\n"
            '{"equity_pct": 0.4, "debt_pct": 0.6, "irr_target": 0.22}\n'
            "```\n\n"
            "Which puts us at the higher end of the range."
        )
        cleaned, report = apply_visible_surgery(text)
        assert "equity_pct" in cleaned
        assert "irr_target" in cleaned
        assert report.inline_args_fences_stripped == 0


class TestNarrationStrip:
    def test_strips_basic_narration_preamble(self):
        text = (
            "Reviewing the entire investigation file across the deal materials.\n\n"
            "The analysis shows a clear pattern."
        )
        cleaned, report = apply_visible_surgery(text)
        assert "Reviewing the entire investigation file" not in cleaned
        assert "The analysis shows" in cleaned
        assert report.narration_lines_stripped == 1

    def test_strips_let_me_preamble(self):
        text = (
            "Let me check the firm's prior work on this matter.\n\n"
            "The firm has prior work on three related matters."
        )
        cleaned, report = apply_visible_surgery(text)
        assert "Let me check the firm" not in cleaned
        assert "The firm has prior work" in cleaned
        assert report.narration_lines_stripped == 1

    def test_strips_retrieving_file_line(self):
        text = (
            "Retrieving the claim file 02_5_Year_Claims_Register.xlsx.\n\n"
            "The register lists 247 claims over the period."
        )
        cleaned, report = apply_visible_surgery(text)
        assert "Retrieving the claim file" not in cleaned
        assert "247 claims" in cleaned

    def test_leaves_analytic_sentences_starting_with_verbs(self):
        """Sentences that start with a narration verb but are
        actually analysis (mid-paragraph or referring to past work)
        must NOT be stripped."""
        text = (
            "The reviewer flagged three concerns about the deal structure. "
            "Reviewing each concern in turn: covenant headroom is thin, "
            "EBITDA assumptions are above sector consensus, and customer "
            "concentration risk exceeds policy.\n\n"
            "The recommendation is to negotiate covenant relief before "
            "signing."
        )
        cleaned, report = apply_visible_surgery(text)
        # The "Reviewing each concern in turn" is mid-paragraph
        # (no preceding paragraph break), so it shouldn't match
        # the line-based narration regex.
        assert "Reviewing each concern in turn" in cleaned
        assert report.narration_lines_stripped == 0


class TestContinuityOpenerStrip:
    def test_strips_picking_up(self):
        text = (
            "Picking up from where we left this — last week you decided X. "
            "The portfolio analysis shows a clear divergence between the "
            "Aurora and Polaris credits."
        )
        cleaned, report = apply_visible_surgery(text)
        assert not cleaned.startswith("Picking up")
        assert "portfolio analysis" in cleaned
        assert report.continuity_opener_stripped

    def test_strips_continuing_from(self):
        text = (
            "Continuing from last time, the analysis shows X.\n\n"
            "The full breakdown is below."
        )
        cleaned, report = apply_visible_surgery(text)
        assert not cleaned.startswith("Continuing")
        assert "full breakdown" in cleaned

    def test_does_not_strip_mid_response(self):
        """Continuity-opener regex is anchored at start only."""
        text = (
            "The portfolio shows a clear divergence. Picking up from the "
            "earlier point about covenant headroom, we see the same pattern."
        )
        cleaned, report = apply_visible_surgery(text)
        assert "Picking up from the earlier point" in cleaned
        assert not report.continuity_opener_stripped


class TestDuplicateFlagsCollapse:
    def test_keeps_only_first_flags_line(self):
        # 2026-05-11: surgery flipped from keep-last to keep-first to
        # match the live-stream guard (which can't unsee bytes
        # already on the SSE wire). Live + persisted text must agree
        # so reload renders the same message the user just watched.
        text = (
            "The analysis is complete.\n\n"
            "Flags: same-week filings; same shift; same injury type.\n\n"
            "Flags: (1) same-week filings cluster February 2024; "
            "(2) all night shift Riverside; (3) identical injury type."
        )
        cleaned, report = apply_visible_surgery(text)
        # Only the prose version (the FIRST one) survives.
        assert cleaned.count("Flags:") == 1
        assert "same-week filings; same shift; same injury type." in cleaned
        assert "(1) same-week filings" not in cleaned
        assert report.duplicate_flags_collapsed == 1

    def test_single_flags_line_untouched(self):
        text = (
            "The analysis is complete.\n\n"
            "Flags: covenant headroom thin; EBITDA above sector consensus."
        )
        cleaned, report = apply_visible_surgery(text)
        assert cleaned.count("Flags:") == 1
        assert report.duplicate_flags_collapsed == 0


class TestUserScreenshotPattern:
    """The exact pattern the user complained about on 2026-05-11."""

    def test_full_screenshot_pattern_cleaned(self):
        slop = (
            "Reviewing the entire investigation file across the deal materials.\n\n"
            "```json\n"
            '{\n'
            '  "folder_id": "16bcdbd4-b86f-4ae6-ac92-05871a99e9b2",\n'
            '  "query": "workers comp claims register Riverside facility"\n'
            "}\n"
            "```\n\n"
            "Retrieving the claim file 02_5_Year_Claims_Register.xlsx.\n\n"
            "```json\n"
            '{\n'
            '  "file_id": "6c439283-7d0b-43b8-b203-d1e6a20db208",\n'
            '  "max_rows": 500\n'
            "}\n"
            "```\n\n"
            "The Polaris workers-comp claims register reveals a clear "
            "cluster of suspicious activity at the Riverside facility.\n\n"
            "Flags: same-week filings; same shift; same injury type.\n\n"
            "Flags: (1) same-week filings cluster February 2024; "
            "(2) all night shift Riverside; (3) identical injury type."
        )
        cleaned, report = apply_visible_surgery(slop)

        # No JSON fences with tool args
        assert "folder_id" not in cleaned
        assert "file_id" not in cleaned
        assert "max_rows" not in cleaned
        assert "16bcdbd4" not in cleaned
        # No tool-narration preambles
        assert "Reviewing the entire investigation file" not in cleaned
        assert "Retrieving the claim file" not in cleaned
        # Only one Flags line, and it's the prose (first) one —
        # see TestDuplicateFlagsCollapse for the keep-first rationale.
        assert cleaned.count("Flags:") == 1
        assert "same-week filings; same shift; same injury type." in cleaned
        assert "(1) same-week filings" not in cleaned
        # Substance preserved
        assert "Polaris workers-comp claims register reveals" in cleaned
        # Report numbers
        assert report.inline_args_fences_stripped == 2
        assert report.narration_lines_stripped == 2
        assert report.duplicate_flags_collapsed == 1


class TestIdempotency:
    def test_clean_text_unchanged(self):
        text = (
            "The Polaris credit position is well-collateralised. The term "
            "loan B carries 23% covenant headroom against the trailing "
            "twelve-month leverage covenant, which sits comfortably above "
            "our 20% threshold.\n\n"
            "Flags: customer concentration top-3 at 47%; sector-wide demand "
            "softness; upcoming refi window 2027."
        )
        cleaned, report = apply_visible_surgery(text)
        assert cleaned.strip() == text.strip()
        assert not report.any_surgery_applied

    def test_empty_text(self):
        cleaned, report = apply_visible_surgery("")
        assert cleaned == ""
        assert not report.any_surgery_applied

    def test_running_surgery_twice_is_stable(self):
        slop = (
            "Reviewing the folder.\n\n"
            "```json\n"
            '{"folder_id": "abc"}\n'
            "```\n\n"
            "Result analysis."
        )
        first_pass, _ = apply_visible_surgery(slop)
        second_pass, second_report = apply_visible_surgery(first_pass)
        assert first_pass == second_pass
        assert not second_report.any_surgery_applied


class TestStreamWiring:
    """Pin that stream.py actually calls the surgery before
    persistence. A future refactor that drops this call would be
    caught by this test even when no live pipeline test runs."""

    def test_stream_persist_calls_visible_surgery(self):
        from pathlib import Path
        src = Path("cyrenza/pipeline/stream.py").read_text()
        assert "apply_visible_surgery" in src
        assert "visible_text_surgery_applied" in src

    def test_stream_uses_live_text_guard(self):
        """The live guard must be wired at the text_delta yield site
        so duplicate Flags-line content is suppressed BEFORE it hits
        the SSE wire. Post-stream surgery alone (which only runs at
        persist) is insufficient — the FE has already rendered the
        duplicate by the time persist runs.
        """
        from pathlib import Path
        src = Path("cyrenza/pipeline/stream.py").read_text()
        assert "LiveTextGuard" in src
        assert "live_text_guard.feed" in src
        assert "live_text_guard.flush" in src


class TestToolFailureNarrationStrip:
    """Tool failures belong on the chip channel. The agent narrating
    'The DOCX failed because the export call was made without…' in
    chat prose is a half-talking violation — surgery strips it.
    """

    def test_strips_docx_failed_because(self):
        text = (
            "Here is the package summary.\n\n"
            "The DOCX failed because the export call was made without "
            "passing the package text and structured findings into the "
            "artifact tool.\n\n"
            "Next, I will retry."
        )
        cleaned, report = apply_visible_surgery(text)
        assert "The DOCX failed because" not in cleaned
        assert "Here is the package summary." in cleaned
        assert "Next, I will retry." in cleaned
        assert report.tool_failure_narration_stripped >= 1

    def test_strips_tool_rejected_it_as(self):
        text = (
            "Findings stand.\n\n"
            "The artifact tool rejected it as an empty document rather "
            "than a drafting problem.\n\n"
            "Moving on."
        )
        cleaned, report = apply_visible_surgery(text)
        assert "rejected it as an empty document" not in cleaned
        assert report.tool_failure_narration_stripped >= 1

    def test_strips_i_attempted_the_generation_step_but(self):
        text = (
            "Top-level finding holds.\n\n"
            "I attempted the generation step, but the tool returned an "
            "empty body.\n\n"
            "Substance below."
        )
        cleaned, report = apply_visible_surgery(text)
        assert "I attempted the generation step, but" not in cleaned
        assert report.tool_failure_narration_stripped >= 1

    def test_strips_i_am_ready_to_do_that_but_i_need_to(self):
        text = (
            "All set.\n\n"
            "I am ready to do that, but I need to reconstitute the "
            "package in the export call itself rather than rely on "
            "the prior turns.\n\n"
            "Proceeding now."
        )
        cleaned, report = apply_visible_surgery(text)
        assert "I am ready to do that, but I need to" not in cleaned
        assert report.tool_failure_narration_stripped >= 1

    def test_does_not_strip_legitimate_failure_discussion(self):
        # An agent discussing a substantive failure mode in a memo
        # ("The merger will fail because the regulatory window has
        # closed") must NOT be stripped — the regex is anchored to
        # tool/artifact/export/DOCX/PDF nouns, not generic "failed".
        text = (
            "The merger will fail because the antitrust window closes "
            "on March 15. The board must decide by next Tuesday."
        )
        cleaned, report = apply_visible_surgery(text)
        assert cleaned.strip() == text.strip()
        assert report.tool_failure_narration_stripped == 0


class TestLiveTextGuard:
    """The streaming-time guard that suppresses second-Flags-onward
    BEFORE bytes leave the SSE wire. Without this, the FE renders
    the duplicate live and only loses it on conversation reload —
    a visible divergence between live + reload.
    """

    def test_passes_through_when_no_flags(self):
        from cyrenza.pipeline._visible_surgery import LiveTextGuard
        g = LiveTextGuard()
        out1 = g.feed("Hello, this is ")
        out2 = g.feed("a normal response.")
        tail, suppressed = g.flush()
        assert out1 == "Hello, this is "
        assert out2 == "a normal response."
        assert tail == ""
        assert suppressed == 0

    def test_passes_through_when_only_one_flags_line(self):
        from cyrenza.pipeline._visible_surgery import LiveTextGuard
        g = LiveTextGuard()
        out1 = g.feed("Analysis complete.\n\n")
        out2 = g.feed("Flags: covenant headroom thin.")
        tail, suppressed = g.flush()
        assert out1 == "Analysis complete.\n\n"
        # Once "Flags:" arrives, the rest is buffered until flush
        assert out2 == ""
        # On flush, the buffered single Flags line emits intact
        assert "Flags: covenant headroom thin." in tail
        assert suppressed > 0  # all post-Flags bytes were buffered

    def test_suppresses_second_flags_line_keeps_first(self):
        from cyrenza.pipeline._visible_surgery import LiveTextGuard
        g = LiveTextGuard()
        out1 = g.feed("Analysis complete.\n\n")
        out2 = g.feed("Flags: a; b; c.\n\n")
        out3 = g.feed("Flags: (1) a; (2) b; (3) c.")
        tail, suppressed = g.flush()
        wire = out1 + out2 + out3 + tail
        assert wire.count("Flags:") == 1
        assert "Flags: a; b; c." in wire
        assert "(1) a; (2) b; (3) c" not in wire
        assert suppressed > 0

    def test_flags_split_across_chunks(self):
        from cyrenza.pipeline._visible_surgery import LiveTextGuard
        g = LiveTextGuard()
        # Simulate a token boundary mid-"Flags:"
        emits = []
        for chunk in [
            "Analysis complete.\n\nFla",
            "gs: a; b; c.\n\nFla",
            "gs: (1) a; (2) b.",
        ]:
            emits.append(g.feed(chunk))
        tail, suppressed = g.flush()
        wire = "".join(emits) + tail
        assert wire.count("Flags:") == 1
        # First match wins regardless of how the chunks tokenize.
        assert "Flags: a; b; c." in wire
        assert "(1) a; (2) b" not in wire

    def test_idempotent_reuse_across_blocks(self):
        from cyrenza.pipeline._visible_surgery import LiveTextGuard
        g = LiveTextGuard()
        # Block 1
        _ = g.feed("First block.\n\nFlags: x.")
        tail1, _ = g.flush()
        assert "Flags: x." in tail1
        # Block 2 (same instance) starts fresh state. The tool-
        # status-prefix line buffer (2026-05-11) may hold content
        # starting with a verb-initial letter (here "S" for
        # "Searching") until the first word resolves; the aggregate
        # emission (feed + flush) is what matters.
        out2 = g.feed("Second block, no flags.")
        tail2, _ = g.flush()
        assert out2 + tail2 == "Second block, no flags."

    def test_no_flags_no_tail(self):
        from cyrenza.pipeline._visible_surgery import LiveTextGuard
        g = LiveTextGuard()
        g.feed("A complete response with no Flags section.")
        tail, suppressed = g.flush()
        assert tail == ""
        assert suppressed == 0

    def test_safe_assistant_intent_streams_before_the_block_finishes(self):
        from cyrenza.pipeline._visible_surgery import LiveTextGuard

        guard = LiveTextGuard()
        assert guard.feed("I'll explain the cap rate. ") == "I'll explain the cap rate. "
        assert guard.feed("The calculation follows.") == "The calculation follows."
        assert guard.flush() == ("", 0)

    def test_tool_status_line_still_stays_off_the_wire(self):
        from cyrenza.pipeline._visible_surgery import LiveTextGuard

        guard = LiveTextGuard()
        assert guard.feed("Searching for the proposal…") == ""
        tail, suppressed = guard.flush()
        assert tail == ""
        assert suppressed > 0
