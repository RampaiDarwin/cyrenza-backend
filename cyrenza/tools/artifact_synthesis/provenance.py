"""End-to-end citation traceability (Tranche 10 10B).

Marker format:

    [PROV:<chunk_id>:<source_file_id>:<page>]

Where ``<chunk_id>`` is opaque (typically a Weaviate chunk UUID),
``<source_file_id>`` is the vault file ID, and ``<page>`` is an
integer page number (or "0" when not applicable). The markers are
assigned a stable short ``marker_id`` derived from a sha256 hash of
the inner triple — that's what the renderers use as the anchor
target so the inline reference stays compact.

This module is the single source of truth for:

* Parsing markers out of synthesised text.
* Computing provenance coverage (used by the quality gate).
* Replacing inline markers with a stable short reference (``[¹]`` /
  ``[^p1]`` / ``<sup>...</sup>``) — the per-format helpers live in
  ``cyrenza/tools/artifact_renderers/`` but call into here for the
  marker→short-ref mapping.

The synthesiser learns the marker format from ``SYSTEM_PROMPT`` in
``cyrenza/tools/artifact_synthesis/prompts.py`` (rule #2). There is
no separate addendum — PROV is the only citation format the
synthesiser ever emits.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Iterable

import structlog

logger = structlog.get_logger(__name__)


# Inline marker regex. Tolerant of whitespace + missing page (defaults
# to 0). Captures three groups: chunk_id, source_file_id, page.
PROV_RE = re.compile(
    r"\[PROV:\s*(?P<chunk_id>[A-Za-z0-9._\-]+)\s*:\s*"
    r"(?P<source_file_id>[A-Za-z0-9._\-]+)\s*"
    r"(?:\:\s*(?P<page>\d+))?\s*\]"
)


# Visible sentinel emitted when a marker cannot be resolved against
# the ProvenanceMap at render time (Remediation A1). Previously the
# marker was silently deleted, which hid a real integrity failure.
# The sentinel is ugly on purpose — readers and reviewers notice it,
# and the companion counter makes the rate visible to ops.
ORPHAN_SENTINEL = "[?]"


# Numeric-claim regex — used by the quality gate's coverage check.
# Matches things like "12.3%", "$4.2M", "1,234,567", "8x EBITDA".
NUMERIC_CLAIM_RE = re.compile(
    r"(?<!\w)"
    r"(?:"
    r"\$?\d{1,3}(?:,\d{3})+(?:\.\d+)?"
    r"|\$?\d+(?:\.\d+)?\s*[%kMmBb]?"
    r"|\d+(?:\.\d+)?\s*x"
    r")"
    r"(?!\w)"
)


@dataclass
class ProvenanceRecord:
    """One marker resolved to its source pointer."""
    marker_id: str            # stable short id derived from the triple
    chunk_id: str
    source_file_id: str
    page: int = 0
    quoted_text: str = ""
    line_range: str = ""
    ordinal: int = 0          # appearance order in the synthesised text

    def short_ref(self) -> str:
        """Numeric-style short reference (1-indexed)."""
        return str(self.ordinal + 1)


@dataclass
class ProvenanceMap:
    """All markers resolved for one artifact."""
    records: list[ProvenanceRecord] = field(default_factory=list)
    # marker_id -> ProvenanceRecord
    by_marker: dict[str, ProvenanceRecord] = field(default_factory=dict)
    # Remediation A1 — marker_ids that appeared in the rendered text
    # but were not in ``by_marker``. Populated by :func:`replace_markers`
    # as a side-effect so the reviewer / create_artifact can surface
    # the orphans as a major review issue. Empty by default.
    orphans: list[str] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.records)

    def get(self, marker_id: str) -> ProvenanceRecord | None:
        return self.by_marker.get(marker_id)


def _stable_marker_id(chunk_id: str, source_file_id: str, page: int) -> str:
    seed = f"{chunk_id}|{source_file_id}|{page}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def parse_provenance(text: str) -> ProvenanceMap:
    """Walk ``text``, extract every ``[PROV:...]`` marker, return a
    :class:`ProvenanceMap`. Order preserved; duplicates collapse onto
    the same marker_id but each occurrence still gets its own ordinal
    in :func:`replace_markers`."""
    pmap = ProvenanceMap()
    seen_marker_ids: set[str] = set()
    ordinal = 0
    for m in PROV_RE.finditer(text or ""):
        chunk_id = m.group("chunk_id")
        source_file_id = m.group("source_file_id")
        page = int(m.group("page") or 0)
        marker_id = _stable_marker_id(chunk_id, source_file_id, page)
        if marker_id in seen_marker_ids:
            continue
        seen_marker_ids.add(marker_id)
        pmap.records.append(ProvenanceRecord(
            marker_id=marker_id,
            chunk_id=chunk_id,
            source_file_id=source_file_id,
            page=page,
            ordinal=ordinal,
        ))
        ordinal += 1
    pmap.by_marker = {r.marker_id: r for r in pmap.records}
    return pmap


def _strip_markers(text: str) -> str:
    """Replace markers with whitespace of the same length so character
    positions stay aligned for downstream regex matches."""
    if not text:
        return ""
    out = list(text)
    for m in PROV_RE.finditer(text):
        for i in range(m.start(), m.end()):
            out[i] = " "
    return "".join(out)


def numeric_claims(text: str) -> list[str]:
    """Return every numeric claim in ``text``. Markers are stripped
    first so chunk_id / file_id / page numbers inside ``[PROV:...]``
    don't count as claims."""
    return NUMERIC_CLAIM_RE.findall(_strip_markers(text or ""))


def provenance_coverage(text: str) -> float:
    """Fraction of numeric claims followed (within 80 chars) by a
    ``[PROV:...]`` marker. Returns 1.0 when there are no numeric
    claims (vacuously covered).

    Computes claim positions on the stripped text but checks marker
    positions on the original — strip blanks them out, so the
    distance from a real claim's end to the next marker's start is
    preserved.
    """
    stripped = _strip_markers(text or "")
    claims = NUMERIC_CLAIM_RE.findall(stripped)
    if not claims:
        return 1.0
    marker_positions = sorted(m.start() for m in PROV_RE.finditer(text or ""))
    if not marker_positions:
        return 0.0
    covered = 0
    for cm in NUMERIC_CLAIM_RE.finditer(stripped):
        end = cm.end()
        nearest = next(
            (p for p in marker_positions if 0 <= p - end <= 80), None,
        )
        if nearest is not None:
            covered += 1
    return round(covered / len(claims), 3)


# ---------------------------------------------------------------------------
# Replacement (renderers consume this)
# ---------------------------------------------------------------------------


def replace_markers(
    text: str, pmap: ProvenanceMap, *,
    formatter: callable | None = None,
    render_format: str = "unknown",
) -> str:
    """Replace every ``[PROV:...]`` in ``text`` with the result of
    ``formatter(record)``. When ``formatter`` is None, defaults to a
    bracketed superscript ``[1]`` / ``[2]`` / ... using the record's
    short_ref().

    ``render_format`` is used only for metrics / log attribution when
    a marker has no matching record in ``pmap`` (see Remediation A1);
    callers should pass their renderer format name (docx | pdf |
    html | markdown | ...) so the orphan counter label is accurate.

    Renderers pass their own formatter:
      * markdown → ``[^p1]``
      * html     → ``<sup><a href="#prov-1">1</a></sup>``
      * docx     → an inline footnote reference handled by the
                   docx renderer (this function returns a placeholder
                   so the docx renderer can scan-replace).

    Remediation A1 — orphan handling:
    When a marker's target is not in ``pmap.by_marker`` (hallucinated,
    mutated between parse + render, or parser / render text mismatch),
    the marker is replaced with :data:`ORPHAN_SENTINEL` instead of the
    previous silent empty string. The orphan marker_id is appended to
    ``pmap.orphans`` so the artifact-synthesis layer can surface it as
    a major review issue, and the
    ``cyrenza_artifact_prov_marker_orphan_total`` counter ticks.
    """
    if not pmap or not pmap.records:
        return text

    if formatter is None:
        def formatter(rec: ProvenanceRecord) -> str:
            return f"[{rec.short_ref()}]"

    def _sub(match: re.Match) -> str:
        chunk_id = match.group("chunk_id")
        source_file_id = match.group("source_file_id")
        page = int(match.group("page") or 0)
        marker_id = _stable_marker_id(chunk_id, source_file_id, page)
        rec = pmap.get(marker_id)
        if rec is None:
            pmap.orphans.append(marker_id)
            # Metrics + logging are best-effort; they must never break
            # rendering. prometheus_client being absent is the main
            # failure mode in tests, caught by the recorder's own
            # _METRICS_AVAILABLE guard.
            try:
                from cyrenza.observability.metrics import (
                    record_artifact_prov_marker_orphan,
                )
                record_artifact_prov_marker_orphan(
                    format=render_format, marker_type="prov",
                )
            except Exception:
                pass
            logger.warning(
                "prov_marker_orphan",
                marker_id=marker_id,
                chunk_id=chunk_id,
                source_file_id=source_file_id,
                page=page,
                render_format=render_format,
            )
            return ORPHAN_SENTINEL
        return formatter(rec)

    return PROV_RE.sub(_sub, text)


# ---------------------------------------------------------------------------
# Resolution validation (Phase A4)
# ---------------------------------------------------------------------------
#
# The presence gate in ``quality_gate.py`` checks that numeric claims carry
# markers. The RESOLUTION gate here checks that every marker's chunk_id
# actually exists in Weaviate and its source_file_id matches the
# chunk's recorded source_id. Fabricated citations — the worst trust
# failure in an enterprise tool — get caught here before the artifact
# reaches the user.


# Reason codes for resolution failures. Stable strings so metrics labels
# and review-issue codes stay stable across releases.
PROV_REASON_CHUNK_NOT_FOUND = "chunk_not_found"
PROV_REASON_SOURCE_MISMATCH = "source_mismatch"
PROV_REASON_WEAVIATE_UNAVAILABLE = "weaviate_unavailable"


@dataclass
class ProvenanceResolutionFailure:
    """One marker that failed resolution against the vector store."""
    marker_id: str
    chunk_id: str
    source_file_id: str
    page: int
    reason: str               # one of PROV_REASON_*
    detail: str = ""          # human-readable detail for logs / review issues


@dataclass
class ProvenanceResolutionReport:
    """Outcome of resolving every marker in a ProvenanceMap."""
    resolved_count: int = 0
    failures: list[ProvenanceResolutionFailure] = field(default_factory=list)
    # True when we bailed out on infrastructure failure — caller treats
    # this as "skip the gate" rather than "artifact is invalid".
    skipped: bool = False
    skip_reason: str = ""

    @property
    def has_failures(self) -> bool:
        return bool(self.failures)

    @property
    def total_markers(self) -> int:
        return self.resolved_count + len(self.failures)


async def validate_prov_markers(
    pmap: ProvenanceMap,
    *,
    tenant_id: str,
    vector_store,
) -> ProvenanceResolutionReport:
    """Validate every marker in ``pmap`` resolves in ``vector_store``.

    For each record:
      * Query Weaviate for the chunk by its UUID, scoped to ``tenant_id``.
      * If the chunk is missing → ``chunk_not_found`` (fabricated).
      * If its ``source_id`` differs from ``source_file_id`` → ``source_mismatch``
        (chunk real, but the marker claims a different source file — still a
        trust failure).

    **Fail-open on infrastructure failure.** If the vector store lookup
    itself throws, the report is marked ``skipped=True`` and the caller
    treats this as "validation not performed" rather than "artifact
    invalid". Synthesis should never be blocked by a transient Weaviate
    outage.

    Returns a :class:`ProvenanceResolutionReport`.
    """
    report = ProvenanceResolutionReport()
    if not pmap or not pmap.records:
        return report
    if vector_store is None:
        report.skipped = True
        report.skip_reason = "no_vector_store"
        return report

    chunk_ids = [r.chunk_id for r in pmap.records]
    try:
        found = await vector_store.get_chunks_by_ids(
            chunk_ids=chunk_ids, tenant_id=tenant_id,
        )
    except Exception as exc:  # pragma: no cover — infra-level failure
        report.skipped = True
        report.skip_reason = f"weaviate_error: {str(exc)[:120]}"
        return report

    # Empty dict from a real fetch is ambiguous — could mean "no chunks
    # matched" (all fabricated) or "vector store disabled in this env"
    # (no client configured). Treat empty-for-nonempty-query as a skip
    # signal only when the query had ids — the store itself returned
    # nothing so we can't distinguish. Err on the side of skipping
    # rather than incorrectly flagging every marker as fabricated.
    if chunk_ids and not found:
        report.skipped = True
        report.skip_reason = PROV_REASON_WEAVIATE_UNAVAILABLE
        return report

    for rec in pmap.records:
        hit = found.get(rec.chunk_id)
        if hit is None:
            report.failures.append(ProvenanceResolutionFailure(
                marker_id=rec.marker_id,
                chunk_id=rec.chunk_id,
                source_file_id=rec.source_file_id,
                page=rec.page,
                reason=PROV_REASON_CHUNK_NOT_FOUND,
                detail=f"chunk {rec.chunk_id} not in Weaviate for this tenant",
            ))
            continue
        hit_source = hit.get("source_id")
        if hit_source and str(hit_source) != str(rec.source_file_id):
            report.failures.append(ProvenanceResolutionFailure(
                marker_id=rec.marker_id,
                chunk_id=rec.chunk_id,
                source_file_id=rec.source_file_id,
                page=rec.page,
                reason=PROV_REASON_SOURCE_MISMATCH,
                detail=(
                    f"marker claims source {rec.source_file_id} but "
                    f"chunk's recorded source is {hit_source}"
                ),
            ))
            continue
        report.resolved_count += 1

    return report


