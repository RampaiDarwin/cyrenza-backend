"""French (fr) locale dictionary for the artifact-synthesis quality gate.

Phase 8 Extension Wave 6.4. Vocabulary curated against French
business + legal writing conventions (Le Monde, Les Echos, AMF
notices, Cour de Cassation rulings).
"""

from __future__ import annotations

import re

HEDGE_VERBS: frozenset[str] = frozenset(
    {
        # acquérir / acquire
        "acquis",
        "acquiert",
        "acquièrent",
        "acquérir",
        # étendre / élargir / expand
        "étendu",
        "étend",
        "élargit",
        "élargi",
        "élargir",
        # lancer / launch
        "lancé",
        "lance",
        "lancent",
        "lancer",
        # déclarer / annoncer / report
        "déclaré",
        "déclare",
        "annoncé",
        "annonce",
        "annoncent",
        # atteindre / achieve
        "atteint",
        "atteignent",
        "atteindre",
        # détenir / posséder / own
        "détient",
        "détenu",
        "détenir",
        "possède",
        "possèdent",
        # augmenter / progresser / rise
        "augmenté",
        "augmente",
        "augmentent",
        "progressé",
        "progresse",
        # baisser / chuter / fall
        "baissé",
        "baisse",
        "chuté",
        "chute",
        # croître / grow
        "crû",
        "croît",
        "croître",
        # achever / completer / complete
        "achevé",
        "achève",
        "achever",
        "complété",
        "complète",
        # émettre / issued
        "émis",
        "émet",
        "émettre",
        # constater / found
        "constaté",
        "constate",
        "constater",
        # décider / decide
        "décidé",
        "décide",
        "décident",
        "décider",
        # déposer / file
        "déposé",
        "dépose",
        "déposer",
        # approuver / approve
        "approuvé",
        "approuve",
        "approuver",
    }
)

CONCLUSION_HEDGE_WORDS: tuple[str, ...] = (
    "potentiellement",
    "peut-être",
    "vraisemblablement",
    "éventuellement",
    "apparemment",
    "supposément",
    "probablement",
    "possiblement",
    "présumément",
    "sans doute",
    "il semblerait",
    "on pourrait",
    "il se pourrait",
)

FILLER_PATTERNS: tuple[re.Pattern, ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bil convient de noter\b",
        r"\bil est important de souligner\b",
        r"\bil va sans dire\b",
        r"\bcela va de soi\b",
        r"\ben conclusion[,\.]",
        r"\ben résumé[,\.]",
        r"\bpour résumer\b",
        r"\bcomme (?:mentionné|indiqué) (?:plus haut|précédemment|ci-dessus)\b",
        r"\bcomme nous l['e]avons vu\b",
        r"\bà la fin de la journée\b",
        r"\bde classe mondiale\b",
        r"\bà la pointe\b",
        r"\bà l['e]avant[- ]garde\b",
        r"\bchangement de paradigme\b",
        r"\bsynergie[s]?\b",
        r"\ben tout état de cause\b",
        r"\bquoi qu['e]il en soit\b",
        r"\bdans tous les cas\b",
        r"\baller de l['e]avant\b",
    )
)

STOPWORDS: frozenset[str] = frozenset(
    {
        "le",
        "la",
        "les",
        "de",
        "des",
        "du",
        "et",
        "à",
        "a",
        "un",
        "une",
        "est",
        "sont",
        "pour",
        "dans",
        "que",
        "qui",
        "ce",
        "ces",
        "cette",
        "au",
        "aux",
        "été",
        "être",
        "avoir",
        "fait",
        "faire",
        "il",
        "elle",
        "ils",
        "elles",
        "nous",
        "vous",
        "je",
        "tu",
        "se",
        "son",
        "sa",
        "ses",
        "leur",
        "leurs",
        "notre",
        "votre",
        "mon",
        "ma",
        "ton",
        "ta",
        "ne",
        "pas",
        "plus",
        "ou",
        "où",
        "mais",
        "aussi",
        "avec",
        "sans",
        "sur",
        "sous",
        "par",
        "avant",
        "après",
        "pendant",
        "comme",
        "très",
        "tout",
        "tous",
        "cela",
        "celui",
        "celle",
    }
)


# Phase G.5 (2026-05-16) — partner-quality appendix labels (FR).
APPENDIX_LABELS: dict[str, str] = {
    "sources": "Sources",
    "web_sources": "Sources Web",
    "key_facts": "Faits Clés",
    "firm_prior_work": "Travaux Antérieurs du Cabinet",
    "consultations": "Consultations",
    "consulted_specialists": "Spécialistes Consultés",
    "capiq_sources": "Sources Capital IQ",
    "westlaw_sources": "Sources Westlaw",
    "costar_sources": "Sources CoStar",
    "footnotes": "Notes de Bas de Page",
    "cover": "Couverture",
    "contents": "Sommaire",
    "table_of_contents": "Table des Matières",
    "executive_summary": "Résumé Exécutif",
    "appendices": "Annexes",
    "page": "Page",
    "of": "sur",
    "primary_source": "source primaire",
    "secondary_source": "source secondaire",
    "untrusted": "NON FIABLE",
}
