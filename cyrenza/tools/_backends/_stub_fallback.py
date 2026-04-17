"""Shared fallback helper for specialist-intent stubs (T11.P3).

News, legal, and financial backends are stubbed this phase —
real-world integrations (NewsAPI, CourtListener, FRED / IEX) require
API keys the deployment environment doesn't provision until the
contract with each provider is signed. Until then we want the
``search_backend`` enum to accept these intents so agent YAMLs can
declare their preference today; dispatch transparently falls back to
``general``.

The fallback emits a log line with the intent so the
``web_search_provider_call_total{provider='general_fallback',
intent=<declared>}`` counter tells ops which specialist intent is
seeing the most fallback traffic — that's the signal we use to
prioritise real integrations in a follow-up tranche.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog

if TYPE_CHECKING:  # pragma: no cover
    from cyrenza.tools.base import ToolResult

logger = structlog.get_logger(__name__)


async def fallback_to_general(
    query: str, num_results: int, *, declared_intent: str,
) -> "ToolResult":
    """Dispatch to the general backend with telemetry attributing
    the fallback to the declared specialist intent."""
    from cyrenza.tools._backends import BACKEND_REGISTRY

    logger.info(
        "search_backend_fallback_to_general",
        declared_intent=declared_intent,
    )
    try:
        from cyrenza.observability.metrics import (
            record_web_search_provider_call,
        )
        record_web_search_provider_call(
            provider="general_fallback", intent=declared_intent,
        )
    except Exception:
        pass
    general = BACKEND_REGISTRY.get("general")
    if general is None:
        # Can't happen in practice — general is always registered —
        # but surface clearly rather than raising.
        from cyrenza.tools.base import ErrorCode, ToolResult
        return ToolResult.error(
            f"No backend registered for intent={declared_intent!r} "
            "and 'general' fallback is also missing.",
            code=ErrorCode.INTERNAL,
        )
    return await general.search_fn(query, num_results)
