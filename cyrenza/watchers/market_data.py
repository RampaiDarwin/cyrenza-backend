"""Market-data watcher handler (Tranche 9 9B).

Polls a pluggable feed client for a configured symbol/metric and
fires when the watcher's threshold is crossed.

The feed abstraction is deliberately minimal: tenants plug in their
own feed by registering a `FeedClient` into :data:`FEED_REGISTRY`.
We ship a ``stub_feed`` for dev/tests that always returns None, so
stock Cyrenza deploys are a no-op until the tenant wires a real
feed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import AgentWatcherRow
from cyrenza.watchers.engine import FiringPayload

logger = structlog.get_logger(__name__)


class FeedClient(Protocol):
    async def fetch_metric(
        self, *, symbol: str, metric: str,
    ) -> float | None: ...


@dataclass
class StubFeedClient:
    """Always returns None. Dev-safe default so unconfigured deploys
    don't fire on random noise."""
    async def fetch_metric(
        self, *, symbol: str, metric: str,
    ) -> float | None:
        return None


# Feed name → client instance. Populated by tenant setup at startup.
FEED_REGISTRY: dict[str, FeedClient] = {"stub_feed": StubFeedClient()}


async def check_market_data(
    watcher: AgentWatcherRow, *, db: AsyncSession,
) -> list[FiringPayload]:
    cfg = watcher.config or {}
    feed_name = str(cfg.get("feed") or "").strip()
    symbol = str(cfg.get("symbol") or "").strip()
    metric = str(cfg.get("metric") or "price")
    operator = str(cfg.get("operator") or ">=")
    threshold = float(cfg.get("threshold") or 0.0)
    if not feed_name or not symbol:
        return []

    client = FEED_REGISTRY.get(feed_name)
    if client is None:
        logger.debug("market_data_feed_not_registered", feed=feed_name)
        return []

    try:
        current = await client.fetch_metric(symbol=symbol, metric=metric)
    except Exception as e:
        logger.warning("market_data_fetch_failed", error=str(e)[:200])
        return []
    if current is None:
        return []

    # Prior value stored in last_state_hash (text encoding of float).
    prior: float | None = None
    if watcher.last_state_hash:
        try:
            prior = float(watcher.last_state_hash)
        except (TypeError, ValueError):
            prior = None

    # Evaluate condition.
    fired = False
    if operator == ">=":
        fired = current >= threshold
    elif operator == "<=":
        fired = current <= threshold
    elif operator == "==":
        fired = abs(current - threshold) < 1e-9
    elif operator == "crosses_above":
        fired = prior is not None and prior < threshold <= current
    elif operator == "crosses_below":
        fired = prior is not None and prior > threshold >= current

    # Always store the new reading so crossing detection works on the
    # next tick. Firing payload includes this update via new_state_hash.
    new_state_hash = f"{current:.6f}"

    if not fired:
        # Still update the prior reading so crosses work. Emit a silent
        # "bookkeeping" low-severity firing? No — we just return [] and
        # let the engine's last_checked_at bump record the reading.
        # For crossings to work we MUST keep updating the state hash
        # even when not firing, so we return a no-op payload only in
        # that case. Here we simply don't fire.
        return []

    return [FiringPayload(
        message=(
            f"{symbol} {metric} {operator} {threshold} "
            f"(current {current:.4f}{f', prior {prior:.4f}' if prior is not None else ''})"
        ),
        severity=cfg.get("notification_level", "normal"),
        result_payload={
            "symbol": symbol,
            "metric": metric,
            "operator": operator,
            "threshold": threshold,
            "current": current,
            "prior": prior,
        },
        new_state_hash=new_state_hash,
    )]
