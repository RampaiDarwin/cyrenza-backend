# Cyrenza Backend v4 — Build Spec

## What Cyrenza Is

Enterprise AI platform. 80 specialist agents across 8 industries (Legal, Finance, Insurance, Commercial Real Estate, Residential Real Estate, Consulting, Marketing, Business Operations) plus 9 system-level agents (1 generic `system-reviewer` + 8 industry-specialised reviewers, one per vertical). Each industry agent has domain expertise, access to tools, and produces professional deliverables. Multi-tenant. Streaming SSE. Deployed to GCP Cloud Run.

Go-to-market is vertical-by-vertical: sell one industry's 10 agents to a firm, then expand into adjacent verticals. One platform, per-vertical adoption.

## Architecture

ONE service. ONE process. No microservices. No inter-service HTTP calls.

`app.py` is a thin shell (~500 lines): lifespan, middleware, router mounting. All endpoint logic lives in `routers/` — 23 modules, each owning its own route group.

```
cyrenza/
├── app.py                          # FastAPI shell: lifespan, middleware, mount routers
├── app_deps.py                     # Shared FastAPI dependencies (auth, session)
├── app_utils.py                    # Shared endpoint helpers (quota check, folder resolve)
├── config.py                       # All settings from .env via pydantic-settings
├── models.py                       # ORM models + Pydantic API models
├── db.py                           # Postgres (asyncpg) + Redis (aioredis)
├── exceptions.py                   # CyrenzaError, RateLimitError
├── feature_flags.py                # Per-tenant flag resolver (TenantFeatureFlagRow + cache)
│
├── routers/                        # 23 route modules, each owns its endpoint group
│   ├── health.py                   # GET /health, GET /metrics — dependency health
│   ├── auth.py                     # /v1/auth/* — JWT, signup, refresh, invitations
│   ├── chat.py                     # /v1/chat/completions — SSE streaming entry point
│   ├── conversations.py            # /v1/conversations/* — list, detail, archive
│   ├── agents.py                   # /v1/agents/* — list (filtered by tenant industries)
│   ├── users.py                    # /v1/users/* — profile, preferences, password
│   ├── workspaces.py               # /v1/workspaces/* — CRUD, members, settings
│   ├── vault.py                    # /v1/vault/* — files, folders, upload, download, trash
│   ├── artifacts.py                # /v1/artifacts/* — download, preview, provenance
│   ├── billing.py                  # /v1/billing/* — usage summary
│   ├── org.py                      # /v1/org/* — invitations, users, settings, industries
│   ├── api_keys.py                 # /v1/api-keys/* — create/revoke
│   ├── admin/                      # /v1/admin/* — split into 5 focused sub-routers:
│   │   ├── __init__.py             #   aggregator; re-exports handlers for test imports
│   │   ├── _common.py              #   shared require_admin_role helper
│   │   ├── tenants.py              #   tenant CRUD + quotas + spend-limit
│   │   ├── quotas.py               #   upload-budget + daily-spend + embedding-budget
│   │   ├── feature_flags.py        #   per-tenant flag overrides
│   │   ├── templates.py            #   artifact-template overrides + firm house style
│   │   └── debug.py                #   traces, metrics rollups, ingestion DLQ, ops
│   ├── schedules.py                # /v1/schedules/* — cron-style agent runs
│   ├── webhooks.py                 # /v1/webhooks/* — registration + delivery
│   ├── workflows.py                # /v1/workflows/* — save, run, revisions, edit capture
│   ├── templates.py                # /v1/templates/* — artifact output templates
│   ├── gdpr.py                     # /v1/gdpr/* — data export, data purge
│   ├── connectors.py               # /v1/connectors/* + /v1/adapters/* — integrations
│   ├── eval.py                     # /v1/admin/eval/* — agent evaluation leaderboard
│   ├── firm_knowledge.py           # /v1/admin/firm-knowledge/* — settings + prompt overrides
│   └── watchers.py                 # /v1/watchers/* — user-facing watcher CRUD
│
├── connectors/                     # External data source integrations (Data In)
│   ├── base.py                     # BaseConnector protocol, ConnectorContext, SyncResult
│   ├── registry.py                 # ConnectorRegistry singleton, available types
│   ├── crypto.py                   # Fernet credential encryption at rest
│   ├── oauth.py                    # Shared OAuth2 authorization code flow
│   ├── sync_engine.py              # Background sync loop (checks every 5min)
│   ├── finance/quickbooks.py       # Intuit QBO → trial balance, P&L, balance sheet
│   ├── legal/clio.py               # Clio → matter documents
│   ├── marketing/google_analytics.py  # GA4 → traffic, conversions, top pages
│   ├── marketing/hubspot.py        # HubSpot → contacts, deals, companies
│   ├── business/bamboohr.py        # BambooHR → employee directory, time-off
│   └── mcp_bridge.py               # MCP Server (Custom) → any MCP-compatible system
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
│   │                               #   packing, PII redaction, provenance tracking
│   └── tool_routing.py             # Loop-detection guardrails (vault_fetch_file ceiling)
│
├── agents/                         # Routing + registry + YAML specs
│   ├── registry.py                 # Load YAMLs at startup, lookup by ID
│   ├── router.py                   # Route message → agent (embed + cosine similarity)
│   ├── spec.py                     # AgentSpec pydantic model (strict, no overlapping fields)
│   ├── routing_pre_and_post.py     # Input sanitisation + attachment hints + embedding health
│   ├── routing_confidence.py       # Routing confidence tier classification
│   ├── routing_audit.py            # Routing decision audit trail
│   └── definitions/                # 89 YAML files: 80 industry + 9 _system (generic + 8 specialist reviewers)
│       ├── legal/                  # 10 agents
│       ├── finance/                # 10 agents
│       ├── insurance/              # 10 agents
│       ├── commercial_real_estate/ # 10 agents
│       ├── residential_real_estate/  # 10 agents
│       ├── consulting/             # 10 agents
│       ├── marketing/              # 10 agents
│       ├── business/               # 10 agents
│       └── _system/                # System-level agents (reviewer)
│
├── llm/
│   ├── registry.py                 # Model registry, tier system, fallback chains
│   └── providers.py                # Anthropic/OpenAI/Google streaming providers
│
├── tools/
│   ├── base.py                     # BaseTool protocol, ToolResult, ToolContext
│   ├── registry.py                 # Register, lookup, execute
│   ├── web_search.py               # Routed by `search_backend` enum: `general` (Parallel AI → Serper fallback) and `regulatory` (SEC EDGAR + Federal Register composite). Redis cache (3600s general / 86400s regulatory). Cross-result dedup via Jaccard ≥ 0.9 on canonicalised URLs. Per-result `trust_tier` + `citation_marker` + `fact_marker`. No stub backends — every registered intent is backed by a real HTTP integration.
│   ├── web_fetch.py                # Full-page fetch tool (SSRF via sidecar proxy, 5MB cap, 10s timeout, trafilatura extraction). Registered alongside web_search in every agent YAML that does research.
│   ├── _backends/                  # Provider sub-package: general.py (Parallel AI + Serper), regulatory.py + regulatory_sec_edgar.py + regulatory_federal_register.py, _trust.py (industry trust map), _trust_resolver.py (per-tenant overrides)
│   ├── _web_search_cache.py        # Redis cache keyed by (normalized_query, backend, num_results)
│   ├── calculator.py               # AST-validated safe math eval
│   ├── vault_fetch_file.py         # Read one file from vault by ID
│   ├── vault_fetch_chunks.py       # Query-scoped top-K chunks from one file
│   ├── vault_fetch_folder.py       # Fan-out read across a folder
│   ├── vault_search.py             # Search vault by content (RAG) + filename fallback
│   ├── vault_analyze_folder.py     # Batch-process wrapper for folders
│   ├── rag_query.py                # Semantic vector search
│   ├── create_artifact.py          # Generate DOCX/XLSX/PDF/HTML — synthesis + review + store
│   ├── document_extract.py         # Single-document extraction (text + tables)
│   ├── delegate_agent.py           # Agent-to-agent delegation (depth-capped)
│   ├── artifact_preview.py         # Artifact preview generation
│   ├── artifact_integrity.py       # Post-render bytes/words integrity gate
│   ├── chart_generator.py          # Chart/visualization generation
│   ├── pptx_builder.py             # PowerPoint low-level builder
│   ├── remember.py                 # Agent-facing memory save
│   ├── create_watcher.py           # Agent-facing watcher setup
│   ├── tool_audit.py               # ToolInvocationAuditRow writer (fire-and-forget)
│   ├── artifact_renderers/         # One file per format (docx, pdf, pptx, xlsx, ...)
│   ├── artifact_synthesis/         # Dedicated synthesis pass with reviewer + PROV citations
│   │   ├── engine.py               # Synthesis orchestrator + retry with tier escalation
│   │   ├── prompts.py              # SYSTEM_PROMPT (PROV-only) + per-type user prompts
│   │   ├── quality_gate.py         # PROV coverage gate + word floor + heading match
│   │   ├── provenance.py           # [PROV:chunk_id:source_file_id:page] parser + replacer
│   │   ├── reviewer.py             # Editorial reviewer agent — runs on every artifact
│   │   ├── templates.py            # Section-template registry per artifact_type
│   │   ├── template_specs/         # YAML per-type section lists
│   │   └── synthesizer.py          # Model dispatch + retry + escalation
│   └── batch/                      # IDP-level bulk document processing (4-phase)
│       ├── batch_process.py        # Orchestrator: plan → extract → xlsx → cross-intel
│       ├── models.py               # 4-role model, DocumentResult, CrossDocumentIntelligence
│       ├── prompts.py              # All LLM prompts for batch pipeline
│       ├── planner.py              # Phase 1: classify docs + generate extraction schemas
│       ├── extractor.py            # Phase 2: parallel extraction with agent-driven analysis
│       ├── synthesizer.py          # Phase 3a: XLSX generation (target docs only)
│       └── cross_intel.py          # Phase 3b: statistical + comparative + insight layers
│
├── vault/
│   ├── storage.py                  # GCS/S3/local file upload/download
│   ├── reader.py                   # Read file content (PDF/DOCX/XLSX/CSV/etc.)
│   ├── resolver.py                 # Resolve file references (by name, ID, folder)
│   ├── folders.py                  # Folder tree + fan-out resolution
│   ├── acl.py                      # Vault ACL filter (apply_vault_acl)
│   ├── byte_budget.py              # Per-tenant daily embedding budget enforcement
│   ├── queries.py                  # Reusable SELECT builders
│   ├── reconciler.py               # Vault/RAG state reconciler
│   ├── safename.py                 # Filename sanitisation
│   ├── signed_urls.py              # Short-TTL signed download URLs
│   ├── ingestion_task.py           # Background RAG ingestion + store_and_ingest helper
│   └── models.py                   # FileUploadResult pydantic model
│
├── rag/
│   ├── embeddings.py               # OpenAI text-embedding-3-small
│   ├── vector_store.py             # Weaviate client with tenant isolation
│   ├── ingestion.py                # Chunk documents → embed → store
│   ├── query.py                    # Semantic search, return chunks + provenance
│   ├── rerank.py                   # Cross-encoder reranking
│   ├── reindex.py                  # Workspace/tenant reindexing
│   ├── budget.py                   # Per-tenant embedding budget accounting
│   └── hyde.py                     # Hypothetical document embeddings (opt-in)
│
├── memory/
│   ├── store.py                    # Save memories (entity, decision, preference, correction)
│   ├── recall.py                   # Recall memories by relevance + scope filter
│   ├── correction_detector.py      # Haiku classifier — user corrections → scoped memory
│   ├── consolidation.py            # Nightly: 10+ memories about one entity → profile record
│   └── profile.py                  # Weekly user-profile synthesis
│
├── knowledge/                      # Firm-knowledge moat (Tranche 8 Loop A)
│   ├── ingest.py                   # Auto-index every artifact into tenant RAG (default ON)
│   ├── retrieval.py                # source_type=firm_generated retrieval with weight boost
│   └── policies.py                 # Tenant settings resolver (retention, discoverability)
│
├── learning/                       # Edit-clustering → prompt refinement (per-tenant opt-in)
│   ├── edit_clustering.py          # TF-IDF cosine clustering of WorkflowOutputEditRow
│   ├── prompt_refiner.py           # Cluster → prompt-override candidate
│   ├── refinement.py               # Tranche 8 Loop B tenant-wide refinement pipeline
│   ├── shadow_tester.py            # A/B test revisions before promote
│   ├── routing_tuner.py            # Aggregate routing overrides → learned threshold deltas
│   ├── overrides.py                # Load live per-tenant prompt overrides at prompt time
│   └── validators.py               # Cluster quality validators
│
├── eval/                           # Offline evaluation harness (Tranche 9A — runs weekly)
│   ├── judges.py                   # Opus-tier judge prompts + scoring helpers
│   ├── runner.py                   # Dataset loader + per-prompt executor
│   ├── reports.py                  # Leaderboard + regression assembly
│   └── datasets/                   # Per-agent YAML prompt files
│
├── watchers/                       # Proactive agents (Tranche 9B)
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
│   ├── prompt_guard.py             # Prompt injection detection
│   ├── file_validation.py          # Upload file validation + sanitization
│   ├── validators.py               # Input validators
│   ├── data_export.py              # GDPR data export
│   └── data_purge.py               # GDPR data purge
│
├── observability/
│   ├── metrics.py                  # Prometheus metrics
│   ├── tracing.py                  # OpenTelemetry tracing
│   └── circuit_breaker.py          # Provider circuit breaker
│
├── billing/
│   └── usage.py                    # Record token usage, Stripe metering
│
├── scheduler/
│   └── runner.py                   # Cron-style scheduled agent runs + cleanup jobs
│                                   # (purges, eval suite Sundays 2am, watcher tick, learning
│                                   #  runners, tool-audit sweep, byte-ledger sweep)
│
├── webhooks/
│   └── dispatch.py                 # Webhook delivery with HMAC signing
│
├── workspaces/
│   └── (workspace helpers and member-resolution utilities)
│
└── rollout/
    └── phase7.py                   # Tenant-flag bootstrap helpers
```

## Tests

232 test files covering every module. Organised by concern; run `pytest` for the default suite.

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
2. **Three citation formats, one registry.** Vault sources use `[PROV:chunk_id:source_file_id:page]`; web sources use `[WEB:url_hash:domain:YYYY-MM-DD]`; structured facts (Serper knowledgeGraph / answerBox / aggregates) use `[FACT:fact_id:source_id:kind]`. New source types (connector / memory / future) register against `cyrenza.tools.artifact_synthesis.provenance.MARKER_REGISTRY`; they do **not** add hand-rolled dispatch.
3. **Tests exercise the user flow.** `send_message() → assert response.has_artifact`. Not just data model validation.
4. **The visible response IS the work product.** Thinking block is for brief planning only (max 3 sentences). All analysis, tables, numbers, reasoning go in the visible text.
5. **Tools are self-contained.** Each tool file has everything it needs. No delegation to other modules. Under 300 lines each. Exceptions: `batch/` is 7 files (inherently multi-phase), `artifact_synthesis/` is a subpackage (prompt + engine + quality gate + reviewer + marker registry).
6. **New features land default-on.** See [`CONTRIBUTING.md`](CONTRIBUTING.md) "How We Ship" — every `bool = False` setting requires an allowlist entry; the CI gate `tests/test_no_dormant_flags.py` enforces it. Shadow-diff instrumentation (dual-emit old+new behaviour with a structural-diff counter) is **not** a dormant flag — it is the preferred rehearsal mechanism for customer-visible changes.
7. **Reviewer never blocks delivery.** The editorial reviewer in `tools/artifact_synthesis/reviewer.py` fails open: outage, parse failure, missing YAML, and contradictory verdicts all degrade to `review_status='not_reviewed'` (with the reason recorded) rather than rejecting the artifact. The only reviewer path that blocks is a successful `passed=False` verdict with blocking/major issues, and even that path gives the synthesis one retry before the artifact ships with the issues banner.
8. **Reviewer + quality-gate retries share tier escalation.** `cyrenza.tools.artifact_synthesis.engine.synthesize_and_review` orchestrates the recovery matrix documented in `docs/architecture/artifact_failure_classes.md`. Escalation is unconditional — no flag can downgrade a retry to the same tier that just failed.
9. **Firm-knowledge auto-ingest is durable.** Artifacts that complete synthesis are enqueued on `FirmKnowledgeIngestRow` (migration 041); the scheduler drains the queue every 60 seconds with retry + DLQ. Inline citation markers (both types) are stripped at ingest time so re-indexed chunks never carry stale references.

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
4. **Synthesize** — prompted LLM call (default `claude-opus-4-6`). `SYSTEM_PROMPT` rule #2 requires every numeric claim carry one of the three citation markers. Agents copy `citation_marker` from `web_search` results verbatim — no reconstruction.
5. **Quality gate** — single-path (no V1/V2 dual code). Rejects on: missing required sections (fuzzy match — Jaccard ≥ 0.8 or Levenshtein ≥ 0.85, no substring fallback), audience word floor, per-section word floor (each required section clears its own `min_words`), narrative ratio < 3x, provenance coverage < 80% triggered at ≥ 2 numeric claims, hedge-verb uncited density > 30%, per-industry filler rate > 3 per 1000 words, any empty section. Retry once at escalated tier on any error.
6. **Reviewer agent (always on)** — industry-specialised `system-reviewer-{legal,finance,commercial-re,residential-re,insurance,consulting,marketing,business}` or the generic `system-reviewer` reads the output and returns `{passed, issues}`. Every vertical has a specialist reviewer via `INDUSTRY_REVIEWER_AGENT_IDS` in [cyrenza/tools/artifact_synthesis/reviewer.py](cyrenza/tools/artifact_synthesis/reviewer.py). Major/blocking issues trigger one synthesis retry via a dedicated `REVIEWER_FEEDBACK` user-turn prompt block (never mutating `spec.narrative`); escalation is unconditional. Reviewer outages, parse failures, contradictory verdicts (`passed=False` with no blocking/major — typed `ReviewerContractError`), and missing specialist YAMLs all fail open to `review_status='not_reviewed'` with a stable failure-class label on `cyrenza_artifact_reviewer_failure_class_total`.
7. **Render** — format-specific renderer (`artifact_renderers/{docx,pdf,pptx,markdown,html,...}.py`) produces bytes. Vault markers render as `[1]`, web markers as `[W1]`, fact markers as `[F1]`. PPTX emits dedicated Key Facts and two-column Sources slides at the end of the deck (T12.P3). Orphaned markers (target missing from the `ProvenanceMap`) render as the visible `[?]` sentinel and tick `cyrenza_artifact_prov_marker_orphan_total` — never vanish silently.
8. **Integrity gate** — `artifact_integrity.verify_artifact_produced` rejects tiny or empty output. `scan_orphan_sentinels` promotes any `[?]` sentinel to a `major` review issue with code `prov_marker_orphan_rendered` and flips `review_status` to `failed`.
9. **Persist (cyrenza/tools/_artifact_persistence.py)** — writes `ArtifactRow` + one `ArtifactProvenanceRow` per marker. Web rows carry trust tier + title + url + snippet + published_at (joined from `ctx.tool_results_this_turn`) in `provenance_detail` JSONB.
10. **Store + index** — artifact bytes → vault storage; the artifact is **enqueued** on `FirmKnowledgeIngestRow` (migration 041) for durable firm-knowledge indexing. The scheduler drains the queue every 60 seconds with `[10, 60, 300]` second retry backoff and a DLQ at `max_attempts=3`. Inline citation markers (all three types) are stripped at ingest time so re-indexed chunks carry no stale references.

Three sibling appendices separate the citation surface: `## Sources` lists vault citations; `## Web Sources` lists web citations as `domain — title (date) — tier-badge`; `## Key Facts` lists `[FACT:...]` entries with kind (knowledge_graph / answer_box / aggregate). URLs live in `artifact_provenance.provenance_detail` JSONB for the FE to surface on hover (D3).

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

## API Surface (24 router modules, 90+ endpoints)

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
| Batches | batches.py | GET `/v1/batches/{id}` polling + GET `/v1/batches/{stream_id}/events` SSE resume (Tier A2 + E4) |
| Billing | billing.py | Usage summary |
| Org | org.py | Invitations, users, settings, industries, activity log |
| API Keys | api_keys.py | Create/revoke |
| Admin | admin/ (8 sub-routers) | Tenant mgmt, quotas, agent health, reindex, feature flags, templates, debug traces, metrics rollups, corpus budgets, **shadow tests (PR6)**, **routing tuner (PR7)** |
| Schedules | schedules.py | Cron-style agent runs |
| Webhooks | webhooks.py | Webhook registration. Outbound delivery is HMAC-SHA256 signed over `f"{timestamp}.{body}"`; receivers verify via `cyrenza.webhooks.dispatch.verify_webhook_signature` (uses `hmac.compare_digest`, ±300s replay window). Headers: `X-Webhook-Signature`, `X-Webhook-Timestamp`, `X-Webhook-Event`. |
| Workflows | workflows.py | Save, run, patch, archive, run history, edit capture |
| Templates | templates.py | Artifact output templates |
| GDPR | gdpr.py | Data export, data purge |
| Connectors | connectors.py | External data source integrations + adapter push |
| Eval | eval.py | Admin leaderboard + regression flags |
| Firm Knowledge | firm_knowledge.py | Admin settings + prompt-override approval queue |
| Watchers | watchers.py | User-facing watcher CRUD + ack |

## Database (models.py)

All tables have `tenant_id` for multi-tenant isolation. Indexes on common query patterns. Key tables:

- Identity / tenancy — TenantRow, UserRow, WorkspaceRow, WorkspaceMemberRow, InvitationRow, ActivityLogRow
- Conversation — ConversationRow, MessageRow, VaultFileRow, ArtifactRow
- Billing — UsageEventRow, TenantQuotaRow, ApiKeyRow
- Memory + knowledge — MemoryRow, PendingIngestionRow
- Scheduling — ScheduledRunRow, WebhookRow
- Workflows + orchestration history — WorkflowRow, WorkflowRevisionRow, WorkflowRunRow, WorkflowOutputEditRow, ExecutionPlanRow, PhaseLogRow (historical)
- Synthesis / artifacts — ArtifactTemplateRow, FirmHouseStyleRow, `artifact_provenance` (PROV marker records)
- Connectors — ConnectorConfigRow, ConnectorSyncLogRow
- Tranche 8 firm knowledge — TenantPromptOverrideRow
- Tranche 9 — agent_eval_runs, agent_watchers, watcher_firings
- Feature flags — TenantFeatureFlagRow (per-tenant resolver rows)

### Migrations

Schema evolution is managed by Alembic (`alembic/versions/`, 53 migrations, head `053`). Dev startup and CI both run `alembic upgrade head`; `metadata.create_all()` is no longer invoked anywhere except the in-memory SQLite unit fixtures. The CI gate `tests/test_migrations_match_models.py` confirms the revision graph is continuous + single-headed, and the `@pytest.mark.real_db` suite applies `alembic upgrade head` against fresh Postgres and asserts schema parity with `Base.metadata` — a model change without a paired migration fails CI.

## Integration Framework (connectors/ + adapters/)

Three-layer architecture for external system integration:

- **Connectors (Data In)** — Pull data from external systems into Vault + RAG. Agents never see connectors; they see Vault files. 6 built-in connectors: QuickBooks, Clio, Google Analytics, HubSpot, BambooHR, MCP Bridge.
- **Output Adapters (Data Out)** — Push artifacts to external systems. Stateless, user-initiated or workflow-triggered. 2 built-in: Google Sheets, Slack.
- **MCP Bridge** — Lets enterprise customers connect any MCP-compatible server as a data source.

Sync modes: manual (user-triggered), scheduled (cron via sync engine), webhook (external push).
Credentials encrypted at rest via Fernet symmetric encryption.
Background sync engine checks for due syncs every 5 minutes (configurable).
OAuth2 flows with CSRF-safe state tokens stored in Redis.

## Security (security/)

- **RLS** — Row-level security policies applied to every `tenant_id`-bearing PostgreSQL table at startup, in **every environment** (dev-only gate removed in PR-I1). The startup integrity check in `security/rls_audit.py` queries `pg_policies` and refuses to serve traffic if any expected policy is missing. SET LOCAL uses parameter binding via `set_config('app.current_tenant_id', %s, true)` — no f-string interpolation anywhere in the tenant-context path.
- **tenant_id format validator** — `security/tenant_id_format.py` accepts UUIDs and slug-style IDs (`[a-zA-Z0-9_-]{1,64}`); every auth path (JWT, API key, dev X-Tenant-ID header) runs it at ingress and returns 401 on bad format before any DB read.
- **Production secret guard** — `security/secret_guard.py` refuses boot in `environment=production` if `JWT_SECRET` is a known placeholder / shorter than 32 bytes, or if `CONNECTOR_ENCRYPTION_KEY` is empty.
- **Prompt guard** — `security/prompt_guard.py` `sanitize_user_input` + `detect_injection_attempt` are wired into `routers/chat.py` and the workflow-run input path. Detection is non-blocking (defense-in-depth) — the request still runs; the streaming path prepends a `safety_warning` SSE frame and every path writes an `ActivityLogRow` with `action='prompt_injection_detected'`.
- **Audit logging** — Security events (file access, permission changes, injection hits, RLS config failures) logged via `app_utils.log_activity` → `ActivityLogRow`.
- **File validation** — Upload sanitization (type, size, content checks, filename path-traversal protection).
- **GDPR** — Data export + purge endpoints with full cascade.
- **CI gates** — `tests/test_protected_routers_have_auth.py` introspects every `/v1/` route and fails if one lacks `Depends(get_current_user)`; `tests/test_endpoint_security_matrix.py` auto-generates 3 regression checks (missing / expired / forged token) for every protected route; `tests/test_no_raw_sql_in_routers.py` freezes per-router `session.execute(` counts; `tests/test_exception_discipline.py` baselines unjustified `except Exception` clauses (opt-out via `# rationale:` comment).

## Observability (observability/)

- **Prometheus metrics** — exposed at `/metrics` when `metrics_enabled=true`. Tenant-sliced parallels exist for the highest-value series (requests, pipeline duration, tool duration, LLM tokens) and every `tenant_id` label passes through `observability/cardinality.py` `TenantLabelCap` (default N=200) so an unbounded tenant population can't blow up label cardinality — overflow buckets to `_other_`. New metrics: `cyrenza_rag_query_duration_seconds`, `cyrenza_scheduler_queue_depth`, `cyrenza_background_task_failed_total`.
- **OpenTelemetry tracing** — OTLP export (configurable via `OTEL_ENDPOINT`). Spans instrumented at: tool execution (`tools/registry.py`) and LLM provider call (`llm/providers.py` `stream_with_fallback`, end-to-end with try/finally so spans close on every path including `all_providers_failed`). Attributes: `cyrenza.tenant_id`, `cyrenza.agent_id`, `cyrenza.tool_name`, `cyrenza.model_id`, `cyrenza.active_provider`, `cyrenza.outcome`.
- **Tenant log context** — `observability/log_context.py` binds `tenant_id` + `user_id` to `structlog.contextvars` the moment auth resolves, so every downstream log line in the request-scoped task auto-includes them without the call site having to thread them in.
- **Circuit breaker** — per-provider breaker for LLM calls.
- **Supervised background tasks** — `observability/task_manager.py` `spawn(name, coro, on_error=?)` replaces fire-and-forget `asyncio.create_task`. Unhandled exceptions are caught, logged structurally, ticked on `cyrenza_background_task_failed_total{task_name}`, and optionally handed to `on_error`. Shutdown drain via `shutdown_task_manager(timeout=10)` in the lifespan `finally` block.
- **Structured logging** — structlog with JSON output in production, console in dev. Signed-URL query strings are redacted at render time so breadcrumb URLs inside stack traces never leak signatures.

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
