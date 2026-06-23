# Cyrenza Backend v4 — Build Spec

## What Cyrenza Is

Enterprise AI platform. 160 specialist agents across 8 industries (Legal 28, Finance 30, Insurance 26, Commercial Real Estate 17, Residential Real Estate 14, Consulting 17, Marketing 14, Business Operations 14) plus 35 system-level agents — 1 generic `system-reviewer`, 8 vertical reviewers (one per industry), and 26 archetype-specialist reviewers (e.g. `reviewer_finance_credit`, `reviewer_legal_litigation`, `reviewer_insurance_p_c`, `reviewer_commercial_real_estate_underwriting`). Each industry agent has domain expertise, access to tools, and produces professional deliverables. Multi-tenant. Streaming SSE. Deployed to GCP Cloud Run.

Go-to-market is vertical-by-vertical: sell one industry's specialists to a firm, then expand into adjacent verticals. One platform, per-vertical adoption.

## Architecture

ONE service. ONE process. No microservices. No inter-service HTTP calls.

`app.py` is a thin shell (~600 lines): lifespan, middleware, router mounting. All endpoint logic lives in `routers/` — 25 mounted modules, each owning its own route group. The `admin/` package is one mounted router that aggregates 14 focused sub-routers.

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
├── routers/                        # 25 mounted route modules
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
│   ├── crypto_envelope.py          # Envelope encryption (DEK + per-tenant KEK rotation)
│   ├── crypto_envelope_kms.py      # KMS-backed KEK provider for the envelope wrapper
│   ├── oauth.py                    # Shared OAuth2 authorization code flow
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
│   ├── turn_finalizer.py           # End-of-turn audit + retry-for-thin-response trigger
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
│   ├── rag_query.py                # Semantic vector search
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
│   ├── _artifact_reviewer_run.py   # Reviewer agent invocation + result mapping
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
│   │   ├── citation_judge.py       # Cite-quality judge for adversarial provenance scoring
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
│   ├── topic_change.py             # Topic-change watcher (rag_query + web_search diff)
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
│   ├── rls_audit.py                # Startup pg_policies audit; refuses traffic if missing
│   ├── rls_dependencies.py         # Request-scoped tenant context binder for RLS
│   ├── walls.py                    # Ethical-wall (Chinese-wall) resolver — exclusion sets
│   ├── prompt_guard.py             # Prompt injection detection
│   ├── file_validation.py          # Upload file validation + sanitization
│   ├── validators.py               # Input validators
│   ├── tenant_id_format.py         # Tenant-ID format validator (UUID + slug)
│   ├── secret_guard.py             # Production secret guard (refuse boot on weak secrets)
│   ├── api_key_crypto.py           # API-key envelope encryption
│   ├── jurisdiction_retention.py   # Per-jurisdiction retention policies (GDPR/HIPAA/PIPEDA)
│   ├── region_routing.py           # Region-pinned data routing for sovereignty
│   ├── purge_lock.py               # GDPR purge lock (block reads during a purge window)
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

CI runs five jobs per PR: `lint`, `unit-tests` (mocked LLM + SQLite), `rls-integration` (real Postgres + Alembic upgrade + `@pytest.mark.real_db` suite), `rate-limit-integration` (real Redis + `@pytest.mark.real_redis` suite), and `cma-bellwether` (the Sea Point pipeline beat from AGENTS.md's bottom-of-file test).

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

`ExecutionPlanRow` and `PhaseLogRow` are preserved for historical replay of conversations that ran before the orchestration engine was removed in April 2026.

## Artifact Synthesis Pipeline (tools/artifact_synthesis/)

Every `create_artifact` call runs through the same pass:

1. **Spec** — caller's `findings` + `narrative` + `artifact_type` + `audience` → `ArtifactSpec`.
2. **Format advisor (T12.P7)** — `suggest_better_format()` checks the spec against three content-driven rules (table-heavy → xlsx, chart-heavy → pptx, narrative-in-xlsx → docx). The suggestion surfaces on `ToolResult.data.format_suggestion` for a one-click FE re-render; no silent format swap.
3. **Template resolution + optional-section picker** — resolver returns required + optional sections for the artifact type. `pick_optional_sections_llm()` makes a standard-tier (Haiku-class) call reading each optional section's guidance plus a findings digest and returns only the optional sections the findings genuinely support. Falls through to the deterministic keyword heuristic on any LLM error.
4. **Synthesize** — prompted LLM call (default `Codex-opus-4-6`). `SYSTEM_PROMPT` rule #2 requires every numeric claim carry one of the six registered citation markers (PROV / WEB / FACT / CONSULT / FIRM / domain-native). Agents copy `citation_marker` from `web_search`, `capiq_query`, `westlaw_query`, `costar_query`, and connector tool results verbatim — no reconstruction. Synthesis tier is selected per artifact_type via `synthesis_tier_map.py`.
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
  - rag_query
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
| standard | Codex-haiku-4.5 | Batch insight synthesis, background tasks |
| advanced | Codex-sonnet-4.6 | Primary agent model, extraction, analysis |
| expert | Codex-opus-4.6 | Complex reasoning, high-stakes analysis |
| frontier | Codex-opus-4.6 | Highest capability tasks |

Special models:
- **Routing:** gemini-2.5-flash (fast agent classification)
- **Long context (>100K tokens):** gemini-2.5-pro (1M context window)
- **Background tasks:** Codex-haiku-4.5 (correction detector, deadline extractor, summary digests)
- **Legacy (backward compat):** Codex-sonnet-4, Codex-opus-4, gpt-4.1 family, gpt-4o

Fallback chains: anthropic → openai → google (automatic on provider failure).

## Batch Processing System (tools/batch/)

IDP-level (Intelligent Document Processing) bulk analysis. 4-phase pipeline:

1. **Plan** — Classify documents into 4 roles (target, reference, context, linking) + generate extraction schemas
2. **Extract** — Parallel extraction with agent-driven analysis (event-loop semaphore=100, real per-tenant rate-limit via `CapacityLimiter`, model tier escalation on retry)
3. **Synthesize** — XLSX spreadsheet generation (target documents only)
4. **Cross-Document Intelligence** — 3 layers: statistical (no LLM), comparative (no LLM), insight (1 LLM call)

Key: the calling agent's `system_prompt` IS the extraction intelligence. The batch extractor activates the agent's full analytical framework (e.g., 9-dimension contract review) per document.

Only target documents appear in results/XLSX. Reference, context, and linking documents inform extraction but are not standalone results.

## API Surface (25 mounted router modules, 100+ endpoints)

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
- Workflows + orchestration history — WorkflowRow, WorkflowRevisionRow, WorkflowRunRow, WorkflowOutputEditRow, ExecutionPlanRow, PhaseLogRow (historical, kept for replay)
- Synthesis / artifacts — ArtifactTemplateRow, FirmHouseStyleRow, ArtifactReviewRollupRow, `artifact_provenance` (one row per emitted citation marker)
- Connectors — ConnectorConfigRow, ConnectorSyncLogRow (with envelope-encrypted credentials, DEK + per-tenant KEK)
- Firm knowledge / learning — TenantPromptOverrideRow, TenantLearningEffectivenessRow, FirmPovRow
- Eval + watchers — agent_eval_runs, agent_watchers, watcher_firings, BenchmarkRunRow
- Agent consultations — AgentConsultationRow (CONSULT marker source of truth)
- Compliance / sovereignty — WallRow (ethical walls), TenantProviderOverrideRow (region pinning), JurisdictionRetentionRow
- Daily briefs — DailyBriefRow + per-user preferences
- Feature flags — TenantFeatureFlagRow (per-tenant resolver rows)

### Migrations

Schema evolution is managed by Alembic (`alembic/versions/`, 70 migrations, head `070_walls_rls.py`). Dev startup and CI both run `alembic upgrade head`; `metadata.create_all()` is no longer invoked anywhere except the in-memory SQLite unit fixtures. The CI gate `tests/test_migrations_match_models.py` confirms the revision graph is continuous + single-headed, and the `@pytest.mark.real_db` suite applies `alembic upgrade head` against fresh Postgres and asserts schema parity with `Base.metadata` — a model change without a paired migration fails CI.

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

## Integration Framework (connectors/ + adapters/ + domain-native tools)

Four-layer architecture for external system integration:

- **Connectors (Data In)** — Pull data from external systems into Vault + RAG. Agents never see connectors; they see Vault files. Built-in connectors are organised by industry under `connectors/{finance,legal,marketing,business,commercial_real_estate}/`, plus the `mcp_bridge` for any MCP-compatible system.
- **Domain-native data tools (Read-time)** — Agent-facing tools that hit a domain provider directly per call rather than syncing into Vault: `capiq_query` (Capital IQ), `westlaw_query` (Westlaw), `costar_query` (CoStar). Each emits its own citation marker (`[CAPIQ:...]`, `[WESTLAW:...]`, `[COSTAR:...]`) routed through the shared `MARKER_REGISTRY`.
- **Output Adapters (Data Out)** — Push artifacts to external systems. Stateless, user-initiated or workflow-triggered. 2 built-in: Google Sheets, Slack.
- **MCP Bridge** — Lets enterprise customers connect any MCP-compatible server as a data source. Surfaces as a per-tenant runtime tool via `tools/_runtime_connector_tool.py`.

Sync modes: manual (user-triggered), scheduled (cron via sync engine), webhook (external push).
Credentials are encrypted at rest with envelope encryption — DEK + per-tenant KEK rotation, KMS-backed via `connectors/crypto_envelope_kms.py`. The legacy `crypto.py` Fernet path is retained for back-compat reads only.
Background sync engine checks for due syncs every 5 minutes (configurable).
OAuth2 flows with CSRF-safe state tokens stored in Redis.

## Security (security/)

- **RLS** — Row-level security policies applied to every `tenant_id`-bearing PostgreSQL table at startup, in **every environment** (dev-only gate removed in PR-I1). The startup integrity check in `security/rls_audit.py` queries `pg_policies` and refuses to serve traffic if any expected policy is missing. SET LOCAL uses parameter binding via `set_config('app.current_tenant_id', %s, true)` — no f-string interpolation anywhere in the tenant-context path.
- **tenant_id format validator** — `security/tenant_id_format.py` accepts UUIDs and slug-style IDs (`[a-zA-Z0-9_-]{1,64}`); every auth path (JWT, API key, dev X-Tenant-ID header) runs it at ingress and returns 401 on bad format before any DB read.
- **Production secret guard** — `security/secret_guard.py` refuses boot in `environment=production` if `JWT_SECRET` is a known placeholder / shorter than 32 bytes, or if `CONNECTOR_ENCRYPTION_KEY` is empty.
- **Prompt guard** — `security/prompt_guard.py` `sanitize_user_input` + `detect_injection_attempt` are wired into `routers/chat.py` and the workflow-run input path. Detection is non-blocking (defense-in-depth) — the request still runs; the streaming path prepends a `safety_warning` SSE frame and every path writes an `ActivityLogRow` with `action='prompt_injection_detected'`.
- **Audit logging** — Security events (file access, permission changes, injection hits, RLS config failures) logged via `app_utils.log_activity` → `ActivityLogRow`.
- **File validation** — Upload sanitization (type, size, content checks, filename path-traversal protection).
- **GDPR + jurisdiction retention** — Data export + purge endpoints with full cascade. `security/jurisdiction_retention.py` resolves per-jurisdiction (GDPR/HIPAA/PIPEDA/etc.) retention windows; `security/purge_lock.py` blocks reads on a tenant during an active purge window. `security/region_routing.py` pins per-tenant data routing to a specific region for sovereignty.
- **API key crypto** — `security/api_key_crypto.py` hashes + envelope-encrypts API keys; raw key visible to user only at create time.
- **Ethical walls** — `security/walls.py` resolves a `(user_id, tenant_id, entity_type) → frozenset[entity_id]` exclusion set per request. Vault / memory / artifact filters drop matching rows before they reach the prompt. Migration `070` adds RLS on `WallRow` itself; admin CRUD lives at `/v1/admin/walls`.
- **CI gates** — `tests/test_protected_routers_have_auth.py` introspects every `/v1/` route and fails if one lacks `Depends(get_current_user)`; `tests/test_endpoint_security_matrix.py` auto-generates 3 regression checks (missing / expired / forged token) for every protected route; `tests/test_no_raw_sql_in_routers.py` freezes per-router `session.execute(` counts; `tests/test_exception_discipline.py` baselines unjustified `except Exception` clauses (opt-out via `# rationale:` comment).

## Observability (observability/)

- **Prometheus metrics** — exposed at `/metrics` when `metrics_enabled=true`. Tenant-sliced parallels exist for the highest-value series (requests, pipeline duration, tool duration, LLM tokens) and every `tenant_id` label passes through `observability/cardinality.py` `TenantLabelCap` (default N=200) so an unbounded tenant population can't blow up label cardinality — overflow buckets to `_other_`. New metrics: `cyrenza_rag_query_duration_seconds`, `cyrenza_scheduler_queue_depth`, `cyrenza_background_task_failed_total`.
- **OpenTelemetry tracing** — OTLP export (configurable via `OTEL_ENDPOINT`). Spans instrumented at: tool execution (`tools/registry.py`) and LLM provider call (`llm/providers.py` `stream_with_fallback`, end-to-end with try/finally so spans close on every path including `all_providers_failed`). Attributes: `cyrenza.tenant_id`, `cyrenza.agent_id`, `cyrenza.tool_name`, `cyrenza.model_id`, `cyrenza.active_provider`, `cyrenza.outcome`.
- **Tenant log context** — `observability/log_context.py` binds `tenant_id` + `user_id` to `structlog.contextvars` the moment auth resolves, so every downstream log line in the request-scoped task auto-includes them without the call site having to thread them in.
- **Circuit breaker** — per-provider breaker for LLM calls.
- **Supervised background tasks** — `observability/task_manager.py` `spawn(name, coro, on_error=?)` replaces fire-and-forget `asyncio.create_task`. Unhandled exceptions are caught, logged structurally, ticked on `cyrenza_background_task_failed_total{task_name}`, and optionally handed to `on_error`. Shutdown drain via `shutdown_task_manager(timeout=10)` in the lifespan `finally` block.
- **Structured logging** — structlog with JSON output in production, console in dev. Signed-URL query strings are redacted at render time so breadcrumb URLs inside stack traces never leak signatures.

## Plan Mode (Phase G — 2026-05-08)

Plan Mode is an *auto-detected conversation arc* that pauses substantive deliverable production for clarification + a structured plan + user approval before execution. It exists to catch misframing on high-stakes turns (litigation motions, M&A markups, audit memos, valuations) BEFORE the synthesis engine runs.

**No user-facing toggle.** The system enters the arc when:
- the agent's `plan_mode_policy: always` (62 of 160 specialists, set on substantive-deliverable archetypes), OR
- the workflow's `spec.plan_mode_policy: always` (107 of 200 catalog procedures, set on heavy deliverables ≥ 5 minutes), OR
- the workflow's `catalog.deliverable_type` is in `{memo, markup_document, draft_agreement, application_filing, comparative_analysis}` and the agent is on `auto`.

**Escape hatches:** `ChatRequest.skip_planning=true` (per-turn), `auth.preferences.skip_planning_default=true` (per-user), `plan_mode_policy: never` on agent or workflow (per-tenant pinning). User opt-out always wins.

**Phase model.** Two phases derived from conversation history each turn — no DB column:
- `planning` — agent clarifies (if needed), emits `## PROPOSED PLAN` markdown block, stops. Tool whitelist clamped to read-only (`vault_*`, `rag_query`, `web_*`, `firm_knowledge_check`, `document_extract`, `capiq_query`, `westlaw_query`, `costar_query`, `calculator`). `create_artifact` / `delegate_agent` / `remember` / `create_watcher` / connector adapters all unavailable.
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

- Primary: Anthropic (Codex Sonnet 4.6, Codex Opus 4.6, Codex Haiku 4.5)
- Secondary: OpenAI (GPT-5.4, GPT-5.4 Mini, GPT-5.4 Nano, o3, o4-mini)
- Tertiary: Google (Gemini 2.5 Pro, Gemini 2.5 Flash, Gemini 2.5 Flash Lite)
- Routing: Gemini 2.5 Flash (fast agent classification)
- Embeddings: OpenAI text-embedding-3-small

## Python

- 3.11+
- Async everywhere (asyncpg, aiohttp, aioredis)
- Ruff for lint + format (line length 100)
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
        model="Codex-sonnet-4-20250514",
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
