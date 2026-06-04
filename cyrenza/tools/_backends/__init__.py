"""Search-backend registry.

Two backends are currently registered:

  * ``general`` — Parallel AI (primary) + Serper (fallback).
  * ``regulatory`` — composite of SEC EDGAR full-text + Federal
    Register public API. Both free; both real HTTP integrations.

The registry pattern is here so a third/fourth backend can land
later as a single :meth:`BackendRegistry.register` call in a new
module — not an edit of every dispatch site. It mirrors
:data:`MARKER_REGISTRY` from the artifact pipeline.

**Stability contract** — once a backend is registered with an
``intent`` string, that string is frozen. It appears in the
``search_backend`` enum exposed to agents, and an agent YAML that
declares ``search_backend: regulatory`` must continue to work
forever. The corollary: we do not pre-register stub intents for
not-yet-built backends. When a news / legal / financial integration
is real (actual HTTP client + recorded-fixture tests), it
registers a new intent at that point. Until then, those queries
route through ``general`` via the industry-default map — no silent
stub layer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from collections.abc import Awaitable, Callable

import structlog

if TYPE_CHECKING:  # pragma: no cover — import only for type checking
    from cyrenza.tools.base import ToolResult

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class Backend:
    """One registered search backend.

    ``intent`` — stable string key, also the value the agent passes
        via the ``search_backend`` parameter. Values are frozen at
        registration; changing one is a breaking change to every
        agent YAML that references it.
    ``description`` — one-line human summary, surfaced in the tool
        description and ops dashboards.
    ``search_fn`` — async callable that executes one search against
        the backend. Signature: ``(query, num_results) -> ToolResult``.
        Must return the unified result shape the general backend
        emits so the orchestrator and downstream renderers do not
        need to branch per backend.
    ``requires_config`` — list of setting-name strings that must be
        truthy for this backend to be runnable. Orchestrator checks
        this before dispatch and falls back to ``general`` on a
        missing-config miss.
    """

    intent: str
    description: str
    search_fn: Callable[..., Awaitable[ToolResult]]
    requires_config: tuple[str, ...] = field(default_factory=tuple)


class BackendRegistry:
    """Process-wide registry of search backends. One entry per
    ``intent``; re-registration raises rather than silently
    shadowing so a library that registers at import time cannot
    mask a built-in."""

    def __init__(self) -> None:
        self._entries: dict[str, Backend] = {}

    def register(self, backend: Backend) -> None:
        key = backend.intent
        if key in self._entries:
            raise ValueError(
                f"BackendRegistry: intent={key!r} already registered"
            )
        self._entries[key] = backend

    def get(self, intent: str) -> Backend | None:
        return self._entries.get(intent)

    def intents(self) -> tuple[str, ...]:
        """Stable-ordered tuple of registered intent keys, sorted
        so the enum surfaced to agents is deterministic across
        restarts."""
        return tuple(sorted(self._entries.keys()))

    def __contains__(self, intent: str) -> bool:
        return intent in self._entries

    def __iter__(self):
        return iter(self._entries.values())


# Module-level singleton. Specialist backends register against this
# at import time from their own modules.
BACKEND_REGISTRY = BackendRegistry()


def register_default_backends() -> None:
    """Import specialist backend modules so their module-level
    ``BACKEND_REGISTRY.register(...)`` calls execute. Called from the
    tool's init path. Separate function rather than side-effects-on-
    import so the registry can be reset in tests.

    Modules register against :data:`BACKEND_REGISTRY` as a side
    effect of import. The ``_sec_edgar`` and ``_federal_register``
    modules are sources, not backends — the composite ``regulatory``
    module imports them and registers the composite backend.
    """
    from cyrenza.tools._backends import (  # noqa: F401
        general,  # intent=general — Parallel AI + Serper fallback
        regulatory,  # intent=regulatory — SEC EDGAR + Federal Register
    )


# Industry → default-backend map. When an agent calls web_search
# without an explicit ``search_backend``, the tool picks the
# industry-appropriate default via this table. Every value is a
# real, registered intent; no stub routing.
#
# Agents can still override per-call via the ``search_backend``
# parameter; the map is a smart default, not a policy.
INDUSTRY_DEFAULT_BACKEND: dict[str, str] = {
    # Legal agents research case law + regulatory filings; the
    # ``regulatory`` backend (SEC EDGAR + Federal Register) is the
    # best free default for most turns. Case-law-specific work
    # (CourtListener etc.) will get its own intent when the
    # integration is real.
    "legal": "regulatory",
    # Finance agents run valuation, credit, treasury, forecasting —
    # SEC EDGAR is the highest-signal default source for public-
    # company research.
    "finance": "regulatory",
    # Everything else routes through general web search until we
    # ship real specialist integrations.
    "insurance": "general",
    "commercial_real_estate": "general",
    "residential_real_estate": "general",
    "consulting": "general",
    "marketing": "general",
    "business": "general",
}


def resolve_default_backend(industry: str | None) -> str:
    """Return the recommended ``search_backend`` for an agent of
    the given industry. Falls back to ``general`` when the industry
    is unknown or empty. Guaranteed to return a registered intent
    in ``BACKEND_REGISTRY`` — ``register_default_backends()`` must
    have run first."""
    if not industry:
        return "general"
    default = INDUSTRY_DEFAULT_BACKEND.get(industry.lower(), "general")
    if default not in BACKEND_REGISTRY:
        # Map entry referenced an unregistered intent (e.g. the
        # specialist backend module failed to import). Fall back
        # loudly rather than raise — web_search must stay available.
        logger.warning(
            "industry_default_backend_unregistered",
            industry=industry, default=default,
        )
        return "general"
    return default


__all__ = [
    "Backend",
    "BackendRegistry",
    "BACKEND_REGISTRY",
    "INDUSTRY_DEFAULT_BACKEND",
    "register_default_backends",
    "resolve_default_backend",
]
