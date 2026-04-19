"""PR4.E4 — locale-aware quality gate.

Pre-fix, every English-specific check (numeric-claim regex,
hedge-verb density, filler density) silently passed vacuously on
non-English content because their patterns matched nothing.
``evaluate`` now detects non-English text and emits an explicit
``quality_gate_locale_unsupported`` issue + ticks the metric so the
limitation is visible.

Coverage:
  * English content with ample stop-words bypasses the locale gate.
  * French content (mostly ASCII but no English stop-words) hits
    the gate via the stop-word signal.
  * CJK content (low ASCII ratio) hits via the ASCII-ratio signal.
  * The detector ignores documents under 20 words to avoid false
    positives on tiny artifacts.
"""

from __future__ import annotations

from cyrenza.tools.artifact_synthesis.quality_gate import _looks_non_english


def test_english_paragraph_is_not_flagged():
    text = (
        "This memo summarises the third-quarter earnings of the "
        "subsidiary. Revenue grew by 12 percent and operating "
        "margin expanded to 28 percent across the period."
    )
    assert _looks_non_english(text) is False


def test_french_paragraph_is_flagged_via_stopword_signal():
    text = (
        "Cette note résume les résultats du troisième trimestre. "
        "Le chiffre d'affaires a augmenté de douze pour cent et "
        "la marge opérationnelle s'est élargie pour atteindre vingt-huit "
        "pour cent sur la période."
    )
    assert _looks_non_english(text) is True


def test_cjk_paragraph_is_flagged_via_ascii_ratio_signal():
    text = "本備忘錄總結了第三季度子公司的盈利情況。" * 4
    assert _looks_non_english(text) is True


def test_short_text_is_not_flagged():
    """Under 20 words we don't have enough signal to judge — assume
    English so a one-line artifact isn't false-flagged."""
    text = "Q3 revenue grew."
    assert _looks_non_english(text) is False


def test_empty_text_is_not_flagged():
    assert _looks_non_english("") is False
    assert _looks_non_english("   \n   ") is False
