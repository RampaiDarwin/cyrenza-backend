"""Quality gate for synthesis output.

Responsibilities:
  1. Confirm every required section is present with the correct heading.
  2. Confirm the document meets the audience-specific minimum word count.
  3. Confirm the document is substantially longer than the narrative (not a
     reformatted copy-paste).
  4. Confirm provenance coverage — at least 80% of numeric claims carry a
     ``[PROV:chunk_id:source_file_id:page]`` marker within 80 chars.

Each check returns a QualityIssue. If ANY required check fails, the gate
returns pass=False and the engine retries once with the failure reasons
in the prompt.

Design:
  * Regex-level heading detection is deliberate. LLMs rarely render section
    titles with perfect case/punctuation parity; we normalize aggressively
    before comparing.
  * The ratio check uses a narrative-vs-artifact floor of 3x. Below that we
    reject as likely copy-paste. Above 3x is acceptable even if the
    narrative is unusually terse.
  * PROV is the only citation format. The old permissive regex gate
    (``[source: ...]`` / ``[CITE]`` / ``[REF]``) is gone — one format,
    one gate, one bar.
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
    """Raised when the quality gate itself fails to evaluate (not when
    the gate evaluated successfully and found issues — that's a
    normal :class:`QualityReport`).

    Remediation A5 — previously the provenance-coverage branch wrapped
    its whole body in a bare ``except Exception: pass`` so any import
    or parser error silently passed the gate with ``prov_cov=1.0``.
    This subclass gives the engine a specific type to attribute the
    failure to and the operator a log line to act on.
    """


def _record_gate_exception(stage: str) -> None:
    """Best-effort counter tick for A5 gate-internal failures.
    ``stage``: import | coverage | parse (see QualityGateError)."""
    try:
        from cyrenza.observability.metrics import (
            record_artifact_provenance_gate_exception,
        )
        record_artifact_provenance_gate_exception(stage=stage)
    except Exception:
        pass


# Numeric-claim regex V1 (Tranche 10). Deliberately crude — currency,
# percentages, multiples (3.5x), thousands-separated, years.
_NUMERIC_CLAIM = re.compile(
    r"(?:\$|€|£|R\s?)\s?\d[\d,]*(?:\.\d+)?"
    r"|\d+(?:\.\d+)?\s?(?:%|bps|bp|x|×|million|billion|M|B|m|bn)"
    r"|\b\d{4}\b"  # years
    r"|\b\d{1,3}(?:,\d{3})+(?:\.\d+)?\b"  # thousands-separated
)


# Remediation Phase 4 (B5) — expanded numeric-claim regex.
#
# V1 missed bare integers that a human reader would obviously treat
# as a numeric claim (e.g. "50 employees", "across 12 markets",
# "100 basis points" when the suffix is the full word). The V2
# pattern keeps every V1 shape and adds:
#
#   * currency / percent / multiple / thousands-separated    — unchanged
#   * bare integer immediately followed by a domain-context noun
#     (employees, customers, markets, countries, jurisdictions,
#     deals, transactions, regions, branches, offices, properties,
#     basis points spelled out, years spelled out)
#   * leading currency letter only (eg. "R500" with no space)
#
# Examples V1 missed and V2 catches:
#   "50 employees"            -> V2 counts
#   "across 12 markets"       -> V2 counts
#   "100 basis points"        -> V2 counts
#   "3 jurisdictions"         -> V2 counts
#
# Examples BOTH match (and must continue to match — regression list):
#   "5%", "$4.2M", "8x EBITDA", "1,234,567", "2024" (year)
#
# Rollout: V2 runs in shadow mode alongside V1 until the diff
# counter shows parity; V1 gets deleted in the Phase 4 sunset PR.
_NUMERIC_CLAIM_V2_CONTEXT_NOUNS = (
    r"employees|customers|users|clients|markets|countries|"
    r"jurisdictions|deals|transactions|regions|branches|offices|"
    r"properties|units|bedrooms|bathrooms|projects|patents|"
    r"basis\s+points|percentage\s+points|years|months|days|"
    r"quarters|weeks"
)
_NUMERIC_CLAIM_V2 = re.compile(
    # Original V1 shapes — currency + unit suffixes + year + thousands.
    r"(?:\$|€|£|R\s?)\s?\d[\d,]*(?:\.\d+)?"
    r"|\d+(?:\.\d+)?\s?(?:%|bps|bp|x|×|million|billion|M|B|m|bn)"
    r"|\b\d{4}\b"
    r"|\b\d{1,3}(?:,\d{3})+(?:\.\d+)?\b"
    # V2 additions — bare integer + domain-context noun.
    r"|\b\d+(?:\.\d+)?\s+(?:" + _NUMERIC_CLAIM_V2_CONTEXT_NOUNS + r")\b",
    re.IGNORECASE,
)


# Remediation Phase 4 (B5) — minimum-numeric-claim threshold.
#
# V1 short-circuited the provenance-coverage gate when
# numeric_claims < 4 (i.e. documents with 3 numbers skipped
# enforcement entirely). V2 lowers to 2 — a CMA that cites two
# comparables without a PROV marker is still a trust failure.
# Below the threshold the gate vacuously passes (no numeric claims
# to gate).
_NUMERIC_CLAIM_MIN_V1 = 4
_NUMERIC_CLAIM_MIN_V2 = 2


@dataclass
class QualityIssue:
    code: str
    message: str
    severity: str = "error"  # "error" blocks; "warning" is logged but permitted


@dataclass
class QualityReport:
    passed: bool
    score: float                           # 0.0 - 1.0
    issues: list[QualityIssue] = field(default_factory=list)

    def error_messages(self) -> list[str]:
        return [i.message for i in self.issues if i.severity == "error"]


def _normalize(heading: str) -> str:
    """Reduce heading to a comparable form — lower, alphanumeric + single
    spaces. Collapses runs of whitespace so 'Risks & Mitigants' and 'Risks
    and Mitigants' compare cleanly after the ampersand is stripped."""
    stripped = re.sub(r"[^a-z0-9 ]+", " ", heading.lower())
    return re.sub(r"\s+", " ", stripped).strip()


def _headings_match(expected: str, actual: str) -> bool:
    """Fuzzy heading match V1 tolerant of slight wording drift.

    The substring-containment fallback (``e in a or a in e``) at the
    end of this function is the B4 evasion surface the Phase 4
    remediation tightens. See :func:`_headings_match_v2` for the
    replacement; V1 stays here during the shadow-diff rollout.
    """
    e = _normalize(expected)
    a = _normalize(actual)
    if not e or not a:
        return False
    if e == a:
        return True
    # Model sometimes drops trailing article words ("Risks & Mitigants" vs "Risks and Mitigants")
    # Normalize ampersands and "and"
    e2 = e.replace(" and ", " ").replace(" & ", " ")
    a2 = a.replace(" and ", " ").replace(" & ", " ")
    if e2 == a2:
        return True
    # Tolerate the model prefixing with a section number
    a3 = re.sub(r"^\d+[\.\)]\s*", "", a).strip()
    if e == a3:
        return True
    # Substring containment tolerates small embellishments
    if e in a or a in e:
        return True
    return False


# Remediation Phase 4 (B4) — tighter heading match.
#
# V1 accepted "Key Findings & Recommendations" as a match for the
# required heading "Key" because the substring fallback said "e in a".
# That made every required heading trivially evadable by prefixing
# it onto a longer name. V2 replaces the substring fallback with:
#
#   * token-set Jaccard similarity >= 0.8, OR
#   * Levenshtein ratio (SequenceMatcher) >= 0.85
#
# Both operate on the _normalize()-cleaned strings. Token-set handles
# reordering ("Risks and Mitigants" <=> "Mitigants and Risks"); the
# ratio handles single-word additions / drops that token-set would
# reject when the heading has few tokens.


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
    """Levenshtein-style similarity via difflib (no external dep)."""
    from difflib import SequenceMatcher
    return SequenceMatcher(None, a, b).ratio()


def _headings_match_v2(
    expected: str, actual: str,
    *,
    jaccard_floor: float = 0.8,
    ratio_floor: float = 0.85,
) -> bool:
    """Stricter heading match — exact, ampersand-normalised, numeric-
    prefix-stripped, OR fuzzy (Jaccard >= 0.8 / ratio >= 0.85).
    Substring containment is gone.
    """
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
    # Fuzzy — token-set Jaccard OR character-sequence ratio.
    if _jaccard(_token_set(e2), _token_set(a2)) >= jaccard_floor:
        return True
    if _ratio(e, a) >= ratio_floor:
        return True
    return False


def evaluate(
    result: SynthesisResult,
    spec: ArtifactSpec,
) -> QualityReport:
    """Score a synthesis result. Returns QualityReport with pass/fail and
    detailed issues. The engine uses the issue messages when retrying."""
    issues: list[QualityIssue] = []
    score = 1.0

    # --- 1. Required sections present --------------------------------------
    # Phase 7 Stage 4: use the pre-resolved per-tenant template when set;
    # fall back to the base registry via required_headings().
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

    # --- 2. Word count meets audience floor --------------------------------
    total_words = result.total_words()
    min_words = Audience.MIN_WORDS.get(spec.audience, 2000)
    if total_words < min_words:
        issues.append(QualityIssue(
            code="below_word_floor",
            message=(
                f"Document is {total_words} words; {spec.audience} audience "
                f"requires at least {min_words}. Expand thin sections — "
                f"the findings support more depth."
            ),
        ))
        score -= 0.25

    # --- 3. Ratio vs. narrative (anti copy-paste) --------------------------
    narrative_words = _count_words(spec.narrative)
    if narrative_words >= 50:  # only meaningful when there IS a narrative
        ratio = total_words / max(1, narrative_words)
        if ratio < 3.0:
            issues.append(QualityIssue(
                code="insufficient_depth_vs_narrative",
                message=(
                    f"Document is only {ratio:.1f}x the narrative length; minimum is 3x. "
                    f"The artifact must be substantially deeper than the chat analysis. "
                    f"Add methodology, appendix detail, and expanded reasoning."
                ),
            ))
            score -= 0.2

    # --- 4. Provenance coverage (single citation gate) --------------------
    # PROV + WEB are the citation formats. Numeric claims without a paired
    # ``[PROV:chunk_id:source_file_id:page]`` or
    # ``[WEB:url_hash:domain:YYYY-MM-DD]`` marker within 80 chars count as
    # uncited. Gate triggers at the configured minimum so trivial
    # documents aren't penalised.
    #
    # Remediation A5 — the whole branch used to be wrapped in
    # ``try/except Exception: pass``, which turned a broken import or
    # parser into a silent free pass with prov_cov=1.0 implicit. Each
    # subsection below now attributes its failure stage to a counter
    # label and re-raises as :class:`QualityGateError` so the engine
    # attributes the run to a real failure rather than shipping.
    full_text = "\n\n".join(s.body for s in result.sections)
    numeric_claims = _count_numeric_claims(full_text)
    if numeric_claims >= _NUMERIC_CLAIM_MIN_V1:
        try:
            from cyrenza.config import get_settings
            from cyrenza.tools.artifact_synthesis.provenance import (
                NUMERIC_CLAIM_RE, PROV_RE, provenance_coverage,
            )
        except ImportError as exc:
            _record_gate_exception("import")
            logger.error(
                "quality_gate_provenance_import_failed",
                error=str(exc)[:200],
            )
            raise QualityGateError(
                "Provenance module import failed"
            ) from exc

        try:
            min_cov = float(
                getattr(get_settings(), "artifact_provenance_coverage_min", 0.80)
            )
            prov_cov = provenance_coverage(full_text)
        except Exception as exc:
            _record_gate_exception("coverage")
            logger.error(
                "quality_gate_provenance_coverage_failed",
                error=str(exc)[:200],
            )
            raise QualityGateError(
                "Provenance coverage computation failed"
            ) from exc

        if prov_cov < min_cov:
            # Find UNCITED claims for the retry hint. Phase 3 — a
            # claim followed by EITHER a [PROV:...] or a [WEB:...]
            # within 80 chars counts as cited; merge both marker
            # position sets so the uncited list matches the coverage
            # calculation above.
            try:
                from cyrenza.tools.artifact_synthesis.provenance import (
                    MARKER_REGISTRY,
                )
                _starts: list[int] = []
                for _marker_type in MARKER_REGISTRY:
                    _starts.extend(
                        m.start() for m in _marker_type.regex.finditer(full_text)
                    )
                marker_starts = sorted(_starts)
                uncited: list[str] = []
                for cm in NUMERIC_CLAIM_RE.finditer(full_text):
                    end = cm.end()
                    near = next(
                        (p for p in marker_starts if 0 <= p - end <= 80), None,
                    )
                    if near is None:
                        uncited.append(cm.group(0))
            except Exception as exc:
                _record_gate_exception("parse")
                logger.error(
                    "quality_gate_provenance_parse_failed",
                    error=str(exc)[:200],
                )
                raise QualityGateError(
                    "Uncited-claim extraction failed"
                ) from exc

            preview = ", ".join(uncited[:6])
            issues.append(QualityIssue(
                code="provenance_coverage_low",
                message=(
                    f"Provenance coverage {prov_cov:.0%} is below the "
                    f"required {min_cov:.0%}. Add a citation marker "
                    "immediately after each uncited claim — "
                    "[PROV:chunk_id:source_file_id:page] for vault "
                    "sources or [WEB:url_hash:domain:YYYY-MM-DD] for "
                    "web_search results. Uncited: "
                    f"{preview}."
                ),
            ))
            score -= 0.20
            try:
                from cyrenza.observability.metrics import (
                    record_artifact_provenance_coverage_gated,
                )
                record_artifact_provenance_coverage_gated()
            except Exception:
                pass

    # --- 5. Heuristic anti-filler (warning only) ---------------------------
    filler_patterns = [
        r"it is important to note",
        r"needless to say",
        r"in conclusion[,\.]",
        r"in summary[,\.]",
        r"at the end of the day",
    ]
    filler_hits = sum(
        len(re.findall(p, full_text, re.IGNORECASE)) for p in filler_patterns
    )
    if filler_hits >= 3:
        issues.append(QualityIssue(
            code="filler_language",
            message=(
                f"Detected {filler_hits} filler phrases. Professional register "
                f"avoids 'it is important to note', 'needless to say', etc."
            ),
            severity="warning",
        ))
        score -= 0.05

    # --- 6. No empty sections ----------------------------------------------
    empty = [s.heading for s in result.sections if s.word_count() < 20]
    if empty:
        issues.append(QualityIssue(
            code="empty_sections",
            message=(
                f"These sections are effectively empty: {', '.join(empty)}. "
                f"Each section must meet its minimum word count."
            ),
        ))
        score -= 0.1

    score = max(0.0, min(1.0, score))
    errors_present = any(i.severity == "error" for i in issues)
    v1_passed = not errors_present

    # Remediation Phase 4 shadow-diff — compute what the V2 gate
    # WOULD have decided and tick the diff counter when it disagrees
    # with V1. Canonical verdict stays V1 for this release; the
    # sunset PR flips to V2 + deletes V1 after the counter confirms
    # parity (low, expected-bounded diff rate).
    try:
        v2_passed = _evaluate_v2_pass(result, spec, full_text)
    except Exception as exc:
        # V2 evaluation failing must never derail the V1 verdict.
        logger.warning(
            "quality_gate_v2_shadow_error",
            error=str(exc)[:200],
        )
        v2_passed = v1_passed
    if v2_passed != v1_passed:
        try:
            from cyrenza.observability.metrics import (
                record_artifact_citation_shadow_diff,
            )
            record_artifact_citation_shadow_diff(stage="quality_gate")
        except Exception:
            pass
        logger.info(
            "quality_gate_v2_diff",
            v1_passed=v1_passed,
            v2_passed=v2_passed,
            artifact_type=spec.artifact_type,
        )

    return QualityReport(
        passed=v1_passed,
        score=score,
        issues=issues,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _count_words(text: str) -> int:
    return len([w for w in (text or "").split() if w.strip()])


def _count_numeric_claims(text: str) -> int:
    return len(_NUMERIC_CLAIM.findall(text or ""))


def _count_numeric_claims_v2(text: str) -> int:
    """Phase 4 B5 expanded counter — see ``_NUMERIC_CLAIM_V2``."""
    return len(_NUMERIC_CLAIM_V2.findall(text or ""))


# ---------------------------------------------------------------------------
# Remediation Phase 4 — V2 shadow evaluator.
#
# _evaluate_v2_pass computes the pass/fail a strict-gate v2 would
# return WITHOUT producing the full QualityReport. Only pass/fail is
# compared against v1 because issue text will differ across versions
# anyway (different regex captures different claims). The sunset PR
# collapses v1 + v2 into one evaluate() after parity is confirmed.
# ---------------------------------------------------------------------------


def _evaluate_v2_pass(
    result: SynthesisResult, spec: ArtifactSpec, full_text: str,
) -> bool:
    """Return True iff the V2 gate would pass this result.

    Only the three rules that V2 actually tightens are re-checked:

      1. Required-section heading match (V2 uses token-set Jaccard
         or Levenshtein ratio instead of substring containment).
      2. Numeric-claim coverage minimum (V2 threshold 2 instead of 4).
      3. Numeric-claim set (V2 regex catches bare-integer + context
         nouns that V1 missed).

    Rules 1, 2, 3 of V1 (word floor, narrative-ratio, empty-section)
    behave identically under V2 — they're V1 issues that V1 already
    catches, so V2 can't newly reject an artifact on those rules.
    """
    # --- Required sections (V2 matcher) --------------------------------
    if spec.resolved_template is not None:
        required = [s.heading for s in spec.resolved_template if s.required]
    else:
        required = required_headings(spec.artifact_type)
    actual_headings = [s.heading for s in result.sections]
    for req in required:
        if not any(_headings_match_v2(req, a) for a in actual_headings):
            return False

    # --- Word floor / narrative ratio / empty sections (V1 parity) -----
    # These rules are identical under V2. If V1 would fail them, V1 has
    # already produced a blocking issue and v1_passed is already False —
    # which means we'd tick the diff only if V2 DOES pass them. Since
    # V2 uses the same logic, V2 fails them too. So: re-check here.
    total_words = result.total_words()
    min_words = Audience.MIN_WORDS.get(spec.audience, 2000)
    if total_words < min_words:
        return False
    narrative_words = _count_words(spec.narrative)
    if narrative_words >= 50:
        ratio = total_words / max(1, narrative_words)
        if ratio < 3.0:
            return False
    if any(s.word_count() < 20 for s in result.sections):
        return False

    # --- Provenance coverage (V2 regex + lower threshold) --------------
    numeric_claims_v2 = _count_numeric_claims_v2(full_text)
    if numeric_claims_v2 >= _NUMERIC_CLAIM_MIN_V2:
        try:
            from cyrenza.config import get_settings
            from cyrenza.tools.artifact_synthesis.provenance import (
                provenance_coverage,
            )
            min_cov = float(
                getattr(get_settings(), "artifact_provenance_coverage_min", 0.80)
            )
            prov_cov = provenance_coverage(full_text)
        except Exception:
            # V2 shadow must never break V1. Treat errors as V2 pass
            # so the diff counter doesn't spuriously tick.
            return True
        if prov_cov < min_cov:
            return False
    return True
