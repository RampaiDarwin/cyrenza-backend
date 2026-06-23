"""Shared provenance text-pass for non-rich renderers (Tranche 10 10B;
Web Sources appendix added in Remediation Phase 3; native-footnote
bridge added in Phase G.1, 2026-05-16).

DOCX + PDF both currently delegate to the legacy markdown→docx /
markdown→pdf builders. The text-pass gives them citation visibility
without per-renderer rewrites by:

1. Replacing every ``[PROV:...]`` / ``[WEB:...]`` / ``[FACT:...]`` /
   ``[CONSULT:...]`` / ``[FIRM:...]`` / domain-native marker with a
   compact ``[N]`` / ``[WN]`` / ``[FN]`` / ``[CN]`` / ``[ΦN]`` ref.
2. Appending a ``Sources`` section for vault citations (chunk +
   source_file_id + page).
3. Appending a separate ``Web Sources`` section for web citations
   (domain + accessed date). The URL is NOT rendered verbatim in
   DOCX/PDF per D3 — it lives in the persisted ``provenance_detail``
   JSONB and the FE can surface it on hover / in a sidebar.
4. Appending Key Facts, Firm Prior Work, Consulted Specialists, and
   per-provider Domain Sources sections when those markers are
   present.

Phase G.1 — :func:`compose_native_footnotes` is a parallel entry
point for the DOCX renderer. It returns the body text with each
citation marker replaced by a sentinel token (``﻿FN:<id>﻿``)
plus an ordered list of ``(token_id, footnote_body)`` pairs the DOCX
chrome helper substitutes for real ``w:footnoteReference`` runs at
render time. The sentinel uses U+FEFF (ZWNBSP) so it survives
intermediate text manipulation but never reaches a user's eyes.
"""

from __future__ import annotations

from cyrenza.tools.artifact_synthesis.provenance import (
    FLAG_RE,
    ConsultationProvenanceRecord,
    DomainNativeProvenanceRecord,
    FactProvenanceRecord,
    FirmPriorProvenanceRecord,
    ProvenanceRecord,
    WebProvenanceRecord,
    parse_provenance,
    replace_markers,
)


def apply_provenance_text_pass(
    text: str,
    *,
    render_format: str = "unknown",
    web_source_metadata: dict[str, dict] | None = None,
    consultation_metadata: dict[str, dict] | None = None,
    locale: str | None = None,
) -> str:
    """Return ``text`` with markers replaced + a ``Sources`` section
    (plus ``Web Sources``, ``Key Facts``, ``Firm Prior Work``,
    ``Consulted Specialists``, and per-provider domain sections when
    those markers are present) appended. No-op when no markers are found.

    ``render_format`` is forwarded to :func:`replace_markers` for the
    orphan-marker counter label (Remediation A1). Callers should pass
    their own format (``docx`` / ``pdf``).

    ``web_source_metadata`` (T12.P1) is an optional url_hash →
    {url, title, snippet, published_at} lookup. When a web
    citation's url_hash hits the map, the Web Sources appendix
    row shows the title + publication date alongside the domain
    (closes D3); misses fall back to domain + access_date only.

    ``consultation_metadata`` (Agent Network Effects) is an optional
    consultation_id → {sub_question, answer_summary, confidence,
    caveats, duration_ms} lookup. When a CONSULT marker's
    consultation_id hits the map, the Consulted Specialists appendix
    row shows the sub-question excerpt + confidence badge + caveats
    count + duration; misses fall back to the compact "to (requested
    by from)" attribution.
    """
    if not text:
        return text
    # 2026-06-10 — uncertainty flags become professional parentheticals on
    # the legacy/text path: "(estimate)", "(assumption: basis)",
    # "(unverified)". Applied BEFORE the no-records early return so a
    # flags-only document still converts instead of leaking raw brackets.
    def _flag_inline(m) -> str:
        inner = m.group(0)[1:-1].strip()
        upper = inner.upper()
        if upper.startswith("ASSUMPTION"):
            basis = inner.split(":", 1)[1].strip() if ":" in inner else ""
            return f"(assumption: {basis})" if basis else "(assumption)"
        if upper == "UNVERIFIED":
            return "(unverified)"
        return "(estimate)"

    text = FLAG_RE.sub(_flag_inline, text)
    pmap = parse_provenance(text)
    if (
        not pmap.records
        and not pmap.web_records
        and not pmap.fact_records
        and not pmap.consultation_records
        and not pmap.firm_records
        and not pmap.capiq_records
        and not pmap.westlaw_records
        and not pmap.costar_records
    ):
        return text

    def _short_vault(rec: ProvenanceRecord) -> str:
        return f"[{rec.short_ref()}]"

    def _short_web(rec: WebProvenanceRecord) -> str:
        return f"[{rec.short_ref()}]"

    def _short_fact(rec: FactProvenanceRecord) -> str:
        return f"[{rec.short_ref()}]"

    def _short_consult(rec: ConsultationProvenanceRecord) -> str:
        return f"[{rec.short_ref()}]"

    def _short_firm(rec: FirmPriorProvenanceRecord) -> str:
        return f"[{rec.short_ref()}]"

    body = replace_markers(
        text, pmap,
        formatter=_short_vault,
        web_formatter=_short_web,
        fact_formatter=_short_fact,
        consultation_formatter=_short_consult,
        firm_formatter=_short_firm,
        render_format=render_format,
    )

    # Phase G.5 — locale-aware appendix labels. Pre-G.5 every
    # appendix heading was hard-coded English; a German artifact's
    # body translated correctly but the appendix headings stayed
    # in English.
    from cyrenza.tools.artifact_synthesis.locale_dictionaries import (
        appendix_labels as _appendix_labels,
    )
    _labels = _appendix_labels(locale)

    sections: list[str] = [body]
    if pmap.records:
        sections.append("")
        sections.append(f"## {_labels['sources']}")
        sections.append("")
        sections.extend(
            f"[{rec.short_ref()}] source_file_id={rec.source_file_id}, "
            f"chunk_id={rec.chunk_id}, page={rec.page}"
            for rec in pmap.records
        )
    if pmap.web_records:
        # Phase 3.9 shadow-diff: presence of web_records means the
        # split-appendix render is producing different output than
        # the pre-Phase-3 vault-only appendix would have. Tick once
        # per artifact so dashboards can track rollout adoption.
        try:
            from cyrenza.observability.metrics import (
                record_artifact_citation_shadow_diff,
            )
            record_artifact_citation_shadow_diff(stage="render")
        # rationale: provenance rendering best-effort; orphan markers render as [?] sentinel
        except Exception:
            pass
        # T11.P4 — badge the trust tier so readers can distinguish
        # a Reuters citation from someblog.com. Labels:
        #   tier 1 → " — primary source"
        #   tier 2 → " — secondary source"
        #   tier 4 → " — UNTRUSTED"
        #   tier 3 (unclassified) → no badge (quiet by default)
        from cyrenza.tools._backends._trust import (
            TIER_PRIMARY,
            TIER_SECONDARY,
            TIER_UNTRUSTED,
        )

        def _badge(tier: int) -> str:
            if tier == TIER_PRIMARY:
                return f" — {_labels['primary_source']}"
            if tier == TIER_SECONDARY:
                return f" — {_labels['secondary_source']}"
            if tier == TIER_UNTRUSTED:
                return f" — {_labels['untrusted']}"
            return ""

        sections.append("")
        sections.append(f"## {_labels['web_sources']}")
        sections.append("")
        _meta = web_source_metadata or {}
        for rec in pmap.web_records:
            _hit = _meta.get(rec.url_hash) or {}
            _title = (_hit.get("title") or "").strip()
            _pub = (_hit.get("published_at") or "").strip()
            # Prefer: "[W1] reuters.com — Fed Holds Rates Steady (2026-04-18) — primary source"
            # Fallback: "[W1] reuters.com (accessed 2026-04-18) — primary source"
            if _title:
                date_part = f"({_pub})" if _pub else f"(accessed {rec.accessed_date})"
                sections.append(
                    f"[{rec.short_ref()}] {rec.domain} — {_title} "
                    f"{date_part}{_badge(rec.trust_tier)}"
                )
            else:
                sections.append(
                    f"[{rec.short_ref()}] {rec.domain} "
                    f"(accessed {rec.accessed_date}){_badge(rec.trust_tier)}"
                )
    if pmap.fact_records:
        # T11.P5 — structured-facts appendix. Labelled distinctly
        # from Web Sources so a reader skimming the document knows
        # whether a claim came from a narrative source or a
        # structured-fact aggregation.
        sections.append("")
        sections.append(f"## {_labels['key_facts']}")
        sections.append("")
        sections.extend(
            f"[{rec.short_ref()}] {rec.source_id} ({rec.kind.replace('_', ' ')})"
            for rec in pmap.fact_records
        )

    # Phase B (2026-05-15) — Firm Prior Work, Consultations, and
    # per-provider Domain Sources appendices. Without these, the
    # FIRM / CONSULT / CAPIQ / WESTLAW / COSTAR markers persist to
    # ``artifact_provenance`` but have no rendered appendix surface.
    if pmap.firm_records:
        # Verification-Before-Denial — citations to prior firm-generated
        # artifacts retrieved via firm_knowledge_check.
        sections.append("")
        sections.append(f"## {_labels['firm_prior_work']}")
        sections.append("")
        sections.extend(
            f"[{rec.short_ref()}] artifact_id={rec.artifact_id}, "
            f"matter_or_topic={rec.matter_id_or_topic}"
            for rec in pmap.firm_records
        )
    if pmap.consultation_records:
        # Agent Network Effects — `delegate_to_agent` consultations.
        # The receiver's full reasoning + evidence chain lives in
        # AgentConsultationRow; this appendix surfaces the consultation
        # pair so a reader can trace which specialist contributed what.
        # Rich format reads from ``consultation_metadata``: sub_question
        # excerpt, duration, confidence badge, caveats count.
        sections.append("")
        sections.append(f"## {_labels['consulted_specialists']}")
        sections.append("")
        _consult_meta = consultation_metadata or {}
        for rec in pmap.consultation_records:
            _hit = _consult_meta.get(rec.consultation_id) or {}
            _sub_q = (_hit.get("sub_question") or "").strip()
            _conf = _hit.get("confidence")
            _dur = _hit.get("duration_ms")
            _caveats = _hit.get("caveats") or []
            line = (
                f"[{rec.short_ref()}] {rec.to_agent} "
                f"(requested by {rec.from_agent})"
            )
            extras: list[str] = []
            if _sub_q:
                extras.append(_sub_q)
            if isinstance(_dur, (int, float)):
                extras.append(f"{int(_dur)}ms")
            if isinstance(_conf, (int, float)):
                extras.append(f"confidence {_conf:.2f}")
            if _caveats:
                count = len(_caveats)
                extras.append(
                    f"{count} caveat" + ("s" if count != 1 else "")
                )
            if extras:
                line += " — " + ", ".join(extras)
            sections.append(line)
    # Capability 4 — domain-native data-provider appendices. One
    # section per provider with non-empty records so a reader can
    # group CapIQ / Westlaw / CoStar citations distinctly.
    _domain_sections: list[tuple[str, list[DomainNativeProvenanceRecord]]] = [
        (_labels["capiq_sources"], pmap.capiq_records),
        (_labels["westlaw_sources"], pmap.westlaw_records),
        (_labels["costar_sources"], pmap.costar_records),
    ]
    for heading, records in _domain_sections:
        if not records:
            continue
        sections.append("")
        sections.append(f"## {heading}")
        sections.append("")
        sections.extend(
            f"[{rec.short_ref()}] resource_id={rec.resource_id}, "
            f"qualifier={rec.qualifier}"
            for rec in records
        )
    return "\n".join(sections)


# ---------------------------------------------------------------------------
# Phase G.1 — native-footnote compose path for DOCX.
# ---------------------------------------------------------------------------

# Sentinel uses U+FEFF (ZWNBSP) on both sides + the literal "FN:" infix
# so the in-text replacement is invisible to any printable-character
# heuristic but unambiguously matchable by the renderer.
_FN_SENTINEL_PREFIX = "﻿FN:"
_FN_SENTINEL_SUFFIX = "﻿"


def compose_native_footnotes(
    text: str,
    *,
    web_source_metadata: dict[str, dict] | None = None,
    consultation_metadata: dict[str, dict] | None = None,
) -> tuple[str, list[tuple[int, str]]]:
    """Return ``(body, footnotes)`` for a renderer that supports
    native footnotes (DOCX today; PDF in G.2).

    * ``body`` carries each marker replaced by ``﻿FN:<id>﻿``
      sentinel — the renderer scans for this pattern at output time
      and substitutes a real ``w:footnoteReference``.
    * ``footnotes`` is the ordered list of ``(id, body_text)`` pairs;
      ``id`` matches the integer in the sentinel and starts at 1.

    Markers that fail to parse are passed through unchanged (the
    legacy text-pass handles the orphan-sentinel case).

    No ``## Sources`` appendix is appended — that's the legacy
    bracket-marker render path. The native-footnote path keeps the
    appendix off because the body footnote text itself is the
    citation surface; an extra appendix would duplicate the same
    text twice in the document.
    """
    if not text:
        return text, []

    pmap = parse_provenance(text)
    if not any(
        getattr(pmap, attr) for attr in (
            "records", "web_records", "fact_records",
            "consultation_records", "firm_records",
            "capiq_records", "westlaw_records", "costar_records",
        )
    ):
        return text, []

    footnotes: list[tuple[int, str]] = []
    next_id = 1
    web_meta = web_source_metadata or {}
    consult_meta = consultation_metadata or {}

    def _alloc(body_text: str) -> str:
        nonlocal next_id
        fn_id = next_id
        next_id += 1
        footnotes.append((fn_id, body_text))
        return f"{_FN_SENTINEL_PREFIX}{fn_id}{_FN_SENTINEL_SUFFIX}"

    def _vault_body(rec: ProvenanceRecord) -> str:
        bits = [f"Source file {rec.source_file_id}"]
        if rec.page:
            bits.append(f"p. {rec.page}")
        if rec.chunk_id:
            bits.append(f"chunk {rec.chunk_id}")
        return ", ".join(bits) + "."

    def _web_body(rec: WebProvenanceRecord) -> str:
        hit = web_meta.get(rec.url_hash) or {}
        title = (hit.get("title") or "").strip()
        url = (hit.get("url") or "").strip()
        pub = (hit.get("published_at") or "").strip()
        parts: list[str] = []
        if title:
            parts.append(title)
        parts.append(rec.domain)
        if url and url != rec.domain:
            parts.append(url)
        parts.append(
            f"published {pub}" if pub else f"accessed {rec.accessed_date}"
        )
        return ". ".join(parts) + "."

    def _fact_body(rec: FactProvenanceRecord) -> str:
        kind = rec.kind.replace("_", " ")
        return f"Structured fact ({kind}) from {rec.source_id}."

    def _consult_body(rec: ConsultationProvenanceRecord) -> str:
        hit = consult_meta.get(rec.consultation_id) or {}
        sub_q = (hit.get("sub_question") or "").strip()
        conf = hit.get("confidence")
        parts = [f"Consultation: {rec.to_agent} (requested by {rec.from_agent})"]
        if sub_q:
            parts.append(sub_q)
        if isinstance(conf, (int, float)):
            parts.append(f"confidence {conf:.2f}")
        return ". ".join(parts) + "."

    def _firm_body(rec: FirmPriorProvenanceRecord) -> str:
        return (
            f"Firm prior work: artifact {rec.artifact_id} "
            f"(matter/topic {rec.matter_id_or_topic})."
        )

    def _domain_body(rec: DomainNativeProvenanceRecord) -> str:
        return f"{rec.provider}: {rec.resource_id} ({rec.qualifier})."

    body = replace_markers(
        text, pmap,
        formatter=lambda r: _alloc(_vault_body(r)),
        web_formatter=lambda r: _alloc(_web_body(r)),
        fact_formatter=lambda r: _alloc(_fact_body(r)),
        consultation_formatter=lambda r: _alloc(_consult_body(r)),
        firm_formatter=lambda r: _alloc(_firm_body(r)),
        domain_formatter=lambda r: _alloc(_domain_body(r)),
        render_format="docx",
    )
    # 2026-06-10 — uncertainty flags render as footnotes too. The flags
    # ([ESTIMATE] / [ASSUMPTION: basis] / [UNVERIFIED]) were born in the
    # prompt + quality-gate layer and never got a renderer treatment, so
    # they leaked into finished documents as raw bracket tokens. One
    # citation surface for the reader: superscript → footnote body.
    body = FLAG_RE.sub(lambda m: _alloc(_flag_body(m.group(0))), body)
    return body, footnotes


def _flag_body(token: str) -> str:
    """Footnote/appendix body text for an uncertainty flag token."""
    inner = token[1:-1].strip()
    upper = inner.upper()
    if upper.startswith("ASSUMPTION"):
        basis = inner.split(":", 1)[1].strip() if ":" in inner else ""
        return (
            f"Assumption — {basis}." if basis
            else "Assumption stated by the authoring agent."
        )
    if upper == "UNVERIFIED":
        return "Unverified claim — flagged by the authoring agent for review."
    return (
        "Estimate — derived analysis by the authoring agent; "
        "not sourced from a document."
    )


def split_text_around_footnote_sentinels(
    text: str,
) -> list[tuple[str, int | None]]:
    """Split ``text`` into a list of ``(segment, footnote_id)`` pairs
    suitable for the DOCX inline parser.

    Each segment is plain text; ``footnote_id`` is ``None`` for normal
    runs and the parsed integer for sentinels. The DOCX renderer
    walks this list emitting either inline-markdown runs or
    ``chrome.add_footnote_reference()`` calls.

    Round-trip: ``"".join(seg for seg, fn in result if fn is None)``
    plus the sentinels rebuilds the original input.
    """
    import re

    if _FN_SENTINEL_PREFIX not in text:
        return [(text, None)]
    pattern = re.compile(
        re.escape(_FN_SENTINEL_PREFIX) + r"(\d+)" + re.escape(_FN_SENTINEL_SUFFIX)
    )
    out: list[tuple[str, int | None]] = []
    last_end = 0
    for m in pattern.finditer(text):
        if m.start() > last_end:
            out.append((text[last_end:m.start()], None))
        out.append(("", int(m.group(1))))
        last_end = m.end()
    if last_end < len(text):
        out.append((text[last_end:], None))
    return out
