"""Shared provenance text-pass for non-rich renderers (Tranche 10 10B;
Web Sources appendix added in Remediation Phase 3).

DOCX + PDF both currently delegate to the legacy markdown→docx /
markdown→pdf builders that don't natively support footnote
primitives. We get the citation visibility win by:

1. Replacing every ``[PROV:...]`` / ``[WEB:...]`` marker with a
   compact ``[N]`` / ``[WN]`` superscript-style ref.
2. Appending a ``Sources`` section for vault citations (chunk +
   source_file_id + page).
3. Appending a separate ``Web Sources`` section for web citations
   (domain + accessed date). The URL is NOT rendered verbatim in
   DOCX/PDF per D3 — it lives in the persisted ``provenance_detail``
   JSONB and the FE can surface it on hover / in a sidebar.

Native DOCX footnote objects + PDF clickable anchors ship in a
follow-up.
"""

from __future__ import annotations

from cyrenza.tools.artifact_synthesis.provenance import (
    FactProvenanceRecord,
    ProvenanceRecord,
    WebProvenanceRecord,
    parse_provenance,
    replace_markers,
)


def apply_provenance_text_pass(
    text: str, *, render_format: str = "unknown",
) -> str:
    """Return ``text`` with markers replaced + a ``Sources`` section
    (plus a ``Web Sources`` section when any web markers were
    present) appended. No-op when no markers are found.

    ``render_format`` is forwarded to :func:`replace_markers` for the
    orphan-marker counter label (Remediation A1). Callers should pass
    their own format (``docx`` / ``pdf``).
    """
    if not text:
        return text
    pmap = parse_provenance(text)
    if (
        not pmap.records
        and not pmap.web_records
        and not pmap.fact_records
    ):
        return text

    def _short_vault(rec: ProvenanceRecord) -> str:
        return f"[{rec.short_ref()}]"

    def _short_web(rec: WebProvenanceRecord) -> str:
        return f"[{rec.short_ref()}]"

    def _short_fact(rec: FactProvenanceRecord) -> str:
        return f"[{rec.short_ref()}]"

    body = replace_markers(
        text, pmap,
        formatter=_short_vault,
        web_formatter=_short_web,
        fact_formatter=_short_fact,
        render_format=render_format,
    )

    sections: list[str] = [body]
    if pmap.records:
        sections.append("")
        sections.append("## Sources")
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
                return " — primary source"
            if tier == TIER_SECONDARY:
                return " — secondary source"
            if tier == TIER_UNTRUSTED:
                return " — UNTRUSTED"
            return ""

        sections.append("")
        sections.append("## Web Sources")
        sections.append("")
        sections.extend(
            f"[{rec.short_ref()}] {rec.domain} "
            f"(accessed {rec.accessed_date}){_badge(rec.trust_tier)}"
            for rec in pmap.web_records
        )
    if pmap.fact_records:
        # T11.P5 — structured-facts appendix. Labelled distinctly
        # from Web Sources so a reader skimming the document knows
        # whether a claim came from a narrative source or a
        # structured-fact aggregation.
        sections.append("")
        sections.append("## Key Facts")
        sections.append("")
        sections.extend(
            f"[{rec.short_ref()}] {rec.source_id} ({rec.kind.replace('_', ' ')})"
            for rec in pmap.fact_records
        )
    return "\n".join(sections)
