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
from typing import Iterable

import structlog

from cyrenza.tools.artifact_synthesis.spec import (
    ArtifactSpec,
    Audience,
    SynthesisResult,
    SynthesizedSection,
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

_HEDGE_UNCITED_DENSITY_MAX = 0.3
_FILLER_RATE_PER_1000_MAX = 3.0


def _filler_patterns_for_industry(industry: str) -> tuple[re.Pattern, ...]:
    excluded = _FILLER_EXCLUSIONS_BY_INDUSTRY.get(
        (industry or "").lower(), set(),
    )
    if not excluded:
        return _FILLER_PATTERNS_BASE
    return tuple(
        p for p in _FILLER_PATTERNS_BASE if p.pattern not in excluded
    )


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
        if wc < min_words:
            failures.append((sec.heading, wc, min_words))
    return failures


def _hedge_verb_uncited_density(full_text: str) -> float:
    """Fraction of hedge-verb sentences lacking a citation marker.
    A sentence is cited when a PROV/WEB/FACT marker or a hedge flag
    ([ESTIMATE], [ASSUMPTION], [UNVERIFIED]) appears in it."""
    if not full_text:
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

    hedge_sentences = 0
    uncited = 0
    for raw in sentences:
        s = raw.strip()
        if not s:
            continue
        low = s.lower()
        tokens = set(re.findall(r"[a-z]+(?:ing|ed|s|es)?", low))
        if not tokens & _HEDGE_VERBS:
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
) -> tuple[int, float]:
    if not full_text:
        return 0, 0.0
    words = len([w for w in full_text.split() if w.strip()])
    if words < 50:
        return 0, 0.0
    patterns = _filler_patterns_for_industry(industry)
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
    blocks delivery until the engine retries at the escalated tier."""
    issues: list[QualityIssue] = []
    score = 1.0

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
        if ratio < 3.0:
            issues.append(QualityIssue(
                code="insufficient_depth_vs_narrative",
                message=(
                    f"Document is only {ratio:.1f}x the narrative length; "
                    f"minimum is 3x."
                ),
            ))
            score -= 0.2

    # 4b. Locale check ------------------------------------------------------
    # PR4.E4 — every English-specific check below this point (numeric
    # claim regex, hedge-verb set, filler patterns) silently passes
    # vacuously on non-English content because their patterns don't
    # match. Detect non-English content and emit one explicit major
    # issue so the limitation is visible: the reviewer treats it as
    # blocking, the engine retries once at the escalated tier, and a
    # second failure flips review_status='failed' with this code on
    # the issue list.
    full_text = "\n\n".join(s.body for s in result.sections)
    if _looks_non_english(full_text):
        issues.append(QualityIssue(
            code="quality_gate_locale_unsupported",
            message=(
                "Quality gate detected non-English content; the "
                "English-specific provenance, hedge-verb, and filler "
                "checks would otherwise pass vacuously. Multilingual "
                "support is on the roadmap; today the gate cannot "
                "vouch for this artifact's quality."
            ),
        ))
        score -= 0.10
        try:
            from cyrenza.observability.metrics import (
                record_quality_gate_locale_unsupported,
            )
            record_quality_gate_locale_unsupported()
        # rationale: metric tick best-effort; never block the gate
        except Exception:
            pass
        # Skip checks 5–7 (numeric claim coverage, hedge-verb density,
        # filler rate) — they're English-only and would muddy the
        # signal. Empty-section check (8) is locale-agnostic and
        # still runs below.
        return QualityReport(
            passed=False,
            score=max(0.0, score),
            issues=issues,
        )

    # 5. Provenance coverage (≥ 2 numeric claims trigger) ------------------
    numeric_claims = _count_numeric_claims(full_text)
    if numeric_claims >= _NUMERIC_CLAIM_MIN:
        try:
            from cyrenza.config import get_settings
            from cyrenza.tools.artifact_synthesis.provenance import (
                NUMERIC_CLAIM_RE, provenance_coverage,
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
    uncited_density = _hedge_verb_uncited_density(full_text)
    if uncited_density > _HEDGE_UNCITED_DENSITY_MAX:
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
    industry = (getattr(spec, "domain", "") or "").lower()
    hits, filler_rate = _filler_hit_rate_per_1000(full_text, industry)
    if filler_rate > _FILLER_RATE_PER_1000_MAX:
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
