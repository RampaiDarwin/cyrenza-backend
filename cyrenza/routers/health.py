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
import os
import tempfile
import time as _time
from pathlib import Path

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


def _down(exc: BaseException) -> dict[str, object]:
    """Return a readiness-safe dependency failure.

    Dependency exception messages often contain DSNs, bucket names, hosts or
    provider response bodies.  The public health contract reports the failure
    class only; detailed diagnostics belong in restricted logs.
    """
    return {"status": "down", "error": exc.__class__.__name__}


async def _probe_postgres() -> dict[str, object]:
    try:
        start = _time.monotonic()
        async with asyncio.timeout(3.0):
            async for session in get_session():
                await session.execute(__import__("sqlalchemy").text("SELECT 1"))
                return {
                    "status": "up",
                    "latency_ms": round((_time.monotonic() - start) * 1000, 1),
                }
        return {"status": "down", "error": "session_unavailable"}
    # rationale: readiness must translate every database driver failure into a fail-closed status without crashing the probe endpoint
    except Exception as exc:
        return _down(exc)


async def _probe_redis() -> dict[str, object]:
    try:
        start = _time.monotonic()
        redis = get_redis()
        await asyncio.wait_for(redis.execute_command("PING"), timeout=3.0)
        return {
            "status": "up",
            "latency_ms": round((_time.monotonic() - start) * 1000, 1),
        }
    # rationale: readiness must translate every Redis client/network failure into a fail-closed status without crashing the probe endpoint
    except Exception as exc:
        return _down(exc)


async def _probe_weaviate() -> dict[str, object]:
    try:
        from cyrenza.rag.vector_store import get_vector_store

        store = await asyncio.wait_for(get_vector_store(), timeout=3.0)
        client = store._client
        if client is None:
            return {"status": "down", "error": "not_connected"}
        result = client.is_ready()
        if asyncio.iscoroutine(result):
            result = await asyncio.wait_for(result, timeout=3.0)
        return (
            {"status": "up"}
            if result is True
            else {"status": "down", "error": "not_ready"}
        )
    # rationale: readiness must translate every Weaviate client/network failure into a fail-closed status without crashing the probe endpoint
    except Exception as exc:
        return _down(exc)


def _local_storage_roots() -> set[Path]:
    roots = {
        Path(settings.local_storage_path),
        Path(
            settings.local_quarantine_storage_path
            or settings.local_storage_path
        ),
        Path(
            settings.local_trusted_storage_path
            or settings.local_storage_path
        ),
    }
    return {root.expanduser().resolve() for root in roots}


def _probe_local_storage_sync() -> int:
    roots = _local_storage_roots()
    for root in roots:
        if not root.is_dir() or not os.access(root, os.R_OK | os.W_OK | os.X_OK):
            raise RuntimeError("local_storage_unavailable")
        descriptor, probe_path = tempfile.mkstemp(
            prefix=".cyrenza-ready-",
            dir=root,
        )
        try:
            os.write(descriptor, b"ready")
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
            Path(probe_path).unlink(missing_ok=True)
    return len(roots)


def _probe_s3_storage_sync() -> int:
    from cyrenza.vault.storage import _s3_client

    buckets = {
        settings.s3_bucket,
        settings.s3_quarantine_bucket or settings.s3_bucket,
        settings.s3_trusted_bucket or settings.s3_bucket,
    }
    buckets.discard("")
    if not buckets:
        raise RuntimeError("s3_bucket_not_configured")
    client = _s3_client(settings)
    for bucket in buckets:
        client.head_bucket(Bucket=bucket)
    return len(buckets)


def _probe_gcs_storage_sync() -> int:
    from google.cloud import storage as gcs

    buckets = {
        settings.gcs_bucket,
        settings.gcs_quarantine_bucket or settings.gcs_bucket,
        settings.gcs_trusted_bucket or settings.gcs_bucket,
    }
    buckets.discard("")
    if not buckets:
        raise RuntimeError("gcs_bucket_not_configured")
    client = gcs.Client()
    for bucket_name in buckets:
        if not client.bucket(bucket_name).exists(client=client):
            raise RuntimeError("gcs_bucket_unavailable")
    return len(buckets)


async def _probe_object_storage() -> dict[str, object]:
    backend = (settings.storage_backend or "").strip().lower()
    probes = {
        "local": _probe_local_storage_sync,
        "s3": _probe_s3_storage_sync,
        "gcs": _probe_gcs_storage_sync,
    }
    probe = probes.get(backend)
    if probe is None:
        return {"status": "down", "error": "unsupported_backend"}
    try:
        location_count = await asyncio.wait_for(
            asyncio.to_thread(probe),
            timeout=5.0,
        )
        return {
            "status": "up",
            "backend": backend,
            "locations": location_count,
        }
    # rationale: readiness spans three storage SDKs whose failure hierarchies differ; every failure is a fail-closed storage result
    except Exception as exc:
        return {**_down(exc), "backend": backend or "unknown"}


async def _probe_clamav() -> dict[str, object]:
    if settings.vault_malware_scan_mode != "clamav":
        return {"status": "not_required"}
    try:
        from cyrenza.vault.malware import check_clamav_health

        result = await asyncio.wait_for(check_clamav_health(settings), timeout=3.0)
        return {
            "status": "up",
            "signature_age_seconds": round(result.signature_age_seconds),
        }
    # rationale: readiness must fail closed for any scanner protocol, signature or network failure without crashing the probe endpoint
    except Exception as exc:
        return _down(exc)


def _runtime_checks(request: Request) -> dict[str, object]:
    deployed = settings.environment not in {"development", "test"}
    preflight = dict(
        getattr(request.app.state, "operational_preflight", {})
    )
    from cyrenza.observability.runtime_readiness import RUNTIME_READINESS
    from cyrenza.observability.task_manager import TASK_MANAGER

    required_tasks = {"scheduler_loop", "connector_sync_engine"}
    active_tasks = TASK_MANAGER.active_names()
    workers = {
        name: ("up" if name in active_tasks else "down")
        for name in sorted(required_tasks)
    }
    maximum_ages = {
        "scheduler_loop": 150.0,
        "connector_sync_engine": max(
            float(settings.connector_sync_interval) * 2 + 30,
            120.0,
        ),
        "vault_ingest_recovery": 180.0,
        "document_processing_recovery": 180.0,
        "work_document_interpretation_recovery": 180.0,
        "tabular_recovery": 180.0,
        "stream_recovery": 180.0,
    }
    component_gate = {
        name: (
            "up"
            if RUNTIME_READINESS.is_fresh_and_ready(name, max_age=max_age)
            else "down"
        )
        for name, max_age in maximum_ages.items()
    }
    if not deployed and not preflight:
        preflight = {
            "clamav": "not_required",
            "parser_isolation": "not_required",
            "startup_recovery": "not_observed",
        }
        workers = {name: "not_observed" for name in sorted(required_tasks)}
    return {
        "deployed_gate": deployed,
        "preflight": preflight,
        "workers": workers,
        "components": RUNTIME_READINESS.snapshot(),
        "component_gate": component_gate,
    }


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

    postgres, redis, weaviate, storage, clamav, embeddings = await asyncio.gather(
        _probe_postgres(),
        _probe_redis(),
        _probe_weaviate(),
        _probe_object_storage(),
        _probe_clamav(),
        _probe_embeddings(),
    )
    checks["postgres"] = postgres
    checks["redis"] = redis
    checks["weaviate"] = weaviate
    checks["object_storage"] = storage
    checks["clamav"] = clamav
    checks["runtime"] = _runtime_checks(request)

    # Brain — LIVE embeddings probe (cached) + chat-provider config. Pre-
    # remediation this was just `bool(any key set)`: a green light over a dead
    # key. Now an actually-broken embeddings provider shows as down.
    checks["embeddings"] = embeddings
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
    storage_up = checks.get("object_storage", {}).get("status") == "up"
    routing_ready = checks.get("routing", {}).get("ready", False)
    embeddings_up = checks.get("embeddings", {}).get("status") == "up"
    chat_ok = checks["chat"]["configured"]

    # The brain (chat provider) + Postgres are load-bearing; their loss is
    # "unhealthy". Embeddings / Redis / Weaviate / routing loss degrades the
    # product (routing falls back to keywords, RAG is unavailable) but it still
    # answers — "degraded", surfaced loudly in the body.
    if not pg_up or not chat_ok:
        status = "unhealthy"
    elif embeddings_up and redis_up and weaviate_up and storage_up and routing_ready:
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
async def readyz(request: Request):
    """Fail-closed readiness for every load-bearing production boundary."""
    postgres, redis, weaviate, storage, clamav, embeddings = await asyncio.gather(
        _probe_postgres(),
        _probe_redis(),
        _probe_weaviate(),
        _probe_object_storage(),
        _probe_clamav(),
        _probe_embeddings(),
    )
    runtime = _runtime_checks(request)
    checks: dict[str, object] = {
        "postgres": postgres,
        "redis": redis,
        "weaviate": weaviate,
        "object_storage": storage,
        "clamav": clamav,
        "embeddings": embeddings,
        "chat_configured": _chat_configured(settings),
        "runtime": runtime,
    }
    deployed = bool(runtime["deployed_gate"])
    operational_ready = True
    if deployed:
        preflight = runtime["preflight"]
        workers = runtime["workers"]
        component_gate = runtime["component_gate"]
        operational_ready = (
            isinstance(preflight, dict)
            and preflight.get("clamav") == "ready"
            and preflight.get("parser_isolation") == "ready"
            and preflight.get("startup_recovery") == "ready"
            and isinstance(workers, dict)
            and all(status == "up" for status in workers.values())
            and isinstance(component_gate, dict)
            and all(status == "up" for status in component_gate.values())
        )

    ready = (
        postgres.get("status") == "up"
        and redis.get("status") == "up"
        and weaviate.get("status") == "up"
        and storage.get("status") == "up"
        and clamav.get("status") in {"up", "not_required"}
        and bool(checks["chat_configured"])
        and embeddings.get("status") == "up"
        and operational_ready
    )
    return JSONResponse(content={"ready": ready, "checks": checks}, status_code=200 if ready else 503)
