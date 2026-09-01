"""
FastAPI application. One service, one process.
Thin shell: lifespan, middleware, mount routers.
"""

import logging
import uuid
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from cyrenza.agents.registry import AgentRegistry
from cyrenza.config import get_settings
from cyrenza.db import lifespan_db
from cyrenza.exceptions import CyrenzaError, RateLimitError
from cyrenza.routers import (
    admin,
    api_keys,
    artifacts,
    auth,
    billing,
    chat,
    connectors,
    conversations,
    cre_deals,
    cre_decisions,
    cre_document_intelligence,
    cre_intake,
    cre_policy,
    cre_precedents,
    cre_production,
    cre_professional_work,
    cre_property_performance,
    cre_tables,
    cre_tabular,
    cre_underwriting,
    cre_valuation,
    firm_knowledge,
    gdpr,
    health,
    org,
    templates,
    users,
    vault,
    workspaces,
)
from cyrenza.routers import (
    citations as citations_router,  # 2026-05-20 — opaque citation-handle resolver
)
from cyrenza.routers.platform import router as platform_router

logger = structlog.get_logger(__name__)

# Every public mutation verb exposed by the FastAPI routing graph. Keep this a
# named contract so a route cannot be added while browser preflight silently
# rejects it.
PUBLIC_CORS_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    deployed = settings.environment not in {"development", "test"}
    app.state.operational_preflight = {
        "clamav": "not_required",
        "parser_isolation": "not_required",
        "startup_recovery": "pending",
    }
    # Configure structured logging
    from cyrenza.observability.log_scrubber import scrub_signed_urls

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            # Phase 7 H2: redact signed-URL signatures from every log
            # record. Runs after exc_info so breadcrumb URLs inside
            # stack traces are also scrubbed.
            scrub_signed_urls,  # type: ignore[list-item]
            structlog.processors.JSONRenderer() if settings.log_format == "json" else structlog.dev.ConsoleRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(settings.log_level.upper())),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )
    logging.basicConfig(format="%(message)s", level=logging.getLevelName(settings.log_level.upper()))

    # PR-I2: production-only guard against placeholder / short secrets.
    # Runs before lifespan_db() so a misconfigured deploy fails fast
    # without ever opening a database connection.
    from cyrenza.security.secret_guard import assert_production_secrets_configured

    assert_production_secrets_configured(settings)
    from cyrenza.security.secret_guard import assert_development_auth0_database_roles

    assert_development_auth0_database_roles(settings)
    if deployed and settings.vault_malware_scan_mode == "clamav":
        from cyrenza.vault.malware import check_clamav_health

        clamav_health = await check_clamav_health(settings)
        logger.info(
            "clamav_preflight_ok",
            version=clamav_health.version,
            signature_age_hours=round(
                clamav_health.signature_age_seconds / 3600,
                2,
            ),
        )
        app.state.operational_preflight["clamav"] = "ready"
    if deployed:
        from cyrenza.vault.parser_boundary import validate_linux_parser_sandbox

        sandbox_controls = await validate_linux_parser_sandbox()
        logger.info(
            "vault_parser_sandbox_preflight_ok",
            controls=sorted(sandbox_controls),
        )
        app.state.operational_preflight["parser_isolation"] = "ready"

    # Remediation Phase 1.2: LOUD provider preflight. A deploy with no working
    # brain used to boot green and then fail every request (chat, routing,
    # vault, memory). This does not block boot — local/dev may run keyless on
    # purpose — but an operator now sees the degradation in the first seconds of
    # logs instead of discovering it through user-facing failures.
    try:
        from cyrenza.llm.registry import chat_provider_configured
        from cyrenza.rag.embeddings import embeddings_configured

        _chat_ok = chat_provider_configured(settings)
        _emb_ok = embeddings_configured()
        if not _chat_ok or not _emb_ok:
            logger.error(
                "provider_preflight_degraded",
                chat_configured=_chat_ok,
                embeddings_configured=_emb_ok,
                hint=(
                    "No working LLM/embeddings provider. Chat/routing/vault/memory "
                    "will fail or degrade. Set GOOGLE_API_KEY + CHAT_PROVIDER=gemini "
                    "+ EMBEDDING_PROVIDER=gemini (free tier) or a paid provider key."
                ),
            )
        else:
            logger.info(
                "provider_preflight_ok",
                chat_provider=(settings.chat_provider or "default"),
                embeddings_provider=settings.embedding_provider,
            )
    # rationale: preflight is informational; never block boot on the check itself
    except Exception as _pf_err:
        logger.warning("provider_preflight_failed", error=str(_pf_err)[:200])

    async with lifespan_db():
        # Initialize centralized tracing
        from cyrenza.observability.tracing import init_tracing

        init_tracing(otel_enabled=settings.otel_enabled, endpoint=settings.otel_endpoint)

        # PR-I7 follow-up: verify Redis maxmemory-policy won't silently
        # evict refresh tokens + rate-limit counters under memory pressure.
        # Non-fatal — logs a warning on unsafe policies.
        try:
            from cyrenza.db import get_redis
            from cyrenza.observability.redis_config_check import (
                check_redis_eviction_policy,
            )

            await check_redis_eviction_policy(get_redis())
        # rationale: startup best-effort; degraded startup is preferable to boot failure for optional subsystems
        except Exception as _redis_chk_err:  # rationale: startup check is informational; failure must not block boot
            logger.debug(
                "redis_config_check_skipped",
                error=str(_redis_chk_err)[:200],
            )

        from cyrenza.db import _engine

        is_postgres = "postgresql" in settings.database_url

        if settings.environment == "production" and not is_postgres:
            raise RuntimeError(
                "Production requires PostgreSQL (RLS is the multi-tenant "
                "boundary and is PostgreSQL-only). Got "
                f"{settings.database_url.split('://')[0] or 'unknown'}."
            )

        # Runtime verifies schema security but never mutates it. Alembic and
        # RLS policy creation belong to the separately privileged migration
        # command. This check fails closed before serving traffic.
        if _engine and is_postgres:
            from cyrenza.security.rls_audit import verify_rls_policies

            await verify_rls_policies(_engine)

        if settings.environment == "development" and settings.auth_provider == "local":
            await _seed_dev_user()

        # Load agents. We attach to app.state for request-scoped lookup AND
        # bind the module-level singleton so background tasks (which don't
        # have access to app.state) can call ``get_registry()``.
        registry = AgentRegistry(settings.agent_definitions_path)
        registry.load()
        app.state.agent_registry = registry
        # Bind the module-level singleton for background-task use.
        from cyrenza.agents import registry as _registry_module

        _registry_module._registry = registry
        logger.info(f"Loaded {registry.count} agents")

        # Startup validation: fail fast if agent registry is degraded. This
        # catches YAML parse errors and schema drift early instead of letting
        # the service come up with a partial catalog and route to wrong agents.
        if registry.count < settings.routing_min_expected_agents:
            logger.error(
                "agent_registry_degraded",
                loaded=registry.count,
                expected_minimum=settings.routing_min_expected_agents,
            )
            # Non-fatal in dev, but very loud so ops notice.
            if settings.environment == "production":
                raise RuntimeError(
                    f"Agent registry has {registry.count} agents but "
                    f"{settings.routing_min_expected_agents} expected. "
                    "Refusing to start."
                )

        # Init tool registry
        from cyrenza.tools.registry import init_tool_registry

        init_tool_registry()

        # Startup-only tokenizer drift check.
        try:
            from cyrenza.llm.tokenizer import heuristic_vs_tokenizer_ratio

            _benchmark = (
                "I reviewed the Atlantic Quarter underwriting: in-place NOI "
                "is R15.7M and normalized NOI is R15.2M. At R185M, the "
                "going-in cap rate is 8.2% and debt service coverage is "
                "1.21x. The downside case stresses occupancy to 85% and "
                "the exit cap rate to 9.5%."
            )
            _ratio = heuristic_vs_tokenizer_ratio(_benchmark)
            logger.info("tokenizer_drift_check", heuristic_over_tokenizer=round(_ratio, 3))
        # rationale: startup best-effort; degraded startup is preferable to boot failure for optional subsystems
        except Exception as _exc:  # pragma: no cover — never fatal
            logger.warning("tokenizer_drift_check_failed", error=str(_exc))

        # Init the closed CRE source-connector registry.
        from cyrenza.connectors.registry import init_connector_registry

        init_connector_registry()

        # Pre-compute agent embeddings for routing.
        #
        # The router (cyrenza/agents/router.py) delegates health reporting
        # to cyrenza/agents/routing_pre_and_post which:
        #   - emits cyrenza_routing_embeddings_ready gauge (1 on success, 0 on failure)
        #   - /health endpoint reports mode ("embeddings" | "degraded")
        #   - schedules background retry via schedule_retry()
        #
        # We call compute_agent_embeddings unconditionally. It internally
        # checks for the OpenAI key via the embed_fn. On failure, it calls
        # mark_embeddings_degraded and we schedule a retry.
        try:
            from cyrenza.agents.router import compute_agent_embeddings
            from cyrenza.agents.routing_pre_and_post import (
                is_embeddings_ready as _is_embeddings_ready,
            )
            from cyrenza.agents.routing_pre_and_post import (
                mark_embeddings_degraded,
            )
            from cyrenza.agents.routing_pre_and_post import (
                schedule_retry as _schedule_embedding_retry,
            )
            from cyrenza.rag.embeddings import embed_batch, embeddings_configured

            if not settings.precompute_agent_embeddings:
                # Skip the (potentially hundreds of) startup embedding calls.
                # Routing degrades to the deterministic KEYWORD fallback until
                # embeddings are computed. Useful for fast/cheap boots and for
                # the Slice-1 e2e (a credit memo is pure synthesis — no RAG) so
                # a free-tier embeddings quota isn't spent just to start.
                mark_embeddings_degraded("precompute disabled (precompute_agent_embeddings=false)")
                logger.info(
                    "agent_embeddings_precompute_skipped",
                    hint="routing uses keyword fallback; set PRECOMPUTE_AGENT_EMBEDDINGS=true for semantic routing",
                )
            elif embeddings_configured():
                # Pluggable check — works for openai / gemini / ollama. This
                # previously hardcoded `openai_api_key`, so a gemini-only deploy
                # never computed embeddings and silently ran degraded routing
                # forever. Now any configured provider drives the precompute.
                compute_agent_embeddings(registry, embed_fn=embed_batch)
            else:
                mark_embeddings_degraded("no embeddings provider configured")

            # Schedule a background retry only when precompute is ENABLED but
            # didn't succeed (e.g. provider briefly down). When precompute is
            # disabled, degraded routing is intentional — don't retry.
            if settings.precompute_agent_embeddings and not _is_embeddings_ready():

                def _retry_compute():
                    compute_agent_embeddings(registry, embed_fn=embed_batch)

                _schedule_embedding_retry(
                    compute_fn=_retry_compute,
                    initial_interval=settings.routing_embeddings_retry_interval_seconds,
                    max_interval=settings.routing_embeddings_retry_max_interval_seconds,
                )
                logger.warning(
                    "agent_routing_degraded",
                    hint="Running without embedding-based routing. "
                    "Background retry scheduled. Monitor cyrenza_routing_embeddings_ready gauge.",
                )
            elif _is_embeddings_ready():
                logger.info(
                    "agent_routing_ready",
                    mode="embeddings",
                    agent_count=registry.count,
                )
        # rationale: startup best-effort; degraded startup is preferable to boot failure for optional subsystems
        except Exception as e:
            # Don't fail startup — log loud and rely on the retry loop.
            logger.error(
                "agent_embeddings_startup_crashed",
                error=str(e)[:300],
                hint="routing will use deterministic fallback until retry succeeds",
            )

        # Initialize Weaviate. Phase 4: in production we fail startup if
        # Weaviate is unreachable and `require_weaviate_at_startup` is true.
        # Dev keeps the warn-and-continue behaviour so you can run the app
        # without a vector store.
        weaviate_settings = get_settings()
        try:
            from cyrenza.rag.vector_store import get_vector_store

            store = await get_vector_store()
            if store._client:
                logger.info("Weaviate connected")
            elif weaviate_settings.require_weaviate_at_startup:
                raise RuntimeError(
                    "Weaviate unavailable and require_weaviate_at_startup=true — "
                    "refusing to start in a silently-degraded state"
                )
            else:
                logger.warning("Weaviate not available — RAG and semantic memory disabled")
        except RuntimeError:
            # Explicit fail-fast — propagate.
            raise
        # rationale: startup best-effort; degraded startup is preferable to boot failure for optional subsystems
        except Exception as e:
            if weaviate_settings.require_weaviate_at_startup:
                raise RuntimeError(f"Weaviate initialization failed and require_weaviate_at_startup=true: {e}") from e
            logger.warning(f"Weaviate initialization failed: {e}")

        # Retry pending ingestions
        from cyrenza.observability.runtime_readiness import (
            mark_runtime_failed,
            mark_runtime_ready,
        )

        try:
            await _retry_pending_ingestions()
            mark_runtime_ready("vault_ingest_recovery")
        # rationale: startup best-effort; degraded startup is preferable to boot failure for optional subsystems
        except Exception as e:
            mark_runtime_failed("vault_ingest_recovery", e)
            logger.warning(f"Pending ingestion retry failed: {e}")

        # Deal-document processing uses its interpretation receipt as a
        # durable queue row. Reclaim queued/retrying work and attempts that
        # were interrupted by the previous process before serving traffic.
        from cyrenza.cre.document_processing import (
            recover_document_processing_runs,
        )
        from cyrenza.cre.tabular import recover_tabular_runs
        from cyrenza.cre.work_document_interpretation import (
            recover_work_document_interpretation_runs,
        )
        from cyrenza.pipeline.stream_persistence import (
            recover_stale_stream_snapshots,
        )

        startup_recoveries = (
            ("document_processing_recovery", recover_document_processing_runs),
            (
                "work_document_interpretation_recovery",
                recover_work_document_interpretation_runs,
            ),
            ("tabular_recovery", recover_tabular_runs),
            ("stream_recovery", recover_stale_stream_snapshots),
        )
        startup_recovery_ready = True
        for recovery_name, recovery in startup_recoveries:
            try:
                await recovery()
                mark_runtime_ready(recovery_name)
            # rationale: each durable queue is isolated and retried by the scheduler
            except Exception as exc:
                startup_recovery_ready = False
                mark_runtime_failed(recovery_name, exc)
                logger.warning(
                    "startup_recovery_failed",
                    recovery=recovery_name,
                    error_type=exc.__class__.__name__,
                )
        app.state.operational_preflight["startup_recovery"] = "ready" if startup_recovery_ready else "failed"

        # Cyrenza is one FastAPI service and one process. Background work is
        # supervised inside that process; durable database rows let every
        # drainer recover after a restart.
        from cyrenza.observability.task_manager import spawn as _spawn_task
        from cyrenza.scheduler.runner import scheduler_loop

        _spawn_task("scheduler_loop", scheduler_loop(interval=60))

        from cyrenza.connectors.sync_engine import sync_engine_loop

        _spawn_task(
            "connector_sync_engine",
            sync_engine_loop(interval=settings.connector_sync_interval),
        )

        # Event-loop lag sampling is relevant in every deployment mode.
        from cyrenza.observability.metrics import event_loop_lag_sampler

        _spawn_task(
            "event_loop_lag_sampler",
            event_loop_lag_sampler(interval=1.0),
        )

        yield

        # Drain every supervised background task — cancels any that are
        # still running and waits briefly for them to exit cleanly.
        from cyrenza.observability.task_manager import shutdown_task_manager

        await shutdown_task_manager(timeout=10.0)

        # Assistant providers and Weaviate own persistent network transports.
        # Release them explicitly so shutdown never relies on destructors.
        from cyrenza.llm.providers import close_llm_providers
        from cyrenza.rag.vector_store import close_vector_store

        await close_llm_providers()
        await close_vector_store()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Cyrenza",
        version="4.0.0",
        description="Enterprise commercial real estate work and execution platform",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=list(PUBLIC_CORS_METHODS),
        allow_headers=[
            "Authorization",  # JWT / API key
            "Content-Type",  # POST bodies
            "X-Request-ID",  # Request correlation
            "X-Workspace-ID",  # Workspace scoping on cross-origin requests
            "X-Tenant-ID",  # Dev mode tenant override (see _dev_user)
            "Accept",  # Content negotiation (SSE needs text/event-stream)
            "Cache-Control",  # SSE clients send no-cache
            "Last-Event-ID",  # SSE reconnection (RFC 8895)
        ],
        expose_headers=[
            "X-Request-ID",  # Frontend reads this for error correlation
            "Content-Disposition",  # Frontend reads this for download filenames
        ],
    )

    # Request correlation ID + logging as pure ASGI middleware
    from starlette.types import ASGIApp, Receive, Scope, Send

    class RequestLoggingMiddleware:
        def __init__(self, app: ASGIApp):
            self.app = app

        async def __call__(self, scope: Scope, receive: Receive, send: Send):
            if scope["type"] != "http":
                await self.app(scope, receive, send)
                return

            import time as _time

            from starlette.requests import Request as _Request

            request = _Request(scope, receive)
            request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
            scope.setdefault("state", {})
            scope["state"]["request_id"] = request_id
            structlog.contextvars.clear_contextvars()
            structlog.contextvars.bind_contextvars(request_id=request_id)

            start = _time.monotonic()
            status_code = 500

            async def send_with_tracking(message):
                nonlocal status_code
                if message["type"] == "http.response.start":
                    status_code = message["status"]
                    headers = list(message.get("headers", []))
                    headers.append((b"x-request-id", request_id.encode()))
                    # Security headers
                    headers.append((b"strict-transport-security", b"max-age=31536000; includeSubDomains"))
                    headers.append((b"x-content-type-options", b"nosniff"))
                    headers.append((b"x-frame-options", b"DENY"))
                    headers.append((b"referrer-policy", b"strict-origin-when-cross-origin"))
                    headers.append((b"permissions-policy", b"camera=(), microphone=(), geolocation=()"))
                    message = {**message, "headers": headers}
                elif message["type"] == "http.response.body" and not message.get("more_body", False):
                    duration_ms = (_time.monotonic() - start) * 1000
                    # R10 — flush per-request cost accumulator before
                    # the log line so the histogram observation and the
                    # http_request log line carry the same request_id.
                    try:
                        from cyrenza.observability.metrics import flush_request_cost

                        await flush_request_cost(
                            request_id,
                            outcome="ok" if status_code < 400 else "error",
                        )
                    # rationale: flush is best-effort observability; never break the response
                    except Exception:
                        pass
                    logger.info(
                        "http_request",
                        method=request.method,
                        path=request.url.path,
                        status=status_code,
                        duration_ms=round(duration_ms, 1),
                    )
                await send(message)

            await self.app(scope, receive, send_with_tracking)

    app.add_middleware(RequestLoggingMiddleware)

    # OpenTelemetry
    if settings.otel_enabled:
        try:
            from opentelemetry import trace
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
            from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
            from opentelemetry.sdk.trace import TracerProvider
            from opentelemetry.sdk.trace.export import BatchSpanProcessor

            provider = TracerProvider()
            if settings.otel_endpoint:
                provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otel_endpoint)))
            trace.set_tracer_provider(provider)
            FastAPIInstrumentor.instrument_app(app)
            logger.info("OpenTelemetry initialized", endpoint=settings.otel_endpoint)
        # rationale: startup best-effort; degraded startup is preferable to boot failure for optional subsystems
        except Exception as e:
            logger.warning("OpenTelemetry initialization failed", error=str(e))

    # Exception handlers
    @app.exception_handler(RateLimitError)
    async def rate_limit_handler(request, exc: RateLimitError):
        return JSONResponse(
            status_code=429,
            content={"error": exc.code, "message": exc.message},
            headers={"Retry-After": str(exc.retry_after)},
        )

    @app.exception_handler(CyrenzaError)
    async def cyrenza_error_handler(request, exc: CyrenzaError):
        logger.error("cyrenza_error", code=exc.code, message=exc.message)
        return JSONResponse(
            status_code=500,
            content={"error": exc.code, "message": exc.message},
        )

    # Mount routers
    app.include_router(health.router)
    app.include_router(auth.router, prefix="/v1")
    app.include_router(chat.router, prefix="/v1")
    app.include_router(conversations.router, prefix="/v1")
    app.include_router(cre_decisions.router, prefix="/v1", include_in_schema=False)
    app.include_router(cre_document_intelligence.router, prefix="/v1", include_in_schema=False)
    app.include_router(cre_deals.router, prefix="/v1")
    app.include_router(cre_intake.router, prefix="/v1")
    app.include_router(cre_policy.router, prefix="/v1")
    app.include_router(cre_professional_work.router, prefix="/v1")
    app.include_router(cre_professional_work.internal_router, prefix="/v1")
    app.include_router(cre_precedents.router, prefix="/v1")
    app.include_router(cre_production.router, prefix="/v1", include_in_schema=False)
    app.include_router(cre_property_performance.router, prefix="/v1", include_in_schema=False)
    app.include_router(cre_tabular.router, prefix="/v1")
    app.include_router(cre_tables.router, prefix="/v1", include_in_schema=False)
    app.include_router(cre_underwriting.router, prefix="/v1", include_in_schema=False)
    app.include_router(cre_valuation.router, prefix="/v1", include_in_schema=False)
    app.include_router(citations_router.router, prefix="/v1")
    app.include_router(users.router, prefix="/v1")
    app.include_router(workspaces.router, prefix="/v1")
    app.include_router(vault.router, prefix="/v1")
    app.include_router(artifacts.router, prefix="/v1")
    app.include_router(billing.router, prefix="/v1")
    app.include_router(api_keys.router, prefix="/v1")
    app.include_router(org.router, prefix="/v1")
    app.include_router(admin.router, prefix="/v1")
    app.include_router(platform_router, prefix="/v1")
    app.include_router(gdpr.router, prefix="/v1")
    app.include_router(templates.router, prefix="/v1")
    app.include_router(connectors.router, prefix="/v1")
    # Tranche 8 — Firm Knowledge Moat admin surface.
    app.include_router(firm_knowledge.router, prefix="/v1")

    # Prometheus metrics endpoint
    if settings.metrics_enabled:
        from secrets import compare_digest

        from fastapi.responses import Response

        @app.get("/metrics", tags=["observability"])
        async def metrics_endpoint(request: Request):
            expected_token = str(settings.metrics_bearer_token or "").strip()
            if not expected_token and not settings.metrics_allow_unauthenticated:
                return Response(status_code=503)
            if expected_token:
                supplied = request.headers.get("authorization", "")
                if not compare_digest(supplied, f"Bearer {expected_token}"):
                    # Do not advertise the operational endpoint to an
                    # unauthenticated caller.
                    return Response(status_code=404)
            try:
                from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

                return Response(
                    content=generate_latest(),
                    media_type=CONTENT_TYPE_LATEST,
                )
            except ImportError:
                return Response(content=b"# prometheus_client not installed", status_code=503)

    return app


# ---------------------------------------------------------------------------
# Dev user seeding
# ---------------------------------------------------------------------------


async def _seed_dev_user() -> None:
    """Ensure the isolated local engineer identity and personal workspace."""
    try:
        import bcrypt

        from cyrenza.db import _session_factory, set_current_tenant
        from cyrenza.models import TenantRow, UserRow
        from cyrenza.workspaces.lifecycle import ensure_personal_workspace

        if not _session_factory:
            return

        set_current_tenant("dev-tenant")

        async with _session_factory() as session:
            async with session.begin():
                existing = await session.get(TenantRow, "dev-tenant")
                if existing is None:
                    session.add(
                        TenantRow(
                            id="dev-tenant",
                            name="Cyrenza Development Firm",
                            slug="cyrenza-development",
                            plan="enterprise",
                        )
                    )

                user = await session.get(UserRow, "dev-user")
                if user is None:
                    password_hash = bcrypt.hashpw(b"CyrenzaDev2026!", bcrypt.gensalt()).decode()
                    user = UserRow(
                        id="dev-user",
                        tenant_id="dev-tenant",
                        email="dev@cyrenza.com",
                        username="dev",
                        password_hash=password_hash,
                        role="owner",
                        status="active",
                        identity_provider="local",
                        email_verified=True,
                        profile={"first_name": "Dev", "last_name": "User"},
                    )
                    session.add(user)
                    await session.flush()
                elif user.tenant_id != "dev-tenant":
                    raise RuntimeError("Local developer identity has an invalid firm")

                await ensure_personal_workspace(session, user=user)

            logger.info("Local development identity ready", email="dev@cyrenza.com")

    # rationale: startup best-effort; degraded startup is preferable to boot failure for optional subsystems
    except Exception as e:
        logger.warning(f"Dev user seeding failed: {e}")


# ---------------------------------------------------------------------------
# Background tasks (extracted to cyrenza/vault/ingestion_task.py)
# ---------------------------------------------------------------------------

from cyrenza.vault.ingestion_task import (  # noqa: E402
    retry_pending_ingestions as _retry_pending_ingestions,
)

app = create_app()
