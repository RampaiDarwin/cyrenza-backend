"""XLSX renderer (Tranche 7).

PR4.E2 — like the DOCX/PDF renderers, the XLSX path now runs the
provenance text pass over ``spec.content`` so that any inline citation
markers ([PROV:...] / [WEB:...] / [FACT:...]) become compact ``[N]``
references and the Sources / Web Sources / Key Facts appendices are
emitted alongside the body. Without this, an XLSX whose content
includes narrative cells used to ship raw markers as literal strings,
inconsistent with the DOCX/PDF render of the same artifact.

Cells inside ``spec.table_data`` are also passed through so a markup
that landed inside a tabular row gets the same superscript treatment.
"""

from __future__ import annotations

from typing import Any

from cyrenza.tools.artifact_renderers import RenderSpec, register
from cyrenza.tools.artifact_renderers._provenance_text import (
    apply_provenance_text_pass,
)
from cyrenza.tools.artifact_synthesis.provenance import (
    MARKER_REGISTRY,
)


def _strip_markers_in_cells(table_data: dict | None) -> dict | None:
    """Remove inline citation markers from every string cell. Body
    text gets superscript treatment via ``apply_provenance_text_pass``;
    cells get a simpler strip because a multi-marker cell ``$12M
    [PROV:abc:d:1][WEB:ef:slate:2026-01-02]`` reads awkwardly as
    ``$12M [1][W1]`` and the appendix already captures the sources.
    Deep-copies so callers' input isn't surprised."""
    if not table_data:
        return table_data
    import copy
    out = copy.deepcopy(table_data)

    def _strip(value: str) -> str:
        cleaned = value
        for marker_type in MARKER_REGISTRY:
            cleaned = marker_type.regex.sub("", cleaned)
        # Trim whitespace orphaned by the strip — e.g. "Revenue [PROV:...]"
        # would otherwise become "Revenue " with a trailing space.
        return cleaned.strip()

    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            for k, v in list(node.items()):
                if isinstance(v, str):
                    if any(mt.regex.search(v) for mt in MARKER_REGISTRY):
                        node[k] = _strip(v)
                else:
                    _walk(v)
        elif isinstance(node, list):
            for i, item in enumerate(node):
                if isinstance(item, str):
                    if any(mt.regex.search(item) for mt in MARKER_REGISTRY):
                        node[i] = _strip(item)
                else:
                    _walk(item)

    _walk(out)
    return out


class XlsxRenderer:
    @property
    def format(self) -> str:
        return "xlsx"

    def render(self, spec: RenderSpec) -> bytes:
        from cyrenza.tools.create_artifact import _create_xlsx
        rendered_content = apply_provenance_text_pass(
            spec.content or "", render_format="xlsx",
            web_source_metadata=spec.web_source_metadata,
        )
        rendered_table = _strip_markers_in_cells(spec.table_data)
        return _create_xlsx(spec.title, rendered_table, rendered_content)


register(XlsxRenderer())
