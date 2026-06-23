"""
FastAPI application. One service, one process.
Thin shell: lifespan, middleware, mount routers.
"""

import asyncio
import logging
import uuid
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from cyrenza.agents.registry import AgentRegistry
from cyrenza.config import get_settings, should_start_background_loops
from cyrenza.db import lifespan_db
from cyrenza.exceptions import CyrenzaError, RateLimitError
from cyrenza.routers import (
    admin,
    agents,
    api_keys,
    artifacts,
    auth,
    billing,
    chat,
    connectors,
    conversations,
    firm_knowledge,
    firm_knowledge_reads,  # user-facing read surface over the moat
    gdpr,
    health,
    org,
    schedules,
    templates,
    users,
    vault,
    webhooks,
    workflows,
    workspaces,
)
from cyrenza.routers import (
    batches as batches_router,  # Tier A2 — batch-run status
)
from cyrenza.routers import (
    citations as citations_router,  # 2026-05-20 — opaque citation-handle resolver
)
from cyrenza.routers import (
    daily_brief as daily_brief_router,  # Capability 5 — proactive daily brief
)
from cyrenza.routers import (
    eval as eval_router,  # Tranche 9 9A
)
from cyrenza.routers import (
    matter_shares as matter_shares_router,  # Phase I (B) — external shares
)
from cyrenza.routers import (
    matters as matters_router,  # Phase H Week 3 — matter dashboard endpoints
)
from cyrenza.routers import (
    mcp as mcp_router,  # Phase I (2026-05-16) — Cyrenza-as-MCP-server
)
from cyrenza.routers import (
    watchers as watchers_router,  # Tranche 9 9B
)

logger = structlog.get_logger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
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
            scrub_signed_urls,
            structlog.processors.JSONRenderer()
            if settings.log_format == "json"
            else structlog.dev.ConsoleRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.getLevelName(settings.log_level.upper())
        ),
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

        if _engine and is_postgres and settings.run_migrations_on_boot:
            # Remediation Phase 1.3: apply Alembic migrations on boot in EVERY
            # environment, not just dev. Previously this was gated to
            # `environment == "development"`, so PRODUCTION ran on whatever
            # schema happened to already exist — the root cause behind the
            # "DB doesn't connect properly / data gets wiped" class of failures
            # (a model expecting a column the prod DB never got). One schema-
            # evolution path (alembic) across dev + prod.
            #
            # Opt out with RUN_MIGRATIONS_ON_BOOT=false when a separate deploy
            # step owns migrations (`python -m scripts.migrate`) — recommended
            # for multi-instance rollouts, where running this once as a Cloud
            # Run Job avoids N instances racing CREATE TABLE at boot. (A
            # Postgres advisory lock to make in-app migration multi-instance-
            # safe is deferred to Phase 7 — it needs real-PG validation.)
            from pathlib import Path

            from alembic.config import Config as _AlembicConfig

            from alembic import command as _alembic_command

            def _run_upgrade() -> None:
                ini_path = Path(__file__).resolve().parent.parent / "alembic.ini"
                cfg = _AlembicConfig(str(ini_path))
                cfg.set_main_option("sqlalchemy.url", settings.database_url)
                _alembic_command.upgrade(cfg, "head")

            await asyncio.to_thread(_run_upgrade)
            logger.info("alembic_upgrade_head_applied", environment=settings.environment)

        # RLS policies apply in every environment that uses PostgreSQL —
        # not just dev. The startup audit fails the boot if any expected
        # policy is missing, so a misconfigured deploy never serves traffic.
        if _engine and is_postgres:
            from cyrenza.security.rls import apply_rls_policies
            from cyrenza.security.rls_audit import verify_rls_policies
            rls_count = await apply_rls_policies(_engine)
            logger.info("rls_policies_applied", count=rls_count)
            await verify_rls_policies(_engine)

        if settings.environment == "development":
            await _seed_dev_user()

        # Phase G1 — seed the procedure-library catalog. Runs in every
        # environment so prod ships with the same catalog as dev. Idempotent;
        # safe to run on every boot. Failures degrade — logged, but never
        # block startup, since the catalog endpoints fail-soft when empty.
        await _seed_catalog_workflows()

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

        # Phase 4 — startup-only tokenizer drift check. Logs the ratio
        # of the legacy char/4 heuristic to the real tokeniser on a
        # canonical audit-gate fixture. A ratio far from 1.0 means
        # the thinking-vs-visible gate was likely false-positiving
        # against itself. One line per boot, not per request.
        try:
            from cyrenza.llm.tokenizer import heuristic_vs_tokenizer_ratio
            _benchmark = (
                "I reviewed the Sea Point CMA comps: six sales between "
                "8.2M and 11.5M ZAR, median R/sqm 95200. The subject at "
                "95sqm with partial sea view and 8th-floor placement "
                "supports a listing of R10.8-11.2M, allowing 3-4% "
                "negotiation room. Adjustments: +4% for floor level, "
                "-2% for age (2012 vs 2018 median), +1% for partial sea."
            )
            _ratio = heuristic_vs_tokenizer_ratio(_benchmark)
            logger.info("tokenizer_drift_check", heuristic_over_tokenizer=round(_ratio, 3))
        # rationale: startup best-effort; degraded startup is preferable to boot failure for optional subsystems
        except Exception as _exc:  # pragma: no cover — never fatal
            logger.warning("tokenizer_drift_check_failed", error=str(_exc))

        # Init connector + adapter registries
        from cyrenza.adapters.registry import init_adapter_registry
        from cyrenza.connectors.registry import init_connector_registry
        init_connector_registry()
        init_adapter_registry()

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
                logger.warning(
                    "Weaviate not available — RAG and semantic memory disabled"
                )
        except RuntimeError:
            # Explicit fail-fast — propagate.
            raise
        # rationale: startup best-effort; degraded startup is preferable to boot failure for optional subsystems
        except Exception as e:
            if weaviate_settings.require_weaviate_at_startup:
                raise RuntimeError(
                    f"Weaviate initialization failed and require_weaviate_at_startup=true: {e}"
                ) from e
            logger.warning(f"Weaviate initialization failed: {e}")

        # Retry pending ingestions
        try:
            await _retry_pending_ingestions()
        # rationale: startup best-effort; degraded startup is preferable to boot failure for optional subsystems
        except Exception as e:
            logger.warning(f"Pending ingestion retry failed: {e}")

        # Background loops (T-AE Phase 0 P0.4):
        #   * "all"    — start scheduler + sync engine here (legacy).
        #   * "worker" — start them here (this IS the worker process).
        #   * "api"    — skip; the sibling worker Cloud Run service
        #                owns the background loops so request-path
        #                instances don't contend with Sunday 2am eval
        #                runs or the 60s scheduler tick.
        from cyrenza.observability.task_manager import spawn as _spawn_task
        if should_start_background_loops(settings.entrypoint_mode):
            from cyrenza.scheduler.runner import scheduler_loop
            scheduler_task = _spawn_task(
                "scheduler_loop", scheduler_loop(interval=60),
            )
            logger.info(
                "Scheduler started",
                entrypoint_mode=settings.entrypoint_mode,
            )

            from cyrenza.connectors.sync_engine import sync_engine_loop
            sync_engine_task = _spawn_task(
                "connector_sync_engine",
                sync_engine_loop(interval=settings.connector_sync_interval),
            )
        else:
            logger.info(
                "Background loops skipped — this is an api-only instance; "
                "scheduler + sync engine run in the sibling worker service",
                entrypoint_mode=settings.entrypoint_mode,
            )

        # Phase 4: event-loop lag sampler. Always on — observability is
        # relevant in every deployment mode.
        from cyrenza.observability.metrics import event_loop_lag_sampler
        lag_task = _spawn_task(
            "event_loop_lag_sampler", event_loop_lag_sampler(interval=1.0),
        )

        yield

        # Drain every supervised background task — cancels any that are
        # still running and waits briefly for them to exit cleanly.
        from cyrenza.observability.task_manager import shutdown_task_manager
        await shutdown_task_manager(timeout=10.0)


def create_app() -> FastAPI:
    app = FastAPI(
        title="Cyrenza",
        version="4.0.0",
        description="Enterprise AI Agent Platform",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",      # JWT / API key
            "Content-Type",       # POST bodies
            "X-Request-ID",       # Request correlation
            "X-Workspace-ID",     # Workspace scoping on cross-origin requests
            "X-Tenant-ID",        # Dev mode tenant override (see _dev_user)
            "Accept",             # Content negotiation (SSE needs text/event-stream)
            "Cache-Control",      # SSE clients send no-cache
            "Last-Event-ID",      # SSE reconnection (RFC 8895)
        ],
        expose_headers=[
            "X-Request-ID",       # Frontend reads this for error correlation
            "Content-Disposition", # Frontend reads this for download filenames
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
                    headers.append((b"strict-transport-security",
                                    b"max-age=31536000; includeSubDomains"))
                    headers.append((b"x-content-type-options", b"nosniff"))
                    headers.append((b"x-frame-options", b"DENY"))
                    headers.append((b"referrer-policy",
                                    b"strict-origin-when-cross-origin"))
                    headers.append((b"permissions-policy",
                                    b"camera=(), microphone=(), geolocation=()"))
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
                    logger.info("http_request",
                                method=request.method,
                                path=request.url.path,
                                status=status_code,
                                duration_ms=round(duration_ms, 1))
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
                provider.add_span_processor(
                    BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otel_endpoint))
                )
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
    app.include_router(citations_router.router, prefix="/v1")
    # Phase H Week 3 — matter dashboard endpoints (read-only).
    # Writes to the workplan go through the chat pipeline's
    # update_matter_workplan tool; there is deliberately no PATCH
    # endpoint here in v1.
    app.include_router(matters_router.router, prefix="/v1")
    # Phase I (B) — matter shares: authenticated mgmt + public viewer.
    app.include_router(
        matter_shares_router.authenticated_router, prefix="/v1",
    )
    app.include_router(matter_shares_router.public_router)
    app.include_router(agents.router, prefix="/v1")
    app.include_router(users.router, prefix="/v1")
    app.include_router(workspaces.router, prefix="/v1")
    app.include_router(vault.router, prefix="/v1")
    app.include_router(artifacts.router, prefix="/v1")
    app.include_router(billing.router, prefix="/v1")
    app.include_router(api_keys.router, prefix="/v1")
    app.include_router(org.router, prefix="/v1")
    app.include_router(admin.router, prefix="/v1")
    # Platform-admin namespace consumed by the Cyrenza admin app
    # (apps/admin/). Distinct from /v1/admin/* — see
    # cyrenza/routers/platform/__init__.py docstring.
    from cyrenza.routers import platform as platform_routers
    app.include_router(platform_routers.router, prefix="/v1")
    app.include_router(schedules.router, prefix="/v1")
    app.include_router(webhooks.router, prefix="/v1")
    app.include_router(gdpr.router, prefix="/v1")
    app.include_router(templates.router, prefix="/v1")
    app.include_router(workflows.router, prefix="/v1")
    app.include_router(connectors.router, prefix="/v1")
    # Tranche 8 — Firm Knowledge Moat admin surface.
    app.include_router(firm_knowledge.router, prefix="/v1")
    # Tranche 9 9A — Eval leaderboard / ad-hoc runner.
    app.include_router(eval_router.router, prefix="/v1")
    # Tranche 9 9B — Watchers CRUD + firings feed.
    app.include_router(watchers_router.router, prefix="/v1")
    app.include_router(batches_router.router, prefix="/v1")
    # Capability 5 — daily-brief user endpoints (auth required, /v1).
    app.include_router(daily_brief_router.router, prefix="/v1")
    # Firm-knowledge reads — user-facing view over the moat (auth, /v1).
    app.include_router(firm_knowledge_reads.router, prefix="/v1")
    # Phase I (2026-05-16) — Cyrenza-as-MCP-server. POST /v1/mcp/messages
    # (auth required via per-tenant API key) + GET /v1/mcp/manifest
    # (unauthenticated discovery).
    app.include_router(mcp_router.router)

    # Prometheus metrics endpoint
    if settings.metrics_enabled:
        from fastapi.responses import Response

        @app.get("/metrics", tags=["observability"])
        async def metrics_endpoint():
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

async def _seed_catalog_workflows() -> None:
    """Phase G1 — seed pre-shipped procedure-library workflows from
    ``cyrenza/agents/catalog/**/*.yaml`` into the platform tenant.

    Idempotent: safe to call on every boot. Per-YAML failures degrade
    (logged and counted in the summary); a single bad file does not
    abort the seed.
    """
    try:
        from sqlalchemy import text

        from cyrenza.db import _session_factory
        from cyrenza.workflows.catalog_loader import seed_catalog_workflows

        if not _session_factory:
            return

        is_postgres = "postgresql" in settings.database_url

        async with _session_factory() as session:
            async with session.begin():
                if is_postgres:
                    # Cross-tenant write into the platform tenant — needs
                    # admin bypass since startup runs without a request
                    # tenant context.
                    await session.execute(text("SET LOCAL app.is_admin = 'true'"))
                summary = await seed_catalog_workflows(session)
            logger.info("catalog_workflows_seeded", **summary)
    # rationale: catalog seed best-effort; degraded startup preferred over boot failure
    except Exception as e:
        logger.warning(f"Catalog workflow seeding failed: {e}")


async def _seed_dev_user() -> None:
    """Create dev tenant + user + workspace if they don't exist. Dev mode only."""
    try:
        import bcrypt
        from sqlalchemy import text

        from cyrenza.db import _session_factory
        from cyrenza.models import TenantRow, UserRow, WorkspaceRow

        if not _session_factory:
            return

        is_postgres = "postgresql" in settings.database_url

        async with _session_factory() as session:
            async with session.begin():
                if is_postgres:
                    # Startup runs without a request tenant context; RLS is
                    # active in every environment now, so the seed inserts
                    # need admin bypass to pass the WITH CHECK predicate.
                    await session.execute(text("SET LOCAL app.is_admin = 'true'"))

                existing = await session.get(TenantRow, "dev-tenant")
                if existing:
                    return

                tenant = TenantRow(
                    id="dev-tenant",
                    name="Cyrenza Dev",
                    slug="cyrenza-dev",
                    plan="enterprise",
                    enabled_industries=[
                        "business", "commercial_real_estate", "consulting", "finance",
                        "insurance", "legal", "marketing", "residential_real_estate",
                    ],
                )
                session.add(tenant)

                password_hash = bcrypt.hashpw(b"CyrenzaDev2026!", bcrypt.gensalt()).decode()
                user = UserRow(
                    id="dev-user",
                    tenant_id="dev-tenant",
                    email="dev@cyrenza.com",
                    username="dev",
                    password_hash=password_hash,
                    role="owner",
                    status="active",
                    email_verified=True,
                    profile={"first_name": "Dev", "last_name": "User"},
                )
                session.add(user)

                workspace = WorkspaceRow(
                    id="dev-workspace",
                    tenant_id="dev-tenant",
                    name="Dev Workspace",
                    slug="dev-workspace",
                    owner_id="dev-user",
                    is_personal=True,
                )
                session.add(workspace)

            logger.info("Dev user seeded", email="dev@cyrenza.com", password="CyrenzaDev2026!")

    # rationale: startup best-effort; degraded startup is preferable to boot failure for optional subsystems
    except Exception as e:
        logger.warning(f"Dev user seeding failed: {e}")


# ---------------------------------------------------------------------------
# Background tasks (extracted to cyrenza/vault/ingestion_task.py)
# ---------------------------------------------------------------------------

from cyrenza.vault.ingestion_task import (
    retry_pending_ingestions as _retry_pending_ingestions,
)

app = create_app()
