"""Process-wide LLM capacity limiters keyed per (provider, tier).

Tier A1 #6 — before this module, ``batch/extractor.py`` owned a
per-batch ``asyncio.Semaphore(25)``. That meant 4 concurrent batches
could fire 100 in-flight LLM streams against a provider whose real
limit is ~50 rpm burst; 429s leaked back as generic
``extraction_failed`` errors and burned the retry budget on the wrong
cause.

The fix is to move the semaphore out of the batch and into a
single process-wide registry keyed by ``(provider, tier)``. Every
caller — batch, create_artifact, vault_search's HyDE retry — acquires
against the same limiter, so the budget is provider-scoped, not
batch-scoped.

Backed by ``anyio.CapacityLimiter`` rather than ``asyncio.Semaphore``
because the former exposes ``available_tokens`` + ``borrowed_tokens``
for metrics without monkey-patching.
"""

from __future__ import annotations

from typing import Literal

import anyio

from cyrenza.config import get_settings


Provider = Literal["anthropic", "openai", "google"]
Tier = Literal["basic", "standard", "advanced", "expert", "frontier"]


# Module-level singleton registry. Keyed by ``(provider, tier)`` and
# lazily populated — each unique combination creates one limiter the
# first time it's requested.
_LIMITERS: dict[tuple[str, str], anyio.CapacityLimiter] = {}


def _resolve_capacity(provider: str, tier: str) -> int:
    """Map (provider, tier) → configured capacity from settings.

    Falls back through: exact match → provider-default → global
    default (20). No exception path — the caller always gets a
    positive integer.
    """
    settings = get_settings()
    provider = (provider or "").lower()
    tier = (tier or "").lower()

    # Exact match: llm_capacity_{provider}_{tier}
    attr_specific = f"llm_capacity_{provider}_{tier}"
    if hasattr(settings, attr_specific):
        value = getattr(settings, attr_specific)
        if isinstance(value, int) and value > 0:
            return value

    # Provider-default: llm_capacity_{provider}_default
    attr_default = f"llm_capacity_{provider}_default"
    if hasattr(settings, attr_default):
        value = getattr(settings, attr_default)
        if isinstance(value, int) and value > 0:
            return value

    # Final fallback — intentionally lower than any configured value
    # so a brand-new provider doesn't silently accept unlimited
    # concurrency.
    return 20


def get_capacity_limiter(provider: str, tier: str) -> anyio.CapacityLimiter:
    """Return the process-wide limiter for ``(provider, tier)``.

    Thread-safe by virtue of GIL + dict atomicity on insert; the
    worst case under contention is two callers creating two limiter
    objects and the first write wins. The second object is GC'd.
    """
    key = ((provider or "unknown").lower(), (tier or "unknown").lower())
    limiter = _LIMITERS.get(key)
    if limiter is None:
        capacity = _resolve_capacity(*key)
        limiter = anyio.CapacityLimiter(capacity)
        _LIMITERS[key] = limiter
    return limiter


def snapshot_capacity() -> dict[str, dict[str, float]]:
    """Admin-facing: current borrowed + available counts per key.
    Used by the admin diagnostics endpoint."""
    out: dict[str, dict[str, float]] = {}
    for (provider, tier), limiter in _LIMITERS.items():
        out[f"{provider}:{tier}"] = {
            "total_tokens": limiter.total_tokens,
            "borrowed_tokens": limiter.borrowed_tokens,
            "available_tokens": limiter.available_tokens,
        }
    return out


def reset_capacity_for_tests() -> None:
    """Test hook — clears the registry so each test starts fresh.
    Not called in production."""
    _LIMITERS.clear()


__all__ = [
    "get_capacity_limiter",
    "snapshot_capacity",
    "reset_capacity_for_tests",
]
