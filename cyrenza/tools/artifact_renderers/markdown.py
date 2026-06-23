"""Markdown renderer (Tranche 7, extended Tranche 10;
Remediation Phase 3 adds Web Sources section).

Replaces inline markers with markdown footnote references:

    [PROV:...]  →  [^p1]      (numbered in appearance order)
    [WEB:...]   →  [^w1]      (separate numbering so vault and web
                               refs never collide)

A ``## Sources`` footnote section lists every cited vault source
with its file_id/chunk_id/page; a ``## Web Sources`` footnote
section lists web citations with domain + access date. Sections
only appear when at least one marker of that type was present.
"""

from __future__ import annotations

from cyrenza.tools.artifact_renderers import RenderSpec, register
from cyrenza.tools.artifact_synthesis.provenance import (
    ConsultationProvenanceRecord,
    DomainNativeProvenanceRecord,
    FactProvenanceRecord,
    FirmPriorProvenanceRecord,
    ProvenanceRecord,
    WebProvenanceRecord,
    parse_provenance,
    replace_markers,
)


class MarkdownRenderer:
    @property
    def format(self) -> str:
        return "markdown"

    def render(self, spec: RenderSpec) -> bytes:
        text = spec.content or ""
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
            return text.encode("utf-8")

        def _md_ref_vault(rec: ProvenanceRecord) -> str:
            return f"[^p{rec.short_ref()}]"

        def _md_ref_web(rec: WebProvenanceRecord) -> str:
            # short_ref() already returns "W1" — wrap in the w-prefix
            # footnote id so vault [^p1] and web [^w1] stay separate.
            return f"[^w{rec.ordinal + 1}]"

        def _md_ref_fact(rec: FactProvenanceRecord) -> str:
            # T11.P5 — [^f1] keeps facts in their own numbering
            # space alongside [^p1] and [^w1].
            return f"[^f{rec.ordinal + 1}]"

        def _md_ref_consult(rec: ConsultationProvenanceRecord) -> str:
            return f"[^c{rec.ordinal + 1}]"

        def _md_ref_firm(rec: FirmPriorProvenanceRecord) -> str:
            return f"[^fp{rec.ordinal + 1}]"

        body = replace_markers(
            text, pmap,
            formatter=_md_ref_vault,
            web_formatter=_md_ref_web,
            fact_formatter=_md_ref_fact,
            consultation_formatter=_md_ref_consult,
            firm_formatter=_md_ref_firm,
            render_format="markdown",
        )
        parts: list[str] = [body]
        if pmap.records:
            parts.append("\n\n## Sources\n\n")
            parts.append("\n".join(
                f"[^p{rec.short_ref()}]: source_file_id={rec.source_file_id}, "
                f"chunk_id={rec.chunk_id}, page={rec.page}"
                for rec in pmap.records
            ))
        if pmap.web_records:
            try:
                from cyrenza.observability.metrics import (
                    record_artifact_citation_shadow_diff,
                )
                record_artifact_citation_shadow_diff(stage="render")
            # rationale: renderer guard; wrapped by artifact_integrity.verify_artifact_produced at the outer boundary
            except Exception:
                pass
            from cyrenza.tools._backends._trust import (
                TIER_PRIMARY,
                TIER_SECONDARY,
                TIER_UNTRUSTED,
            )

            def _badge(tier: int) -> str:
                """T11.P4 — inline trust badge as a bolded suffix.
                Markdown renderers are read by humans directly; the
                bold makes tier-1 sources visually distinct. Tier 4
                shows the UNTRUSTED label so the reader doesn't miss
                it on skim."""
                if tier == TIER_PRIMARY:
                    return " **— primary source**"
                if tier == TIER_SECONDARY:
                    return " — secondary source"
                if tier == TIER_UNTRUSTED:
                    return " **— UNTRUSTED**"
                return ""

            parts.append("\n\n## Web Sources\n\n")
            # T12.P1 — title + URL + published_at from the turn log
            # when available; fall back to domain + accessed_date.
            _meta = spec.web_source_metadata or {}
            _web_lines: list[str] = []
            for rec in pmap.web_records:
                _hit = _meta.get(rec.url_hash) or {}
                _title = (_hit.get("title") or "").strip()
                _url = (_hit.get("url") or "").strip()
                _pub = (_hit.get("published_at") or "").strip()
                if _title and _url:
                    date_part = f"({_pub})" if _pub else f"(accessed {rec.accessed_date})"
                    # Link markdown wraps the title so readers can
                    # click through. D3 said "URL in hover/footnote"
                    # — markdown's link syntax renders as both (title
                    # visible, URL on hover in most viewers).
                    _web_lines.append(
                        f"[^w{rec.ordinal + 1}]: {rec.domain} — "
                        f"[{_title}]({_url}) {date_part}"
                        f"{_badge(rec.trust_tier)}"
                    )
                else:
                    _web_lines.append(
                        f"[^w{rec.ordinal + 1}]: {rec.domain} "
                        f"(accessed {rec.accessed_date})"
                        f"{_badge(rec.trust_tier)}"
                    )
            parts.append("\n".join(_web_lines))
        if pmap.fact_records:
            # T11.P5 — structured-facts section, distinct footnote
            # namespace.
            parts.append("\n\n## Key Facts\n\n")
            parts.append("\n".join(
                f"[^f{rec.ordinal + 1}]: {rec.source_id} "
                f"({rec.kind.replace('_', ' ')})"
                for rec in pmap.fact_records
            ))
        # Phase B — Firm Prior Work / Consultations / per-provider
        # Domain Sources footnote sections. Each footnote namespace
        # is distinct so the markdown renderer can be re-parsed
        # unambiguously.
        if pmap.firm_records:
            parts.append("\n\n## Firm Prior Work\n\n")
            parts.append("\n".join(
                f"[^fp{rec.ordinal + 1}]: artifact_id={rec.artifact_id}, "
                f"matter_or_topic={rec.matter_id_or_topic}"
                for rec in pmap.firm_records
            ))
        if pmap.consultation_records:
            parts.append("\n\n## Consulted Specialists\n\n")
            _consult_meta = spec.consultation_metadata or {}
            _consult_lines: list[str] = []
            for rec in pmap.consultation_records:
                _hit = _consult_meta.get(rec.consultation_id) or {}
                _sub_q = (_hit.get("sub_question") or "").strip()
                _conf = _hit.get("confidence")
                _dur = _hit.get("duration_ms")
                _caveats = _hit.get("caveats") or []
                # Footnote body — primary attribution line + tag chips.
                line = (
                    f"[^c{rec.ordinal + 1}]: {rec.to_agent} "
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
                _consult_lines.append(line)
            parts.append("\n".join(_consult_lines))
        _domain_sections: list[tuple[str, str, list[DomainNativeProvenanceRecord]]] = [
            ("Capital IQ Sources", "cap", pmap.capiq_records),
            ("Westlaw Sources", "wl", pmap.westlaw_records),
            ("CoStar Sources", "cs", pmap.costar_records),
        ]
        for heading, footnote_prefix, records in _domain_sections:
            if not records:
                continue
            parts.append(f"\n\n## {heading}\n\n")
            parts.append("\n".join(
                f"[^{footnote_prefix}{rec.ordinal + 1}]: "
                f"resource_id={rec.resource_id}, qualifier={rec.qualifier}"
                for rec in records
            ))
        return "".join(parts).encode("utf-8")


register(MarkdownRenderer())
