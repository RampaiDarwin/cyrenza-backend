"""JSON renderer (Tranche 7)."""

from __future__ import annotations

from cyrenza.tools.artifact_renderers import RenderSpec, register


class JsonRenderer:
    @property
    def format(self) -> str:
        return "json"

    def render(self, spec: RenderSpec) -> bytes:
        from cyrenza.tools.create_artifact import _create_json
        return _create_json(spec.content, spec.table_data)


register(JsonRenderer())
