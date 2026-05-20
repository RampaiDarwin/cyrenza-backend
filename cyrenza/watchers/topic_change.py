"""Topic-change watcher handler (Tranche 9 9B).

Runs the configured query against vault_search and/or web_search, hashes
the combined top-N snippets, and fires when the hash differs from
the watcher's ``last_state_hash``. Also applies a min-change-ratio
gate so noise-level diffs don't spam.
"""

from __future__ import annotations

import hashlib
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import AgentWatcherRow
from cyrenza.watchers.engine import FiringPayload

logger = structlog.get_logger(__name__)


async def check_topic_change(
    watcher: AgentWatcherRow, *, db: AsyncSession,
) -> list[FiringPayload]:
    cfg = watcher.config or {}
    query = str(cfg.get("query") or "").strip()
    if not query:
        return []
    sources = cfg.get("sources") or ["vault_search"]
    snippet_max_chars = int(cfg.get("snippet_max_chars") or 2000)
    min_change_ratio = float(cfg.get("min_change_ratio") or 0.20)

    snippets: list[str] = []
    if "vault_search" in sources:
        snippets.extend(await _poll_rag(query, watcher.tenant_id, db, snippet_max_chars))
    if "web_search" in sources:
        snippets.extend(await _poll_web(query, snippet_max_chars))

    if not snippets:
        return []

    new_hash = _hash_snippets(snippets)
    old_hash = watcher.last_state_hash or ""

    if new_hash == old_hash:
        return []

    # First observation — establish baseline silently, no firing.
    if not old_hash:
        return [FiringPayload(
            message=f"Baseline captured for '{watcher.label}'.",
            severity="low",
            result_payload={"baseline_snippets": len(snippets)},
            new_state_hash=new_hash,
        )]

    # Diff ratio: count of NEW / substantially-changed lines.
    change_ratio = _change_ratio(old_snippets=watcher.config.get("_last_snippets", []),
                                 new_snippets=snippets)
    # The "_last_snippets" cache isn't set by the handler (config is
    # admin-owned); fall back to "any hash change is material" so we
    # still fire when baseline is missing from the cache.
    if change_ratio is not None and change_ratio < min_change_ratio:
        return []

    return [FiringPayload(
        message=(
            f"'{watcher.label}' — topic changed materially. "
            f"{len(snippets)} snippets captured."
        ),
        severity=cfg.get("notification_level", "normal"),
        result_payload={
            "query": query,
            "snippet_count": len(snippets),
            "snippet_preview": snippets[0][:500] if snippets else "",
        },
        new_state_hash=new_hash,
    )]


def _hash_snippets(snippets: list[str]) -> str:
    # Sort first so order-stability of the source API doesn't ripple.
    joined = "\n---\n".join(sorted(s.strip() for s in snippets))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:32]


def _change_ratio(
    *, old_snippets: list[str], new_snippets: list[str],
) -> float | None:
    """Fraction of new snippets whose first 200 chars don't appear in
    the old set. Returns None when we can't compute (missing baseline).
    """
    if not old_snippets:
        return None
    old_keys = {s[:200] for s in old_snippets if s}
    new_count = sum(1 for s in new_snippets if s[:200] not in old_keys)
    return new_count / max(1, len(new_snippets))


async def _poll_rag(
    query: str, tenant_id: str, db: AsyncSession, max_chars: int,
) -> list[str]:
    try:
        from cyrenza.rag.embeddings import async_embed_text
        from cyrenza.rag.vector_store import get_vector_store
        vec = await async_embed_text(query)
        store = await get_vector_store()
        results = await store.search(
            query_vector=vec, tenant_id=tenant_id,
            query_text=query, top_k=10,
        )
        return [
            (r.get("content") or "")[:max_chars]
            for r in results if r.get("content")
        ]
    # rationale: watcher evaluation best-effort; one watcher's failure must not stop the tick
    except Exception as e:
        logger.debug("topic_change_rag_poll_failed", error=str(e)[:200])
        return []


async def _poll_web(query: str, max_chars: int) -> list[str]:
    try:
        from cyrenza.tools.web_search import _search_parallel
        from cyrenza.config import get_settings
        s = get_settings()
        if not s.parallel_api_key:
            return []
        result = await _search_parallel(query, s.parallel_api_key, 10)
        if result.is_error:
            return []
        out: list[str] = []
        for r in (result.data or {}).get("results", [])[:10]:
            snippet = r.get("snippet") or ""
            if snippet:
                out.append(snippet[:max_chars])
        return out
    # rationale: watcher evaluation best-effort; one watcher's failure must not stop the tick
    except Exception as e:
        logger.debug("topic_change_web_poll_failed", error=str(e)[:200])
        return []
