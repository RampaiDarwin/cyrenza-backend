"""Streaming citation-marker extraction for chat responses.

The agent emits three inline citation grammars, sharing a single
registry in ``cyrenza/tools/artifact_synthesis/provenance.py``:

* ``[PROV:chunk_id:source_file_id:page]`` — vault chunk.
* ``[WEB:url_hash:domain:YYYY-MM-DD]``   — web page.
* ``[FACT:fact_id:source_id:kind]``       — structured fact.

This module consumes provider ``text_delta`` chunks as they arrive,
replaces each complete marker with a short reference that matches
the artifact-render convention so chat and artifact citations look
like the same thing:

* PROV → ``[^N]``   (plain numeric, matches artifact ``[1]``)
* WEB  → ``[^WN]``  (matches artifact ``[W1]``)
* FACT → ``[^FN]``  (matches artifact ``[F1]``)

Per-kind ordinal sequences are independent so the rendered chat reads
``[^1] [^2] [^W1] [^F1]`` exactly like the artifact body.

Markers can straddle a provider chunk boundary — the LLM streams
tokens, not regex-safe substrings — so the buffer holds trailing
text only when it looks like an in-progress marker. Ordinary brackets
(``[ESTIMATE]``, ``[note]``) flow through without latency because the
incomplete-marker regex only latches on prefixes that could grow into
``PROV:``, ``WEB:``, or ``FACT:``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

from cyrenza.tools.artifact_synthesis.provenance import (
    MARKER_REGISTRY,
    SOURCE_TYPE_FACT,
    SOURCE_TYPE_VAULT,
    SOURCE_TYPE_WEB,
    FactProvenanceRecord,
    ProvenanceRecord,
    WebProvenanceRecord,
)

# Citation kinds exposed on InlineCitation and in the FE payload.
# Aligned with the source_type column the registry uses, but the
# ``"prov"`` spelling matches the historical InlineCitation contract
# and the frontend superscript ``[^N]`` rendering. The registry key
# ``"vault"`` is carried on ``source_type`` for callers that need to
# join back to ``ArtifactProvenanceRow``.
CitationKind = Literal["prov", "web", "fact"]


_SOURCE_TYPE_TO_KIND: dict[str, CitationKind] = {
    SOURCE_TYPE_VAULT: "prov",
    SOURCE_TYPE_WEB: "web",
    SOURCE_TYPE_FACT: "fact",
}


# Incomplete-marker guard. Matches a trailing fragment that could
# still grow into any of the three registered grammars OR any of the
# decoration patterns we strip server-side. The regex is an alternation
# of every kind's incomplete prefix so a stream that flushes
# mid-``[WEB:...`` or mid-``[CONFIDENCE:...`` is held back exactly the
# same way the original PROV-only buffer handled mid-``[PROV:...``.
#
# A trailing ``[`` with any other letter (``[n``, ``[1``) does *not*
# match — ordinary brackets flow through without latency.
_INCOMPLETE_MARKER_RE = re.compile(
    r"\[(?:"
    r"P(?:R(?:O(?:V(?::[^\]]*)?)?)?)?"                   # PROV prefixes
    r"|W(?:E(?:B(?::[^\]]*)?)?)?"                        # WEB prefixes
    r"|F(?:A(?:C(?:T(?::[^\]]*)?)?)?)?"                  # FACT prefixes
    # 2026-05 — hold-back decoration markers we strip server-side so
    # split chunks like "[CONFI" + "DENCE:high:...]" don't leak the
    # opening bracket through to the FE before the strip can match.
    r"|C(?:O(?:N(?:F(?:I(?:D(?:E(?:N(?:C(?:E(?::[^\]]*)?)?)?)?)?)?)?)?)?)?"  # CONFIDENCE
    r"|E(?:S(?:T(?:I(?:M(?:A(?:T(?:E)?)?)?)?)?)?)?"      # ESTIMATE
    r"|U(?:N(?:V(?:E(?:R(?:I(?:F(?:I(?:E(?:D)?)?)?)?)?)?)?)?)?"  # UNVERIFIED
    r"|V(?:E(?:R(?:I(?:F(?:Y)?)?)?)?)?"                  # VERIFY
    r"|S(?:P(?:E(?:C(?:I(?:A(?:L(?:I(?:S(?:T(?: (?:R(?:E(?:V(?:I(?:E(?:W)?)?)?)?)?)?)?)?)?)?)?)?)?)?)?)?"  # SPECIALIST REVIEW
    r")?$"
)


# 2026-05 — decoration markers the model still emits despite the
# system-prompt prohibition. Belt-and-suspenders strip so the user
# never sees them even when the model leaks them. The list mirrors
# every marker pattern the May 2026 cleanup explicitly removed from
# the directives:
#   [CONFIDENCE:level:reason]   — replaced by prose calibration
#   [ESTIMATE], [UNVERIFIED]    — replaced by prose uncertainty statements
#   [VERIFY], [SPECIALIST REVIEW] — older bracket-tag patterns from the
#                                   GLOBAL_PREAMBLE that were also removed.
# We strip aggressively but conservatively: only the literal patterns
# above. Any other bracketed content (citation markers PROV/WEB/FACT/
# FIRM/CONSULT, domain-native markers, defined-term tags like [Contract])
# flows through untouched.
_DECORATION_MARKER_RE = re.compile(
    r"\[CONFIDENCE:[^\]]*\]"
    r"|\[ESTIMATE\]"
    r"|\[UNVERIFIED\]"
    r"|\[VERIFY\]"
    r"|\[SPECIALIST REVIEW\]"
)


def _strip_decoration_markers(text: str) -> str:
    """Remove decoration markers from the visible text. Also collapses
    any double-space artifact left behind ("X [CONFIDENCE:...] Y" → "X
    Y" not "X  Y") and trims trailing whitespace before sentence-end
    punctuation so a stripped marker at the end of a sentence doesn't
    leave a floating space before the period."""
    if not text:
        return text
    out = _DECORATION_MARKER_RE.sub("", text)
    # Collapse runs of internal whitespace to a single space; preserve
    # newlines and other intentional whitespace.
    out = re.sub(r"[ \t]{2,}", " ", out)
    # Tidy "word ." → "word."
    out = re.sub(r"[ \t]+([.,;:!?])", r"\1", out)
    return out


@dataclass
class InlineCitation:
    """One cited source, emitted as a citation delta and aggregated on message_delta.

    The shape is intentionally flat: FE consumers inspect ``kind`` to
    decide which fields to display. Keeping a single dataclass (rather
    than a discriminated union of three) matches the persisted
    ``MessageRow.metadata.inline_citations`` JSONB shape — one list,
    one schema.
    """

    ordinal: int                  # 1-indexed position among this citation kind
    marker_id: str                # stable 12-char hash of the triple
    kind: CitationKind            # "prov" | "web" | "fact"
    source_type: str              # registry source_type: "vault" | "web" | "fact"

    # PROV payload (present when kind == "prov", empty otherwise)
    chunk_id: str = ""
    source_file_id: str = ""
    page: int = 0

    # WEB payload (present when kind == "web")
    url_hash: str = ""
    domain: str = ""
    accessed_date: str = ""
    trust_tier: int = 3

    # FACT payload (present when kind == "fact")
    fact_id: str = ""
    source_id: str = ""
    kind_subtype: str = ""        # knowledge_graph | answer_box | aggregate

    def short_ref(self) -> str:
        """The ``[^...]`` reference rendered into the cleaned text.

        Kept as a method so any renderer-side divergence (e.g. a future
        plain-text mode) has a single call site to override.
        """
        if self.kind == "prov":
            return f"[^{self.ordinal}]"
        if self.kind == "web":
            return f"[^W{self.ordinal}]"
        return f"[^F{self.ordinal}]"

    def as_dict(self) -> dict[str, Any]:
        """Persisted / wire representation.

        Keys are chosen for stability across releases — the FE reads
        ``kind`` first and picks the right card renderer. Only the
        populated fields for this citation's kind are emitted so the
        FE never has to discriminate zero-values from real ones.
        """
        base: dict[str, Any] = {
            "ordinal": self.ordinal,
            "marker_id": self.marker_id,
            "kind": self.kind,
            "source_type": self.source_type,
        }
        if self.kind == "prov":
            base["chunk_id"] = self.chunk_id
            base["source_file_id"] = self.source_file_id
            base["page"] = self.page
        elif self.kind == "web":
            base["url_hash"] = self.url_hash
            base["domain"] = self.domain
            base["accessed_date"] = self.accessed_date
            base["trust_tier"] = self.trust_tier
        else:  # fact
            base["fact_id"] = self.fact_id
            base["source_id"] = self.source_id
            base["kind_subtype"] = self.kind_subtype
        return base


def _citation_from_record(
    record: ProvenanceRecord | WebProvenanceRecord | FactProvenanceRecord,
    ordinal: int,
) -> InlineCitation:
    """Build an :class:`InlineCitation` from the registry-produced record.

    The registry's ``parse_match`` callable already did the hard work
    of extracting fields + computing the stable marker_id. We only need
    to remap into the flat InlineCitation shape and assign the 1-indexed
    ordinal the buffer tracks per-kind.
    """
    if isinstance(record, ProvenanceRecord):
        return InlineCitation(
            ordinal=ordinal,
            marker_id=record.marker_id,
            kind="prov",
            source_type=record.source_type,
            chunk_id=record.chunk_id,
            source_file_id=record.source_file_id,
            page=record.page,
        )
    if isinstance(record, WebProvenanceRecord):
        return InlineCitation(
            ordinal=ordinal,
            marker_id=record.marker_id,
            kind="web",
            source_type=record.source_type,
            url_hash=record.url_hash,
            domain=record.domain,
            accessed_date=record.accessed_date,
            trust_tier=record.trust_tier,
        )
    return InlineCitation(
        ordinal=ordinal,
        marker_id=record.marker_id,
        kind="fact",
        source_type=record.source_type,
        fact_id=record.fact_id,
        source_id=record.source_id,
        kind_subtype=record.kind,
    )


@dataclass
class _BufferState:
    """Internal per-kind tracking. Not exposed to callers."""
    next_ordinal: int = 1
    # (kind, marker_id) -> InlineCitation — dedup across a whole turn.
    citations: dict[str, InlineCitation] = field(default_factory=dict)


class StreamCitationBuffer:
    """Stateful consumer of streaming text — all three citation kinds.

    Feed each ``text_delta`` from the provider. Returns cleaned text
    (markers replaced with the appropriate ``[^...]`` reference) plus
    the citations seen for the first time in this chunk. Holds text
    only when the trailing characters look like a half-delivered
    marker of any registered kind.

    Keyed by ``(kind, marker_id)`` so the 12-char SHA256 prefix can
    safely collide across PROV / WEB / FACT without merging distinct
    citations into one slot.
    """

    def __init__(self) -> None:
        self._pending: str = ""
        # Per-kind state: ordinal counter + dedup map.
        self._state: dict[CitationKind, _BufferState] = {
            "prov": _BufferState(),
            "web": _BufferState(),
            "fact": _BufferState(),
        }
        # Global order of first-appearance across all kinds — used to
        # return citations in the order the model actually cited them.
        self._first_appearance: list[tuple[CitationKind, str]] = []

    def feed(self, chunk: str) -> tuple[str, list[InlineCitation]]:
        """Consume a chunk of streaming text.

        Returns ``(clean_text, new_citations)``. ``clean_text`` may be
        empty when the entire chunk was buffered (an in-progress marker
        that hasn't closed yet). ``new_citations`` are the citations
        seen for the first time in this chunk — the first occurrence
        of each ``(kind, marker_id)`` pair — in the order the markers
        appeared in the text.
        """
        if not chunk:
            return "", []

        text = self._pending + chunk
        self._pending = ""

        # Hold back the tail if it looks like an in-progress marker
        # of any registered kind OR a decoration marker we strip
        # server-side. Ordinary brackets don't match.
        tail_match = _INCOMPLETE_MARKER_RE.search(text)
        if tail_match is not None:
            start = tail_match.start()
            # Pull any preceding whitespace into pending too. Reason:
            # when the held-back fragment turns out to be a stripped
            # decoration marker (CONFIDENCE / ESTIMATE / etc.), the
            # adjacent whitespace must vanish with it — otherwise
            # sentence-end punctuation in the next chunk lands after
            # a stray space ("Result is solid ." instead of "Result
            # is solid."). When the fragment is a real citation
            # marker, the whitespace returns to the text on the next
            # chunk and the citation processing preserves it normally.
            while start > 0 and text[start - 1] in " \t":
                start -= 1
            self._pending = text[start:]
            text = text[:start]

        if not text:
            return "", []

        # 2026-05 — strip decoration markers (CONFIDENCE / ESTIMATE /
        # UNVERIFIED / VERIFY / SPECIALIST REVIEW) BEFORE the citation
        # marker pass so they never reach the FE, even when the model
        # leaks them despite the prompt prohibition. The hold-back
        # logic above ensures split-across-chunks markers get assembled
        # in `pending` before the strip runs.
        text = _strip_decoration_markers(text)
        if not text:
            return "", []

        # Collect every complete marker across all registered kinds.
        # Each entry: (start, end, match, marker_type). Sorted by
        # position so we can walk text front-to-back in one pass.
        hits: list[tuple[int, int, re.Match[str], Any]] = []
        for marker_type in MARKER_REGISTRY:
            for m in marker_type.regex.finditer(text):
                hits.append((m.start(), m.end(), m, marker_type))
        hits.sort(key=lambda h: h[0])

        new_citations: list[InlineCitation] = []
        out_parts: list[str] = []
        cursor = 0
        for start, end, match, marker_type in hits:
            # The three grammars don't overlap — they start with
            # different literal prefixes — so a later hit that starts
            # before our cursor would indicate a bug in a registered
            # regex. Defensive skip keeps output monotonic.
            if start < cursor:
                continue

            out_parts.append(text[cursor:start])

            kind = _SOURCE_TYPE_TO_KIND[marker_type.source_type]
            state = self._state[kind]

            # Provisional ordinal for the registry's parse_match — we
            # discard it if the (kind, marker_id) turns out to already
            # exist. Keeps the ordinal counter incrementing only for
            # genuinely new citations.
            provisional_ordinal = state.next_ordinal
            record = marker_type.parse_match(match, provisional_ordinal)
            marker_id = record.marker_id
            key = marker_id

            existing = state.citations.get(key)
            if existing is None:
                citation = _citation_from_record(record, provisional_ordinal)
                state.citations[key] = citation
                state.next_ordinal += 1
                self._first_appearance.append((kind, marker_id))
                new_citations.append(citation)
                out_parts.append(citation.short_ref())
            else:
                out_parts.append(existing.short_ref())

            cursor = end

        out_parts.append(text[cursor:])
        return "".join(out_parts), new_citations

    def flush(self) -> tuple[str, list[InlineCitation]]:
        """Drain any held text at end of stream.

        If the pending tail turned out to be a complete marker (the
        stream ended exactly on ``]``), we re-run it through feed. A
        genuinely incomplete marker — stream cut mid-marker — is
        returned as raw text so the user isn't missing visible tokens.
        """
        if not self._pending:
            return "", []
        held = self._pending
        self._pending = ""
        clean, new = self.feed(held)
        if self._pending:
            # Still incomplete — surface the raw tail.
            raw = self._pending
            self._pending = ""
            return clean + raw, new
        return clean, new

    @property
    def citations(self) -> list[InlineCitation]:
        """All unique citations seen so far, in first-appearance order
        across all kinds. This is the order used for the aggregate list
        attached to ``message_delta`` and persisted on the message row."""
        out: list[InlineCitation] = []
        for kind, marker_id in self._first_appearance:
            cit = self._state[kind].citations.get(marker_id)
            if cit is not None:
                out.append(cit)
        return out

    def citations_as_dicts(self) -> list[dict[str, Any]]:
        return [c.as_dict() for c in self.citations]

    def checkpoint(self) -> dict[str, Any]:
        """Private, JSON-safe citation state at a completed tool boundary."""
        from dataclasses import asdict

        return {"pending": self._pending, "citations": [asdict(citation) for citation in self.citations]}

    @classmethod
    def from_checkpoint(cls, checkpoint: dict[str, Any]) -> StreamCitationBuffer:
        buffer = cls()
        buffer._pending = str(checkpoint.get("pending") or "")
        for values in checkpoint.get("citations", []):
            citation = InlineCitation(**values)
            state = buffer._state.get(citation.kind)
            if state is None or citation.ordinal != state.next_ordinal or citation.marker_id in state.citations:
                raise ValueError("Invalid saved citation sequence")
            state.citations[citation.marker_id] = citation
            state.next_ordinal += 1
            buffer._first_appearance.append((citation.kind, citation.marker_id))
        return buffer

    # ------------------------------------------------------------------
    # Orphan detection helpers (Phase 1 step 10 of the remediation plan).
    # ------------------------------------------------------------------

    def citation_tokens_for_orphan_check(self) -> dict[CitationKind, set[str]]:
        """Return the identifier token for each citation, grouped by
        kind, so the caller can cross-check against the turn's tool
        results. Used by the stream pipeline to detect markers that
        cite a chunk / URL / fact that was never returned in-turn."""
        return {
            "prov": {
                c.chunk_id for c in self._state["prov"].citations.values()
                if c.chunk_id
            },
            "web": {
                c.url_hash for c in self._state["web"].citations.values()
                if c.url_hash
            },
            "fact": {
                c.fact_id for c in self._state["fact"].citations.values()
                if c.fact_id
            },
        }


# Back-compat alias for the Phase E2 class name. Tests and any older
# imports continue to work; the class now handles WEB and FACT too.
ProvStreamBuffer = StreamCitationBuffer
