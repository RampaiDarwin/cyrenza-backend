"""Search-backend registry (T11.P3).

The original ``web_search`` tool routed every query to the same
general-purpose provider (Parallel AI primary, Serper fallback). For
a platform that sells vertical expertise, that's a weakness: a
regulatory-research query should hit Federal Register / SEC EDGAR
first; case-law queries belong on CourtListener; macro-finance
queries want FRED; breaking news wants NewsAPI. Building eight
specialist integrations as hardcoded branches would metastasise
quickly; the :class:`BackendRegistry` pattern centralises dispatch.

The registry mirrors :data:`MARKER_REGISTRY` from the artifact
pipeline: backends register themselves at import time with a stable
``intent`` key; the tool orchestrator looks up by intent; adding a
new specialist is a single :meth:`BackendRegistry.register` call in
a new module, not an edit of every dispatch site.

**Stability contract** — once a backend is registered with an
``intent`` string, that string is frozen. It appears in the
``search_backend`` enum exposed to agents, and an agent YAML that
declares ``search_backend: regulatory`` must continue to work
forever.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Awaitable, Callable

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
    search_fn: Callable[..., "Awaitable[ToolResult]"]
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
    # Importing the modules below triggers their registration.
    # Order here doesn't matter — intents are keyed by string.
    from cyrenza.tools._backends import (  # noqa: F401
        general,     # intent=general — Parallel AI + Serper fallback
        regulatory,  # intent=regulatory — composite of SEC EDGAR + FR
        news,        # intent=news — stub, falls back to general
        legal,       # intent=legal — stub, falls back to general
        financial,   # intent=financial — stub, falls back to general
    )


# Industry → default-backend map (T11.P3). When an agent calls
# web_search without an explicit ``search_backend``, the tool picks
# the industry-appropriate default via this table. The value MUST be
# a registered intent (validation check runs at import time in a
# test). The defaults reflect where each industry's agents most
# often benefit from a specialist source — a finance agent doing
# 10-K analysis should default to ``regulatory`` (SEC EDGAR), a
# marketing agent following brand chatter should default to
# ``news``, etc.
#
# Agents can still override per-call via the ``search_backend``
# parameter; the map is a smart default, not a policy.
INDUSTRY_DEFAULT_BACKEND: dict[str, str] = {
    # Legal agents research case law + regulatory filings; the
    # ``regulatory`` backend (SEC EDGAR + Federal Register) is a
    # better default than general web search for most turns.
    "legal": "regulatory",
    # Finance agents run valuation, credit, treasury, forecasting —
    # SEC EDGAR is the highest-signal default source for public-
    # company research. The ``financial`` stub will become FRED / IEX
    # when the integrations land.
    "finance": "regulatory",
    # Insurance agents touch NAIC / state-DOI rules + claims
    # analytics; Federal Register coverage of state-level filings
    # is mediocre, so ``general`` is the best default today.
    "insurance": "general",
    # Real estate (commercial + residential): local comps + market
    # data live on the open web; no specialist backend yet.
    "commercial_real_estate": "general",
    "residential_real_estate": "general",
    # Consulting: broad-horizon research; general is right.
    "consulting": "general",
    # Marketing: brand/campaign pulse benefits from news-freshness
    # routing once the real NewsAPI integration ships; today the
    # stub falls back to general, but the declared intent primes
    # the telemetry so we can prioritise the real integration.
    "marketing": "news",
    # Business ops: process + HR + procurement — general is right.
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
