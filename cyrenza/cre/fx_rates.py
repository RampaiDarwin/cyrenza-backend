"""FX rate service for cross-currency artifact rendering.

When a tenant's ``default_currency`` differs from a source document's
currency, the artifact synthesis
pipeline needs to render figures in BOTH currencies (per the prompt
guidance from Wave 6.3+6.5). This module fetches daily exchange
rates from the ECB-sourced Frankfurter API, caches them for 24
hours in Redis, and returns ``(rate, as_of_date)`` so the renderer
can stamp an audit-ready "FX as of YYYY-MM-DD" footnote.

Design choices:

  * **Free public API.** Frankfurter (https://api.frankfurter.dev) is
    ECB-sourced, no auth required, no rate limit at our volumes
    (32 currencies, daily refresh). Downstream of the European
    Central Bank's official daily reference rates, which are
    audit-grade for an EU compliance review.
  * **Redis cache, 24h TTL.** ECB publishes rates daily at ~16:00
    CET. Cyrenza caches per (date, base, target) key with a
    24-hour TTL so we hit the API at most once per day per pair.
  * **EUR base, cross-rate computed.** Frankfurter returns rates
    relative to a chosen base. We always fetch with base=EUR and
    compute cross-rates client-side to minimise API calls (1 fetch
    powers any A→B conversion).
  * **Fail-open.** When the API is unreachable or returns an
    unexpected payload, ``get_fx_rate`` raises
    :class:`FxRateUnavailable`. The artifact synthesis prompt
    treats unavailable rates by writing source-currency figures
    only, with a "[FX RATE UNAVAILABLE]" inline marker — no
    silent failures, no hallucinated rates.
  * **No live-FX bias.** ECB rates are reference rates, not
    transactable spot rates. The audit footnote stamps the
    SOURCE so the reader knows what they're looking at.

Usage
-----

>>> from cyrenza.cre import get_fx_rate_with_metadata
>>> rate, as_of = await get_fx_rate_with_metadata("USD", "GBP")
>>> # rate = 0.79, as_of = "2026-05-03"
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
import structlog

logger = structlog.get_logger(__name__)


# Frankfurter ECB-sourced free API. No auth.
_FRANKFURTER_BASE = "https://api.frankfurter.dev/v1"
# We always fetch in EUR base so one cached payload handles all pairs.
FX_BASE_CURRENCY = "EUR"
# Redis key TTL — 24 hours. ECB publishes daily; one fetch per day per
# base is plenty.
_RATE_CACHE_TTL = 24 * 60 * 60
# HTTP timeouts — Frankfurter typically responds in < 200ms; cap
# generously at 5s and fail open if slower.
_HTTP_TIMEOUT_SECONDS = 5.0


class FxRateUnavailable(RuntimeError):  # noqa: N818 - established public API
    """The requested FX rate could not be resolved.

    Raised when:
      * The Frankfurter API is unreachable or returns a non-200 status.
      * The response payload is malformed (missing rates / date keys).
      * The requested currency pair contains an unsupported code
        (Frankfurter covers ~32 currencies; emerging markets like
        ZAR-INR direct conversion may not be available).
    """


@dataclass(frozen=True)
class FxRateResult:
    """Resolved FX rate + provenance for the audit footnote."""

    from_currency: str
    to_currency: str
    rate: float
    as_of_date: str  # ISO YYYY-MM-DD
    source: str = "ECB via frankfurter.dev"

    def to_footnote(self) -> str:
        """Audit-ready footnote string. Used by the synthesis
        prompt's currency-conversion instruction."""
        return (
            f"FX: 1 {self.from_currency} = {self.rate:.4f} {self.to_currency} as of {self.as_of_date} ({self.source})"
        )


async def get_fx_rate(
    from_currency: str,
    to_currency: str,
) -> float:
    """Return the current ECB reference rate for the pair.

    Convenience wrapper that drops the metadata. Use
    :func:`get_fx_rate_with_metadata` when you need the as-of date
    for a footnote.
    """
    result = await get_fx_rate_with_metadata(from_currency, to_currency)
    return result.rate


async def get_fx_rate_with_metadata(
    from_currency: str,
    to_currency: str,
) -> FxRateResult:
    """Return ``(rate, as_of_date, source)`` for the requested pair.

    Cached in Redis for 24 hours per base currency. Same-currency
    requests return rate=1.0 immediately without any network or
    cache hit.
    """
    from_cur = (from_currency or "").upper().strip()
    to_cur = (to_currency or "").upper().strip()

    if not from_cur or not to_cur:
        raise FxRateUnavailable(f"Currency code missing (from={from_currency!r} to={to_currency!r})")

    if from_cur == to_cur:
        # Same-currency conversion is a no-op rate of 1.0.
        return FxRateResult(
            from_currency=from_cur,
            to_currency=to_cur,
            rate=1.0,
            as_of_date=_today_iso(),
            source="identity (same currency)",
        )

    # Always fetch in EUR base + compute cross-rate. One cached payload
    # powers any A→B conversion.
    payload = await _fetch_eur_rates_cached()
    rates = payload.get("rates") or {}
    as_of = payload.get("date") or _today_iso()

    # EUR-base cross-rate math:
    #   rate(A→B) = rates[B] / rates[A]
    # When A or B is EUR itself, rates[A]=1 (implicit) — handle below.
    rate_a = 1.0 if from_cur == FX_BASE_CURRENCY else rates.get(from_cur)
    rate_b = 1.0 if to_cur == FX_BASE_CURRENCY else rates.get(to_cur)

    if rate_a is None or rate_b is None:
        raise FxRateUnavailable(
            f"Currency not in ECB reference set: from={from_cur} (rate_a={rate_a}) to={to_cur} (rate_b={rate_b})"
        )

    cross = rate_b / rate_a
    return FxRateResult(
        from_currency=from_cur,
        to_currency=to_cur,
        rate=cross,
        as_of_date=as_of,
    )


async def _fetch_eur_rates_cached() -> dict[str, Any]:
    """Hit the cache; on miss, fetch from Frankfurter + persist.

    Cache key is per-day so a midnight rollover triggers a fresh
    fetch. The cached payload is the full ECB rate table keyed on
    the EUR base.
    """
    today = _today_iso()
    cache_key = f"cyrenza:fx:eur_rates:{today}"

    # 1. Try cache
    cached = await _redis_get(cache_key)
    if cached:
        try:
            return json.loads(cached)
        # rationale: corrupt cache value falls through to fresh fetch
        except json.JSONDecodeError:
            pass

    # 2. Fetch from Frankfurter
    url = f"{_FRANKFURTER_BASE}/latest?base={FX_BASE_CURRENCY}"
    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT_SECONDS) as client:
            resp = await client.get(url)
        resp.raise_for_status()
        payload = resp.json()
    # rationale: any HTTP error → typed FxRateUnavailable with context
    except (httpx.HTTPError, json.JSONDecodeError, ValueError) as exc:
        logger.warning(
            "fx_rate_api_unavailable",
            url=url,
            error=str(exc),
        )
        raise FxRateUnavailable(f"FX rate API unreachable: {exc}") from exc

    if not payload.get("rates"):
        logger.warning(
            "fx_rate_api_malformed_payload",
            payload_keys=list(payload.keys()),
        )
        raise FxRateUnavailable(f"FX rate API returned no rates: payload keys={list(payload.keys())}")

    # 3. Cache for 24h
    try:
        await _redis_set(cache_key, json.dumps(payload), _RATE_CACHE_TTL)
    # rationale: cache write best-effort; fresh fetch always works
    except Exception as exc:
        logger.warning(
            "fx_rate_cache_write_failed",
            error=str(exc),
        )

    return payload


# ---------------------------------------------------------------------------
# Redis helpers — defensive; fall through on Redis unavailability so the
# FX service still works (just without caching) when Redis is down.
# ---------------------------------------------------------------------------


async def _redis_get(key: str) -> str | None:
    try:
        from cyrenza.db import get_redis

        redis = get_redis()
        return await redis.get(key)
    # rationale: Redis unavailable → no cache; downstream will hit API
    except Exception:
        return None


async def _redis_set(key: str, value: str, ttl_seconds: int) -> None:
    try:
        from cyrenza.db import get_redis

        redis = get_redis()
        await redis.set(key, value, ex=ttl_seconds)
    # rationale: Redis unavailable → silently skip; subsequent reads fetch fresh
    except Exception:
        pass


def _today_iso() -> str:
    """ISO YYYY-MM-DD in UTC. Used both as cache key and as
    fallback as-of date when the API doesn't echo one."""
    return datetime.now(UTC).strftime("%Y-%m-%d")
