"""News intent stub (T11.P3).

Agents with fresh-news queries (breaking regulatory changes, market-
moving events, litigation announcements) declare
``search_backend: news`` today. The real NewsAPI / GDELT integration
lands in a follow-up tranche once the API key is provisioned.
Until then dispatch transparently falls back to ``general`` with a
telemetry label so ops can chart the fallback volume.
"""

from __future__ import annotations

from cyrenza.tools._backends import BACKEND_REGISTRY, Backend
from cyrenza.tools._backends._stub_fallback import fallback_to_general
from cyrenza.tools.base import ToolResult


async def _search_news(
    query: str, num_results: int = 10, **_: object,
) -> ToolResult:
    return await fallback_to_general(
        query, num_results, declared_intent="news",
    )


BACKEND_REGISTRY.register(
    Backend(
        intent="news",
        description=(
            "Breaking / time-sensitive news. Currently falls back "
            "to general web search; a dedicated NewsAPI / GDELT "
            "integration is planned for a follow-up tranche."
        ),
        search_fn=_search_news,
        requires_config=(),
    )
)
