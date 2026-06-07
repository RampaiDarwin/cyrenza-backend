"""
Prometheus metrics for Cyrenza.
Non-invasive: import and increment at call sites. No-op if disabled.
"""

from __future__ import annotations

import asyncio
import time as _time
from dataclasses import dataclass

import structlog

logger = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# Metric definitions (created once at module load)
# ---------------------------------------------------------------------------

try:
    from prometheus_client import REGISTRY, CollectorRegistry, Counter, Gauge, Histogram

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

    # R8 — rounds-per-turn histogram. The agentic loop caps at
    # MAX_TOOL_ROUNDS=25, but real traffic rarely needs more than
    # a handful. Observing the natural exit point (no more tools
    # called) gives the p99 we need before lowering the cap.
    PIPELINE_ROUNDS = Histogram(
        "cyrenza_pipeline_rounds",
        "Number of agentic-loop rounds used per stream before the "
        "model stopped calling tools (natural exit). Feeds the "
        "R8 cap-lowering decision.",
        ["agent_id"],
        buckets=[1, 2, 3, 5, 8, 12, 16, 20, 25],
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

    # DE Phase 1 — loud generic fallback. Ticks when a requested
    # artifact_type resolves to NO named template and synthesis degrades to
    # the generic 'report' skeleton. A non-zero rate means users are asking
    # for documents the platform does not yet know as named types (the
    # silent root cause of "generic deliverables"). No requested_type label
    # — it's unbounded; the type goes to the structured log instead.
    ARTIFACT_GENERIC_FALLBACK_TOTAL = Counter(
        "cyrenza_artifact_generic_fallback_total",
        "create_artifact requests that degraded to the generic 'report' "
        "skeleton because the requested artifact_type matched no named "
        "template",
        registry=_REGISTRY,
    )

    # Product Rethink (reviewer demotion) — SHADOW rehearsal. The editorial
    # reviewer still runs on every artifact; this records what the
    # exception-trigger gate WOULD have decided alongside the reviewer's actual
    # verdict. The cell to watch is would_skip=true & reviewer_flagged=true:
    # artifacts the gate would have skipped but the reviewer actually caught —
    # the false-skip rate that decides whether the demotion is safe. Bounded
    # cardinality: 2 x 2 x 3 series.
    REVIEWER_GATING_SHADOW_TOTAL = Counter(
        "cyrenza_reviewer_gating_shadow_total",
        "Shadow rehearsal of the reviewer demotion: would the exception-trigger "
        "gate have skipped this reviewer call, and did the reviewer actually "
        "flag a blocking/major issue",
        ["would_skip", "reviewer_flagged", "reason"],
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
        "Total tool invocations (create_artifact / vault_* / batch_process / vault_analyze_folder)",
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
    BATCH_PHASE_DURATION_SECONDS = Histogram(
        "cyrenza_batch_phase_duration_seconds",
        "Per-phase latency of batch_process tool execution",
        ["phase", "agent_industry"],
        buckets=[0.1, 0.5, 1, 2, 5, 10, 30, 60, 120, 300],
        registry=_REGISTRY,
    )
    BATCH_PHASE_OUTCOME_TOTAL = Counter(
        "cyrenza_batch_phase_outcome_total",
        "Batch phase execution outcome (success | error) per phase",
        ["phase", "status"],
        registry=_REGISTRY,
    )
    BATCH_EXTRACT_SUCCESS_RATIO = Histogram(
        "cyrenza_batch_extract_success_ratio",
        "Fraction of target documents successfully extracted per batch run",
        ["agent_industry"],
        buckets=[0.0, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99, 1.0],
        registry=_REGISTRY,
    )
    BATCH_ADMISSION_REJECTED_TOTAL = Counter(
        "cyrenza_batch_admission_rejected_total",
        "Batch admission rejections by reason "
        "(quota | spend | concurrency | invalid | timeout)",
        ["reason"],
        registry=_REGISTRY,
    )

    # R7 — per-request cost preflight refusals. Distinct from the
    # post-hoc 402 gate so alerting can track "caught by preflight"
    # vs "caught after the fact". ``site`` ∈ {batch, delegate};
    # ``tenant_id`` is passed through TENANT_LABEL_CAP so cardinality
    # stays bounded.
    PREFLIGHT_BLOCKED_TOTAL = Counter(
        "cyrenza_preflight_blocked_total",
        "Projected-spend preflight refusals. ``site`` identifies "
        "the call-site (``batch`` or ``delegate``).",
        ["tenant_id", "site"],
        registry=_REGISTRY,
    )

    # R4 — escalate_tier ceiling hit counter. escalate_tier() returns
    # the same tier when already at the top of the ladder, which
    # makes the "unconditional escalation" contract (CLAUDE.md
    # principle #8) silently dishonest at ceiling. Make the no-op
    # observable so ops can decide whether frontier needs to become
    # a real distinct tier.
    ESCALATE_TIER_CEILING_HITS = Counter(
        "cyrenza_escalate_tier_ceiling_hits_total",
        "Count of escalate_tier() calls that resolved to the same "
        "tier because the ladder had no higher rung. Emitted once "
        "per ceiling hit; the tier label is the ceiling tier "
        "(normally ``frontier``).",
        ["tier"],
        registry=_REGISTRY,
    )

    # R2 — per-artifact-type reviewer tier override. Tracks which
    # tier actually ran per artifact type so dashboards show when the
    # new cheap-by-default route is taking traffic (and whether any
    # artifact type is still pinned at expert). ``artifact_type`` is
    # free-form tenant input so cardinality is bounded via a length
    # cap rather than a known enum — the pin-list keeps real traffic
    # well under the cap.
    REVIEWER_TIER_USED_TOTAL = Counter(
        "cyrenza_reviewer_tier_used_total",
        "Reviewer invocations by resolved tier + artifact_type. The "
        "``tier`` label is the tier that actually ran (``advanced`` "
        "/ ``expert``); shadow-sample runs don't tick this.",
        ["artifact_type", "tier"],
        registry=_REGISTRY,
    )
    # R2 — shadow-diff between the new cheap tier and the old expert
    # tier. Sampled at reviewer_shadow_sample_rate in prod (bellwether
    # at 100%). ``outcome`` ∈ {agree, new_missed_blocking,
    # new_missed_major, new_caught_extra, parse_differ}.
    # new_missed_* is the alarm — it says Sonnet missed something
    # Opus caught. new_caught_extra is information-only (primary
    # found something shadow didn't). agree is the desired path.
    REVIEWER_SHADOW_DIFF_TOTAL = Counter(
        "cyrenza_reviewer_shadow_diff_total",
        "Per-sample shadow-diff outcomes between the primary "
        "reviewer tier and the ``expert`` shadow. ``outcome`` ∈ "
        "{agree, new_missed_blocking, new_missed_major, "
        "new_caught_extra, parse_differ}.",
        ["artifact_type", "outcome"],
        registry=_REGISTRY,
    )
    # R2 — cumulative shadow-sample cost. An alert at 2% of reviewer
    # total spend trips if sample rate is misconfigured; the counter
    # gives the ops-side signal instead of relying on the percentage
    # math staying correct.
    REVIEWER_SHADOW_SAMPLE_COST_USD = Counter(
        "cyrenza_reviewer_shadow_sample_cost_usd",
        "Estimated USD spent on the shadow-diff sample pass at the "
        "expert tier. Used to bound the shadow-diff overhead.",
        ["artifact_type"],
        registry=_REGISTRY,
    )

    # R3 — per-artifact-type synthesis tier override. Parallels the
    # R2 reviewer surface. Tracks which tier actually ran per
    # artifact type.
    SYNTHESIS_TIER_USED_TOTAL = Counter(
        "cyrenza_synthesis_tier_used_total",
        "Synthesis invocations by resolved tier + artifact_type. "
        "The ``tier`` label is the tier that actually ran; shadow "
        "sample runs don't tick this.",
        ["artifact_type", "tier"],
        registry=_REGISTRY,
    )
    # R3 — shadow-diff between the new cheap tier and the old expert
    # tier on synthesis. Sampled at synthesis_shadow_sample_rate in
    # prod (bellwether at 100%). ``outcome`` ∈ {agree,
    # section_count_differ, heading_set_differ,
    # prov_marker_count_diverges_gt_10pct, quality_score_diff_gt_0_1}.
    # ``quality_score_diff_gt_0_1`` is the alarm — shadow scored
    # notably higher than primary. Structural diffs
    # (heading/section) are the secondary signal.
    SYNTHESIS_SHADOW_DIFF_TOTAL = Counter(
        "cyrenza_synthesis_shadow_diff_total",
        "Per-sample synthesis shadow-diff outcomes between the "
        "primary tier and the ``expert`` shadow. ``outcome`` ∈ "
        "{agree, section_count_differ, heading_set_differ, "
        "prov_marker_count_diverges_gt_10pct, "
        "quality_score_diff_gt_0_1}.",
        ["artifact_type", "outcome"],
        registry=_REGISTRY,
    )
    # R3 — cumulative shadow-sample cost on synthesis.
    SYNTHESIS_SHADOW_SAMPLE_COST_USD = Counter(
        "cyrenza_synthesis_shadow_sample_cost_usd",
        "Estimated USD spent on the synthesis shadow-diff sample "
        "pass at the expert tier. Used to bound shadow-diff "
        "overhead.",
        ["artifact_type"],
        registry=_REGISTRY,
    )
    BATCH_TIMEOUT_TOTAL = Counter(
        "cyrenza_batch_timeout_total",
        "Batches that hit the overall batch_total_timeout_seconds ceiling",
        ["agent_industry"],
        registry=_REGISTRY,
    )
    TOOL_LOOP_WEIGHTED_COUNT = Histogram(
        "cyrenza_tool_loop_weighted_count",
        "Weighted tool-call count per turn (batch_process weighted by "
        "len(file_ids) / 10; all other tools count as 1)",
        ["tool"],
        buckets=[0.5, 1, 2, 3, 5, 8, 12, 20, 50],
        registry=_REGISTRY,
    )

    # Tier B1 — corpus-scale analysis (hierarchical.py).
    CORPUS_CLUSTER_COUNT = Histogram(
        "cyrenza_corpus_cluster_count",
        "Number of clusters produced by the corpus clustering step",
        ["agent_industry"],
        buckets=[1, 2, 5, 10, 25, 50, 100, 250, 500],
        registry=_REGISTRY,
    )
    CORPUS_RECURSION_DEPTH = Histogram(
        "cyrenza_corpus_recursion_depth",
        "Number of map-reduce levels a corpus analysis went through "
        "(1 = single pass over clusters; 2 = pyramid-synthesis of "
        "cluster summaries)",
        ["agent_industry"],
        buckets=[1, 2, 3, 4, 5],
        registry=_REGISTRY,
    )
    CORPUS_TOTAL_DOCUMENTS = Histogram(
        "cyrenza_corpus_total_documents",
        "Size of the file_ids input to a vault_analyze_corpus run",
        ["agent_industry"],
        buckets=[10, 100, 500, 1_000, 5_000, 10_000, 25_000, 100_000],
        registry=_REGISTRY,
    )

    # Tier D1 — depth polish.
    BATCH_PRIOR_PATTERNS_INJECTED_TOTAL = Counter(
        "cyrenza_batch_prior_patterns_injected_total",
        "Batch runs where the planner retrieved prior-batch "
        "patterns from firm-knowledge RAG and injected them into "
        "the extraction prompt",
        ["agent_industry"],
        registry=_REGISTRY,
    )
    BATCH_LOW_CONFIDENCE_RETRY_TOTAL = Counter(
        "cyrenza_batch_low_confidence_retry_total",
        "Document extractions re-queued for a tier-escalated retry "
        "because mean confidence fell below the low-confidence "
        "threshold",
        ["agent_industry"],
        registry=_REGISTRY,
    )

    # Tier C1 — document-entity graph.
    DOCUMENT_ENTITIES_EXTRACTED_TOTAL = Counter(
        "cyrenza_document_entities_extracted_total",
        "Entity mentions extracted from ingested documents",
        ["tenant_id"],
        registry=_REGISTRY,
    )
    VAULT_ENTITY_SEARCH_TOTAL = Counter(
        "cyrenza_vault_entity_search_total",
        "vault_entity_search tool invocations by query mode "
        "(by_entity | related_to_document | entities_in_document)",
        ["mode"],
        registry=_REGISTRY,
    )

    # Tier E5 — corpus-budget approval override.
    CORPUS_BUDGET_APPROVAL_CONSUMED_TOTAL = Counter(
        "cyrenza_corpus_budget_approval_consumed_total",
        "Corpus-budget approvals consumed at admission time "
        "(tenant_id-labeled for per-tenant spend forensics)",
        ["tenant_id"],
        registry=_REGISTRY,
    )

    # Tier E1 — per-cluster narrative pass.
    CORPUS_CLUSTER_NARRATIVE_TOTAL = Counter(
        "cyrenza_corpus_cluster_narrative_total",
        "Per-cluster narrative LLM calls by outcome "
        "(success | empty | error)",
        ["agent_industry", "outcome"],
        registry=_REGISTRY,
    )

    # Tier E2 — pyramid synthesis + corpus-level DOCX deliverable.
    CORPUS_ARTIFACT_RENDERED_TOTAL = Counter(
        "cyrenza_corpus_artifact_rendered_total",
        "Corpus-level DOCX deliverables successfully rendered + "
        "persisted",
        ["agent_industry"],
        registry=_REGISTRY,
    )

    # Tier E3 — cluster drill-down tool invocations.
    CORPUS_CLUSTER_DRILL_DOWN_TOTAL = Counter(
        "cyrenza_corpus_cluster_drill_down_total",
        "vault_corpus_cluster_details tool invocations — agent "
        "navigation from corpus aggregate into per-cluster detail",
        registry=_REGISTRY,
    )

    # Tier F1 — Anthropic prompt-prefix cache usage.
    LLM_PROMPT_CACHE_TOKENS_TOTAL = Counter(
        "cyrenza_llm_prompt_cache_tokens_total",
        "Prompt-cache token counts emitted by providers that support "
        "it (Anthropic). ``outcome`` is ``cache_read`` (hit, billed "
        "~10%) or ``cache_creation`` (miss, first-pass load)",
        ["provider", "outcome"],
        registry=_REGISTRY,
    )

    # Tier F2 — hi-fi OCR retry for low-confidence rows.
    BATCH_HI_FI_OCR_RETRY_TOTAL = Counter(
        "cyrenza_batch_hi_fi_ocr_retry_total",
        "Low-confidence batch rows re-read with hi-fi OCR before "
        "escalating the LLM tier (DPI 600 + vision-LLM fallback "
        "forced on)",
        ["agent_industry"],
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
    ANNOUNCE_WITHOUT_TOOL_RETRIES_TOTAL = Counter(
        "cyrenza_announce_without_tool_retries_total",
        "Number of times the stream layer re-invoked the LLM because "
        "the first response announced a tool call (\"I'll search…\") "
        "but no tool was actually called this round (discipline gate, "
        "2026-05)",
        ["agent_id"],
        registry=_REGISTRY,
    )
    PRODUCTION_GATE_RETRIES_TOTAL = Counter(
        "cyrenza_production_gate_retries_total",
        "Number of times the stream layer re-invoked the LLM because "
        "the agent declared produces + intent_artifact_expected was "
        "True but no create_artifact call succeeded this turn "
        "(production gate, 2026-05-11)",
        ["agent_id"],
        registry=_REGISTRY,
    )
    PAST_TENSE_FABRICATION_RETRIES_TOTAL = Counter(
        "cyrenza_past_tense_fabrication_retries_total",
        "Number of times the stream layer re-invoked the LLM because "
        "the visible text claimed past tool work (\"I searched the "
        "vault\", \"I found three items\") in a turn with zero tool "
        "calls (discipline gate, 2026-05-11)",
        ["agent_id"],
        registry=_REGISTRY,
    )
    DENIAL_VERIFICATION_RETRIES_TOTAL = Counter(
        "cyrenza_denial_verification_retries_total",
        "Number of times the stream layer re-invoked the LLM because "
        "the visible text made a categorical denial of prior firm work "
        "without a firm_knowledge_check / firm_knowledge_corpus_search "
        "call this turn (Verification-Before-Denial gate, #28 2026-06-05)",
        ["agent_id"],
        registry=_REGISTRY,
    )
    # Gate 9 — chat-path reviewer (2026-05-11). The reviewer fires on
    # every eligible turn (post-loop, after streaming). We track each
    # issue class separately so dashboards can pivot by failure mode.
    CHAT_REVIEWER_RUNS_TOTAL = Counter(
        "cyrenza_chat_reviewer_runs_total",
        "Total chat-path reviewer invocations, split by terminal "
        "verdict (passed / failed / not_reviewed / skipped). "
        "not_reviewed = fail-open path (judge error, parse failure). "
        "skipped = pre-flight skip (short text, fast-path, "
        "artifact-was-produced).",
        ["agent_id", "verdict"],
        registry=_REGISTRY,
    )
    CHAT_REVIEWER_ISSUES_TOTAL = Counter(
        "cyrenza_chat_reviewer_issues_total",
        "Discipline issues found by the chat-path reviewer, split by "
        "issue class and severity. Useful for trending which failure "
        "mode is most prevalent per agent.",
        ["agent_id", "issue_class", "severity"],
        registry=_REGISTRY,
    )
    CHAT_REVIEWER_DURATION_SECONDS = Histogram(
        "cyrenza_chat_reviewer_duration_seconds",
        "Wall-clock time for the chat-path reviewer haiku call. "
        "Measured post-stream so it doesn't block the visible "
        "response. Used to size the cost envelope.",
        ["agent_id"],
        registry=_REGISTRY,
        buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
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
    # R9 — judge resolution mode per dataset run. ``mode`` is:
    #   * ``ensemble``      — fell through to settings.eval_judge_models list
    #   * ``single``        — fell through to settings.eval_judge_model single string
    #   * ``override_list`` — dataset YAML declared its own ``judges:``
    #   * ``override_single`` — caller passed an explicit ``judge_model`` kwarg
    # Lets ops see which datasets have opted into cheaper per-agent
    # judge configs versus which are still running the default trio.
    EVAL_JUDGE_MODE_TOTAL = Counter(
        "cyrenza_eval_judge_mode_total",
        "Eval judge resolution mode, ticked once per score_response call. "
        "``mode ∈ {ensemble, single, override_list, override_single}``.",
        ["dataset", "mode"],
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
    # Code-keyed counter — added 2026-04 alongside the
    # Verification-Before-Denial guardrail so we can detect drift on
    # specific reviewer issue codes (especially ``prior_firm_work_contradiction``)
    # without scanning the JSONB rollup. Cardinality is bounded by the
    # finite issue-code vocabulary the reviewer prompts emit.
    ARTIFACT_REVIEWER_ISSUE_CODE_TOTAL = Counter(
        "cyrenza_artifact_reviewer_issue_code_total",
        "Issues raised by the reviewer agent, broken down by issue "
        "code (e.g. prior_firm_work_contradiction, "
        "prov_marker_orphan_rendered, conviction_below_floor).",
        ["code", "severity"],
        registry=_REGISTRY,
    )
    # 2026-05-19 — generic-flag suppression. Ticks when a blocking/major
    # reviewer issue is downgraded to minor because it lacks a specific
    # location + evidence (empty / bare-label location, or a hedge
    # description with no concrete anchor). Lets us watch how often
    # reviewers emit non-actionable noise without scanning the rollup.
    ARTIFACT_REVIEWER_GENERIC_REJECTED_TOTAL = Counter(
        "cyrenza_artifact_reviewer_generic_rejected_total",
        "Blocking/major reviewer issues downgraded to minor for lacking "
        "a specific location + evidence, by original severity.",
        ["original_severity"],
        registry=_REGISTRY,
    )
    # Denial-class counter — added 2026-04 alongside the
    # Verification-Before-Denial guardrail. Ticks when an agent runs
    # firm_knowledge_check and gets zero hits ("absent_results") or the
    # tool itself errors ("tool_error"). Forensic counter — used to
    # spot-check whether agent denials match firm-knowledge state.
    AGENT_DENIAL_CLASS_TOTAL = Counter(
        "cyrenza_agent_denial_class_total",
        "Denial-class outputs from agents — when firm_knowledge_check "
        "returns no prior firm work for a topic the agent would have "
        "had to deny knowledge of, or when the verification tool itself "
        "errored.",
        ["denial_class", "tool_name"],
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
    # Phase 1 — streaming citation lifecycle. Counts the three-kind
    # citation markers the StreamCitationBuffer extracted from the
    # assistant's visible text. ``kind`` mirrors InlineCitation.kind:
    # prov (vault), web, fact.
    # ---------------------------------------------------------------
    STREAM_CITATIONS_EMITTED_TOTAL = Counter(
        "cyrenza_stream_citations_emitted_total",
        "Inline citation markers substituted into the streamed text "
        "by the chat pipeline's StreamCitationBuffer. One tick per "
        "first-appearance of a unique (kind, marker_id) — repeats "
        "reuse the ordinal and do not double-count.",
        ["kind"],
        registry=_REGISTRY,
    )
    STREAM_CITATION_ORPHAN_TOTAL = Counter(
        "cyrenza_stream_citation_orphan_total",
        "Inline citations whose chunk_id / url_hash / fact_id did "
        "not appear in any tool result this turn — signals the LLM "
        "fabricated the identifier. ``kind`` is prov | web | fact.",
        ["kind"],
        registry=_REGISTRY,
    )
    STREAM_CITATION_RAW_MARKER_LEAK_TOTAL = Counter(
        "cyrenza_stream_citation_raw_marker_leak_total",
        "Raw [PROV:..] / [WEB:..] / [FACT:..] markers that reached "
        "the client before substitution — shadow-diff tripwire for "
        "the StreamCitationBuffer. Non-zero here with zero "
        "citations-emitted means the buffer was bypassed.",
        ["kind"],
        registry=_REGISTRY,
    )

    # ---------------------------------------------------------------
    # Phase 2 — persistence-race closure.
    #
    # The clean-path commit now runs BEFORE ``message_stop`` so a
    # generator tear-down between delivery and persistence can no
    # longer silently lose the assistant message. The histogram
    # measures how much user-visible latency this adds (the commit
    # sits between the final text_delta and message_delta). An
    # idempotency key guards against duplicate rows when a client
    # retries an identical (conv_id, role, sequence) request; the
    # counter observes those conflicts so the retry path is visible.
    # ---------------------------------------------------------------
    STREAM_PERSIST_PRE_STOP_MS = Histogram(
        "cyrenza_stream_persist_pre_stop_ms",
        "Wall-clock milliseconds from the start of the end-of-turn "
        "persist block to the db.commit() that makes the assistant "
        "message durable. Measured BEFORE message_stop so p95 here is "
        "the user-visible delay the phase-2 reorder introduced.",
        ["agent_id"],
        buckets=(1, 5, 10, 25, 50, 100, 250, 500, 1000),
        registry=_REGISTRY,
    )
    STREAM_PERSIST_IDEMPOTENCY_CONFLICT_TOTAL = Counter(
        "cyrenza_stream_persist_idempotency_conflict_total",
        "Assistant-message inserts that tripped the unique partial "
        "index on (idempotency_key). One tick per resolved duplicate "
        "— the existing row is returned as if the insert succeeded.",
        registry=_REGISTRY,
    )

    # ---------------------------------------------------------------
    # Phase 5 — parallel tool dispatch + overlap guard.
    # ``provider_stream_anomaly_total`` records structural oddities
    # the stream decoder caught and recovered from: a tool_use
    # BlockStart arriving before the prior tool_use BlockStop, a
    # finish_reason arriving without ever seeing a BlockStop, etc.
    # ``tool_circuit_open_total`` ticks when the per-tool rolling
    # failure window saturates within its cooldown; this is the
    # phase-5 replacement for the global ``consecutive_tool_errors``
    # counter that reset on any success.
    # ``tool_round_parallelism_ratio`` observes how much parallelism
    # we actually achieved — max(per-tool duration) / sum(per-tool
    # duration). 1.0 means fully serial; 0.2 means 5x wall-clock
    # saving from parallel dispatch.
    # ---------------------------------------------------------------
    PROVIDER_STREAM_ANOMALY_TOTAL = Counter(
        "cyrenza_provider_stream_anomaly_total",
        "Structural stream oddities the decoder recovered from. "
        "Label ``kind`` covers tool_overlap, missing_stop, etc.",
        ["kind"],
        registry=_REGISTRY,
    )
    TOOL_CIRCUIT_OPEN_TOTAL = Counter(
        "cyrenza_tool_circuit_open_total",
        "Times the per-turn per-tool rolling failure window "
        "saturated and the tool was short-circuited for the rest "
        "of the turn.",
        ["tool_name"],
        registry=_REGISTRY,
    )
    TOOL_ROUND_PARALLELISM_RATIO = Histogram(
        "cyrenza_tool_round_parallelism_ratio",
        "max(per-tool wall-clock) / sum(per-tool wall-clock) for a "
        "multi-tool round. 1.0 = fully serial, <1.0 = parallel "
        "savings. Single-tool rounds are not observed.",
        buckets=(0.1, 0.2, 0.3, 0.5, 0.7, 0.9, 1.0),
        registry=_REGISTRY,
    )

    # ---------------------------------------------------------------
    # Phase 6 — context compilation instrumentation.
    # ---------------------------------------------------------------
    CONTEXT_CACHE_HITS_TOTAL = Counter(
        "cyrenza_context_cache_hits_total",
        "Times a compile_context call short-circuited on a Redis "
        "request-hash cache hit. 30s TTL; miss-only when disabled.",
        registry=_REGISTRY,
    )
    CONTEXT_DEGRADED_TOTAL = Counter(
        "cyrenza_context_degraded_total",
        "compile_context calls that returned a degraded result. "
        "``reason`` ∈ {budget_exhausted, vault_rag_unavailable, "
        "pii_redacted}.",
        ["reason"],
        registry=_REGISTRY,
    )

    # ---------------------------------------------------------------
    # Phase 8 — operational polish
    # ---------------------------------------------------------------
    STREAM_RATE_LIMITED_TOTAL = Counter(
        "cyrenza_stream_rate_limited_total",
        "Streaming requests rejected with 429 because the tenant's "
        "concurrent-stream counter exceeded "
        "settings.max_concurrent_streams_per_tenant.",
        ["tenant_id"],
        registry=_REGISTRY,
    )
    TOOL_JSON_PARSE_FAILED_TOTAL = Counter(
        "cyrenza_tool_json_parse_failed_total",
        "Tool-use input_json that failed to parse as JSON. When this "
        "fires the stream layer now injects a synthetic error "
        "tool_result telling the model to retry with valid JSON "
        "instead of silently running the tool with empty args.",
        ["tool_name"],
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

    # PR2.B2 — non-admin caller asked to write a tenant-scoped
    # correction; store_correction downgraded it to workspace. Spikes
    # indicate the LLM classifier is over-promoting scope and may need
    # a tighter prompt; ``reason`` is the policy that triggered the
    # downgrade.
    MEMORY_SCOPE_DOWNGRADED_TOTAL = Counter(
        "cyrenza_memory_scope_downgraded_total",
        "User-correction memory writes whose scope was downgraded by a "
        "policy gate (e.g. non-admin asked for tenant scope).",
        ["from", "to", "reason"],
        registry=_REGISTRY,
    )

    # PR2.B3 — prompt-injection probe detected inside an artifact
    # spec.narrative. Visibility-only — synthesis still runs; the model
    # is independently instructed to ignore directives in the
    # user_provided_context block.
    SYNTHESIS_NARRATIVE_INJECTION_DETECTED_TOTAL = Counter(
        "cyrenza_synthesis_narrative_injection_detected_total",
        "Prompt-injection probes detected in artifact spec.narrative "
        "before being wrapped into the synthesis prompt.",
        registry=_REGISTRY,
    )

    # PR3.D3 — watcher handler exceeded per-handler timeout. Spikes
    # indicate a handler whose underlying provider client is missing
    # an inner timeout — chase down by ``kind`` label.
    WATCHER_HANDLER_TIMEOUT_TOTAL = Counter(
        "cyrenza_watcher_handler_timeout_total",
        "Watcher handler invocations that exceeded "
        "settings.watcher_handler_timeout_seconds.",
        ["kind"],
        registry=_REGISTRY,
    )

    # PR3.D4 — notification dispatch dropped because the per-(user,
    # watcher) sliding window was already full. Spikes indicate a
    # flapping watcher; users would otherwise be carpet-bombed.
    NOTIFICATION_RATE_LIMITED_TOTAL = Counter(
        "cyrenza_notification_rate_limited_total",
        "Notification deliveries dropped by the per-(user, watcher) "
        "sliding-window rate limit.",
        ["channel"],
        registry=_REGISTRY,
    )

    # PR4.E1 — provider emitted tool_use blocks on the forced final
    # round of the agentic loop (tools=None). Should be 0 in steady
    # state; non-zero indicates a provider-side regression that's
    # silently dropping tool calls.
    MAX_ROUNDS_UNEXPECTED_TOOL_USE_TOTAL = Counter(
        "cyrenza_max_rounds_unexpected_tool_use_total",
        "tool_use blocks emitted on the forced final round (where "
        "tools=None was passed). Counts the number of dropped calls.",
        ["agent_id"],
        registry=_REGISTRY,
    )

    # PR4.E4 — non-English content detected; the English-specific
    # quality checks would otherwise pass vacuously. Tracked so we
    # can size the multilingual roadmap by actual demand.
    QUALITY_GATE_LOCALE_UNSUPPORTED_TOTAL = Counter(
        "cyrenza_quality_gate_locale_unsupported_total",
        "Synthesis quality-gate evaluations that hit non-English "
        "content the gate cannot vouch for.",
        registry=_REGISTRY,
    )

    # PR6 — shadow-test diff recorded. Histogram captures the
    # composite divergence score [0, 1]; admins watch the median +
    # tail for the test they're evaluating before promoting.
    SHADOW_DIFF_RECORDED_TOTAL = Counter(
        "cyrenza_shadow_diff_recorded_total",
        "Shadow-test dual-emit diffs persisted.",
        ["test_id"],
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

    # R10 — end-to-end cost of a single HTTP request, summed across
    # every LLM call billed under that request_id. Buckets chosen so
    # the cheap admin/auth routes land in [0.001, 0.01], the median
    # chat turn sits around [0.05, 0.25], and a batch-driven
    # delegation tail stretches into [1, 10]. Three labels:
    # * ``tenant_id``: passed through TENANT_LABEL_CAP so an
    #   unbounded tenant population cannot blow up cardinality.
    # * ``agent_id``: the agent invoked (``_none_`` for non-agent
    #   routes like /v1/auth/*).
    # * ``outcome``: ``ok`` on 2xx/3xx, ``error`` on 4xx/5xx.
    REQUEST_COST_USD = Histogram(
        "cyrenza_request_cost_usd",
        "Total billed LLM cost (USD) per HTTP request, summed across "
        "every provider call made under the same request_id.",
        ["tenant_id", "agent_id", "outcome"],
        buckets=[0.001, 0.005, 0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0],
        registry=_REGISTRY,
    )

    # R10 — canary gauge on the in-memory accumulator. Healthy steady
    # state is "number of in-flight requests" (low double digits). A
    # rising trend without a matching rise in request concurrency
    # means flush_request_cost is being missed and entries are
    # leaking; the opportunistic janitor inside
    # accumulate_request_cost is the backstop.
    REQUEST_COST_ACCUMULATOR_SIZE = Gauge(
        "cyrenza_request_cost_accumulator_size",
        "Current entry count in the per-request cost accumulator.",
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

    # Per-backend provider call counter. Drives the "which
    # specialist do agents actually reach for" view.
    # ``provider`` values: parallel_ai | serper | federal_register
    # | sec_edgar.
    # ``intent`` values match the ``search_backend`` enum: general
    # | regulatory.
    WEB_SEARCH_PROVIDER_CALL_TOTAL = Counter(
        "cyrenza_web_search_provider_call_total",
        "Every web_search provider dispatch. One tick per upstream "
        "call; retries do NOT double-count.",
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

    # --- PR-I4: tenant-sliced parallels for the highest-value metrics ---
    # The original metrics stay (backwards compat for existing dashboards);
    # these new series add a cardinality-capped `tenant_id` label so ops
    # can slice latency / error rate / cost per tenant. Label values flow
    # through :func:`cyrenza.observability.cardinality.tenant_label` so an
    # unbounded tenant population cannot blow up label cardinality.
    REQUESTS_BY_TENANT_TOTAL = Counter(
        "cyrenza_requests_by_tenant_total",
        "HTTP requests processed, bucketed by tenant (top-N + _other_)",
        ["tenant_id", "endpoint", "status"],
        registry=_REGISTRY,
    )
    PIPELINE_DURATION_BY_TENANT = Histogram(
        "cyrenza_pipeline_duration_by_tenant_seconds",
        "End-to-end pipeline latency, bucketed by tenant",
        ["tenant_id", "agent_id"],
        buckets=[0.5, 1, 2, 5, 10, 30, 60, 120, 300],
        registry=_REGISTRY,
    )
    TOOL_DURATION_BY_TENANT = Histogram(
        "cyrenza_tool_duration_by_tenant_seconds",
        "Tool execution latency, bucketed by tenant",
        ["tenant_id", "tool_name", "success"],
        buckets=[0.1, 0.5, 1, 2, 5, 10, 30],
        registry=_REGISTRY,
    )
    LLM_TOKENS_BY_TENANT_TOTAL = Counter(
        "cyrenza_llm_tokens_by_tenant_total",
        "LLM tokens consumed, bucketed by tenant",
        ["tenant_id", "model_id", "token_type"],
        registry=_REGISTRY,
    )
    VAULT_SEARCH_DURATION = Histogram(
        "cyrenza_vault_search_duration_seconds",
        "Vector-store query latency (hybrid search + rerank)",
        ["tenant_id"],
        buckets=[0.05, 0.1, 0.25, 0.5, 1, 2, 5],
        registry=_REGISTRY,
    )
    SCHEDULER_QUEUE_DEPTH = Gauge(
        "cyrenza_scheduler_queue_depth",
        "Current depth of the scheduler job queue (pending work items)",
        ["queue"],
        registry=_REGISTRY,
    )
    BACKGROUND_TASK_FAILED_TOTAL = Counter(
        "cyrenza_background_task_failed_total",
        "Unhandled exception escaped a task_manager.spawn() task. "
        "A non-zero rate means a background job is silently crashing.",
        ["task_name"],
        registry=_REGISTRY,
    )

    # --- LLM Routing v2 (Phase 0) ---
    # One emission per ``executor.execute`` call — LLM provider/model
    # selection, not agent routing (see ROUTING_DECISIONS_TOTAL above).
    # Metric name is scoped to the ``llm`` namespace to keep the two
    # routing surfaces disambiguated in Grafana.
    #
    # Label cardinality: primary * active * outcome * error_class.
    # ``error_class`` narrows to the Phase 0 typed-exception enum
    # (``none`` on success); ``outcome`` is the four-state fallback
    # outcome. ``primary_provider`` and ``active_provider`` are bounded
    # by the provider universe (anthropic / openai / google). No tenant
    # label here — per-tenant series would blow cardinality; tenant
    # attribution lives on the ``routing_decision`` structured log.
    LLM_ROUTING_DECISIONS = Counter(
        "cyrenza_llm_routing_decisions_total",
        "LLM-routing-v2 executor emissions: one per model-stream attempt "
        "chain. Labels capture the primary choice, the provider that "
        "actually served the response, the outcome of the fallback walk, "
        "and the typed error class on failure.",
        ["primary_provider", "active_provider", "outcome", "error_class"],
        registry=_REGISTRY,
    )

    # Histogram buckets are milliseconds, not seconds — routing latency
    # includes the fallback walk, so a tail event can be 10s+ when three
    # providers are tried; the top bucket must comfortably hold that.
    LLM_ROUTING_LATENCY_MS = Histogram(
        "cyrenza_llm_routing_latency_ms",
        "Wall-clock milliseconds between executor.execute() entry and "
        "the first yielded stream event (or the AllProvidersFailedError "
        "raise). Sliced by outcome so p99 of ``fallback`` is visible "
        "separately from p99 of ``primary_hit``.",
        ["outcome"],
        buckets=[50, 100, 250, 500, 1000, 2500, 5000, 10000, 30000],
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


def record_pipeline_rounds(agent_id: str, rounds: int) -> None:
    """R8 — observe rounds used at the loop's natural exit point
    (the model stopped calling tools). Forced-completion and
    consecutive-error breakouts are *not* counted — those paths
    don't represent the model's own stop-signal."""
    if _METRICS_AVAILABLE:
        PIPELINE_ROUNDS.labels(agent_id=agent_id).observe(rounds)


def stream_started() -> None:
    if _METRICS_AVAILABLE:
        ACTIVE_STREAMS.inc()


def stream_ended() -> None:
    if _METRICS_AVAILABLE:
        ACTIVE_STREAMS.dec()


def record_stream_citation_emitted(*, kind: str) -> None:
    """Tick when the StreamCitationBuffer substituted a new inline
    citation into the streamed text. ``kind``: prov | web | fact."""
    if _METRICS_AVAILABLE:
        STREAM_CITATIONS_EMITTED_TOTAL.labels(
            kind=(kind or "unknown")[:16],
        ).inc()


def record_stream_citation_orphan(*, kind: str) -> None:
    """Tick when an inline citation's identifier (chunk_id, url_hash,
    or fact_id) did not appear in any tool result for this turn — the
    model invented the reference. ``kind``: prov | web | fact."""
    if _METRICS_AVAILABLE:
        STREAM_CITATION_ORPHAN_TOTAL.labels(
            kind=(kind or "unknown")[:16],
        ).inc()


def record_stream_citation_raw_marker_leak(*, kind: str) -> None:
    """Shadow-diff tripwire: a raw [PROV:..]/[WEB:..]/[FACT:..]
    marker reached the client unsubstituted. Non-zero means the
    StreamCitationBuffer was bypassed; pair with the emitted counter
    to triage."""
    if _METRICS_AVAILABLE:
        STREAM_CITATION_RAW_MARKER_LEAK_TOTAL.labels(
            kind=(kind or "unknown")[:16],
        ).inc()


def record_stream_persist_pre_stop_ms(*, agent_id: str, ms: float) -> None:
    """Phase 2 — observe the delay added by committing the assistant
    message before ``message_stop``. Non-zero histogram means the
    reorder is live; p95 is the user-visible latency budget."""
    if _METRICS_AVAILABLE:
        STREAM_PERSIST_PRE_STOP_MS.labels(
            agent_id=(agent_id or "unknown")[:64],
        ).observe(ms)


def record_stream_persist_idempotency_conflict() -> None:
    """Phase 2 — a retried turn hit the (idempotency_key) unique
    partial index. _persist resolves the conflict by returning the
    existing row."""
    if _METRICS_AVAILABLE:
        STREAM_PERSIST_IDEMPOTENCY_CONFLICT_TOTAL.inc()


def record_provider_stream_anomaly(*, kind: str) -> None:
    """Phase 5 — structural stream oddity the decoder recovered from.

    ``kind`` values so far: ``tool_overlap`` (tool_use BlockStart
    before prior BlockStop). Add labels as new anomalies are
    discovered; prefer enumerated values over free-form strings so
    alerting stays stable.
    """
    if _METRICS_AVAILABLE:
        PROVIDER_STREAM_ANOMALY_TOTAL.labels(kind=kind[:32]).inc()


def record_tool_circuit_open(*, tool_name: str) -> None:
    """Phase 5 — per-turn per-tool rolling failure window saturated."""
    if _METRICS_AVAILABLE:
        TOOL_CIRCUIT_OPEN_TOTAL.labels(tool_name=tool_name[:64]).inc()


def record_reviewer_gating_shadow(
    *, would_skip: bool, reviewer_flagged: bool, reason: str
) -> None:
    """Shadow signal for the reviewer demotion (Product Rethink). The reviewer
    still runs on every artifact; this records what the exception-trigger gate
    would have decided next to the reviewer's actual verdict. Watch the
    would_skip=true + reviewer_flagged=true cell — the false-skip rate that
    decides whether demoting the always-on reviewer is safe."""
    if _METRICS_AVAILABLE:
        REVIEWER_GATING_SHADOW_TOTAL.labels(
            would_skip=str(bool(would_skip)).lower(),
            reviewer_flagged=str(bool(reviewer_flagged)).lower(),
            reason=reason,
        ).inc()
    logger.info(
        "reviewer_gating_shadow",
        would_skip=bool(would_skip),
        reviewer_flagged=bool(reviewer_flagged),
        reason=reason,
    )


def record_artifact_generic_fallback(requested_type: str) -> None:
    """DE Phase 1 — a create_artifact request resolved to no named template
    and fell back to the generic 'report' skeleton. The requested type goes
    to the log (not a metric label) to keep cardinality bounded."""
    if _METRICS_AVAILABLE:
        ARTIFACT_GENERIC_FALLBACK_TOTAL.inc()
    logger.info("artifact_generic_fallback", requested_type=requested_type)


def record_tool_round_parallelism_ratio(ratio: float) -> None:
    """Phase 5 — parallel-dispatch efficiency for multi-tool rounds."""
    if _METRICS_AVAILABLE and ratio > 0:
        TOOL_ROUND_PARALLELISM_RATIO.observe(min(ratio, 1.0))


def record_context_cache_hit() -> None:
    """Phase 6 — compile_context short-circuited on Redis cache hit."""
    if _METRICS_AVAILABLE:
        CONTEXT_CACHE_HITS_TOTAL.inc()


def record_context_degraded(*, reason: str) -> None:
    """Phase 6 — compile_context returned a degraded-mode result."""
    if _METRICS_AVAILABLE:
        CONTEXT_DEGRADED_TOTAL.labels(reason=reason[:32]).inc()


def record_stream_rate_limited(*, tenant_id: str) -> None:
    """Phase 8 — a streaming request was rejected with 429 for
    exceeding the per-tenant concurrent-stream ceiling."""
    if _METRICS_AVAILABLE:
        STREAM_RATE_LIMITED_TOTAL.labels(tenant_id=(tenant_id or "")[:64]).inc()


def record_tool_json_parse_failed(*, tool_name: str) -> None:
    """Phase 8 — a tool_use arrived with input_json that was not
    parseable JSON; the stream layer injected a synthetic error
    tool_result instead of silently passing ``{}``."""
    if _METRICS_AVAILABLE:
        TOOL_JSON_PARSE_FAILED_TOTAL.labels(
            tool_name=(tool_name or "unknown")[:64],
        ).inc()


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


# ---------------------------------------------------------------------------
# PR-I4 — tenant-sliced helpers. Every one goes through tenant_label() so
# the cardinality cap is applied before the label reaches Prometheus.
# ---------------------------------------------------------------------------

def record_request_by_tenant(
    *, tenant_id: str, endpoint: str, status: int,
) -> None:
    if _METRICS_AVAILABLE:
        from cyrenza.observability.cardinality import tenant_label
        REQUESTS_BY_TENANT_TOTAL.labels(
            tenant_id=tenant_label(tenant_id),
            endpoint=(endpoint or "")[:128],
            status=str(status),
        ).inc()


def record_pipeline_duration_by_tenant(
    *, tenant_id: str, agent_id: str, duration_seconds: float,
) -> None:
    if _METRICS_AVAILABLE:
        from cyrenza.observability.cardinality import tenant_label
        PIPELINE_DURATION_BY_TENANT.labels(
            tenant_id=tenant_label(tenant_id),
            agent_id=(agent_id or "unknown")[:64],
        ).observe(duration_seconds)


def record_tool_duration_by_tenant(
    *, tenant_id: str, tool_name: str, success: bool, duration_seconds: float,
) -> None:
    if _METRICS_AVAILABLE:
        from cyrenza.observability.cardinality import tenant_label
        TOOL_DURATION_BY_TENANT.labels(
            tenant_id=tenant_label(tenant_id),
            tool_name=(tool_name or "unknown")[:64],
            success="true" if success else "false",
        ).observe(duration_seconds)


def record_llm_tokens_by_tenant(
    *, tenant_id: str, model_id: str, input_tokens: int, output_tokens: int,
) -> None:
    if _METRICS_AVAILABLE:
        from cyrenza.observability.cardinality import tenant_label
        label = tenant_label(tenant_id)
        model = (model_id or "unknown")[:64]
        if input_tokens:
            LLM_TOKENS_BY_TENANT_TOTAL.labels(
                tenant_id=label, model_id=model, token_type="input",
            ).inc(input_tokens)
        if output_tokens:
            LLM_TOKENS_BY_TENANT_TOTAL.labels(
                tenant_id=label, model_id=model, token_type="output",
            ).inc(output_tokens)


def record_vault_search_duration(
    *, tenant_id: str, duration_seconds: float,
) -> None:
    if _METRICS_AVAILABLE:
        from cyrenza.observability.cardinality import tenant_label
        VAULT_SEARCH_DURATION.labels(
            tenant_id=tenant_label(tenant_id),
        ).observe(duration_seconds)


def set_scheduler_queue_depth(*, queue: str, depth: int) -> None:
    if _METRICS_AVAILABLE:
        SCHEDULER_QUEUE_DEPTH.labels(queue=(queue or "default")[:32]).set(depth)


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
        from cyrenza.observability.cardinality import tenant_label
        LEARNING_EDITS_CLUSTERED_TOTAL.labels(
            tenant_id=tenant_label(tenant_id or "unknown"),
            edit_type=(edit_type or "unknown").lower(),
        ).inc(max(0, count))


# Phase 5 — memory consolidation helpers.
def record_memory_consolidation(tenant_id: str) -> None:
    if _METRICS_AVAILABLE:
        from cyrenza.observability.cardinality import tenant_label
        MEMORY_CONSOLIDATIONS_TOTAL.labels(
            tenant_id=tenant_label(tenant_id or "unknown"),
        ).inc()


def record_memory_consolidation_failure(tenant_id: str) -> None:
    if _METRICS_AVAILABLE:
        from cyrenza.observability.cardinality import tenant_label
        MEMORY_CONSOLIDATION_FAILURES_TOTAL.labels(
            tenant_id=tenant_label(tenant_id or "unknown"),
        ).inc()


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


# --- LLM Routing v2 (Phase 0) recorders --------------------------------------

def record_llm_routing_decision(
    primary_provider: str,
    active_provider: str,
    outcome: str,
    error_class: str,
) -> None:
    """Record one LLM-Routing-v2 executor emission.

    ``primary_provider`` — the provider the router initially selected.
    ``active_provider`` — the provider that actually served the turn
    (``"none"`` on total failure).
    ``outcome`` — one of ``primary_hit | fallback | all_failed | rejected``.
    ``error_class`` — the typed exception class name (e.g.
    ``QuotaExhaustedError``) or ``"none"`` on success.
    """
    if _METRICS_AVAILABLE:
        LLM_ROUTING_DECISIONS.labels(
            primary_provider=primary_provider,
            active_provider=active_provider,
            outcome=outcome,
            error_class=error_class,
        ).inc()


def observe_llm_routing_latency_ms(outcome: str, latency_ms: float) -> None:
    """Observe the wall-clock latency of one executor.execute call.

    ``outcome`` matches :func:`record_llm_routing_decision`. Buckets
    are in milliseconds (see ``LLM_ROUTING_LATENCY_MS`` definition).
    """
    if _METRICS_AVAILABLE:
        LLM_ROUTING_LATENCY_MS.labels(outcome=outcome).observe(latency_ms)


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
        from cyrenza.observability.cardinality import tenant_label
        ROUTING_MISCONFIG_TOTAL.labels(
            tenant_id=tenant_label(tenant_id or "unknown"),
        ).inc()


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


def record_batch_phase_duration(
    *, phase: str, seconds: float, agent_industry: str | None = None,
) -> None:
    """Observe the wall-clock duration of one phase of a batch_process run.
    Phases: plan | extract | xlsx | cross_intel."""
    if _METRICS_AVAILABLE:
        BATCH_PHASE_DURATION_SECONDS.labels(
            phase=(phase or "unknown")[:100],
            agent_industry=(agent_industry or "unknown")[:100],
        ).observe(max(0.0, float(seconds)))


def record_batch_phase_outcome(*, phase: str, status: str) -> None:
    """Tally per-phase success / error outcomes for batch_process."""
    if _METRICS_AVAILABLE:
        BATCH_PHASE_OUTCOME_TOTAL.labels(
            phase=(phase or "unknown")[:100],
            status=(status or "unknown")[:100],
        ).inc()


def record_batch_extract_success_ratio(
    *, ratio: float, agent_industry: str | None = None,
) -> None:
    """Observe the extract-phase success ratio (successful / total targets)."""
    if _METRICS_AVAILABLE:
        BATCH_EXTRACT_SUCCESS_RATIO.labels(
            agent_industry=(agent_industry or "unknown")[:100],
        ).observe(max(0.0, min(1.0, float(ratio))))


def record_batch_admission_rejected(*, reason: str) -> None:
    """Tick when the Tier-A1 admission gate refuses a batch_process
    invocation (quota | spend | concurrency | invalid | timeout)."""
    if _METRICS_AVAILABLE:
        BATCH_ADMISSION_REJECTED_TOTAL.labels(
            reason=(reason or "unknown")[:50],
        ).inc()


def record_preflight_blocked(*, tenant_id: str, site: str) -> None:
    """R7 — tick on projected-spend preflight refusal. ``site`` ∈
    {batch, delegate}. ``tenant_id`` is cardinality-capped."""
    if _METRICS_AVAILABLE:
        from cyrenza.observability.cardinality import tenant_label
        PREFLIGHT_BLOCKED_TOTAL.labels(
            tenant_id=tenant_label(tenant_id),
            site=(site or "unknown")[:32],
        ).inc()


def record_escalate_tier_ceiling_hit(*, tier: str) -> None:
    """R4 — tick when ``escalate_tier()`` is called at the top of
    the ladder and resolves to the same tier (silent no-op)."""
    if _METRICS_AVAILABLE:
        ESCALATE_TIER_CEILING_HITS.labels(
            tier=(tier or "unknown")[:32],
        ).inc()


def record_reviewer_tier_used(*, artifact_type: str, tier: str) -> None:
    """R2 — tick when the reviewer resolves to a concrete tier. Emits
    once per reviewer call with the tier that actually ran (not the
    shadow sample)."""
    if _METRICS_AVAILABLE:
        REVIEWER_TIER_USED_TOTAL.labels(
            artifact_type=(artifact_type or "unknown")[:64],
            tier=(tier or "unknown")[:32],
        ).inc()


def record_reviewer_shadow_diff(*, artifact_type: str, outcome: str) -> None:
    """R2 — tick on shadow-diff outcome between the primary reviewer
    tier and the expert-tier shadow. ``outcome`` is one of:
    ``agree`` | ``new_missed_blocking`` | ``new_missed_major`` |
    ``new_caught_extra`` | ``parse_differ``."""
    if _METRICS_AVAILABLE:
        REVIEWER_SHADOW_DIFF_TOTAL.labels(
            artifact_type=(artifact_type or "unknown")[:64],
            outcome=(outcome or "unknown")[:32],
        ).inc()


def record_reviewer_shadow_sample_cost(
    *, artifact_type: str, cost_usd: float,
) -> None:
    """R2 — accumulate shadow-sample cost for the bound-check alert.
    Incremented only on shadow-sampled calls."""
    if _METRICS_AVAILABLE:
        REVIEWER_SHADOW_SAMPLE_COST_USD.labels(
            artifact_type=(artifact_type or "unknown")[:64],
        ).inc(max(0.0, float(cost_usd)))


def record_synthesis_tier_used(*, artifact_type: str, tier: str) -> None:
    """R3 — tick when synthesis resolves to a concrete tier. Emits
    once per synthesis call with the tier that actually ran (shadow
    runs don't tick this)."""
    if _METRICS_AVAILABLE:
        SYNTHESIS_TIER_USED_TOTAL.labels(
            artifact_type=(artifact_type or "unknown")[:64],
            tier=(tier or "unknown")[:32],
        ).inc()


def record_synthesis_shadow_diff(
    *, artifact_type: str, outcome: str,
) -> None:
    """R3 — tick on shadow-diff outcome between the primary synthesis
    tier and the expert-tier shadow. ``outcome`` ∈ {agree,
    section_count_differ, heading_set_differ,
    prov_marker_count_diverges_gt_10pct, quality_score_diff_gt_0_1}."""
    if _METRICS_AVAILABLE:
        SYNTHESIS_SHADOW_DIFF_TOTAL.labels(
            artifact_type=(artifact_type or "unknown")[:64],
            outcome=(outcome or "unknown")[:48],
        ).inc()


def record_synthesis_shadow_sample_cost(
    *, artifact_type: str, cost_usd: float,
) -> None:
    """R3 — accumulate synthesis shadow-sample cost."""
    if _METRICS_AVAILABLE:
        SYNTHESIS_SHADOW_SAMPLE_COST_USD.labels(
            artifact_type=(artifact_type or "unknown")[:64],
        ).inc(max(0.0, float(cost_usd)))


def record_batch_timeout(*, agent_industry: str | None = None) -> None:
    """Tick when a batch hits the overall batch_total_timeout_seconds
    ceiling and returns a partial result."""
    if _METRICS_AVAILABLE:
        BATCH_TIMEOUT_TOTAL.labels(
            agent_industry=(agent_industry or "unknown")[:100],
        ).inc()


def record_tool_loop_weighted_count(*, tool: str, weighted: float) -> None:
    """Observe the weighted tool-call count for a turn, used by the
    loop-detection guardrails."""
    if _METRICS_AVAILABLE:
        TOOL_LOOP_WEIGHTED_COUNT.labels(
            tool=(tool or "unknown")[:100],
        ).observe(max(0.0, float(weighted)))


def record_corpus_cluster_count(
    *, count: int, agent_industry: str | None = None,
) -> None:
    """Observe the number of clusters produced for one corpus run."""
    if _METRICS_AVAILABLE:
        CORPUS_CLUSTER_COUNT.labels(
            agent_industry=(agent_industry or "unknown")[:100],
        ).observe(max(0, int(count)))


def record_corpus_recursion_depth(
    *, depth: int, agent_industry: str | None = None,
) -> None:
    """Observe the map-reduce depth of one corpus run."""
    if _METRICS_AVAILABLE:
        CORPUS_RECURSION_DEPTH.labels(
            agent_industry=(agent_industry or "unknown")[:100],
        ).observe(max(1, int(depth)))


def record_corpus_total_documents(
    *, count: int, agent_industry: str | None = None,
) -> None:
    """Observe the input file_ids count for one corpus run."""
    if _METRICS_AVAILABLE:
        CORPUS_TOTAL_DOCUMENTS.labels(
            agent_industry=(agent_industry or "unknown")[:100],
        ).observe(max(0, int(count)))


def record_document_entities_extracted(
    *, count: int, tenant_id: str | None = None,
) -> None:
    """Tick when the Tier C1 entity extractor wrote mentions for a
    newly-ingested document."""
    if _METRICS_AVAILABLE:
        DOCUMENT_ENTITIES_EXTRACTED_TOTAL.labels(
            tenant_id=(tenant_id or "unknown")[:100],
        ).inc(max(0, int(count)))


def record_batch_prior_patterns_injected(
    *, agent_industry: str | None = None,
) -> None:
    """Tick when the Tier D1 planner retrieves + injects prior-batch
    patterns into the extraction prompt."""
    if _METRICS_AVAILABLE:
        BATCH_PRIOR_PATTERNS_INJECTED_TOTAL.labels(
            agent_industry=(agent_industry or "unknown")[:100],
        ).inc()


def record_batch_low_confidence_retry(
    *, agent_industry: str | None = None, count: int = 1,
) -> None:
    """Tick when the Tier D1 low-confidence retry path re-queues
    one or more docs for an escalated-tier pass."""
    if _METRICS_AVAILABLE:
        BATCH_LOW_CONFIDENCE_RETRY_TOTAL.labels(
            agent_industry=(agent_industry or "unknown")[:100],
        ).inc(max(0, int(count)))


def record_vault_entity_search(*, mode: str) -> None:
    """Tick when ``vault_entity_search`` fires (per query mode)."""
    if _METRICS_AVAILABLE:
        VAULT_ENTITY_SEARCH_TOTAL.labels(
            mode=(mode or "unknown")[:50],
        ).inc()


def record_corpus_budget_approval_consumed(*, tenant_id: str) -> None:
    """Tick when the Tier E5 admission path consumes a
    :class:`CorpusBudgetApprovalRow` in place of the daily spend cap."""
    if _METRICS_AVAILABLE:
        CORPUS_BUDGET_APPROVAL_CONSUMED_TOTAL.labels(
            tenant_id=(tenant_id or "unknown")[:100],
        ).inc()


def record_corpus_cluster_narrative(
    *, agent_industry: str, outcome: str,
) -> None:
    """Tick when the Tier E1 narrative pass finishes a cluster.
    Outcomes: ``success`` | ``empty`` | ``error``."""
    if _METRICS_AVAILABLE:
        CORPUS_CLUSTER_NARRATIVE_TOTAL.labels(
            agent_industry=(agent_industry or "unknown")[:100],
            outcome=(outcome or "unknown")[:50],
        ).inc()


def record_corpus_artifact_rendered(*, agent_industry: str) -> None:
    """Tick when the Tier E2 corpus-level DOCX successfully renders
    and persists."""
    if _METRICS_AVAILABLE:
        CORPUS_ARTIFACT_RENDERED_TOTAL.labels(
            agent_industry=(agent_industry or "unknown")[:100],
        ).inc()


def record_corpus_cluster_drill_down() -> None:
    """Tick when the Tier E3 drill-down tool is invoked against one
    cluster's BatchRunRow."""
    if _METRICS_AVAILABLE:
        CORPUS_CLUSTER_DRILL_DOWN_TOTAL.inc()


def record_llm_prompt_cache(
    *, provider: str, cache_read: int = 0, cache_creation: int = 0,
) -> None:
    """Tick Anthropic's prompt-cache token counters. Called from the
    provider's stream finaliser when the response carries a non-zero
    cache_read / cache_creation count."""
    if not _METRICS_AVAILABLE:
        return
    provider_label = (provider or "unknown")[:50]
    if cache_read:
        LLM_PROMPT_CACHE_TOKENS_TOTAL.labels(
            provider=provider_label, outcome="cache_read",
        ).inc(max(0, int(cache_read)))
    if cache_creation:
        LLM_PROMPT_CACHE_TOKENS_TOTAL.labels(
            provider=provider_label, outcome="cache_creation",
        ).inc(max(0, int(cache_creation)))


def record_batch_hi_fi_ocr_retry(
    *, agent_industry: str | None = None,
) -> None:
    """Tick when a Tier F2 low-confidence row re-reads its source
    with hi-fi OCR before retrying the LLM."""
    if _METRICS_AVAILABLE:
        BATCH_HI_FI_OCR_RETRY_TOTAL.labels(
            agent_industry=(agent_industry or "unknown")[:100],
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


def record_announce_without_tool_retry(*, agent_id: str) -> None:
    """Discipline gate fires a retry when the agent announced a tool
    call ("I'll search…") but ended the round without calling any
    tool. See ``cyrenza/pipeline/_announce_without_tool.py``."""
    if _METRICS_AVAILABLE:
        ANNOUNCE_WITHOUT_TOOL_RETRIES_TOTAL.labels(
            agent_id=(agent_id or "unknown")[:100],
        ).inc()


def record_production_gate_retry(*, agent_id: str) -> None:
    """Production gate fires a retry when the agent declared
    ``produces`` and the user asked for a deliverable but no
    ``create_artifact`` call succeeded this turn. See
    ``cyrenza/pipeline/_production_gate.py``."""
    if _METRICS_AVAILABLE:
        PRODUCTION_GATE_RETRIES_TOTAL.labels(
            agent_id=(agent_id or "unknown")[:100],
        ).inc()


def record_past_tense_fabrication_retry(*, agent_id: str) -> None:
    """Discipline gate fires a retry when the visible text claims
    past tool work in a turn with zero tool calls. See
    ``cyrenza/pipeline/_announce_without_tool.py``
    (detect_past_tense_fabrication)."""
    if _METRICS_AVAILABLE:
        PAST_TENSE_FABRICATION_RETRIES_TOTAL.labels(
            agent_id=(agent_id or "unknown")[:100],
        ).inc()


def record_denial_verification_retry(*, agent_id: str) -> None:
    """Verification-Before-Denial gate fires a retry when the visible
    text makes a categorical denial of prior firm work without a
    firm-knowledge verification tool call this turn. See
    ``cyrenza/pipeline/_denial_verification_gate.py`` (#28)."""
    if _METRICS_AVAILABLE:
        DENIAL_VERIFICATION_RETRIES_TOTAL.labels(
            agent_id=(agent_id or "unknown")[:100],
        ).inc()


def record_chat_reviewer_run(*, agent_id: str, verdict: str) -> None:
    """Chat-path reviewer invocation. ``verdict`` is one of
    ``passed`` / ``failed`` / ``not_reviewed`` / ``skipped``. See
    ``cyrenza/pipeline/_chat_reviewer.py``."""
    if _METRICS_AVAILABLE:
        CHAT_REVIEWER_RUNS_TOTAL.labels(
            agent_id=(agent_id or "unknown")[:100],
            verdict=(verdict or "unknown")[:30],
        ).inc()


def record_chat_reviewer_issue(
    *, agent_id: str, issue_class: str, severity: str,
) -> None:
    """One discipline issue found by the chat-path reviewer."""
    if _METRICS_AVAILABLE:
        CHAT_REVIEWER_ISSUES_TOTAL.labels(
            agent_id=(agent_id or "unknown")[:100],
            issue_class=(issue_class or "unknown")[:60],
            severity=(severity or "unknown")[:10],
        ).inc()


def record_chat_reviewer_duration(*, agent_id: str, seconds: float) -> None:
    """Wall-clock duration of the chat-path reviewer haiku call."""
    if _METRICS_AVAILABLE:
        CHAT_REVIEWER_DURATION_SECONDS.labels(
            agent_id=(agent_id or "unknown")[:100],
        ).observe(seconds)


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
    """Loop A — Tranche 8. Fired once per firm-knowledge retrieval that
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


def record_eval_judge_mode(*, dataset: str, mode: str) -> None:
    """R9 — tick once per :func:`score_response` call, labelled by how
    the judge list resolved. ``mode`` is one of
    ``{ensemble, single, override_list, override_single}``."""
    if _METRICS_AVAILABLE:
        EVAL_JUDGE_MODE_TOTAL.labels(
            dataset=(dataset or "unknown")[:64],
            mode=(mode or "unknown")[:24],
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


def record_artifact_reviewer_generic_rejected(*, original_severity: str) -> None:
    """One tick per blocking/major issue downgraded to minor for being
    generic (no specific location + evidence)."""
    if _METRICS_AVAILABLE:
        ARTIFACT_REVIEWER_GENERIC_REJECTED_TOTAL.labels(
            original_severity=(original_severity or "major")[:16],
        ).inc()


def record_artifact_reviewer_issue_code(*, code: str, severity: str) -> None:
    """One tick per issue with a known code label. Cardinality is
    bounded by the reviewer's finite issue-code vocabulary (e.g.
    ``prior_firm_work_contradiction``, ``prov_marker_orphan_rendered``,
    ``conviction_below_floor``). Used to detect drift on specific codes
    without scanning the JSONB rollup ``failure_class_distribution``."""
    if _METRICS_AVAILABLE and code:
        ARTIFACT_REVIEWER_ISSUE_CODE_TOTAL.labels(
            code=str(code)[:48],
            severity=(severity or "minor")[:16],
        ).inc()


def record_agent_denial_class(*, denial_class: str, tool_name: str) -> None:
    """One tick per denial-class event. Cardinality is bounded by the
    finite ``denial_class`` vocabulary (``absent_results``,
    ``tool_error``) and the small set of tools that produce them."""
    if _METRICS_AVAILABLE and denial_class:
        AGENT_DENIAL_CLASS_TOTAL.labels(
            denial_class=str(denial_class)[:32],
            tool_name=str(tool_name)[:48],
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


def record_memory_scope_downgraded(
    *, from_scope: str, to_scope: str, reason: str,
) -> None:
    """PR2.B2 — store_correction capped a requested scope. Visible so
    ops can see how often the LLM classifier wants to escalate to
    tenant-wide and how often non-admin users are blocked."""
    if _METRICS_AVAILABLE:
        MEMORY_SCOPE_DOWNGRADED_TOTAL.labels(
            **{
                "from": (from_scope or "unknown")[:20],
                "to": (to_scope or "unknown")[:20],
                "reason": (reason or "unknown")[:40],
            },
        ).inc()


def record_synthesis_narrative_injection_detected() -> None:
    """PR2.B3 — narrative-injection probe detected by prompt_guard
    inside a synthesis spec. The prompt itself defends; this metric
    is visibility-only."""
    if _METRICS_AVAILABLE:
        SYNTHESIS_NARRATIVE_INJECTION_DETECTED_TOTAL.inc()


def record_watcher_handler_timeout(*, kind: str) -> None:
    """PR3.D3 — a watcher handler exceeded the per-handler timeout.
    Visibility-only — the tick continues with the remaining watchers."""
    if _METRICS_AVAILABLE:
        WATCHER_HANDLER_TIMEOUT_TOTAL.labels(
            kind=(kind or "unknown")[:32],
        ).inc()


def record_notification_rate_limited(*, channel: str) -> None:
    """PR3.D4 — a notification was dropped by the per-(user, watcher)
    sliding-window rate limit. Visibility-only."""
    if _METRICS_AVAILABLE:
        NOTIFICATION_RATE_LIMITED_TOTAL.labels(
            channel=(channel or "unknown")[:32],
        ).inc()


def record_max_rounds_unexpected_tool_use(*, agent_id: str, count: int) -> None:
    """PR4.E1 — a provider emitted tool_use blocks on the forced final
    round of the agentic loop. Should never fire in steady state."""
    if _METRICS_AVAILABLE:
        MAX_ROUNDS_UNEXPECTED_TOOL_USE_TOTAL.labels(
            agent_id=(agent_id or "unknown")[:64],
        ).inc(int(count or 1))


def record_quality_gate_locale_unsupported() -> None:
    """PR4.E4 — quality gate detected non-English content."""
    if _METRICS_AVAILABLE:
        QUALITY_GATE_LOCALE_UNSUPPORTED_TOTAL.inc()


def record_shadow_diff_recorded(*, test_id: str, composite: float) -> None:
    """PR6 — a shadow-test dual-emit diff was persisted. ``composite``
    is the [0, 1] divergence score; not labelled because Prometheus
    label cardinality on a float would be huge."""
    _ = composite  # composite goes to logs / DB, not the label set
    if _METRICS_AVAILABLE:
        SHADOW_DIFF_RECORDED_TOTAL.labels(
            test_id=(test_id or "unknown")[:36],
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
    """One tick per upstream provider dispatch.
    ``provider``: parallel_ai | serper | federal_register | sec_edgar.
    ``intent``: general | regulatory."""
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


# ---------------------------------------------------------------------------
# R10 — per-request LLM cost accumulator
# ---------------------------------------------------------------------------
#
# Every billed LLM call hits ``accumulate_request_cost`` from inside
# ``billing.usage.record_usage``. The accumulator keys by ``request_id``
# (bound to structlog.contextvars by ``RequestLoggingMiddleware``) so
# parallel tool calls roll into the same bucket. The middleware calls
# ``flush_request_cost`` before emitting its ``http_request`` log line,
# which pops the entry and observes the total on ``REQUEST_COST_USD``.
#
# An opportunistic janitor inside ``accumulate_request_cost`` purges
# entries older than ``_ACCUMULATOR_STALE_SECONDS`` so a dropped
# connection never leaks a row. ``REQUEST_COST_ACCUMULATOR_SIZE`` is
# the canary gauge — a steady rise without matching request
# concurrency means flush is being missed.


@dataclass
class _RequestCostState:
    total_usd: float = 0.0
    agent_id: str = "_none_"
    tenant_id: str = "_unknown_"
    first_seen: float = 0.0  # monotonic seconds


_ACCUMULATOR_STALE_SECONDS: float = 60.0
_request_cost_accumulator: dict[str, _RequestCostState] = {}
_accumulator_lock: asyncio.Lock | None = None
_last_janitor_ts: float = 0.0


def _get_accumulator_lock() -> asyncio.Lock:
    global _accumulator_lock
    if _accumulator_lock is None:
        _accumulator_lock = asyncio.Lock()
    return _accumulator_lock


def _current_request_id() -> str | None:
    """Read ``request_id`` from structlog contextvars, if bound."""
    try:
        from structlog.contextvars import get_contextvars

        return get_contextvars().get("request_id")
    # rationale: contextvar lookup must never break the hot path
    except Exception:
        return None


async def accumulate_request_cost(
    cost_usd: float,
    *,
    agent_id: str | None = None,
    tenant_id: str | None = None,
) -> None:
    """Fold a single LLM-call cost into the per-request accumulator.

    Looks up ``request_id`` from structlog contextvars. If no request
    is bound (e.g. background job outside a request context), silently
    no-ops — the event is still billed in ``UsageEventRow``, it just
    won't appear on the per-request histogram.

    Each call also runs an opportunistic time-based janitor (~60s)
    that purges stale entries in case ``flush_request_cost`` was never
    reached (dropped connection, crashed middleware, etc.).
    """
    if not _METRICS_AVAILABLE:
        return
    request_id = _current_request_id()
    if not request_id:
        return

    now = _time.monotonic()
    async with _get_accumulator_lock():
        state = _request_cost_accumulator.get(request_id)
        if state is None:
            state = _RequestCostState(first_seen=now)
            _request_cost_accumulator[request_id] = state
        state.total_usd += float(cost_usd or 0.0)
        if agent_id:
            state.agent_id = agent_id
        if tenant_id:
            state.tenant_id = tenant_id

        global _last_janitor_ts
        if now - _last_janitor_ts >= _ACCUMULATOR_STALE_SECONDS:
            _last_janitor_ts = now
            cutoff = now - _ACCUMULATOR_STALE_SECONDS
            stale = [
                k for k, s in _request_cost_accumulator.items()
                if s.first_seen < cutoff and k != request_id
            ]
            for k in stale:
                _request_cost_accumulator.pop(k, None)

        REQUEST_COST_ACCUMULATOR_SIZE.set(len(_request_cost_accumulator))


async def flush_request_cost(request_id: str, *, outcome: str) -> None:
    """Observe the accumulated cost for ``request_id`` on the histogram
    and drop the entry.

    ``outcome`` is ``ok`` on 2xx/3xx, ``error`` on 4xx/5xx. Safe to
    call for a request_id that was never accumulated (no-op) — for
    example, routes that never triggered an LLM call.
    """
    if not _METRICS_AVAILABLE or not request_id:
        return
    async with _get_accumulator_lock():
        state = _request_cost_accumulator.pop(request_id, None)
        REQUEST_COST_ACCUMULATOR_SIZE.set(len(_request_cost_accumulator))
    if state is None:
        return
    from cyrenza.observability.cardinality import tenant_label

    REQUEST_COST_USD.labels(
        tenant_id=tenant_label(state.tenant_id),
        agent_id=(state.agent_id or "_none_")[:64],
        outcome=(outcome or "unknown")[:16],
    ).observe(state.total_usd)
