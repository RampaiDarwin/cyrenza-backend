"""``/v1/platform/system/health`` — service-health rollup.

Wraps the existing ``/health`` endpoint logic but returns the typed
``SystemHealthResponse`` shape the admin app's ``systemService`` expects.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from cyrenza.app_deps import AuthContext, get_current_user
from cyrenza.routers.platform._common import require_platform_admin

router = APIRouter(tags=["platform"])


class ServiceCheck(BaseModel):
    status: str
    latency_ms: float | None = None
    error: str | None = None


class SystemHealthResponse(BaseModel):
    status: str
    maintenance_mode: bool
    checks: dict[str, ServiceCheck]
    timestamp: str


async def _check_postgres() -> ServiceCheck:
    from time import perf_counter

    from sqlalchemy import text

    from cyrenza.db import get_session
    try:
        t0 = perf_counter()
        async for session in get_session():
            await session.execute(text("SELECT 1"))
            break
        return ServiceCheck(
            status="healthy", latency_ms=(perf_counter() - t0) * 1000,
        )
    except Exception as exc:  # rationale: health check must report not raise
        return ServiceCheck(status="unhealthy", error=str(exc)[:200])


async def _check_redis() -> ServiceCheck:
    from time import perf_counter

    from cyrenza.db import get_redis
    try:
        redis = get_redis()
        t0 = perf_counter()
        await redis.ping()
        return ServiceCheck(
            status="healthy", latency_ms=(perf_counter() - t0) * 1000,
        )
    except Exception as exc:  # rationale: health check must report not raise
        return ServiceCheck(status="unhealthy", error=str(exc))


async def _check_weaviate() -> ServiceCheck:
    try:
        from cyrenza.rag.vector_store import get_vector_store
        store = await get_vector_store()
        client = getattr(store, "_client", None)
        if client is None:
            return ServiceCheck(status="unavailable", error="not configured")
        return ServiceCheck(status="healthy")
    except Exception as exc:  # rationale: health check must report not raise
        return ServiceCheck(status="unavailable", error=str(exc)[:200])


@router.get("/platform/system/health", response_model=SystemHealthResponse)
async def system_health(
    auth: AuthContext = Depends(get_current_user),
) -> SystemHealthResponse:
    require_platform_admin(auth)
    checks = {
        "postgres": await _check_postgres(),
        "redis": await _check_redis(),
        "weaviate": await _check_weaviate(),
    }
    statuses = {c.status for c in checks.values()}
    if statuses == {"healthy"}:
        overall = "healthy"
    elif "unhealthy" in statuses:
        overall = "unhealthy"
    else:
        overall = "degraded"
    return SystemHealthResponse(
        status=overall,
        maintenance_mode=False,
        checks=checks,
        timestamp=datetime.now(UTC).isoformat(),
    )


__all__ = ["router"]
