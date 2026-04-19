"""Redis-backed cache for web_search results (T11.P1).

Identical queries against identical backends used to fire the
provider API twice. This module gives ``web_search.execute`` a thin
cache hop with per-backend TTLs — an hour for general/financial/news
where the underlying resource churns, 24h for regulatory/legal where
the content is near-stable.

Contract
--------
* Keys are `cache:web_search:{backend}:{query_hash}:{num_results}`.
  ``query_hash`` is sha256(normalized_query)[:16]. Normalisation is
  identical to the :func:`compute_url_hash` philosophy — strip,
  lowercase, collapse whitespace — so trivial query variants hit the
  same cache slot.
* Values are the exact dict the tool would return in
  ``ToolResult.data``, JSON-serialised. The cache-hit path replays
  that payload verbatim; the caller marks ``retry_count=0`` and ticks
  ``record_web_search_cache(result='hit')``.
* Redis-down is fail-open per the existing codebase contract — the
  tool proceeds to call the provider.
* ``retry_count`` is stripped before storage so a retry-heavy first
  call doesn't mislead the second caller.

Never raises. The cache must never be load-bearing for correctness;
a cache miss is always safe, a cache set failure is logged and
swallowed.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import structlog

from cyrenza.db import get_redis
from cyrenza.observability.metrics import record_web_search_cache

logger = structlog.get_logger(__name__)


# Per-backend TTL. Longer TTLs for slower-moving sources; shorter
# for news / market data that we'd rather re-fetch.
_DEFAULT_TTL = 3_600           # 1h — general / financial / news
_STABLE_TTL = 86_400           # 24h — regulatory / legal
_TTL_BY_BACKEND: dict[str, int] = {
    "general": _DEFAULT_TTL,
    "news": _DEFAULT_TTL,
    "financial": _DEFAULT_TTL,
    "regulatory": _STABLE_TTL,
    "legal": _STABLE_TTL,
}

_NAMESPACE = "cache:web_search"


def _normalize_query(query: str) -> str:
    """Deterministic query normalisation. Strip + lowercase + collapse
    internal whitespace. Keeps query content otherwise identical so
    'Fed rate hike', 'fed rate hike', '  Fed  Rate  Hike  ' all hit
    the same cache slot."""
    if not query:
        return ""
    # ``.split()`` with no args splits on any whitespace and drops empty
    # tokens — cheaper and more correct than re.sub for this use.
    return " ".join(query.strip().lower().split())


def _cache_key(query: str, backend: str, num_results: int) -> str:
    normalised = _normalize_query(query)
    qhash = hashlib.sha256(normalised.encode("utf-8")).hexdigest()[:16]
    return f"{_NAMESPACE}:{backend}:{qhash}:{num_results}"


async def cache_get(
    query: str, *, backend: str = "general", num_results: int = 10,
) -> dict[str, Any] | None:
    """Return the cached ``ToolResult.data`` payload for ``query`` or
    ``None`` on miss / Redis-down. The caller decides how to hydrate
    the ToolResult (see :mod:`cyrenza.tools.web_search`).
    """
    try:
        redis = get_redis()
    # rationale: cache read best-effort; fall back to source backend on any read failure
    except Exception:
        # Redis not initialised — treat as bypass, don't tick hit/miss.
        record_web_search_cache(result="bypass")
        return None

    key = _cache_key(query, backend, num_results)
    try:
        raw = await redis.get(key)
    # rationale: cache read best-effort; fall back to source backend on any read failure
    except Exception as exc:
        logger.warning("web_search_cache_get_failed", error=str(exc)[:200])
        record_web_search_cache(result="bypass")
        return None

    if raw is None:
        record_web_search_cache(result="miss")
        return None

    try:
        payload: dict[str, Any] = json.loads(raw)
    # rationale: cache read best-effort; fall back to source backend on any read failure
    except Exception as exc:
        logger.warning(
            "web_search_cache_decode_failed",
            key=key, error=str(exc)[:200],
        )
        record_web_search_cache(result="miss")
        return None

    record_web_search_cache(result="hit")
    return payload


async def cache_set(
    query: str, payload: dict[str, Any],
    *, backend: str = "general", num_results: int = 10,
) -> None:
    """Persist the ``ToolResult.data`` payload for ``query``. Strips
    the volatile ``retry_count`` field so a retry-heavy first call
    doesn't inflate the cached signal. No-ops on Redis-down."""
    try:
        redis = get_redis()
    # rationale: cache read best-effort; fall back to source backend on any read failure
    except Exception:
        return

    key = _cache_key(query, backend, num_results)
    ttl = _TTL_BY_BACKEND.get(backend, _DEFAULT_TTL)

    # Copy so we don't mutate the payload the caller hands back to
    # the LLM. ``retry_count`` lives for one specific invocation;
    # baking it into the cache would give the next reader a misleading
    # "free" retry count.
    to_store = {k: v for k, v in payload.items() if k != "retry_count"}
    try:
        await redis.set(key, json.dumps(to_store), ex=ttl)
    # rationale: cache read best-effort; fall back to source backend on any read failure
    except Exception as exc:
        logger.warning(
            "web_search_cache_set_failed",
            key=key, error=str(exc)[:200],
        )


__all__ = [
    "cache_get",
    "cache_set",
]
