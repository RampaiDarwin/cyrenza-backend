"""Startup sanity check on Redis `maxmemory-policy`.

Cyrenza stores refresh-token JTIs, SSE accumulator events, and rate-limit
counters in Redis — every one has an explicit TTL. If ``maxmemory-policy``
is set to one of the ``allkeys-*`` variants, Redis will evict those keys
early under memory pressure, even though they haven't expired. Users see
spurious "Refresh token revoked" errors and have to re-authenticate.

Safe policies:

  * ``noeviction`` — never evict; writes fail when memory is full
    (correct choice when memory is provisioned properly)
  * ``volatile-*`` — only evict keys with a TTL; among them, ours are
    longer-lived than transient caches so eviction is less surprising

Unsafe policies:

  * ``allkeys-lru`` / ``allkeys-lfu`` / ``allkeys-random`` — can evict
    refresh tokens (and any other untagged key) ahead of cache misses.

This module queries the policy at startup and logs a loud warning on
unsafe values. It is non-fatal — ops may have an explicit reason for
the config, and a startup abort would be a worse outage than the
occasional spurious re-auth.
"""

from __future__ import annotations

import structlog

logger = structlog.get_logger(__name__)


_UNSAFE_POLICIES = frozenset({
    "allkeys-lru",
    "allkeys-lfu",
    "allkeys-random",
})

_SAFE_POLICIES = frozenset({
    "noeviction",
    "volatile-lru",
    "volatile-lfu",
    "volatile-random",
    "volatile-ttl",
})


def classify_policy(policy: str) -> str:
    """Return ``"safe"``, ``"unsafe"``, or ``"unknown"``."""
    p = (policy or "").strip().lower()
    if p in _UNSAFE_POLICIES:
        return "unsafe"
    if p in _SAFE_POLICIES:
        return "safe"
    return "unknown"


async def check_redis_eviction_policy(redis_client) -> dict[str, str]:
    """Query Redis config and log a warning on unsafe policy.

    Returns ``{"policy": <value>, "classification": <label>}`` for
    observability + testing. Silently returns a stub result when the
    config call fails (managed Redis sometimes rejects CONFIG GET);
    the check is informational, not a gate.
    """
    try:
        result = await redis_client.config_get("maxmemory-policy")
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as exc:  # rationale: managed Redis may refuse CONFIG GET; check is informational
        logger.debug(
            "redis_config_check_unavailable",
            reason=str(exc)[:200],
        )
        return {"policy": "unknown", "classification": "unknown"}

    policy = ""
    if isinstance(result, dict):
        policy = result.get("maxmemory-policy", "")
    classification = classify_policy(policy)

    if classification == "unsafe":
        logger.warning(
            "redis_maxmemory_policy_unsafe",
            policy=policy,
            hint=(
                "allkeys-* evicts refresh tokens and rate-limit counters "
                "under memory pressure. Prefer `noeviction` or `volatile-ttl`."
            ),
        )
    elif classification == "safe":
        logger.info("redis_maxmemory_policy_ok", policy=policy)
    else:
        logger.info("redis_maxmemory_policy_unknown", policy=policy or "(empty)")

    return {"policy": policy, "classification": classification}
