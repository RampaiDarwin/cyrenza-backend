"""Artifact renderer package (Tranche 7).

One file per format. Each module defines a concrete :class:`Renderer`
implementation that turns an :class:`ArtifactSpec` (title, content,
sections, branding, charts, table data, agent name) into bytes for
the requested format.

The registry :data:`RENDERERS` maps format extensions to renderers so
``create_artifact.py`` dispatches through one line::

    file_bytes = RENDERERS[fmt].render(spec)

No per-format ``if fmt == ...`` ladders elsewhere in the codebase.

**Legacy path retired** — the Tranche 6 hand-authored ``sections`` /
``content`` legacy branch is now the same renderer with a different
input shape. ``spec.professional_format`` is the flag the renderer
reads to decide whether to use the Phase-1 structured layout or the
legacy free-form narrative.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


@dataclass
class RenderSpec:
    """Everything a renderer needs, in one struct.

    Keeping this one type across all formats means the dispatch is
    polymorphic — each renderer takes the same input shape and
    returns ``bytes``. Format-specific knobs (pptx slide layout,
    xlsx sheet names) are encapsulated inside each renderer.
    """
    title: str
    content: str
    sections: list[dict[str, Any]] | None = None
    branding: dict[str, Any] | None = None
    charts: list[dict[str, Any]] = field(default_factory=list)
    table_data: dict[str, Any] | None = None
    agent_name: str = ""
    professional_format: bool = True


@runtime_checkable
class Renderer(Protocol):
    """Uniform interface every format renderer implements.

    Implementations live one file per format in this package. The
    protocol is runtime-checkable so :class:`tests/test_artifact_renderers`
    can ``isinstance`` the registry entries.
    """

    @property
    def format(self) -> str:
        """Canonical file extension this renderer handles (e.g. 'docx')."""
        ...

    def render(self, spec: RenderSpec) -> bytes:
        """Produce the format's bytes. Never returns ``None``; raise on failure."""
        ...


# Populated at import time from each format module.
RENDERERS: dict[str, Renderer] = {}


def register(renderer: Renderer) -> Renderer:
    """Register a renderer in the global dispatch table. Returns the
    input unchanged so it can be used as a decorator on the class."""
    RENDERERS[renderer.format] = renderer
    return renderer


# Import side-effects register each format. Kept at the bottom so
# circular imports stay benign — renderer modules can import from
# this module for the protocol types.
from . import (  # noqa: F401,E402 — import order matters for registration
    csv as _csv,
    docx as _docx,
    html as _html,
    json as _json,
    markdown as _markdown,
    pdf as _pdf,
    pptx as _pptx,
    txt as _txt,
    xlsx as _xlsx,
)


def supported_formats() -> list[str]:
    """Return the sorted list of registered format extensions. Used by
    the tool's ``parameters`` schema and integration tests."""
    return sorted(RENDERERS.keys())
