"""Health + readiness endpoints.

``/health`` — liveness + observability. Always 200 if the process can respond;
the body's ``status`` + ``checks`` describe degradation. Crucially it now runs a
*cached live-embeddings probe* so a DEAD BRAIN is visible instead of hiding
behind a green 200 that only checked "is an API key set" (the exact failure mode
that silently broke routing / vault / memory while the OpenAI key was 429'd).

``/readyz`` — readiness. Returns 503 when the brain is down (no chat provider
configured, or the live embeddings probe fails) or Postgres is unreachable, so
an orchestrator / uptime check can stop routing traffic. The live probe is
TTL-cached so frequent readiness checks don't burn free-tier embeddings quota.
"""

import asyncio
import time as _time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from cyrenza.agents.registry import AgentRegistry
from cyrenza.assistant.contract import CYRENZA_ASSISTANT
from cyrenza.config import get_settings
from cyrenza.db import get_redis, get_session

router = APIRouter(tags=["health"])
settings = get_settings()

# Cached live-embeddings probe. One short embed validates the whole embeddings
# provider (key + endpoint + dimension) end-to-end; TTL-caching keeps Cloud Run
# / uptime probes from spending real quota on every hit. Failures cache too, so
# a recovering provider flips the probe green within one TTL window.
_BRAIN_PROBE_TTL_S = 120.0
_brain_probe_cache: dict = {"ts": -1e9, "result": None}


def _chat_configured(s) -> bool:
    """Thin wrapper over the shared registry helper so /health, /readyz and the
    boot preflight all answer "is a chat provider configured?" identically."""
    from cyrenza.llm.registry import chat_provider_configured

    return chat_provider_configured(s)


async def _probe_embeddings(timeout: float = 5.0) -> dict:
    """Cached live embeddings probe. Returns ``{status, ...}``; never raises —
    a failed probe IS the signal (``status='down'`` with the error)."""
    import os as _os

    # Unit tests must never make a live network call from a health probe.
    # Report config-level readiness instead (no quota burned, no flakiness).
    if _os.environ.get("PYTEST_CURRENT_TEST"):
        try:
            from cyrenza.rag.embeddings import embeddings_configured

            return {
                "status": "up" if embeddings_configured() else "down",
                "probe": "config-only (test env)",
            }
        # rationale: test-env config check is best-effort; absence of config = down
        except Exception:
            return {"status": "down", "probe": "config-only (test env)"}

    now = _time.monotonic()
    cached = _brain_probe_cache.get("result")
    if cached is not None and (now - _brain_probe_cache["ts"]) < _BRAIN_PROBE_TTL_S:
        return {**cached, "cached": True}
    try:
        from cyrenza.rag.embeddings import async_embed_text, embeddings_configured

        if not embeddings_configured():
            health_result: dict[str, object] = {
                "status": "down",
                "error": "no embeddings provider configured",
            }
        else:
            start = _time.monotonic()
            vec = await asyncio.wait_for(async_embed_text("health probe"), timeout=timeout)
            health_result = {
                "status": "up",
                "dims": len(vec),
                "latency_ms": round((_time.monotonic() - start) * 1000, 1),
            }
    # rationale: probe must never raise — a failed probe IS the signal (status=down)
    except Exception as e:
        health_result = {"status": "down", "error": f"{type(e).__name__}: {str(e)[:140]}"}
    _brain_probe_cache["ts"] = now
    _brain_probe_cache["result"] = health_result
    return {**health_result, "cached": False}


@router.get("/health")
async def health(request: Request):
    """Liveness + dependency observability. Always 200 if the process responds;
    read ``status`` / ``checks`` for degradation."""
    registry: AgentRegistry = request.app.state.agent_registry
    checks: dict = {}

    # Postgres
    try:
        start = _time.monotonic()
        async for session in get_session():
            await session.execute(__import__("sqlalchemy").text("SELECT 1"))
            checks["postgres"] = {"status": "up", "latency_ms": round((_time.monotonic() - start) * 1000, 1)}
    # rationale: health probe best-effort; single-dependency failure degrades overall status, not the probe itself
    except Exception as e:
        checks["postgres"] = {"status": "down", "error": str(e)[:100]}

    # Redis
    try:
        start = _time.monotonic()
        redis = get_redis()
        await redis.execute_command("PING")
        checks["redis"] = {"status": "up", "latency_ms": round((_time.monotonic() - start) * 1000, 1)}
    # rationale: health probe best-effort; single-dependency failure degrades overall status, not the probe itself
    except Exception as e:
        checks["redis"] = {"status": "down", "error": str(e)[:100]}

    # Weaviate
    try:
        from cyrenza.rag.vector_store import get_vector_store

        store = await get_vector_store()
        checks["weaviate"] = {"status": "up"} if store._client else {"status": "down", "error": "Not connected"}
    # rationale: health probe best-effort; single-dependency failure degrades overall status, not the probe itself
    except Exception as e:
        checks["weaviate"] = {"status": "down", "error": str(e)[:100]}

    # Brain — LIVE embeddings probe (cached) + chat-provider config. Pre-
    # remediation this was just `bool(any key set)`: a green light over a dead
    # key. Now an actually-broken embeddings provider shows as down.
    checks["embeddings"] = await _probe_embeddings()
    checks["chat"] = {
        "configured": _chat_configured(settings),
        "provider": (getattr(settings, "chat_provider", "") or "").strip()
        or ("local" if (getattr(settings, "local_model", "") or "").strip() else "default"),
    }
    # Back-compat: keep the old boolean key some dashboards / tests read.
    checks["llm_configured"] = checks["chat"]["configured"]

    # Routing health (embedding matrix readiness)
    try:
        from cyrenza.agents.routing_pre_and_post import get_routing_health

        checks["routing"] = get_routing_health()
    # rationale: health probe best-effort; single-dependency failure degrades overall status, not the probe itself
    except Exception as e:
        checks["routing"] = {"mode": "unknown", "ready": False, "error": str(e)[:100]}

    pg_up = checks.get("postgres", {}).get("status") == "up"
    redis_up = checks.get("redis", {}).get("status") == "up"
    weaviate_up = checks.get("weaviate", {}).get("status") == "up"
    routing_ready = checks.get("routing", {}).get("ready", False)
    embeddings_up = checks.get("embeddings", {}).get("status") == "up"
    chat_ok = checks["chat"]["configured"]

    # The brain (chat provider) + Postgres are load-bearing; their loss is
    # "unhealthy". Embeddings / Redis / Weaviate / routing loss degrades the
    # product (routing falls back to keywords, RAG is unavailable) but it still
    # answers — "degraded", surfaced loudly in the body.
    if not pg_up or not chat_ok:
        status = "unhealthy"
    elif embeddings_up and redis_up and weaviate_up and routing_ready:
        status = "healthy"
    else:
        status = "degraded"

    return {
        "status": status,
        "version": "4.0.0",
        "assistant": {
            "id": CYRENZA_ASSISTANT.assistant_id,
            "name": CYRENZA_ASSISTANT.name,
            "specialization": CYRENZA_ASSISTANT.specialization,
            "contract_version": CYRENZA_ASSISTANT.version,
        },
        "cre_skills_loaded": registry.skill_count,
        "environment": settings.environment,
        "checks": checks,
    }


@router.get("/readyz")
async def readyz():
    """Readiness gate: 503 when the brain is down so an orchestrator stops
    routing traffic to this instance. Ready = Postgres reachable AND a chat
    provider configured AND the (cached) live embeddings probe is up."""
    checks: dict = {}
    try:
        async for session in get_session():
            await session.execute(__import__("sqlalchemy").text("SELECT 1"))
            checks["postgres"] = "up"
    # rationale: a failed pg check IS the readiness signal (not ready)
    except Exception as e:
        checks["postgres"] = f"down: {str(e)[:80]}"
    checks["embeddings"] = await _probe_embeddings()
    checks["chat_configured"] = _chat_configured(settings)

    ready = (
        checks.get("postgres") == "up"
        and bool(checks["chat_configured"])
        and checks["embeddings"].get("status") == "up"
    )
    return JSONResponse(content={"ready": ready, "checks": checks}, status_code=200 if ready else 503)
