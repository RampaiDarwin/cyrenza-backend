"""Legal intent stub (T11.P3).

Agents researching case law, court opinions, or statutory
interpretation declare ``search_backend: legal`` today. The real
CourtListener / CanLII / Leagle integration lands in a follow-up
once the API is wired. Dispatch transparently falls back to
``general``.
"""

from __future__ import annotations

from cyrenza.tools._backends import BACKEND_REGISTRY, Backend
from cyrenza.tools._backends._stub_fallback import fallback_to_general
from cyrenza.tools.base import ToolResult


async def _search_legal(
    query: str, num_results: int = 10, **_: object,
) -> ToolResult:
    return await fallback_to_general(
        query, num_results, declared_intent="legal",
    )


BACKEND_REGISTRY.register(
    Backend(
        intent="legal",
        description=(
            "Case law / court opinions / statutory interpretation. "
            "Currently falls back to general web search; a dedicated "
            "CourtListener integration is planned for a follow-up "
            "tranche."
        ),
        search_fn=_search_legal,
        requires_config=(),
    )
)
