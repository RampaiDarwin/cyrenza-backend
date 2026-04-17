"""PPTX renderer (Tranche 7)."""

from __future__ import annotations

from cyrenza.tools.artifact_renderers import RenderSpec, register


class PptxRenderer:
    @property
    def format(self) -> str:
        return "pptx"

    def render(self, spec: RenderSpec) -> bytes:
        from cyrenza.tools.create_artifact import _create_pptx
        return _create_pptx(
            spec.title, spec.content, spec.sections,
            branding=spec.branding, charts=spec.charts,
            agent_name=spec.agent_name,
            professional_format=spec.professional_format,
            web_source_metadata=spec.web_source_metadata,
        )


register(PptxRenderer())
