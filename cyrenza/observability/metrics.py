"""
Prometheus metrics for Cyrenza.
Non-invasive: import and increment at call sites. No-op if disabled.
"""

from __future__ import annotations

import structlog

from cyrenza.config import get_settings

logger = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# Metric definitions (created once at module load)
# ---------------------------------------------------------------------------

try:
    from prometheus_client import Counter, Histogram, Gauge, CollectorRegistry, REGISTRY

    _REGISTRY = REGISTRY

    # --- Request-level ---
    REQUESTS_TOTAL = Counter(
        "cyrenza_requests_total",
        "Total HTTP requests processed",
        ["method", "endpoint", "status"],
        registry=_REGISTRY,
    )

    # --- Pipeline-level ---
    PIPELINE_DURATION = Histogram(
        "cyrenza_pipeline_duration_seconds",
        "End-to-end pipeline latency",
        ["agent_id"],
        buckets=[0.5, 1, 2, 5, 10, 30, 60, 120, 300],
        registry=_REGISTRY,
    )

    ACTIVE_STREAMS = Gauge(
        "cyrenza_active_streams",
        "Currently active SSE streams",
        registry=_REGISTRY,
    )

    # Phase 4 — event-loop lag gauge. A small background task samples the
    # loop every second; lag above p95 > 100ms signals the loop is starving
    # (too many blocking sync calls, too few workers, or too much tool I/O).
    EVENT_LOOP_LAG = Gauge(
        "cyrenza_event_loop_lag_seconds",
        "Observed deviation between scheduled and actual asyncio sleep wake-up",
        registry=_REGISTRY,
    )

    # Phase 5 — memory consolidation telemetry. Incremented each time the
    # nightly job merges an entity cluster into a single consolidated
    # profile. Failures are tracked separately so ops can alert on a
    # spike without the raw count triggering.
    MEMORY_CONSOLIDATIONS_TOTAL = Counter(
        "cyrenza_memory_consolidations_total",
        "Memory-consolidation successes per tenant",
        ["tenant_id"],
        registry=_REGISTRY,
    )
    MEMORY_CONSOLIDATION_FAILURES_TOTAL = Counter(
        "cyrenza_memory_consolidation_failures_total",
        "Memory-consolidation failures per tenant",
        ["tenant_id"],
        registry=_REGISTRY,
    )

    # -----------------------------------------------------------------
    # Master-plan named metrics — Item 3 finishing work.
    # Thin aliases over existing signals so ops dashboards can key on the
    # names the original plan specified.
    # -----------------------------------------------------------------

    ARTIFACT_SYNTHESIS_LATENCY = Histogram(
        "artifact_synthesis_latency_seconds",
        "Wall-clock latency of the artifact synthesis LLM pass",
        ["artifact_type", "audience"],
        buckets=[1, 5, 10, 20, 30, 45, 60, 90, 120, 180, 300],
        registry=_REGISTRY,
    )

    ARTIFACT_QUALITY_SCORE = Histogram(
        "artifact_quality_score",
        "Quality-gate score assigned to synthesised artifacts (0-1)",
        ["artifact_type"],
        buckets=[0.0, 0.3, 0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 1.0],
        registry=_REGISTRY,
    )

    ARTIFACT_WORD_COUNT = Histogram(
        "artifact_word_count",
        "Total word count across all sections of a synthesised artifact",
        ["artifact_type", "audience"],
        buckets=[500, 1000, 2000, 3000, 5000, 8000, 12000, 20000],
        registry=_REGISTRY,
    )

    ARTIFACT_SYNTHESIS_RETRIES_TOTAL = Counter(
        "artifact_synthesis_retries_total",
        "Artifact syntheses that required a second-pass retry to pass the gate",
        ["artifact_type"],
        registry=_REGISTRY,
    )

    LEARNING_EDITS_CLUSTERED_TOTAL = Counter(
        "learning_edits_clustered_total",
        "Workflow edits that fell into a cluster large enough to trigger refinement",
        ["tenant_id", "edit_type"],
        registry=_REGISTRY,
    )

    # --- Tool-level ---
    TOOL_DURATION = Histogram(
        "cyrenza_tool_duration_seconds",
        "Tool execution latency",
        ["tool_name", "success"],
        buckets=[0.1, 0.5, 1, 2, 5, 10, 30],
        registry=_REGISTRY,
    )

    TOOL_CALLS_TOTAL = Counter(
        "cyrenza_tool_calls_total",
        "Total tool invocations",
        ["tool_name", "success"],
        registry=_REGISTRY,
    )

    # --- LLM provider-level ---
    LLM_TOKENS_TOTAL = Counter(
        "cyrenza_llm_tokens_total",
        "Total LLM tokens consumed",
        ["model_id", "token_type"],
        registry=_REGISTRY,
    )

    PROVIDER_FALLBACK_TOTAL = Counter(
        "cyrenza_provider_fallback_total",
        "Provider fallback events",
        ["from_provider", "to_provider"],
        registry=_REGISTRY,
    )

    PROVIDER_ERRORS_TOTAL = Counter(
        "cyrenza_provider_errors_total",
        "Provider errors (before fallback)",
        ["provider"],
        registry=_REGISTRY,
    )

    # --- Circuit breaker ---
    CIRCUIT_BREAKER_STATE = Gauge(
        "cyrenza_circuit_breaker_state",
        "Circuit breaker state (0=closed, 1=open, 2=half-open)",
        ["name"],
        registry=_REGISTRY,
    )

    # --- Agent routing ---
    # Main decision telemetry
    ROUTING_DECISIONS_TOTAL = Counter(
        "cyrenza_routing_decisions_total",
        "Routing decisions by source, confidence tier, and industry",
        ["source", "confidence_tier", "industry"],
        registry=_REGISTRY,
    )

    ROUTING_LATENCY = Histogram(
        "cyrenza_routing_latency_seconds",
        "Time to resolve an agent",
        ["source"],
        buckets=[0.005, 0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5],
        registry=_REGISTRY,
    )

    ROUTING_CONFIDENCE = Histogram(
        "cyrenza_routing_confidence",
        "Raw cosine similarity distribution (for calibration)",
        ["source"],
        buckets=[0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0],
        registry=_REGISTRY,
    )

    # Health / degradation signals
    ROUTING_EMBEDDINGS_READY = Gauge(
        "cyrenza_routing_embeddings_ready",
        "1 if agent embedding matrix is loaded and ready, 0 otherwise",
        registry=_REGISTRY,
    )

    ROUTING_FALLBACKS_TOTAL = Counter(
        "cyrenza_routing_fallbacks_total",
        "Routing fallbacks by reason",
        # embedding_down | llm_down | llm_timeout | llm_rate_limited |
        # llm_membership_reject | llm_parse_error | low_confidence |
        # no_candidates | empty_message
        ["reason"],
        registry=_REGISTRY,
    )

    ROUTING_MISCONFIG_TOTAL = Counter(
        "cyrenza_routing_misconfig_total",
        "Tenant has no enabled agents -- misconfiguration",
        ["tenant_id"],
        registry=_REGISTRY,
    )

    # Cache + cost signals
    ROUTING_EMBEDDING_CACHE_TOTAL = Counter(
        "cyrenza_routing_embedding_cache_total",
        "Query embedding cache hits/misses",
        ["result"],  # hit | miss
        registry=_REGISTRY,
    )

    ROUTING_LLM_CALLS_TOTAL = Counter(
        "cyrenza_routing_llm_calls_total",
        "LLM tiebreak invocations by outcome",
        ["outcome"],  # accepted | rejected_membership | rejected_parse | timeout | rate_limited | circuit_open
        registry=_REGISTRY,
    )

    ROUTING_AMBIGUOUS_TOTAL = Counter(
        "cyrenza_routing_ambiguous_total",
        "Queries whose top candidates were within the tight margin",
        registry=_REGISTRY,
    )

    # --- Workflow engine (orchestration) ---
    # Phase wall-clock timeouts (B3)
    WORKFLOW_PHASE_TIMEOUTS_TOTAL = Counter(
        "cyrenza_workflow_phase_timeouts_total",
        "Phase executions that hit the wall-clock timeout",
        ["phase_type"],
        registry=_REGISTRY,
    )

    # DAG validation failures (B2)
    WORKFLOW_VALIDATION_FAILURES_TOTAL = Counter(
        "cyrenza_workflow_validation_failures_total",
        "Plans rejected by validate_dag() before execution",
        ["reason"],  # dag_invalid | cycle | dangling_dep
        registry=_REGISTRY,
    )

    # Sub-workflow recursion depth blocks (I1)
    WORKFLOW_RECURSION_BLOCKS_TOTAL = Counter(
        "cyrenza_workflow_recursion_blocks_total",
        "Sub-workflow invocations blocked by depth limit",
        ["reason"],  # max_depth
        registry=_REGISTRY,
    )

    # Global loop expansion blocks (I2)
    WORKFLOW_LOOP_EXPANSION_BLOCKS_TOTAL = Counter(
        "cyrenza_workflow_loop_expansion_blocks_total",
        "Plans rejected for exceeding the global expanded-phases cap",
        ["reason"],  # max_phases
        registry=_REGISTRY,
    )

    # Context compaction events (I3)
    WORKFLOW_CONTEXT_COMPACTIONS_TOTAL = Counter(
        "cyrenza_workflow_context_compactions_total",
        "Phase context compaction events (older phases truncated for budget)",
        registry=_REGISTRY,
    )

    # Verifier cache hits/misses (I4)
    WORKFLOW_VERIFIER_CACHE_TOTAL = Counter(
        "cyrenza_workflow_verifier_cache_total",
        "Verifier cache hits and misses",
        ["result"],  # hit | miss
        registry=_REGISTRY,
    )

    # --- Tranche 6 — tool observability + routing + artifact integrity ---
    TOOL_INVOCATIONS_TOTAL = Counter(
        "cyrenza_tool_invocations_total",
        "Total tool invocations (create_artifact / vault_* / rag_query / batch_process / vault_analyze_folder)",
        ["tool_name", "tenant_id", "outcome"],
        registry=_REGISTRY,
    )
    TOOL_INVOCATION_DURATION = Histogram(
        "cyrenza_tool_invocation_duration_seconds",
        "Per-tool wall-clock duration",
        ["tool_name", "tenant_id"],
        buckets=[0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60],
        registry=_REGISTRY,
    )
    ARTIFACT_INTEGRITY_GATE_TRIGGERED_TOTAL = Counter(
        "cyrenza_artifact_integrity_gate_triggered_total",
        "Times the Tranche 6 artifact integrity gate rejected a result "
        "(empty_output / empty_synthesis_output / missing_fields)",
        ["reason"],
        registry=_REGISTRY,
    )
    BATCH_ROUTING_REDIRECTED_TOTAL = Counter(
        "cyrenza_batch_routing_redirected_total",
        "Times the Phase C routing guardrails redirected a call "
        "(fan-out overflow, loop ceiling, soft nudge, meta-tool dispatch)",
        ["from_tool", "to_tool", "agent_id"],
        registry=_REGISTRY,
    )
    VAULT_SEARCH_MATCH_TYPE_TOTAL = Counter(
        "cyrenza_vault_search_match_type_total",
        "vault_search result match-type distribution",
        ["match_type"],  # filename | semantic | hybrid
        registry=_REGISTRY,
    )

    # Compliance with the "visible > thinking" contract. Distribution
    # of (visible_tokens / thinking_tokens) per response + a counter
    # tallying contract violations so we can alert.
    THINKING_VISIBLE_RATIO = Histogram(
        "cyrenza_thinking_visible_ratio",
        "Ratio of visible output tokens to thinking tokens per response",
        ["agent_id"],
        buckets=[0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 5.0, 10.0],
        registry=_REGISTRY,
    )
    THINKING_VISIBLE_VIOLATIONS_TOTAL = Counter(
        "cyrenza_thinking_visible_violations_total",
        "Responses where visible_tokens <= thinking_tokens (contract violation)",
        ["agent_id"],
        registry=_REGISTRY,
    )

    # ---------------------------------------------------------------
    # Tranche 7 metrics.
    # ---------------------------------------------------------------
    DELEGATION_DEPTH_EXCEEDED_TOTAL = Counter(
        "cyrenza_delegation_depth_exceeded_total",
        "Number of delegate_to_agent calls refused because the "
        "delegation chain exceeded the configured max depth",
        ["from_agent", "to_agent", "tenant_id"],
        registry=_REGISTRY,
    )
    THINKING_VISIBLE_RETRIES_TOTAL = Counter(
        "cyrenza_thinking_visible_retries_total",
        "Number of times the stream layer re-invoked the LLM because "
        "the first response violated the visible>thinking contract",
        ["agent_id"],
        registry=_REGISTRY,
    )
    EMBEDDING_BUDGET_ACCOUNTING_SKIPPED_TOTAL = Counter(
        "cyrenza_embedding_budget_accounting_skipped_total",
        "Times the embedding-budget ledger write was skipped because "
        "the database was unavailable (fail-open path)",
        ["tenant_id"],
        registry=_REGISTRY,
    )
    SIGNED_URL_ISSUED_TOTAL = Counter(
        "cyrenza_signed_url_issued_total",
        "Signed download URLs issued via the /v1/vault/files/"
        "{file_id}/signed-url endpoint",
        ["tenant_id"],
        registry=_REGISTRY,
    )

    # ---------------------------------------------------------------
    # Tranche 8 metrics — Firm Knowledge Moat.
    # ---------------------------------------------------------------
    FIRM_KNOWLEDGE_ARTIFACTS_INDEXED_TOTAL = Counter(
        "cyrenza_firm_knowledge_artifacts_indexed_total",
        "Artifacts auto-indexed into the tenant's firm-knowledge RAG "
        "corpus. Quality label reflects user interaction (high / "
        "medium / low).",
        ["tenant_id", "quality"],
        registry=_REGISTRY,
    )
    FIRM_KNOWLEDGE_RETRIEVAL_HITS_TOTAL = Counter(
        "cyrenza_firm_knowledge_retrieval_hits_total",
        "RAG queries that surfaced at least one firm-generated chunk. "
        "``boost_applied`` is True whenever the boost multiplier was "
        "applied to any returned hit.",
        ["tenant_id", "boost_applied"],
        registry=_REGISTRY,
    )
    EDIT_CLUSTERS_CREATED_TOTAL = Counter(
        "cyrenza_edit_clusters_created_total",
        "Workflow edit clusters turned into TenantPromptOverrideRow "
        "candidates by the Tranche 8 refinement pipeline.",
        ["tenant_id"],
        registry=_REGISTRY,
    )
    PROMPT_OVERRIDES_ACTIVE = Gauge(
        "cyrenza_prompt_overrides_active",
        "Current count of ``status='live'`` TenantPromptOverrideRow "
        "entries that reached this prompt build.",
        ["tenant_id"],
        registry=_REGISTRY,
    )
    CORRECTION_MEMORIES_SAVED_TOTAL = Counter(
        "cyrenza_correction_memories_saved_total",
        "User correction memories persisted by the Loop C pipeline. "
        "``scope`` reflects the detection's chosen scope.",
        ["tenant_id", "scope"],
        registry=_REGISTRY,
    )

    # ---------------------------------------------------------------
    # Tranche 9 metrics — Proof of Quality + Proactive Agents.
    # ---------------------------------------------------------------
    AGENT_EVAL_SCORE = Gauge(
        "cyrenza_agent_eval_score",
        "Per-dimension judge score for the most recent eval run. "
        "Gauge so dashboards can chart the latest snapshot alongside "
        "Prometheus counters.",
        ["agent_id", "dimension"],
        registry=_REGISTRY,
    )
    AGENT_EVAL_REGRESSION_TOTAL = Counter(
        "cyrenza_agent_eval_regression_total",
        "Eval runs flagged as regressing ≥ N stdevs below the "
        "rolling 8-week baseline.",
        ["agent_id"],
        registry=_REGISTRY,
    )
    WATCHER_FIRED_TOTAL = Counter(
        "cyrenza_watcher_fired_total",
        "Watcher firings by type + severity.",
        ["tenant_id", "watcher_type", "severity"],
        registry=_REGISTRY,
    )
    DEADLINE_EXTRACTED_TOTAL = Counter(
        "cyrenza_deadline_extracted_total",
        "Deadlines extracted from ingested documents (Tranche 9 9B).",
        ["tenant_id"],
        registry=_REGISTRY,
    )
    NOTIFICATION_DISPATCHED_TOTAL = Counter(
        "cyrenza_notification_dispatched_total",
        "Watcher notifications dispatched. ``channel`` is "
        "firing_row / email / slack.",
        ["tenant_id", "severity", "channel"],
        registry=_REGISTRY,
    )

    # ---------------------------------------------------------------
    # Tranche 10 metrics — Professional-Grade Deliverables.
    # ---------------------------------------------------------------
    ARTIFACT_REVIEWER_PASSED_TOTAL = Counter(
        "cyrenza_artifact_reviewer_passed_total",
        "Reviewer agent verdicts. ``passed`` is the JSON verdict; "
        "``parse_failed`` is True when the verdict was unparseable.",
        ["passed", "parse_failed"],
        registry=_REGISTRY,
    )
    ARTIFACT_REVIEWER_ISSUES_TOTAL = Counter(
        "cyrenza_artifact_reviewer_issues_by_severity_total",
        "Issues raised by the reviewer agent, broken down by "
        "severity (minor / major / blocking).",
        ["severity"],
        registry=_REGISTRY,
    )
    ARTIFACT_REVIEWER_RETRIES_TOTAL = Counter(
        "cyrenza_artifact_reviewer_retries_total",
        "Times the reviewer's verdict triggered a synthesis retry "
        "(blocking-or-major issue with retry budget remaining).",
        registry=_REGISTRY,
    )
    ARTIFACT_PROVENANCE_RECORDS_TOTAL = Counter(
        "cyrenza_artifact_provenance_records_total",
        "Total provenance records persisted across all artifacts. "
        "Use rate() to chart provenance density per tenant.",
        ["tenant_id"],
        registry=_REGISTRY,
    )
    ARTIFACT_PROVENANCE_COVERAGE_GATED_TOTAL = Counter(
        "cyrenza_artifact_provenance_coverage_gated_total",
        "Synthesis runs blocked by the provenance-coverage quality "
        "gate (Tranche 10 10B).",
        registry=_REGISTRY,
    )
    # Phase A4 — PROV resolution validation.
    # Each counter increment is one fabricated or mismatched citation
    # caught after synthesis. ``reason`` is one of
    # ``chunk_not_found`` | ``source_mismatch``.
    ARTIFACT_PROV_RESOLUTION_FAILED_TOTAL = Counter(
        "cyrenza_artifact_prov_resolution_failed_total",
        "PROV markers that failed resolution against Weaviate "
        "(Phase A4). A non-zero rate indicates fabricated or "
        "mismatched citations reaching users — track by tenant to "
        "localise agent / prompt regressions.",
        ["tenant_id", "reason"],
        registry=_REGISTRY,
    )
    # Phase A5 — per-tenant daily LLM-spend circuit breaker.
    # Warnings = crossed 80%; blocks = hit 100% and request rejected.
    TENANT_SPEND_WARNING_TOTAL = Counter(
        "cyrenza_tenant_spend_warning_total",
        "Pre-flight checks where the tenant crossed the 80% "
        "daily-spend threshold but was allowed through (Phase A5).",
        ["tenant_id"],
        registry=_REGISTRY,
    )
    TENANT_SPEND_BLOCKED_TOTAL = Counter(
        "cyrenza_tenant_spend_blocked_total",
        "Pre-flight checks rejected with HTTP 402 because the tenant "
        "hit its rolling-24h LLM-spend limit (Phase A5). Every tick "
        "here is a runaway-loop defence activating.",
        ["tenant_id"],
        registry=_REGISTRY,
    )
    # Phase A3 — pre-turn intent classifier + forced tool_choice.
    INTENT_CLASSIFICATION_TOTAL = Counter(
        "cyrenza_intent_classified_total",
        "Pre-turn intent classifications by resolved intent and "
        "source (regex_shortcircuit | classifier | fallback).",
        ["intent", "source"],
        registry=_REGISTRY,
    )
    INTENT_CLASSIFIER_LATENCY = Histogram(
        "cyrenza_intent_classifier_latency_seconds",
        "Wall-clock latency of the pre-turn intent classifier.",
        buckets=[0.005, 0.02, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0],
        registry=_REGISTRY,
    )
    TOOL_CHOICE_FORCED_TOTAL = Counter(
        "cyrenza_tool_choice_forced_total",
        "Times the pipeline set a non-auto tool_choice. ``reason`` "
        "is ``required_tools`` (tool_choice=any on round 1) or "
        "``artifact_expected`` (forced create_artifact on final "
        "round).",
        ["reason"],
        registry=_REGISTRY,
    )
    # Phase A1 — SSE stream accumulation + reconnect.
    SSE_STREAM_STARTED_TOTAL = Counter(
        "cyrenza_sse_stream_started_total",
        "SSE streams the accumulator successfully opened. A stream "
        "must be accumulated to be resumable; gap between this and "
        "chat-request rate indicates Redis write failures.",
        registry=_REGISTRY,
    )
    SSE_STREAM_FINALISED_TOTAL = Counter(
        "cyrenza_sse_stream_finalised_total",
        "SSE streams the accumulator finalised, by terminal status. "
        "``status`` is ``completed`` (message_stop seen), "
        "``interrupted`` (producer exited without terminal event, "
        "usually client disconnect), or ``broken`` (Redis write "
        "failure partway through — stream NOT resumable).",
        ["status"],
        registry=_REGISTRY,
    )
    SSE_RESUME_REQUESTS_TOTAL = Counter(
        "cyrenza_sse_resume_requests_total",
        "Resume endpoint invocations, by outcome. ``outcome``: "
        "``replayed`` (stream completed; events after Last-Event-ID "
        "delivered), ``attached`` (stream still in flight; live "
        "attach handled at least one event), "
        "``not_found`` (expired / wrong tenant), "
        "``forbidden`` (wrong tenant).",
        ["outcome"],
        registry=_REGISTRY,
    )
    SSE_RESUME_EVENTS_DELIVERED_TOTAL = Counter(
        "cyrenza_sse_resume_events_delivered_total",
        "Events sent from the resume endpoint (replay + live "
        "attach combined). Zero-frame resumes (Last-Event-ID == "
        "latest) also count a request but contribute 0 here.",
        registry=_REGISTRY,
    )

    # ---------------------------------------------------------------
    # Continuation hygiene — text dedup between continuation rounds.
    # ---------------------------------------------------------------
    CONTINUATION_JOIN_TRIM_TOTAL = Counter(
        "cyrenza_continuation_join_trim_total",
        "Times the stream layer trimmed duplicated text or a "
        "preamble between continuation rounds. ``kind`` is "
        "preamble | overlap.",
        ["agent_id", "kind"],
        registry=_REGISTRY,
    )

    # ---------------------------------------------------------------
    # Phase B — observability closure.
    #
    # Gauges populated by the scheduler's rollup job
    # (``cyrenza.observability.rollups.refresh_prometheus_gauges``) so
    # external Grafana dashboards can scrape the same numbers the
    # /admin/metrics/* endpoints serve.
    # ---------------------------------------------------------------
    FAILURE_RATE_24H_PCT = Gauge(
        "cyrenza_failure_rate_24h_pct",
        "Per-(tenant, agent, tool) failure rate over the last 24h, "
        "as a percentage (0-100). Updated hourly by the rollup job.",
        ["tenant_id", "agent_id", "tool_name"],
        registry=_REGISTRY,
    )
    COST_LAST_24H_USD = Gauge(
        "cyrenza_cost_last_24h_usd",
        "LLM spend in the last 24h, per (tenant_id, model_id). "
        "Updated hourly by the rollup job.",
        ["tenant_id", "model_id"],
        registry=_REGISTRY,
    )
    WATCHER_FIRES_7D = Gauge(
        "cyrenza_watcher_fires_7d",
        "Watcher firings over the last 7 days, per (tenant_id, "
        "watcher_id). Updated daily. Values > 10 indicate a hot "
        "watcher that may be tuning-candidate.",
        ["tenant_id", "watcher_id"],
        registry=_REGISTRY,
    )

    # ---------------------------------------------------------------
    # Phase B3 — agent behavioural drift.
    # ---------------------------------------------------------------
    AGENT_DRIFT_ALERTS_ACTIVE = Gauge(
        "cyrenza_agent_drift_alerts_active",
        "Active (unacknowledged) drift alerts per (agent_id, severity). "
        "Refreshed daily by the drift-check scheduler job.",
        ["agent_id", "severity"],
        registry=_REGISTRY,
    )
    AGENT_ARTIFACT_SUCCESS_RATE_24H = Gauge(
        "cyrenza_agent_artifact_success_rate_24h",
        "Per-agent artifact success rate (0-100) over the trailing "
        "24h, derived from reviewer outcomes. Refreshed by the daily "
        "drift-check scheduler job.",
        ["agent_id"],
        registry=_REGISTRY,
    )

    # ---------------------------------------------------------------
    # Remediation Phase 0 — counters installed to validate the silent-
    # failure fixes that land in Phases 1-6. Each SLO below is the
    # threshold a Prometheus alert should use; non-zero where SLO=0 is
    # always a bug; sustained breach of a % SLO is an SRE page.
    # ---------------------------------------------------------------

    # A1. Orphan [PROV:...] / [WEB:...] markers that the render pass
    # could not resolve to a ProvenanceRecord. Non-zero = Phase 1 fix
    # is firing. SLO: < 0.1% of rendered artifacts carry an orphan
    # marker (measured as rate(orphan_total) / rate(renders)).
    ARTIFACT_PROV_MARKER_ORPHAN_TOTAL = Counter(
        "cyrenza_artifact_prov_marker_orphan_total",
        "Citation markers whose target was not resolvable at render "
        "time. Rendered as '[?]' sentinel and surfaced as a major "
        "review issue (Remediation A1).",
        ["format", "marker_type"],  # format: docx|pdf|html|markdown|pptx|xlsx|csv|json|txt ; marker_type: prov|web
        registry=_REGISTRY,
    )

    # A6. Times the reviewer fell back to the generic prompt because
    # the industry-specialised reviewer YAML was missing from the
    # registry. The generic reviewer is still the real reviewer — this
    # just tracks specialist coverage. SLO: 0 in prod.
    ARTIFACT_REVIEWER_FALLBACK_PROMPT_USED_TOTAL = Counter(
        "cyrenza_artifact_reviewer_fallback_prompt_used_total",
        "Reviewer invocations that used the inline fallback system "
        "prompt (reviewer YAML missing from registry). Remediation "
        "A6 replaces this with a load-time assertion; non-zero here "
        "means a deploy is missing required agent definitions.",
        registry=_REGISTRY,
    )

    # B8. Reviewer returned a logically-contradictory verdict —
    # ``passed=false`` with no blocking/major issues (or vice versa).
    # Current handling silently recomputes; Phase 2b turns this into
    # a typed error. SLO: < 0.5% of reviewer calls.
    ARTIFACT_REVIEWER_VERDICT_CONTRADICTION_TOTAL = Counter(
        "cyrenza_artifact_reviewer_verdict_contradiction_total",
        "Reviewer verdicts where the ``passed`` boolean disagrees "
        "with the severity distribution of ``issues`` (Remediation "
        "B8). Non-zero rate suggests prompt confusion or model "
        "regression.",
        registry=_REGISTRY,
    )

    # A5. Exceptions raised inside the provenance-coverage gate. The
    # old code swallowed these silently and passed the gate; Phase 1
    # makes them typed errors. SLO: 0 (any tick is a bug in the gate
    # or the provenance module).
    ARTIFACT_PROVENANCE_GATE_EXCEPTION_TOTAL = Counter(
        "cyrenza_artifact_provenance_gate_exception_total",
        "Exceptions raised while evaluating the PROV-coverage gate. "
        "``stage`` is the specific failing step (import | parse | "
        "coverage | resolve). Remediation A5 — previously swallowed.",
        ["stage"],
        registry=_REGISTRY,
    )

    # A2 / Phase 2a. Classified reviewer-path failures. This is the
    # baseline the Phase 2b unified-engine contract builds on.
    # Classes: ``outage`` (LLM/network), ``parse_failed`` (malformed
    # JSON), ``industry_specialist_missing`` (fallback to generic
    # reviewer), ``contradiction`` (see B8).
    ARTIFACT_REVIEWER_FAILURE_CLASS_TOTAL = Counter(
        "cyrenza_artifact_reviewer_failure_class_total",
        "Reviewer-path failure attributions by class (Remediation A2 "
        "/ Phase 2a contract). Feeds the failure-classification "
        "recovery matrix.",
        ["class"],
        registry=_REGISTRY,
    )

    # A7 / B2. Web search provider errors, bucketed by class to give
    # ops visibility without logging raw provider exceptions (which
    # may contain auth material). Visibility-only — no SLO.
    WEB_SEARCH_PROVIDER_ERROR_TOTAL = Counter(
        "cyrenza_web_search_provider_error_total",
        "Web search provider errors by provider and error class "
        "(Remediation A7 / B2). ``error_class`` values: auth | "
        "transient_5xx | rate_limit | timeout | network | validation.",
        ["provider", "error_class"],
        registry=_REGISTRY,
    )

    # B1. Web search calls blocked by per-tenant rate limiting.
    # Visibility-only — no SLO, but spikes should correlate with
    # admin overrides.
    WEB_SEARCH_RATE_LIMIT_BLOCK_TOTAL = Counter(
        "cyrenza_web_search_rate_limit_block_total",
        "Web search calls rejected by per-tenant rate limits. "
        "``reason`` values: tenant_rpm | tenant_daily.",
        ["reason"],
        registry=_REGISTRY,
    )

    # B10. Firm-knowledge auto-ingest outcome. Durable queue
    # lifecycle. SLO: success / (success + dlq) >= 99%.
    # ``outcome`` values: enqueued | success | retry | dlq.
    ARTIFACT_FIRM_KNOWLEDGE_INGEST_OUTCOME_TOTAL = Counter(
        "cyrenza_artifact_firm_knowledge_ingest_outcome_total",
        "Firm-knowledge ingest lifecycle outcomes (Remediation B10 "
        "durable queue). success/dlq ratio is the SLO.",
        ["outcome"],
        registry=_REGISTRY,
    )

    # Phase 3 / Phase 4 shadow-diff instrumentation. Ticks when the
    # new citation render / quality gate would produce a different
    # result than the old one. Target: 0 structural differences for
    # artifacts without any [WEB:...] markers, by the end of the
    # shadow-diff window. ``stage`` values: render | quality_gate.
    ARTIFACT_CITATION_SHADOW_DIFF_TOTAL = Counter(
        "cyrenza_artifact_citation_shadow_diff_total",
        "Dual-emit shadow-diff counter: new vs old pipeline "
        "output differs (Remediation D2 / Phases 3 & 4 rollout).",
        ["stage"],
        registry=_REGISTRY,
    )

    # ---------------------------------------------------------------
    # Tranche 11 (Research Agent) — measurement floor for every T11
    # phase. Counters land first so every subsequent fix has a
    # dashboard to validate against. Help strings document the SLO
    # that a Prometheus alert should pivot on — no alert rule lives
    # in code, but the numbers in the help string are the contract.
    # ---------------------------------------------------------------

    # T11.P0 — web_search result cache lifecycle. The cache was added
    # in T11.P1+P2 to stop paying provider quota twice on identical
    # queries. ``result`` values: hit | miss | bypass (bypass = the
    # caller explicitly opted out). SLO: hit-rate ≥ 40% on repeated
    # agent research workflows; no absolute floor on misses.
    WEB_SEARCH_CACHE_TOTAL = Counter(
        "cyrenza_web_search_cache_total",
        "Redis-backed web_search cache lifecycle: hit / miss / "
        "bypass. Driven by cyrenza.tools._web_search_cache (T11.P1).",
        ["result"],
        registry=_REGISTRY,
    )

    # T11.P0 — near-duplicate collapse count per web_search
    # invocation. Tracks how aggressively the dedup layer rewrites
    # provider output. SLO-free; used to size the dedup cost and
    # to confirm the Phase T11.P1 shadow-diff window showed the
    # expected 10-15% collapse rate before full cutover.
    WEB_SEARCH_DEDUP_COLLAPSED_TOTAL = Counter(
        "cyrenza_web_search_dedup_collapsed_total",
        "Near-duplicate results collapsed by the T11.P1 dedup "
        "layer — either same canonical URL or title-similarity "
        "Jaccard ≥ 0.9 with domain-diversity preserved.",
        registry=_REGISTRY,
    )

    # T11.P0 — per-backend provider call counter. Drives the
    # "which specialist do agents actually reach for" view.
    # ``provider`` values: parallel_ai | serper | news_api |
    # federal_register | sec_edgar | court_listener | fred | iex.
    # ``intent`` values match the ``search_backend`` enum: general
    # | regulatory | legal | news | financial.
    WEB_SEARCH_PROVIDER_CALL_TOTAL = Counter(
        "cyrenza_web_search_provider_call_total",
        "Every web_search provider dispatch (T11.P3). One tick "
        "per upstream call; retries do NOT double-count.",
        ["provider", "intent"],
        registry=_REGISTRY,
    )

    # T11.P0 — web_fetch_url outcome. The new full-page fetch tool
    # hits a sidecar egress proxy and extracts article text. SLO:
    # success-rate ≥ 90%; blocked_proxy is a safety positive (SSRF
    # bait fired); timeout / too_large / parse_failed are the
    # failure tail we want to chart for product-quality purposes.
    WEB_FETCH_OUTCOME_TOTAL = Counter(
        "cyrenza_web_fetch_outcome_total",
        "Lifecycle outcomes for the T11.P2 web_fetch_url tool. "
        "``outcome``: success | blocked_proxy | timeout | too_large "
        "| parse_failed.",
        ["outcome"],
        registry=_REGISTRY,
    )

    # T11.P0 — trust-tier distribution on cited sources. The T11.P4
    # trust map classifies domains into tier_1 (primary, Reuters /
    # Bloomberg / SEC / CourtListener / ...), tier_2 (secondary
    # industry press), tier_3 (unclassified), untrusted (known-bad
    # or spam). SLO: ≥ 70% of cited sources on the eval dataset
    # should land in tier_1 or tier_2.
    WEB_SEARCH_TRUST_TIER_DISTRIBUTION = Counter(
        "cyrenza_web_search_trust_tier_distribution",
        "Trust-tier label applied to each web_search result "
        "(T11.P4). ``tier``: tier_1 | tier_2 | tier_3 | untrusted.",
        ["tier"],
        registry=_REGISTRY,
    )

    # T11.P0 — query → citation → reviewer-verdict attribution.
    # Ticks once per result that ends up cited in an artifact,
    # labelled by the provider that produced it and the final
    # reviewer verdict after any retries. Feeds the T12.P6 reviewer
    # rollup. SLO-free; used to answer "is NewsAPI worth paying
    # for" and "which providers' results survive the reviewer."
    WEB_SEARCH_CITATION_SURVIVAL_TOTAL = Counter(
        "cyrenza_web_search_citation_survival_total",
        "web_search results that ended up cited in a rendered "
        "artifact, bucketed by provider and the FINAL reviewer "
        "verdict (post-retry). ``reviewer_verdict``: passed | "
        "failed | not_reviewed.",
        ["provider", "reviewer_verdict"],
        registry=_REGISTRY,
    )

    # T11.P0 — FACT marker resolution. The T11.P5 [FACT:...] grammar
    # lives on MARKER_REGISTRY alongside [PROV:...] and [WEB:...]
    # and surfaces Serper knowledgeGraph / answerBox / aggregate
    # results as first-class citations. Labelled by the fact's
    # ``kind`` so we can chart which structured-facts source is
    # producing useful citations.
    ARTIFACT_FACT_MARKER_RESOLVED_TOTAL = Counter(
        "cyrenza_artifact_fact_marker_resolved_total",
        "FACT marker resolutions at render time (T11.P5). "
        "``kind``: knowledge_graph | answer_box | aggregate. "
        "Non-zero rates confirm the FACT grammar is being emitted "
        "and rendered end-to-end.",
        ["kind"],
        registry=_REGISTRY,
    )

    # T12.P2 — per-rule shadow-diff visibility for the V2 quality gate.
    # ``rule`` values: per_section_floor | claim_uncited | filler_density.
    # Ticks on each individual V2 rule that would have blocked the
    # artifact (independent of whether V1 let it through). Ops chart
    # this alongside ARTIFACT_CITATION_SHADOW_DIFF_TOTAL to tell which
    # tightening rule is driving the V1/V2 verdict diff.
    ARTIFACT_QUALITY_GATE_V2_RULE_TRIGGERED_TOTAL = Counter(
        "cyrenza_artifact_quality_gate_v2_rule_triggered_total",
        "V2 quality-gate rule fired on an artifact (T12.P2). "
        "``rule``: per_section_floor | claim_uncited | "
        "filler_density. Shadow mode — rule firing here does not "
        "block the artifact; it only signals the V1 gate would let "
        "through what V2 considers mediocre.",
        ["rule"],
        registry=_REGISTRY,
    )

    _METRICS_AVAILABLE = True

except ImportError:
    _METRICS_AVAILABLE = False
    logger.debug("prometheus_client not installed — metrics disabled")


# ---------------------------------------------------------------------------
# Convenience helpers (safe to call even if prometheus_client missing)
# ---------------------------------------------------------------------------

def record_request(method: str, endpoint: str, status: int) -> None:
    if _METRICS_AVAILABLE:
        REQUESTS_TOTAL.labels(method=method, endpoint=endpoint, status=str(status)).inc()


def record_pipeline_duration(agent_id: str, duration_seconds: float) -> None:
    if _METRICS_AVAILABLE:
        PIPELINE_DURATION.labels(agent_id=agent_id).observe(duration_seconds)


def stream_started() -> None:
    if _METRICS_AVAILABLE:
        ACTIVE_STREAMS.inc()


def stream_ended() -> None:
    if _METRICS_AVAILABLE:
        ACTIVE_STREAMS.dec()


def record_tool_call(tool_name: str, success: bool, duration_seconds: float) -> None:
    if _METRICS_AVAILABLE:
        s = "true" if success else "false"
        TOOL_DURATION.labels(tool_name=tool_name, success=s).observe(duration_seconds)
        TOOL_CALLS_TOTAL.labels(tool_name=tool_name, success=s).inc()


# Phase 4 — compatibility alias. The spec calls out
# `sse_tool_execution_seconds{tool_name, success}` as a canonical metric
# name. The recording is the same; this alias gives the caller that name
# without duplicating observations.
def record_sse_tool_execution(tool_name: str, success: bool, duration_seconds: float) -> None:
    """Alias for record_tool_call — satisfies `sse_tool_execution_seconds`
    in the Phase 4 spec. Prefer record_tool_call in new code."""
    record_tool_call(tool_name=tool_name, success=success, duration_seconds=duration_seconds)


# -------------------------------------------------------------------
# Master-plan metric recorders — Item 3 finishing work.
# Wrap the new metrics in safe helpers so call sites are one-liners
# and the whole thing degrades to no-op when prometheus_client isn't
# installed (mirrors the pattern used by record_tool_call etc.).
# -------------------------------------------------------------------


def record_artifact_synthesis_result(
    *,
    artifact_type: str,
    audience: str,
    latency_seconds: float,
    quality_score: float,
    word_count: int,
    retried: bool,
) -> None:
    """One-shot helper called by the synthesis engine when a result is
    returned (successful or retried-then-successful)."""
    if not _METRICS_AVAILABLE:
        return
    atype = (artifact_type or "unknown").lower()
    aud = (audience or "unknown").lower()
    ARTIFACT_SYNTHESIS_LATENCY.labels(
        artifact_type=atype, audience=aud,
    ).observe(max(0.0, latency_seconds))
    ARTIFACT_QUALITY_SCORE.labels(artifact_type=atype).observe(
        max(0.0, min(1.0, quality_score))
    )
    ARTIFACT_WORD_COUNT.labels(
        artifact_type=atype, audience=aud,
    ).observe(max(0, word_count))
    if retried:
        ARTIFACT_SYNTHESIS_RETRIES_TOTAL.labels(artifact_type=atype).inc()


def record_learning_edits_clustered(tenant_id: str, edit_type: str, count: int = 1) -> None:
    if _METRICS_AVAILABLE:
        LEARNING_EDITS_CLUSTERED_TOTAL.labels(
            tenant_id=tenant_id or "unknown",
            edit_type=(edit_type or "unknown").lower(),
        ).inc(max(0, count))


# Phase 5 — memory consolidation helpers.
def record_memory_consolidation(tenant_id: str) -> None:
    if _METRICS_AVAILABLE:
        MEMORY_CONSOLIDATIONS_TOTAL.labels(tenant_id=tenant_id or "unknown").inc()


def record_memory_consolidation_failure(tenant_id: str) -> None:
    if _METRICS_AVAILABLE:
        MEMORY_CONSOLIDATION_FAILURES_TOTAL.labels(tenant_id=tenant_id or "unknown").inc()


# Phase 4 — event-loop lag observability helpers.
def observe_event_loop_lag(seconds: float) -> None:
    """Update the event-loop lag gauge."""
    if _METRICS_AVAILABLE:
        EVENT_LOOP_LAG.set(max(0.0, seconds))


async def event_loop_lag_sampler(interval: float = 1.0) -> None:
    """Continuously sample event-loop lag. Intended to be launched as an
    asyncio task from the app lifespan; runs until cancelled.

    Reports the deviation between an expected 1-second sleep and the actual
    wall-clock time the loop took to resume the coroutine. Positive
    readings mean the loop was blocked during the sleep.
    """
    import asyncio
    import time

    while True:
        start = time.monotonic()
        try:
            await asyncio.sleep(interval)
        except asyncio.CancelledError:
            return
        elapsed = time.monotonic() - start
        lag = elapsed - interval
        observe_event_loop_lag(lag)


def record_tokens(model_id: str, input_tokens: int, output_tokens: int) -> None:
    if _METRICS_AVAILABLE:
        LLM_TOKENS_TOTAL.labels(model_id=model_id, token_type="input").inc(input_tokens)
        LLM_TOKENS_TOTAL.labels(model_id=model_id, token_type="output").inc(output_tokens)


def record_provider_fallback(from_provider: str, to_provider: str) -> None:
    if _METRICS_AVAILABLE:
        PROVIDER_FALLBACK_TOTAL.labels(
            from_provider=from_provider, to_provider=to_provider,
        ).inc()


def record_provider_error(provider: str) -> None:
    if _METRICS_AVAILABLE:
        PROVIDER_ERRORS_TOTAL.labels(provider=provider).inc()


def set_circuit_breaker_state(name: str, state: int) -> None:
    """0=closed, 1=open, 2=half-open."""
    if _METRICS_AVAILABLE:
        CIRCUIT_BREAKER_STATE.labels(name=name).set(state)


# ---------------------------------------------------------------------------
# Agent routing recorders
# ---------------------------------------------------------------------------

def record_routing_decision(
    source: str,
    confidence: float,
    industry: str,
    latency_seconds: float,
) -> None:
    """Record a routing decision.

    `source` should be one of: explicit, continuation, embedding, llm,
    workspace_default, fallback.

    Confidence tier is derived from raw cosine: high >= 0.65, medium >= 0.45,
    low otherwise. Explicit / continuation decisions always report 'high'.
    """
    if not _METRICS_AVAILABLE:
        return
    if source in ("explicit", "continuation"):
        tier = "high"
    elif confidence >= 0.65:
        tier = "high"
    elif confidence >= 0.45:
        tier = "medium"
    else:
        tier = "low"
    ROUTING_DECISIONS_TOTAL.labels(
        source=source, confidence_tier=tier, industry=industry,
    ).inc()
    ROUTING_LATENCY.labels(source=source).observe(latency_seconds)
    ROUTING_CONFIDENCE.labels(source=source).observe(confidence)


def record_routing_fallback(reason: str) -> None:
    if _METRICS_AVAILABLE:
        ROUTING_FALLBACKS_TOTAL.labels(reason=reason).inc()


def record_routing_misconfig(tenant_id: str) -> None:
    if _METRICS_AVAILABLE:
        ROUTING_MISCONFIG_TOTAL.labels(tenant_id=tenant_id).inc()


def record_routing_embedding_cache(hit: bool) -> None:
    if _METRICS_AVAILABLE:
        ROUTING_EMBEDDING_CACHE_TOTAL.labels(result="hit" if hit else "miss").inc()


def record_routing_llm_outcome(outcome: str) -> None:
    """outcome: accepted | rejected_membership | rejected_parse | timeout | rate_limited | circuit_open"""
    if _METRICS_AVAILABLE:
        ROUTING_LLM_CALLS_TOTAL.labels(outcome=outcome).inc()


def record_routing_ambiguous() -> None:
    if _METRICS_AVAILABLE:
        ROUTING_AMBIGUOUS_TOTAL.inc()


def set_routing_embeddings_ready(ready: bool) -> None:
    if _METRICS_AVAILABLE:
        ROUTING_EMBEDDINGS_READY.set(1 if ready else 0)


# ---------------------------------------------------------------------------
# Tranche 6 — tool / artifact / routing recorders
# ---------------------------------------------------------------------------

def record_tool_invocation(
    *, tool_name: str, tenant_id: str, outcome: str, duration_seconds: float,
) -> None:
    """Observe a tool call. Outcome values mirror
    :mod:`cyrenza.tools.tool_audit` (``ok`` / ``soft_fail`` / ``hard_fail``
    / ``redirected_to_batch``). Tenant label is kept short — labels with
    high cardinality hit Prometheus limits, so emit only the tenant slug."""
    if _METRICS_AVAILABLE:
        TOOL_INVOCATIONS_TOTAL.labels(
            tool_name=tool_name or "unknown",
            tenant_id=(tenant_id or "unknown")[:36],
            outcome=outcome or "unknown",
        ).inc()
        TOOL_INVOCATION_DURATION.labels(
            tool_name=tool_name or "unknown",
            tenant_id=(tenant_id or "unknown")[:36],
        ).observe(max(0.0, float(duration_seconds)))


def record_artifact_integrity_gate(reason: str) -> None:
    """Fired when :func:`verify_artifact_produced` rejects or the
    stream-layer defensive check rewrites a success into a warning."""
    if _METRICS_AVAILABLE:
        ARTIFACT_INTEGRITY_GATE_TRIGGERED_TOTAL.labels(
            reason=reason or "unknown",
        ).inc()


def record_batch_routing_redirected(
    *, from_tool: str, to_tool: str, agent_id: str | None,
) -> None:
    """Fired by the Phase C guardrails: fan-out overflow, soft nudge,
    hard ceiling, or meta-tool dispatch."""
    if _METRICS_AVAILABLE:
        BATCH_ROUTING_REDIRECTED_TOTAL.labels(
            from_tool=from_tool or "unknown",
            to_tool=to_tool or "batch_process",
            agent_id=(agent_id or "unknown")[:100],
        ).inc()


def record_vault_search_match_type(match_type: str) -> None:
    """Observe a vault_search hit's match_type (filename | semantic | hybrid)."""
    if _METRICS_AVAILABLE:
        VAULT_SEARCH_MATCH_TYPE_TOTAL.labels(
            match_type=match_type or "unknown",
        ).inc()


def record_thinking_visible_ratio(
    *, agent_id: str, ratio: float, violated: bool,
) -> None:
    """Observe the visible/thinking ratio for a completed response.
    ``violated`` is True when visible_tokens <= thinking_tokens, the
    "visible > thinking" contract violation case."""
    if _METRICS_AVAILABLE:
        THINKING_VISIBLE_RATIO.labels(
            agent_id=(agent_id or "unknown")[:100],
        ).observe(max(0.0, float(ratio)))
        if violated:
            THINKING_VISIBLE_VIOLATIONS_TOTAL.labels(
                agent_id=(agent_id or "unknown")[:100],
            ).inc()


# ---------------------------------------------------------------------------
# Tranche 7 recorders.
# ---------------------------------------------------------------------------

def record_delegation_depth_exceeded(
    *, from_agent: str | None, to_agent: str, tenant_id: str,
) -> None:
    """Called from ``delegate_to_agent`` when the chain is already at
    the configured ceiling. Also writes a ``tool_invocation_audit``
    row (see :mod:`cyrenza.tools.tool_audit`)."""
    if _METRICS_AVAILABLE:
        DELEGATION_DEPTH_EXCEEDED_TOTAL.labels(
            from_agent=(from_agent or "unknown")[:100],
            to_agent=(to_agent or "unknown")[:100],
            tenant_id=(tenant_id or "unknown")[:100],
        ).inc()


def record_thinking_visible_retry(*, agent_id: str) -> None:
    """Stream-layer hard gate fires a retry when the initial visible
    block violates the contract."""
    if _METRICS_AVAILABLE:
        THINKING_VISIBLE_RETRIES_TOTAL.labels(
            agent_id=(agent_id or "unknown")[:100],
        ).inc()


def record_embedding_budget_accounting_skipped(*, tenant_id: str) -> None:
    """Ledger write was skipped because the DB was unavailable."""
    if _METRICS_AVAILABLE:
        EMBEDDING_BUDGET_ACCOUNTING_SKIPPED_TOTAL.labels(
            tenant_id=(tenant_id or "unknown")[:100],
        ).inc()


def record_signed_url_issued(*, tenant_id: str) -> None:
    """Signed download URL was successfully issued."""
    if _METRICS_AVAILABLE:
        SIGNED_URL_ISSUED_TOTAL.labels(
            tenant_id=(tenant_id or "unknown")[:100],
        ).inc()


# ---------------------------------------------------------------------------
# Tranche 8 recorders — Firm Knowledge Moat.
# ---------------------------------------------------------------------------

def record_firm_knowledge_artifact_indexed(
    *, tenant_id: str, quality: str,
) -> None:
    """Loop A — Tranche 8. Fired when an artifact is auto-indexed
    into the tenant's firm-knowledge corpus."""
    if _METRICS_AVAILABLE:
        FIRM_KNOWLEDGE_ARTIFACTS_INDEXED_TOTAL.labels(
            tenant_id=(tenant_id or "unknown")[:100],
            quality=(quality or "high")[:20],
        ).inc()


def record_firm_knowledge_retrieval_hit(
    *, tenant_id: str, boost_applied: bool,
) -> None:
    """Loop A — Tranche 8. Fired once per rag_query call that
    surfaced at least one firm-generated hit."""
    if _METRICS_AVAILABLE:
        FIRM_KNOWLEDGE_RETRIEVAL_HITS_TOTAL.labels(
            tenant_id=(tenant_id or "unknown")[:100],
            boost_applied="true" if boost_applied else "false",
        ).inc()


def record_edit_cluster_created(*, tenant_id: str) -> None:
    """Loop B — Tranche 8. Fired when the refinement pipeline
    persists a new TenantPromptOverrideRow candidate."""
    if _METRICS_AVAILABLE:
        EDIT_CLUSTERS_CREATED_TOTAL.labels(
            tenant_id=(tenant_id or "unknown")[:100],
        ).inc()


def record_prompt_overrides_active(
    *, tenant_id: str, count: int,
) -> None:
    """Loop B — Tranche 8. Gauge reflecting the live override count
    that reached this prompt build."""
    if _METRICS_AVAILABLE:
        PROMPT_OVERRIDES_ACTIVE.labels(
            tenant_id=(tenant_id or "unknown")[:100],
        ).set(max(0, int(count)))


def record_correction_memory_saved(
    *, tenant_id: str, scope: str,
) -> None:
    """Loop C — Tranche 8. Fired when :func:`store_correction`
    persists a user_correction memory."""
    if _METRICS_AVAILABLE:
        CORRECTION_MEMORIES_SAVED_TOTAL.labels(
            tenant_id=(tenant_id or "unknown")[:100],
            scope=(scope or "workspace")[:20],
        ).inc()


# ---------------------------------------------------------------------------
# Tranche 9 recorders — Proof + Proactive.
# ---------------------------------------------------------------------------

def record_agent_eval_score(
    *, agent_id: str, dimension: str, score: float,
) -> None:
    """Set the latest eval-dimension gauge for an agent. Overwrites
    any prior value."""
    if _METRICS_AVAILABLE:
        AGENT_EVAL_SCORE.labels(
            agent_id=(agent_id or "unknown")[:100],
            dimension=(dimension or "unknown")[:32],
        ).set(max(0.0, min(10.0, float(score))))


def record_agent_eval_regression(*, agent_id: str) -> None:
    """One tick per regression-flagged eval row."""
    if _METRICS_AVAILABLE:
        AGENT_EVAL_REGRESSION_TOTAL.labels(
            agent_id=(agent_id or "unknown")[:100],
        ).inc()


def record_watcher_fired(
    *, tenant_id: str, watcher_type: str, severity: str,
) -> None:
    """One tick per :class:`WatcherFiringRow` written."""
    if _METRICS_AVAILABLE:
        WATCHER_FIRED_TOTAL.labels(
            tenant_id=(tenant_id or "unknown")[:100],
            watcher_type=(watcher_type or "unknown")[:32],
            severity=(severity or "normal")[:16],
        ).inc()


def record_deadline_extracted(*, tenant_id: str) -> None:
    """One tick per deadline pulled out of an ingested document."""
    if _METRICS_AVAILABLE:
        DEADLINE_EXTRACTED_TOTAL.labels(
            tenant_id=(tenant_id or "unknown")[:100],
        ).inc()


def record_notification_dispatched(
    *, tenant_id: str, severity: str, channel: str,
) -> None:
    """One tick per notification attempt (fire-row write, email send,
    slack post). Used to verify amplification channels are firing."""
    if _METRICS_AVAILABLE:
        NOTIFICATION_DISPATCHED_TOTAL.labels(
            tenant_id=(tenant_id or "unknown")[:100],
            severity=(severity or "normal")[:16],
            channel=(channel or "firing_row")[:20],
        ).inc()


# ---------------------------------------------------------------------------
# Tranche 10 recorders — Pro-Grade Deliverables.
# ---------------------------------------------------------------------------

def record_artifact_reviewer_passed(
    *, passed: bool, parse_failed: bool = False,
) -> None:
    """Reviewer verdict outcome — one tick per call."""
    if _METRICS_AVAILABLE:
        ARTIFACT_REVIEWER_PASSED_TOTAL.labels(
            passed="true" if passed else "false",
            parse_failed="true" if parse_failed else "false",
        ).inc()


def record_artifact_reviewer_issues(*, severity: str) -> None:
    """One tick per issue raised by the reviewer."""
    if _METRICS_AVAILABLE:
        ARTIFACT_REVIEWER_ISSUES_TOTAL.labels(
            severity=(severity or "minor")[:16],
        ).inc()


def record_artifact_reviewer_retry() -> None:
    """One tick per synthesis retry triggered by a failing review."""
    if _METRICS_AVAILABLE:
        ARTIFACT_REVIEWER_RETRIES_TOTAL.inc()


def record_artifact_provenance_records(
    *, tenant_id: str, count: int,
) -> None:
    """Bump the provenance-records counter by ``count`` for one
    artifact ingest."""
    if _METRICS_AVAILABLE:
        ARTIFACT_PROVENANCE_RECORDS_TOTAL.labels(
            tenant_id=(tenant_id or "unknown")[:100],
        ).inc(max(0, int(count)))


def record_artifact_provenance_coverage_gated() -> None:
    """One tick per synthesis run blocked by the provenance gate."""
    if _METRICS_AVAILABLE:
        ARTIFACT_PROVENANCE_COVERAGE_GATED_TOTAL.inc()


def record_artifact_prov_resolution_failure(
    *, tenant_id: str, reason: str,
) -> None:
    """Phase A4 — one fabricated-citation counter tick per PROV marker
    that failed Weaviate resolution. ``reason`` is ``chunk_not_found``
    or ``source_mismatch``."""
    if _METRICS_AVAILABLE:
        ARTIFACT_PROV_RESOLUTION_FAILED_TOTAL.labels(
            tenant_id=(tenant_id or "unknown")[:100],
            reason=(reason or "unknown")[:32],
        ).inc()


def record_tenant_spend_warning(*, tenant_id: str) -> None:
    """Phase A5 — tenant crossed the 80% daily-spend warn threshold."""
    if _METRICS_AVAILABLE:
        TENANT_SPEND_WARNING_TOTAL.labels(
            tenant_id=(tenant_id or "unknown")[:100],
        ).inc()


def record_tenant_spend_blocked(*, tenant_id: str) -> None:
    """Phase A5 — tenant hit 100% of the daily-spend limit; request
    rejected with HTTP 402."""
    if _METRICS_AVAILABLE:
        TENANT_SPEND_BLOCKED_TOTAL.labels(
            tenant_id=(tenant_id or "unknown")[:100],
        ).inc()


def record_intent_classification(
    *, intent: str, source: str, latency_seconds: float,
) -> None:
    """Phase A3 — one tick + one latency observation per intent call."""
    if _METRICS_AVAILABLE:
        INTENT_CLASSIFICATION_TOTAL.labels(
            intent=(intent or "unknown")[:32],
            source=(source or "unknown")[:32],
        ).inc()
        INTENT_CLASSIFIER_LATENCY.observe(max(0.0, latency_seconds))


def record_tool_choice_forced(*, reason: str) -> None:
    """Phase A3 — tick the counter when the pipeline imposes a
    non-auto tool_choice on a round."""
    if _METRICS_AVAILABLE:
        TOOL_CHOICE_FORCED_TOTAL.labels(
            reason=(reason or "unknown")[:32],
        ).inc()


def record_sse_stream_started() -> None:
    """Phase A1 — accumulator engaged for a new SSE stream."""
    if _METRICS_AVAILABLE:
        SSE_STREAM_STARTED_TOTAL.inc()


def record_sse_stream_finalised(*, status: str) -> None:
    """Phase A1 — accumulator finished (normally or otherwise)."""
    if _METRICS_AVAILABLE:
        SSE_STREAM_FINALISED_TOTAL.labels(
            status=(status or "unknown")[:24],
        ).inc()


def record_sse_resume_request(*, outcome: str) -> None:
    """Phase A1 — client hit the resume endpoint."""
    if _METRICS_AVAILABLE:
        SSE_RESUME_REQUESTS_TOTAL.labels(
            outcome=(outcome or "unknown")[:24],
        ).inc()


def record_sse_resume_events_delivered(count: int) -> None:
    """Phase A1 — bulk counter bump for events actually shipped by
    the resume endpoint (so dashboards can chart 'events replayed
    per resume request')."""
    if _METRICS_AVAILABLE and count > 0:
        SSE_RESUME_EVENTS_DELIVERED_TOTAL.inc(count)


def record_continuation_join_trim(
    *, agent_id: str, preamble_chars: int = 0, overlap_chars: int = 0,
) -> None:
    """One tick per kind of trim applied by the continuation join helper."""
    if not _METRICS_AVAILABLE:
        return
    label = (agent_id or "unknown")[:100]
    if preamble_chars:
        CONTINUATION_JOIN_TRIM_TOTAL.labels(
            agent_id=label, kind="preamble",
        ).inc()
    if overlap_chars:
        CONTINUATION_JOIN_TRIM_TOTAL.labels(
            agent_id=label, kind="overlap",
        ).inc()


# ---------------------------------------------------------------------------
# Phase B — gauge updaters. Called by the rollup job after each refresh
# so Grafana sees the same values the admin endpoints serve.
# ---------------------------------------------------------------------------


def update_failure_rate_24h_gauge(
    *, tenant_id: str, agent_id: str, tool_name: str, rate_pct: float,
) -> None:
    """Push the current 24h failure rate for one (tenant, agent, tool)
    triple. ``agent_id`` may be the empty string if the tool ran
    outside an agent context."""
    if _METRICS_AVAILABLE:
        FAILURE_RATE_24H_PCT.labels(
            tenant_id=(tenant_id or "unknown")[:100],
            agent_id=(agent_id or "")[:100],
            tool_name=(tool_name or "unknown")[:64],
        ).set(max(0.0, float(rate_pct)))


def update_cost_last_24h_gauge(
    *, tenant_id: str, model_id: str, cost_usd: float,
) -> None:
    """Push last-24h USD spend for one (tenant, model) pair."""
    if _METRICS_AVAILABLE:
        COST_LAST_24H_USD.labels(
            tenant_id=(tenant_id or "unknown")[:100],
            model_id=(model_id or "unknown")[:100],
        ).set(max(0.0, float(cost_usd)))


def update_watcher_fires_7d_gauge(
    *, tenant_id: str, watcher_id: str, count: int,
) -> None:
    """Push the 7d firing count for one watcher. Hot watchers
    (count > 10) will show up at the top of Grafana sorts."""
    if _METRICS_AVAILABLE:
        WATCHER_FIRES_7D.labels(
            tenant_id=(tenant_id or "unknown")[:100],
            watcher_id=(watcher_id or "unknown")[:100],
        ).set(max(0, int(count)))


def update_drift_alerts_gauge(
    *, agent_id: str, severity: str, count: int,
) -> None:
    """Phase B3 — push the active-alert count for one (agent, severity)
    pair. Called by the daily drift-check job after each run."""
    if _METRICS_AVAILABLE:
        AGENT_DRIFT_ALERTS_ACTIVE.labels(
            agent_id=(agent_id or "unknown")[:100],
            severity=(severity or "unknown")[:16],
        ).set(max(0, int(count)))


def update_agent_artifact_success_gauge(
    *, agent_id: str, rate_pct: float,
) -> None:
    """Phase B3 — push the trailing-24h artifact success rate for one
    agent. Called by the daily drift-check job alongside the drift-
    alert gauge refresh so Grafana sees both values in sync."""
    if _METRICS_AVAILABLE:
        AGENT_ARTIFACT_SUCCESS_RATE_24H.labels(
            agent_id=(agent_id or "unknown")[:100],
        ).set(max(0.0, min(100.0, float(rate_pct))))


# ---------------------------------------------------------------------------
# Remediation Phase 0 recorders. Counter definitions live in the
# prometheus_client import block above; these are the call-site
# one-liners that the Phase 1-6 fixes wire up.
# ---------------------------------------------------------------------------


def record_artifact_prov_marker_orphan(
    *, format: str, marker_type: str = "prov",
) -> None:
    """A1 — renderer encountered a citation marker with no resolvable
    ProvenanceRecord. Sentinel is emitted in place; reviewer surfaces
    the orphan as a major issue."""
    if _METRICS_AVAILABLE:
        ARTIFACT_PROV_MARKER_ORPHAN_TOTAL.labels(
            format=(format or "unknown")[:16],
            marker_type=(marker_type or "prov")[:16],
        ).inc()


def record_artifact_reviewer_fallback_prompt_used() -> None:
    """A6 — reviewer ran with the inline 2-sentence fallback prompt
    because the expected YAML was not in the registry. SLO: 0."""
    if _METRICS_AVAILABLE:
        ARTIFACT_REVIEWER_FALLBACK_PROMPT_USED_TOTAL.inc()


def record_artifact_reviewer_verdict_contradiction() -> None:
    """B8 — reviewer returned passed=false with no blocking/major
    issues (or inverse). Tick both in Phase 1 (recomputed flip-to-pass)
    and Phase 2b (typed error)."""
    if _METRICS_AVAILABLE:
        ARTIFACT_REVIEWER_VERDICT_CONTRADICTION_TOTAL.inc()


def record_artifact_provenance_gate_exception(*, stage: str) -> None:
    """A5 — previously-swallowed exception inside the PROV-coverage
    gate. ``stage``: import | parse | coverage | resolve."""
    if _METRICS_AVAILABLE:
        ARTIFACT_PROVENANCE_GATE_EXCEPTION_TOTAL.labels(
            stage=(stage or "unknown")[:32],
        ).inc()


def record_artifact_reviewer_failure_class(*, failure_class: str) -> None:
    """A2 / Phase 2a — attribute reviewer-path failures to a class.
    ``failure_class``: outage | parse_failed | industry_specialist_missing
    | contradiction."""
    if _METRICS_AVAILABLE:
        ARTIFACT_REVIEWER_FAILURE_CLASS_TOTAL.labels(
            **{"class": (failure_class or "unknown")[:32]},
        ).inc()


def record_web_search_provider_error(
    *, provider: str, error_class: str,
) -> None:
    """A7 / B2 — provider-side error bucket. Never pass raw exception
    text here; map into an error_class first (see _redact helper in
    web_search.py)."""
    if _METRICS_AVAILABLE:
        WEB_SEARCH_PROVIDER_ERROR_TOTAL.labels(
            provider=(provider or "unknown")[:32],
            error_class=(error_class or "unknown")[:32],
        ).inc()


def record_web_search_rate_limit_block(*, reason: str) -> None:
    """B1 — web_search call rejected by per-tenant rate limiter.
    ``reason``: tenant_rpm | tenant_daily."""
    if _METRICS_AVAILABLE:
        WEB_SEARCH_RATE_LIMIT_BLOCK_TOTAL.labels(
            reason=(reason or "unknown")[:32],
        ).inc()


def record_artifact_firm_knowledge_ingest_outcome(*, outcome: str) -> None:
    """B10 — durable queue lifecycle tick.
    ``outcome``: enqueued | success | retry | dlq."""
    if _METRICS_AVAILABLE:
        ARTIFACT_FIRM_KNOWLEDGE_INGEST_OUTCOME_TOTAL.labels(
            outcome=(outcome or "unknown")[:16],
        ).inc()


def record_artifact_citation_shadow_diff(*, stage: str) -> None:
    """Phases 3 & 4 rollout — tick when dual-emit sees a structural
    diff between old and new behavior. ``stage``: render | quality_gate."""
    if _METRICS_AVAILABLE:
        ARTIFACT_CITATION_SHADOW_DIFF_TOTAL.labels(
            stage=(stage or "unknown")[:32],
        ).inc()


# ---------------------------------------------------------------------------
# Tranche 11 recorders — Research Agent observability floor.
# Every T11.P0 counter has a one-line helper so call sites stay
# terse and degrade to no-ops when prometheus_client is absent.
# ---------------------------------------------------------------------------


def record_web_search_cache(*, result: str) -> None:
    """T11.P0 — web_search cache lifecycle.
    ``result``: hit | miss | bypass."""
    if _METRICS_AVAILABLE:
        WEB_SEARCH_CACHE_TOTAL.labels(
            result=(result or "unknown")[:16],
        ).inc()


def record_web_search_dedup_collapsed(count: int = 1) -> None:
    """T11.P0 — number of near-duplicate results the dedup layer
    collapsed. Accepts an explicit count so a single dedup pass
    that dropped N duplicates ticks N, not 1."""
    if _METRICS_AVAILABLE and count > 0:
        WEB_SEARCH_DEDUP_COLLAPSED_TOTAL.inc(int(count))


def record_web_search_provider_call(*, provider: str, intent: str) -> None:
    """T11.P0 — one tick per upstream provider dispatch.
    ``provider``: parallel_ai | serper | news_api | federal_register |
    sec_edgar | court_listener | fred | iex.
    ``intent``: general | regulatory | legal | news | financial."""
    if _METRICS_AVAILABLE:
        WEB_SEARCH_PROVIDER_CALL_TOTAL.labels(
            provider=(provider or "unknown")[:32],
            intent=(intent or "unknown")[:16],
        ).inc()


def record_web_fetch_outcome(*, outcome: str) -> None:
    """T11.P0 — web_fetch_url lifecycle outcome.
    ``outcome``: success | blocked_proxy | timeout | too_large |
    parse_failed."""
    if _METRICS_AVAILABLE:
        WEB_FETCH_OUTCOME_TOTAL.labels(
            outcome=(outcome or "unknown")[:24],
        ).inc()


def record_web_search_trust_tier(*, tier: str) -> None:
    """T11.P0 — trust-tier classification for a single web_search
    result. ``tier``: tier_1 | tier_2 | tier_3 | untrusted."""
    if _METRICS_AVAILABLE:
        WEB_SEARCH_TRUST_TIER_DISTRIBUTION.labels(
            tier=(tier or "unknown")[:16],
        ).inc()


def record_web_search_citation_survival(
    *, provider: str, reviewer_verdict: str,
) -> None:
    """T11.P0 — web_search result survived to a shipped artifact
    AND saw a reviewer verdict. ``reviewer_verdict``: passed |
    failed | not_reviewed."""
    if _METRICS_AVAILABLE:
        WEB_SEARCH_CITATION_SURVIVAL_TOTAL.labels(
            provider=(provider or "unknown")[:32],
            reviewer_verdict=(reviewer_verdict or "unknown")[:16],
        ).inc()


def record_artifact_fact_marker_resolved(*, kind: str) -> None:
    """T11.P0 — FACT marker substitution at render time.
    ``kind``: knowledge_graph | answer_box | aggregate."""
    if _METRICS_AVAILABLE:
        ARTIFACT_FACT_MARKER_RESOLVED_TOTAL.labels(
            kind=(kind or "unknown")[:24],
        ).inc()


def record_artifact_quality_gate_v2_rule_triggered(*, rule: str) -> None:
    """T12.P2 — one of the V2 quality-gate rules fired.
    ``rule``: per_section_floor | claim_uncited | filler_density.
    Shadow-only — firing doesn't block the artifact, it tells ops
    which rule would start rejecting when V2 goes canonical."""
    if _METRICS_AVAILABLE:
        ARTIFACT_QUALITY_GATE_V2_RULE_TRIGGERED_TOTAL.labels(
            rule=(rule or "unknown")[:32],
        ).inc()
