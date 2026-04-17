"""Markdown renderer (Tranche 7, extended Tranche 10).

Tranche 10 — replaces inline ``[PROV:chunk_id:source_file_id:page]``
markers with markdown footnote references (``[^p1]``) and appends a
``## Sources`` section at the end listing every cited source.
"""

from __future__ import annotations

from cyrenza.tools.artifact_renderers import RenderSpec, register
from cyrenza.tools.artifact_synthesis.provenance import (
    ProvenanceRecord, parse_provenance, replace_markers,
)


class MarkdownRenderer:
    @property
    def format(self) -> str:
        return "markdown"

    def render(self, spec: RenderSpec) -> bytes:
        text = spec.content or ""
        pmap = parse_provenance(text)
        if not pmap.records:
            return text.encode("utf-8")

        def _md_ref(rec: ProvenanceRecord) -> str:
            return f"[^p{rec.short_ref()}]"

        body = replace_markers(
            text, pmap, formatter=_md_ref, render_format="markdown",
        )
        sources = "\n\n## Sources\n\n" + "\n".join(
            f"[^p{rec.short_ref()}]: source_file_id={rec.source_file_id}, "
            f"chunk_id={rec.chunk_id}, page={rec.page}"
            for rec in pmap.records
        )
        return (body + sources).encode("utf-8")


register(MarkdownRenderer())
