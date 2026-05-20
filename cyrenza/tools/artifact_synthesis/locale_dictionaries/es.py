"""Spanish (es) locale dictionary for the artifact-synthesis quality gate.

Phase 8 Extension Wave 6.4. Vocabulary curated against Spanish
business + legal writing conventions (El País, Expansión, CNMV
rulings, BOE official journal).
"""

from __future__ import annotations

import re

HEDGE_VERBS: frozenset[str] = frozenset(
    {
        # adquirir / acquire
        "adquirido",
        "adquiere",
        "adquieren",
        "adquirir",
        # ampliar / expandir / expand
        "ampliado",
        "amplía",
        "amplían",
        "ampliar",
        "expandido",
        "expande",
        "expandir",
        # lanzar / launch
        "lanzado",
        "lanza",
        "lanzan",
        "lanzar",
        # informar / reportar
        "informado",
        "informa",
        "informan",
        "reportado",
        # alcanzar / achieve
        "alcanzado",
        "alcanza",
        "alcanzan",
        "alcanzar",
        # mantener / poseer / own
        "mantiene",
        "mantienen",
        "posee",
        "poseen",
        "tiene",
        "tienen",
        # aumentar / crecer / rise
        "aumentado",
        "aumenta",
        "aumentan",
        "creció",
        "crece",
        "crecen",
        # caer / disminuir / fall
        "caído",
        "cae",
        "caen",
        "disminuido",
        "disminuye",
        "disminuyen",
        # completar / complete
        "completado",
        "completa",
        "completan",
        "completar",
        # emitir / issue
        "emitido",
        "emite",
        "emiten",
        "emitir",
        # constatar / found
        "constatado",
        "constata",
        "constatar",
        # decidir / decide
        "decidido",
        "decide",
        "deciden",
        "decidir",
        # presentar / file
        "presentado",
        "presenta",
        "presentan",
        "presentar",
        # aprobar / approve
        "aprobado",
        "aprueba",
        "aprueban",
        "aprobar",
    }
)

CONCLUSION_HEDGE_WORDS: tuple[str, ...] = (
    "posiblemente",
    "quizás",
    "quizá",
    "probablemente",
    "presumiblemente",
    "presuntamente",
    "aparentemente",
    "supuestamente",
    "tal vez",
    "acaso",
    "potencialmente",
    "puede que",
    "podría",
    "podrían",
)

FILLER_PATTERNS: tuple[re.Pattern, ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bes importante (?:señalar|destacar|mencionar|notar)\b",
        r"\bcabe (?:señalar|destacar|mencionar)\b",
        r"\bes evidente que\b",
        r"\bni que decir tiene\b",
        r"\ben conclusión[,\.]",
        r"\ben resumen[,\.]",
        r"\bpara resumir\b",
        r"\bcomo (?:se ha mencionado|se mencionó|hemos visto) (?:anteriormente|antes)\b",
        r"\ben definitiva\b",
        r"\bal final del día\b",
        r"\bde clase mundial\b",
        r"\bde vanguardia\b",
        r"\ba la vanguardia\b",
        r"\bcambio de paradigma\b",
        r"\bsinergia[s]?\b",
        r"\ben cualquier caso\b",
        r"\bsea como sea\b",
        r"\bavanzar\b",
        r"\bhacia adelante\b",
    )
)

STOPWORDS: frozenset[str] = frozenset(
    {
        "el",
        "la",
        "los",
        "las",
        "de",
        "del",
        "y",
        "a",
        "en",
        "un",
        "una",
        "unos",
        "unas",
        "es",
        "son",
        "para",
        "que",
        "se",
        "no",
        "lo",
        "su",
        "sus",
        "como",
        "más",
        "este",
        "esta",
        "estos",
        "estas",
        "por",
        "con",
        "al",
        "o",
        "pero",
        "también",
        "ya",
        "muy",
        "todo",
        "todos",
        "toda",
        "todas",
        "le",
        "les",
        "me",
        "te",
        "nos",
        "os",
        "yo",
        "tú",
        "él",
        "ella",
        "ellos",
        "ellas",
        "nosotros",
        "vosotros",
        "ser",
        "estar",
        "haber",
    }
)


# Phase G.5 (2026-05-16) — partner-quality appendix labels (ES).
APPENDIX_LABELS: dict[str, str] = {
    "sources": "Fuentes",
    "web_sources": "Fuentes Web",
    "key_facts": "Hechos Clave",
    "firm_prior_work": "Trabajos Previos de la Firma",
    "consultations": "Consultas",
    "consulted_specialists": "Especialistas Consultados",
    "capiq_sources": "Fuentes Capital IQ",
    "westlaw_sources": "Fuentes Westlaw",
    "costar_sources": "Fuentes CoStar",
    "footnotes": "Notas al Pie",
    "cover": "Portada",
    "contents": "Contenido",
    "table_of_contents": "Índice",
    "executive_summary": "Resumen Ejecutivo",
    "appendices": "Anexos",
    "page": "Página",
    "of": "de",
    "primary_source": "fuente primaria",
    "secondary_source": "fuente secundaria",
    "untrusted": "NO CONFIABLE",
}
