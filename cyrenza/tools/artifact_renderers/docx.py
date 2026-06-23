"""DOCX renderer (Tranche 7, extended Tranche 10, Phase G.1 2026-05-16).

Phase G.1 ships native Word footnotes. Citation markers (PROV / WEB /
FACT / CONSULT / FIRM / domain-native) are converted to ZWNBSP-fenced
sentinels by ``compose_native_footnotes``; ``_create_docx`` scans for
the sentinels in the inline-markdown parser and emits real
``w:footnoteReference`` runs via :class:`DocxChrome`. The Sources /
Web Sources / etc. appendix paragraphs are NOT appended in this path
because the footnote bodies themselves are the citation surface;
duplicating them at the end would just be noise.

When the content carries no markers, the renderer falls through to
``apply_provenance_text_pass`` (the legacy bracket-marker + flat
appendix path) so artifact bodies without citations still render
cleanly with horizontal rules + page numbers + bookmarks.
"""

from __future__ import annotations

from cyrenza.tools.artifact_renderers import RenderSpec, register
from cyrenza.tools.artifact_renderers._provenance_text import (
    apply_provenance_text_pass,
    compose_native_footnotes,
)


class DocxRenderer:
    @property
    def format(self) -> str:
        return "docx"

    def render(self, spec: RenderSpec) -> bytes:
        from cyrenza.tools.create_artifact import _create_docx

        # Phase G.1 — native-footnote bridge. If the body carries any
        # citation markers, we produce sentinel-flagged body text + a
        # parallel list of footnote bodies. Otherwise we fall through
        # to the legacy text pass that emits a flat appendix; this
        # keeps the renderer well-behaved for documents without
        # citations and for unit tests that don't exercise markers.
        body, footnote_bodies = compose_native_footnotes(
            spec.content or "",
            web_source_metadata=spec.web_source_metadata,
            consultation_metadata=spec.consultation_metadata,
        )
        # Phase G.5 — locale used by the legacy appendix path for
        # heading labels; native-footnote path doesn't render headings.
        _locale = (
            (spec.branding or {}).get("locale")
            if isinstance(spec.branding, dict) else None
        )
        if not footnote_bodies:
            body = apply_provenance_text_pass(
                spec.content or "", render_format="docx",
                web_source_metadata=spec.web_source_metadata,
                consultation_metadata=spec.consultation_metadata,
                locale=_locale,
            )
        # 2026-06-10 (6b walk): when the content carries citation markers,
        # the composed sentinel body MUST drive the render. create_artifact
        # passes synthesis sections alongside content; _create_docx's
        # sections branch previously won, discarding the composed body —
        # every marker leaked raw into the document ([PROV:...] visible
        # to the reader), zero footnotes were emitted, and
        # professional_format=not sections also disabled the cover/TOC on
        # exactly the documents that deserve them. The composed body
        # carries the "## heading" structure, so nothing is lost.
        use_sections = None if footnote_bodies else spec.sections
        professional = spec.professional_format or bool(footnote_bodies)
        return _create_docx(
            spec.title, body, use_sections,
            branding=spec.branding, charts=spec.charts,
            agent_name=spec.agent_name,
            professional_format=professional,
            footnote_bodies=footnote_bodies,
            locale=_locale,
        )


register(DocxRenderer())
