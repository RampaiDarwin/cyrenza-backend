"""Financial intent stub (T11.P3).

Agents asking about macro indicators (GDP, CPI, Fed funds rate,
employment) or market data (prices, fundamentals, earnings)
declare ``search_backend: financial`` today. The real FRED / IEX /
Polygon integration lands in a follow-up once the keys are
provisioned. Dispatch transparently falls back to ``general``.
"""

from __future__ import annotations

from cyrenza.tools._backends import BACKEND_REGISTRY, Backend
from cyrenza.tools._backends._stub_fallback import fallback_to_general
from cyrenza.tools.base import ToolResult


async def _search_financial(
    query: str, num_results: int = 10, **_: object,
) -> ToolResult:
    return await fallback_to_general(
        query, num_results, declared_intent="financial",
    )


BACKEND_REGISTRY.register(
    Backend(
        intent="financial",
        description=(
            "Macro economic series + market data. Currently falls "
            "back to general web search; dedicated FRED (macro) and "
            "IEX / Polygon (markets) integrations are planned for a "
            "follow-up tranche."
        ),
        search_fn=_search_financial,
        requires_config=(),
    )
)
