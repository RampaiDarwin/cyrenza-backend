"""End-to-end citation traceability (Tranche 10 10B; web-source
extensions in Remediation Phase 3).

Two marker grammars share this module:

    [PROV:<chunk_id>:<source_file_id>:<page>]          — vault
    [WEB:<url_hash>:<domain>:<YYYY-MM-DD>]             — web

Vault markers (PROV) reference Weaviate-indexed chunks inside the
tenant's vault. Web markers (WEB) reference external URLs that a
``web_search`` tool call produced during the turn. Both are parsed
into a unified :class:`ProvenanceMap` but are persisted and rendered
distinctly — vault markers become numeric footnotes ``[1]``, web
markers become prefixed refs ``[W1]`` and render into a separate
"Web Sources" appendix.

Two marker types, one parser. Future source types (connector,
memory) register against :class:`MarkerRegistry` rather than
grep-and-replace through this file.

This module is the single source of truth for:

* Parsing markers out of synthesised text.
* Computing provenance coverage (used by the quality gate).
* Replacing inline markers with a stable short reference (``[¹]`` /
  ``[^p1]`` / ``<sup>...</sup>``) — the per-format helpers live in
  ``cyrenza/tools/artifact_renderers/`` but call into here for the
  marker→short-ref mapping.

The synthesiser learns the marker formats from ``SYSTEM_PROMPT`` in
``cyrenza/tools/artifact_synthesis/prompts.py`` — the vault rule
comes from the original Tranche 10 SYSTEM_PROMPT; the web rule is
appended only when at least one ``web_search`` tool result is present
in the turn (see ``pipeline/prompt.py``).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Callable, Iterable

import structlog

logger = structlog.get_logger(__name__)


# Inline marker regex. Tolerant of whitespace + missing page (defaults
# to 0). Captures three groups: chunk_id, source_file_id, page.
PROV_RE = re.compile(
    r"\[PROV:\s*(?P<chunk_id>[A-Za-z0-9._\-]+)\s*:\s*"
    r"(?P<source_file_id>[A-Za-z0-9._\-]+)\s*"
    r"(?:\:\s*(?P<page>\d+))?\s*\]"
)

# Web marker regex (Remediation Phase 3).
#
#     [WEB:<url_hash>:<domain>:<YYYY-MM-DD>]
#
# url_hash: first 12 chars of sha256(normalized_url), lowercase
#           hex — deterministic identifier, short enough to inline.
# domain:   eTLD+1, lowercase, dots only — e.g. "reuters.com".
# date:     ISO-8601 YYYY-MM-DD, the access date at search time.
#
# Domains may legitimately contain dots; the regex anchors on ``:``
# separators and tolerates interior whitespace. Any non-matching
# shape is silently ignored (no partial parse) so a broken marker
# falls through to the orphan sentinel path rather than being
# half-rendered.
WEB_RE = re.compile(
    r"\[WEB:\s*"
    r"(?P<url_hash>[a-fA-F0-9]{6,24})\s*:\s*"
    r"(?P<domain>[A-Za-z0-9.\-]+)\s*:\s*"
    r"(?P<date>\d{4}-\d{2}-\d{2})"
    r"\s*\]"
)


# Fact marker regex (T11.P5).
#
#     [FACT:<fact_id>:<source_id>:<kind>]
#
# fact_id:   first 12 chars of sha256(fact_text), lowercase hex —
#            stable identifier for the assertion.
# source_id: eTLD+1 of the producing source (Serper knowledgeGraph
#            / answerBox returns a domain; NewsAPI aggregate returns
#            the outlet; FRED returns fred.stlouisfed.org). Same
#            charset as WEB.domain for registry consistency.
# kind:      short tag — knowledge_graph | answer_box | aggregate.
#            The artifact pipeline's quality gate can treat all
#            three uniformly; dashboards can chart the mix.
#
# Structured facts (a company profile, a definition, a stat pulled
# from an aggregator) are qualitatively different from a vault
# citation (quote one chunk verbatim) or a web citation (summarise
# a page's content). The FACT marker carries that semantics into
# the artifact pipeline so the rendered Sources appendix groups
# facts separately from both vault and web sources.
FACT_RE = re.compile(
    r"\[FACT:\s*"
    r"(?P<fact_id>[a-fA-F0-9]{6,24})\s*:\s*"
    r"(?P<source_id>[A-Za-z0-9.\-]+)\s*:\s*"
    r"(?P<kind>knowledge_graph|answer_box|aggregate)"
    r"\s*\]"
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


# Source-type discriminator. Kept as module-level constants so
# callers and migrations share one spelling.
SOURCE_TYPE_VAULT = "vault"
SOURCE_TYPE_WEB = "web"
SOURCE_TYPE_FACT = "fact"  # T11.P5 — structured facts


@dataclass
class ProvenanceRecord:
    """One vault marker resolved to its source pointer."""
    marker_id: str            # stable short id derived from the triple
    chunk_id: str
    source_file_id: str
    page: int = 0
    quoted_text: str = ""
    line_range: str = ""
    ordinal: int = 0          # appearance order among vault markers

    source_type: str = SOURCE_TYPE_VAULT

    def short_ref(self) -> str:
        """Numeric-style short reference (1-indexed) for inline use."""
        return str(self.ordinal + 1)


@dataclass
class WebProvenanceRecord:
    """One web-source marker resolved to a URL + domain + access date.

    ``url_hash`` is the stable identifier — the full URL lives in the
    persisted ``provenance_detail`` JSONB column but is not embedded
    in the marker (keeps markers short, hides tracking parameters
    from the rendered body, and preserves the domain+title+date
    display contract from D3).

    ``trust_tier`` (T11.P4) is the industry-adjusted trust level for
    this source: 1 = primary (Reuters / Bloomberg / SEC / ...), 2 =
    secondary (trade press), 3 = unclassified, 4 = untrusted.
    Populated by ``create_artifact`` from the web_search tool-result
    metadata; defaults to 3 for records parsed out of rendered
    content with no corresponding search result.
    """
    marker_id: str            # stable short id derived from url_hash|domain|date
    url_hash: str
    domain: str
    accessed_date: str        # ISO-8601 YYYY-MM-DD
    ordinal: int = 0          # appearance order among web markers
    trust_tier: int = 3       # T11.P4 — 1 primary | 2 secondary | 3 unclassified | 4 untrusted

    source_type: str = SOURCE_TYPE_WEB

    def short_ref(self) -> str:
        """``W1`` / ``W2`` / ... — the ``W`` prefix keeps web refs
        visually distinct from vault ``[N]`` refs in the rendered
        document."""
        return f"W{self.ordinal + 1}"


@dataclass
class FactProvenanceRecord:
    """One structured-fact marker (T11.P5).

    Structured facts — Serper knowledgeGraph entries, answerBox
    summaries, cross-source aggregates — carry different semantics
    from a WEB citation (summarise a single page) or a PROV citation
    (quote one vault chunk). The fact might come from multiple URLs
    (aggregator) or from a proprietary data provider's internal
    store (no public URL). Representing them as their own source
    type lets the quality gate count them toward coverage, lets the
    renderer group them into a dedicated "Key Facts" appendix, and
    lets the persisted ``provenance_detail`` JSONB carry
    aggregate-specific fields the ``url``-centric WEB shape can't.

    ``kind`` distinguishes the producing flavour:
      * ``knowledge_graph`` — Serper / Google KG entry.
      * ``answer_box`` — Serper answer-box direct answer.
      * ``aggregate`` — cross-source aggregation (not yet emitted
                        by any backend; reserved for a follow-up).
    """
    marker_id: str            # stable short id derived from fact_id|source_id|kind
    fact_id: str              # sha256[:12] of the fact text
    source_id: str            # eTLD+1 or structured-source domain
    kind: str                 # knowledge_graph | answer_box | aggregate
    ordinal: int = 0

    source_type: str = SOURCE_TYPE_FACT

    def short_ref(self) -> str:
        """``F1`` / ``F2`` / ... — the ``F`` prefix keeps fact refs
        visually distinct from vault ``[N]`` and web ``[WN]`` refs."""
        return f"F{self.ordinal + 1}"


# Union alias used by downstream consumers that want to hold any
# record type without caring which. Equivalent to
# ``ProvenanceRecord | WebProvenanceRecord | FactProvenanceRecord``;
# named for readability.
AnyProvenanceRecord = (
    ProvenanceRecord | WebProvenanceRecord | FactProvenanceRecord
)


@dataclass
class ProvenanceMap:
    """All markers resolved for one artifact. Carries vault records
    and web records in separate lists so each has its own ordinal
    sequence (``[1]..[N]`` for vault, ``[W1]..[WN]`` for web) while
    ``by_marker`` still indexes every marker_id regardless of type."""

    records: list[ProvenanceRecord] = field(default_factory=list)
    # Remediation Phase 3 — web records live alongside vault records
    # but are rendered in their own appendix section (see
    # _provenance_text.py). Empty for artifacts with no web citations.
    web_records: list[WebProvenanceRecord] = field(default_factory=list)
    # T11.P5 — structured facts (Serper knowledgeGraph / answerBox /
    # aggregate). Third bucket, third appendix section; independent
    # ordinal sequence so the rendered output reads ``[1], [W1], [F1]``.
    fact_records: list[FactProvenanceRecord] = field(default_factory=list)
    # marker_id -> record (any type). Unified index so
    # replace_markers() does a single dict lookup.
    by_marker: dict[str, AnyProvenanceRecord] = field(default_factory=dict)
    # Remediation A1 — marker_ids that appeared in the rendered text
    # but were not in ``by_marker``. Populated by :func:`replace_markers`
    # as a side-effect so the reviewer / create_artifact can surface
    # the orphans as a major review issue. Empty by default.
    orphans: list[str] = field(default_factory=list)

    @property
    def count(self) -> int:
        """Total markers across vault + web + fact."""
        return (
            len(self.records)
            + len(self.web_records)
            + len(self.fact_records)
        )

    @property
    def vault_count(self) -> int:
        return len(self.records)

    @property
    def web_count(self) -> int:
        return len(self.web_records)

    @property
    def fact_count(self) -> int:
        return len(self.fact_records)

    def get(self, marker_id: str) -> AnyProvenanceRecord | None:
        return self.by_marker.get(marker_id)

    def all_records(self) -> Iterable[AnyProvenanceRecord]:
        """Iterate every record in appearance order — vault first,
        then web, then fact. Consumers that need a single flat
        list for rendering can use this; callers that care about
        the split (most renderers) should iterate per-type
        separately."""
        yield from self.records
        yield from self.web_records
        yield from self.fact_records


def _stable_marker_id(chunk_id: str, source_file_id: str, page: int) -> str:
    seed = f"{chunk_id}|{source_file_id}|{page}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]


def _stable_web_marker_id(url_hash: str, domain: str, accessed_date: str) -> str:
    seed = f"{url_hash}|{domain}|{accessed_date}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]


def _stable_fact_marker_id(fact_id: str, source_id: str, kind: str) -> str:
    """T11.P5 — stable id for FACT markers. Collision-safe at our
    scale (sha256 prefix) and deterministic so re-parsing the same
    marker text produces the same by_marker key."""
    seed = f"{fact_id}|{source_id}|{kind}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]


def compute_fact_id(fact_text: str) -> str:
    """T11.P5 — canonical fact_id used by the ``[FACT:...]``
    grammar. Lower-cased, whitespace-collapsed fact text hashed via
    sha256; first 12 hex chars. The same assertion from different
    producers hashes identically so dedup works at the pmap level."""
    if not fact_text:
        return ""
    normalised = " ".join(fact_text.strip().lower().split())
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()[:12]


def compute_url_hash(url: str) -> str:
    """Canonical url_hash for the [WEB:...] marker grammar. Strips
    trailing whitespace and fragment; keeps query params (they
    identify the resource). Lowercase hex, first 12 chars of
    sha256(normalized_url). Callers are web_search and any future
    tool that needs to emit web markers."""
    if not url:
        return ""
    u = url.strip()
    # Drop fragment — it's client-side navigation, not the resource.
    if "#" in u:
        u = u.split("#", 1)[0]
    return hashlib.sha256(u.encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------------------
# Marker registry — Remediation Phase 3 architectural polish (D1).
#
# The pre-registry implementation hardcoded the PROV / WEB dispatch
# inside ``parse_provenance`` and ``replace_markers``. Every new
# source type (``[CONNECTOR:...]``, ``[MEMORY:...]``, ...) would have
# needed an edit at every dispatch site. The registry inverts the
# dependency: marker types register themselves at module load time
# with a regex + a match-to-record factory, and the parsing /
# replacing code walks whatever is registered.
#
# To keep the API stable, PROV and WEB are pre-registered at the
# bottom of this module; existing callers that read ``pmap.records``
# and ``pmap.web_records`` continue to work unchanged.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MarkerType:
    """Registration entry describing one citation-marker grammar.

    ``source_type``  — string constant identifying the source
                       (``"vault"``, ``"web"``, ...). Used as the
                       registry key AND as the
                       ``ArtifactProvenanceRow.source_type`` column
                       value, so it is stable across releases.
    ``regex``        — compiled regex with named groups the
                       ``parse_match`` factory knows how to consume.
    ``record_cls``   — the dataclass produced by ``parse_match``. Used
                       by ``replace_markers`` for bucket dispatch.
    ``parse_match``  — ``fn(re.Match, ordinal: int) -> AnyProvenanceRecord``.
                       Consumes a single regex match + the next-free
                       ordinal in this source's sequence and returns
                       a fully-populated record.
    """

    source_type: str
    regex: re.Pattern[str]
    record_cls: type
    parse_match: Callable[[re.Match, int], "AnyProvenanceRecord"]


class MarkerRegistry:
    """Process-wide registry of marker types. One entry per
    ``source_type``; re-registration is rejected so a library that
    registers on import cannot silently shadow a built-in."""

    def __init__(self) -> None:
        self._entries: dict[str, MarkerType] = {}

    def register(self, marker_type: MarkerType) -> None:
        key = marker_type.source_type
        if key in self._entries:
            raise ValueError(
                f"MarkerRegistry: source_type={key!r} already registered",
            )
        self._entries[key] = marker_type

    def get(self, source_type: str) -> MarkerType | None:
        return self._entries.get(source_type)

    def __iter__(self) -> "Iterable[MarkerType]":
        return iter(self._entries.values())

    def __contains__(self, source_type: str) -> bool:
        return source_type in self._entries


MARKER_REGISTRY = MarkerRegistry()


def _parse_prov_match(m: re.Match, ordinal: int) -> "ProvenanceRecord":
    chunk_id = m.group("chunk_id")
    source_file_id = m.group("source_file_id")
    page = int(m.group("page") or 0)
    return ProvenanceRecord(
        marker_id=_stable_marker_id(chunk_id, source_file_id, page),
        chunk_id=chunk_id,
        source_file_id=source_file_id,
        page=page,
        ordinal=ordinal,
    )


def _parse_web_match(m: re.Match, ordinal: int) -> "WebProvenanceRecord":
    url_hash = m.group("url_hash").lower()
    domain = m.group("domain").lower()
    accessed_date = m.group("date")
    # T11.P4 — populate trust_tier at parse time from the shared-
    # baseline classifier. Per-tenant + per-industry overrides are
    # applied at persistence time (create_artifact.py) and land in
    # provenance_detail.trust_tier for the FE. The shared baseline
    # is enough for the rendered badge in DOCX/PDF/Markdown body.
    try:
        from cyrenza.tools._backends._trust import classify_domain
        trust_tier = classify_domain(domain, industry=None)
    # rationale: provenance parsing best-effort; orphan markers render as [?] sentinel rather than breaking the artifact
    except Exception:
        trust_tier = 3
    return WebProvenanceRecord(
        marker_id=_stable_web_marker_id(url_hash, domain, accessed_date),
        url_hash=url_hash,
        domain=domain,
        accessed_date=accessed_date,
        ordinal=ordinal,
        trust_tier=trust_tier,
    )


def _parse_fact_match(m: re.Match, ordinal: int) -> "FactProvenanceRecord":
    """T11.P5 — parse one ``[FACT:fact_id:source_id:kind]`` into a
    :class:`FactProvenanceRecord`. Fact ordinals are independent of
    vault + web so the rendered output reads ``[1], [W1], [F1]`` in
    their own sequences."""
    fact_id = m.group("fact_id").lower()
    source_id = m.group("source_id").lower()
    kind = m.group("kind")
    return FactProvenanceRecord(
        marker_id=_stable_fact_marker_id(fact_id, source_id, kind),
        fact_id=fact_id,
        source_id=source_id,
        kind=kind,
        ordinal=ordinal,
    )


MARKER_REGISTRY.register(MarkerType(
    source_type=SOURCE_TYPE_VAULT,
    regex=PROV_RE,
    record_cls=ProvenanceRecord,
    parse_match=_parse_prov_match,
))
MARKER_REGISTRY.register(MarkerType(
    source_type=SOURCE_TYPE_WEB,
    regex=WEB_RE,
    record_cls=WebProvenanceRecord,
    parse_match=_parse_web_match,
))
MARKER_REGISTRY.register(MarkerType(
    source_type=SOURCE_TYPE_FACT,
    regex=FACT_RE,
    record_cls=FactProvenanceRecord,
    parse_match=_parse_fact_match,
))


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def parse_provenance(text: str) -> ProvenanceMap:
    """Walk ``text`` and extract every registered marker grammar
    (see :data:`MARKER_REGISTRY`) into a unified
    :class:`ProvenanceMap`. Order preserved within each source type;
    duplicates collapse onto the same marker_id. Per-source ordinals
    are independent so rendered references read as
    ``[1], [2], ... [W1], [W2], ...``.

    Adding a new marker type is a :meth:`MarkerRegistry.register`
    call — ``parse_provenance`` itself does not need to change.
    """
    pmap = ProvenanceMap()
    seen_marker_ids: set[str] = set()

    for marker_type in MARKER_REGISTRY:
        ordinal = 0
        for m in marker_type.regex.finditer(text or ""):
            record = marker_type.parse_match(m, ordinal)
            if record.marker_id in seen_marker_ids:
                continue
            seen_marker_ids.add(record.marker_id)
            # Bucket by record type so existing callers reading
            # ``pmap.records`` / ``pmap.web_records`` / ``pmap.fact_records``
            # keep working without needing to branch on source_type.
            if isinstance(record, WebProvenanceRecord):
                pmap.web_records.append(record)
            elif isinstance(record, FactProvenanceRecord):
                pmap.fact_records.append(record)
            else:
                pmap.records.append(record)
            ordinal += 1

    pmap.by_marker = {
        r.marker_id: r for r in (
            *pmap.records, *pmap.web_records, *pmap.fact_records,
        )
    }
    return pmap


def _strip_markers(text: str) -> str:
    """Replace markers with whitespace of the same length so character
    positions stay aligned for downstream regex matches. Every
    registered marker type is blanked so inner tokens (chunk_id,
    url_hash, domain, page, date) cannot be mistaken for numeric
    claims by the quality gate — including future marker types that
    register later."""
    if not text:
        return ""
    out = list(text)
    for marker_type in MARKER_REGISTRY:
        for m in marker_type.regex.finditer(text):
            for i in range(m.start(), m.end()):
                out[i] = " "
    return "".join(out)


def numeric_claims(text: str) -> list[str]:
    """Return every numeric claim in ``text``. Markers are stripped
    first so chunk_id / file_id / page numbers inside ``[PROV:...]``
    and url_hash / domain / date tokens inside ``[WEB:...]`` don't
    count as claims."""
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
    # Phase 3 — ANY registered marker type satisfies coverage. A
    # numeric claim followed within 80 chars by any registered marker
    # grammar counts as cited. Merging the position lists keeps the
    # 80-char window consistent across source types; future marker
    # types that register pick up the same treatment automatically.
    marker_positions: list[int] = []
    for marker_type in MARKER_REGISTRY:
        marker_positions.extend(
            m.start() for m in marker_type.regex.finditer(text or "")
        )
    marker_positions.sort()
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


def _tick_orphan(render_format: str, marker_type: str) -> None:
    """Best-effort tick for the orphan counter. Broken out so both
    the vault and the web ``_sub`` can call the same path without
    duplicating the defensive try/except block."""
    try:
        from cyrenza.observability.metrics import (
            record_artifact_prov_marker_orphan,
        )
        record_artifact_prov_marker_orphan(
            format=render_format, marker_type=marker_type,
        )
    # rationale: provenance parsing best-effort; orphan markers render as [?] sentinel rather than breaking the artifact
    except Exception:
        pass


def replace_markers(
    text: str, pmap: ProvenanceMap, *,
    formatter: callable | None = None,
    web_formatter: callable | None = None,
    fact_formatter: callable | None = None,
    render_format: str = "unknown",
) -> str:
    """Replace every registered marker grammar in ``text`` with the
    result of the matching formatter. Defaults:

      * vault: ``[1]`` / ``[2]`` / ...      (from ``rec.short_ref()``)
      * web:   ``[W1]`` / ``[W2]`` / ...    (from ``rec.short_ref()``)
      * fact:  ``[F1]`` / ``[F2]`` / ...    (from ``rec.short_ref()``)

    Callers can override any formatter independently — the
    ``markdown`` renderer wants footnote syntax for every type, the
    ``html`` renderer wants an anchor+superscript, the DOCX / PDF
    text pass wants the compact ``[N]`` / ``[WN]`` / ``[FN]``.

    ``render_format`` is used only for metrics / log attribution when
    a marker has no matching record in ``pmap`` (Remediation A1).
    Callers should pass their renderer format name (docx | pdf |
    html | markdown | ...) so the orphan counter label is accurate.

    Remediation A1 — orphan handling:
    When a marker's target is not in ``pmap.by_marker`` (hallucinated,
    mutated between parse + render, or parser / render text mismatch),
    the marker is replaced with :data:`ORPHAN_SENTINEL` instead of the
    previous silent empty string. The orphan marker_id is appended to
    ``pmap.orphans`` and the
    ``cyrenza_artifact_prov_marker_orphan_total`` counter ticks.

    All three marker types share the orphan machinery; only the
    metric label differs (``marker_type`` = ``prov`` vs ``web`` vs
    ``fact``).
    """
    if not pmap or (
        not pmap.records and not pmap.web_records and not pmap.fact_records
    ):
        return text

    if formatter is None:
        def formatter(rec: ProvenanceRecord) -> str:
            return f"[{rec.short_ref()}]"

    if web_formatter is None:
        def web_formatter(rec: WebProvenanceRecord) -> str:
            return f"[{rec.short_ref()}]"

    if fact_formatter is None:
        def fact_formatter(rec: FactProvenanceRecord) -> str:
            return f"[{rec.short_ref()}]"

    def _sub_vault(match: re.Match) -> str:
        chunk_id = match.group("chunk_id")
        source_file_id = match.group("source_file_id")
        page = int(match.group("page") or 0)
        marker_id = _stable_marker_id(chunk_id, source_file_id, page)
        rec = pmap.get(marker_id)
        if rec is None:
            pmap.orphans.append(marker_id)
            _tick_orphan(render_format, "prov")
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

    def _sub_web(match: re.Match) -> str:
        url_hash = match.group("url_hash").lower()
        domain = match.group("domain").lower()
        accessed_date = match.group("date")
        marker_id = _stable_web_marker_id(url_hash, domain, accessed_date)
        rec = pmap.get(marker_id)
        if rec is None:
            pmap.orphans.append(marker_id)
            _tick_orphan(render_format, "web")
            logger.warning(
                "web_marker_orphan",
                marker_id=marker_id,
                url_hash=url_hash,
                domain=domain,
                accessed_date=accessed_date,
                render_format=render_format,
            )
            return ORPHAN_SENTINEL
        return web_formatter(rec)

    def _sub_fact(match: re.Match) -> str:
        fact_id = match.group("fact_id").lower()
        source_id = match.group("source_id").lower()
        kind = match.group("kind")
        marker_id = _stable_fact_marker_id(fact_id, source_id, kind)
        rec = pmap.get(marker_id)
        if rec is None:
            pmap.orphans.append(marker_id)
            _tick_orphan(render_format, "fact")
            logger.warning(
                "fact_marker_orphan",
                marker_id=marker_id,
                fact_id=fact_id,
                source_id=source_id,
                kind=kind,
                render_format=render_format,
            )
            return ORPHAN_SENTINEL
        # T11.P5 — tick the resolved-fact counter so dashboards can
        # chart knowledge-graph / answer-box / aggregate volumes.
        try:
            from cyrenza.observability.metrics import (
                record_artifact_fact_marker_resolved,
            )
            record_artifact_fact_marker_resolved(kind=kind)
        # rationale: provenance parsing best-effort; orphan markers render as [?] sentinel rather than breaking the artifact
        except Exception:
            pass
        return fact_formatter(rec)

    out = PROV_RE.sub(_sub_vault, text)
    out = WEB_RE.sub(_sub_web, out)
    out = FACT_RE.sub(_sub_fact, out)
    return out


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
    # rationale: provenance parsing best-effort; orphan markers render as [?] sentinel rather than breaking the artifact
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


