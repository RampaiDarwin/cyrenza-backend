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


# Numeric-claim regex — any number we might want sourced. Deliberately crude.
# Percentages, currency, multiples (3.5x), large counts, dates.
_NUMERIC_CLAIM = re.compile(
    r"(?:\$|€|£|R\s?)\s?\d[\d,]*(?:\.\d+)?"
    r"|\d+(?:\.\d+)?\s?(?:%|bps|bp|x|×|million|billion|M|B|m|bn)"
    r"|\b\d{4}\b"  # years
    r"|\b\d{1,3}(?:,\d{3})+(?:\.\d+)?\b"  # thousands-separated
)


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
    """Fuzzy heading match tolerant of slight wording drift."""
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
    # PROV is the only citation format. Numeric claims without a paired
    # ``[PROV:chunk_id:source_file_id:page]`` marker within 80 chars
    # count as uncited. Gate triggers at 4+ numeric claims so trivial
    # documents aren't penalised for having no cites worth gating.
    #
    # Remediation A5 — the whole branch used to be wrapped in
    # ``try/except Exception: pass``, which turned a broken import or
    # parser into a silent free pass with prov_cov=1.0 implicit. Each
    # subsection below now attributes its failure stage to a counter
    # label and re-raises as :class:`QualityGateError` so the engine
    # attributes the run to a real failure rather than shipping.
    full_text = "\n\n".join(s.body for s in result.sections)
    numeric_claims = _count_numeric_claims(full_text)
    if numeric_claims >= 4:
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
                    WEB_RE,
                )
                marker_starts = sorted(
                    [m.start() for m in PROV_RE.finditer(full_text)]
                    + [m.start() for m in WEB_RE.finditer(full_text)]
                )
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

    return QualityReport(
        passed=not errors_present,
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
