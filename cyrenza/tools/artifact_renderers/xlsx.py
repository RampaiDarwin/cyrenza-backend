"""XLSX renderer (Tranche 7, rebuilt in Phase G.4 — 2026-05-16).

Phase G.4 rebuild — citation markers in cell values are now
preserved as cell comments rather than stripped, so the workbook
itself carries the citation history. The renderer wrapper:

  1. Passes branding + locale through to ``_create_xlsx`` so the
     workbook picks up tenant primary colour and locale-correct date
     / currency formats.
  2. Computes a ``sources_sheet`` payload from the parsed provenance
     map when markers are present, so every multi-sheet workbook
     gets an automatic Sources tab matching the appendix surface in
     DOCX / PDF / PPTX.
  3. Falls back to ``apply_provenance_text_pass`` over ``spec.content``
     when the body is being used as the narrative — that path still
     emits ``[N]`` bracket markers + a flat sources appendix because
     there's no equivalent of "cell comment" inside a single string
     blob.

Pre-G.4 the renderer stripped every marker from every cell + threw
the citation away. G.4 routes them through ``apply_citation_comment``
inside ``_create_xlsx`` so each cell remembers what supported its
value.
"""

from __future__ import annotations

from typing import Any

from cyrenza.tools.artifact_renderers import RenderSpec, register
from cyrenza.tools.artifact_renderers._provenance_text import (
    apply_provenance_text_pass,
)


class XlsxRenderer:
    @property
    def format(self) -> str:
        return "xlsx"

    def render(self, spec: RenderSpec) -> bytes:
        from cyrenza.tools.artifact_synthesis.provenance import parse_provenance
        from cyrenza.tools.create_artifact import _create_xlsx

        # Phase G.4 — preserve markers in cells; the chrome helper
        # strips them at render time and attaches a cell comment with
        # the original token. Body text still goes through the legacy
        # appendix path for the no-table case.
        rendered_content = apply_provenance_text_pass(
            spec.content or "", render_format="xlsx",
            web_source_metadata=spec.web_source_metadata,
        )

        # Auto-generated Sources sheet — same content as the DOCX /
        # PDF Sources appendix, but rendered as a dedicated tab in
        # the workbook. Only added when there's a multi-sheet
        # workbook AND citation markers are present.
        table_data = spec.table_data
        if table_data and table_data.get("sheets") and not table_data.get(
            "sources_sheet"
        ):
            pmap = parse_provenance(spec.content or "")
            source_lines = _compose_sources_lines(
                pmap, web_meta=spec.web_source_metadata,
            )
            if source_lines:
                # Don't mutate caller's input — shallow copy.
                table_data = dict(table_data)
                table_data["sources_sheet"] = source_lines

        # Branding + locale pass-through for the rebuilt builder.
        branding = spec.branding or {}
        locale = (
            branding.get("locale")
            if isinstance(branding, dict) else None
        )

        return _create_xlsx(
            spec.title, table_data, rendered_content,
            branding=branding, locale=locale,
        )


def _compose_sources_lines(
    pmap: Any,
    *,
    web_meta: dict[str, dict] | None = None,
) -> list[str]:
    """Return one human-readable line per citation in ``pmap``, in
    the order PROV → WEB → FACT → CONSULT → FIRM → CAPIQ / WESTLAW /
    COSTAR. Used to populate the auto-generated Sources sheet."""
    out: list[str] = []
    meta = web_meta or {}
    for rec in pmap.records:
        out.append(
            f"[{rec.short_ref()}] source_file_id={rec.source_file_id}, "
            f"chunk_id={rec.chunk_id}, page={rec.page}"
        )
    for rec in pmap.web_records:
        hit = meta.get(rec.url_hash) or {}
        title = (hit.get("title") or "").strip()
        if title:
            out.append(
                f"[{rec.short_ref()}] {rec.domain} — {title} "
                f"({hit.get('published_at') or rec.accessed_date})"
            )
        else:
            out.append(
                f"[{rec.short_ref()}] {rec.domain} "
                f"(accessed {rec.accessed_date})"
            )
    for rec in pmap.fact_records:
        out.append(
            f"[{rec.short_ref()}] {rec.source_id} "
            f"({rec.kind.replace('_', ' ')})"
        )
    for rec in pmap.consultation_records:
        out.append(
            f"[{rec.short_ref()}] {rec.to_agent} "
            f"(requested by {rec.from_agent})"
        )
    for rec in pmap.firm_records:
        out.append(
            f"[{rec.short_ref()}] artifact_id={rec.artifact_id}, "
            f"matter_or_topic={rec.matter_id_or_topic}"
        )
    for rec in list(pmap.capiq_records) + list(pmap.westlaw_records) + list(pmap.costar_records):
        out.append(
            f"[{rec.short_ref()}] resource_id={rec.resource_id}, "
            f"qualifier={rec.qualifier}"
        )
    return out


register(XlsxRenderer())
