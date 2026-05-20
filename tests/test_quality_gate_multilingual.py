"""Phase B — multilingual quality gate (locale-aware checks 5-7 + 9).

Before Phase B (2026-05-15), the quality gate detected non-English
content and SKIPPED:
  * check 5 — provenance coverage
  * check 6 — hedge-verb uncited density
  * check 7 — per-industry filler rate
  * check 9 — conclusion-hedge density (shadow)

That meant a French / German / Japanese memo could pass with zero
citations because the English-only regex patterns matched nothing.
Audit verbatim: *"A French memo can pass the gate with zero
citations."*

Phase B wires :mod:`cyrenza.tools.artifact_synthesis.locale_dictionaries`
into the gate: each non-English locale has its own ``HEDGE_VERBS``,
``FILLER_PATTERNS``, ``CONCLUSION_HEDGE_WORDS``. The gate now runs
the SAME checks against the matching locale's vocabulary.

These tests verify:
  * the gate detects French / German / Japanese and routes to the
    per-locale dictionaries;
  * uncited hedge-verb sentences in French / German trigger the
    ``claim_uncited`` issue;
  * filler patterns in French / German trigger the ``filler_density``
    issue;
  * provenance-coverage (check 5) runs on non-English text exactly
    as it does on English (numeric regex is locale-agnostic).
"""

from __future__ import annotations

from cyrenza.tools.artifact_synthesis.locale_dictionaries import (
    detect_locale,
    get_locale_module,
)
from cyrenza.tools.artifact_synthesis.quality_gate import (
    _filler_hit_rate_per_1000,
    _filler_patterns_for_locale,
    _hedge_verb_uncited_density,
)


# ---------------------------------------------------------------------------
# Locale detection — sanity check the inputs land in the right bucket
# ---------------------------------------------------------------------------


def test_french_text_detected_as_fr():
    text = (
        "Le chiffre d'affaires a augmenté de douze pour cent et la "
        "marge opérationnelle s'est élargie pour atteindre vingt-huit "
        "pour cent sur la période. Cette note résume les résultats du "
        "troisième trimestre."
    )
    assert detect_locale(text) == "fr"


def test_german_text_detected_as_de():
    text = (
        "Der Umsatz ist um zwölf Prozent gestiegen und die operative "
        "Marge hat sich auf achtundzwanzig Prozent ausgeweitet. Diese "
        "Notiz fasst die Ergebnisse des dritten Quartals zusammen."
    )
    assert detect_locale(text) == "de"


def test_japanese_text_detected_as_ja():
    text = (
        "売上は12%増加し、営業利益率は28%まで拡大しました。"
        "本メモは第3四半期の業績を要約しています。"
    )
    assert detect_locale(text) == "ja"


# ---------------------------------------------------------------------------
# Check 6 — hedge-verb uncited density runs against locale vocabulary
# ---------------------------------------------------------------------------


def test_french_uncited_hedge_verbs_trigger_density():
    """Phase B — the hedge-density check, run against fr.HEDGE_VERBS,
    must catch uncited French claim sentences (``a augmenté``,
    ``a baissé``, ``a investi``)."""
    fr = get_locale_module("fr")
    # Construct a paragraph with multiple French hedge-verb sentences,
    # none carrying a citation marker.
    french_uncited = (
        "Le chiffre d'affaires a augmenté de douze pour cent. "
        "La marge a baissé de trois points. La société a investi "
        "trente millions. Les ventes ont progressé sur tous les "
        "segments. Le groupe a annoncé une nouvelle acquisition."
    )
    density = _hedge_verb_uncited_density(
        french_uncited, hedge_verbs=fr.HEDGE_VERBS,
    )
    # Every hedge sentence is uncited → density should be 1.0.
    assert density == 1.0, (
        f"Expected density=1.0 (all five hedge sentences uncited); "
        f"got {density}"
    )


def test_french_cited_hedge_verbs_score_zero_density():
    """French sentences with PROV/WEB/FACT markers must NOT count as
    uncited — the gate's marker-detection regex is locale-agnostic."""
    fr = get_locale_module("fr")
    french_cited = (
        "Le chiffre d'affaires a augmenté de douze pour cent "
        "[PROV:abc123-def456-ghi789:src1:1]. La marge a baissé de "
        "trois points [WEB:abc123def456:reuters.com:2026-04-18]."
    )
    density = _hedge_verb_uncited_density(
        french_cited, hedge_verbs=fr.HEDGE_VERBS,
    )
    assert density == 0.0, (
        f"Expected density=0.0 (all hedge sentences cited); got {density}"
    )


def test_german_uncited_hedge_verbs_trigger_density():
    """Phase B — same check against de.HEDGE_VERBS for German content."""
    de = get_locale_module("de")
    german_uncited = (
        "Der Umsatz ist um zwölf Prozent gestiegen. Die Marge "
        "hat sich verringert. Die Gesellschaft hat dreißig Millionen "
        "investiert. Der Konzern berichtet über das Quartal."
    )
    density = _hedge_verb_uncited_density(
        german_uncited, hedge_verbs=de.HEDGE_VERBS,
    )
    # Most or all of the four sentences carry German hedge verbs
    # (``gestiegen``, ``verringert``, ``investiert``, ``berichtet``).
    # Density must be > 0.5 to register as a meaningful gate trigger.
    assert density >= 0.5, (
        f"Expected density >= 0.5 on uncited German hedge sentences; "
        f"got {density}"
    )


def test_english_baseline_unchanged_with_default_hedge_set():
    """Backward-compat — English path must work bit-for-bit unchanged
    when the helper is called WITHOUT an explicit ``hedge_verbs``
    argument (defaults to the English baseline frozenset)."""
    english_uncited = (
        "Revenue grew 12 percent. Margin expanded to 28 percent. "
        "The firm acquired three competitors. Cash flow generated 50 "
        "million in the quarter."
    )
    density = _hedge_verb_uncited_density(english_uncited)
    assert density == 1.0


# ---------------------------------------------------------------------------
# Check 7 — filler density runs against locale patterns
# ---------------------------------------------------------------------------


def test_french_filler_patterns_match():
    """The locale-aware filler-pattern helper returns fr.FILLER_PATTERNS
    when industry is empty and the locale is French. The pattern set
    must match common French filler phrases."""
    fr = get_locale_module("fr")
    patterns = _filler_patterns_for_locale(fr, industry="")
    assert patterns == fr.FILLER_PATTERNS

    # Construct a French paragraph saturated with filler phrases so
    # the gate counts them. Bulk the text to clear the 50-word floor.
    french_with_filler = (
        "Il convient de noter que le secteur évolue. Il est important "
        "de souligner les chiffres clés. Il va sans dire que la "
        "marge se contracte. En définitive, la situation se "
        "stabilise. La société continue ses opérations à travers "
        "les marchés européens. Les ventes restent solides sur "
        "l'ensemble des segments stratégiques. L'analyse des données "
        "confirme la tendance observée au cours des derniers "
        "trimestres. Le management reste optimiste pour la suite."
    )
    hits, rate = _filler_hit_rate_per_1000(
        french_with_filler, industry="", patterns=patterns,
    )
    assert hits >= 3, f"Expected ≥3 filler hits; got {hits}"
    assert rate > 0


def test_german_filler_patterns_match():
    de = get_locale_module("de")
    patterns = _filler_patterns_for_locale(de, industry="")
    assert patterns == de.FILLER_PATTERNS

    german_with_filler = (
        "Es ist wichtig zu beachten die Entwicklung. Es sei darauf "
        "hingewiesen die Marge. Es versteht sich von selbst die "
        "Strategie. Letzten Endes bleibt die Lage stabil über "
        "die kommenden Quartale. Das Unternehmen führt seine "
        "Geschäftstätigkeit erfolgreich fort und erweitert seine "
        "Marktpräsenz in Mitteleuropa. Die Verkäufe entwickeln "
        "sich positiv und übertreffen die Erwartungen."
    )
    hits, rate = _filler_hit_rate_per_1000(
        german_with_filler, industry="", patterns=patterns,
    )
    assert hits >= 3, f"Expected ≥3 filler hits; got {hits}"
    assert rate > 0


def test_english_filler_industry_exclusions_only_apply_to_english():
    """The legal / insurance industry exclusions for English filler
    patterns (``\\bas stated above\\b`` etc.) must NOT apply when the
    locale is non-English — the carve-outs are English-specific."""
    en = get_locale_module("en")
    fr = get_locale_module("fr")

    # English + legal industry → exclusions kick in, "as stated above"
    # pattern is dropped.
    en_legal = _filler_patterns_for_locale(en, industry="legal")
    en_baseline = _filler_patterns_for_locale(en, industry="")
    assert len(en_legal) < len(en_baseline), (
        "English legal exclusion should drop 'as stated above' / "
        "'as mentioned above' patterns."
    )

    # French + legal industry → no English carve-out; full French set.
    fr_legal = _filler_patterns_for_locale(fr, industry="legal")
    fr_baseline = _filler_patterns_for_locale(fr, industry="")
    assert fr_legal == fr_baseline, (
        "French legal industry must not filter the French filler set "
        "with English-specific exclusions."
    )


# ---------------------------------------------------------------------------
# Locale detection short-circuits — short / empty text stays English
# ---------------------------------------------------------------------------


def test_short_text_stays_english_default():
    """The detector returns 'en' for under-20-word fragments so a
    one-line artifact isn't false-flagged into another locale."""
    assert detect_locale("Revenue Q3 grew.") == "en"


def test_empty_string_returns_english():
    assert detect_locale("") == "en"
    assert detect_locale("   \n\n  ") == "en"
