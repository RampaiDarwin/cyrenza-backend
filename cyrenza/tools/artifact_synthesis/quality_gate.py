"""Quality gate for synthesis output.

Responsibilities:
  1. Confirm every required section is present with the correct heading
     (token-set Jaccard or Levenshtein ratio match — no substring
     evasion).
  2. Confirm the document meets the audience-specific minimum word count.
  3. Confirm every required section clears its own per-section word floor.
  4. Confirm the document is substantially longer than the narrative (not
     a reformatted copy-paste).
  5. Confirm provenance coverage — at least 80% of numeric claims carry
     a ``[PROV:...]`` / ``[WEB:...]`` / ``[FACT:...]`` marker within 80
     chars. Threshold triggers at ≥ 2 numeric claims.
  6. Confirm hedge-verb factual sentences carry a citation marker;
     reject when > 30% of hedge sentences are uncited.
  7. Confirm filler-phrase density is under 3 per 1000 words, keyed by
     industry so legal/insurance boilerplate doesn't false-positive.

Each check produces a ``QualityIssue``. Any ``error``-severity issue
fails the gate and triggers one engine retry at escalated tier.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import structlog

from cyrenza.tools.artifact_synthesis.spec import (
    ArtifactSpec,
    Audience,
    SynthesisResult,
)
from cyrenza.tools.artifact_synthesis.templates import required_headings

logger = structlog.get_logger(__name__)


class QualityGateError(RuntimeError):
    """Raised when the quality gate fails to evaluate (distinct from a
    successful evaluation that found issues). Gate-internal failures
    attribute to a specific label on
    :func:`record_artifact_provenance_gate_exception` so we know what
    part of the gate broke."""


def _record_gate_exception(stage: str) -> None:
    try:
        from cyrenza.observability.metrics import (
            record_artifact_provenance_gate_exception,
        )
        record_artifact_provenance_gate_exception(stage=stage)
    # rationale: quality gate internal guard; ultimate fallback is to accept with warnings rather than fail the turn
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Numeric-claim detection.
#
# Currency, percentages, multiples, thousands-separated numbers, years,
# and bare-integer + domain-context-noun claims ("50 employees",
# "12 markets"). Threshold of 2 triggers enforcement — any document
# with ≥ 2 numbers should carry citations.
# ---------------------------------------------------------------------------

_NUMERIC_CLAIM_CONTEXT_NOUNS = (
    r"employees|customers|users|clients|markets|countries|"
    r"jurisdictions|deals|transactions|regions|branches|offices|"
    r"properties|units|bedrooms|bathrooms|projects|patents|"
    r"basis\s+points|percentage\s+points|years|months|days|"
    r"quarters|weeks"
)
_NUMERIC_CLAIM = re.compile(
    r"(?:\$|€|£|R\s?)\s?\d[\d,]*(?:\.\d+)?"
    r"|\d+(?:\.\d+)?\s?(?:%|bps|bp|x|×|million|billion|M|B|m|bn)"
    r"|\b\d{4}\b"
    r"|\b\d{1,3}(?:,\d{3})+(?:\.\d+)?\b"
    r"|\b\d+(?:\.\d+)?\s+(?:" + _NUMERIC_CLAIM_CONTEXT_NOUNS + r")\b",
    re.IGNORECASE,
)

_NUMERIC_CLAIM_MIN = 2


# ---------------------------------------------------------------------------
# Heading match — token-set Jaccard OR Levenshtein ratio. No substring
# containment fallback; "Key" does not match "Key Findings & Recommendations".
# ---------------------------------------------------------------------------


@dataclass
class QualityIssue:
    code: str
    message: str
    severity: str = "error"  # "error" blocks; "warning" is logged


@dataclass
class QualityReport:
    passed: bool
    score: float
    issues: list[QualityIssue] = field(default_factory=list)

    def error_messages(self) -> list[str]:
        return [i.message for i in self.issues if i.severity == "error"]


def _normalize(heading: str) -> str:
    stripped = re.sub(r"[^a-z0-9 ]+", " ", heading.lower())
    return re.sub(r"\s+", " ", stripped).strip()


def _token_set(s: str) -> set[str]:
    return set(s.split()) if s else set()


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    union = a | b
    if not union:
        return 0.0
    return len(a & b) / len(union)


def _ratio(a: str, b: str) -> float:
    from difflib import SequenceMatcher
    return SequenceMatcher(None, a, b).ratio()


def _headings_match(
    expected: str, actual: str,
    *,
    jaccard_floor: float = 0.8,
    ratio_floor: float = 0.85,
) -> bool:
    """Strict heading match — exact, ampersand-normalised, numeric-
    prefix-stripped, OR fuzzy (Jaccard >= 0.8 / ratio >= 0.85). No
    substring containment."""
    e = _normalize(expected)
    a = _normalize(actual)
    if not e or not a:
        return False
    if e == a:
        return True
    e2 = e.replace(" and ", " ").replace(" & ", " ")
    a2 = a.replace(" and ", " ").replace(" & ", " ")
    if e2 == a2:
        return True
    a3 = re.sub(r"^\d+[\.\)]\s*", "", a).strip()
    if e == a3:
        return True
    if _jaccard(_token_set(e2), _token_set(a2)) >= jaccard_floor:
        return True
    if _ratio(e, a) >= ratio_floor:
        return True
    return False


# ---------------------------------------------------------------------------
# Hedge-verb uncited-density + per-industry filler rate
# ---------------------------------------------------------------------------

_HEDGE_VERBS = frozenset({
    "demonstrated", "demonstrates", "demonstrate",
    "achieved", "achieves", "achieve",
    "pursued", "pursues", "pursue",
    "expanded", "expands", "expand",
    "acquired", "acquires", "acquire", "acquiring",
    "launched", "launches", "launch",
    "reported", "reports",
    "established", "establishes", "establish",
    "completed", "completes", "complete",
    "delivered", "delivers", "deliver",
    "recorded", "records",
    "generated", "generates", "generate",
    "operated", "operates", "operate",
    "invested", "invests", "invest",
    "implemented", "implements", "implement",
    "posted", "posts",
    "ranked", "ranks",
    "secured", "secures", "secure",
    "surpassed", "surpasses", "surpass",
    "outperformed", "outperforms", "outperform",
    "grew", "grows", "grow", "growing",
    "rose", "rises", "rise", "rising",
    "fell", "falls", "fall", "falling",
    "climbed", "climbs", "climb",
    "declined", "declines", "decline",
    "maintained", "maintains", "maintain",
    "serves", "served", "serve",
    "employed", "employs", "employ",
    "controlled", "controls", "control",
    "owns", "owned", "own",
    "ruled", "rules", "rule",
    "held", "holds", "hold",
    "filed", "files", "file",
    "enacted", "enacts", "enact",
    "issued", "issues", "issue",
})

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[\.\!\?])\s+(?=[A-Z\[])")

_FILLER_PATTERNS_BASE: tuple[re.Pattern, ...] = tuple(
    re.compile(p, re.IGNORECASE) for p in (
        r"\bit is important to note\b",
        r"\bit should be noted\b",
        r"\bneedless to say\b",
        r"\bat the end of the day\b",
        r"\bin conclusion[,\.]",
        r"\bin summary[,\.]",
        r"\bto summarize\b",
        r"\bas mentioned (?:above|earlier|previously)\b",
        r"\bas (?:we|one) can see\b",
        r"\bas stated (?:above|earlier|previously)\b",
        r"\bin today['’]s (?:world|landscape|market|environment)\b",
        r"\bnow more than ever\b",
        r"\bcutting[- ]edge\b",
        r"\bworld[- ]class\b",
        r"\bbest[- ]in[- ]class\b",
        r"\bstate[- ]of[- ]the[- ]art\b",
        r"\bparadigm shift\b",
        r"\bsynerg(?:y|ies|istic)\b",
        r"\bleverag(?:e|ing|es) (?:our|their|the) (?:expertise|capabilities)\b",
        r"\bgame[- ]chang(?:er|ing)\b",
        r"\bmoving forward\b",
        r"\bgoing forward\b",
        r"\bin the final analysis\b",
        r"\bit goes without saying\b",
        r"\bfor all intents and purposes\b",
        r"\bin a nutshell\b",
        r"\bwhen all is said and done\b",
        r"\bas (?:a )?matter of fact\b",
        r"\bthe fact (?:of the matter |remains )?(?:is )?that\b",
        r"\bfirst and foremost\b",
        r"\bto be clear[,\.]",
        r"\bin this day and age\b",
        r"\bthinking outside the box\b",
        r"\blow[- ]hanging fruit\b",
        r"\bmove the needle\b",
    )
)

_FILLER_EXCLUSIONS_BY_INDUSTRY: dict[str, set[str]] = {
    "legal": {
        r"\bas stated (?:above|earlier|previously)\b",
        r"\bas mentioned (?:above|earlier|previously)\b",
    },
    "insurance": {
        r"\bas stated (?:above|earlier|previously)\b",
        r"\bas mentioned (?:above|earlier|previously)\b",
    },
    "commercial_real_estate": {
        r"\bas stated (?:above|earlier|previously)\b",
    },
}

# ---------------------------------------------------------------------------
# Per-industry gate thresholds (T-AE Phase 0 P0.3).
#
# The previous single-global thresholds under-fit some verticals:
#
#   * Legal and insurance professional writing is structurally
#     hedge-heavy ("may be subject to", "could be interpreted",
#     "depending on jurisdiction") — a 0.30 uncited-hedge ceiling
#     flags legitimate professional prose. Raised to 0.45.
#   * Legal memos and insurance coverage opinions are denser than CRE
#     underwriting memos — a 3.0x narrative ratio over-weights the
#     structured-number verticals where the artifact IS mostly
#     numbers. Dropped to 2.0 for legal/insurance, 2.5 for consulting
#     / marketing / residential / business, preserved at 3.0 for
#     CRE / finance.
#   * Filler rate stays at 3.0 per 1000 words globally (the existing
#     per-industry pattern exclusions already tune this via
#     ``_FILLER_EXCLUSIONS_BY_INDUSTRY``).
#   * Provenance coverage minimum stays at 0.80 for every vertical —
#     this is the core quality bar that makes the provenance moat
#     meaningful, and loosening it would undermine the entire
#     four-marker story.
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class IndustryGateThresholds:
    """Per-industry thresholds for the quality gate's soft rules."""
    narrative_ratio_min: float
    hedge_uncited_density_max: float
    provenance_coverage_min: float
    filler_rate_per_1000_max: float


_GATE_THRESHOLDS_BY_INDUSTRY: dict[str, IndustryGateThresholds] = {
    "legal": IndustryGateThresholds(
        narrative_ratio_min=2.0,
        hedge_uncited_density_max=0.45,
        provenance_coverage_min=0.80,
        filler_rate_per_1000_max=3.0,
    ),
    "insurance": IndustryGateThresholds(
        narrative_ratio_min=2.0,
        hedge_uncited_density_max=0.45,
        provenance_coverage_min=0.80,
        filler_rate_per_1000_max=3.0,
    ),
    "finance": IndustryGateThresholds(
        narrative_ratio_min=3.0,
        hedge_uncited_density_max=0.25,
        provenance_coverage_min=0.80,
        filler_rate_per_1000_max=3.0,
    ),
    "commercial_real_estate": IndustryGateThresholds(
        narrative_ratio_min=3.0,
        hedge_uncited_density_max=0.25,
        provenance_coverage_min=0.80,
        filler_rate_per_1000_max=3.0,
    ),
    "residential_real_estate": IndustryGateThresholds(
        narrative_ratio_min=2.5,
        hedge_uncited_density_max=0.30,
        provenance_coverage_min=0.80,
        filler_rate_per_1000_max=3.0,
    ),
    "consulting": IndustryGateThresholds(
        narrative_ratio_min=2.5,
        hedge_uncited_density_max=0.30,
        provenance_coverage_min=0.80,
        filler_rate_per_1000_max=3.0,
    ),
    "marketing": IndustryGateThresholds(
        narrative_ratio_min=2.5,
        hedge_uncited_density_max=0.30,
        provenance_coverage_min=0.80,
        filler_rate_per_1000_max=3.0,
    ),
    "business": IndustryGateThresholds(
        narrative_ratio_min=2.5,
        hedge_uncited_density_max=0.30,
        provenance_coverage_min=0.80,
        filler_rate_per_1000_max=3.0,
    ),
}

# Default thresholds for unknown industries — the previous single
# set of global constants. Mid-tier across every axis.
_DEFAULT_GATE_THRESHOLDS = IndustryGateThresholds(
    narrative_ratio_min=3.0,
    hedge_uncited_density_max=0.30,
    provenance_coverage_min=0.80,
    filler_rate_per_1000_max=3.0,
)


def resolve_gate_thresholds(industry: str | None) -> IndustryGateThresholds:
    """Look up the quality-gate thresholds for ``industry``.

    Falls back to :data:`_DEFAULT_GATE_THRESHOLDS` for unknown or
    missing industries (safe default — the old single-global values).
    """
    key = (industry or "").lower()
    return _GATE_THRESHOLDS_BY_INDUSTRY.get(key, _DEFAULT_GATE_THRESHOLDS)


# Preserved for back-compat — callers that read these module-level
# constants still work, but the gate itself now resolves per industry.
# New code should use :func:`resolve_gate_thresholds`.
_HEDGE_UNCITED_DENSITY_MAX = _DEFAULT_GATE_THRESHOLDS.hedge_uncited_density_max
_FILLER_RATE_PER_1000_MAX = _DEFAULT_GATE_THRESHOLDS.filler_rate_per_1000_max


def _filler_patterns_for_industry(industry: str) -> tuple[re.Pattern, ...]:
    excluded = _FILLER_EXCLUSIONS_BY_INDUSTRY.get(
        (industry or "").lower(), set(),
    )
    if not excluded:
        return _FILLER_PATTERNS_BASE
    return tuple(
        p for p in _FILLER_PATTERNS_BASE if p.pattern not in excluded
    )


def _filler_patterns_for_locale(
    locale_mod, industry: str,
) -> tuple[re.Pattern, ...]:
    """Phase B (2026-05-15) — per-locale filler patterns with English
    industry exclusions applied only for English.

    Non-English locales use the locale module's FILLER_PATTERNS
    directly. Industry-specific carve-outs (``\\bas stated above\\b``
    etc.) are English-specific so they only apply when the detected
    locale is ``en``.
    """
    base_patterns = tuple(getattr(locale_mod, "FILLER_PATTERNS", ()) or ())
    if not base_patterns:
        return ()
    is_english = getattr(locale_mod, "__name__", "").endswith(".en")
    if not is_english:
        return base_patterns
    excluded = _FILLER_EXCLUSIONS_BY_INDUSTRY.get(
        (industry or "").lower(), set(),
    )
    if not excluded:
        return base_patterns
    return tuple(p for p in base_patterns if p.pattern not in excluded)


def _per_section_floor_failures(
    result: SynthesisResult, spec: ArtifactSpec,
) -> list[tuple[str, int, int]]:
    """Return (heading, actual_words, required_min) for each required
    section whose word count is below its declared ``min_words``."""
    if spec.resolved_template is not None:
        sections_spec = tuple(spec.resolved_template)
    else:
        from cyrenza.tools.artifact_synthesis.templates import (
            resolve_template,
        )
        sections_spec = resolve_template(spec.artifact_type)

    by_heading = {s.heading: s for s in result.sections}
    failures: list[tuple[str, int, int]] = []
    for sec in sections_spec:
        if not getattr(sec, "required", True):
            continue
        min_words = getattr(sec, "min_words", 100)
        matched = None
        for heading, actual in by_heading.items():
            if _headings_match(sec.heading, heading):
                matched = actual
                break
        if matched is None:
            continue
        wc = matched.word_count()
        # 2026-06-11 — table-aware floor (real-memo density finding:
        # actual deal documents run ~19 numeric tokens/100 words vs our
        # 9, because prose-counted word floors push the model toward
        # paragraphs where a professional would set a table). A section
        # whose body carries a real markdown table satisfies its floor
        # at HALF the declared min_words — the table IS the content.
        body = getattr(matched, "body", "") or ""
        has_table = bool(re.search(r"^\|.+\|\s*$", body, re.MULTILINE)) and (
            "|---" in body or "| ---" in body or "|:--" in body
        )
        effective_min = min_words // 2 if has_table else min_words
        if wc < effective_min:
            failures.append((sec.heading, wc, effective_min))
    return failures


# Capability 2 — modal / epistemic hedges that the plan flags as
# indicators of "refused to commit". Matched as whole-word tokens so
# "potentially" catches the adverb but "potent" doesn't false-hit.
_CONCLUSION_HEDGE_WORDS: tuple[str, ...] = (
    "might", "could", "may", "perhaps", "possibly", "seems",
    "seemingly", "appears", "appear", "arguably", "potentially",
    "somewhat", "arguable", "maybe", "conceivably",
)
# Shadow-mode warn threshold: 35% of sentences in conclusion sections
# containing a hedge word. Above this, emit a metric + log for the
# 2-week observation window before flipping to a hard reject.
_CONCLUSION_HEDGE_DENSITY_WARN = 0.35


def _conclusion_hedge_density(
    result: SynthesisResult,
    hedge_words: tuple[str, ...] = _CONCLUSION_HEDGE_WORDS,
) -> float:
    """Fraction of sentences in Recommendation / Decision / Conclusion
    sections that contain at least one hedge word. Returns 0.0 when
    the artifact has no identifiable conclusion section.

    ``hedge_words`` defaults to the English baseline; Phase B
    (2026-05-15) lets ``evaluate`` thread a per-locale tuple through
    so French / German / etc. conclusion hedges (``peut-être``,
    ``vielleicht`` …) get the same treatment as English ``might``
    / ``could``.
    """
    if not result or not getattr(result, "sections", None):
        return 0.0
    conclusion_bodies: list[str] = []
    for sec in result.sections:
        heading_lc = (getattr(sec, "heading", "") or "").lower()
        if any(
            marker in heading_lc
            for marker in (
                "recommendation", "decision", "conclusion", "verdict",
                "call to action", "proposed action",
            )
        ):
            conclusion_bodies.append(getattr(sec, "body", "") or "")
    if not conclusion_bodies or not hedge_words:
        return 0.0

    pattern = re.compile(
        r"\b(" + "|".join(re.escape(w) for w in hedge_words)
        + r")\b",
        re.IGNORECASE,
    )
    total_sentences = 0
    hedge_sentences = 0
    for body in conclusion_bodies:
        for raw in _SENTENCE_SPLIT_RE.split(body):
            s = raw.strip()
            if not s:
                continue
            total_sentences += 1
            if pattern.search(s):
                hedge_sentences += 1
    if total_sentences == 0:
        return 0.0
    return hedge_sentences / total_sentences


def _hedge_verb_uncited_density(
    full_text: str,
    hedge_verbs: frozenset[str] = _HEDGE_VERBS,
) -> float:
    """Fraction of hedge-verb sentences lacking a citation marker.
    A sentence is cited when a PROV/WEB/FACT marker or a hedge flag
    ([ESTIMATE], [ASSUMPTION], [UNVERIFIED]) appears in it.

    ``hedge_verbs`` defaults to the English baseline; Phase B
    (2026-05-15) lets ``evaluate`` thread a per-locale frozenset
    through so non-English content gets the same gate-density
    treatment as English. The tokenizer falls back to a broader
    Unicode-letter pattern when the detected locale has any
    non-ASCII letters in its vocabulary (German umlauts, French
    diacritics, Spanish ñ, Portuguese tildes).
    """
    if not full_text or not hedge_verbs:
        return 0.0
    sentences = _SENTENCE_SPLIT_RE.split(full_text)

    try:
        from cyrenza.tools.artifact_synthesis.provenance import (
            MARKER_REGISTRY,
        )
        marker_regexes = [m.regex for m in MARKER_REGISTRY]
    # rationale: quality gate internal guard; ultimate fallback is to accept with warnings rather than fail the turn
    except Exception:
        marker_regexes = []

    hedge_flag_re = re.compile(
        r"\[(?:ESTIMATE|ASSUMPTION|UNVERIFIED)(?::[^\]]+)?\]",
        re.IGNORECASE,
    )

    # Use a Unicode-aware token pattern when the locale's hedge_verbs
    # contain any non-ASCII letters (German / French / Spanish /
    # Portuguese). English content stays on the original ASCII-only
    # pattern so behaviour is bit-for-bit unchanged on the baseline.
    needs_unicode = any(
        any(ord(c) > 127 for c in v) for v in hedge_verbs
    )
    if needs_unicode:
        token_re = re.compile(r"[^\W\d_]+", re.UNICODE)
    else:
        token_re = re.compile(r"[a-z]+(?:ing|ed|s|es)?")

    hedge_sentences = 0
    uncited = 0
    for raw in sentences:
        s = raw.strip()
        if not s:
            continue
        low = s.lower()
        tokens = set(token_re.findall(low))
        if not tokens & hedge_verbs:
            continue
        hedge_sentences += 1
        cited = any(r.search(s) for r in marker_regexes) or bool(
            hedge_flag_re.search(s)
        )
        if not cited:
            uncited += 1
    if hedge_sentences == 0:
        return 0.0
    return uncited / hedge_sentences


def _filler_hit_rate_per_1000(
    full_text: str, industry: str,
    patterns: tuple[re.Pattern, ...] | None = None,
) -> tuple[int, float]:
    """Phase B (2026-05-15) — accepts an explicit ``patterns`` tuple
    so the caller can pass locale-specific filler regexes. When
    ``patterns`` is None, falls back to the English industry-aware
    set for backwards compatibility."""
    if not full_text:
        return 0, 0.0
    words = len([w for w in full_text.split() if w.strip()])
    if words < 50:
        return 0, 0.0
    if patterns is None:
        patterns = _filler_patterns_for_industry(industry)
    if not patterns:
        return 0, 0.0
    hits = 0
    for p in patterns:
        hits += len(p.findall(full_text))
    rate = hits * 1000.0 / words
    return hits, rate


# ---------------------------------------------------------------------------
# evaluate()
# ---------------------------------------------------------------------------


def evaluate(
    result: SynthesisResult,
    spec: ArtifactSpec,
) -> QualityReport:
    """Score a synthesis result. Every failing rule is an ``error`` that
    blocks delivery until the engine retries at the escalated tier.

    Soft-rule thresholds (narrative ratio, hedge density, filler rate)
    are resolved per-industry via :func:`resolve_gate_thresholds`.
    Legal / insurance verticals get a more permissive hedge ceiling
    (0.45 vs 0.30) because professional prose in those domains is
    structurally hedge-heavy; CRE / finance keep the strictest
    narrative ratio (3.0x) because those artifacts are expected to be
    substantially denser than the input narrative. Provenance coverage
    stays at 0.80 across every vertical — that is the core quality bar
    that makes the four-marker provenance story meaningful.
    """
    issues: list[QualityIssue] = []
    score = 1.0
    gate_thresholds = resolve_gate_thresholds(getattr(spec, "domain", None))

    # 1. Required sections present ------------------------------------------
    if spec.resolved_template is not None:
        required = [s.heading for s in spec.resolved_template if s.required]
    else:
        required = required_headings(spec.artifact_type)
    actual_headings = [s.heading for s in result.sections]

    missing: list[str] = []
    for req in required:
        if not any(_headings_match(req, a) for a in actual_headings):
            missing.append(req)
    if missing:
        issues.append(QualityIssue(
            code="missing_sections",
            message=(
                f"Missing required sections: {', '.join(missing)}. "
                f"Use the exact heading names supplied in the prompt."
            ),
        ))
        score -= 0.15 * len(missing)

    # 2. Audience word floor ------------------------------------------------
    total_words = result.total_words()
    min_words = Audience.MIN_WORDS.get(spec.audience, 2000)
    if total_words < min_words:
        issues.append(QualityIssue(
            code="below_word_floor",
            message=(
                f"Document is {total_words} words; {spec.audience} audience "
                f"requires at least {min_words}. Expand thin sections."
            ),
        ))
        score -= 0.25

    # 3. Per-section word floor --------------------------------------------
    per_section_fail = _per_section_floor_failures(result, spec)
    if per_section_fail:
        preview = ", ".join(
            f"{h} ({got}/{need})" for h, got, need in per_section_fail[:5]
        )
        issues.append(QualityIssue(
            code="per_section_floor",
            message=(
                f"Sections below their minimum word count: {preview}. "
                f"Each required section must clear its declared floor — "
                f"a padded Exec Summary doesn't compensate for a thin "
                f"Methodology."
            ),
        ))
        score -= 0.15

    # 4. Narrative ratio (anti copy-paste) ---------------------------------
    narrative_words = _count_words(spec.narrative)
    if narrative_words >= 50:
        ratio = total_words / max(1, narrative_words)
        narrative_floor = gate_thresholds.narrative_ratio_min
        if ratio < narrative_floor:
            issues.append(QualityIssue(
                code="insufficient_depth_vs_narrative",
                message=(
                    f"Document is only {ratio:.1f}x the narrative length; "
                    f"minimum for this vertical is {narrative_floor:.1f}x."
                ),
            ))
            score -= 0.2

    # 4b. Locale detection -------------------------------------------------
    # Phase B (2026-05-15) — multilingual checks 5–7. The locale
    # detector picks a BCP 47 short tag from the synthesised body;
    # ``get_locale_module`` returns the per-locale HEDGE_VERBS /
    # FILLER_PATTERNS / CONCLUSION_HEDGE_WORDS used by checks 6 / 7
    # / 9. Falls back to English on unknown locales so behaviour is
    # bit-for-bit unchanged on ambiguous or short artifacts.
    #
    # The pre-Phase-B skip-on-non-English path was the audit's biggest
    # quality-gate gap — a French memo could pass with zero citations
    # because the English-only patterns matched nothing. We now run
    # the SAME checks against the matching locale's vocabulary.
    full_text = "\n\n".join(s.body for s in result.sections)
    try:
        from cyrenza.tools.artifact_synthesis.locale_dictionaries import (
            detect_locale,
            get_locale_module,
        )
        locale_tag = detect_locale(full_text)
        locale_mod = get_locale_module(locale_tag)
    # rationale: locale infra best-effort; English fallback preserves pre-Phase-B behaviour
    except Exception:
        locale_tag = "en"
        from cyrenza.tools.artifact_synthesis.locale_dictionaries import (
            en as _en_fallback,
        )
        locale_mod = _en_fallback
    if locale_tag != "en":
        try:
            from cyrenza.observability.metrics import (
                record_quality_gate_locale_unsupported,
            )
            # Tick the legacy metric on every non-English run so
            # dashboards keep working; the label now indicates the
            # detected locale rather than "skipped".
            record_quality_gate_locale_unsupported()
        # rationale: metric tick best-effort; never block the gate
        except Exception:
            pass
        try:
            import structlog as _sl
            _sl.get_logger(__name__).info(
                "quality_gate_locale_active",
                locale=locale_tag,
                section_count=len(result.sections),
            )
        # rationale: log line best-effort; gate decision is what matters
        except Exception:
            pass

        # Phase 8 Extension Wave 6.4 — informational locale-resolved
        # issue. Non-English content now runs the SAME hedge / filler /
        # coverage / conclusion checks as English, against the detected
        # locale's dictionary. We surface which locale resolved so the
        # dashboard + reviewer review_notes show which vocabulary
        # enforced quality. severity="info" so it NEVER poisons
        # ``passed`` (only "error"-severity issues block). This replaces
        # the legacy advisory ``quality_gate_locale_unsupported`` code
        # — that skip-checks path is gone; non-English is fully enforced.
        issues.append(QualityIssue(
            code="quality_gate_locale_resolved",
            message=(
                f"Detected locale '{locale_tag}'; quality checks "
                f"(hedge-verb, filler, conclusion-hedge) ran against the "
                f"'{locale_tag}' dictionary rather than English."
            ),
            severity="info",
        ))

    _locale_hedge_verbs = getattr(
        locale_mod, "HEDGE_VERBS", _HEDGE_VERBS,
    )
    _locale_conclusion_hedges = getattr(
        locale_mod, "CONCLUSION_HEDGE_WORDS", _CONCLUSION_HEDGE_WORDS,
    )

    # 5. Provenance coverage (≥ 2 numeric claims trigger) ------------------
    # The numeric-claim regex is locale-agnostic (digits + units, no
    # natural-language vocabulary). It runs identically across all
    # supported locales.
    numeric_claims = _count_numeric_claims(full_text)
    if numeric_claims >= _NUMERIC_CLAIM_MIN:
        try:
            from cyrenza.config import get_settings
            from cyrenza.tools.artifact_synthesis.provenance import (
                NUMERIC_CLAIM_RE,
                provenance_coverage,
            )
        except ImportError as exc:
            _record_gate_exception("import")
            raise QualityGateError(
                "Provenance module import failed"
            ) from exc
        try:
            min_cov = float(
                getattr(
                    get_settings(),
                    "artifact_provenance_coverage_min", 0.80,
                )
            )
            prov_cov = provenance_coverage(full_text)
        # rationale: quality gate internal guard; ultimate fallback is to accept with warnings rather than fail the turn
        except Exception as exc:
            _record_gate_exception("coverage")
            raise QualityGateError(
                "Provenance coverage computation failed"
            ) from exc

        if prov_cov < min_cov:
            try:
                from cyrenza.tools.artifact_synthesis.provenance import (
                    MARKER_REGISTRY,
                )
                _starts: list[int] = []
                for _marker_type in MARKER_REGISTRY:
                    _starts.extend(
                        m.start()
                        for m in _marker_type.regex.finditer(full_text)
                    )
                marker_starts = sorted(_starts)
                uncited: list[str] = []
                for cm in NUMERIC_CLAIM_RE.finditer(full_text):
                    end = cm.end()
                    near = next(
                        (p for p in marker_starts if 0 <= p - end <= 80),
                        None,
                    )
                    if near is None:
                        uncited.append(cm.group(0))
            # rationale: quality gate internal guard; ultimate fallback is to accept with warnings rather than fail the turn
            except Exception as exc:
                _record_gate_exception("parse")
                raise QualityGateError(
                    "Uncited-claim extraction failed"
                ) from exc

            preview = ", ".join(uncited[:6])
            issues.append(QualityIssue(
                code="provenance_coverage_low",
                message=(
                    f"Provenance coverage {prov_cov:.0%} is below the "
                    f"required {min_cov:.0%}. Add a citation marker "
                    "immediately after each uncited claim. "
                    f"Uncited: {preview}."
                ),
            ))
            score -= 0.20
            try:
                from cyrenza.observability.metrics import (
                    record_artifact_provenance_coverage_gated,
                )
                record_artifact_provenance_coverage_gated()
            # rationale: quality gate internal guard; ultimate fallback is to accept with warnings rather than fail the turn
            except Exception:
                pass

    # 6. Hedge-verb uncited density ----------------------------------------
    # Phase B (2026-05-15) — per-locale hedge-verb set. Non-English
    # locales (de / fr / es / pt / ja / zh) now get the same uncited-
    # density treatment as English using the locale's HEDGE_VERBS.
    uncited_density = _hedge_verb_uncited_density(
        full_text, hedge_verbs=_locale_hedge_verbs,
    )
    if uncited_density > gate_thresholds.hedge_uncited_density_max:
        issues.append(QualityIssue(
            code="claim_uncited",
            message=(
                f"{uncited_density:.0%} of factual-assertion sentences "
                "lack a citation. Add [PROV:...] / [WEB:...] / "
                "[FACT:...] or an [ESTIMATE] / [ASSUMPTION] / "
                "[UNVERIFIED] flag for each hedge-verb claim."
            ),
        ))
        score -= 0.2

    # 7. Per-industry filler rate ------------------------------------------
    # Phase B (2026-05-15) — per-locale filler patterns. English keeps
    # the industry exclusion logic (legal / insurance lawyers say
    # "as stated above" professionally); other locales use their
    # locale module's full FILLER_PATTERNS without industry filtering.
    industry = (getattr(spec, "domain", "") or "").lower()
    _filler_patterns = _filler_patterns_for_locale(locale_mod, industry)
    hits, filler_rate = _filler_hit_rate_per_1000(
        full_text, industry, patterns=_filler_patterns,
    )
    if filler_rate > gate_thresholds.filler_rate_per_1000_max:
        issues.append(QualityIssue(
            code="filler_density",
            message=(
                f"Filler density {filler_rate:.1f} per 1000 words "
                f"({hits} hits) exceeds the professional-register "
                f"ceiling. Strip phrases like 'it is important to "
                f"note' / 'needless to say' / 'at the end of the day'."
            ),
        ))
        score -= 0.1

    # 8. No empty sections --------------------------------------------------
    empty = [s.heading for s in result.sections if s.word_count() < 20]
    if empty:
        issues.append(QualityIssue(
            code="empty_sections",
            message=(
                f"These sections are effectively empty: "
                f"{', '.join(empty)}."
            ),
        ))
        score -= 0.1

    # 9. Capability 2 — hedging density in CONCLUSION sections (SHADOW MODE).
    #
    # Counts modal / epistemic hedges ("might", "could", "perhaps",
    # "possibly", "seems", "appears", "arguably", "potentially",
    # "somewhat") inside Recommendation / Decision / Conclusion
    # sections. Pure observability today — records a metric + logs
    # a warn when density > 35%. Flip to ``issues.append`` after the
    # 2-week observation window documented on this check's plan
    # entry so tenants can first review "would have failed" counts
    # on the admin dashboard before the gate starts rejecting.
    # Phase B (2026-05-15) — per-locale conclusion-hedge vocabulary.
    hedge_density = _conclusion_hedge_density(
        result, hedge_words=_locale_conclusion_hedges,
    )
    if hedge_density > _CONCLUSION_HEDGE_DENSITY_WARN:
        try:
            from cyrenza.observability.metrics import (
                record_artifact_conclusion_hedge_shadow,
            )
            record_artifact_conclusion_hedge_shadow(density=hedge_density)
        # rationale: quality gate internal guard; ultimate fallback is to accept with warnings rather than fail the turn
        except Exception:
            pass
        logger.warning(
            "conclusion_hedge_density_shadow",
            density=round(hedge_density, 3),
            threshold=_CONCLUSION_HEDGE_DENSITY_WARN,
            artifact_type=spec.artifact_type,
        )

    score = max(0.0, min(1.0, score))
    errors_present = any(i.severity == "error" for i in issues)
    passed = not errors_present

    return QualityReport(
        passed=passed,
        score=score,
        issues=issues,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


# PR4.E4 — language-detection heuristic.
#
# We don't pull in ``langdetect`` (extra dep + slow on long docs).
# Two fast signals on the first ~500 chars:
#   1. ASCII ratio — Latin-derived languages are nearly all ASCII.
#      Below 0.85 strongly suggests CJK / Cyrillic / Arabic / etc.
#   2. English stop-word density — a real English document hits at
#      least one of the most common stop-words every ~30 words. A
#      French / Spanish / German document usually does not.
# Either signal failing flips us to non-English. Designed for
# precision (don't false-positive on English with code blocks or
# numeric tables) at the cost of recall (some Latin-script
# non-English documents may slip through; the issue list will then
# show the relevant English-only checks vacuously passing — same as
# pre-fix, no worse).
_ENGLISH_STOPWORDS = frozenset({
    "the", "and", "of", "to", "in", "is", "that", "for", "on",
    "with", "as", "this", "by", "are", "it", "be", "an", "or",
    "from", "at", "we", "have", "has", "but", "not", "their",
})


def _looks_non_english(text: str) -> bool:
    if not text:
        return False
    sample = text[:500]
    if not sample.strip():
        return False
    # Signal 1 — ASCII ratio.
    letters = [c for c in sample if c.isalpha()]
    if letters:
        ascii_ratio = sum(1 for c in letters if c.isascii()) / len(letters)
        if ascii_ratio < 0.85:
            return True
    # Signal 2 — English stop-word density.
    words = re.findall(r"[A-Za-z]+", sample.lower())
    if len(words) < 20:
        # Too short to judge; assume English so we don't false-flag
        # very short artifacts.
        return False
    hits = sum(1 for w in words if w in _ENGLISH_STOPWORDS)
    return hits == 0


def _count_words(text: str) -> int:
    return len([w for w in (text or "").split() if w.strip()])


def _count_numeric_claims(text: str) -> int:
    return len(_NUMERIC_CLAIM.findall(text or ""))
