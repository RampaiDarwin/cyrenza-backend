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
    # T12.P1 — optional per-url_hash metadata join surface. When set,
    # keyed on url_hash → {url, title, snippet, published_at}.
    # Renderers look up each web citation's url_hash here to show
    # "reuters.com — Fed Holds Rates Steady (2026-04-18)" instead
    # of just "reuters.com (accessed 2026-04-18)". Missing join keys
    # fall back to the current domain + date rendering.
    web_source_metadata: dict[str, dict[str, Any]] = field(
        default_factory=dict,
    )
    # Agent Network Effects — optional per-consultation_id metadata join
    # surface. Keyed on consultation_id → {sub_question, answer_summary,
    # confidence, caveats, duration_ms}. Renderers look up each CONSULT
    # marker's consultation_id here to populate the "Consulted Specialists"
    # appendix. Missing keys fall back to compact "from→to" attribution.
    consultation_metadata: dict[str, dict[str, Any]] = field(
        default_factory=dict,
    )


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
from . import (  # noqa: E402, F401 - import side effects register renderers
    csv as _csv,
)
from . import (  # noqa: E402, F401
    docx as _docx,
)
from . import (  # noqa: E402, F401
    html as _html,
)
from . import (  # noqa: E402, F401
    json as _json,
)
from . import (  # noqa: E402, F401
    markdown as _markdown,
)
from . import (  # noqa: E402, F401
    pdf as _pdf,
)
from . import (  # noqa: E402, F401
    pptx as _pptx,
)
from . import (  # noqa: E402, F401
    txt as _txt,
)
from . import (  # noqa: E402, F401
    xlsx as _xlsx,
)


def supported_formats() -> list[str]:
    """Return the sorted list of registered format extensions. Used by
    the tool's ``parameters`` schema and integration tests."""
    return sorted(RENDERERS.keys())
