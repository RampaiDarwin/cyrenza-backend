"""Per-locale dictionaries for the artifact-synthesis quality gate.

Phase 8 Extension Wave 6.4 — international foundations.

Before this module, the quality gate detected non-English content and
**skipped** three of its seven checks (numeric coverage, hedge-density,
filler-density). The result: a German or French artifact shipped with
materially weaker quality enforcement than an English one. A French
law firm got a less-policed work product than a US firm.

This module fixes the asymmetry. For each supported locale we define:

  * ``HEDGE_VERBS`` — frozenset of perfective + imperfective action
    verbs the gate uses to detect "claim sentences" (sentences that
    assert something happened, which then must carry a citation).
  * ``CONCLUSION_HEDGE_WORDS`` — epistemic hedges ("possibly",
    "perhaps") the conviction-ceiling check looks for in
    Recommendation / Decision sections.
  * ``FILLER_PATTERNS`` — locale-equivalent filler phrases the
    gate penalises ("it is important to note", "es ist wichtig zu
    beachten", "il convient de noter", etc.).
  * ``STOPWORDS`` — top-50 stopwords used by the locale-detection
    heuristic. The detector picks the locale whose stopword set
    matches densest in a 500-char sample.

Adding a new locale: copy `de.py` as a template, swap the vocabulary,
add the locale tag to `LOCALE_REGISTRY` below.

The full set today: en (English baseline), de (German), fr (French),
es (Spanish), ja (Japanese), pt (Portuguese), zh (Mandarin Chinese
simplified). Italian + Korean queued for Wave 8.
"""

from __future__ import annotations

import re

from cyrenza.tools.artifact_synthesis.locale_dictionaries import (
    de as _de,
)
from cyrenza.tools.artifact_synthesis.locale_dictionaries import (
    en as _en,
)
from cyrenza.tools.artifact_synthesis.locale_dictionaries import (
    es as _es,
)
from cyrenza.tools.artifact_synthesis.locale_dictionaries import (
    fr as _fr,
)
from cyrenza.tools.artifact_synthesis.locale_dictionaries import (
    ja as _ja,
)
from cyrenza.tools.artifact_synthesis.locale_dictionaries import (
    pt as _pt,
)
from cyrenza.tools.artifact_synthesis.locale_dictionaries import (
    zh as _zh,
)

# Registry of supported locale tags → module. Order matters for the
# detector (most-likely first); detection scores each locale by
# stopword-hit density in a 500-char sample and picks the highest.
LOCALE_REGISTRY: dict[str, object] = {
    "en": _en,
    "de": _de,
    "fr": _fr,
    "es": _es,
    "ja": _ja,
    "pt": _pt,
    "zh": _zh,
}


def detect_locale(text: str) -> str:
    """Return the BCP 47 short tag for the dominant locale of ``text``.

    Heuristic — score each registered locale's stopword set against
    a 500-char sample and pick the highest. Falls back to "en" when
    every locale scores zero (very short or non-prose content).

    Why heuristic rather than fasttext / langid: zero new dependency,
    deterministic, fast, and the seven supported locales are well-
    separated on stopword overlap. False-positives go to "en" which
    keeps the existing English checks running — same effect as the
    pre-Wave-6.4 behaviour for unknown-locale content.
    """
    if not text or not text.strip():
        return "en"
    sample = text[:500].lower()

    # Two-pass detection: first try the Latin-script locales, then
    # the CJK / non-Latin-script locales which detect via Unicode
    # range matching rather than stopword density.
    # CJK detection takes precedence when present (any CJK character
    # in the sample is a strong signal).
    if any(_is_cjk_char(c) for c in sample):
        # Distinguish ja vs zh — ja uses hiragana / katakana on top
        # of kanji; zh uses hanzi only.
        if any(_is_kana_char(c) for c in sample):
            return "ja"
        return "zh"

    # Latin-script: stopword-density vote
    words = re.findall(r"[a-zA-ZäöüÄÖÜßéèêëàâîïôûùçñÑáíóúÁÍÓÚãõàèéíóúÀÈÉÍÓÚ]+", sample)
    if len(words) < 10:
        return "en"
    best_tag = "en"
    best_hits = 0
    for tag, mod in LOCALE_REGISTRY.items():
        if tag in {"ja", "zh"}:
            continue
        stopwords: set[str] | frozenset[str] = getattr(
            mod, "STOPWORDS", frozenset(),
        )
        if not stopwords:
            continue
        hits = sum(1 for w in words if w in stopwords)
        if hits > best_hits:
            best_hits = hits
            best_tag = tag
    return best_tag if best_hits > 0 else "en"


def get_locale_module(tag: str | None):
    """Return the locale-dictionary module for ``tag`` (e.g. ``"de"``).
    Falls back to the English module when the tag is unknown."""
    return LOCALE_REGISTRY.get((tag or "").split("-")[0].lower(), _en)


def _is_cjk_char(c: str) -> bool:
    """True for any CJK Unified Ideograph or kana / hangul codepoint."""
    cp = ord(c)
    return (
        0x3040 <= cp <= 0x30FF  # Hiragana + Katakana
        or 0x4E00 <= cp <= 0x9FFF  # CJK Unified Ideographs
        or 0x3400 <= cp <= 0x4DBF  # CJK Ext-A
        or 0x20000 <= cp <= 0x2A6DF  # CJK Ext-B
        or 0xAC00 <= cp <= 0xD7AF  # Hangul Syllables
    )


def _is_kana_char(c: str) -> bool:
    cp = ord(c)
    return 0x3040 <= cp <= 0x30FF


# Phase G.5 (2026-05-16) — partner-quality appendix labels.
# Every renderer that draws an appendix heading, a cover-page
# label, a TOC heading, or a page-number footer reads from this
# helper. Pre-G.5 these strings were hard-coded English across
# four formats; a French / German / Japanese artifact would show
# "Sources" in the body even when the rest of the document was
# translated.
def appendix_labels(tag: str | None) -> dict[str, str]:
    """Return the appendix-label dict for the given BCP-47 short
    tag (``"de"``, ``"fr"``, ``"ja"``, ...).

    Falls back to English when the tag is unknown or when the
    module doesn't define ``APPENDIX_LABELS`` (only legacy locales
    without G.5 polish should hit that path; every shipped locale
    has the dict). Always returns a fresh copy so callers can
    mutate without surprising other call sites.
    """
    mod = get_locale_module(tag)
    labels = getattr(mod, "APPENDIX_LABELS", None)
    if not labels:
        labels = getattr(_en, "APPENDIX_LABELS", {})
    return dict(labels)


__all__ = [
    "LOCALE_REGISTRY",
    "appendix_labels",
    "detect_locale",
    "get_locale_module",
]
