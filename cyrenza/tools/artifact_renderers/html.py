"""HTML renderer (Tranche 7, extended Tranche 10;
Remediation Phase 3 adds Web Sources drawer).

Replaces inline markers with anchor-linked superscripts:

    [PROV:...]  →  <sup class="prov-ref"><a href="#prov-N">[N]</a></sup>
    [WEB:...]   →  <sup class="web-ref"><a href="#web-N">[WN]</a></sup>

Appends two ``<aside>`` drawers that the FE can surface as side-
panels: one listing vault sources with file_id/chunk_id/page, one
listing web sources with domain + access date. Per D3 the URL is
NOT rendered inline — the FE reads ``provenance_detail`` via the
existing ``GET /v1/artifacts/{id}/provenance`` endpoint to populate
hover tooltips.
"""

from __future__ import annotations

import html as _html

from cyrenza.tools.artifact_renderers import RenderSpec, register
from cyrenza.tools.artifact_synthesis.provenance import (
    FactProvenanceRecord,
    ProvenanceRecord,
    WebProvenanceRecord,
    parse_provenance,
    replace_markers,
)


class HtmlRenderer:
    @property
    def format(self) -> str:
        return "html"

    def render(self, spec: RenderSpec) -> bytes:
        text = spec.content or ""
        pmap = parse_provenance(text)
        if (
            not pmap.records
            and not pmap.web_records
            and not pmap.fact_records
        ):
            return text.encode("utf-8")

        def _html_sup_vault(rec: ProvenanceRecord) -> str:
            n = rec.short_ref()
            return (
                f'<sup class="prov-ref"><a href="#prov-{n}" '
                f'data-marker-id="{rec.marker_id}">[{n}]</a></sup>'
            )

        def _html_sup_web(rec: WebProvenanceRecord) -> str:
            n = rec.short_ref()
            return (
                f'<sup class="web-ref"><a href="#web-{n}" '
                f'data-marker-id="{rec.marker_id}">[{n}]</a></sup>'
            )

        def _html_sup_fact(rec: FactProvenanceRecord) -> str:
            # T11.P5 — distinct class so FE can style fact refs
            # separately (e.g. icon badge for structured facts).
            n = rec.short_ref()
            return (
                f'<sup class="fact-ref"><a href="#fact-{n}" '
                f'data-marker-id="{rec.marker_id}" '
                f'data-fact-kind="{rec.kind}">[{n}]</a></sup>'
            )

        body = replace_markers(
            text, pmap,
            formatter=_html_sup_vault,
            web_formatter=_html_sup_web,
            fact_formatter=_html_sup_fact,
            render_format="html",
        )
        out: list[str] = [body]
        if pmap.records:
            drawer_items = "\n".join(
                f'  <li id="prov-{rec.short_ref()}" data-marker-id="{rec.marker_id}">'
                f'[{rec.short_ref()}] '
                f'source_file_id=<code>{_html.escape(rec.source_file_id)}</code>, '
                f'chunk_id=<code>{_html.escape(rec.chunk_id)}</code>, '
                f'page={rec.page}'
                f"</li>"
                for rec in pmap.records
            )
            out.append(
                "\n\n<aside id=\"provenance-drawer\" class=\"prov-sources\">"
                "\n  <h3>Sources</h3>\n  <ol>\n"
                f"{drawer_items}\n"
                "  </ol>\n</aside>"
            )
        if pmap.web_records:
            try:
                from cyrenza.observability.metrics import (
                    record_artifact_citation_shadow_diff,
                )
                record_artifact_citation_shadow_diff(stage="render")
            # rationale: renderer guard; wrapped by artifact_integrity.verify_artifact_produced at the outer boundary
            except Exception:
                pass
            # T11.P4 — emit trust_tier on the drawer element so the
            # FE can CSS-style the row (e.g. green-dot primary
            # sources, red-outline untrusted). ``data-trust-tier``
            # is the integer tier; ``data-trust-label`` is the
            # human-readable string (``primary`` / ``secondary`` /
            # ``unclassified`` / ``untrusted``).
            from cyrenza.tools._backends._trust import tier_label

            def _trust_attrs(rec) -> str:
                return (
                    f' data-trust-tier="{rec.trust_tier}"'
                    f' data-trust-label="{_html.escape(tier_label(rec.trust_tier))}"'
                )
            # T12.P1 — attach title + URL + published_at when the
            # turn log carried them; keep the domain + accessed_date
            # as a fallback and embed the URL as an anchor (D3: URL
            # lives in hover / footnote).
            _meta = spec.web_source_metadata or {}
            _web_li: list[str] = []
            for rec in pmap.web_records:
                _hit = _meta.get(rec.url_hash) or {}
                _title = _hit.get("title") or ""
                _url = _hit.get("url") or ""
                _pub = _hit.get("published_at") or ""
                # Title segment — wrap the title in an <a> so clicks
                # hit the source; hover shows the URL.
                if _title and _url:
                    title_html = (
                        f'<span class="web-title">'
                        f'<a href="{_html.escape(_url)}" target="_blank" '
                        f'rel="noopener noreferrer">'
                        f'{_html.escape(_title)}</a>'
                        f"</span> "
                    )
                else:
                    title_html = ""
                date_html = (
                    f'<span class="web-published">({_html.escape(_pub)})</span>'
                    if _pub else
                    f'<span class="web-accessed">'
                    f'(accessed {_html.escape(rec.accessed_date)})</span>'
                )
                _web_li.append(
                    f'  <li id="web-{rec.short_ref()}" '
                    f'data-marker-id="{rec.marker_id}"'
                    f'{_trust_attrs(rec)}>'
                    f'[{rec.short_ref()}] '
                    f'<span class="web-domain">{_html.escape(rec.domain)}</span> '
                    f'{title_html}{date_html}'
                    f"</li>"
                )
            web_items = "\n".join(_web_li)
            out.append(
                "\n\n<aside id=\"web-sources-drawer\" class=\"web-sources\">"
                "\n  <h3>Web Sources</h3>\n  <ol>\n"
                f"{web_items}\n"
                "  </ol>\n</aside>"
            )
        if pmap.fact_records:
            # T11.P5 — Key Facts drawer. data-fact-kind on each li
            # lets the FE style knowledge-graph / answer-box /
            # aggregate differently (icon, badge, etc.) without
            # another round trip.
            fact_items = "\n".join(
                f'  <li id="fact-{rec.short_ref()}" '
                f'data-marker-id="{rec.marker_id}" '
                f'data-fact-kind="{_html.escape(rec.kind)}">'
                f'[{rec.short_ref()}] '
                f'<span class="fact-source">{_html.escape(rec.source_id)}</span> '
                f'<span class="fact-kind">({_html.escape(rec.kind.replace("_", " "))})</span>'
                f"</li>"
                for rec in pmap.fact_records
            )
            out.append(
                "\n\n<aside id=\"key-facts-drawer\" class=\"key-facts\">"
                "\n  <h3>Key Facts</h3>\n  <ol>\n"
                f"{fact_items}\n"
                "  </ol>\n</aside>"
            )
        return "".join(out).encode("utf-8")


register(HtmlRenderer())
