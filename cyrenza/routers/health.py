"""Health check endpoint."""

import time as _time

from fastapi import APIRouter, Request

from cyrenza.agents.registry import AgentRegistry
from cyrenza.config import get_settings
from cyrenza.db import get_session, get_redis

router = APIRouter(tags=["health"])
settings = get_settings()


@router.get("/health")
async def health(request: Request):
    """Health check that pings all dependencies."""
    registry: AgentRegistry = request.app.state.agent_registry
    checks = {}

    # Check Postgres
    try:
        start = _time.monotonic()
        async for session in get_session():
            await session.execute(__import__("sqlalchemy").text("SELECT 1"))
            checks["postgres"] = {"status": "up", "latency_ms": round((_time.monotonic() - start) * 1000, 1)}
    # rationale: health probe best-effort; single-dependency failure degrades overall status, not the probe itself
    except Exception as e:
        checks["postgres"] = {"status": "down", "error": str(e)[:100]}

    # Check Redis
    try:
        start = _time.monotonic()
        redis = get_redis()
        await redis.ping()
        checks["redis"] = {"status": "up", "latency_ms": round((_time.monotonic() - start) * 1000, 1)}
    # rationale: health probe best-effort; single-dependency failure degrades overall status, not the probe itself
    except Exception as e:
        checks["redis"] = {"status": "down", "error": str(e)[:100]}

    # Check Weaviate
    try:
        from cyrenza.rag.vector_store import get_vector_store
        store = await get_vector_store()
        if store._client:
            checks["weaviate"] = {"status": "up"}
        else:
            checks["weaviate"] = {"status": "down", "error": "Not connected"}
    # rationale: health probe best-effort; single-dependency failure degrades overall status, not the probe itself
    except Exception as e:
        checks["weaviate"] = {"status": "down", "error": str(e)[:100]}

    # Check LLM configured
    checks["llm_configured"] = bool(settings.anthropic_api_key or settings.openai_api_key or settings.google_api_key)

    # Check routing health (embedding matrix readiness)
    try:
        from cyrenza.agents.routing_pre_and_post import get_routing_health
        routing_health = get_routing_health()
        checks["routing"] = routing_health
    # rationale: health probe best-effort; single-dependency failure degrades overall status, not the probe itself
    except Exception as e:
        checks["routing"] = {"mode": "unknown", "ready": False, "error": str(e)[:100]}

    # Determine overall status
    pg_up = checks.get("postgres", {}).get("status") == "up"
    redis_up = checks.get("redis", {}).get("status") == "up"
    weaviate_up = checks.get("weaviate", {}).get("status") == "up"
    routing_ready = checks.get("routing", {}).get("ready", False)

    # Routing degradation is "degraded", not "unhealthy" — the system still
    # answers requests via deterministic fallback, just without embedding-
    # based semantic routing.
    if pg_up and redis_up and weaviate_up and routing_ready:
        status = "healthy"
    elif pg_up and (not redis_up or not weaviate_up or not routing_ready):
        status = "degraded"
    else:
        status = "unhealthy"

    return {
        "status": status,
        "version": "4.0.0",
        "agents_loaded": registry.count,
        "environment": settings.environment,
        "checks": checks,
    }
