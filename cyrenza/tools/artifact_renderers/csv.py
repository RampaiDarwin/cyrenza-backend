"""CSV renderer (Tranche 7)."""

from __future__ import annotations

from cyrenza.tools.artifact_renderers import RenderSpec, register


class CsvRenderer:
    @property
    def format(self) -> str:
        return "csv"

    def render(self, spec: RenderSpec) -> bytes:
        from cyrenza.tools.create_artifact import _create_csv
        return _create_csv(spec.table_data, spec.content)


register(CsvRenderer())
