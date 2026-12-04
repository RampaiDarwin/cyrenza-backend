"""
Phase 4 — tokenizer helper tests.

The helper is the one funnel for every audit-gate token estimate
(thinking-vs-visible, pack-to-budget, retry gating). The contract is
narrow on purpose:

  1. It must always return a positive int — never raise, never
     return None — so callers (especially the streaming hot path)
     can trust the call unconditionally.
  2. It must track the real BPE count closely when tiktoken is
     available; the pre-fix char/4 heuristic overcounted dense
     English prose by ~20-30% which drove false thinking-visible
     violations.
  3. It must degrade to the legacy heuristic when tiktoken is
     unavailable (import error or encoder construction failure) so
     minimal / air-gapped deploys still work.
"""
from __future__ import annotations

import pytest

from cyrenza.llm.tokenizer import (
    _fallback_count,
    _get_encoder,
    heuristic_vs_tokenizer_ratio,
    token_count,
)

# -------------------------------------------------------------------
# Invariants the caller relies on unconditionally
# -------------------------------------------------------------------


def test_empty_string_returns_one():
    """Empty/None input returns 1 (legacy contract — never zero)."""
    assert token_count("") == 1
    assert token_count(None) == 1  # type: ignore[arg-type]


def test_non_string_returns_one():
    """Non-string input (defensive) returns 1 without raising."""
    assert token_count(12345) == 1  # type: ignore[arg-type]
    assert token_count([]) == 1  # type: ignore[arg-type]


def test_positive_for_any_text():
    """Any non-empty text returns a positive int."""
    for text in ["a", "hello", "The quick brown fox.", "x" * 10000]:
        result = token_count(text)
        assert isinstance(result, int)
        assert result >= 1


# -------------------------------------------------------------------
# Tokeniser accuracy — when tiktoken is installed
# -------------------------------------------------------------------


def test_within_20_percent_of_real_count_for_plain_text():
    """Short English prose should be within 20% of the real BPE count.

    The benchmark fixture matches the shape of a typical CRE valuation
    narrative — dense English with a few numerals and currency
    symbols. If this drifts materially the thinking-visible gate is
    about to go off the rails.
    """
    encoder = _get_encoder("cl100k_base")
    if encoder is None:
        pytest.skip("tiktoken not installed — skipping accuracy check")

    sample = (
        "The Sea Point apartment block has traded six times in the last "
        "twelve months. Median sale price R9.8M, median size 92sqm, "
        "median R/sqm 106500. The subject unit's 95sqm plan and partial "
        "sea view support a listing of R10.8M-R11.2M."
    )
    real = len(encoder.encode(sample))
    computed = token_count(sample)
    # Within 20% either direction.
    assert real * 0.8 <= computed <= real * 1.2, (
        f"token_count={computed} drift > 20% from real={real}"
    )


def test_matches_encoder_for_json_payload():
    """JSON payloads (dense punctuation, many short tokens) should
    also match within 20%. The char/4 heuristic was *particularly*
    bad on JSON because brace/quote/colon tokens are all 1 char but
    1 token each.
    """
    encoder = _get_encoder("cl100k_base")
    if encoder is None:
        pytest.skip("tiktoken not installed")

    json_like = '{"query":"fed rate","max_results":10,"filters":{"tier":"major","domain":"federalreserve.gov"}}'
    real = len(encoder.encode(json_like))
    computed = token_count(json_like)
    assert real * 0.8 <= computed <= real * 1.2, (
        f"JSON drift: computed={computed} real={real}"
    )


# -------------------------------------------------------------------
# Fallback when tiktoken is unavailable
# -------------------------------------------------------------------


def test_fallback_matches_legacy_char_div_4():
    """The private fallback preserves the exact legacy contract."""
    assert _fallback_count("") == 1
    assert _fallback_count("abcd") == 1  # 4//4 = 1
    assert _fallback_count("x" * 40) == 10
    assert _fallback_count("x" * 41) == 10  # floor


def test_falls_back_when_encoder_unavailable(monkeypatch):
    """If tiktoken is missing, the helper uses the char-heuristic.

    ``monkeypatch`` auto-reverts on teardown so other tests keep
    seeing the real cached encoder.
    """
    from cyrenza.llm import tokenizer as tok_module

    monkeypatch.setattr(tok_module, "_get_encoder", lambda _name: None)

    text = "x" * 40
    assert token_count(text) == 10  # char/4


def test_falls_back_on_encoder_exception(monkeypatch):
    """A tokeniser that raises mid-encode must not crash callers."""
    from cyrenza.llm import tokenizer as tok_module

    class _ExplodingEncoder:
        def encode(self, text):
            raise RuntimeError("surrogate pair")

    monkeypatch.setattr(tok_module, "_get_encoder", lambda _name: _ExplodingEncoder())

    # Falls back to the heuristic — never raises.
    assert token_count("x" * 40) == 10


# -------------------------------------------------------------------
# Drift metric — one number we log at startup for dashboards
# -------------------------------------------------------------------


def test_drift_ratio_within_reasonable_bounds():
    """The heuristic/tokenizer ratio on CRE valuation prose should be in
    a sensible band. The plan's alert triggers at ratio > 30%; this
    test just asserts the math is plausible.
    """
    sample = (
        "Rate held at 5.25%. Chair noted labour market cooling and "
        "core PCE trending back toward 2%. Dot plot shifted one cut "
        "later in 2026. Market reaction: curve steepened 6bp."
    )
    ratio = heuristic_vs_tokenizer_ratio(sample)
    assert 0.5 < ratio < 2.0, f"ratio={ratio} outside sanity band"


# -------------------------------------------------------------------
# Integration: context.py's ``_estimate_tokens`` now routes through us
# -------------------------------------------------------------------


def test_context_estimator_routes_through_tokenizer():
    """Sanity check that ``context._estimate_tokens`` now delegates."""
    from cyrenza.pipeline.context import _estimate_tokens

    text = "hello world"
    via_context = _estimate_tokens(text)
    via_helper = token_count(text)
    assert via_context == via_helper
    # Empty input stays positive.
    assert _estimate_tokens("") == 1
    assert _estimate_tokens(None) == 1  # type: ignore[arg-type]
