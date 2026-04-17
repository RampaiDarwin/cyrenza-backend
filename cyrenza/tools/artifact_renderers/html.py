"""HTML renderer (Tranche 7, extended Tranche 10).

Tranche 10 — replaces inline ``[PROV:...]`` markers with anchor-
linked superscripts and appends a ``<aside id="provenance-drawer">``
that the FE can open as a sources sidebar.
"""

from __future__ import annotations

import html as _html

from cyrenza.tools.artifact_renderers import RenderSpec, register
from cyrenza.tools.artifact_synthesis.provenance import (
    ProvenanceRecord, parse_provenance, replace_markers,
)


class HtmlRenderer:
    @property
    def format(self) -> str:
        return "html"

    def render(self, spec: RenderSpec) -> bytes:
        text = spec.content or ""
        pmap = parse_provenance(text)
        if not pmap.records:
            return text.encode("utf-8")

        def _html_sup(rec: ProvenanceRecord) -> str:
            n = rec.short_ref()
            return (
                f'<sup class="prov-ref"><a href="#prov-{n}" '
                f'data-marker-id="{rec.marker_id}">[{n}]</a></sup>'
            )

        body = replace_markers(
            text, pmap, formatter=_html_sup, render_format="html",
        )
        drawer_items = "\n".join(
            f'  <li id="prov-{rec.short_ref()}" data-marker-id="{rec.marker_id}">'
            f'[{rec.short_ref()}] '
            f'source_file_id=<code>{_html.escape(rec.source_file_id)}</code>, '
            f'chunk_id=<code>{_html.escape(rec.chunk_id)}</code>, '
            f'page={rec.page}'
            f"</li>"
            for rec in pmap.records
        )
        drawer = (
            "\n\n<aside id=\"provenance-drawer\" class=\"prov-sources\">"
            "\n  <h3>Sources</h3>\n  <ol>\n"
            f"{drawer_items}\n"
            "  </ol>\n</aside>"
        )
        return (body + drawer).encode("utf-8")


register(HtmlRenderer())
