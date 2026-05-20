"""Conversation-scoped negative cache for read-only retrieval tools.

The Aurora MSA transcript exposed a wasteful pattern: ``firm_knowledge_check``,
``vault_search`` fired with the same (or near-same) query
on EVERY substantive turn, each returning empty results. The agent has no
cross-turn memory of "we already checked, nothing there" — so every turn
costs latency, tokens, and chip noise for a verdict already established.

This module is the BE-side memo: when a read-only tool returns NO hits in
turn N of a conversation, cache that verdict for the rest of the conversation
(or 1 hour, whichever is shorter). Subsequent same-conversation calls with
the same query short-circuit with the cached "already checked, no hits"
result — instant, no DB or embedding spend.

Design notes:

* **Only negative results are cached.** Positive hits always re-run fresh
  so the agent sees current firm-knowledge state if the vault was updated
  mid-conversation.
* **Conversation-scoped.** Cross-conversation contamination is prevented
  by including ``conversation_id`` in the cache key.
* **Tenant-scoped.** ``tenant_id`` is also in the key — defense in depth
  against any leak path even though Redis is already per-instance.
* **TTL.** 1 hour. Long enough to cover a typical drafting session,
  short enough that vault updates surface within a sensible window.
* **Fail-open.** Any Redis error or missing redis client returns False
  for ``is_cached_empty`` — the tool falls through to a normal execution.

Wired into: ``firm_knowledge_check``. (``vault_search``
follow the same pattern; add when needed.)
"""
from __future__ import annotations

import hashlib
import json
from typing import Any


CACHE_PREFIX = "tool_neg_cache:v1"
EMPTY_RESULT_TTL_SECONDS = 3600  # 1 hour
CACHE_MARKER = b"empty"


def _cache_key(
    *,
    tenant_id: str,
    conversation_id: str,
    tool_name: str,
    args: dict[str, Any],
) -> str:
    """Stable cache key. SHA256 of normalised args keeps the key bounded
    regardless of how the model formats its tool call.
    """
    args_repr = json.dumps(args, sort_keys=True, default=str)
    h = hashlib.sha256(args_repr.encode()).hexdigest()[:20]
    return f"{CACHE_PREFIX}:{tenant_id}:{conversation_id}:{tool_name}:{h}"


async def is_cached_empty(
    *,
    redis: Any,
    tenant_id: str | None,
    conversation_id: str | None,
    tool_name: str,
    args: dict[str, Any],
) -> bool:
    """Return True if we have a cached "no-hits" verdict for this call
    in this conversation. Conservative — any error returns False so the
    tool falls through to fresh execution.
    """
    if not redis or not tenant_id or not conversation_id:
        return False
    key = _cache_key(
        tenant_id=tenant_id,
        conversation_id=conversation_id,
        tool_name=tool_name,
        args=args,
    )
    try:
        val = await redis.get(key)
        return val is not None
    # rationale: cache lookup must never crash the tool; fail-open on Redis errors
    except Exception:
        return False


async def mark_empty(
    *,
    redis: Any,
    tenant_id: str | None,
    conversation_id: str | None,
    tool_name: str,
    args: dict[str, Any],
    ttl_seconds: int = EMPTY_RESULT_TTL_SECONDS,
) -> None:
    """Cache the "no-hits" verdict for this call. Best-effort — Redis
    failures are swallowed; the tool already returned its real result.
    """
    if not redis or not tenant_id or not conversation_id:
        return
    key = _cache_key(
        tenant_id=tenant_id,
        conversation_id=conversation_id,
        tool_name=tool_name,
        args=args,
    )
    try:
        await redis.setex(key, ttl_seconds, CACHE_MARKER)
    # rationale: cache write best-effort; tool result already returned
    except Exception:
        pass


__all__ = [
    "is_cached_empty",
    "mark_empty",
    "EMPTY_RESULT_TTL_SECONDS",
]
