"""
Application settings. One place, loaded from .env.

Note: We read the .env file manually and inject non-empty values as defaults.
This prevents empty shell env vars (e.g. ANTHROPIC_API_KEY="" set by Claude Code)
from overriding real values in .env — since pydantic-settings gives env vars
higher priority than env_file.
"""

import os
from functools import lru_cache
from dotenv import dotenv_values
from pydantic_settings import BaseSettings
from pydantic import Field


def _patch_empty_env_vars() -> None:
    """If a shell env var is set but empty, and .env has a non-empty value, inject it."""
    dotenv = dotenv_values(".env")
    for key, value in dotenv.items():
        if value and os.environ.get(key, None) == "":
            os.environ[key] = value


_patch_empty_env_vars()


class Settings(BaseSettings):
    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}

    # --- App ---
    app_name: str = "cyrenza"
    environment: str = "development"
    debug: bool = False
    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "info"

    # --- Database ---
    database_url: str = "postgresql+asyncpg://cyrenza:cyrenza@localhost:5432/cyrenza"
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_timeout: int = 30

    # --- Redis ---
    redis_url: str = "redis://localhost:6379/0"

    # --- Auth ---
    jwt_secret: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expiry_seconds: int = 3600
    auth0_domain: str = ""
    auth0_audience: str = ""

    # --- LLM ---
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-6"
    anthropic_max_tokens: int = 32768
    openai_api_key: str = ""
    google_api_key: str = ""

    # --- Embeddings ---
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536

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

    # --- Artifact Synthesis (Phase 1) ---
    # When enabled, create_artifact routes through a dedicated LLM pass that
    # turns structured findings into a deep professional document — instead
    # of reformatting the agent's chat response. Set to False to force the
    # legacy "reformat narrative" path (useful for emergency rollback without
    # a code deploy).
    artifact_synthesis_enabled: bool = True
    # Model used for the synthesis pass. Expert tier by default — artifacts
    # are high-stakes. Override with any model_id in llm.registry.MODELS.
    artifact_synthesis_model: str = "claude-opus-4-6"
    # Max output tokens for the synthesis call. Capped by the model's own
    # max_output_tokens at dispatch time.
    artifact_synthesis_max_tokens: int = 16000
    # How many quality-gate retries to allow before giving up (0 = no retries,
    # fail fast; 1 = one retry with escalation prompt, the default).
    artifact_synthesis_max_retries: int = 1
    # NOTE: Remediation Phase 2b (April 2026) removed two flags that used
    # to live here:
    #   * artifact_synthesis_escalation_enabled — tier escalation on
    #     retry is now unconditional. The flag's existence meant a
    #     single config edit silently disabled escalation for the
    #     whole org, which made the quality-gate retry a no-op.
    #   * artifact_synthesis_aggressive_retry — never wired up; the
    #     Phase 2a failure-classification contract caps synthesis at
    #     two attempts (first + one retry), so the planned third
    #     Opus attempt had no code path. Deleted rather than
    #     permanently dormant-flagged.
    # If you need to put a cap back, add it to max_retries above.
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
    ocr_vision_llm_fallback: bool = False   # Use vision LLM when Tesseract unavailable
    # Phase 4 — hard cap on vision-LLM OCR to prevent bill shock on huge
    # scanned PDFs. Accumulated using a rough `len(text) // 4` token
    # estimate. On breach we stop processing remaining pages and return
    # whatever we have (better than nothing + a failed indexing status).
    ocr_vision_max_tokens: int = 50_000

    # --- Embedding Cache ---
    embedding_cache_maxsize: int = 10_000

    # --- Learning Pipeline — Tranche 8 Loop B ---
    # Minimum number of edits in one (workflow_id, edit_type) cluster
    # before the refinement pipeline bothers proposing a candidate
    # prompt override. Smaller numbers produce noisier candidates.
    learning_edit_cluster_min: int = 5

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
    routing_min_expected_agents: int = 80            # startup validation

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
    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:3001", "http://localhost:5173", "http://localhost:5174", "https://4cs0dhj8-3001.inc1.devtunnels.ms"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
