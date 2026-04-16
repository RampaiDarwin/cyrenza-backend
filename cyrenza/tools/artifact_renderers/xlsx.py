"""XLSX renderer (Tranche 7)."""

from __future__ import annotations

from cyrenza.tools.artifact_renderers import RenderSpec, register


class XlsxRenderer:
    @property
    def format(self) -> str:
        return "xlsx"

    def render(self, spec: RenderSpec) -> bytes:
        from cyrenza.tools.create_artifact import _create_xlsx
        return _create_xlsx(spec.title, spec.table_data, spec.content)


register(XlsxRenderer())
