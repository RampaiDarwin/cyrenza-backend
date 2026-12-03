"""Conversation title sanitisation + continuation-join hygiene tests.

Two adjacent fixes shipped together:

* :func:`clean_conversation_title` strips markdown / quotes / common
  prefixes / wrapping punctuation so titles render cleanly in the
  FE sidebar.
* :func:`_join_continuation` trims preamble + overlap when the model
  re-emits content across continuation rounds.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from cyrenza.llm.providers import BlockDelta
from cyrenza.pipeline.stream import (
    _TITLE_SYSTEM_PROMPT,
    TITLE_MAX_LEN,
    _generate_title_fallback,
    _generate_title_inline,
    _join_continuation,
    clean_conversation_title,
)

# ---------------------------------------------------------------
# Title cleaner
# ---------------------------------------------------------------


def test_strips_bold_markdown():
    assert clean_conversation_title("**Quarterly Review**") == "Quarterly Review"


def test_strips_italic_markdown():
    assert clean_conversation_title("*Vendor Risk*") == "Vendor Risk"


def test_strips_code_backticks():
    assert clean_conversation_title("`Code Review`") == "Code Review"


def test_strips_heading_marker():
    assert clean_conversation_title("# Vendor Risk Assessment") == "Vendor Risk Assessment"


def test_strips_blockquote_marker():
    assert clean_conversation_title("> Important Topic") == "Important Topic"


def test_strips_underscore_emphasis():
    assert clean_conversation_title("_Emphasis_") == "Emphasis"


def test_strips_title_prefix():
    assert clean_conversation_title("Title: Q3 Earnings Review") == "Q3 Earnings Review"


def test_strips_conversation_prefix():
    assert clean_conversation_title("Conversation: Atlantic Quarter Valuation") == "Atlantic Quarter Valuation"


def test_strips_chat_prefix():
    assert clean_conversation_title("Chat: ABC Discussion") == "ABC Discussion"


def test_strips_topic_prefix():
    assert clean_conversation_title("Topic — Tax Planning") == "Tax Planning"


def test_strips_subject_prefix():
    assert clean_conversation_title("Subject: Acme MSA") == "Acme MSA"


def test_strips_chained_prefix():
    """Title: Conversation: Q4 plan → Q4 plan."""
    assert clean_conversation_title("Title: Conversation: Q4 plan") == "Q4 plan"


def test_strips_markdown_then_prefix():
    """**Title**: ABC Corp → ABC Corp (markdown stripped before prefix detect)."""
    assert clean_conversation_title("**Title**: ABC Corp Diligence") == "ABC Corp Diligence"


def test_strips_double_quotes():
    assert clean_conversation_title('"Atlantic Quarter Valuation"') == "Atlantic Quarter Valuation"


def test_strips_single_quotes():
    assert clean_conversation_title("'Atlantic Quarter Valuation'") == "Atlantic Quarter Valuation"


def test_strips_curly_quotes():
    assert clean_conversation_title("\u201cBudget Review\u201d") == "Budget Review"


def test_strips_smart_apostrophes():
    assert clean_conversation_title("\u2018Q3 Plan\u2019") == "Q3 Plan"


def test_strips_guillemets():
    assert clean_conversation_title("\u00abQ4 Strategy\u00bb") == "Q4 Strategy"


def test_keeps_link_text_drops_url():
    assert clean_conversation_title("[SOX] compliance") == "SOX compliance"


def test_strips_full_markdown_link():
    assert clean_conversation_title(
        "[Annual Report](https://example.com)"
    ) == "Annual Report"


def test_strips_code_fence_wrapper():
    assert clean_conversation_title("```\nQ3 Earnings\n```") == "Q3 Earnings"


def test_strips_typed_code_fence():
    assert clean_conversation_title("```text\nVendor Audit\n```") == "Vendor Audit"


def test_collapses_whitespace():
    assert clean_conversation_title("Q3   Earnings    Review") == "Q3 Earnings Review"


def test_strips_trailing_punctuation():
    assert clean_conversation_title("Q3 Earnings Review.") == "Q3 Earnings Review"


def test_strips_trailing_colon():
    assert clean_conversation_title("Q3 Earnings:") == "Q3 Earnings"


def test_strips_leading_punctuation():
    assert clean_conversation_title(".Q3 Earnings") == "Q3 Earnings"


def test_truncates_long_input_at_word_boundary():
    long = "Quarterly review of the financial performance of XYZ Corporation in Q3 2026 and projections"
    out = clean_conversation_title(long)
    assert len(out) <= TITLE_MAX_LEN
    # Should not end mid-word
    assert not out.endswith(("Co", "Cor", "Corp"))
    # Sanity: should be a sensible chunk
    assert out.startswith("Quarterly")


def test_empty_input_returns_empty():
    assert clean_conversation_title("") == ""


def test_whitespace_only_returns_empty():
    assert clean_conversation_title("   \n\t  ") == ""


def test_only_markdown_returns_empty():
    assert clean_conversation_title("**`*_*`**") == ""


def test_handles_none_safely():
    assert clean_conversation_title(None) == ""


def test_combined_garbage_input_cleaned():
    """Real-world LLM output: prefix + bold + quotes."""
    raw = '  **Title**:  "Quarterly Revenue Review"  '
    assert clean_conversation_title(raw) == "Quarterly Revenue Review"


def test_max_len_respected_with_short_title():
    out = clean_conversation_title("Q3", max_len=60)
    assert out == "Q3"


def test_custom_max_len():
    out = clean_conversation_title("Quarterly Earnings Review", max_len=10)
    assert len(out) <= 10
    # Word-boundary aware
    assert out == "Quarterly"


def test_preserves_numbers_and_symbols_inside():
    assert clean_conversation_title("Q3 2026 ($5M)") == "Q3 2026 ($5M)"


def test_fallback_uses_cleaner():
    """Fallback path should also produce clean titles."""
    out = _generate_title_fallback("**urgent**: review this contract")
    # Markdown stripped, no leading prefix
    assert "**" not in out
    assert "urgent" in out.lower()


def test_fallback_handles_empty_message():
    assert _generate_title_fallback("") == "New conversation"


def test_fallback_handles_whitespace_only():
    assert _generate_title_fallback("   \n  ") == "New conversation"


def test_system_prompt_forbids_markdown():
    """The new prompt must mention markdown / asterisks / backticks."""
    prompt = _TITLE_SYSTEM_PROMPT.lower()
    assert "markdown" in prompt
    assert "**bold**" in prompt or "asterisk" in prompt or "*" in prompt
    assert "backtick" in prompt or "`" in prompt
    assert "quote" in prompt


def test_system_prompt_gives_examples():
    """The new prompt should include positive examples to anchor the model."""
    prompt = _TITLE_SYSTEM_PROMPT
    assert "Examples:" in prompt or "example" in prompt.lower()


@pytest.mark.asyncio
async def test_inline_title_treats_user_instruction_as_bounded_source_text(
    monkeypatch,
):
    observed: dict = {}

    class TitleProvider:
        name = "test"

        def stream(self, **kwargs):
            observed.update(kwargs)

            async def events():
                yield BlockDelta(
                    delta_type="text_delta",
                    text="Commercial Real Estate Debt Yield Analysis",
                )

            return events()

    model = SimpleNamespace(provider="test", model_id="title-model", context_window=4096, max_output_tokens=100)
    monkeypatch.setattr("cyrenza.llm.providers.get_provider", lambda _name: TitleProvider())
    monkeypatch.setattr("cyrenza.llm.registry.get_model", lambda _name: model)
    monkeypatch.setattr("cyrenza.llm.registry.get_fallback_models", lambda _name: [])
    monkeypatch.setattr("cyrenza.llm.registry.live_equivalent_model", lambda value: value)

    title = await _generate_title_inline(
        "In two concise sentences, explain debt yield and why a lender uses it.",
        "unused",
    )

    assert title == "Commercial Real Estate Debt Yield Analysis"
    content = observed["messages"][0]["content"]
    assert content.startswith("Name the conversation represented by the text below")
    assert "<conversation_text>" in content
    assert "explain debt yield" in content


# ---------------------------------------------------------------
# Continuation join helper
# ---------------------------------------------------------------


def test_join_empty_prior_passes_through():
    joined, info = _join_continuation("", "new content")
    assert joined == "new content"
    assert info is None


def test_join_empty_new_passes_through():
    joined, info = _join_continuation("prior content", "")
    assert joined == "prior content"
    assert info is None


def test_join_no_overlap_no_trim():
    joined, info = _join_continuation(
        "alpha beta gamma delta.", "epsilon zeta eta theta.",
    )
    assert joined == "alpha beta gamma delta.epsilon zeta eta theta."
    assert info is None


def test_join_strips_overlap():
    """Last sentence of prior repeated at start of new."""
    prior = "The valuation analysis shows that the company is worth twenty million dollars."
    new = "twenty million dollars. Furthermore, the discount rate is 11.5%."
    joined, info = _join_continuation(prior, new)
    # The overlap "twenty million dollars." is removed once
    assert joined.count("twenty million dollars") == 1
    assert info is not None
    assert info.get("overlap_chars", 0) >= 20


def test_join_strips_sure_preamble():
    joined, info = _join_continuation(
        "Prior text ending here.",
        "Sure, the next finding is X.",
    )
    assert joined == "Prior text ending here.the next finding is X."
    assert info is not None
    assert info.get("preamble_chars", 0) >= 5


def test_join_strips_continuing_phrase():
    joined, info = _join_continuation(
        "Prior end.",
        "Continuing where I left off, the next topic is Y.",
    )
    assert "Continuing" not in joined
    assert "where I left off" not in joined
    assert info is not None


def test_join_strips_chained_preamble():
    joined, info = _join_continuation(
        "Prior end.",
        "Sure, continuing where I left off, the second meeting is Friday.",
    )
    assert "the second meeting is Friday" in joined
    # No remnants
    assert "Sure" not in joined
    assert "continuing" not in joined.lower() or joined.endswith("continuing")
    assert info is not None
    assert info.get("preamble_chars", 0) >= 30


def test_join_strips_picking_up_preamble():
    joined, info = _join_continuation(
        "Prior end.",
        "Picking up where I left off, the third point is Z.",
    )
    assert joined == "Prior end.the third point is Z."
    assert info is not None


def test_join_strips_let_me_continue():
    joined, info = _join_continuation(
        "Prior end.",
        "Let me continue. The next analysis is on margins.",
    )
    assert joined == "Prior end.The next analysis is on margins."
    assert info is not None


def test_join_strips_apology_preamble():
    joined, info = _join_continuation(
        "Prior end.",
        "Apologies, let me continue. Final point is W.",
    )
    assert "Apologies" not in joined
    assert "Final point is W" in joined


def test_join_overlap_below_threshold_is_kept():
    """A two-word overlap (< 30 chars) should NOT trigger trim — too
    risky to be a false positive."""
    joined, info = _join_continuation(
        "the the the alpha beta gamma.",
        "the the next sentence here.",
    )
    # Below 30-char threshold, no trim
    assert info is None or "overlap_chars" not in info


def test_join_overlap_no_match_safe():
    """Random text with no real overlap stays intact."""
    joined, info = _join_continuation(
        "First round content discussing topic A.",
        "Second round content discussing topic B.",
    )
    assert joined.endswith("topic B.")
    assert "topic A" in joined
    assert info is None


def test_join_combined_preamble_and_overlap():
    """Both preamble + overlap should be stripped if both present."""
    prior = "The third quarter revenue grew by approximately twelve point three percent year over year."
    new = (
        "Sure, continuing — twelve point three percent year over year. "
        "The fourth quarter outlook is even stronger."
    )
    joined, info = _join_continuation(prior, new)
    assert info is not None
    assert "Sure" not in joined
    assert joined.count("twelve point three percent") == 1
    assert "The fourth quarter outlook is even stronger." in joined


def test_join_preserves_legitimate_repetition():
    """When the new round legitimately mentions the same word in a
    new context, we don't false-trim."""
    prior = "Revenue grew 12% in Q1."
    new = "Revenue is the topic of section two — let me dive in."
    joined, info = _join_continuation(prior, new)
    # 'Revenue' alone is below the 30-char overlap floor; nothing trimmed
    assert "Revenue is the topic" in joined


def test_join_handles_long_overlap():
    """A multi-sentence overlap gets fully removed."""
    prior = "The board approved the merger. Final terms include a $50M earnout. The deal closes in Q4."
    new = "Final terms include a $50M earnout. The deal closes in Q4. Post-close integration begins immediately."
    joined, info = _join_continuation(prior, new)
    assert info is not None
    # The re-emitted overlap is 58 chars exactly ("Final terms include
    # a $50M earnout. The deal closes in Q4."); anything over ~50 is
    # a real multi-sentence match.
    assert info.get("overlap_chars", 0) >= 55
    assert joined.count("$50M earnout") == 1
    assert "Post-close integration" in joined
