"""PDF renderer (Tranche 7, extended Tranche 10, Phase G.2 2026-05-16).

Phase G.2 ships clickable PDF anchors + an outline tree + real
hyperlinks + per-page chrome + native footnotes. Citation markers
become ZWNBSP-fenced sentinels via ``compose_native_footnotes`` (the
same primitive G.1 added for DOCX). ``_create_pdf`` scans for the
sentinels inside its inline-markdown helper and emits clickable
``<super><link href="#fn_N">N</link></super>`` superscripts; the
footnote bodies render in an anchored Footnotes appendix at the
end of the document.

When the content carries no markers, the renderer falls through to
``apply_provenance_text_pass`` (the legacy bracket-marker + flat
appendix path) so artifact bodies without citations still render
cleanly with bookmarks + page numbers + clickable internal anchors.
"""

from __future__ import annotations

from cyrenza.tools.artifact_renderers import RenderSpec, register
from cyrenza.tools.artifact_renderers._provenance_text import (
    apply_provenance_text_pass,
    compose_native_footnotes,
)


class PdfRenderer:
    @property
    def format(self) -> str:
        return "pdf"

    def render(self, spec: RenderSpec) -> bytes:
        from cyrenza.tools.create_artifact import _create_pdf
        body, footnote_bodies = compose_native_footnotes(
            spec.content or "",
            web_source_metadata=spec.web_source_metadata,
            consultation_metadata=spec.consultation_metadata,
        )
        # Phase G.5 — locale flows through for legacy appendix labels
        # AND the Footnotes appendix heading inside _create_pdf.
        _locale = (
            (spec.branding or {}).get("locale")
            if isinstance(spec.branding, dict) else None
        )
        if not footnote_bodies:
            body = apply_provenance_text_pass(
                spec.content or "", render_format="pdf",
                web_source_metadata=spec.web_source_metadata,
                consultation_metadata=spec.consultation_metadata,
                locale=_locale,
            )
        # 2026-06-10 (6b walk, DOCX twin): when the content carries citation
        # markers, the composed sentinel body must drive the render — the
        # sections branch otherwise discards it, leaking raw [PROV:...]
        # tokens into the PDF with zero footnotes and no professional
        # chrome. Same fix as docx.py; the composed body keeps the
        # "## heading" structure.
        use_sections = None if footnote_bodies else spec.sections
        professional = spec.professional_format or bool(footnote_bodies)
        return _create_pdf(
            spec.title, body, use_sections,
            branding=spec.branding, charts=spec.charts,
            agent_name=spec.agent_name,
            professional_format=professional,
            footnote_bodies=footnote_bodies,
            locale=_locale,
        )


register(PdfRenderer())
