"""Plain-text renderer (Tranche 7)."""

from __future__ import annotations

from cyrenza.tools.artifact_renderers import RenderSpec, register


class TxtRenderer:
    @property
    def format(self) -> str:
        return "txt"

    def render(self, spec: RenderSpec) -> bytes:
        return (spec.content or "").encode("utf-8")


register(TxtRenderer())
