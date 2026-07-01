"""
Application settings. One place, loaded from .env.

Note: We read the .env file manually and inject non-empty values as defaults.
This prevents empty shell env vars (e.g. ANTHROPIC_API_KEY="" set by Claude Code)
from overriding real values in .env — since pydantic-settings gives env vars
higher priority than env_file.
"""

import os
from functools import lru_cache
from typing import Any, Literal

from dotenv import dotenv_values
from pydantic_settings import BaseSettings


def _patch_empty_env_vars() -> None:
    """If a shell env var is set but empty, and .env has a non-empty value, inject it."""
    dotenv = dotenv_values(".env")
    for key, value in dotenv.items():
        if value and os.environ.get(key, None) == "":
            os.environ[key] = value


_patch_empty_env_vars()


# ---------------------------------------------------------------------------
# Pure helpers — importable without instantiating the full Settings object.
# Used by the app lifespan gate and by tests that verify the deployment-mode
# branching.
# ---------------------------------------------------------------------------


def should_start_background_loops(entrypoint_mode: str) -> bool:
    """Return True if the scheduler, connector sync engine, and watcher
    tick should start in this process.

    Decided per ``entrypoint_mode`` (T-AE Phase 0 P0.4):

      * ``"all"``    → True (legacy single-process mode)
      * ``"worker"`` → True (this IS the worker service)
      * ``"api"``    → False (the sibling worker service owns the loops)
      * anything else → False (safer default; unknown modes don't
        accidentally duplicate background work)

    See :class:`Settings.entrypoint_mode` docstring for the full contract.
    """
    return entrypoint_mode in ("worker", "all")


class Settings(BaseSettings):
    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}

    # --- App ---
    app_name: str = "cyrenza"
    environment: str = "development"
    debug: bool = False
    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "info"

    # --- Deployment mode (T-AE Phase 0 P0.4) ---
    # Two-service deployment pattern:
    #
    #   "api"    — request-path only. HTTP handlers mounted. Scheduler,
    #              connector sync engine, watcher tick, eval runner,
    #              ingest drain DO NOT run. Intended for the Cloud Run
    #              service that fronts customer traffic.
    #   "worker" — background-path only. HTTP handlers are NOT mounted
    #              (the FastAPI process exits immediately after
    #              initialising the background loops). Intended for the
    #              sibling Cloud Run service or any batch-style host.
    #   "all"    — single-process mode. Everything runs in one FastAPI
    #              process. Legacy default for dev + any single-instance
    #              deployment where contention is not a concern.
    #
    # Production should run two services: one ``api`` and one ``worker``
    # from the same image. Dev defaults to ``all`` so the existing
    # ``uvicorn cyrenza.app:app`` workflow keeps working unchanged.
    entrypoint_mode: Literal["api", "worker", "all"] = "all"

    # T-AE Phase 0 P0.6 — delegate_agent A/B eval harness. When True,
    # the weekly eval suite runs every prompt in both delegation modes
    # (on/off) and persists a use_delegation column on each
    # AgentEvalRunRow. The reports module computes per-vertical median
    # deltas; verticals under the 5% threshold for two consecutive
    # windows get delegation disabled via a follow-up feature flag.
    #
    # Default False so the weekly eval cost doesn't double on an
    # upgrade that lands this flag before the team is ready to
    # absorb the extra spend. Flip to True in staging first; flip
    # per-tenant via admin once a vertical is ready.
    delegation_ab_eval_enabled: bool = False

    # --- Database ---
    database_url: str = "postgresql+asyncpg://cyrenza:cyrenza@localhost:5432/cyrenza"
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_timeout: int = 30
    # remediation Phase 1.3: apply `alembic upgrade head` on boot in every
    # environment (prod included). Set False when a separate deploy step /
    # Cloud Run Job owns migrations (`python -m scripts.migrate`) — preferred
    # for multi-instance rollouts.
    run_migrations_on_boot: bool = True

    # --- Redis ---
    redis_url: str = "redis://localhost:6379/0"

    # --- Auth ---
    # The dev default matches Cyrenza-Platform-Vite/apps/workspace/src/lib/auth/devToken.ts
    # so locally-signed dev JWTs validate against this backend without any env wiring.
    # The lifespan guard in app.py rejects this exact value (and the legacy
    # placeholder) when environment == "production".
    jwt_secret: str = "cyrenza-dev-secret-key-change-in-production-2026"
    jwt_algorithm: str = "HS256"
    jwt_expiry_seconds: int = 3600
    # 2026-05-20 — opaque citation_handle signing secret. Citation
    # handles are tenant-scoped HMAC payloads the FE passes back to
    # the resolution endpoint; never serve raw file_ids over the
    # wire. Empty falls back to ``jwt_secret`` so dev / new deploys
    # work without an extra env var.
    citation_handle_secret: str = ""
    auth0_domain: str = ""
    auth0_audience: str = ""

    # --- Platform-operator + dev-auth security (remediation Phase 0.1) ---
    # Platform-operator identity is SEPARATE from tenant role. Only the emails
    # listed here may access /v1/platform/* (cross-tenant) endpoints. Empty =
    # fail-closed (nobody is an operator). A self-service tenant admin can NEVER
    # pass the gate — that conflation was a cross-tenant account-takeover hole.
    platform_operator_emails: str = ""  # comma-separated operator emails
    # Cross-tenant impersonation is OFF unless explicitly enabled AND the caller
    # is a platform operator. Default off — the endpoint 404s.
    enable_impersonation: bool = False
    # The credential-less dev-admin bypass activates ONLY when BOTH
    # environment == "development" AND this flag is true. Default false =
    # fail-closed: a misconfigured non-prod deploy cannot grant admin.
    allow_dev_auth: bool = False

    # --- LLM ---
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-6"
    anthropic_max_tokens: int = 32768
    # Claude transport (2026-06-10, AWS Activate path): "api" hits
    # api.anthropic.com with anthropic_api_key; "bedrock" hits Amazon Bedrock
    # via the standard AWS credential chain (AWS_ACCESS_KEY_ID / profile).
    # With "bedrock", set bedrock_model_id to the Bedrock model or
    # inference-profile id (confirm via `aws bedrock list-foundation-models`,
    # e.g. "us.anthropic.claude-sonnet-4-6-...-v1:0"); it overrides every
    # Anthropic model id at call time (the chat_model_gemini collapse pattern).
    # FLIP-DAY CHECKLIST (see docs/gtm/aws_activate_application.md): set
    # ANTHROPIC_TRANSPORT=bedrock + BEDROCK_MODEL_ID + AWS creds, remove the
    # claude->gpt lines from _DEAD_PROVIDER_REDIRECT in llm/registry.py, and
    # set ARTIFACT_SYNTHESIS_MODEL to a claude id.
    anthropic_transport: str = "api"
    aws_region: str = "us-east-1"
    bedrock_model_id: str = ""
    # Per-tier Bedrock inference-profile ids (2026-06-26) so tiers stay REAL on
    # Bedrock instead of collapsing to one model: background/standard -> Haiku,
    # advanced -> bedrock_model_id (Sonnet), expert/frontier -> Opus. Defaults
    # are the account-verified us-* inference profiles; override per deployment.
    # Only read when anthropic_transport=="bedrock"; AnthropicProvider.stream
    # picks the matching wire id from the call's resolved model family.
    bedrock_model_id_background: str = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
    bedrock_model_id_expert: str = "us.anthropic.claude-opus-4-6-v1"
    openai_api_key: str = ""
    google_api_key: str = ""

    # Local / OpenAI-compatible inference (Ollama, Groq, OpenRouter, ...).
    # When openai_base_url is set, the OpenAI provider targets it instead of
    # api.openai.com — letting Cyrenza run with no paid provider. local_model,
    # when set, is the model id EVERY tier resolves to at call time (the Ollama
    # model you pulled, e.g. "qwen2.5"), routed through the OpenAI provider so
    # the base_url applies. Leave both empty for normal cloud-provider routing.
    #   export OPENAI_BASE_URL=http://localhost:11434/v1
    #   export LOCAL_MODEL=qwen2.5
    openai_base_url: str = ""
    local_model: str = ""
    # 2026-06-11 — spread across deployments on the same OpenAI-compatible
    # endpoint (Azure AI Foundry serves several partner models per project;
    # S0 rate limits apply PER DEPLOYMENT, so one-deployment routing
    # self-throttles).
    #   LOCAL_MODEL_FALLBACKS: comma-separated deployment names the
    #     fallback chain walks when the primary fails/throttles
    #     (e.g. "grok-4.3,Kimi-K2.6").
    #   LOCAL_MODEL_BACKGROUND: deployment for background-class calls
    #     (intent classifier, titles, optional sections, digests) so
    #     classifier chatter doesn't compete with the heavy lane's TPM.
    local_model_fallbacks: str = ""
    local_model_background: str = ""
    # Chat provider override (remediation Phase 1.1). "gemini" routes ALL chat
    # through Gemini's OpenAI-compatible endpoint keyed by GOOGLE_API_KEY — the
    # free-tier path. One key var (GOOGLE_API_KEY) then serves chat AND
    # embeddings (with EMBEDDING_PROVIDER=gemini). Empty = normal routing.
    chat_provider: str = ""
    # gemini-2.5-flash-lite has live free-tier quota (verified 2026-06); the
    # 2.0-flash / 2.5-flash free tiers return limit:0 / 429 on new AI Studio
    # keys. Override with CHAT_MODEL_GEMINI for a paid/higher-quality model.
    chat_model_gemini: str = "gemini-2.5-flash-lite"

    # --- Embeddings ---
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    # Embedding provider (remediation Phase 1.1) — kills the OpenAI-only SPOF.
    # "openai" | "gemini" | "ollama". All three speak the OpenAI /embeddings
    # API, so one code path serves them via base_url + key + model:
    #   gemini -> free-tier Google AI Studio key (text-embedding-004, 768d)
    #   ollama -> local + free (nomic-embed-text, 768d), via
    #             embedding_base_url (default http://localhost:11434/v1)
    # NOTE: all vectors in a Weaviate collection must share one dimension;
    # switching providers on a NON-EMPTY corpus requires a re-index.
    embedding_provider: str = "openai"
    # 2026-06-13 — dedicated embeddings endpoint. The ollama branch used
    # to fall back to ``openai_base_url``, which was fine when ollama was
    # that var's only consumer; now OPENAI_BASE_URL carries the Azure
    # Foundry CHAT endpoint, so reusing it would silently send embedding
    # calls to the chat provider. Empty -> the provider's own default.
    embedding_base_url: str = ""
    # gemini-embedding-001 is the live GA embedding model; text-embedding-004
    # 404s on new AI Studio keys (v1main). Native dim is 3072 but it honors a
    # requested dimensions=768 (Matryoshka) via the OpenAI-compat endpoint, so we
    # keep the 768-dim contract (no Weaviate re-index). See _resolve_provider.
    embedding_model_gemini: str = "gemini-embedding-001"
    embedding_model_local: str = "nomic-embed-text"
    # 2026-07-02 — "bedrock" provider (infrastructure-charter alignment: ALL
    # inference on Bedrock; kills the local-daemon dependency that died when
    # Ollama was uninstalled). Titan v2 via bedrock-runtime.invoke_model on the
    # standard AWS credential chain. Dims 1024|512|256 — 768 is NOT supported,
    # so flipping from a 768-dim provider requires the corpus re-index above.
    embedding_model_bedrock: str = "amazon.titan-embed-text-v2:0"
    embedding_dimensions_bedrock: int = 1024
    # remediation Phase 2: skip the startup precompute of agent-routing
    # embeddings (one call per agent — hundreds). When False, routing uses the
    # deterministic keyword fallback until embeddings are computed. Set False
    # for fast/cheap boots and the Slice-1 e2e (credit memo is pure synthesis,
    # no RAG) so a free-tier embeddings quota isn't spent just to start.
    precompute_agent_embeddings: bool = True

    # --- Vector Store (Weaviate) ---
    weaviate_url: str = "http://localhost:8080"
    weaviate_api_key: str = ""
    weaviate_grpc_port: int = 50051
    # Phase 4 — fail-fast when Weaviate is unreachable at startup. Default
    # False keeps dev working without a vector store; production sets this
    # via env so Cloud Run never comes up in a silently-degraded state.
    require_weaviate_at_startup: bool = False
    # Circuit breaker for runtime Weaviate failures. When N consecutive
    # writes fail, the breaker opens for `reset_seconds` before allowing
    # another probe. While open, writes raise VectorStoreUnavailable and
    # ingestion tasks keep their file in `pending` status.
    weaviate_breaker_threshold: int = 5
    weaviate_breaker_reset_seconds: float = 30.0

    # --- Object Storage ---
    storage_backend: str = "gcs"  # gcs | s3 | local
    gcs_bucket: str = ""
    gcs_credentials_path: str = ""
    s3_bucket: str = ""
    s3_region: str = "us-east-1"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    local_storage_path: str = "./data/vault"

    # --- Web Search ---
    parallel_api_key: str = ""  # Primary: Parallel AI
    serper_api_key: str = ""    # Fallback: Serper

    # --- Billing ---
    stripe_api_key: str = ""
    stripe_meter_event_name: str = "cyrenza_tokens"

    # --- Phase A5 — per-tenant daily LLM-spend circuit breaker ---
    # Default ceiling (USD) for LLM cost in a rolling 24-hour window.
    # Per-tenant overrides live on ``tenant_quotas.daily_spend_usd_limit``.
    # At 80% a structlog warning fires + a Prometheus warning counter
    # ticks; at 100% the pre-flight check raises HTTP 402 so a runaway
    # agent loop cannot silently burn through cost.
    tenant_daily_spend_usd_default: float = 50.0
    tenant_daily_spend_warn_ratio: float = 0.80

    # --- R7 — per-request cost preflight ---
    # Daily-spend gate at the request boundary uses *rolling 24h
    # totals*, which means a single batch or deep delegation chain
    # can still run past the cap *within one request* — the spend
    # only shows up after the usage events land. Preflight estimates
    # projected cost and gates admission before the expensive op
    # starts. Default-on per CLAUDE.md principle #6; the flag is
    # kept as an emergency kill-switch, not a feature gate.
    preflight_enabled: bool = True
    # Default projection for a single delegation call. The mini
    # agentic loop inside delegate_to_agent caps at a few rounds, so
    # the typical envelope is ~4K in + ~8K out. Operators can tune
    # these without a deploy if the default turns out to be too
    # generous or too mean in production.
    preflight_delegation_estimated_input_tokens: int = 4000
    preflight_delegation_estimated_output_tokens: int = 8000

    # --- R2 — reviewer tier override + shadow-diff ---
    # Pre-R2 the reviewer ran at ``expert`` (Opus) for every artifact.
    # R2 routes low-stakes artifact types (memos, summaries, default
    # analyses) to ``advanced`` (Sonnet) and pins high-stakes types
    # (cma, contract, investment_memo, ...) to ``expert``. Default-on
    # per CLAUDE.md principle #6; the flag is kept as a kill-switch
    # in case Sonnet reviewer proves too lossy.
    reviewer_tier_override_enabled: bool = True
    # Optional JSON override of the per-type tier map, so ops can
    # retune without a deploy when a type regresses. Empty string =
    # use the compiled-in default in reviewer_tier_map.py. Keys are
    # artifact_type strings; values are tier names ("advanced" /
    # "expert").
    reviewer_tier_map: str = ""
    # Fraction of reviewer calls to ALSO run at the old ``expert``
    # tier for shadow-diff comparison (1% = 0.01). Bellwether tests
    # run this at 1.0 so every CI run diffs both tiers on the Sea
    # Point CMA. At the default 0.01, the cost overhead is ~1% of
    # reviewer spend — which is still a ~40% reviewer-line drop
    # versus pre-R2.
    reviewer_shadow_sample_rate: float = 0.01

    # --- R3 — synthesis tier override + shadow-diff ---
    # Mirrors the R2 reviewer config. Pre-R3 synthesis ran at
    # ``expert`` (Opus) for every artifact type; R3 routes low-stakes
    # types to ``advanced`` (Sonnet) with the existing quality-gate
    # retry as the safety net — if Sonnet falls short, the retry
    # escalates to Opus for free. Default-on per CLAUDE.md #6; the
    # flag is the kill-switch.
    synthesis_tier_override_enabled: bool = True
    # Optional JSON override of the per-type tier map, so ops can
    # retune without a deploy when a type regresses. Empty string =
    # use the compiled-in default in synthesis_tier_map.py.
    synthesis_tier_map: str = ""
    # Fraction of synthesis calls to ALSO run at the old ``expert``
    # tier for shadow-diff comparison. 0.01 in prod, 1.0 in
    # bellwether. The shadow sample compares structural diffs
    # (section count, heading set, prov marker density) and quality
    # score so ops see whether Sonnet is producing materially
    # different work than Opus would.
    synthesis_shadow_sample_rate: float = 0.01

    # --- Gate 9 — chat-path reviewer (2026-05-11) ---
    # Inline haiku-tier judge that inspects every finalized chat turn
    # for discipline violations the artifact reviewer can't see
    # (chat path was previously unwatched). Issue classes:
    # tool_result_omission, categorical_denial_without_verification,
    # unverified_factual_claim, prose_tool_announcement. Fail-open
    # — judge error never blocks the response. Default-on per
    # CLAUDE.md #6; the flag is the kill-switch if cost spikes.
    chat_reviewer_enabled: bool = True
    # Fraction of eligible turns to review (post-loop, after the
    # response has streamed). Default 1.0 (every turn) during
    # stabilization; ops can downsample after observing the cost
    # envelope. The reviewer adds one Haiku call per turn (~50-200ms,
    # ~$0.0001) so 100K turns/month is ~$10.
    chat_reviewer_sample_rate: float = 1.0
    # Model to use for the chat-reviewer judge. 2026-06-06 — repointed
    # from claude-haiku-4-5 (no Anthropic credits) to gpt-5.4-mini, the
    # live cheap-tier equivalent. Restore Haiku when credits return.
    chat_reviewer_model: str = "gpt-5.4-mini"
    # Max seconds the stream waits between message_delta and
    # message_stop for the reviewer verdict so the FE can render the
    # badge in-flight (rather than on next conversation reload). If
    # the haiku call hasn't returned by then, message_stop ships
    # without the badge and the verdict still lands in the persisted
    # metadata via the background task. Set 0 to disable in-flight
    # delivery entirely (badge will only appear on reload).
    chat_reviewer_inflight_wait_seconds: float = 1.5

    # --- Streaming ---
    # 8s balances perceived liveness vs overhead. At 15s, long tool calls look
    # like a hung connection; at <5s the ping events clutter the stream.
    sse_heartbeat_interval: float = 8.0
    streaming_timeout_seconds: int = 1800
    streaming_inactivity_timeout: int = 180

    # Phase A1 — SSE stream accumulation + reconnect.
    # Every event yielded by the pipeline is persisted to a Redis
    # Stream so a client that reconnects with ``Last-Event-ID`` can
    # resume from where it left off. Two knobs:
    #   * ``sse_stream_ttl_seconds`` — how long to keep the per-stream
    #     Redis keys alive after completion. 1h covers a typical
    #     network blip + commute-length outage; Redis memory stays
    #     bounded because only actively-resumable streams hold keys.
    #   * ``sse_stream_max_events`` — XADD approximate maxlen. A long
    #     turn with heavy thinking deltas can emit 500-2000 events;
    #     5000 gives 2-3x headroom. Approximate trimming keeps the
    #     write path fast.
    sse_stream_ttl_seconds: int = 3600
    sse_stream_max_events: int = 5000
    # Resume endpoint block-timeout when attaching to an in-flight
    # stream. Each XREAD BLOCK loop waits up to this many ms for new
    # events; a completed or interrupted stream is detected by
    # polling the meta hash between blocks.
    sse_resume_block_ms: int = 5000
    # Hard ceiling on total time a single resume request can spend
    # waiting. Protects against zombie client connections hanging on
    # streams whose producer is silently stuck.
    sse_resume_max_wait_seconds: int = 180
    # Per-tenant concurrent-stream limit. One request runs on an LLM
    # provider + a DB connection + the accumulator Redis stream; a
    # runaway tenant can trivially exhaust connection pools. INCR/DECR
    # a Redis counter around each streaming request; reject new starts
    # with HTTP 429 when the count exceeds this ceiling. The expiry is
    # sized to streaming_timeout_seconds + a 30s grace so a crashed
    # producer's counter self-heals rather than pinning a tenant at
    # the limit forever.
    max_concurrent_streams_per_tenant: int = 10

    # --- Batch processor admission / runtime caps (Tier A1) ---
    # Per-tenant ceiling on simultaneously-running batch_process jobs.
    # Enforced via a Redis counter at ``batch:tenant:{tenant_id}`` with
    # the same INCR/DECR pattern as max_concurrent_streams_per_tenant.
    # A tenant that tries to kick off a 4th concurrent batch gets a
    # typed admission rejection (``reason=concurrency``) rather than
    # racing for connection-pool slots.
    max_concurrent_batches_per_tenant: int = 3
    # Overall timeout for a single batch_process run. Protects against
    # a provider that streams tokens slow-but-not-timing-out; the
    # per-document 120s timeout can't catch this on its own. 20 min
    # covers a realistic 100-doc batch with retries; hits the return
    # path with ``truncated_by_timeout=True`` and whatever's already
    # been extracted.
    batch_total_timeout_seconds: int = 1200
    # Rough tokens-per-document estimate used by the admission
    # pre-flight to project LLM spend before any work starts. Skewed
    # high (input context + output analysis) so we fail-fast on the
    # budget side rather than mid-batch.
    batch_estimated_tokens_per_doc: int = 8000

    # --- Provider capacity limiters (Tier A1) ---
    # Shared semaphore sizes per (provider, tier). Scoped process-wide
    # so the 25-slot budget is split across all in-flight batches +
    # tools, not per-batch (which is how the raw asyncio.Semaphore(25)
    # used to starve siblings). Anthropic's Sonnet tier has ~500rpm in
    # production; 25 concurrent × ~6s p50 latency ≈ 250 rpm headroom.
    llm_capacity_anthropic_advanced: int = 25
    llm_capacity_anthropic_standard: int = 40
    llm_capacity_anthropic_expert: int = 10
    llm_capacity_openai_default: int = 30
    llm_capacity_google_default: int = 20

    # --- Corpus-scale analysis (Tier B1) ---
    # Ceiling on ``vault_analyze_corpus`` file_ids. 10K v1; the
    # hierarchical.py map-reduce layer scales past this without code
    # change but the storage + embedding IO budget gets steep past
    # 10K. Raise per-tenant via TenantQuotaRow when needed.
    corpus_max_file_ids: int = 10_000
    # Target cluster size for the embedding-based grouping step. k is
    # computed as ``ceil(N / target_cluster_size)`` so at 10K docs we
    # get ~50 clusters, each ≤ 100 after the +/-1.5× fuzz the
    # mini-batch k-means allows. Each cluster becomes one batch_process
    # invocation (≤ 100 docs — matches existing batch_process ceiling).
    corpus_target_cluster_size: int = 200
    # Concurrency ceiling for preview reads when building the
    # embedding matrix. Vault reads are IO-bound; 25 concurrent is
    # the same budget as the provider limiter so we don't starve
    # downstream LLM slots.
    corpus_preview_read_concurrency: int = 25
    # Concurrency ceiling for per-cluster batch_process dispatches.
    # Kept low (3) because each cluster does up to 100 LLM calls of
    # its own; 3 concurrent clusters × 100 docs ≈ 300 concurrent
    # extractions — at the upper bound of the Anthropic limiter's
    # practical throughput.
    corpus_cluster_concurrency: int = 3
    # Tier E2 — pyramid synthesis fires when the cluster count crosses
    # this threshold. Below it, the flat per-cluster narratives + stats
    # aggregate is already readable. Above it (typically 500+ clusters
    # from a 100K-doc corpus), a second-pass reduce collapses the
    # cluster summaries into meta-clusters so the reviewer isn't staring
    # at 500 flat rows.
    corpus_pyramid_threshold: int = 50

    # --- Agent-to-agent delegation (Tranche 7) ---
    # Global ceiling for the delegate_to_agent call chain. Per-tenant
    # override lives in tenant_quotas.delegation_max_depth_override —
    # effective depth = override or this default. Keep in single digits;
    # chains > 3 are always a design smell.
    delegation_max_depth: int = 2
    # Max delegation "rounds" — how many LLM turns the delegated agent
    # is allowed inside one delegate call. Separate from depth, which
    # counts chain length across delegate calls.
    delegation_max_rounds: int = 3

    # --- Agent-network-effects (consultation protocol) ---
    # Default soft wall-clock budget for one consultation. Callers may
    # override per-call via the ``deadline_seconds`` parameter; this is
    # the ceiling applied when none is provided. The budget is enforced
    # with asyncio.wait_for — overruns return status='timeout' with a
    # partial answer captured so the caller still has something to work
    # with.
    consultation_default_deadline_s: int = 45
    # Max number of prior-consultation summaries prepended to the
    # receiver's user message via the ``## PRIOR CONSULTATIONS`` block.
    # Higher values give more network-effect context but cost tokens.
    consultation_history_max_items: int = 5

    # --- Phase H Week 5 — matter async-work loop ---
    # How many items the async-worker tick claims and processes per
    # 60-second cycle. Higher = more throughput but more concurrent
    # LLM calls; lower = safer cost ceiling. Default of 8 lines up with
    # Anthropic's typical org-level concurrency cap on the standard
    # tier; raise after observing real load.
    matter_async_concurrency: int = 8

    # --- Artifact Synthesis (Phase 1) ---
    # When enabled, create_artifact routes through a dedicated LLM pass that
    # turns structured findings into a deep professional document — instead
    # of reformatting the agent's chat response. Set to False to force the
    # legacy "reformat narrative" path (useful for emergency rollback without
    # a code deploy).
    artifact_synthesis_enabled: bool = True
    # Model used for the synthesis pass. 2026-06-06 — repointed from
    # claude-opus-4-6 to gpt-5.4: Anthropic has no credits, so the Opus
    # default made EVERY create_artifact synthesis fail its primary call
    # (then the quality gate killed the deliverable). gpt-5.4 is the only
    # live flagship. Restore Opus when credits return. Override with any
    # model_id in llm.registry.MODELS.
    artifact_synthesis_model: str = "gpt-5.4"
    # Max output tokens for the synthesis call. Capped by the model's own
    # max_output_tokens at dispatch time. 2026-06-26: raised 16000 -> 32000 —
    # 16k was sized for a 4k-capped GPT and was truncating big multi-section
    # artifacts (credit_analysis / investment_memo) on Bedrock Claude (Sonnet
    # 64k / Opus 128k), forcing the slow salvage + section-completion recovery
    # (the 11-min credit-memo synthesis). 32k clears any real artifact in one
    # pass; the model's own cap still bounds it at dispatch.
    artifact_synthesis_max_tokens: int = 32000
    # How many quality-gate retries to allow before giving up (0 = no retries,
    # fail fast; 1 = one retry with escalation prompt, the default).
    artifact_synthesis_max_retries: int = 1

    # --- Rate Limiting ---
    rate_limit_rpm: int = 60
    user_rate_limit_rpm: int = 20  # Per-user limit (tenant limit is 60)

    # Remediation Phase 5 (B1) — web_search per-tenant rate limits.
    # Separate bucket from the generic chat rate_limit_rpm so a noisy
    # research workflow can't starve a tenant's chat budget.
    # RPM is the short-window fairness cap; daily cap is the cost
    # control. Admin overrides flow through TenantQuotaRow.
    web_search_rpm_per_tenant: int = 60
    web_search_daily_cap_per_tenant: int = 500

    # T11.P2 — outbound HTTP proxy for web_fetch_url (SSRF control
    # per design decision D2). Set to the sidecar egress proxy in
    # prod (e.g. http://egress-proxy.internal:3128). When empty,
    # web_fetch_url still works but SSRF guards fall back to the
    # in-app scheme allowlist + max-redirects only. Keep it set in
    # production; leave empty for local dev.
    outbound_http_proxy: str | None = None

    # --- Tranche 4 PR-C: separate upload-bucket request-count limits ---
    # Uploads are cheaper per-request than chat/auth, so they get their
    # own (much higher) bucket. The legacy ``user_rate_limit_rpm``
    # still applies to /v1/chat, /v1/auth, /v1/api-keys, /v1/webhooks.
    upload_rate_limit_rpm: int = 120         # per user
    upload_tenant_rate_limit_rpm: int = 360  # per tenant
    # Bulk-upload max files per request. Was hardcoded to 20.
    vault_bulk_upload_max: int = 100
    # Per-user concurrent-upload semaphore depth. Prevents one user
    # saturating the worker on disk/network egress.
    vault_concurrent_uploads_per_user: int = 8

    # --- Tranche 5: byte-budget rate limiter ---
    # Token-bucket style sliding window. Orthogonal to request-count.
    upload_bytes_per_min_user: int = 1 * 1024 * 1024 * 1024     # 1 GB/min
    upload_bytes_per_min_tenant: int = 5 * 1024 * 1024 * 1024   # 5 GB/min
    upload_byte_budget_window_seconds: int = 60
    # Operators can disable enforcement (observe-only) for the first
    # rollout week. When False, check_and_reserve still writes the
    # ledger so consumption is dashboarded — just doesn't reject.
    upload_byte_budget_enforced: bool = True

    # --- Token Budgets ---
    max_tokens_per_request: int = 300_000
    model_context_window: int = 200_000
    # Fraction of the model window the context compiler may fill with
    # retrieved context (north-star pillar 6). The rest is left for the
    # system prompt, the new message, and the response reserve. 0.5 is
    # the historical default; with prompt caching (pillar 5) re-sending
    # a large cached context is cheap, so this is the knob to raise once
    # the context eval (pillar 8) shows headroom helps grounding.
    context_budget_fraction: float = 0.5

    # --- Thinking/Reasoning ---
    # Budget stays generous — we WANT agents to reason deeply.
    # The rule isn't "think less"; it's "visible > thinking, always."
    # See GLOBAL_PREAMBLE in pipeline/prompt.py for the contract and
    # cyrenza/pipeline/stream.py for the runtime audit that records
    # every response where visible_tokens < thinking_tokens.
    default_thinking_budget: int = 10_000  # Default budget_tokens when thinking enabled
    max_thinking_budget: int = 50_000      # Hard cap per request

    # --- File Limits ---
    max_file_size_mb: int = 100

    # --- Signed URLs (Phase 7 H2) ---
    # Short TTL by default — limits the window in which a copied URL can
    # be used outside the authenticated session. Operators can bump for
    # large-file downloads that genuinely need longer-lived URLs.
    signed_url_ttl_seconds: int = 300

    # --- Vault remediation feature flags (Phase 7 Tranche 2) ---
    # H1: stream downloads via chunked iterator instead of buffering
    # the entire file into the worker. Flipping off reverts to the
    # legacy buffered path (useful if streaming exposes a backend bug).
    vault_streaming_downloads_enabled: bool = True
    # H1: chunk size for streamed downloads. 1 MB balances memory and
    # syscall overhead.
    vault_stream_chunk_bytes: int = 1 << 20
    # H4: deterministic UUIDs for Weaviate chunks so re-ingestion is
    # an idempotent upsert. Legacy chunks (non-deterministic UUIDs)
    # coexist until a reindex rewrites them.
    vault_deterministic_chunk_uuids_enabled: bool = True
    # H9: embedding-budget enforcement. Ships in observe-only mode
    # (False) for the first rollout week so we can dashboard the
    # consumption before rejecting requests.
    vault_embedding_budget_enforced: bool = False
    # H9: default daily cap in tokens per tenant. 5M ≈ $0.50/day on
    # text-embedding-3-small. Overridable per-tenant via
    # tenant_embedding_budgets row.
    embedding_budget_daily_cap_tokens: int = 5_000_000

    # --- Document Extraction ---
    ocr_enabled: bool = True               # Enable Tesseract OCR for scanned documents
    # 2026-07-02 (capability-diagnosis fix): default ON. With this off, a
    # scanned rent roll on a box without Tesseract silently ingested as
    # empty/garbage — the worst failure mode for a verification product. The
    # vision path (Haiku-tier, token-capped by ocr_vision_max_tokens) is the
    # honest fallback; per-tenant opt-out remains possible via the flag.
    ocr_vision_llm_fallback: bool = True    # Use vision LLM when Tesseract unavailable
    # Phase 4 — hard cap on vision-LLM OCR to prevent bill shock on huge
    # scanned PDFs. Accumulated using a rough `len(text) // 4` token
    # estimate. On breach we stop processing remaining pages and return
    # whatever we have (better than nothing + a failed indexing status).
    ocr_vision_max_tokens: int = 50_000

    # --- Embedding Cache ---
    embedding_cache_maxsize: int = 10_000

    # --- Email delivery (Capability 5 follow-up) ---
    # One of ``"stub" | "smtp"``. Default stub logs "would have sent"
    # events without any network activity; SMTP ships real messages via
    # stdlib ``smtplib`` through any SMTP-speaking provider (SES SMTP,
    # Postmark, Mailgun, internal relay). Missing SMTP settings while
    # ``email_provider="smtp"`` falls back to the stub automatically with
    # a structured warning log so deploys don't silently queue nothing.
    email_provider: str = "stub"
    email_smtp_host: str = ""
    email_smtp_port: int = 587
    email_smtp_user: str = ""
    email_smtp_password: str = ""
    email_smtp_starttls: bool = True
    email_from_address: str = ""

    # --- Learning Pipeline — Tranche 8 Loop B ---
    # Minimum number of edits in one (workflow_id, edit_type) cluster
    # before the refinement pipeline bothers proposing a candidate
    # prompt override. Smaller numbers produce noisier candidates.
    learning_edit_cluster_min: int = 5

    # M3.3 — lessons are the "mature" tier of the same edit-cluster
    # signal. A pattern must be more strongly supported to graduate from
    # a per-agent prompt-override candidate into a firm-wide, recallable
    # ``lesson`` memory. Defaults higher than the override threshold so a
    # lesson reflects a settled house preference, not a one-off.
    learning_lesson_cluster_min: int = 8

    # 2026-06-12 — close the learning loop unattended. Candidates whose
    # confidence clears this floor auto-promote to ``live`` at the end
    # of the nightly refinement run (approved_by='auto:refinement').
    # 0.8 on the logistic confidence map ≈ 17+ supporting edits — the
    # firm has corrected the same pattern seventeen times; weak signals
    # still queue for human approval at
    # /v1/admin/firm-knowledge/overrides. Admin archive remains the
    # rollback for a bad auto-promotion.
    learning_auto_promote: bool = True
    learning_auto_promote_min_confidence: float = 0.8

    # --- Memory (Phase 5) ---
    # Multiplier applied to composite score when a memory matches the
    # current agent. Cross-agent memories remain visible; only ranking is
    # nudged. Set to 1.0 to disable entirely.
    agent_scope_boost: float = 1.3
    # Nightly consolidation job — merges 10+ memories about one entity
    # into a single high-importance profile record.
    memory_consolidation_enabled: bool = True
    # Weekly user-profile synthesis job.
    user_profile_sync_enabled: bool = True
    # Interval between profile sync runs (in seconds). 7 days by default.
    user_profile_sync_interval_seconds: int = 7 * 86_400

    # --- Reranking ---
    cohere_api_key: str = ""
    rerank_enabled: bool = True
    rerank_model: str = "rerank-v3.5"

    # --- RAG Tuning ---
    rag_hybrid_alpha: float = 0.7           # Semantic vs BM25 weight (1.0 = pure semantic)
    rag_over_fetch_multiplier: int = 3      # Fetch N * top_k before reranking
    rag_use_hyde: bool = False              # Hypothetical Document Embeddings
    rag_hierarchical_chunking: bool = True  # Parent-child chunk strategy
    rag_parent_chunk_size: int = 2048       # Parent chunk tokens
    rag_child_chunk_size: int = 256         # Child chunk tokens
    rag_contextual_headers: bool = True     # Prepend document context to chunks

    # --- Vault Scaling ---
    vault_max_files_per_page: int = 200
    vault_folder_file_limit: int = 1000     # Max files resolved from a folder reference

    # --- LLM Fallback & Retry ---
    fallback_model: str = "gpt-5.4"
    llm_retry_max_attempts: int = 3    # Exponential backoff retries before fallback
    llm_retry_base_delay: float = 1.0  # Base delay in seconds (1s, 2s, 4s)

    # --- Observability ---
    otel_enabled: bool = False
    otel_endpoint: str = ""
    log_format: str = "json"
    metrics_enabled: bool = True

    # --- Circuit Breaker ---
    circuit_breaker_threshold: int = 5       # Failures before opening
    circuit_breaker_reset_seconds: float = 60  # Seconds before half-open probe

    # --- Agent Definitions ---
    agent_definitions_path: str = "cyrenza/agents/definitions"

    # --- Agent Routing ---
    # Input sanitization
    routing_max_input_chars: int = 4000

    # Decision gate thresholds (three-tier model, raw cosine)
    routing_high_threshold: float = 0.65      # accept without LLM if margin ok
    routing_medium_threshold: float = 0.45    # accept with medium confidence if margin ok
    routing_noisy_threshold: float = 0.30     # below this, LLM won't help
    routing_relative_margin: float = 0.07     # (top - second) / top required for accept

    # Bias (additive, gated)
    routing_industry_bias_boost: float = 0.08       # only if base score >= 0.50
    routing_attachment_hint_boost: float = 0.05     # if >=70% attachments match one industry

    # LLM tiebreak
    routing_llm_enabled: bool = True
    routing_llm_timeout_seconds: float = 2.0
    routing_llm_tight_margin_candidates: int = 5    # top-K when margin is tight
    routing_llm_weak_score_candidates: int = 20     # top-K when score is weak
    routing_llm_rate_limit_rpm: int = 30            # per tenant

    # Safety
    routing_max_latency_ms: int = 1500               # hard ceiling on total routing time
    routing_min_expected_agents: int = 15            # startup validation — Phase 1 CRE refocus: ~53 loaded (18 user-facing + 35 reviewers); floor catches catastrophic load failure

    # Resilience (embedding retry)
    routing_embeddings_retry_interval_seconds: int = 60
    routing_embeddings_retry_max_interval_seconds: int = 300

    # Audit
    routing_audit_enabled: bool = True
    routing_audit_redact_messages: bool = False
    routing_audit_retention_days: int = 90


    # --- Tranche 10 — Professional-Grade Deliverables (10B) ---
    # Editorial reviewer: always on. Every synthesised artifact passes
    # through the system-reviewer agent before storage. Failed reviews
    # trigger ONE retry with patch instructions; if the retry still
    # fails, the artifact ships with a visible banner of unresolved
    # issues. No flag — if you can't justify reviewing, don't ship.

    # Provenance coverage gate (10B). Synthesis retries when fewer
    # than this fraction of numeric claims carry a ``[PROV:...]``
    # marker. Set to 0.0 to disable the gate entirely. PROV is the
    # only citation format the synthesiser emits — the instruction
    # lives in ``prompts.SYSTEM_PROMPT`` rule #2.
    artifact_provenance_coverage_min: float = 0.80

    # --- Tranche 9 — Offline evaluation harness (9A) ---
    # Weekly job walks every agent with a dataset YAML and scores
    # responses via an Opus-tier judge. Runs every Sunday 2am without
    # a flag — the cost ($40-80/week across 80 agents) is worth the
    # regression signal.
    # Opus is the default judge — higher cost, better scoring. Can be
    # dropped to ``claude-sonnet-4-6`` when cost matters more than
    # fidelity (research / dev environments).
    eval_judge_model: str = "claude-opus-4-6"
    # Plan-3 Item #5 — cross-family judge ensemble. JSON list of
    # model IDs to run in parallel; the composite is the median of
    # their per-judge composites (judges that returned parse_issue
    # are dropped before the median). When empty, the runner falls
    # back to single-judge using ``eval_judge_model`` above so
    # legacy configs keep working.
    eval_judge_models: str = (
        '["claude-opus-4-6", "gpt-5.4", "gemini-2.5-pro"]'
    )
    # JSON string of per-dimension weights. Empty string => the
    # default weights in cyrenza/eval/judges.py.
    eval_judge_weights: str = ""
    # Regression threshold: composite must drop this many stdevs
    # below the rolling baseline before the row is flagged.
    eval_regression_stdev: float = 1.5

    # --- Phase C — All-8-verticals reference-grade coverage ---
    # Every active agent MUST ship a 50-prompt eval dataset, with a
    # 5-prompt subset tagged ``smoke_test`` for the nightly runner.
    # The depth gate has two modes so content can ship progressively
    # without blocking the engineering scaffold:
    #   * ``soft``  — CI warns but does not fail if a dataset is
    #                  below 50 prompts. Used during the vertical-by-
    #                  vertical content rollout.
    #   * ``hard``  — CI fails if any active agent dataset has fewer
    #                  than 50 prompts. Flipped once all 8 verticals
    #                  have landed their full 50-prompt files.
    # The existence gate (every active agent has SOME dataset) and the
    # smoke-subset gate (exactly 5 prompts tagged ``smoke_test``) are
    # hard from day one regardless of this setting.
    eval_depth_gate_mode: str = "soft"
    # Nightly smoke-test runners — one for agents, one for artifacts.
    # Default ON per the "new features land default-on" rule; the
    # off-switch exists for dev / cost control.
    smoke_tests_enabled: bool = True
    # Interval-gate seconds for the nightly smoke jobs. 24h by default;
    # override for test environments that want a faster cadence.
    smoke_tests_interval_seconds: int = 86_400

    # --- Tranche 9 — Watchers (9B) ---
    # Per-minute engine tick. When False, the scheduler skips the
    # watcher tick entirely (useful for dev / cost control).
    watchers_enabled: bool = True
    # PR3.D3 — per-handler timeout (seconds). A hung handler used to
    # block the whole 60s tick; bounded so one bad watcher can't
    # starve the rest. 10s is generous for the existing handlers
    # (vault_search, web_search diff, document scan).
    watcher_handler_timeout_seconds: int = 10
    # PR3.D4 — per-(user, watcher) sliding-window cap on notification
    # delivery. Prevents a flapping watcher from sending hundreds of
    # emails / Slack messages in an hour.
    notification_max_per_hour: int = 30
    # PR5.F1 — ActivityLogRow retention. The daily purge job at 03:00
    # UTC deletes non-immutable rows older than this many days, and
    # moves immutable=true rows to ``activity_log_archive`` so the
    # GDPR / compliance audit trail survives. Set to 0 to disable
    # the purge entirely (not recommended in production).
    activity_log_retention_days: int = 365
    # Capability 1 — MemoryRow retention. The daily purge job deletes
    # memories whose ``expires_at`` has passed (explicit TTL) and,
    # separately, memories older than ``memory_retention_days`` that
    # have no ``expires_at`` set (default cap). The audit surfaced
    # that MemoryRow had no bounded-growth policy. Set to 0 to
    # disable the default-retention sweep entirely; explicit TTL
    # purge runs regardless.
    memory_retention_days: int = 365
    # Capability 1 — ToolInvocationAuditRow retention. Each tool call
    # writes one row; the table is observability only, not business
    # data. The 5-min scheduled sweep at scheduler/runner.py drops
    # rows older than this cutoff. Kept at 48h by default to bound
    # storage; ops can raise this for longer-horizon tool analytics
    # (expect faster table growth under load).
    tool_audit_retention_hours: int = 48
    # PR6 — cap on simultaneous active shadow tests sampled per chat
    # turn for one (tenant, agent_id). When more than this many
    # tests are active, only the first N (by created_at) get a
    # candidate run on the current turn. Each candidate run is one
    # extra LLM call, so this directly bounds shadow-test cost. Set
    # to 0 to disable shadow-test dual-emit entirely without having
    # to flip every active test to abandoned.
    shadow_test_max_concurrent_per_tenant: int = 5
    # PR6 — cap on the candidate-run text length. Bounded so a
    # runaway candidate doesn't burn through the same token budget
    # as the user-visible response. Diffs are usually decisive in
    # the first ~500 tokens.
    shadow_test_candidate_max_tokens: int = 2000
    # PR-F1 — connector credential envelope encryption versioning.
    # The active version wraps NEW writes. Older rows continue to
    # decrypt with their recorded version. Setting to 0 disables
    # envelope (writes fall back to legacy single-KEK path) — emergency
    # escape hatch only; not recommended in production.
    connector_encryption_active_version: int = 1
    # Versioned KEK registry for v2+. v1 always lives in
    # ``connector_encryption_key`` (the existing setting). Format:
    # ``[{"version": 2, "key": "base64-fernet-key=="}]``.
    # Operators add an entry here BEFORE bumping
    # ``connector_encryption_active_version``; rotation re-wraps DEKs
    # from the old version to the new active version. The old KEK
    # stays in this list until rotation completes for every row.
    connector_encryption_keks_extra: list[dict[str, Any]] = []
    # Plan-3 override Item C — HSM-backed KEK via GCP Cloud KMS.
    # When BOTH of these are set, that version is registered as a
    # KMS-backed entry alongside any local Fernet entries. Rotation
    # from a local KEK to the KMS-backed KEK uses the existing
    # /v1/admin/connectors/rotate-kek endpoint with from=local,
    # to=KMS. The KMS resource looks like:
    #   projects/PROJ/locations/global/keyRings/RING/cryptoKeys/KEY
    # Empty (default) → no KMS entry registered → behaviour
    # byte-identical to local-only mode (dev/CI default).
    connector_kek_kms_resource: str = ""
    connector_kek_kms_version: int = 0
    # High-severity firings can optionally email the user. Uses the
    # existing SMTP config if set; otherwise a no-op.
    watcher_email_for_high_severity: bool = False
    # Slack adapter delivery — off by default; tenants with the
    # adapter configured enable via admin settings in Tranche 10.
    watcher_slack_for_high_severity: bool = False
    # Deadline extraction during ingestion — adds a Haiku classifier
    # call per ingested document that passes the date-regex pre-check.
    # Off by default; enable per-tenant for law firms / regulated
    # operators where deadlines are the core use case.
    deadline_extraction_enabled: bool = False

    # --- Tranche 8 — Firm Knowledge Moat (Loop C) ---
    # The correction detector runs unconditionally. Cost is bounded by
    # the regex pre-check (`_CORRECTION_MARKERS`) — only messages with
    # a correction-like surface marker ever reach the Haiku call.
    # Corrections are high-signal; capturing them by default is the
    # whole point.

    # --- Connectors ---
    connector_encryption_key: str = ""      # Fernet base64 key for credential encryption at rest
    connector_sync_interval: int = 300      # Background sync check interval (seconds)
    oauth_callback_base_url: str = "http://localhost:8000"  # Public API URL for OAuth redirects

    # QuickBooks (developer.intuit.com)
    quickbooks_client_id: str = ""
    quickbooks_client_secret: str = ""

    # Clio (app.clio.com/nc/#/developer_applications)
    clio_client_id: str = ""
    clio_client_secret: str = ""

    # Google (console.cloud.google.com — shared across GA4 + Sheets)
    google_analytics_client_id: str = ""
    google_analytics_client_secret: str = ""

    # HubSpot (developers.hubspot.com)
    hubspot_client_id: str = ""
    hubspot_client_secret: str = ""

    # --- CORS ---
    # Localhost-only by default; deployed origins are set via env. The
    # app runs allow_credentials=True, so a baked-in third-party tunnel
    # origin (removed 2026-06-12) would have been a standing credentialed
    # cross-origin grant on every deploy that forgot to override this.
    cors_origins: list[str] = [
        "http://localhost:3000",
        "http://localhost:3001",
        "http://localhost:3010",
        "http://localhost:5173",
        "http://localhost:5174",
    ]


@lru_cache
def get_settings() -> Settings:
    return Settings()
