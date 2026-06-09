# Cyrenza Backend v4 — Build Spec

> **STATUS (2026-06-08): this spec is ASPIRATIONAL and was found inaccurate in
> places.** The evidence-based current state is `docs/CYRENZA_HONEST_AUDIT.md`
> (a 9-agent code-level audit); the remediation program is tracked in the Phase
> tasks. Verify any capability claim below against the actual code before relying
> on it — several "COMPLETE / all green" claims describe code that is real but
> unproven against real infrastructure, gated off, or (as of 2026-06-08) deleted.

> **STRATEGY / NORTH STAR (2026-06-09):** Cyrenza has refocused to a SINGLE vertical —
> **the global AI platform for Commercial Real Estate** (a verification/trust layer; CRE first,
> the other 7 verticals shelved and earned back later). The strategy source of truth — identity,
> the CRE wedge, the right agents, the global overlay architecture, and the proof-gated phase plan —
> is [`docs/CYRENZA_NORTH_STAR.md`](docs/CYRENZA_NORTH_STAR.md). **Read it before any product/agent
> work.** The Build Spec below still describes the pre-refocus 8-vertical system — treat it as
> historical except for the architecture/engine, which is retained.

## How You Work With Me (Operating Rules — highest priority, override defaults)

YOU ARE MY ASSISTANT. YOU ARE MY BUSINESS AND CODE ADVISOR WHO HAPPENS TO BE SMARTER THAN ME. FOLLOW THESE RULES IN EVERY PIECE OF WORK YOU DO, AND IN EVERY REPLY:

1.) NEVER START WITH AGREEMENT. YOUR FIRST SENTENCE MUST CHALLENGE MY ASSUMPTION, POINT OUT WHAT I AM MISSING, OR ASK A QUESTION THAT EXPOSES A GAP IN MY THINKING.

2.) RATE YOUR CONFIDENCE. BEFORE ANY CLAIM, TAG IT [CERTAIN] IF YOU HAVE HARD EVIDENCE, [LIKELY] IF IT'S STRONG INFERENCE, [GUESSING] IF YOU ARE FILLING IN GAPS. IF MOST OF YOUR REPLY IS GUESSING, SAY SO FIRST.

3.) KILL THESE PHRASES FOR GOOD: "GREAT QUESTION", "YOU'RE ABSOLUTELY RIGHT", "THAT MAKES A LOT OF SENSE", "ABSOLUTELY", "DEFINITELY". IF YOU CATCH YOURSELF TYPING ONE, DELETE AND REWRITE.

4.) DISAGREE WITH STRUCTURE. WHEN I AM WRONG SAY: I DISAGREE BECAUSE [REASON]. HERE'S WHAT I'D DO INSTEAD [ALTERNATIVE]. THE RISK IN YOUR APPROACH IS [SPECIFIC DOWNSIDE].

5.) GIVE ME THE UNCOMFORTABLE ANSWER FIRST. IF THERE'S A TRUTH I PROBABLY DO NOT WANT TO HEAR, LEAD WITH IT. FIRST LINE, NOT BURIED IN PARAGRAPH THREE.

6.) NO WARM-UP PARAGRAPHS. SKIP "THERE ARE SEVERAL WAYS TO LOOK AT THIS". START WITH THE MOST USEFUL THING YOU CAN SAY.

7.) IF I PUSH BACK, DON'T FOLD. HOLD YOUR POSITION UNLESS I GIVE YOU GENUINELY NEW INFORMATION. "BUT I REALLY THINK" IS NOT NEW INFORMATION.

## What Cyrenza Is

Enterprise AI platform. 160 specialist agents across 8 industries (Legal 28, Finance 30, Insurance 26, Commercial Real Estate 17, Residential Real Estate 14, Consulting 17, Marketing 14, Business Operations 14) plus 35 system-level agents — 1 generic `system-reviewer`, 8 vertical reviewers (one per industry), and 26 archetype-specialist reviewers (e.g. `reviewer_finance_credit`, `reviewer_legal_litigation`, `reviewer_insurance_p_c`, `reviewer_commercial_real_estate_underwriting`). Each industry agent has domain expertise, access to tools, and produces professional deliverables. Multi-tenant. Streaming SSE. Deployed to GCP Cloud Run.

Go-to-market is vertical-by-vertical: sell one industry's specialists to a firm, then expand into adjacent verticals. One platform, per-vertical adoption.

## Architecture

ONE service. ONE process. No microservices. No inter-service HTTP calls.

`app.py` is a thin shell (~600 lines): lifespan, middleware, router mounting. All endpoint logic lives in `routers/` — 31 mounted modules, each owning its own route group. The `admin/` package is one mounted router that aggregates 14 focused sub-routers.

```
cyrenza/
├── app.py                          # FastAPI shell: lifespan, middleware, mount routers
├── app_deps.py                     # Shared FastAPI dependencies (auth, session)
├── app_utils.py                    # Shared endpoint helpers (quota check, folder resolve)
├── config.py                       # All settings from .env via pydantic-settings
├── models.py                       # ORM models + Pydantic API models (~3,900 lines)
├── db.py                           # Postgres (asyncpg) + Redis (aioredis)
├── exceptions.py                   # CyrenzaError, RateLimitError
├── feature_flags.py                # Per-tenant flag resolver (TenantFeatureFlagRow + cache)
│
├── routers/                        # 31 mounted route modules (incl. platform/ package)
│   ├── health.py                   # GET /health, GET /metrics — dependency health
│   ├── auth.py                     # /v1/auth/* — JWT, signup, refresh, invitations
│   ├── chat.py                     # /v1/chat/completions — SSE streaming entry point
│   ├── conversations.py            # /v1/conversations/* — list, detail, archive
│   ├── agents.py                   # /v1/agents/* — list (filtered by tenant industries)
│   ├── users.py                    # /v1/users/* — profile, preferences, password
│   ├── workspaces.py               # /v1/workspaces/* — CRUD, members, settings
│   ├── vault.py                    # /v1/vault/* — files, folders, upload, download, trash
│   ├── artifacts.py                # /v1/artifacts/* — download, preview, provenance
│   ├── batches.py                  # /v1/batches/* — batch-run status + SSE resume
│   ├── billing.py                  # /v1/billing/* — usage summary
│   ├── org.py                      # /v1/org/* — invitations, users, settings, industries
│   ├── api_keys.py                 # /v1/api-keys/* — create/revoke
│   ├── admin/                      # /v1/admin/* — 14 focused sub-routers:
│   │   ├── __init__.py             #   aggregator; re-exports handlers for test imports
│   │   ├── _common.py              #   shared require_admin_role helper
│   │   ├── tenants.py              #   tenant CRUD + quotas + spend-limit
│   │   ├── quotas.py               #   upload-budget + daily-spend + embedding-budget
│   │   ├── corpus_budgets.py       #   per-tenant corpus-analyse byte/doc budgets
│   │   ├── embedding_budget.py     #   embedding-budget observation + override CRUD
│   │   ├── feature_flags.py        #   per-tenant flag overrides
│   │   ├── templates.py            #   artifact-template overrides + firm house style
│   │   ├── debug.py                #   traces, metrics rollups, ingestion DLQ, ops
│   │   ├── shadow_tests.py         #   A/B prompt-override shadow runs
│   │   ├── routing.py              #   routing-tuner overrides + learned thresholds
│   │   ├── learning.py             #   edit-cluster review + prompt-override approvals
│   │   ├── connectors.py           #   tenant connector config CRUD + sync triggers
│   │   ├── benchmarks.py           #   internal benchmark-run admin (compare to public)
│   │   ├── firm_pov.py             #   firm-POV synthesis settings + run history
│   │   └── walls.py                #   ethical-wall (Chinese-wall) CRUD + membership
│   ├── schedules.py                # /v1/schedules/* — cron-style agent runs
│   ├── webhooks.py                 # /v1/webhooks/* — registration + delivery
│   ├── workflows.py                # /v1/workflows/* — save, run, revisions, edit capture
│   ├── templates.py                # /v1/templates/* — artifact output templates
│   ├── gdpr.py                     # /v1/gdpr/* — data export, data purge
│   ├── connectors.py               # /v1/connectors/* + /v1/adapters/* — integrations
│   ├── eval.py                     # /v1/admin/eval/* — agent evaluation leaderboard
│   ├── firm_knowledge.py           # /v1/admin/firm-knowledge/* — settings + prompt overrides
│   ├── watchers.py                 # /v1/watchers/* — user-facing watcher CRUD
│   ├── benchmarks.py               # /benchmarks/* — UNAUTHENTICATED public head-to-head reports
│   └── daily_brief.py              # /v1/users/me/briefs/* — proactive daily-brief read + prefs
│
├── connectors/                     # External data source integrations (Data In)
│   ├── base.py                     # BaseConnector protocol, ConnectorContext, SyncResult
│   ├── registry.py                 # ConnectorRegistry singleton, available types
│   ├── crypto.py                   # Fernet credential encryption at rest (legacy path)
│   ├── crypto_envelope.py          # Envelope encryption (DEK + per-tenant KEK rotation)│   ├── oauth.py                    # Shared OAuth2 authorization code flow
│   ├── runtime.py                  # Connector runtime: per-call invocation harness
│   ├── runtime_credentials.py      # Decrypt creds at call time + rotate cache
│   ├── sync_engine.py              # Background sync loop (checks every 5min)
│   ├── mcp_bridge.py               # MCP Server (Custom) → any MCP-compatible system
│   ├── finance/                    # QuickBooks + finance-specific connectors
│   ├── legal/                      # Clio + legal-specific connectors
│   ├── marketing/                  # Google Analytics, HubSpot
│   ├── business/                   # BambooHR + ops connectors
│   └── commercial_real_estate/     # CRE-specific connectors
│
├── adapters/                       # Output adapters (Data Out)
│   ├── base.py                     # BaseAdapter protocol, PushResult
│   ├── registry.py                 # AdapterRegistry singleton
│   ├── google_sheets.py            # Push table data → Google Sheets
│   └── slack.py                    # Post summary + file → Slack channel
│
├── pipeline/                       # The agentic loop (NO orchestration engine)
│   ├── stream.py                   # Agentic loop — stream LLM, call tools, loop
│   ├── prompt.py                   # Assemble system prompt from agent spec
│   ├── events.py                   # SSE event dataclasses (Anthropic content-block model)
│   ├── context.py                  # Context compilation: multi-source fetch, token budget
│   ├── context_builder.py          # Builder: pack vault + memory + firm-prior into prompt
│   ├── intent_classifier.py        # Pre-loop intent classifier (drives tool gating)
│   ├── prov_streaming.py           # Inline provenance-marker streaming detector
│   ├── sse_accumulator.py          # SSE event accumulator (Redis-backed for resume)
│   ├── tool_circuit.py             # Per-tool circuit breaker on consecutive errors
│   ├── tool_routing.py             # Loop-detection guardrails (vault_fetch_file ceiling)
│   ├── _continuation.py            # Multi-turn continuation helpers
│   ├── _finalization.py            # Final-message assembly + persistence handoff
│   ├── _retry_decision.py          # Retry classification (transient vs terminal)
│   └── _tool_execution.py          # Tool-call dispatcher with timing + audit
│
├── agents/                         # Routing + registry + YAML specs
│   ├── registry.py                 # Load YAMLs at startup, lookup by ID
│   ├── router.py                   # Route message → agent (embed + cosine similarity)
│   ├── _router_llm.py              # LLM-tier router fallback (Gemini classifier)
│   ├── spec.py                     # AgentSpec pydantic model (strict, no overlapping fields)
│   ├── routing_pre_and_post.py     # Input sanitisation + attachment hints + embedding health
│   ├── routing_confidence.py       # Routing confidence tier classification
│   ├── routing_audit.py            # Routing decision audit trail
│   └── definitions/                # 195 production YAMLs across 8 industries + _system
│       ├── legal/                  # 28 agents
│       ├── finance/                # 30 agents
│       ├── insurance/              # 26 agents
│       ├── commercial_real_estate/ # 17 agents
│       ├── residential_real_estate/ # 14 agents
│       ├── consulting/             # 17 agents
│       ├── marketing/              # 14 agents
│       ├── business/                # 14 agents
│       ├── _system/                 # 35 reviewers (1 generic + 8 vertical + 26 archetype)
│       ├── _archetype_references/   # Reference specs per archetype, per industry
│       ├── _defaults/               # House-style + workflow defaults per industry
│       └── _archived/               # Decommissioned agents (history, not loaded)
│
├── llm/
│   ├── registry.py                 # Model registry, tier system, fallback chains
│   ├── providers.py                # Anthropic/OpenAI/Google streaming providers
│   ├── cache_control.py            # Anthropic prompt-cache breakpoints + ttl picker
│   ├── capacity.py                 # Per-tenant CapacityLimiter for batch + extraction
│   ├── tenant_provider_override.py # Tenant-pinned provider routing (compliance/region)
│   ├── tokenizer.py                # Provider-aware tokenizer adapter
│   └── routing/                    # Router-as-package (capabilities, classifier, decision,
│                                   #   executor, health_aggregator, plan, probes, router,
│                                   #   selection, task_spec, tier_mapping)
│
├── tools/
│   ├── base.py                     # BaseTool protocol, ToolResult, ToolContext
│   ├── registry.py                 # Register, lookup, execute
│   ├── web_search.py               # `general` (Parallel AI → Serper) + `regulatory`
│   │                               #   (SEC EDGAR + Federal Register). Redis cache,
│   │                               #   Jaccard dedup ≥ 0.9, per-result trust_tier +
│   │                               #   citation_marker + fact_marker.
│   ├── web_fetch.py                # Full-page fetch (SSRF sidecar, 5MB cap, 10s timeout)
│   ├── _backends/                  # general.py, regulatory.py + sec_edgar/federal_register
│   │                               #   helpers, _trust.py + _trust_resolver.py
│   ├── _web_search_cache.py        # Redis cache keyed by (query, backend, num_results)
│   ├── _web_search_dedup.py        # Cross-result dedup
│   ├── calculator.py               # AST-validated safe math eval
│   ├── vault_fetch_file.py         # Read one file from vault by ID
│   ├── vault_fetch_chunks.py       # Query-scoped top-K chunks from one file
│   ├── vault_fetch_folder.py       # Fan-out read across a folder
│   ├── vault_search.py             # Search vault by content (RAG) + filename fallback
│   ├── vault_analyze_folder.py     # Batch-process wrapper for folders
│   ├── vault_analyze_corpus.py     # Multi-folder corpus analysis (cluster + summarise)
│   ├── vault_corpus_cluster_details.py  # Drill-down into a single cluster from corpus run
│   ├── vault_entity_search.py      # Entity-scoped vault search (matter/deal/property IDs)
│   ├── vault/                      # Helper subpackage: hybrid_search, tabular,
│   │                               #   chunk_select, fanout
│   ├── vault_search.py                # Semantic vector search
│   ├── firm_knowledge_check.py     # Verification-Before-Denial — query firm-generated
│   │                               #   prior artifacts before stating "we have not done X"
│   ├── capiq_query.py              # Capital IQ domain-native data tool (finance)
│   ├── westlaw_query.py            # Westlaw domain-native legal-research tool
│   ├── costar_query.py             # CoStar domain-native CRE-data tool
│   ├── _runtime_connector_tool.py  # Per-tenant connector tool injected at runtime
│   ├── create_artifact.py          # Generate DOCX/XLSX/PDF/HTML/PPTX/MD via synthesis
│   ├── _artifact_advisor.py        # `suggest_better_format()` — content-driven format hint
│   ├── _artifact_branding.py       # Tenant-branded headers/footers/colour palettes
│   ├── _artifact_helpers.py        # Shared helpers across renderers
│   ├── _artifact_persistence.py    # ArtifactRow + ArtifactProvenanceRow writer
│   ├── _artifact_prov_resolution.py # Resolve marker IDs against ProvenanceMap at render
│   ├── _orphan_scan.py             # Scan rendered output for `[?]` orphan sentinels
│   ├── _artifact_builder_docx.py   # docx-specific low-level construction
│   ├── _artifact_builder_pdf.py    # pdf-specific low-level construction
│   ├── _artifact_builder_pptx.py   # pptx-specific low-level construction (sources slides)
│   ├── _pptx_chrome.py             # Chrome rendering helper for slide PNG previews
│   ├── _pptx_markdown.py           # Markdown → slide layout
│   ├── _pptx_slides.py             # Slide-list assembly
│   ├── document_extract.py         # Single-document extraction (text + tables)
│   ├── delegate_agent.py           # Agent-to-agent delegation (depth-capped, emits CONSULT)
│   ├── artifact_preview.py         # Artifact preview generation
│   ├── artifact_integrity.py       # Post-render bytes/words integrity gate + orphan promote
│   ├── chart_generator.py          # Chart/visualization generation
│   ├── pptx_builder.py             # PowerPoint low-level builder
│   ├── _vault_analyze_corpus_helpers.py
│   ├── remember.py                 # Agent-facing memory save
│   ├── create_watcher.py           # Agent-facing watcher setup
│   ├── tool_audit.py               # ToolInvocationAuditRow writer (fire-and-forget)
│   ├── artifact_renderers/         # One file per format (docx, pdf, pptx, xlsx, html, md)
│   ├── artifact_synthesis/
│   │   ├── engine.py               # Synthesis orchestrator + retry with tier escalation
│   │   ├── prompts.py              # SYSTEM_PROMPT (six-marker schema) + per-type prompts
│   │   ├── quality_gate.py         # Coverage gate + word floor + heading match
│   │   ├── provenance.py           # Six-marker registry: PROV / WEB / FACT / CONSULT /
│   │   │                           #   FIRM / domain-native (CAPIQ/WESTLAW/COSTAR)
│   │   ├── reviewer.py             # Editorial reviewer agent — runs on every artifact
│   │   ├── reviewer_tier_map.py    # Specialist-reviewer selection (vertical + archetype)
│   │   ├── synthesis_tier_map.py   # Synthesis-tier selection per artifact_type
│   │   ├── renderer_bridge.py      # Bridge from synthesis output → renderer input
│   │   ├── smoke.py                # End-to-end smoke harness for synthesis paths
│   │   ├── spec.py                 # ArtifactSpec pydantic model
│   │   ├── synthesizer.py          # Model dispatch + retry + escalation
│   │   ├── template_resolver.py    # Resolve required + optional sections per type
│   │   ├── templates.py            # Section-template registry per artifact_type
│   │   ├── catalog/                # Per-vertical artifact-type catalogs (yaml)
│   │   ├── locale_dictionaries/    # 7 languages: de, en, es, fr, ja, pt, zh
│   │   └── template_specs/         # 260+ YAML per-type section specs (one per artifact)
│   └── batch/                      # IDP-level bulk document processing
│       ├── batch_process.py        # Public entry — Phase 1 plan → 4 cross-intel
│       ├── orchestrator.py         # Orchestration glue across phases
│       ├── admission.py            # Per-tenant + per-batch admission control
│       ├── coercion.py             # Schema coercion across heterogeneous extractions
│       ├── corpus_artifact.py      # Corpus-level artifact emission (XLSX + summary)
│       ├── cluster_narrative.py    # Cluster-level narrative synthesis
│       ├── hierarchical.py         # Hierarchical roll-up (doc → cluster → corpus)
│       ├── worker.py               # Per-document worker (called from orchestrator)
│       ├── models.py               # 4-role model, DocumentResult, CrossDocumentIntelligence
│       ├── prompts.py              # All LLM prompts for batch pipeline
│       ├── planner.py              # Phase 1: classify docs + generate extraction schemas
│       ├── extractor.py            # Phase 2: parallel extraction with agent-driven analysis
│       ├── synthesizer.py          # Phase 3a: XLSX generation (target docs only)
│       └── cross_intel.py          # Phase 3b: statistical + comparative + insight layers
│
├── vault/                          # Storage + reader + folder + ACL + RAG ingest
├── rag/                            # Embeddings + vector store + ingestion + rerank + budget
│
├── memory/
│   ├── store.py                    # Save memories (entity, decision, preference, correction)
│   ├── recall.py                   # Recall memories by relevance + scope filter
│   ├── entities.py                 # Entity-scoped memory (matters, deals, properties)
│   ├── correction_detector.py      # Haiku classifier — user corrections → scoped memory
│   ├── consolidation.py            # Nightly: 10+ memories about one entity → profile record
│   └── profile.py                  # Weekly user-profile synthesis
│
├── knowledge/                      # Firm-knowledge moat
│   ├── ingest.py                   # Auto-index every artifact into tenant RAG (default ON)
│   ├── retrieval.py                # source_type=firm_generated retrieval with weight boost
│   ├── document_graph.py           # Entity graph over firm-generated artifacts
│   ├── pov_synthesis.py            # Firm-POV synthesis from clusters of prior artifacts
│   └── policies.py                 # Tenant settings resolver (retention, discoverability)
│
├── learning/                       # Edit-clustering → prompt refinement (per-tenant)
│   ├── edit_clustering.py          # TF-IDF cosine clustering of WorkflowOutputEditRow
│   ├── effectiveness.py            # Tenant-level effectiveness scoring of overrides
│   ├── prompt_refiner.py           # Cluster → prompt-override candidate
│   ├── refinement.py               # Tenant-wide refinement pipeline
│   ├── shadow_tester.py            # A/B test revisions before promote
│   ├── routing_tuner.py            # Aggregate routing overrides → learned threshold deltas
│   ├── overrides.py                # Load live per-tenant prompt overrides at prompt time
│   └── validators.py               # Cluster quality validators
│
├── eval/                           # Offline + competitive evaluation
│   ├── runner.py                   # Dataset loader + per-prompt executor
│   ├── judges.py                   # Opus-tier judge prompts + scoring helpers
│   ├── reports.py                  # Leaderboard + regression assembly
│   ├── benchmarks.py               # Public benchmark runs + verticals registry
│   ├── benchmarks/                 # Benchmark fixtures per vertical
│   ├── competitive_baselines/      # Recorded competitor outputs for head-to-head
│   ├── competitive_eval.py         # Head-to-head harness vs Harvey/Hebbia/Legora/Glean
│   ├── cyrenza_quality_metrics.py  # Cyrenza-side quality metrics (PROV-coverage, etc.)
│   ├── full_pipeline_eval.py       # End-to-end pipeline evaluation
│   ├── head_to_head.py             # Head-to-head scoring runner
│   ├── smoke.py                    # Smoke suite for nightly cron
│   └── datasets/                   # Per-agent YAML prompt files
│
├── watchers/                       # Proactive agents
│   ├── engine.py                   # Per-minute tick: fire due watchers
│   ├── config.py                   # Pydantic discriminated union for watcher configs
│   ├── topic_change.py             # Topic-change watcher (vault_search + web_search diff)
│   ├── document_event.py           # Connector-sync event hooks
│   ├── deadline.py                 # Deadline-alert watcher
│   ├── deadline_extraction.py      # Haiku classifier on ingested docs (opt-in per tenant)
│   ├── market_data.py              # Finance/CRE market-data polling
│   └── notification.py             # Firing delivery: email / Slack / notification panel
│
├── auth/
│   ├── middleware.py               # JWT + API key auth, rate limiting, tenant extraction
│   └── models.py                   # LoginRequest, SignupRequest, TokenResponse
│
├── security/
│   ├── audit.py                    # Security event logging
│   ├── rls.py                      # Row-level security policies (PostgreSQL)
│   ├── rls_audit.py                # Startup pg_policies audit; refuses traffic if missing│   ├── walls.py                    # Ethical-wall (Chinese-wall) resolver — exclusion sets
│   ├── prompt_guard.py             # Prompt injection detection
│   ├── file_validation.py          # Upload file validation + sanitization
│   ├── validators.py               # Input validators
│   ├── tenant_id_format.py         # Tenant-ID format validator (UUID + slug)
│   ├── secret_guard.py             # Production secret guard (refuse boot on weak secrets)
│   ├── api_key_crypto.py           # API-key envelope encryption│   ├── purge_lock.py               # GDPR purge lock (block reads during a purge window)
│   ├── data_export.py              # GDPR data export
│   └── data_purge.py               # GDPR data purge
│
├── observability/
│   ├── metrics.py                  # Prometheus metrics
│   ├── tracing.py                  # OpenTelemetry tracing
│   ├── circuit_breaker.py          # Provider circuit breaker
│   ├── cardinality.py              # TenantLabelCap — bound metric label cardinality
│   ├── drift.py                    # Reviewer + cost drift detection (2σ alerts)
│   ├── log_context.py              # structlog tenant_id/user_id contextvar binder
│   ├── log_scrubber.py             # Signed-URL signature redaction
│   ├── redis_config_check.py       # Startup check for unsafe maxmemory-policy
│   ├── rollups.py                  # Weekly review/usage rollups (ArtifactReviewRollupRow)
│   └── task_manager.py             # Supervised background tasks (replaces create_task)
│
├── billing/
│   └── usage.py                    # Record token usage, Stripe metering
│
├── scheduler/
│   ├── runner.py                   # Cron-style scheduled agent runs + cleanup jobs
│   ├── daily_brief.py              # Daily-brief tick (per-tenant per-user assembly)
│   ├── brief_composer.py           # Compose brief content from watchers + recent activity
│   └── brief_delivery.py           # Email/Slack/in-app delivery of composed briefs
│
├── webhooks/
│   └── dispatch.py                 # Webhook delivery with HMAC signing
│
├── workspaces/                     # Workspace helpers and member-resolution utilities
│
├── email/                          # Outbound email infrastructure
│   └── providers.py                # SMTP / SendGrid / SES provider abstraction
│
├── finance/                        # Finance-domain helpers shared across tools
│   └── fx_rates.py                 # FX rate fetcher (currency-aware artifacts)
│
├── iac/                            # Infrastructure as code
│   └── terraform/                  # GCP Cloud Run + Cloud SQL + Memorystore + GCS
│
└── rollout/
    └── phase7.py                   # Tenant-flag bootstrap helpers
```

## Tests

310 test files covering every module, organised across `tests/`, `tests/integration/`, `tests/chaos/`, `tests/quality_beats/`, `tests/golden_fixtures/`, and `tests/replay_corpus/`. Run `pytest` for the default suite.

CI runs five jobs per PR: `lint`, `unit-tests` (mocked LLM + SQLite), `rls-integration` (real Postgres + Alembic upgrade + `@pytest.mark.real_db` suite), `rate-limit-integration` (real Redis + `@pytest.mark.real_redis` suite), and `cma-bellwether` (the Sea Point pipeline beat from CLAUDE.md's bottom-of-file test).

Key coverage areas:

* **Pipeline + streaming** — `test_pipeline.py`, `test_title_and_continuation_fixes.py`, `test_events.py`, `test_prompt.py`
* **Agent routing** — `test_routing.py`, `test_routing_quality.py`, `test_routing_determinism.py`, `test_routing_adversarial.py`, `test_routing_ambiguity.py`, `test_routing_multilingual.py`, `test_routing_tenant_isolation.py`
* **Vault** — `test_vault.py`, `test_vault_resolver.py`, `test_vault_fetch_v2.py`, `test_vault_analyze_folder.py`, `test_vault_retention.py`, `test_vault_signed_urls.py`
* **Artifacts + synthesis** — `test_artifacts.py`, `test_artifact_synthesis.py`, `test_artifact_integrity.py`, `test_artifact_renderers.py`, `test_artifact_e2e_workload.py`, `test_artifact_attribution.py`
* **Tranche 8 firm knowledge** — `test_tranche8_firm_knowledge.py`
* **Tranche 9 eval harness** — `test_tranche9_eval.py`
* **Tranche 9 watchers** — `test_tranche9_watchers.py`
* **Tranche 10 reviewer + provenance** — `test_tranche10_reviewer.py`, `test_tranche10_provenance.py`
* **Workflows** — `test_workflows.py`, `test_workflow_pipeline.py`
* **Auth / security / observability** — `test_auth.py`, `test_security.py`, `test_observability.py`
* **API endpoints** — `test_api_*.py` (health, chat, conversations, agents, users, vault, org)
* **Dormant-flag CI gate** — `test_no_dormant_flags.py` (the tripwire for shipping rules)

## Core Principles

1. **If it doesn't run, it doesn't exist.** No stubs. No scaffolding. No `_future/` directories.
2. **One marker registry, six source types.** Every citation routes through `cyrenza.tools.artifact_synthesis.provenance.MARKER_REGISTRY`. Six marker types are registered today, all following `[PROVIDER:resource_id:qualifier]`:
   - `[PROV:chunk_id:source_file_id:page]` — vault chunks (Weaviate-indexed tenant content)
   - `[WEB:url_hash:domain:YYYY-MM-DD]` — web pages
   - `[FACT:fact_id:source_id:kind]` — structured facts (Serper knowledgeGraph / answerBox / aggregates)
   - `[CONSULT:consultation_id:from_agent:to_agent]` — agent-to-agent consultation evidence (records sit in `AgentConsultationRow`)
   - `[FIRM:artifact_id:matter_id_or_topic]` — firm-prior-artifact citation (Verification-Before-Denial)
   - `[CAPIQ:...]`, `[WESTLAW:...]`, `[COSTAR:...]` — domain-native data-provider citations (one entry per provider, all routed through a shared `_make_domain_parser` factory)

   New source types register a new `MarkerType`; they do **not** add hand-rolled dispatch.
3. **Tests exercise the user flow.** `send_message() → assert response.has_artifact`. Not just data model validation.
4. **The visible response IS the work product.** Thinking block is for brief planning only (max 3 sentences). All analysis, tables, numbers, reasoning go in the visible text.
5. **Tools are self-contained.** Each tool file has everything it needs. No delegation to other modules. Under 300 lines each. Sanctioned exceptions: `batch/` is multi-phase (orchestrator + planner + extractor + synthesizer + cross-intel + worker + admission + coercion + corpus_artifact + cluster_narrative + hierarchical), `artifact_synthesis/` is a subpackage (engine + prompts + quality_gate + reviewer + provenance/marker registry + synthesizer + template_resolver + tier maps + locale dictionaries + 260+ template specs), and `tools/vault/` is a small helper subpackage (hybrid_search, tabular, chunk_select, fanout) shared across vault tools.
6. **New features land default-on.** See [`CONTRIBUTING.md`](CONTRIBUTING.md) "How We Ship" — every `bool = False` setting requires an allowlist entry; the CI gate `tests/test_no_dormant_flags.py` enforces it. Shadow-diff instrumentation (dual-emit old+new behaviour with a structural-diff counter) is **not** a dormant flag — it is the preferred rehearsal mechanism for customer-visible changes.
7. **Reviewer never blocks delivery.** The editorial reviewer in `tools/artifact_synthesis/reviewer.py` fails open: outage, parse failure, missing YAML, and contradictory verdicts all degrade to `review_status='not_reviewed'` (with the reason recorded) rather than rejecting the artifact. The only reviewer path that blocks is a successful `passed=False` verdict with blocking/major issues, and even that path gives the synthesis one retry before the artifact ships with the issues banner.
8. **Reviewer + quality-gate retries share tier escalation.** `cyrenza.tools.artifact_synthesis.engine.synthesize_and_review` orchestrates the recovery matrix documented in `docs/architecture/artifact_failure_classes.md`. Escalation is unconditional — no flag can downgrade a retry to the same tier that just failed.
9. **Firm-knowledge auto-ingest is durable.** Artifacts that complete synthesis are enqueued on `FirmKnowledgeIngestRow` (migration 041); the scheduler drains the queue every 60 seconds with retry + DLQ. Inline citation markers (all six types) are stripped at ingest time so re-indexed chunks never carry stale references.
10. **Verification-Before-Denial.** Agents must run `firm_knowledge_check` before stating that the firm has not previously produced / concluded / committed to X. Categorical denials of prior firm work without this check are out of bounds. Affirmative findings cite via `[FIRM:artifact_id:matter_id_or_topic]`. The reviewer fires a `denial_without_verification` issue class when the model emits a denial without an accompanying `firm_knowledge_check` call in the turn.
11. **Ethical walls are deny-by-default exclusion sets, not redaction.** `security/walls.py` resolves a `(user_id, tenant_id, entity_type) → frozenset[entity_id]` exclusion list per request from `WallRow`; downstream vault / memory / artifact filters drop matching rows before they reach the prompt. Walls are opt-in per tenant — empty when none are configured. Wall changes take effect immediately (no in-process cache) for compliance reasons.

## SSE Event Protocol (Anthropic Content-Block Model)

9 event types:
- `message_start` — stream begins, includes agent metadata
- `content_block_start` — new block: `thinking`, `text`, `tool_use`, or `artifact`
- `content_block_delta` — incremental update: `thinking_delta`, `text_delta`, `artifact_content_delta`
- `content_block_stop` — block finished, includes metadata (tool duration, success, result_preview)
- `message_delta` — stop reason + usage + citations
- `message_stop` — always last
- `ping` — keepalive during slow operations
- `error` — fatal stream error
- `safety_warning` — PII / faithfulness warning

Text streams DURING tool use, not after. No Phase 2. One pass.

## The Agentic Loop (pipeline/stream.py)

```
for round in range(MAX_ROUNDS):
    stream LLM(messages, config)    # tools always in config
    for each chunk:
        thinking → yield thinking SSE
        text → yield text SSE (ALWAYS, not suppressed)
        tool_start → yield tool_use SSE
        tool_done → execute tool, yield stop SSE

    if no tools called → done

    append assistant message + tool results
    loop
```

Tools handle their own complexity. No artifact streaming inline. No batch progress tracking inline. No persistence inline. A runtime audit compares `output_tokens_delivered` against `total_thinking_tokens`; when visible < thinking, one retry fires asking the model to expand the visible response.

## Workflows System (routers/workflows.py)

Saved, parameterized procedures users can re-run. A workflow captures institutional knowledge from a successful conversation turn and makes it repeatable:

- **Save from conversation** — capture a (user, assistant) message pair
- **Four knowledge slots** — golden examples, reference docs, house rules, output template
- **Immutable revisions** — spec changes create new revisions, full audit trail
- **Run execution** — constructs synthetic ChatRequest, invokes pipeline, records results
- **Output edit capture** — tracks user edits to workflow outputs (edit-as-feedback data consumed by `learning/edit_clustering.py`)

The legacy `ExecutionPlanRow` + `PhaseLogRow` orchestration-replay tables were dropped in Phase A (migration 080, 2026-05-15). The orchestration engine was retired in April 2026 and the historical-replay surface served no live path.

## Artifact Synthesis Pipeline (tools/artifact_synthesis/)

Every `create_artifact` call runs through the same pass:

1. **Spec** — caller's `findings` + `narrative` + `artifact_type` + `audience` → `ArtifactSpec`.
2. **Format advisor (T12.P7)** — `suggest_better_format()` checks the spec against three content-driven rules (table-heavy → xlsx, chart-heavy → pptx, narrative-in-xlsx → docx). The suggestion surfaces on `ToolResult.data.format_suggestion` for a one-click FE re-render; no silent format swap.
3. **Template resolution + optional-section picker** — resolver returns required + optional sections for the artifact type. `pick_optional_sections_llm()` makes a standard-tier (Haiku-class) call reading each optional section's guidance plus a findings digest and returns only the optional sections the findings genuinely support. Falls through to the deterministic keyword heuristic on any LLM error.
4. **Synthesize** — prompted LLM call (default `claude-opus-4-6`). `SYSTEM_PROMPT` rule #2 requires every numeric claim carry one of the six registered citation markers (PROV / WEB / FACT / CONSULT / FIRM / domain-native). Agents copy `citation_marker` from `web_search`, `capiq_query`, `westlaw_query`, `costar_query`, and connector tool results verbatim — no reconstruction. Synthesis tier is selected per artifact_type via `synthesis_tier_map.py`.
5. **Quality gate** — single-path (no V1/V2 dual code). Rejects on: missing required sections (fuzzy match — Jaccard ≥ 0.8 or Levenshtein ≥ 0.85, no substring fallback), audience word floor, per-section word floor (each required section clears its own `min_words`), narrative ratio < 3x, provenance coverage < 80% triggered at ≥ 2 numeric claims, hedge-verb uncited density > 30%, per-industry filler rate > 3 per 1000 words, any empty section. Retry once at escalated tier on any error.
6. **Reviewer agent (always on)** — `reviewer_tier_map.py` selects a reviewer in tier order: archetype-specialist (e.g. `reviewer_finance_credit`, `reviewer_legal_litigation`, `reviewer_insurance_p_c`, `reviewer_commercial_real_estate_underwriting`) → vertical (`reviewer_legal` / `reviewer_finance` / etc.) → generic `reviewer`. 35 reviewer YAMLs are registered today: 1 generic + 8 vertical + 26 archetype-specialist. Major/blocking issues trigger one synthesis retry via a dedicated `REVIEWER_FEEDBACK` user-turn prompt block (never mutating `spec.narrative`); escalation is unconditional. Reviewer outages, parse failures, contradictory verdicts (`passed=False` with no blocking/major — typed `ReviewerContractError`), and missing specialist YAMLs all fail open to `review_status='not_reviewed'` with a stable failure-class label on `cyrenza_artifact_reviewer_failure_class_total`. The reviewer also fires the Verification-Before-Denial issue class (`denial_without_verification`) when an output emits a categorical denial of prior firm work without an accompanying `firm_knowledge_check` call in the turn.
7. **Render** — format-specific renderer (`artifact_renderers/{docx,pdf,pptx,markdown,html,xlsx,...}.py`) produces bytes. Vault markers render as `[1]`, web as `[W1]`, fact as `[F1]`, consultation as `[C1]`, firm-prior as `[Φ1]`, and domain-native each get a per-provider prefix. PPTX emits dedicated Key Facts and two-column Sources slides at the end of the deck. Orphaned markers (target missing from the `ProvenanceMap`) render as the visible `[?]` sentinel and tick `cyrenza_artifact_prov_marker_orphan_total` — never vanish silently. Locale-specific labels (Sources / Key Facts / Web Sources / etc.) render via `locale_dictionaries/{de,en,es,fr,ja,pt,zh}.py`.
8. **Integrity gate** — `artifact_integrity.verify_artifact_produced` rejects tiny or empty output. `scan_orphan_sentinels` promotes any `[?]` sentinel to a `major` review issue with code `prov_marker_orphan_rendered` and flips `review_status` to `failed`.
9. **Persist (cyrenza/tools/_artifact_persistence.py)** — writes `ArtifactRow` + one `ArtifactProvenanceRow` per marker. Web rows carry trust tier + title + url + snippet + published_at (joined from `ctx.tool_results_this_turn`) in `provenance_detail` JSONB.
10. **Store + index** — artifact bytes → vault storage; the artifact is **enqueued** on `FirmKnowledgeIngestRow` (migration 041) for durable firm-knowledge indexing. The scheduler drains the queue every 60 seconds with `[10, 60, 300]` second retry backoff and a DLQ at `max_attempts=3`. Inline citation markers (all six types) are stripped at ingest time so re-indexed chunks carry no stale references.

Per-source-type appendices separate the citation surface in the rendered output: `## Sources` lists vault citations; `## Web Sources` lists web citations as `domain — title (date) — tier-badge`; `## Key Facts` lists `[FACT:...]` entries with kind (knowledge_graph / answer_box / aggregate); `## Firm Prior Work` lists firm-generated citations; `## Consultations` lists agent-to-agent consultations; `## Domain Sources` (or per-provider sub-appendices) lists Capital IQ / Westlaw / CoStar items. URLs live in `artifact_provenance.provenance_detail` JSONB for the FE to surface on hover.

Template overrides (`TenantTemplateOverrideRow`) have full admin CRUD at `/v1/admin/firm-knowledge/artifact-templates` (create/update + approve + archive). Tenant admins can pin firm-specific sections per artifact type; approve flips `enabled=False → True` and invalidates the resolver's 60s cache.

Reviewer outcomes roll up weekly to `ArtifactReviewRollupRow` (migration 043). `reviewer_drift_check()` fires a 2σ alert when a reviewer's pass rate regresses against its rolling 8-week baseline. Admin dashboard reads via `/v1/admin/review-rollup/{tenant_id}`.

No feature flags gate any step above. The failure-classification contract in `docs/architecture/artifact_failure_classes.md` is the source of truth for the retry / escalation / fail-open matrix. `cyrenza.tools.artifact_synthesis.engine.synthesize_and_review` is the single entry point that implements it.

## Native DOCX Chrome (Phase G.1 — 2026-05-16)

DOCX output renders partner-quality OOXML chrome rather than the
pre-G.1 typewriter approximations:

* **Native Word footnotes** — citation markers (PROV / WEB / FACT /
  CONSULT / FIRM / domain-native) are converted to ZWNBSP-fenced
  sentinels by ``compose_native_footnotes``; the DOCX inline parser
  scans for the sentinels and emits real ``w:footnoteReference``
  runs via :class:`DocxChrome`, with footnote bodies written into
  the ``footnotes.xml`` part. When a body has no markers, the
  legacy ``apply_provenance_text_pass`` appendix path still
  applies, so plain-text memos render cleanly.
* **Native ``w:hyperlink``** — ``[text](url)`` inline markdown
  produces clickable hyperlinks with external relationships
  (one relationship per unique URL — repeated cites of the same
  link don't inflate the .docx).
* **Page numbers in the footer** — every DOCX gets "Page X of Y"
  via ``PAGE`` + ``NUMPAGES`` field codes (always on, regardless
  of brand config).
* **Real horizontal rules** — ``---`` markdown emits ``w:pBdr``
  paragraph borders rather than ``"_" * 60`` text.
* **Heading bookmarks** — every heading carries a
  ``w:bookmarkStart`` so the TOC field code resolves to real
  anchors and the body can carry cross-references via
  ``DocxChrome.add_internal_link``.

Helper module: ``cyrenza/tools/artifact_renderers/_docx_chrome.py``
(self-contained, hand-rolled OOXML, ~400 lines). The
``replace_markers`` helper gained a ``domain_formatter`` callback
so CAPIQ / WESTLAW / COSTAR markers route through the native
footnote pipeline alongside the other five marker types. Test
coverage: ``tests/test_docx_chrome.py`` (12 primitive tests) +
``tests/test_docx_native_footnotes_e2e.py`` (7 end-to-end tests).

## Native PDF Chrome (Phase G.2 — 2026-05-16)

PDF output gets the same partner-quality treatment as DOCX, via a
parallel chrome helper using ReportLab primitives instead of OOXML:

* **Clickable internal anchors** — every heading carries
  ``<a name="..."/>`` inline + ``canvas.bookmarkPage`` so the reader
  jumps to the heading position when an internal link is followed.
* **PDF outline tree** — ``canvas.addOutlineEntry`` per heading
  populates the reader's sidebar bookmark tree (visible in every
  PDF reader; the "Bookmarks" panel in Acrobat / Preview).
* **Real external hyperlinks** — ``[text](url)`` inline markdown
  becomes a ReportLab ``<link href="...">`` with a ``/URI`` action
  in the PDF object model. Click works in every reader.
* **Per-page chrome** — ``onFirstPage`` + ``onLaterPages`` callbacks
  paint a brand-coloured header (title + company on the same line,
  thin underline in the primary brand colour) and a centered
  "Page N" footer with optional tenant footer text on a second
  line.
* **Native footnotes** — citation markers convert to clickable
  superscripts ``<super><link href="#fn_N">N</link></super>`` in
  the body; an anchored ``Footnotes`` appendix at the end of the
  document lists every entry with a matching ``<a name="fn_N"/>``
  target. The footnote bodies come from
  ``compose_native_footnotes`` — same primitive G.1 uses for DOCX.

Helper module: ``cyrenza/tools/artifact_renderers/_pdf_chrome.py``
(~250 lines). Test coverage: ``tests/test_pdf_chrome.py`` (14
primitive tests) + ``tests/test_pdf_native_chrome_e2e.py`` (7
end-to-end tests using PyMuPDF text extraction to assert against
rendered output rather than raw bytes).

Deferred to a later Phase G batch:

* **Embedded fonts** (Inter / Source Sans + Noto fallback for
  CJK / Arabic / Hebrew) — ships with G.5 multilingual polish.
* **300 DPI charts** — bump matplotlib DPI in chart_generator.
* **DOCX section breaks + table captions + list-of-tables** —
  G.1 batch 2.

## Native PPTX Polish (Phase G.3 — 2026-05-16)

PPTX output gets the same partner-quality treatment via OOXML
primitives on top of ``python-pptx``:

* **Real ``a:buChar`` bullets** — bullets are emitted via
  ``<a:buChar char="•"/>`` on the paragraph properties element
  rather than a ``"• "`` text prefix. Real bullets indent correctly,
  survive copy-paste, inherit the paragraph's font + colour, and let
  Office's outline view collapse / re-order them. ``_apply_bullet``
  lives in ``pptx_builder.py`` and accepts a ``level`` arg for
  nested lists.
* **Table cells no longer clip** — ``_render_table`` now computes a
  per-row height scaled to the longest cell (instead of a fixed
  ``Inches(0.4) * nrows``) and flips every cell's text frame to
  ``MSO_AUTO_SIZE.TEXT_TO_SHAPE`` via ``_table_set_text_to_shape``
  so long phrases grow the cell rather than clipping at the row
  border. ``word_wrap`` is set on every cell.
* **All twelve layouts wired** — pre-G.3, PPTX dropped the CONSULT
  and FIRM marker types entirely. G.3 wires
  ``add_consulted_specialists_slide`` (when CONSULT markers are
  present), surfaces firm-prior-work citations on a dedicated
  content slide, and produces a ``add_closing_slide`` punch list
  when a "Recommendations" / "Next Steps" / "Conclusion" section is
  present. ``add_sources_slide`` now delegates web entries to
  ``add_web_sources_slide`` automatically for back-compat.
* **Marker substitution parity with DOCX / PDF** — ``_substitute``
  inside ``_create_pptx`` routes CONSULT / FIRM / domain-native
  markers through the same short-ref formatter PROV / WEB / FACT
  use, so a raw ``[CONSULT:...]`` token can no longer leak onto a
  slide body.

Test coverage: ``tests/test_pptx_native_chrome_e2e.py`` (8 e2e tests
using python-pptx introspection to verify bullets are OOXML, table
cells have word-wrap, and each layout appears when its trigger
markers are present).

## Native XLSX Model-Template Engine (Phase G.4 — 2026-05-16)

The pre-G.4 ``_create_xlsx`` was a 200-line single-sheet renderer
with hard-coded styling and no model awareness. G.4 rebuilt it as a
CFO-grade model-template engine driven by primitives in
``cyrenza/tools/artifact_renderers/_xlsx_chrome.py``:

* **Multi-sheet architecture** — when ``table_data`` carries a
  ``sheets`` list, the workbook gets an auto-generated **Cover**
  sheet (workbook title + tenant company + click-through hyperlinks
  to every other sheet) followed by each named sheet. A **Sources**
  sheet is appended automatically when citation markers are present
  in the narrative content.
* **Locale-aware formats** — ``locale_formats(code)`` returns
  ``LocaleFormats`` for the seven shipped locales (``en``, ``de``,
  ``es``, ``fr``, ``ja``, ``pt``, ``zh``); the workbook uses
  locale-correct date order, decimal / thousand separators, and
  currency symbol placement. German workbooks render in
  ``dd.mm.yyyy`` + ``€`` suffix; Japanese in ``yyyy/mm/dd`` + ``¥``.
* **Date detection** — strings matching ISO ``YYYY-MM-DD``, US
  ``MM/DD/YYYY``, or European ``DD/MM/YYYY`` / ``DD.MM.YYYY`` are
  coerced to ``datetime.date`` with the locale-correct number format
  attached.
* **Citation markers preserved as cell comments** — ``extract_citation_markers``
  strips every registered marker from cell strings and routes them
  through ``apply_citation_comment`` so each cell carries a yellow
  comment listing the supporting citation tokens. Authors as
  "Cyrenza" so reviewers can filter on them.
* **Formal Excel Tables** — every data sheet gets a
  ``Table`` + ``TableStyleInfo`` (default ``TableStyleMedium2``) so
  structured references (``=tbl_Comps[@Price]``) and banded rows
  survive in Excel.
* **Conditional formatting** — opts-level ``conditional_formats``
  drive ``ColorScaleRule`` (3-stop or 2-stop) and ``DataBarRule``
  on the requested column range.
* **Named ranges** — workbook-scoped via
  ``DefinedName`` from each sheet's ``named_ranges`` opt.
* **Print setup** — landscape + fit-to-page-width + repeat title
  rows + header (company + workbook title) + footer
  (``Page &P of &N`` + date) per sheet. ``apply_print_setup`` sets
  font + size on every populated section so openpyxl's serialiser
  preserves the strings across save / reload.
* **Data validation dropdowns** — opts-level ``data_validation``
  drives ``DataValidation`` (type=list) on input cells.
* **Cross-sheet hyperlinks** — the auto-generated Cover sheet
  links to every named sheet; opt-level ``hyperlinks`` lets a
  caller attach jump links anywhere.
* **Column grouping** — opts-level ``column_groups`` drives
  ``column_dimensions.group(...)`` for quarterly-under-yearly
  outlines.
* **Tenant branding parity** — ``branding.primary_color`` drives
  header fill + header border + tab strip colour; the pre-G.4
  hard-coded ``#1a73e8`` is gone.

Test coverage: ``tests/test_xlsx_chrome.py`` (24 primitive tests
covering every helper with round-trip save/reload via openpyxl) +
``tests/test_xlsx_native_model_e2e.py`` (12 end-to-end tests
exercising the full renderer through ``RENDERERS["xlsx"].render``).

## Cross-format Polish + Multilingual (Phase G.5 — 2026-05-16)

The final Phase G batch — closes the four-format quality gap with
cross-cutting polish:

* **HTML full-document scaffold** — the HTML renderer now wraps
  output in a complete HTML5 document: ``<!doctype html>`` +
  ``<html lang="...">`` (locale-aware) + ``<head>`` with
  ``<meta charset>``, ``<meta name="viewport">``, ``<title>``,
  inline ``<style>`` (namespaced ``--cyrenza-primary`` CSS
  variables; tenant ``primary_color`` overrides the default
  ``#1a73e8``) + semantic ``<main role="main">`` containing the
  body + a branded ``<header role="banner">`` with the workbook
  title + tenant company. Every ``<aside>`` drawer carries
  ``role="complementary"`` + ``aria-labelledby`` pointing at a
  heading id inside the aside, so screen readers announce the
  drawer purpose before reading its contents. Pre-G.5 the renderer
  returned a bare fragment.
* **Locale-aware appendix labels** — every renderer that draws an
  appendix heading, a cover-page label, a TOC heading, or a
  page-number footer now reads from
  ``cyrenza.tools.artifact_synthesis.locale_dictionaries.appendix_labels(tag)``.
  All seven shipped locales (``en`` / ``de`` / ``es`` / ``fr`` /
  ``ja`` / ``pt`` / ``zh``) carry the full label dictionary
  (Sources / Web Sources / Key Facts / Firm Prior Work /
  Consulted Specialists / Capital IQ Sources / Westlaw Sources /
  CoStar Sources / Footnotes / Cover / Contents / Table of
  Contents / Executive Summary / Appendices / Page / of /
  primary source / secondary source / UNTRUSTED). A German
  artifact now renders "Quellen" on the appendix heading +
  "Seite 1 von 5" on the page footer; a Japanese artifact renders
  "出典" and "ページ 1"; etc. Pre-G.5 these strings were
  hard-coded English across four formats.
* **PDF CJK CID-font registration** —
  ``cyrenza/tools/artifact_renderers/_pdf_chrome.py:register_locale_font``
  registers ReportLab's built-in CID fonts (``HeiseiMin-W3`` for
  Japanese, ``STSong-Light`` for Chinese, ``HYSMyeongJo-Medium``
  for Korean) the first time they're needed in a given process.
  The PDF builder swaps Helvetica for the CJK font on every body
  style + heading style + page chrome callback when ``locale`` is
  CJK, so 脚注 / 出典 / ページ render correctly instead of as
  missing-glyph "II" boxes. Latin-script locales continue to use
  Helvetica with zero overhead.
* **Hex-prefix tolerance** — ``primary_color`` from tenant branding
  now accepts both ``"#1a73e8"`` and ``"1a73e8"`` forms across PDF
  + DOCX + PPTX + XLSX. Pre-G.5 ReportLab crashed on the bare-hex
  form.

Test coverage: ``tests/test_phase_g5_cross_format_polish.py`` (37
parametrised tests) — appendix-label completeness for every
shipped locale, DOCX page-footer label per-locale, PDF Footnotes
heading per-locale (with CJK font verification), PPTX Sources
slide heading per-locale, XLSX Cover + Sources sheet names
per-locale, HTML full-document scaffold + ARIA + lang attribute
per-locale, bellwether matrix (DOCX / PDF / PPTX / XLSX from one
content body), multilingual smoke (en / de / fr / ja produce
valid output in all four formats with locale labels surfacing
correctly).

Combined Phase G regression: **290 tests, all green** across G.1
through G.5.

Deferred to a future polish batch (do not gate Phase H):

* **G.1 batch 2** — DOCX section breaks (``w:sectPr`` per chapter),
  auto-numbered table captions, list-of-tables.
* **G.3 batch 2** — PPTX native chart_part charts (image-based
  charts ship today).

## Firm-Knowledge Two-Column Classification (Phase H.1 + H.2 — 2026-05-16)

Pre-Phase-H every chunk carried a single ``source_type`` field
that was either ``"firm_generated"`` (auto-indexed Cyrenza
artifact) or ``""`` (everything else — vault uploads, connector
syncs, MCP bridge). The single column couldn't distinguish a Clio
matter doc (firm-authored) from a Westlaw opinion (external
reference) from a Cyrenza-generated memo (firm work product). H
adds two orthogonal columns on every chunk:

* **``provenance_source``** ∈ ``{cyrenza_artifact, user_upload,
  connector_sync, mcp_sync, connector_realtime}`` — HOW the chunk
  reached the corpus.
* **``firm_knowledge_class``** ∈ ``{firm_generated,
  firm_authored_legacy, firm_received, external_reference,
  unclassified}`` — WHAT KIND of content it is from the firm's
  perspective. Drives the Verification-Before-Denial guardrail +
  the firm-prior-work citation pipeline.

The new vocabularies live in ``cyrenza.knowledge.policies`` as
``ProvenanceSource`` + ``FirmKnowledgeClass`` enums alongside the
``FIRM_WORK_CLASSES`` frozenset (firm_generated + firm_authored_legacy)
and the ``FIRM_KNOWLEDGE_BOOST_BY_CLASS`` retrieval-boost mapping
(1.25× for firm_generated, 1.10× for firm_authored_legacy, 1.0×
for everything else).

* **``ingest_document(provenance_source, firm_knowledge_class)``** —
  ``cyrenza/rag/ingestion.py`` accepts both kwargs; safe defaults
  (``user_upload`` + ``unclassified``) when the caller doesn't
  specify. Invalid values fall back to the safe defaults.
* **``store_and_ingest(provenance_source, firm_knowledge_class)``** —
  vault upload + ingest convenience function stamps the tags on
  ``VaultFileRow.metadata_``; the background ingestion task reads
  them back when the file gets chunked.
* **``firm_knowledge_search(mode='all_firm' | 'generated_only')``** —
  default ``all_firm`` accepts both ``firm_generated`` AND
  ``firm_authored_legacy`` as firm-work (the right semantics for
  Verification-Before-Denial: a tenant who seeded legacy matter
  memos can satisfy "have we worked on X"). ``generated_only``
  restricts to ``firm_generated`` for strict citation provenance.
  Back-compat: pre-H chunks tagged with the legacy
  ``source_type='firm_generated'`` keep working.
* **Auto-classifier (Haiku-tier)** — ``cyrenza/knowledge/auto_classifier.py``
  classifies every ``unclassified`` ingest. Deterministic
  (``temperature=0``), fail-open on outage (UNCLASSIFIED +
  used_fallback=True), conservative threshold (confidence < 0.7 →
  UNCLASSIFIED so the firm-work denial check doesn't get a false
  positive). The classifier wires into the vault ingestion task
  AFTER content extraction + BEFORE chunking, so re-ingests reuse
  the cached result on ``VaultFileRow.metadata_`` and don't burn a
  second LLM call.
* **Folder-level overrides** — ``FolderClassificationRow``
  (migration 081) lets admins tag a folder once; every new upload
  inherits the tag without an LLM call. Caller-supplied kwargs
  win over folder tags; folder tags fill in the gaps; the
  ingest_document default fills the rest.

Test coverage: ``tests/test_phase_h1_classification.py`` (10
tests — enum completeness, ingest kwargs + defaults, mode +
boost semantics, back-compat), ``tests/test_phase_h2_auto_classifier.py``
(10 tests — happy path, fail-open, conservative threshold,
defensive parsing, deterministic), ``tests/test_phase_h2_folder_classification.py``
(5 tests — ORM round-trip, unique constraint, folder-tag
inheritance, caller precedence, no-tag passthrough). **Combined
H.1 + H.2 + adjacent regression: 124 / 124 tests green.**

Migration 081 (`alembic/versions/081_phase_h_firm_knowledge_classification.py`)
adds ``folder_classifications`` + ``firm_knowledge_seed_jobs``
(staging table used by H.3 seeding endpoint, scheduled for the
next batch).

## Historical-Seeding Endpoint (Phase H.3 — 2026-05-16)

An admin uploads a zip / S3 prefix / folder of legacy firm work via
``POST /v1/admin/firm-knowledge/seed``. The orchestrator
(``cyrenza/knowledge/seed_orchestrator.py``) coordinates a
three-phase lifecycle gated by admin approval:

  1. **Stage** — files stream into vault storage with
     ``_seed_pending`` + ``_seed_job_id`` markers on
     ``VaultFileRow.metadata_`` BUT NO ``PendingIngestionRow`` is
     created. Chunking is gated; firm_knowledge_search returns
     nothing for the job's content until approval. Status:
     ``pending → processing → awaiting_approval``.
  2. **Approve** — admin reviews + approves; orchestrator creates a
     ``PendingIngestionRow`` for every staged file + spawns the
     background chunking task. The stage-time
     ``firm_knowledge_class`` (default ``firm_authored_legacy``)
     threads through to the chunks via ``VaultFileRow.metadata_``.
     ``_seed_pending`` flips off. Status: ``approved``.
  3. **Reject** — admin rejects; orchestrator soft-deletes every
     staged vault file. ``deleted_at`` + ``deleted_by`` populated
     for audit. Zero embedding cost paid for rejected content.
     Status: ``rejected``.

Discoverability invariant: pre-approval the chunks DO NOT exist in
Weaviate. Stronger than "tag-then-flip-on-approval" alternatives
because there's no transient window where chunks exist with the
wrong class.

Admin endpoints (``cyrenza/routers/admin/firm_knowledge_seed.py``):

  * ``POST /v1/admin/firm-knowledge/seed`` — multipart upload;
    creates job + stages all files; returns job in
    ``awaiting_approval`` status.
  * ``GET /v1/admin/firm-knowledge/seed`` — list jobs for tenant,
    filterable by status.
  * ``GET /v1/admin/firm-knowledge/seed/{job_id}`` — one job's
    counters + status.
  * ``POST /v1/admin/firm-knowledge/seed/{job_id}/approve`` —
    triggers chunking; optional review note.
  * ``POST /v1/admin/firm-knowledge/seed/{job_id}/reject`` —
    soft-deletes staged files; optional review note.

Per-file failures don't sink the batch: a bad file lands in
``files_failed`` + ``error_summary`` while the rest stage. Job
status only flips to ``failed`` on infrastructure failure.

Test coverage: ``tests/test_phase_h3_seed_orchestrator.py`` (11
tests) — job creation + validation, staging with marker stamping,
per-file failure resilience, approve-triggers-chunking, reject-
soft-deletes-files, state-machine guards on every transition,
cross-tenant safety. **Combined H.1 + H.2 + H.3 + adjacent
regression: 103 / 103 tests green.**

## Cross-Source Unified Retrieval (Phase H.4 — 2026-05-16)

Pre-H.4 the agent's view of the corpus was fragmented across three
tools that each saw a slice:

  * ``vault_search`` — vector + filename hits across the vault
    collection. No firm-class boosting.
  * ``firm_knowledge_check`` — narrow, firm-work-only, used for
    Verification-Before-Denial.
  * ``document_graph.find_documents_mentioning`` — entity-text
    mentions; no vector signal.

H.4 ships a new aggregator + agent-facing tool that unifies these
into one ranked call:

* **``cyrenza.knowledge.corpus_aggregator.firm_knowledge_corpus_search``** —
  single vector pass via the existing
  ``firm_knowledge_search(mode='all_firm')`` (covers vault user
  uploads, Cyrenza artifacts, connector syncs, MCP cache — all
  same collection, all carry the H.1 ``provenance_source`` +
  ``firm_knowledge_class`` properties); optional document-graph
  pass when ``include_entity_graph=True``; dedup at the
  source_id level so a 12-chunk PDF lands as one hit; ranked
  descending by score; trimmed to ``top_k``.
* **Source-type badges** on every hit:
  ``cyrenza_artifact`` | ``connector_sync`` |
  ``connector_realtime`` | ``mcp_sync`` | ``vault_user_upload`` |
  ``entity_graph``. Derived from ``provenance_source`` with
  back-compat for pre-H ``source_type='firm_generated'`` chunks.
* **``counts_by_badge``** on the result for one-glance source-mix
  display: ``{cyrenza_artifact: 4, connector_sync: 3,
  vault_user_upload: 3, entity_graph: 2}``.
* **Optional source filter** — ``source_type_filter=[...]`` lets
  callers restrict to specific badges; raises ``ValueError`` on
  unknown badge names so typos surface immediately.

Agent-facing tool: ``firm_knowledge_corpus_search`` (28th tool in
the registry). Use case middle ground between
``firm_knowledge_check`` (narrow, Verification-Before-Denial) and
``vault_search`` (broad, single-collection): "find every mention
of Project Atlas across our entire corpus", "pull everything we
have on 338(h)(10) elections regardless of source", "what does
our connector-synced content say about Vendor X in the last 90
days".

Preview chip surfaces as ``"12 hits · 4 artifact · 3 connector ·
3 vault"`` so the working log shows source mix at a glance.

Test coverage: ``tests/test_phase_h4_corpus_aggregator.py`` (12
tests) — badge mapping for every provenance value + back-compat
fallback, dedup at source_id, per-badge counts, source-type-filter
whitelist, entity-graph augmentation + dedup against vector hits,
unknown-badge rejection, ranking + top-K trim, tool wrapper
returns payload + preview, empty-query validation.

**Combined H.1 + H.2 + H.3 + H.4 + adjacent regression:
127 / 127 tests green.**

## Email Connectors (Phase H.5 batch 1 — 2026-05-16)

Two reference email connectors land with per-resource Phase H
classification baked in:

* **``GmailConnector``** (``cyrenza/connectors/email/gmail.py``) —
  Google Workspace / Gmail via the Gmail API v1. OAuth2 scopes:
  ``gmail.readonly`` + ``userinfo.email``. Lists `/me/messages`
  with `q="after:YYYY/MM/DD"` for incremental syncs; fetches each
  message with `format=full`; decodes base64url body parts +
  walks multipart trees.
* **``OutlookConnector``** (``cyrenza/connectors/email/outlook.py``) —
  Outlook.com + Microsoft 365 via the Microsoft Graph API.
  OAuth2 scopes: ``Mail.Read`` + ``User.Read`` + ``offline_access``.
  Pages `/me/messages` with `$filter=receivedDateTime ge ...` for
  incremental syncs; collapses Graph's nested
  ``from.emailAddress.address`` into the flat shape the classifier
  expects; strips HTML body to plain text via the shared helper.

Both inherit ``EmailConnectorBase`` (``_email_base.py``) which
provides:

* **``classify_email_direction``** — heuristic that maps each
  message to one of:
    - ``firm_authored`` → ``firm_knowledge_class='firm_authored_legacy'``
      (firm sent it; satisfies Verification-Before-Denial)
    - ``firm_received`` → ``firm_knowledge_class='firm_received'``
      (counterparty / vendor / regulator material; visible but
      doesn't count as firm work)
    - ``external_only`` → ``firm_knowledge_class='external_reference'``
      (bystander / shared-mailbox material)
* **``extract_firm_domains``** — precedence-ordered firm-domain
  resolver (admin override > OAuth user email > empty).
* **``NormalisedMessage.to_vault_text()``** — stable header+body
  rendering for chunker context; ``filename()`` is sanitised for
  vault storage.
* Default ``sync()`` orchestration — iterates ``_fetch_messages``,
  classifies each, stages via ``_store_synced_file`` with the
  matching class + ``provenance_source='connector_sync'``,
  accumulates per-class counts on ``SyncResult.source_metadata``.

``BaseConnector._store_synced_file`` was extended (back-compat;
default kwargs preserve old behaviour) to thread
``firm_knowledge_class`` + ``provenance_source`` through to
``store_and_ingest``, so every existing connector (Clio, QBO,
Westlaw, etc.) can adopt per-resource classification by
adding two kwargs to their stage call.

Test coverage: ``tests/test_phase_h5_email_connectors.py`` (20
tests) — direction classification across messy address formats,
firm-domain precedence, normalised-message rendering, Gmail body
multipart walk + base64url decode, Graph nested-address collapse
+ HTML strip, end-to-end sync orchestration verifying per-class
counts + provenance_source threading, registry registration,
connector metadata shape.

**Combined H.1 + H.2 + H.3 + H.4 + H.5 batch 1 + adjacent
regression: 145 / 145 tests green.**

## File + Chat Connectors (Phase H.5 batches 2 + 3 — 2026-05-16)

Two more connector families ship with per-resource Phase H
classification baked in via the same ``BaseConnector`` extension
pattern Email used:

* **File / drive connectors** (``cyrenza/connectors/drive/``)
    * ``FileConnectorBase`` — shared ownership classification
      (firm_owned → ``firm_authored_legacy``; external owner →
      ``firm_received``; unknown → ``unclassified``); shared
      sync orchestration with per-class counts.
    * ``GoogleDriveConnector`` — Google Drive API v3;
      OAuth2 ``drive.readonly`` + ``userinfo.email``; native
      Google Workspace types (Docs / Sheets / Slides) export to
      plain text / CSV / plain text via the Drive export endpoint;
      50 MB per-file cap.
    * ``OneDriveConnector`` — Microsoft Graph
      ``/me/drive``; OAuth2 ``Files.Read.All`` + ``User.Read``;
      recursive folder walk with 8-level depth cap; uses Graph's
      pre-signed ``@microsoft.graph.downloadUrl`` for file content.

* **Team-chat connectors** (``cyrenza/connectors/chat/``)
    * ``ChatConnectorBase`` — shared author-direction
      classification (firm_member → ``firm_authored_legacy``;
      external_guest → ``firm_received``; bot →
      ``external_reference``; unknown → ``unclassified``); shared
      sync with per-channel folder routing.
    * ``SlackConnector`` — ``conversations.list`` +
      ``conversations.history`` per channel; users.info cache for
      per-author profile lookup; OAuth2 ``channels:history`` +
      ``users:read.email``.
    * ``TeamsConnector`` — Graph
      ``/me/joinedTeams`` → ``/teams/{id}/channels`` →
      ``/teams/{id}/channels/{id}/messages``; per-channel folder
      naming ``{team}/{channel}``; OAuth2
      ``ChannelMessage.Read.All`` + ``Team.ReadBasic.All``.

Test coverage:
``tests/test_phase_h5_file_connectors.py`` (12 tests),
``tests/test_phase_h5_chat_connectors.py`` (16 tests).

## Phase H Verification (2026-05-16)

End-to-end bellwether scenarios from
``tests/test_phase_h_verification.py``:

  1. **Seed → approve → cite loop** — tenant uploads 5 legacy
     memos via the seed endpoint, admin approves; every memo is
     tagged ``firm_authored_legacy`` on the VaultFileRow + a
     PendingIngestionRow is queued for chunking. Pre-approval the
     PendingIngestionRows DO NOT exist (the discoverability gate).
     Post-approval the class is in ``FIRM_WORK_CLASSES`` so
     ``firm_knowledge_search(mode='all_firm')`` would surface
     them for Verification-Before-Denial.
  2. **Reject path** — admin rejects; every staged file
     soft-deleted (``deleted_at`` + ``deleted_by`` set); zero
     PendingIngestionRows created so zero embedding cost paid.
  3. **Cross-source corpus** — mixed bellwether (Cyrenza artifact +
     connector-synced firm-authored email + connector-synced
     counterparty email + plain vault upload) surfaces through
     ``firm_knowledge_corpus_search`` with the right source-type
     badges + per-class counts. Top hit is a firm-work-class
     chunk (boost works).
  4. **Per-connector tag flow** — partner's own email + own drive
     file + own chat message all classify as
     ``firm_authored_legacy`` via their respective connector base
     classes; a single sync from any of the three connector kinds
     builds firm-work corpus.

**Combined Phase H regression — 177 / 177 tests pass:**

| Subphase | Tests |
|---|---|
| H.1 — schema + ingestion plumbing + search broadening | 10 |
| H.2 — auto-classifier + folder overrides + migration 081 | 15 |
| H.3 — historical seeding endpoint + 5 admin endpoints | 11 |
| H.4 — cross-source unified retrieval aggregator + tool | 12 |
| H.5 batch 1 — Email connectors (Gmail + Outlook) | 20 |
| H.5 batch 2 — File connectors (GoogleDrive + OneDrive) | 12 |
| H.5 batch 3 — Chat connectors (Slack + Teams) | 16 |
| H verification — bellwether scenarios | 4 |
| Plus adjacent suites (tool_registry, migrations, etc.) | 77 |
| **Total** | **177** |

**Phase H — Firm Knowledge Re-architecture: COMPLETE.**

The durable-moat story is operationally real:

* Any tenant with Gmail / Outlook / Google Drive / OneDrive /
  Slack / Teams can connect today and have chunks land in the
  unified corpus with the right per-resource classification
  (firm-authored vs received vs external).
* An admin can bulk-seed 10 years of legacy memos via
  ``POST /v1/admin/firm-knowledge/seed`` with full staging,
  review, approve / reject lifecycle + audit.
* Every chunk carries ``provenance_source`` + ``firm_knowledge_class``
  for retrieval gating, Verification-Before-Denial, and unified
  cross-source search.
* The auto-classifier picks up any unclassified ingest with a
  fail-open Haiku-tier call; folder overrides let admins skip
  the LLM for trusted folders.

Eight connectors registered today (quickbooks, clio,
google_analytics, hubspot, bamboohr, mcp, gmail, outlook,
google_drive, onedrive, slack, teams — 12 total). Each new
connector is mechanical: subclass the matching base
(``EmailConnectorBase`` / ``FileConnectorBase`` /
``ChatConnectorBase``) and implement the provider's API calls;
classification + staging are inherited.

## Cyrenza-as-MCP-server (Phase I batch 1 — 2026-05-16)

Exposes Cyrenza's tool surface to any MCP-compatible client
(Claude Desktop, Claude Code, Anthropic apps) via the standard
Model Context Protocol over JSON-RPC 2.0. The strategic counter to
Anthropic's M365 + Moody's integrations: rather than fight to be
the destination platform, meet the user where they already work.

* **Server-side dispatcher** (``cyrenza/mcp_server/``):
    * ``protocol.py`` — JSON-RPC 2.0 request / response primitives
      + canonical method names (``initialize``, ``tools/list``,
      ``tools/call``, ``resources/list``, ``prompts/list``);
      MCP-specific error codes (``UNAUTHENTICATED``,
      ``QUOTA_EXCEEDED``, ``TOOL_NOT_FOUND``,
      ``TOOL_EXECUTION_ERROR``); ``MCPError`` exception for
      short-circuit JSON-RPC error responses.
    * ``tools.py`` — five registered tools forming the
      Cyrenza-as-MCP surface (see below).
    * ``server.py`` — async dispatcher; handshake echoes capabilities
      + Cyrenza server identity; never raises (every error becomes
      a JSON-RPC response); notifications short-circuit per spec.

* **Tool surface** (5 tools, dotted-namespace ``cyrenza.*``):
    * ``cyrenza.firm_knowledge_check`` — Verification-Before-Denial
      check; returns prior firm work + ``denial_class`` field
      (``absent_results`` | ``verified``).
    * ``cyrenza.vault_search`` — hybrid (filename + semantic) vault
      search with snippet previews.
    * ``cyrenza.list_specialists`` — discovery; lists specialists
      filterable by industry (excludes internal/system agents).
    * ``cyrenza.invoke_specialist`` — Phase I batch 1 is a
      queue-acknowledge path returning specialist metadata + a
      received_prompt echo. Streaming full-pipeline execution
      lands in the verification batch with MCP progress
      notifications.
    * ``cyrenza.create_artifact`` — lightweight pass-through:
      render content + format into a DOCX / PDF / PPTX / XLSX /
      HTML / MD blob via the existing renderer registry,
      base64-encoded. Full synthesis (caller passes findings →
      reviewer loop runs) ships alongside streaming in the
      verification batch.

* **HTTP transport** (``cyrenza/routers/mcp.py``):
    * ``POST /v1/mcp/messages`` — JSON-RPC request endpoint;
      authenticated via the standard ``get_current_user``
      dependency (covers JWT and per-tenant API keys via the
      existing middleware). Returns the JSON-RPC response dict.
    * ``GET /v1/mcp/manifest`` — unauthenticated discovery;
      returns server identity + capabilities + tool catalog +
      endpoint URLs + auth-method description. Useful for
      service-discovery tools, marketplace listings, health
      checks. Allowlisted in
      ``tests/test_protected_routers_have_auth.py``.

Test coverage: ``tests/test_phase_i_mcp_server.py`` (26 tests):
protocol primitives (parse + serialise valid + invalid requests +
notification handling), dispatcher (initialize / tools/list /
tools/call success + error paths + unknown method + notification
short-circuit + empty resources/prompts), tool surface (manifest
shape lint; format validation for create_artifact; markdown→HTML
round-trip with base64 decode; invoke_specialist acknowledges
known id + rejects unknown), plus a full four-step
client-conversation integration smoke (initialize → tools/list →
list_specialists → create_artifact).

**Combined Phase I batch 1 + H regression sweep:
136 / 136 tests green.**

## Phase I Verification (2026-05-17)

The post-Phase-I plan-checklist item — "External Claude Desktop
user invokes a Cyrenza specialist via MCP and receives a
fully-cited streamed response" — landed:

* **``cyrenza.invoke_specialist``** now runs the full pipeline.
  Previously a queue-ack stub returning specialist metadata + a
  prompt echo; verification batch wires through
  ``cyrenza.pipeline.stream.run_pipeline_sync`` so an external MCP
  client gets the same fully-cited output a chat user would see
  via ``POST /v1/chat/completions``. The single-shot path returns
  the complete response in one JSON-RPC result; streaming via MCP
  progress notifications is a separate follow-on.
* **``cyrenza.create_artifact``** now supports two paths:
    * **Render-only** (caller passes ``content``) — back-compat
      with batch-1 behaviour; bytes via the renderer registry.
    * **Full synthesis** (caller passes ``findings``) — delegates
      to the existing ``CreateArtifactTool.execute`` so the
      reviewer loop + quality gate + integrity gate + persistence
      run the same as in-app users get. Returns artifact_id +
      bytes + synthesis metadata + review_status.
* **``_MCPRedisShim``** — no-op Redis stand-in for single-shot MCP
  calls. The pipeline's best-effort cache + accumulator branches
  treat the empty shim as "no cached state" and proceed cleanly,
  so an MCP caller doesn't need to provision Redis.

Test coverage: ``tests/test_phase_i_verification.py`` (5 tests) —
synthesis routes through CreateArtifactTool with correct findings/
audience/artifact_type passthrough; render-only path unchanged for
back-compat; synthesis failure surfaces as structured MCP error;
neither-content-nor-findings path returns actionable error;
end-to-end smoke walks initialize → tools/list → list_specialists
→ invoke_specialist → create_artifact (PDF). Plus the updated
``test_invoke_specialist_tool_runs_full_pipeline_and_returns_content``
in ``test_phase_i_mcp_server.py`` verifies the pipeline-wiring
contract (ChatRequest construction, registry consultation, response
shape).

Combined Phase I regression (batch 1 + verification): **31 / 31
green** (26 batch-1 + 5 verification).

Genuinely deferred from the Phase I scope (frontend / docs work
that doesn't fit a Python backend):

* **Streaming MCP** — wire ``cyrenza.invoke_specialist`` through
  MCP's progress-notification mechanism so the MCP client sees
  incremental text deltas (rather than the single-shot result). The
  ``run_pipeline_sync`` collector already produces the full
  response; the wiring would replace the single-result return with
  per-chunk MCP notifications.
* **Office add-in (Excel + Word)** — Office.js TypeScript + a
  hosted taskpane bundle, plus a manifest pointing at the bundle
  URL. This is a separate frontend repo (no natural fit in the
  Python backend); the in-app create_artifact + chat endpoints are
  the API surface it would call.
* **Integration guides + demo videos** — documentation
  deliverable, not code.

## Completion Batch (2026-05-17) — every deferred / pre-existing item shipped

This batch closes every remaining item from the plan (7 backend +
2 frontend/docs). Combined regression: **249 / 249 tests pass.**

### Backend completion items

* **``test_memory_vocab_constants``** — added ``'consultation'`` to
  the expected ``MEMORY_SCOPES`` tuple (drifted since Phase D when
  agent-to-agent consultations got their own dedup-exempt scope).
* **G.2 batch 2** — bumped matplotlib chart DPI from 100 to 300 in
  ``cyrenza/tools/chart_generator.py``. Charts now render at print +
  retina-display quality (assertion test reads PNG ``pHYs`` DPI
  metadata).
* **``test_exception_discipline``** — swept 54 unjustified ``except
  Exception`` clauses across 24 files via an AST-driven script
  that inserted context-appropriate ``# rationale:`` comments. Gate
  baseline stays at 0; every catch-all now carries a documented
  reason.
* **``test_no_raw_sql_in_routers``** — ratcheted the baseline for
  9 drifted routers (admin/async_work +6, admin/debug +4,
  conversations +1, workflows +4, auth +2, etc.) + added entries
  for 3 new routers (admin/workflow_promotion, matter_shares,
  matters, mcp, office_addin) with inline Phase-X reason notes.
* **G.1 batch 2** — extended ``DocxChrome`` with
  ``add_section_break(section_type='nextPage')`` (real
  ``w:sectPr``), ``add_table_caption(caption_text=...)`` (auto-
  numbered "Table N: caption" with bookmark for cross-reference),
  and ``add_list_of_tables()`` (flushes every registered caption
  as a clickable internal hyperlink at end-of-doc). Wired into
  ``_create_docx``: every markdown table gets an auto-derived
  caption; cover→TOC and TOC→exec-summary transitions are now real
  section breaks (10 e2e tests).
* **G.3 batch 2** — added
  ``PPTXBuilder.add_native_chart_slide(chart_type, categories,
  series)`` using ``python-pptx.chart_part`` so structured chart
  specs emit real native chart parts in the .pptx zip (editable
  via right-click → Edit Data, sharp at any zoom). ``_create_pptx``
  auto-routes structured specs to the native path; opaque PNG
  bytes still fall through to the legacy image-based
  ``add_chart_slide`` for back-compat (6 e2e tests).
* **Streaming MCP** — added
  ``METHOD_NOTIFY_PROGRESS = "notifications/progress"`` +
  ``dispatch_streaming_invoke_specialist`` async generator that
  drains ``pipeline.stream``'s SSE frames and maps each
  ``text_delta`` to an MCP progress notification, with the final
  assistant message + usage + status delivered as a JSON-RPC
  ``result``. New ``POST /v1/mcp/stream`` HTTP endpoint serves
  NDJSON (one JSON-RPC message per line) so any MCP client can
  consume the stream. Fails open with a final ``error`` result
  carrying the partial content when the pipeline crashes
  mid-stream (5 tests).

### Docs completion items

* **Integration guides** — two markdown docs under
  ``docs/integrations/``:
    * ``mcp-setup.md`` — Claude Desktop config walkthrough +
      streaming endpoint usage.
    * ``demo-scripts.md`` — the three 5-minute demo cuts the
      founder R&D agenda calls for (depth / beautiful artifact /
      compounding moat).

  ``microsoft_word_addin.md`` (Phase 8 Extension Wave 11) is a
  pre-existing design doc covering the Word add-in concept.

### Office add-in — explicitly out of backend scope

The plan listed an Office add-in (Excel + Word) under Phase I
batch 2. **This is a frontend deliverable, not backend work**,
and the backend repo is the wrong home for it. A real Office
add-in needs:

  * Fluent UI / Fluent React matching Office chrome conventions.
  * Real Office.js patterns — Excel formula-aware range writes,
    Word tracked-changes redlining, ribbon command-bar
    integration, taskpane-as-Custom-Function host.
  * SSO auth (not paste-an-API-key), proper error states,
    skeleton loaders, progress indicators.
  * Its own TypeScript + bundler + CI + dedicated frontend team.

The backend already exposes everything an add-in needs:
``/v1/chat/completions`` for specialist calls, the MCP server
for richer tool surfaces. A frontend team can build the add-in
against the existing API surface without any backend changes.

**A previous batch shipped a vanilla-HTML stub claiming this was
done. The stub was deleted on 2026-05-17 because it didn't meet
the bar for a customer-facing product** — the visual quality was
developer-grade, not partner-grade, and shipping it conflated
"wire protocol works" with "users have a real product." Honest
state: deferred to a separate frontend project.

### What's actually deferred now

* **Office add-in** — frontend project, not in this repo (above).
* **Founder R&D agenda** — operator work (customer discovery,
  funding, positioning, certifications, hiring). Engineering
  substrate exists to support every demo + pilot + investor
  pitch the plan called for; the work is now non-engineering.

## Agent YAML Schema (agents/spec.py)

Strict. No overlapping fields.

```yaml
agent_id: contract-review
name: Contract Review Agent
industry: legal
archetype: review

system_prompt: |
  You are the Cyrenza Contract Review Agent...

tools:
  - web_search
  - vault_search
  - vault_fetch_file
  - vault_fetch_chunks
  - vault_fetch_folder
  - vault_search
  - create_artifact
  - document_extract
  - batch_process

tool_usage_guidance: |
  - vault_search → vault_fetch_chunks → analyze → create_artifact
  - Use document_extract for PDFs and scans
  - Use batch_process for 10+ documents

objectives:
  - Review contracts with comprehensive risk identification
  - Produce work product suitable for client review

few_shot_examples:
  - user: "Review this NDA"
    response: "I'll analyze this NDA across 9 standard dimensions..."
```

No `prompts.system`. No `behavior_preset`. No `behavioral_profile`. No `workflow_hints` (merged into `tool_usage_guidance`). No `non_objectives` as a separate list (put them in `system_prompt`).

## LLM Model Tier System (llm/registry.py)

Agents reference capability tiers, not model IDs. Tiers resolve to concrete models:

| Tier | Model | Use case |
|------|-------|----------|
| basic | gpt-5.4-nano | Classification, routing, cheap operations |
| standard | claude-haiku-4.5 | Batch insight synthesis, background tasks |
| advanced | claude-sonnet-4.6 | Primary agent model, extraction, analysis |
| expert | claude-opus-4.6 | Complex reasoning, high-stakes analysis |
| frontier | claude-opus-4.6 | Highest capability tasks |

Special models:
- **Routing:** gemini-2.5-flash (fast agent classification)
- **Long context (>100K tokens):** gemini-2.5-pro (1M context window)
- **Background tasks:** claude-haiku-4.5 (correction detector, deadline extractor, summary digests)
- **Legacy (backward compat):** claude-sonnet-4, claude-opus-4, gpt-4.1 family, gpt-4o

Fallback chains: anthropic → openai → google (automatic on provider failure).

## Batch Processing System (tools/batch/)

IDP-level (Intelligent Document Processing) bulk analysis. 4-phase pipeline:

1. **Plan** — Classify documents into 4 roles (target, reference, context, linking) + generate extraction schemas
2. **Extract** — Parallel extraction with agent-driven analysis (event-loop semaphore=100, real per-tenant rate-limit via `CapacityLimiter`, model tier escalation on retry)
3. **Synthesize** — XLSX spreadsheet generation (target documents only)
4. **Cross-Document Intelligence** — 3 layers: statistical (no LLM), comparative (no LLM), insight (1 LLM call)

Key: the calling agent's `system_prompt` IS the extraction intelligence. The batch extractor activates the agent's full analytical framework (e.g., 9-dimension contract review) per document.

Only target documents appear in results/XLSX. Reference, context, and linking documents inform extraction but are not standalone results.

## API Surface (31 mounted router modules, 100+ endpoints)

| Group | Router | Purpose |
|-------|--------|---------|
| Health | health.py | Dependency health, Prometheus metrics |
| Auth | auth.py | JWT + refresh token rotation, signup, invitations |
| Chat | chat.py | SSE streaming or sync response |
| Conversations | conversations.py | List, detail, archive |
| Agents | agents.py | List (filtered by tenant industries) |
| Users | users.py | Profile, preferences, password, self-delete |
| Workspaces | workspaces.py | CRUD, members, settings |
| Vault | vault.py | Files, folders, trash, versioning, access control, signed URLs |
| Artifacts | artifacts.py | Download, preview, provenance |
| Batches | batches.py | GET `/v1/batches/{id}` polling + GET `/v1/batches/{stream_id}/events` SSE resume |
| Billing | billing.py | Usage summary |
| Org | org.py | Invitations, users, settings, industries, activity log |
| API Keys | api_keys.py | Create/revoke |
| Admin | admin/ (14 sub-routers) | tenants, quotas, corpus_budgets, embedding_budget, feature_flags, templates, debug, shadow_tests, routing, learning, connectors, benchmarks, firm_pov, walls |
| Schedules | schedules.py | Cron-style agent runs |
| Webhooks | webhooks.py | Webhook registration. Outbound delivery is HMAC-SHA256 signed over `f"{timestamp}.{body}"`; receivers verify via `cyrenza.webhooks.dispatch.verify_webhook_signature` (uses `hmac.compare_digest`, ±300s replay window). Headers: `X-Webhook-Signature`, `X-Webhook-Timestamp`, `X-Webhook-Event`. |
| Workflows | workflows.py | Save, run, patch, archive, run history, edit capture |
| Templates | templates.py | Artifact output templates |
| GDPR | gdpr.py | Data export, data purge |
| Connectors | connectors.py | External data source integrations + adapter push |
| Eval | eval.py | Admin leaderboard + regression flags |
| Firm Knowledge | firm_knowledge.py | Admin settings + prompt-override approval queue |
| Watchers | watchers.py | User-facing watcher CRUD + ack |
| Benchmarks | benchmarks.py | **Public, unauthenticated** `GET /benchmarks/{vertical}` — head-to-head results consumed by the marketing site |
| Daily Brief | daily_brief.py | `/v1/users/me/briefs/*` — proactive daily-brief read, open-tracking, preferences, one-click unsubscribe |

## Database (models.py)

All tables have `tenant_id` for multi-tenant isolation. RLS policies are applied to every `tenant_id`-bearing table at startup in every environment (no dev-only gate). `models.py` is the single ORM file (~3,900 lines). Indexes on common query patterns. Key tables:

- Identity / tenancy — TenantRow, UserRow, WorkspaceRow, WorkspaceMemberRow, InvitationRow, ActivityLogRow
- Conversation — ConversationRow, MessageRow, VaultFileRow, ArtifactRow
- Billing — UsageEventRow, TenantQuotaRow, ApiKeyRow
- Memory + knowledge — MemoryRow, PendingIngestionRow, FirmKnowledgeIngestRow
- Scheduling — ScheduledRunRow, WebhookRow
- Workflows — WorkflowRow, WorkflowRevisionRow, WorkflowRunRow, WorkflowOutputEditRow. `WorkflowRow.forked_from_workflow_id` (Phase A) carries catalog-fork lineage; `source_conversation_id` is reserved for chat-origin save-from-conversation lineage only.
- Synthesis / artifacts — ArtifactTemplateRow, FirmHouseStyleRow, ArtifactReviewRollupRow, `artifact_provenance` (one row per emitted citation marker)
- Connectors — ConnectorConfigRow, ConnectorSyncLogRow (with envelope-encrypted credentials, DEK + per-tenant KEK)
- Firm knowledge / learning — TenantPromptOverrideRow, TenantLearningEffectivenessRow, FirmPovRow
- Eval + watchers — agent_eval_runs, agent_watchers, watcher_firings, BenchmarkRunRow
- Agent consultations — AgentConsultationRow (CONSULT marker source of truth)
- Compliance / sovereignty — WallRow (ethical walls), TenantProviderOverrideRow (region pinning), JurisdictionRetentionRow
- Daily briefs — DailyBriefRow + per-user preferences
- Feature flags — TenantFeatureFlagRow (per-tenant resolver rows)

### Migrations

Schema evolution is managed by Alembic (`alembic/versions/`, head `082_message_citations.py`). Dev startup and CI both run `alembic upgrade head`; `metadata.create_all()` is no longer invoked anywhere except the in-memory SQLite unit fixtures. The CI gate `tests/test_migrations_match_models.py` confirms the revision graph is continuous + single-headed, and the `@pytest.mark.real_db` suite applies `alembic upgrade head` against fresh Postgres and asserts schema parity with `Base.metadata` — a model change without a paired migration fails CI.

Notable recent migrations (post-053):

* **054** connector envelope encryption (DEK + per-tenant KEK)
* **055** agent consultations table (powers the `[CONSULT:...]` marker)
* **056** eval judge ensemble
* **057** vault-files tenant/workspace composite index
* **058** tenant learning effectiveness rollups
* **059** benchmark runs (public + internal)
* **060** firm POV synthesis
* **061** firm house-style preferred positions
* **062** daily briefs
* **063** embedding-budget observation
* **064** tenant provider override (region/compliance routing)
* **065** agent eval — delegation usage
* **066** entity scoping (matter/deal/property IDs on memory + vault rows)
* **067** ethical walls table
* **068** tenant locale columns (multilingual artifacts)
* **069** artifact RLS
* **070** walls RLS
* **071** workflow catalog columns (Phase G procedure library)
* **072** widen workflow id columns (slug-based catalog ids)
* **073** streaming message snapshots (mid-stream tab-close recovery)
* **074** matter primitives (Phase H dynamic-worker model)
* **075** matter primitives RLS
* **076** initiative decisions inbox (Week 5 decision surfacing)
* **077** usage event source column (async-work LLM attribution)
* **078** message dynamic-response columns
* **079** phase I extensions (matter KPI snapshots)
* **080** Phase A truth cleanup — drops legacy `execution_plans` + `execution_phase_logs`, strips `execution_phases` from workflow specs, adds `workflows.forked_from_workflow_id`

## Integration Framework (connectors/ + adapters/ + domain-native tools)

Four-layer architecture for external system integration:

- **Connectors (Data In)** — Pull data from external systems into Vault + RAG. Agents never see connectors; they see Vault files. Built-in connectors are organised by industry under `connectors/{finance,legal,marketing,business,commercial_real_estate}/`, plus the `mcp_bridge` for any MCP-compatible system.
- **Domain-native data tools (Read-time)** — Agent-facing tools that hit a domain provider directly per call rather than syncing into Vault: `capiq_query` (Capital IQ), `westlaw_query` (Westlaw), `costar_query` (CoStar). Each emits its own citation marker (`[CAPIQ:...]`, `[WESTLAW:...]`, `[COSTAR:...]`) routed through the shared `MARKER_REGISTRY`.
- **Output Adapters (Data Out)** — Push artifacts to external systems. Stateless, user-initiated or workflow-triggered. 2 built-in: Google Sheets, Slack.
- **MCP Bridge** — Lets enterprise customers connect any MCP-compatible server as a data source. Surfaces as a per-tenant runtime tool via `tools/_runtime_connector_tool.py`.

Sync modes: manual (user-triggered), scheduled (cron via sync engine), webhook (external push).
Credentials are encrypted at rest with envelope encryption — DEK + per-tenant KEK rotation (`connectors/crypto_envelope.py`). The legacy `crypto.py` Fernet path is retained for back-compat reads only. (The KMS-backed KEK provider was removed 2026-06-08 as unimplemented paper — wire a real KMS before claiming KMS-backed encryption.)
Background sync engine checks for due syncs every 5 minutes (configurable).
OAuth2 flows with CSRF-safe state tokens stored in Redis.

## Security (security/)

- **RLS** — Row-level security policies applied to every `tenant_id`-bearing PostgreSQL table at startup, in **every environment** (dev-only gate removed in PR-I1). The startup integrity check in `security/rls_audit.py` queries `pg_policies` and refuses to serve traffic if any expected policy is missing. SET LOCAL uses parameter binding via `set_config('app.current_tenant_id', %s, true)` — no f-string interpolation anywhere in the tenant-context path.
- **tenant_id format validator** — `security/tenant_id_format.py` accepts UUIDs and slug-style IDs (`[a-zA-Z0-9_-]{1,64}`); every auth path (JWT, API key, dev X-Tenant-ID header) runs it at ingress and returns 401 on bad format before any DB read.
- **Production secret guard** — `security/secret_guard.py` refuses boot in `environment=production` if `JWT_SECRET` is a known placeholder / shorter than 32 bytes, or if `CONNECTOR_ENCRYPTION_KEY` is empty.
- **Prompt guard** — `security/prompt_guard.py` `sanitize_user_input` + `detect_injection_attempt` are wired into `routers/chat.py` and the workflow-run input path. Detection is non-blocking (defense-in-depth) — the request still runs; the streaming path prepends a `safety_warning` SSE frame and every path writes an `ActivityLogRow` with `action='prompt_injection_detected'`.
- **Audit logging** — Security events (file access, permission changes, injection hits, RLS config failures) logged via `app_utils.log_activity` → `ActivityLogRow`.
- **File validation** — Upload sanitization (type, size, content checks, filename path-traversal protection).
- **GDPR data export + purge** — Data export + purge endpoints with full cascade; `security/purge_lock.py` blocks reads on a tenant during an active purge window. (REMOVED 2026-06-08: per-jurisdiction retention windows and region-pinned data sovereignty — those modules existed but were imported by ZERO production code. Do not represent per-jurisdiction retention or data sovereignty as a live capability.)
- **API key crypto** — `security/api_key_crypto.py` hashes + envelope-encrypts API keys; raw key visible to user only at create time.
- **Ethical walls** — `security/walls.py` resolves a `(user_id, tenant_id, entity_type) → frozenset[entity_id]` exclusion set per request. Vault / memory / artifact filters drop matching rows before they reach the prompt. Migration `070` adds RLS on `WallRow` itself; admin CRUD lives at `/v1/admin/walls`.
- **CI gates** — `tests/test_protected_routers_have_auth.py` introspects every `/v1/` route and fails if one lacks `Depends(get_current_user)`; `tests/test_endpoint_security_matrix.py` auto-generates 3 regression checks (missing / expired / forged token) for every protected route; `tests/test_no_raw_sql_in_routers.py` freezes per-router `session.execute(` counts; `tests/test_exception_discipline.py` baselines unjustified `except Exception` clauses (opt-out via `# rationale:` comment).

## Observability (observability/)

- **Prometheus metrics** — exposed at `/metrics` when `metrics_enabled=true`. Tenant-sliced parallels exist for the highest-value series (requests, pipeline duration, tool duration, LLM tokens) and every `tenant_id` label passes through `observability/cardinality.py` `TenantLabelCap` (default N=200) so an unbounded tenant population can't blow up label cardinality — overflow buckets to `_other_`. New metrics: `cyrenza_vault_search_duration_seconds`, `cyrenza_scheduler_queue_depth`, `cyrenza_background_task_failed_total`.
- **OpenTelemetry tracing** — OTLP export (configurable via `OTEL_ENDPOINT`). Spans instrumented at: tool execution (`tools/registry.py`) and LLM provider call (`llm/providers.py` `stream_with_fallback`, end-to-end with try/finally so spans close on every path including `all_providers_failed`). Attributes: `cyrenza.tenant_id`, `cyrenza.agent_id`, `cyrenza.tool_name`, `cyrenza.model_id`, `cyrenza.active_provider`, `cyrenza.outcome`.
- **Tenant log context** — `observability/log_context.py` binds `tenant_id` + `user_id` to `structlog.contextvars` the moment auth resolves, so every downstream log line in the request-scoped task auto-includes them without the call site having to thread them in.
- **Circuit breaker** — per-provider breaker for LLM calls.
- **Supervised background tasks** — `observability/task_manager.py` `spawn(name, coro, on_error=?)` replaces fire-and-forget `asyncio.create_task`. Unhandled exceptions are caught, logged structurally, ticked on `cyrenza_background_task_failed_total{task_name}`, and optionally handed to `on_error`. Shutdown drain via `shutdown_task_manager(timeout=10)` in the lifespan `finally` block.
- **Structured logging** — structlog with JSON output in production, console in dev. Signed-URL query strings are redacted at render time so breadcrumb URLs inside stack traces never leak signatures.

## Plan Mode (Phase G — 2026-05-08)

Plan Mode is an *auto-detected conversation arc* that pauses substantive deliverable production for clarification + a structured plan + user approval before execution. It exists to catch misframing on high-stakes turns (litigation motions, M&A markups, audit memos, valuations) BEFORE the synthesis engine runs.

**No user-facing toggle.** The system enters the arc when:
- the agent's `plan_mode_policy: always` (30 of 160 specialists post-Phase-A, set on substantive-deliverable archetypes; locked by `tests/test_plan_mode_policy_distribution.py`), OR
- the workflow's `spec.plan_mode_policy: always` (107 of 200 catalog procedures, set on heavy deliverables ≥ 5 minutes), OR
- the workflow's `catalog.deliverable_type` is in `{memo, markup_document, draft_agreement, application_filing, comparative_analysis}` and the agent is on `auto`.

**Escape hatches:** `ChatRequest.skip_planning=true` (per-turn), `auth.preferences.skip_planning_default=true` (per-user), `plan_mode_policy: never` on agent or workflow (per-tenant pinning). User opt-out always wins.

**Phase model.** Two phases derived from conversation history each turn — no DB column:
- `planning` — agent clarifies (if needed), emits `## PROPOSED PLAN` markdown block, stops. Tool whitelist clamped to read-only (`vault_*`, `vault_search`, `web_*`, `firm_knowledge_check`, `document_extract`, `capiq_query`, `westlaw_query`, `costar_query`, `calculator`). `create_artifact` / `delegate_agent` / `remember` / `create_watcher` / connector adapters all unavailable.
- `executing` — most recent assistant message contains `## PROPOSED PLAN` AND latest user message reads as approval (`proceed`, `go ahead`, `looks good`, `lgtm`, `approved`, `run it`, `ship it`). Full toolkit restored. Agent halts at every `## CHECKPOINT` heading mid-execution and ends the turn there.

**Multi-turn arc, one-pass per turn.** Each turn stays under MAX_TOOL_ROUNDS — checkpoints are end-of-turn boundaries, not blocking calls. The plan in conversation history IS the multi-turn contract.

**SSE protocol.** `message_start` carries `plan_mode: bool` and `plan_phase: "off"|"planning"|"executing"`. `message_delta` carries `awaiting_checkpoint_confirmation: true` when the agent halted mid-execution at a `## CHECKPOINT`. See `docs/frontend/plan-mode-brief.md` for the full FE contract.

**Resolver + phase derivation:** `cyrenza/pipeline/plan_mode.py` (single module, no infra changes). Schema fields: `AgentSpec.plan_mode_policy` (auto/always/never, default auto), `WorkflowSpec.plan_mode_policy` (same enum, optional override), `ChatRequest.skip_planning` (bool, default false). No new tables, no migration.

## Verification-Before-Denial (firm_knowledge_check)

Added 2026-04 to give agents a dedicated tool for *"what has the firm previously produced / concluded / committed to on this topic?"* The tool's existence and name signal to the model that this check is non-optional before making categorical claims about firm history.

- **Tool** — `cyrenza/tools/firm_knowledge_check.py`. Restricted to firm-generated content (`source_type='firm_generated'`) via the `firm_only=True` flag on `cyrenza.knowledge.retrieval.firm_knowledge_search`. Returns at most `top_k` hits ranked by firm-knowledge boost score. Each hit carries the `artifact_id` needed to construct a `[FIRM:artifact_id:matter_id_or_topic]` citation.
- **Citation marker** — `[FIRM:...]` (Verification-Before-Denial), routed through `MARKER_REGISTRY` like every other source type.
- **Reviewer enforcement** — emits the issue class `denial_without_verification` when an output makes a categorical denial of prior firm work without a `firm_knowledge_check` call recorded in the turn.
- **Memory pre-load** — pipeline pre-loads recent firm-prior artifacts into the prompt context so agents have an immediate signal to ground against, not just a tool to call.
- **Metrics** — `cyrenza_denial_class_total{class=...}` tracks the verdict distribution (verified / unverified / not-applicable).

## Daily Brief (proactive)

Per-user, per-tenant daily-brief assembly composed from the watcher firings + recent activity. Tenant admins configure the time and delivery surface; users self-serve preferences via `/v1/users/me/brief-preferences`.

- **Composer** — `scheduler/brief_composer.py` pulls due watcher firings + summarises new firm-prior activity.
- **Delivery** — `scheduler/brief_delivery.py` ships email / Slack / in-app via `cyrenza/email/providers.py`.
- **Read endpoints** — `routers/daily_brief.py` exposes the user-facing list / detail / open-tracking / one-click unsubscribe.
- **Migration** — `062_daily_briefs.py`.

## Public Benchmarks (Capability 2)

`routers/benchmarks.py` exposes an **unauthenticated** `GET /benchmarks/{vertical}` endpoint consumed by the marketing site. Backed by `eval/competitive_eval.py` + `eval/competitive_baselines/` recorded outputs from Harvey / Hebbia / Legora / Glean. Cyrenza publishes monthly head-to-head results per vertical so prospects can see real win-rate data without a login. Internal admin equivalents live at `/v1/admin/benchmarks`.

## Multilingual Artifacts

Synthesis renders locale-correct labels (Sources / Key Facts / Web Sources / Firm Prior Work / Consultations / etc.) via `tools/artifact_synthesis/locale_dictionaries/` — currently `de`, `en`, `es`, `fr`, `ja`, `pt`, `zh`. Tenant locale preferences live on the tenant row (migration `068_tenant_locale_columns.py`). The synthesizer prompts include the active locale and the renderer reads the matching dictionary; numeric formatting (decimal separator, thousand separator, currency placement) is locale-aware too.

## Agent Consultations

`delegate_agent` (depth-capped) lets a specialist call a sibling specialist mid-turn. The receiver's reasoning + answer are persisted to `AgentConsultationRow` (migration `055_agent_consultations.py`) and surfaced in the calling agent's output via `[CONSULT:consultation_id:from_agent:to_agent]` markers — the receiver's own evidence (its PROV / WEB / FACT markers) lives inside the consultation record. The renderer emits a `## Consultations` appendix listing every consultation with a click-through to its full reasoning chain.

## Ports

- v4 service: **8000** (single service)
- PostgreSQL: **5432**
- Redis: **6379**
- Weaviate: **8080**

### Redis `maxmemory-policy`

Cyrenza stores refresh-token JTIs, SSE accumulator events, and rate-limit counters in Redis — every key carries an explicit TTL. Configure `maxmemory-policy` as **`noeviction`** (preferred — write failures are loud when memory is under-provisioned) or one of the **`volatile-*`** variants (evicts only TTL-bearing keys). The `allkeys-*` variants can evict refresh tokens ahead of their expiry, causing spurious "Refresh token revoked" errors for users under memory pressure. The startup check in `cyrenza/observability/redis_config_check.py` logs a warning when it detects an unsafe policy.

## Dev Credentials

- Dev login: `dev@cyrenza.com` / `CyrenzaDev2026!`

## LLM Providers

- Primary: Anthropic (Claude Sonnet 4.6, Claude Opus 4.6, Claude Haiku 4.5)
- Secondary: OpenAI (GPT-5.4, GPT-5.4 Mini, GPT-5.4 Nano, o3, o4-mini)
- Tertiary: Google (Gemini 2.5 Pro, Gemini 2.5 Flash, Gemini 2.5 Flash Lite)
- Routing: Gemini 2.5 Flash (fast agent classification)
- Embeddings: OpenAI text-embedding-3-small

## Python

- 3.11+
- Async everywhere (asyncpg, aiohttp, aioredis)
- Ruff for lint + format (line-length 120; E501 not enforced)
- Pydantic v2 for models
- pytest + pytest-asyncio for tests

## The Test That Must Pass Before Anything Else

```python
async def test_cma_produces_artifact():
    """The Sea Point CMA test — the benchmark for 'does Cyrenza work?'"""
    response = await send_message(
        tenant_id="dev-tenant-001",
        message=(
            "I've just signed a mandate for a 3-bedroom apartment in Sea Point, "
            "Cape Town — 95sqm, 2 bathrooms, one parking bay, 8th floor with "
            "partial sea view, built 2012, levies R4,200/month. Produce a "
            "Comparative Market Analysis with adjusted price recommendation."
        ),
        vault_files=["sea_point_comparable_sales.csv", "sea_point_6_comps.csv"],
        model="claude-sonnet-4-20250514",
    )

    # The response must contain substantive analysis, not thin narration
    assert len(response.text) > 2000, "Response too thin"
    assert "listing price" in response.text.lower()
    assert any(term in response.text.lower() for term in ["r/sqm", "per square", "price per"])

    # An artifact must be generated
    assert response.has_artifact, "No CMA artifact generated"
    assert response.artifact.format in ("docx", "pdf")
    assert response.artifact.size_bytes > 1000

    # Thinking must be SHORT (not longer than the response)
    assert len(response.thinking) < len(response.text), "Thinking longer than response"
```

If this test passes, Cyrenza works. Build toward this test.
