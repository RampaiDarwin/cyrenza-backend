"""General-purpose web search backend (T11.P3).

Wraps the existing Parallel AI (primary) + Serper (fallback) logic
living inside ``cyrenza/tools/web_search.py`` so the dispatch layer
can call it through :data:`BACKEND_REGISTRY`. No behaviour change —
this module is a registration shim. The real implementation
continues to live in web_search.py until a follow-up phase lifts it
into a dedicated module; that split is mechanical and doesn't block
the specialist-backend work this phase introduces.

When this module is imported it registers the ``general`` intent on
:data:`BACKEND_REGISTRY`; the orchestrator uses the ``general``
backend as the fallback when a specialist is unconfigured or
unreachable.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from cyrenza.tools._backends import BACKEND_REGISTRY, Backend

if TYPE_CHECKING:  # pragma: no cover
    from cyrenza.tools.base import ToolResult


async def _search_general(
    query: str, num_results: int = 10, **_: object,
) -> "ToolResult":
    """Dispatch to the legacy Parallel AI + Serper pipeline.

    Delegates to ``cyrenza.tools.web_search._dispatch_general_search``
    which wraps the existing provider fallback chain. Import is
    deferred so this module's side-effectful registration at import
    time doesn't pull the whole web_search module into the dependency
    graph at registry init.
    """
    from cyrenza.tools.web_search import _dispatch_general_search
    return await _dispatch_general_search(query, num_results)


BACKEND_REGISTRY.register(
    Backend(
        intent="general",
        description=(
            "General-purpose web search. Parallel AI primary, "
            "Serper fallback. Use for anything that isn't "
            "specifically regulatory, legal, news-fresh, or "
            "financial-markets."
        ),
        search_fn=_search_general,
        requires_config=(),  # always available
    )
)
