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


# Inline marker regex. Tolerant of whitespace + missing page (defaults
# to 0). Captures three groups: chunk_id, source_file_id, page.
PROV_RE = re.compile(
    r"\[PROV:\s*(?P<chunk_id>[A-Za-z0-9._\-]+)\s*:\s*"
    r"(?P<source_file_id>[A-Za-z0-9._\-]+)\s*"
    r"(?:\:\s*(?P<page>\d+))?\s*\]"
)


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
) -> str:
    """Replace every ``[PROV:...]`` in ``text`` with the result of
    ``formatter(record)``. When ``formatter`` is None, defaults to a
    bracketed superscript ``[1]`` / ``[2]`` / ... using the record's
    short_ref().

    Renderers pass their own formatter:
      * markdown → ``[^p1]``
      * html     → ``<sup><a href="#prov-1">1</a></sup>``
      * docx     → an inline footnote reference handled by the
                   docx renderer (this function returns a placeholder
                   so the docx renderer can scan-replace).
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
            return ""
        return formatter(rec)

    return PROV_RE.sub(_sub, text)


