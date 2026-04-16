"""Convert a SynthesisResult into the inputs expected by the existing
renderer functions in create_artifact.py.

The existing renderers accept:
  - `content` (str): a markdown blob used when `sections` is empty (legacy path)
  - `sections` (list[{title, content}]): structured sections, used when present

The bridge produces BOTH so the renderer can pick whichever path it prefers.
For DOCX / PDF / PPTX, the renderers branch on the `sections` list's
truthiness and render each section with its own heading.
"""

from __future__ import annotations

from typing import Any

from cyrenza.tools.artifact_synthesis.spec import SynthesisResult


def to_renderer_inputs(result: SynthesisResult) -> dict[str, Any]:
    """Return a dict with keys `content`, `sections`, `title` suitable for
    passing into _create_docx / _create_pdf / _create_pptx."""
    return {
        "title": result.title,
        "sections": result.to_renderer_sections(),
        "content": result.to_markdown(),
    }
