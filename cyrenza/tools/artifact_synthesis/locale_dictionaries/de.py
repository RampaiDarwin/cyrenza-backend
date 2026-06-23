"""German (de) locale dictionary for the artifact-synthesis quality gate.

Phase 8 Extension Wave 6.4. Vocabulary curated against German
business + legal writing conventions (Handelsblatt, FAZ, BGH
rulings, BaFin notices) so the gate's hedge / filler / claim-sentence
checks behave equivalently to the English baseline.
"""

from __future__ import annotations

import re

# Action verbs (perfekt + present forms). German verbs conjugate so we
# include the most-common surface forms; the matcher is whole-word.
HEDGE_VERBS: frozenset[str] = frozenset(
    {
        # erwerben / acquire
        "erworben",
        "erwirbt",
        "erwerben",
        "erwarb",
        # erweitern / expand
        "erweitert",
        "erweitern",
        "erweiterte",
        # einführen / launch
        "eingeführt",
        "führt ein",
        "einführen",
        "führte ein",
        # melden / berichten / report
        "berichtet",
        "berichten",
        "meldete",
        "meldet",
        "melden",
        # erreichen / achieve
        "erreicht",
        "erreichen",
        "erreichte",
        # halten / besitzen / own
        "hält",
        "halten",
        "besitzt",
        "besitzen",
        "besessen",
        # erhöhen / steigen / rise
        "erhöht",
        "stieg",
        "steigt",
        "steigen",
        "gestiegen",
        # sinken / fall
        "sank",
        "sinkt",
        "sinken",
        "gesunken",
        # wachsen / grow
        "wuchs",
        "wächst",
        "wachsen",
        "gewachsen",
        # abschließen / complete
        "abgeschlossen",
        "schließt ab",
        "abschließen",
        # ausgegeben / issued
        "ausgegeben",
        "gibt aus",
        # festgestellt / found / determined
        "festgestellt",
        "stellt fest",
        "feststellen",
        # entschieden / decided
        "entschieden",
        "entscheidet",
        "entscheiden",
        # vorgelegt / submitted
        "vorgelegt",
        "legt vor",
        "vorlegen",
        # genehmigt / approved
        "genehmigt",
        "genehmigen",
    }
)

# Epistemic hedges (modal adverbs + verbs)
CONCLUSION_HEDGE_WORDS: tuple[str, ...] = (
    "möglicherweise",
    "vielleicht",
    "vermutlich",
    "wahrscheinlich",
    "eventuell",
    "anscheinend",
    "scheinbar",
    "voraussichtlich",
    "potenziell",
    "potentiell",
    "denkbar",
    "etwa",
    "wohl",
    "könnte",
    "könnten",
    "dürfte",
    "dürften",
    "mag",
    "mögen",
)

# Filler phrases common in German business + legal prose
FILLER_PATTERNS: tuple[re.Pattern, ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bes ist wichtig zu (?:beachten|betonen|erwähnen|bemerken)\b",
        r"\bes sei darauf hingewiesen\b",
        r"\bes versteht sich von selbst\b",
        r"\bzusammenfassend lässt sich sagen\b",
        r"\bzusammenfassend kann festgestellt werden\b",
        r"\bim wesentlichen\b",
        r"\bletztendlich\b",
        r"\blast but not least\b",  # German use of English idiom
        r"\bganz zu schweigen von\b",
        r"\bweltklasse\b",
        r"\bspitzenklasse\b",
        r"\bauf höchstem niveau\b",
        r"\bzukunftsweisend\b",
        r"\bbahnbrechend\b",
        r"\bsynergie(?:n|effekt|effekte|potenzial)?\b",
        r"\bin (?:der|aller) regel\b",
        r"\bwie bereits (?:erwähnt|gesagt|angemerkt)\b",
        r"\bwie eingangs (?:erwähnt|festgestellt)\b",
    )
)

# Top stopwords for detection
STOPWORDS: frozenset[str] = frozenset(
    {
        "der",
        "die",
        "das",
        "und",
        "ist",
        "nicht",
        "mit",
        "von",
        "den",
        "ein",
        "eine",
        "auf",
        "für",
        "im",
        "des",
        "dem",
        "zu",
        "sich",
        "auch",
        "wird",
        "werden",
        "war",
        "sind",
        "es",
        "an",
        "als",
        "bei",
        "aus",
        "so",
        "nur",
        "hat",
        "haben",
        "wir",
        "sie",
        "er",
        "ich",
        "sein",
        "seine",
        "ihre",
        "ihr",
        "diese",
        "dieser",
        "dieses",
        "oder",
        "aber",
        "wenn",
        "weil",
        "dass",
        "damit",
        "noch",
        "schon",
        "über",
        "unter",
        "nach",
        "vor",
    }
)


# Phase G.5 (2026-05-16) — partner-quality appendix labels (DE).
APPENDIX_LABELS: dict[str, str] = {
    "sources": "Quellen",
    "web_sources": "Webquellen",
    "key_facts": "Kernfakten",
    "firm_prior_work": "Frühere Arbeiten der Kanzlei",
    "consultations": "Konsultationen",
    "consulted_specialists": "Konsultierte Fachleute",
    "capiq_sources": "Capital-IQ-Quellen",
    "westlaw_sources": "Westlaw-Quellen",
    "costar_sources": "CoStar-Quellen",
    "footnotes": "Fußnoten",
    "cover": "Deckblatt",
    "contents": "Inhalt",
    "table_of_contents": "Inhaltsverzeichnis",
    "executive_summary": "Zusammenfassung",
    "appendices": "Anhänge",
    "page": "Seite",
    "of": "von",
    "primary_source": "Primärquelle",
    "secondary_source": "Sekundärquelle",
    "untrusted": "NICHT VERTRAUENSWÜRDIG",
}
