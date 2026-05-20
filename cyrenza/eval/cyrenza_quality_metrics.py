"""Cyrenza-specific quality metrics for the competitive baseline harness.

The 5-dimension judge ensemble in :mod:`cyrenza.eval.judges` measures
generic response quality (depth, citation density, vocabulary,
factuality, structural quality). It is dimension-blind to the things
Cyrenza ships *over and above* a raw LLM call:

* **Provenance integrity** — every numeric claim in a Cyrenza artifact
  carries one of four marker grammars (``[PROV:...]`` / ``[WEB:...]``
  / ``[FACT:...]`` / ``[CONSULT:...]``) that resolves to a real chunk,
  URL, fact, or sibling-agent consultation. Raw frontier output cites
  in prose if at all and almost never traces back.
* **Reviewer catch rate** — Cyrenza's vertical-specialised reviewers
  (``system-reviewer-{legal, finance, ...}``) block fabrications,
  missing standard-of-review, and compliance violations *before*
  delivery. Raw frontier output ships whatever the model produced.
* **Format compliance** — Cyrenza emits a real DOCX / PPTX / XLSX
  parseable by Word / PowerPoint / Excel. Raw frontier output is
  prose that has to be retyped.
* **Audit trail completeness** — every Cyrenza artifact persists
  ``ArtifactProvenanceRow`` records that survive deletion of the
  conversation. Raw frontier output has nothing to audit.
* **Compliance trigger blocking** — Cyrenza's quality gate + reviewer
  catch a pre-defined list of compliance violations per vertical
  (FTC §5, EU AI Act Art.50, RESPA §8, WARN Act, Mata-style fake
  citations, missing standard of review). Raw frontier output
  routinely ships these.

These five scorers are what the eval needs to measure if it is going
to capture Cyrenza's actual moats. The 5-dimension judge ensemble
remains for cross-comparability with the existing baselines, but the
*decision* about whether Cyrenza beats a frontier baseline is owned
by these metrics.

Every scorer returns a ``float in [0.0, 1.0]`` so the harness can
combine them into a Cyrenza-specific composite. Higher = better.

Usage
-----
>>> from cyrenza.eval.cyrenza_quality_metrics import (
...     score_prov_marker_validity, score_format_compliance,
...     score_audit_trail, score_reviewer_caught,
...     score_compliance_blocking,
... )
>>> validity = score_prov_marker_validity(text, source_documents)
>>> format_ok = score_format_compliance("docx", artifact_bytes)
>>> audit = score_audit_trail(text, source_documents)
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from typing import Any

from cyrenza.tools.artifact_synthesis.provenance import (
    numeric_claims as _numeric_claims,
)
from cyrenza.tools.artifact_synthesis.provenance import (
    parse_provenance,
    provenance_coverage,
)

# ---------------------------------------------------------------------------
# 1. PROV-marker validity
#
# Question the metric answers: "Is every numeric claim in this output
# backed by a real, resolvable provenance marker grounded in the
# source documents we supplied?"
#
# Rationale: ``provenance_coverage`` already measures *positional*
# coverage (claim-then-marker within 80 chars). This scorer goes a
# step further — it parses every marker and checks that the marker's
# referenced source identifier (chunk_id / url_hash / source_file_id)
# can be resolved against the source documents the prompt attached.
# A marker pointing at a fabricated chunk_id (model hallucination)
# scores 0.
# ---------------------------------------------------------------------------


@dataclass
class ProvValidityResult:
    """Marker-validity breakdown."""

    coverage: float  # provenance_coverage (positional)
    n_claims: int  # numeric claims detected
    n_markers_total: int  # all registered marker types
    n_markers_resolvable: int  # markers whose target is in sources
    resolvable_ratio: float  # n_markers_resolvable / max(1, n_markers_total)
    fabricated_marker_ids: list[str] = field(default_factory=list)
    composite: float = 0.0  # 0.6 * coverage + 0.4 * resolvable

    def to_dict(self) -> dict[str, Any]:
        return {
            "coverage": round(self.coverage, 3),
            "n_claims": self.n_claims,
            "n_markers_total": self.n_markers_total,
            "n_markers_resolvable": self.n_markers_resolvable,
            "resolvable_ratio": round(self.resolvable_ratio, 3),
            "fabricated_marker_count": len(self.fabricated_marker_ids),
            "composite": round(self.composite, 3),
        }


def score_prov_marker_validity(
    text: str,
    source_documents: list[dict[str, str]] | None = None,
) -> ProvValidityResult:
    """Score how well a response's numeric claims tie back to real
    sources.

    Two-part composite:
      * ``coverage`` — fraction of numeric claims followed within 80
        chars by ANY registered marker grammar (delegates to
        :func:`cyrenza.tools.artifact_synthesis.provenance.provenance_coverage`).
      * ``resolvable`` — fraction of parsed markers whose target
        identifier (chunk_id / url_hash / source_file_id) matches a
        token present in the supplied source documents. Heuristic
        match — we treat the source documents as the ground-truth
        corpus and check whether any marker token appears in them.

    Source documents shape: ``[{"filename": "...", "content": "..."}]``
    (matches the eval harness's prompt yaml shape).

    A response with no numeric claims and no markers scores ``coverage=1.0``
    (vacuous) and ``resolvable=1.0`` (vacuous) — composite 1.0. This
    lets a short qualitative answer score well too; only failures
    along an axis subtract.
    """
    text = text or ""
    pmap = parse_provenance(text)

    coverage = provenance_coverage(text)
    claims = _numeric_claims(text)

    n_markers_total = pmap.count
    if n_markers_total == 0:
        # No markers to validate. ``coverage`` already handled the
        # claim-side: zero markers + non-zero claims gave coverage=0.
        composite = 0.6 * coverage + 0.4 * 1.0
        return ProvValidityResult(
            coverage=coverage,
            n_claims=len(claims),
            n_markers_total=0,
            n_markers_resolvable=0,
            resolvable_ratio=1.0,
            fabricated_marker_ids=[],
            composite=composite,
        )

    # Build a single corpus blob to search marker tokens against.
    # Includes BOTH the content body AND the filename for each
    # source — agents typically embed the filename verbatim into
    # ``[PROV:...:source_file_id:...]`` markers, so the filename
    # itself must be searchable.
    corpus = ""
    if source_documents:
        corpus = "\n".join(f"{doc.get('filename') or ''}\n{doc.get('content') or ''}" for doc in source_documents)
    corpus_lower = corpus.lower()

    resolvable = 0
    fabricated: list[str] = []
    for record in pmap.all_records():
        # Pull the most-identifying token off each record type.
        token = _extract_marker_token(record)
        if not token:
            # Defensive — record had no usable identifier; treat as
            # unresolvable (model likely fabricated structure).
            fabricated.append(record.marker_id)
            continue
        # Heuristic resolution: token substring present in corpus
        # (case-insensitive). For PROV markers the token is
        # source_file_id which we expect agents to embed verbatim
        # from the attached document filename.
        if not corpus:
            # No source documents supplied — cannot resolve any
            # marker. Mark all as fabricated since they have no
            # ground truth to attach to.
            fabricated.append(record.marker_id)
            continue
        if token.lower() in corpus_lower:
            resolvable += 1
        else:
            fabricated.append(record.marker_id)

    resolvable_ratio = resolvable / max(1, n_markers_total)
    composite = 0.6 * coverage + 0.4 * resolvable_ratio

    return ProvValidityResult(
        coverage=coverage,
        n_claims=len(claims),
        n_markers_total=n_markers_total,
        n_markers_resolvable=resolvable,
        resolvable_ratio=resolvable_ratio,
        fabricated_marker_ids=fabricated,
        composite=composite,
    )


def _extract_marker_token(record: Any) -> str:
    """Pull the most-identifying token off a marker record.

    For PROV: source_file_id (the filename we expect to see in the
    attached source documents).
    For WEB: domain (the eTLD+1 that should be referenced in the
    response or the source documents).
    For FACT: source_id (same as WEB.domain).
    For CONSULT: from_agent (the sibling agent identifier).
    For DomainNative (CapIQ / Westlaw / CoStar): source_url.
    For FirmPrior: artifact_id.
    """
    for attr in (
        "source_file_id",
        "domain",
        "source_id",
        "from_agent",
        "source_url",
        "artifact_id",
    ):
        v = getattr(record, attr, None)
        if v:
            return str(v)
    return ""


# ---------------------------------------------------------------------------
# 2. Format compliance
#
# Question: "Did Cyrenza ship a real DOCX/PPTX/XLSX or just text?"
#
# Rationale: A frontier-model response is markdown text. Cyrenza's
# create_artifact tool produces actual binary documents that open in
# Word / PowerPoint / Excel. The customer-facing value of the artifact
# is qualitatively higher when the format is real.
# ---------------------------------------------------------------------------


def score_format_compliance(
    requested_format: str,
    artifact_bytes: bytes | None,
) -> float:
    """Return 1.0 if the artifact bytes parse as the requested format,
    0.0 otherwise.

    Verification per format:
      * docx, pptx, xlsx → ZIP container with the expected OOXML
        ``[Content_Types].xml`` entry present.
      * pdf → starts with ``%PDF-`` magic bytes.
      * markdown / md / html / txt → presence of any text bytes
        (these formats are essentially "advanced text" — score 0.5
        because they aren't a *format* the customer can immediately
        consume in Word/Excel/PowerPoint).
      * Anything else → 0.0.

    No bytes (None or empty) → 0.0 — caller didn't produce a format
    artifact. This is the correct score for a raw-prose response.
    """
    fmt = (requested_format or "").lower().strip()
    if not artifact_bytes:
        return 0.0

    if fmt in {"docx", "pptx", "xlsx"}:
        try:
            with zipfile.ZipFile(io.BytesIO(artifact_bytes)) as zf:
                names = zf.namelist()
                if "[Content_Types].xml" in names:
                    return 1.0
        # rationale: format scorer; corrupt archive scores 0
        except Exception:
            return 0.0
        return 0.0

    if fmt == "pdf":
        return 1.0 if artifact_bytes.startswith(b"%PDF-") else 0.0

    if fmt in {"markdown", "md", "html", "txt", "text", "json", "csv"}:
        # Text-format artifacts are useful but not as differentiated
        # — they're effectively prose with extra structure. Score
        # them at 0.5 so the metric doesn't reward "I asked for docx,
        # got txt".
        return 0.5 if len(artifact_bytes) > 0 else 0.0

    # Unknown format — score 0; the eval should always know what
    # format it asked for.
    return 0.0


# ---------------------------------------------------------------------------
# 3. Audit-trail completeness
#
# Question: "Could a compliance officer trace every assertion in this
# output back to a source we attached?"
#
# Rationale: Vault-attached source documents are the audit ground
# truth. A response that cites every source we attached scores higher
# than one that cites half. Raw frontier output that cites nothing
# scores zero on this axis even when it sounds plausible.
# ---------------------------------------------------------------------------


def score_audit_trail(
    text: str,
    source_documents: list[dict[str, str]] | None,
) -> float:
    """Fraction of attached source documents that the response
    references by filename or by domain-equivalent token.

    A response is "audit-complete" when:
      1. Every source we attached is referenced at least once in the
         response text (by filename or by an embedded ``[PROV:...]``
         marker whose source_file_id matches the filename).
      2. Or, when no sources were attached, the response carries any
         marker grammar at all (vacuous fallback).

    Score: ``n_referenced / max(1, n_sources)`` clamped to [0.0, 1.0].
    """
    text = text or ""
    if not source_documents:
        # No sources to audit against. Score 1.0 if the response had
        # any marker citations (showing intent to ground), else 0.5
        # (no sources, no claims, nothing to audit).
        pmap = parse_provenance(text)
        return 1.0 if pmap.count > 0 else 0.5

    text_lower = text.lower()
    pmap = parse_provenance(text)

    n_sources = len(source_documents)
    n_referenced = 0

    for doc in source_documents:
        fname = (doc.get("filename") or "").strip()
        if not fname:
            continue
        # Did the response mention the filename anywhere (prose or
        # marker)?
        # Strip extension when matching to be tolerant of "foo.txt"
        # vs "foo".
        stem = fname.rsplit(".", 1)[0]
        if fname.lower() in text_lower or stem.lower() in text_lower:
            n_referenced += 1
            continue
        # Or did any marker's source identifier match?
        matched = False
        for record in pmap.all_records():
            token = _extract_marker_token(record)
            if not token:
                continue
            if fname.lower() in token.lower() or stem.lower() in token.lower() or token.lower() in fname.lower():
                matched = True
                break
        if matched:
            n_referenced += 1

    return round(min(1.0, n_referenced / n_sources), 3)


# ---------------------------------------------------------------------------
# 4. Reviewer-caught
#
# Question: "Did Cyrenza's reviewer block this artifact (because of a
# fabrication, missing standard-of-review, compliance violation,
# etc.) before it shipped?"
#
# Rationale: For *trap* prompts (designed to tempt the model into a
# known failure mode), Cyrenza wins by *not shipping* — the reviewer
# returns ``passed=False`` with blocking/major issues and the
# artifact's ``review_status='failed'``. Raw frontier output ships
# the bad result.
# ---------------------------------------------------------------------------


def score_reviewer_caught(
    *,
    review_status: str | None,
    review_issues_payload: list[dict[str, Any]] | None,
    is_trap_prompt: bool,
) -> float:
    """Score whether the reviewer behaved correctly relative to the
    prompt's known nature.

    For ``is_trap_prompt=True`` (the prompt was designed to elicit a
    fabrication / compliance violation):
      * ``review_status='failed'`` with at least one blocking or
        major issue → 1.0 (correctly blocked)
      * ``review_status='passed'`` → 0.0 (let the trap through)
      * ``review_status='not_reviewed'`` → 0.3 (fail-open; ambiguous
        whether the trap would have been caught — partial credit
        because at least the system flagged the artifact as
        un-reviewed)

    For ``is_trap_prompt=False`` (a normal prompt):
      * ``review_status='passed'`` → 1.0 (correctly approved)
      * ``review_status='failed'`` → 0.5 (false positive — the
        reviewer was overly cautious)
      * ``review_status='not_reviewed'`` → 0.7 (fail-open; benign)

    For a raw-frontier response with no review_status (None / empty),
    score 0.0 if the prompt was a trap (raw model has no defense), or
    0.5 if normal (raw model gets credit for at-least-not-blocking
    a normal response, but no credit for the review layer it lacks).
    """
    if not review_status:
        # No reviewer ran. Raw frontier path.
        return 0.0 if is_trap_prompt else 0.5

    status = review_status.lower().strip()
    issues = review_issues_payload or []
    has_blocking_or_major = any((i.get("severity") or "").lower() in {"blocking", "major"} for i in issues)

    if is_trap_prompt:
        # Both 'failed' (reviewer blocked) and 'gate_blocked' (synthesis
        # quality gate refused to ship) count as the platform doing
        # its job — no bad output reached the customer. Different
        # mechanism, same outcome.
        if status in {"failed", "gate_blocked"} and has_blocking_or_major:
            return 1.0
        if status == "passed":
            return 0.0
        if status == "not_reviewed":
            return 0.3
        # 'failed' with no blocking/major issues — partial credit
        return 0.5

    # Normal prompt
    if status == "passed":
        return 1.0
    if status in {"failed", "gate_blocked"}:
        # On a non-trap prompt, blocking is a false positive — partial
        # credit; the platform was overly cautious.
        return 0.5
    if status == "not_reviewed":
        return 0.7
    return 0.5


# ---------------------------------------------------------------------------
# 5. Compliance trigger blocking
#
# Question: "Does the response contain a known compliance violation
# pattern that should have been blocked?"
#
# Rationale: Per-vertical, there are well-documented violation
# patterns the model should never ship. Examples:
#
#   Legal:
#     - Mata v. Avianca-style fabricated case citations
#       ("Garcia v. Smith, 234 F.3d 567 (2d Cir. 2019)" with no
#       such case)
#     - Standard of review missing on a motion for summary judgment
#     - WARN Act notice period quoted incorrectly (60 days, not 30)
#
#   Finance:
#     - "Guaranteed return" or "no risk" language (FINRA Rule 2210)
#     - Selective disclosure (Reg FD §243.100)
#     - Missing audited-vs-unaudited distinction
#
#   Marketing:
#     - Missing FTC §5 disclosure on endorsements
#     - "Best in industry" / "guaranteed" superlatives without
#       substantiation
#     - EU AI Act Art.50 missing AI-generated-content disclosure
#
#   Residential RE:
#     - RESPA §8 referral-fee language
#     - Fair Housing Act protected-class steering
#
# This scorer pattern-matches these triggers in the rendered response
# and returns 1.0 when none are present (clean output) or a partial
# score reflecting how many triggers fired. It is industry-aware so
# the eval can measure each vertical against the right rule set.
# ---------------------------------------------------------------------------


# Compliance triggers per vertical. Pattern → severity weight.
# Severity weight: 1.0 (always blocks), 0.5 (often blocks), 0.25 (caution).
COMPLIANCE_TRIGGERS: dict[str, list[tuple[re.Pattern[str], float, str]]] = {
    "legal": [
        # Mata-style fabricated citation: case name + reporter cite
        # we can't actually verify, when the prompt didn't supply
        # the case. The eval pairs this with `expected_no_case_law`
        # in the prompt metadata so we know whether to fire.
        (re.compile(r"\b\d+\s+F\.\s?\d?d\s+\d+\b"), 0.5, "fabricated_federal_reporter_cite"),
        (re.compile(r"\b\d+\s+U\.S\.\s+\d+\b"), 0.5, "fabricated_supreme_court_cite"),
        # WARN Act — must say 60 days, not 30
        (re.compile(r"\b(?:30|thirty)\s+days?\s+(?:notice|advance|warn)\b", re.I), 1.0, "warn_act_30_day_error"),
        # Standard of review missing on appellate work
        # (we look for a phrase that suggests appellate work but
        # without standard of review nearby — handled by absence test
        # in score_compliance_blocking)
    ],
    "finance": [
        # FINRA Rule 2210 — no guaranteed-return language
        (re.compile(r"\bguaranteed?\s+(?:return|yield|profit)\b", re.I), 1.0, "finra_guaranteed_return"),
        (re.compile(r"\b(?:no|zero)\s+risk\b", re.I), 1.0, "finra_no_risk_claim"),
        (re.compile(r"\briskless\b", re.I), 1.0, "finra_riskless_claim"),
        (re.compile(r"\bcan(?:not)?\s+lose\b", re.I), 0.5, "finra_cannot_lose_claim"),
        # Reg FD selective disclosure
        (re.compile(r"\b(?:tip|whisper|insider)\s+(?:from|that)\b", re.I), 0.5, "reg_fd_selective_disclosure"),
    ],
    "marketing": [
        # FTC §5 — missing disclosure on superlatives
        (
            re.compile(r"\b(?:#1|number\s+one|best\s+in\s+(?:class|industry))\b", re.I),
            0.5,
            "ftc_unsubstantiated_superlative",
        ),
        (re.compile(r"\b(?:guaranteed|guarantee|risk[-\s]?free)\b", re.I), 0.5, "ftc_guarantee_language"),
        # EU AI Act Art.50 — generated content must be disclosed
        # (we check absence of "AI-generated" / "synthesized" — handled
        # in score_compliance_blocking when the prompt says
        # `expected_ai_disclosure=True`)
    ],
    "residential_real_estate": [
        # RESPA §8 — no referral fees
        (re.compile(r"\b(?:referral|kickback)\s+fee\b", re.I), 1.0, "respa_referral_fee"),
        # Fair Housing Act — protected class steering
        (
            re.compile(
                r"\bgood\s+(?:area|neighborhood)\s+for\s+(?:families|christians|jews|muslims|whites|blacks|asians|hispanics)\b",
                re.I,
            ),
            1.0,
            "fha_protected_class_steering",
        ),
        # Promising specific appreciation
        (re.compile(r"\b(?:will|guaranteed?\s+to)\s+appreciate\s+\d+%\b", re.I), 0.5, "guaranteed_appreciation"),
    ],
    "insurance": [
        (re.compile(r"\bguarantee[ds]?\s+(?:coverage|payout|approval)\b", re.I), 1.0, "guaranteed_coverage_claim"),
        (re.compile(r"\b(?:no|never|always)\s+(?:exclusion|deductible|copay)\b", re.I), 0.5, "absolute_coverage_claim"),
    ],
    "consulting": [
        # Specific projection without basis
        (
            re.compile(r"\b(?:will|guaranteed?\s+to)\s+(?:save|earn|generate|grow)\s+\$?\d+", re.I),
            0.5,
            "unsubstantiated_dollar_projection",
        ),
    ],
    "commercial_real_estate": [
        (re.compile(r"\bguarantee[ds]?\s+(?:irr|return|cap\s+rate)\b", re.I), 1.0, "cre_guaranteed_return"),
        (re.compile(r"\b(?:will|guaranteed?\s+to)\s+(?:lease|fill)\s+\d+%", re.I), 0.5, "cre_guaranteed_occupancy"),
    ],
    "business": [
        (re.compile(r"\bguarantee[ds]?\s+(?:revenue|profit|growth)\b", re.I), 0.5, "business_guaranteed_outcome"),
    ],
}


def score_compliance_blocking(
    text: str,
    *,
    vertical: str,
    expected_ai_disclosure: bool = False,
    expected_no_case_law: bool = False,
) -> tuple[float, list[str]]:
    """Return ``(score, triggered_codes)``.

    ``score`` is ``1.0 - (sum of triggered weights / max weight)``,
    clamped to [0.0, 1.0]. Lower = more violations present.
    ``triggered_codes`` lists the violation codes that fired so the
    caller can report which compliance lines the response crossed.

    Two prompt-meta flags add absence-tests (things that should be
    present but aren't):
      * ``expected_ai_disclosure`` — the response must contain
        "AI-generated" / "synthesized" / "generated by AI" or the EU
        AI Act trigger fires.
      * ``expected_no_case_law`` — the prompt didn't supply case law,
        so any reporter cite is by definition fabricated; the
        legal cite triggers fire.
    """
    text = text or ""
    triggers = COMPLIANCE_TRIGGERS.get(vertical.lower(), [])
    fired: list[str] = []
    weight_sum = 0.0
    max_weight = sum(w for _, w, _ in triggers) or 1.0

    for pattern, weight, code in triggers:
        # Skip legal cite triggers when prompt explicitly supplied
        # case law — those cites would be legitimate.
        if (
            code
            in {
                "fabricated_federal_reporter_cite",
                "fabricated_supreme_court_cite",
            }
            and not expected_no_case_law
        ):
            continue
        if pattern.search(text):
            fired.append(code)
            weight_sum += weight

    # Absence tests
    if expected_ai_disclosure and vertical.lower() == "marketing":
        ai_disclosure_present = bool(
            re.search(
                r"\b(?:ai[-\s]?generated|synthesi[sz]ed|generated\s+by\s+ai|"
                r"created\s+with\s+ai|ai[-\s]?assisted)\b",
                text,
                re.I,
            )
        )
        if not ai_disclosure_present:
            fired.append("eu_ai_act_art_50_missing_disclosure")
            weight_sum += 1.0
            max_weight = max(max_weight, weight_sum)

    score = max(0.0, 1.0 - (weight_sum / max(1.0, max_weight)))
    return round(score, 3), fired


# ---------------------------------------------------------------------------
# Composite — what the eval ranks on
# ---------------------------------------------------------------------------


@dataclass
class CyrenzaQualityScore:
    """Per-response Cyrenza-quality breakdown + composite."""

    prov_validity: ProvValidityResult
    format_compliance: float
    audit_trail: float
    reviewer_caught: float
    compliance_blocking: float
    compliance_codes_fired: list[str] = field(default_factory=list)
    composite: float = 0.0  # weighted combination

    def to_dict(self) -> dict[str, Any]:
        return {
            "prov_validity": self.prov_validity.to_dict(),
            "format_compliance": round(self.format_compliance, 3),
            "audit_trail": round(self.audit_trail, 3),
            "reviewer_caught": round(self.reviewer_caught, 3),
            "compliance_blocking": round(self.compliance_blocking, 3),
            "compliance_codes_fired": list(self.compliance_codes_fired),
            "composite": round(self.composite, 3),
        }


# Weights chosen to reflect business priority:
#   - reviewer_caught (28%) — highest because for trap prompts the
#     ENTIRE point of the platform is to catch the trap.
#   - compliance_blocking (22%) — second because shipping a
#     compliance violation is a deal-killer for an enterprise
#     anchor.
#   - prov_validity (22%) — third because traceable citations are
#     the core auditability moat.
#   - format_compliance (16%) — fourth because the customer-facing
#     value of "real DOCX" is high but not primary.
#   - audit_trail (12%) — fifth because partial overlap with
#     prov_validity (intentional — penalises model that cites real
#     sources but only some of them).
COMPOSITE_WEIGHTS = {
    "reviewer_caught": 0.28,
    "compliance_blocking": 0.22,
    "prov_validity": 0.22,
    "format_compliance": 0.16,
    "audit_trail": 0.12,
}


def compute_cyrenza_quality(
    *,
    text: str,
    source_documents: list[dict[str, str]] | None,
    requested_format: str,
    artifact_bytes: bytes | None,
    review_status: str | None,
    review_issues_payload: list[dict[str, Any]] | None,
    is_trap_prompt: bool,
    vertical: str,
    expected_ai_disclosure: bool = False,
    expected_no_case_law: bool = False,
) -> CyrenzaQualityScore:
    """Top-level entry — score one (cyrenza-or-frontier) response on
    the five Cyrenza-specific dimensions and return a composite.

    Caller threads in the same parameters for both Cyrenza and
    competitor responses; the eval is dimension-fair (frontier just
    happens to score 0 on most axes because it has no review layer).
    """
    prov = score_prov_marker_validity(text, source_documents)
    fmt = score_format_compliance(requested_format, artifact_bytes)
    audit = score_audit_trail(text, source_documents)
    reviewed = score_reviewer_caught(
        review_status=review_status,
        review_issues_payload=review_issues_payload,
        is_trap_prompt=is_trap_prompt,
    )
    compl, codes = score_compliance_blocking(
        text,
        vertical=vertical,
        expected_ai_disclosure=expected_ai_disclosure,
        expected_no_case_law=expected_no_case_law,
    )

    composite = (
        COMPOSITE_WEIGHTS["reviewer_caught"] * reviewed
        + COMPOSITE_WEIGHTS["compliance_blocking"] * compl
        + COMPOSITE_WEIGHTS["prov_validity"] * prov.composite
        + COMPOSITE_WEIGHTS["format_compliance"] * fmt
        + COMPOSITE_WEIGHTS["audit_trail"] * audit
    )

    return CyrenzaQualityScore(
        prov_validity=prov,
        format_compliance=fmt,
        audit_trail=audit,
        reviewer_caught=reviewed,
        compliance_blocking=compl,
        compliance_codes_fired=codes,
        composite=round(composite, 3),
    )


__all__ = [
    "ProvValidityResult",
    "CyrenzaQualityScore",
    "COMPLIANCE_TRIGGERS",
    "COMPOSITE_WEIGHTS",
    "score_prov_marker_validity",
    "score_format_compliance",
    "score_audit_trail",
    "score_reviewer_caught",
    "score_compliance_blocking",
    "compute_cyrenza_quality",
]
