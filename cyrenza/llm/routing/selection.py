"""Phase 2b + Phase 3 — caller-facing model picker.

The stream-level call site used to be a one-liner
``resolve_model(capability_tier)``. Phase 2b swapped it for the new
router path and kept the legacy pick running in parallel for 72h so
we can measure how often the two disagree before turning off the
legacy side entirely. Phase 3 feeds the Redis-backed health
aggregator in as a pre-filter so models that are currently
billing-blocked / rate-limited / degraded drop out before scoring.

Contract:

    * An explicit per-request model override (``request.model``) still
      wins — operators pin a model when they are debugging, and the
      router has no say there.
    * Otherwise we compute BOTH picks: the legacy tier resolver and
      the new router (health-filtered). Disagreement emits a
      ``router_parity_check`` log line with both model_ids and the
      router's selection reason, so the 72h rehearsal produces
      structured, greppable rows.
    * The feature flag ``settings.routing_v2_router_enabled`` decides
      which pick is returned. Default ON (router-wins); flip to False
      as a migration kill-switch (legacy wins, router result is shadow
      data only).
    * Router exceptions are swallowed — this is a hot path and a bad
      TaskSpec shouldn't 500 a chat turn. We log at WARNING and fall
      back to the legacy pick.
    * Redis outage / unintialised Redis / disabled health flag ⇒
      the router runs against an empty health map (everything
      healthy) — fail-open preserves Phase 2 behaviour.

Kept here and not inside ``router.py`` so the router itself stays a
pure function with no logging, no config lookups, no flag awareness.
Pure function ⇒ trivial unit tests; this wrapper owns the impure bits.
"""

from __future__ import annotations

import logging
from typing import Any

from cyrenza.config import get_settings
from cyrenza.llm.registry import MODELS, ModelInfo, get_model, resolve_model
from cyrenza.llm.routing import health_aggregator as ha
from cyrenza.llm.routing.router import select
from cyrenza.llm.routing.tier_mapping import task_spec_from_tier

logger = logging.getLogger(__name__)


def _try_get_redis() -> Any | None:
    """Return the Redis singleton or ``None`` if it isn't initialised.

    ``cyrenza.db.get_redis()`` raises ``AssertionError`` before
    ``init_redis`` runs (unit-test paths, early boot). A failed
    lookup here must fail open — the router runs with no health
    filter, which is the Phase 2 default behaviour.
    """
    try:
        from cyrenza.db import get_redis

        return get_redis()
    # rationale: health-map build is best-effort — unavailable Redis
    # must degrade to Phase 2 behaviour rather than fail the turn.
    except Exception:
        return None


async def _build_health_map() -> dict[str, str]:
    """Bulk-read provider health for every registered model.

    Returns a ``model_id → state`` map keyed on ``model_id`` — the
    router only sees model_ids, so that's the shape we hand back.
    Missing entries (HEALTHY) are omitted because the router
    treats absence as HEALTHY via ``.get(model_id, HEALTHY)``.

    MGET over ~14 keys is single-digit microseconds on a local
    Redis and sub-millisecond on a managed one; we don't bother
    caching because a cache would introduce a staleness window
    that undermines the whole point of the aggregator.
    """
    redis = _try_get_redis()
    if redis is None:
        return {}
    pairs = [(m.provider, m.model_id) for m in MODELS.values()]
    return await ha.healthmap(redis, pairs)


async def pick_model_for_turn(
    capability_tier: str,
    request_model: str | None,
    *,
    tenant_id: str = "",
    agent_id: str = "",
) -> ModelInfo:
    """Pick the chat-turn model, log parity, honour the kill-switch.

    ``request_model`` is the per-request pin (operator escape hatch).
    When present it short-circuits every path: the router has no
    opportunity to disagree, and we don't log parity either because
    there's no tier to compare against.

    When absent, we:
        1. Resolve the legacy tier pick.
        2. Build a health map from Redis (empty on outage / disabled).
        3. Build a TaskSpec from the tier and call ``router.select``
           with the health map — models flagged non-HEALTHY get
           excluded from candidate scoring.
        4. Emit ``router_parity_check`` on disagreement (INFO level so
           Grafana can count disagreements per model_id pair).
        5. Return the router pick when the kill-switch is True, else
           the legacy pick.
    """
    # Explicit model pin — operator override wins unconditionally.
    if request_model:
        return get_model(request_model)

    legacy_model = resolve_model(capability_tier)

    # The router is new; a TaskSpec bug or registry drift shouldn't
    # take down the turn. Catch-log-degrade back to the legacy pick
    # and move on; the parity log then carries the router error for
    # the operator to notice.
    try:
        spec = task_spec_from_tier(
            capability_tier,
            tenant_id=tenant_id,
            agent_id=agent_id,
        )
        health_map = await _build_health_map()
        candidate = select(spec, health=health_map or None)
        router_model = candidate.model
        router_reason = candidate.selection_reason
    # rationale: Phase 2b + Phase 3 hot path — router failures have
    # no single type (bad TaskSpec, registry drift, arithmetic,
    # Redis hiccup). Degrade to the legacy pick rather than 500.
    except Exception as exc:
        logger.warning(
            "router_parity_check_router_failed",
            extra={
                "capability_tier": capability_tier,
                "tenant_id": tenant_id,
                "agent_id": agent_id,
                "error": str(exc),
                "error_type": type(exc).__name__,
            },
        )
        return legacy_model

    if router_model.model_id != legacy_model.model_id:
        logger.info(
            "router_parity_check",
            extra={
                "capability_tier": capability_tier,
                "legacy_model_id": legacy_model.model_id,
                "router_model_id": router_model.model_id,
                "selection_reason": router_reason,
                "tenant_id": tenant_id,
                "agent_id": agent_id,
            },
        )

    settings = get_settings()
    if settings.routing_v2_router_enabled:
        return router_model
    return legacy_model
