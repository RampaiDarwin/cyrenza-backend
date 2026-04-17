"""DOCX renderer (Tranche 7, extended Tranche 10).

Tranche 10 — pre-processes ``[PROV:...]`` markers into compact
``[N]`` superscripts and appends a ``Sources`` section before
delegating to the legacy ``_create_docx`` builder. Native Word
footnote objects ship in a follow-up; the current implementation
gives users the citation list inline + at the end of the document.
"""

from __future__ import annotations

from cyrenza.tools.artifact_renderers import RenderSpec, register
from cyrenza.tools.artifact_renderers._provenance_text import (
    apply_provenance_text_pass,
)


class DocxRenderer:
    @property
    def format(self) -> str:
        return "docx"

    def render(self, spec: RenderSpec) -> bytes:
        from cyrenza.tools.create_artifact import _create_docx
        rendered_content = apply_provenance_text_pass(
            spec.content or "", render_format="docx",
            web_source_metadata=spec.web_source_metadata,
        )
        return _create_docx(
            spec.title, rendered_content, spec.sections,
            branding=spec.branding, charts=spec.charts,
            agent_name=spec.agent_name,
            professional_format=spec.professional_format,
        )


register(DocxRenderer())
