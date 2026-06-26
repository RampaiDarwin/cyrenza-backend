"""
Agent routing — the 7-phase hardened cascade.

This module replaces the legacy "embedding OR LLM OR keyword" cascade with
a deterministic, observable, tenant-safe router. See
`.claude/plans/wise-booping-beacon.md` for the full design doc.

=====================================================================
Public API
=====================================================================

  `route_to_agent(message, registry, *, tenant_ctx, db=None)`
      Main entry point. Returns `(LoadedAgent, RouteDecision)`.
      Orchestrates the 7-phase cascade. Honors tenant filtering,
      emits metrics, persists audit rows (fire-and-forget).

  `compute_agent_embeddings(registry, embed_fn)`
      Startup hook. Builds the global agent embedding matrix. Called
      from cyrenza/app.py::lifespan. On success, calls
      `routing_pre_and_post.mark_embeddings_ready`; on failure,
      `routing_pre_and_post.mark_embeddings_degraded`.

  `RouteDecision`
      Dataclass carrying the decision + metadata emitted to SSE and
      persisted to the audit table.

  `TenantContext`
      Dataclass carrying everything routing needs to know about the
      calling tenant (enabled_industries, disabled_agents,
      workspace_industry, attachment_hint). Built by
      stream.py::_resolve_agent and passed into route_to_agent.

=====================================================================
The cascade
=====================================================================

  Phase 0 — Sanitize input (NFKC, bidi strip, truncate, hash)
  Phase 1 — Pre-route shortcuts (explicit agent_id, conversation lock)
            [handled by caller BEFORE calling route_to_agent; the
            router itself only handles auto-routing]
  Phase 2 — Tenant filter (enabled_industries, disabled_agents)
            Compute index mask over the global embedding matrix.
  Phase 3 — Embedding routing (primary)
            Masked cosine similarity; additive industry + attachment
            biases; return top-K candidates.
  Phase 4 — Decision gate (three-tier thresholds + relative margin)
  Phase 5 — LLM tiebreak (ONLY when gate says so)
            Structured output, few-shot prompt, "none" escape hatch,
            candidate-membership validation, rate limited per tenant.
  Phase 6 — Fallback chain (workspace default, deterministic first)
  Phase 7 — Record & emit (metrics, audit, alternatives)

Hard guarantees (all enforced by tests):
  - decision.agent_id is ALWAYS in the tenant's allowed set
  - decision.source is one of: explicit, continuation, embedding, llm,
    workspace_default, fallback
  - same (message, tenant) -> same agent_id, always (no iteration order)
  - any silent fallback increments a visible Prometheus counter

=====================================================================
Legacy v1 path
=====================================================================

The old cascade is preserved at `_route_v1_legacy` for shadow-mode
comparison (Commit H). Both implementations run in parallel until the
feature flag flips, at which point v1 is deleted.
"""
from __future__ import annotations

import asyncio
import hashlib
import json as _json
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import structlog

from cyrenza.agents.registry import AgentRegistry, LoadedAgent
from cyrenza.agents.routing_audit import (
    RoutingAuditRecord,
    persist_routing_decision,
)
from cyrenza.agents.routing_confidence import (
    GateAction,
    GateThresholds,
    apply_attachment_hint_bias,
    apply_industry_bias,
    classify_confidence_tier,
    decide_gate,
)
from cyrenza.agents.routing_pre_and_post import (
    SanitizedInput,
    is_embeddings_ready,
    mark_embeddings_degraded,
    mark_embeddings_ready,
    sanitize_routing_input,
)
from cyrenza.config import get_settings
from cyrenza.observability import metrics as _metrics

logger = structlog.get_logger(__name__)

# =============================================================================
# Module state
# =============================================================================

# Agent embedding matrix, populated by compute_agent_embeddings() at startup.
# Indexed by `_embedding_agent_ids` — the two must stay in lock-step.
_embedding_agent_ids: list[str] = []
_embedding_matrix: np.ndarray | None = None
# agent_id -> row index (for O(1) masking)
_embedding_id_to_index: dict[str, int] = {}
# SHA256 over all agent routing_profiles — used for cache key scoping + audit.
_routing_version: str = ""


# =============================================================================
# Public dataclasses
# =============================================================================


@dataclass(frozen=True)
class TenantContext:
    """
    Everything routing needs to know about the calling tenant.

    Built by stream.py::_resolve_agent from `auth`, `WorkspaceRow`, and
    `TenantRow`. Passed by value into route_to_agent so the router
    never touches the database directly.
    """

    tenant_id: str
    enabled_industries: list[str]  # empty = all industries allowed
    disabled_agents: list[str]  # agent_ids to exclude
    workspace_id: str | None = None
    workspace_industry: str | None = None
    workspace_default_agent: str | None = None
    attachment_industry_hint: str | None = None
    user_id: str | None = None
    conversation_id: str | None = None
    # Trace correlation — populated by stream.py::_build_tenant_context
    # so the routing audit row can be looked up from either the SSE
    # stream_id the client saw or the HTTP request_id in its response
    # headers. Optional because non-stream call paths (eval harness,
    # tests) do not carry them.
    stream_id: str | None = None
    request_id: str | None = None


@dataclass
class CandidateAgent:
    """One candidate in the ranked list produced by Phase 3."""

    agent_id: str
    score: float  # raw cosine (or biased cosine)
    industry: str


@dataclass
class RouteDecision:
    """
    Outcome of a routing decision.

    The `confidence` field is the RAW cosine similarity (or 1.0 for
    explicit/continuation/workspace_default decisions). The
    `confidence_tier` field is the UI-facing label.

    The `candidates` field holds the top-5 alternatives with their
    scores. Frontend can surface them; audit table persists them.

    The `is_ambiguous` flag tells the stream pipeline to emit a
    `routing_ambiguous` SSE event so the frontend can surface a
    disambiguation UI.
    """

    agent_id: str
    agent_name: str
    industry: str
    confidence: float
    reason: str
    source: str  # explicit | continuation | embedding | llm | workspace_default | fallback
    confidence_tier: str = "low"  # high | medium | low
    candidates: list[dict] = field(default_factory=list)
    phase_latencies_ms: dict = field(default_factory=dict)
    routing_version: str = ""
    is_ambiguous: bool = False


# =============================================================================
# Startup: compute agent embeddings
# =============================================================================


def _build_routing_text(agent: LoadedAgent) -> str:
    """Text concatenation used for routing embedding + keyword matching."""
    parts: list[str] = [
        agent.routing_profile or "",
        agent.description,
        agent.name,
        agent.industry,
        " ".join(agent.spec.get("tags") or []),
    ]
    mission = agent.spec.get("mission") or ""
    if mission:
        parts.append(mission)
    return " ".join(p for p in parts if p)


def _compute_routing_version(agents: Sequence[LoadedAgent]) -> str:
    """
    Deterministic version hash of the routing-relevant fields across all
    agents. Used for cache invalidation on hot reload and persisted in
    the audit row so post-hoc analysis can distinguish decisions made
    against different YAML revisions.
    """
    parts: list[str] = []
    for a in sorted(agents, key=lambda a: a.agent_id):
        parts.append(a.agent_id)
        parts.append(a.routing_profile or "")
        parts.append(" ".join(sorted(a.spec.get("tags") or [])))
        parts.append(a.industry)
    blob = "\n".join(parts).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def get_routing_version() -> str:
    """Return the current routing version hash (empty if not computed)."""
    return _routing_version


def compute_agent_embeddings(
    registry: AgentRegistry,
    embed_fn: Any = None,
) -> None:
    """
    Pre-compute agent routing embeddings at startup (or on hot reload).

    On success: populates `_embedding_agent_ids`, `_embedding_matrix`,
    `_embedding_id_to_index`, `_routing_version`, and calls
    `routing_pre_and_post.mark_embeddings_ready()`.

    On failure: logs, calls
    `routing_pre_and_post.mark_embeddings_degraded()`, and leaves
    state as it was (so a retry is still meaningful).
    """
    global _embedding_agent_ids, _embedding_matrix, _embedding_id_to_index
    global _routing_version

    if embed_fn is None:
        mark_embeddings_degraded("embed_fn not provided")
        return

    agents = registry.list_all()
    if not agents:
        mark_embeddings_degraded("no agents loaded in registry")
        return

    texts: list[str] = []
    ids: list[str] = []
    for agent in agents:
        texts.append(_build_routing_text(agent))
        ids.append(agent.agent_id)

    try:
        embeddings = embed_fn(texts)
    # rationale: routing guard; falls back to deterministic routing on any error
    except Exception as e:
        mark_embeddings_degraded(f"{type(e).__name__}: {e}")
        logger.error(
            "compute_agent_embeddings_failed",
            error=str(e)[:300],
            agent_count=len(ids),
        )
        return

    try:
        matrix = np.asarray(embeddings, dtype=np.float64)
    # rationale: routing guard; falls back to deterministic routing on any error
    except Exception as e:
        mark_embeddings_degraded(f"matrix conversion failed: {e}")
        return

    if matrix.ndim != 2 or matrix.shape[0] != len(ids):
        mark_embeddings_degraded(
            f"matrix shape mismatch: {matrix.shape} vs {len(ids)} agents"
        )
        return

    # Atomic-ish swap: update globals together.
    _embedding_agent_ids = ids
    _embedding_matrix = matrix
    _embedding_id_to_index = {aid: i for i, aid in enumerate(ids)}
    _routing_version = _compute_routing_version(agents)

    mark_embeddings_ready()
    logger.info(
        "agent_embeddings_computed",
        agent_count=len(ids),
        dim=matrix.shape[1],
        routing_version=_routing_version[:12],
    )


# =============================================================================
# Phase 3: Embedding routing (masked similarity + bias)
# =============================================================================


def _embed_query(message: str) -> np.ndarray | None:
    """
    Embed a user query via the shared OpenAI embedding path, with cache
    metrics and a circuit breaker. Returns None on any failure.
    """
    try:
        from cyrenza.rag.embeddings import embed_text

        # Cache hit/miss is implicit in embed_text (LRU-cached). We can't
        # trivially distinguish hit vs miss without touching the internals,
        # so we just count every call as a query-embed attempt. Hit/miss
        # visibility can be added by wrapping embed_text with an explicit
        # cache probe in a future pass.
        _metrics.record_routing_embedding_cache(hit=False)
        vec = embed_text(message)
    # rationale: routing guard; falls back to deterministic routing on any error
    except Exception as e:
        logger.warning(
            "routing_query_embed_failed",
            error=str(e)[:200],
        )
        _metrics.record_routing_fallback("embedding_down")
        return None

    try:
        return np.asarray(vec, dtype=np.float64)
    # rationale: routing guard; falls back to deterministic routing on any error
    except Exception:
        return None


def _masked_similarity(
    query_vec: np.ndarray,
    allowed_indices: np.ndarray,
) -> np.ndarray:
    """
    Cosine similarity between `query_vec` and the rows of the global
    embedding matrix, restricted to `allowed_indices`.

    Returns a 1-D array of length `len(_embedding_agent_ids)`, with
    -inf in the positions that are NOT in `allowed_indices`. Callers
    use argmax / argsort directly on this array; the -inf rows will
    never win.

    Why mask instead of subset-and-multiply? Keeping the output shape
    stable at `len(_embedding_agent_ids)` means the index-to-agent_id
    mapping (`_embedding_agent_ids[i]`) is ALWAYS valid for any index
    returned. Subsetting to a smaller matrix introduces a separate
    index space and is a footgun for cross-tenant bugs.
    """
    assert _embedding_matrix is not None

    # Cosine = dot / (||row|| * ||query||)
    row_norms = np.linalg.norm(_embedding_matrix, axis=1)
    query_norm = float(np.linalg.norm(query_vec))
    if query_norm == 0:
        return np.full(_embedding_matrix.shape[0], -np.inf)

    denom = row_norms * query_norm
    denom = np.where(denom == 0, 1.0, denom)
    scores = (_embedding_matrix @ query_vec) / denom

    # Mask: set all non-allowed indices to -inf
    mask = np.full(_embedding_matrix.shape[0], -np.inf)
    mask[allowed_indices] = 0.0
    return scores + mask  # allowed rows unchanged, disallowed -> -inf


def _top_k_candidates(
    scores: np.ndarray,
    registry: AgentRegistry,
    k: int,
) -> list[CandidateAgent]:
    """Extract the top-K scoring allowed agents from a masked score array."""
    if scores.size == 0:
        return []

    # argsort descending; we only need the top-K so partition is faster
    # for large arrays, but for N=80 argsort is fine.
    order = np.argsort(scores)[::-1]

    out: list[CandidateAgent] = []
    for idx in order:
        s = float(scores[idx])
        if s == -np.inf:
            break  # reached masked rows; no more allowed agents
        if len(out) >= k:
            break
        aid = _embedding_agent_ids[int(idx)]
        agent = registry.get(aid)
        if not agent:
            # Registry desync (hot reload race). Skip.
            continue
        out.append(
            CandidateAgent(
                agent_id=aid,
                score=s,
                industry=agent.industry,
            )
        )
    return out


def _route_by_embedding(
    message: str,
    registry: AgentRegistry,
    tenant_ctx: TenantContext,
    allowed_indices: np.ndarray,
    thresholds: GateThresholds,
    settings_obj: Any,
) -> tuple[list[CandidateAgent], float]:
    """
    Phase 3: embed the query, compute masked cosine, apply biases,
    return top-K sorted candidates.

    Returns (candidates, embed_latency_ms). Candidates are AFTER bias
    application and re-sorting.
    """
    start = time.monotonic()
    query_vec = _embed_query(message)
    if query_vec is None:
        return [], (time.monotonic() - start) * 1000

    scores = _masked_similarity(query_vec, allowed_indices)

    # Apply biases per row (industry + attachment hint), in place.
    # Both biases are gated on minimum base score so noise doesn't win.
    if tenant_ctx.workspace_industry or tenant_ctx.attachment_industry_hint:
        for idx in allowed_indices:
            s = scores[idx]
            if s == -np.inf:
                continue
            aid = _embedding_agent_ids[int(idx)]
            agent = registry.get(aid)
            if agent is None:
                continue
            new_s = float(s)
            if tenant_ctx.workspace_industry:
                new_s = apply_industry_bias(
                    new_s,
                    is_industry_match=(agent.industry == tenant_ctx.workspace_industry),
                    boost=settings_obj.routing_industry_bias_boost,
                )
            if tenant_ctx.attachment_industry_hint:
                new_s = apply_attachment_hint_bias(
                    new_s,
                    is_hint_match=(
                        agent.industry == tenant_ctx.attachment_industry_hint
                    ),
                    boost=settings_obj.routing_attachment_hint_boost,
                )
            scores[idx] = new_s

    # Top-K extraction. We fetch up to the weak-score candidate count so
    # LLM tiebreak has room to work if the gate calls for it.
    k = max(
        settings_obj.routing_llm_weak_score_candidates,
        settings_obj.routing_llm_tight_margin_candidates,
        5,
    )
    candidates = _top_k_candidates(scores, registry, k)
    elapsed_ms = (time.monotonic() - start) * 1000
    return candidates, elapsed_ms


# =============================================================================
# Phase 5: LLM tiebreak
# =============================================================================


_LLM_FEW_SHOT = """\
Examples:

User message: "Review this NDA and flag unusual termination clauses"
{"agent_id": "contract-review", "reason": "NDA review, clause analysis"}

User message: "Build a DCF model for a SaaS with 40% growth"
{"agent_id": "valuation-analysis", "reason": "DCF modeling, corporate valuation"}

User message: "My cat learned to type"
{"agent_id": "none", "reason": "No agent handles pet content"}
"""


def _build_llm_prompt(
    message: str,
    candidates: list[CandidateAgent],
    registry: AgentRegistry,
    workspace_industry: str | None,
    attachment_hint: str | None,
) -> str:
    """
    Build the Gemini Flash prompt for tiebreak classification.

    Key design choices (see plan.md / audit report):
      - Uses routing_profile[:300] not description[:100] — more signal
      - Includes few-shot examples for format compliance
      - Provides a "none" escape hatch for no-good-match cases
      - Caps message at 500 chars (tokenizer + latency)
    """
    lines = ["Which agent should handle this user message?"]
    lines.append("")
    lines.append("Reply with ONLY valid JSON in this exact format:")
    lines.append('  {"agent_id": "<id from list OR \'none\'>", "reason": "short why"}')
    lines.append("")
    lines.append(_LLM_FEW_SHOT)
    lines.append("")
    lines.append("Agents (candidate shortlist):")
    for c in candidates:
        a = registry.get(c.agent_id)
        if a is None:
            continue
        profile = (a.routing_profile or a.description or "")[:300]
        lines.append(
            f"- {a.agent_id} ({a.industry}): {a.name} — {profile}"
        )
    if workspace_industry:
        lines.append("")
        lines.append(f"Workspace industry hint: {workspace_industry}")
    if attachment_hint:
        lines.append(f"Attachment industry hint: {attachment_hint}")
    lines.append("")
    lines.append(f"User message: {message[:500]}")
    return "\n".join(lines)


async def _route_by_llm(
    message: str,
    candidates: list[CandidateAgent],
    registry: AgentRegistry,
    tenant_ctx: TenantContext,
    settings_obj: Any,
) -> CandidateAgent | None:
    """
    Phase 5: LLM tiebreak.

    Returns a CandidateAgent from the provided `candidates` list, or
    None if:
      - LLM unavailable (no google_api_key, circuit open)
      - LLM timeout
      - LLM returned "none" (explicit escape hatch)
      - LLM returned an agent_id NOT in the candidate list
      - LLM returned malformed JSON

    The returned candidate's `score` is taken from the EMBEDDING score
    of the matched candidate, NOT from LLM self-confidence (we don't
    trust LLM self-confidence — see audit § M10).
    """
    if not settings_obj.routing_llm_enabled:
        return None

    # Per-tenant rate limit
    try:
        from cyrenza.app_utils import check_rate_limit

        await check_rate_limit(
            f"routing_llm:{tenant_ctx.tenant_id}",
            max_requests=settings_obj.routing_llm_rate_limit_rpm,
            window_seconds=60,
        )
    # rationale: routing guard; falls back to deterministic routing on any error
    except Exception as e:
        # Rate limit exceeded -> skip LLM, don't fail routing
        _metrics.record_routing_llm_outcome("rate_limited")
        logger.debug(
            "routing_llm_rate_limited",
            tenant_id=tenant_ctx.tenant_id,
            error=str(e)[:100],
        )
        return None

    try:
        from cyrenza.llm.providers import BlockDelta, get_provider
        from cyrenza.llm.registry import (
            ROUTING_MODEL,
            get_model,
            live_equivalent_model,
        )

        if not settings_obj.google_api_key:
            _metrics.record_routing_llm_outcome("circuit_open")
            return None

        # Redirect the billing-dead model id to the live equivalent so the
        # direct provider.stream() call below never hits a dead provider
        # (the all-Bedrock config maps the OpenAI ROUTING_MODEL to Claude on
        # Bedrock). stream_with_fallback does this for the main loop.
        model = live_equivalent_model(get_model(ROUTING_MODEL))
        provider = get_provider(model.provider)

        prompt = _build_llm_prompt(
            message,
            candidates,
            registry,
            tenant_ctx.workspace_industry,
            tenant_ctx.attachment_industry_hint,
        )

        response_text = ""
        try:
            async with asyncio.timeout(settings_obj.routing_llm_timeout_seconds):
                async for event in provider.stream(
                    model=model,
                    system_prompt=(
                        "You are a routing classifier. Reply with JSON only. "
                        "If no agent fits the message, reply with "
                        '{"agent_id": "none", "reason": "..."}'
                    ),
                    messages=[{"role": "user", "content": prompt}],
                    tools=None,
                    temperature=0.0,
                    max_tokens=150,
                ):
                    if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                        response_text += event.text
        except TimeoutError:
            _metrics.record_routing_llm_outcome("timeout")
            logger.debug("routing_llm_timeout", tenant_id=tenant_ctx.tenant_id)
            return None

        # Strip markdown code fences if present
        clean = response_text.strip()
        if clean.startswith("```"):
            clean = clean.split("\n", 1)[1] if "\n" in clean else clean[3:]
        if clean.endswith("```"):
            clean = clean[:-3]
        clean = clean.strip()

        try:
            parsed = _json.loads(clean)
        # rationale: routing guard; falls back to deterministic routing on any error
        except Exception:
            # Try to extract the first JSON object from the response
            m = re.search(r"\{.*?\}", clean, re.DOTALL)
            if m:
                try:
                    parsed = _json.loads(m.group(0))
                # rationale: routing guard; falls back to deterministic routing on any error
                except Exception:
                    _metrics.record_routing_llm_outcome("rejected_parse")
                    return None
            else:
                _metrics.record_routing_llm_outcome("rejected_parse")
                return None

        agent_id = parsed.get("agent_id", "").strip() if isinstance(parsed, dict) else ""
        if not agent_id or agent_id.lower() == "none":
            # Explicit "no match" escape hatch
            _metrics.record_routing_llm_outcome("rejected_membership")
            logger.debug(
                "routing_llm_no_match",
                tenant_id=tenant_ctx.tenant_id,
                reason=parsed.get("reason", "") if isinstance(parsed, dict) else "",
            )
            return None

        # Candidate membership validation
        matched = next((c for c in candidates if c.agent_id == agent_id), None)
        if matched is None:
            _metrics.record_routing_llm_outcome("rejected_membership")
            logger.warning(
                "routing_llm_out_of_candidates",
                tenant_id=tenant_ctx.tenant_id,
                llm_choice=agent_id,
                candidate_ids=[c.agent_id for c in candidates],
            )
            return None

        _metrics.record_routing_llm_outcome("accepted")
        return matched

    # rationale: routing guard; falls back to deterministic routing on any error
    except Exception as e:
        _metrics.record_routing_llm_outcome("rejected_parse")
        logger.debug(
            "routing_llm_unexpected_error",
            error=str(e)[:200],
            tenant_id=tenant_ctx.tenant_id,
        )
        return None


# =============================================================================
# Phase 2: build the allowed-index array for tenant filtering
# =============================================================================


def _build_allowed_indices(
    registry: AgentRegistry,
    tenant_ctx: TenantContext,
) -> tuple[np.ndarray, list[LoadedAgent]]:
    """
    Compute the row indices into `_embedding_matrix` that correspond to
    agents the tenant is permitted to use.

    Returns:
      (indices array, allowed agents list). Both are ordered the same
      way as `_embedding_agent_ids`, which matches the matrix rows.

    Uses registry.get_for_tenant as the single source of truth for
    tenant filtering.
    """
    allowed_agents = registry.get_for_tenant(
        enabled_industries=tenant_ctx.enabled_industries,
        disabled_agents=tenant_ctx.disabled_agents,
    )
    allowed_ids = {a.agent_id for a in allowed_agents}

    if _embedding_agent_ids:
        indices = np.array(
            [
                i
                for i, aid in enumerate(_embedding_agent_ids)
                if aid in allowed_ids
            ],
            dtype=np.int64,
        )
    else:
        indices = np.array([], dtype=np.int64)

    return indices, allowed_agents


# =============================================================================
# Phase 6: fallback chain
# =============================================================================


def _build_fallback_decision(
    registry: AgentRegistry,
    tenant_ctx: TenantContext,
    allowed_agents: list[LoadedAgent],
    reason: str,
    fallback_reason_metric: str,
    candidates: list[CandidateAgent] | None = None,
    message: str = "",
) -> tuple[LoadedAgent, RouteDecision] | None:
    """
    Build a fallback decision. Order:
      1. Workspace default agent, IF it's in the tenant's allowed set
      2. Top-embedding-score candidate from ``candidates`` (even when
         that score is below the noise floor) — at least the alphabet-
         agnostic best guess instead of "always picks ``actuarial-
         modeling`` because it sorts first." Marked low-confidence so
         the FE still surfaces disambiguation if it wants.
      3. Deterministic alphabetic-first as last-resort safety net (only
         hit when ``candidates`` is empty / unavailable, e.g. embeddings
         outage or zero-allowed-agents edge case)
      4. None if allowed_agents is empty (caller should 503)

    Emits cyrenza_routing_fallbacks_total{reason=...} on every fallback.
    """
    _metrics.record_routing_fallback(fallback_reason_metric)

    allowed_ids = {a.agent_id for a in allowed_agents}

    # 1. Workspace default
    if tenant_ctx.workspace_default_agent in allowed_ids:
        default_agent = registry.get(tenant_ctx.workspace_default_agent)
        if default_agent is not None:
            return default_agent, RouteDecision(
                agent_id=default_agent.agent_id,
                agent_name=default_agent.name,
                industry=default_agent.industry,
                confidence=1.0,
                reason=f"workspace default ({reason})",
                source="workspace_default",
                confidence_tier="high",
                candidates=[],
                routing_version=_routing_version,
            )

    # 2. Top-embedding-score fallback — when we have candidates, use the
    # top scorer even if below the noise floor. This is "least-bad guess"
    # rather than "alphabetic luck-of-the-draw." A buyer-side fairness
    # opinion prompt that scores 0.28 on `finance-fairness-opinion` and
    # 0.05 on `actuarial-modeling` will now route to the former even
    # under the FALLBACK path, not the latter (which used to win because
    # `actuarial-modeling` sorts first alphabetically).
    if candidates:
        # Filter to candidates that are still in the tenant-allowed set.
        # `candidates` comes from the embedding step, which already
        # respects the allowed_agents set; this re-filter is defensive.
        for cand in candidates:
            if cand.agent_id in allowed_ids:
                top_agent = registry.get(cand.agent_id)
                if top_agent is not None:
                    return top_agent, RouteDecision(
                        agent_id=top_agent.agent_id,
                        agent_name=top_agent.name,
                        industry=top_agent.industry,
                        # Surface the actual score even though it's low —
                        # FE displays this; users see "63% match" instead
                        # of an opaque 0.0.
                        confidence=float(getattr(cand, "score", 0.0) or 0.0),
                        reason=(
                            f"low-confidence top match ({reason}; "
                            f"score={getattr(cand, 'score', 0.0):.3f})"
                        ),
                        source="fallback",
                        confidence_tier="low",
                        candidates=[],
                        routing_version=_routing_version,
                    )

    # 3. Keyword last-resort — reached only when there are NO embedding
    #    candidates (embedding service down / matrix not built). Don't fall to
    #    alphabetic luck: score allowed agents by keyword overlap so an
    #    embeddings outage degrades to deterministic keyword routing instead of
    #    "every message goes to whoever sorts first" (the silent root cause of
    #    "routing always picks the same agent" while embeddings were dead).
    #    This path firing AT ALL means the embedding brain is unavailable — log
    #    LOUDLY so the outage is visible rather than masquerading as a route.
    if allowed_agents:
        logger.warning(
            "routing_degraded_embeddings_unavailable",
            reason=reason,
            allowed_count=len(allowed_agents),
            note="no embedding candidates; attempting keyword fallback",
        )
        if message.strip():
            try:
                kw = _route_by_keywords_v1(
                    message,
                    allowed_agents,
                    workspace_industry=tenant_ctx.workspace_industry,
                )
            # rationale: keyword matcher is best-effort; any failure drops to alphabetic
            except Exception:
                kw = None
            if kw is not None and kw.confidence > 0.0:
                kw_agent = registry.get(kw.agent_id)
                if kw_agent is not None:
                    return kw_agent, RouteDecision(
                        agent_id=kw_agent.agent_id,
                        agent_name=kw_agent.name,
                        industry=kw_agent.industry,
                        confidence=kw.confidence,
                        reason=(
                            f"keyword fallback — embeddings unavailable "
                            f"({reason}; score={kw.confidence:.3f})"
                        ),
                        source="fallback",
                        confidence_tier="low",
                        candidates=[],
                        routing_version=_routing_version,
                    )

        # 3b. Alphabetic absolute last-resort — no embedding candidates AND no
        #     keyword overlap (or empty message). Deterministic, but flagged
        #     hard: this is the worst case "we genuinely cannot tell."
        sorted_agents = sorted(allowed_agents, key=lambda a: a.agent_id)
        first = sorted_agents[0]
        logger.warning(
            "routing_alphabetic_last_resort",
            reason=reason,
            chosen=first.agent_id,
            note="no embedding candidates and no keyword overlap",
        )
        return first, RouteDecision(
            agent_id=first.agent_id,
            agent_name=first.name,
            industry=first.industry,
            confidence=0.0,
            reason=f"alphabetic last-resort fallback ({reason})",
            source="fallback",
            confidence_tier="low",
            candidates=[],
            routing_version=_routing_version,
        )

    return None


# =============================================================================
# Main entry point
# =============================================================================


async def route_to_agent(
    message: str,
    registry: AgentRegistry,
    *,
    tenant_ctx: TenantContext,
    db: Any = None,
) -> tuple[LoadedAgent, RouteDecision]:
    """
    Route a user message to the best-matching agent within the tenant's
    entitled agent set.

    Args:
      message: raw user input.
      registry: the agent registry (global).
      tenant_ctx: all tenant-scoped context needed for routing. Built
        by stream.py::_resolve_agent.
      db: database session (used only for fire-and-forget audit writes;
        may be None in tests).

    Returns:
      (agent, decision) — agent is the chosen LoadedAgent, decision
      carries the audit metadata.

    Raises:
      ValueError: if the tenant has zero allowed agents (misconfigured
        tenant). The caller is expected to map this to HTTP 503.
    """
    settings_obj = get_settings()
    phase_latencies: dict[str, float] = {}
    t0 = time.monotonic()

    # --- Phase 0: sanitize input ---
    t_phase = time.monotonic()
    sanitized = sanitize_routing_input(
        message, max_chars=settings_obj.routing_max_input_chars
    )
    phase_latencies["sanitize_ms"] = (time.monotonic() - t_phase) * 1000

    # --- Phase 2: tenant filter (Phase 1 happens in stream.py before us) ---
    t_phase = time.monotonic()
    allowed_indices, allowed_agents = _build_allowed_indices(registry, tenant_ctx)
    phase_latencies["tenant_filter_ms"] = (time.monotonic() - t_phase) * 1000

    if not allowed_agents:
        _metrics.record_routing_misconfig(tenant_ctx.tenant_id)
        raise ValueError(
            f"Tenant {tenant_ctx.tenant_id} has no enabled agents "
            "(enabled_industries + disabled_agents filter is empty)"
        )

    # Threshold snapshot: frozen for this decision; persisted to audit.
    # PR7 — per-tenant overrides take precedence over the global
    # settings. NULL columns fall through to settings, so a tenant
    # can override only ``relative_margin`` without touching the
    # rest. Cached 60s by routing_tuner so the per-request lookup
    # is cheap.
    tenant_overrides: dict[str, float | None] = {}
    if db is not None:
        try:
            from cyrenza.learning.routing_tuner import (
                get_tenant_threshold_overrides,
            )
            tenant_overrides = await get_tenant_threshold_overrides(
                tenant_id=tenant_ctx.tenant_id, db=db,
            )
        # rationale: per-tenant override lookup best-effort; fall back to global on any failure
        except Exception:
            tenant_overrides = {}
    thresholds = GateThresholds(
        high=tenant_overrides.get("high_threshold")
            or settings_obj.routing_high_threshold,
        medium=tenant_overrides.get("medium_threshold")
            or settings_obj.routing_medium_threshold,
        noisy=tenant_overrides.get("noisy_threshold")
            or settings_obj.routing_noisy_threshold,
        relative_margin=tenant_overrides.get("relative_margin")
            or settings_obj.routing_relative_margin,
    )

    # --- Empty after sanitization -> fallback (no routing signal) ---
    if not sanitized.cleaned:
        fb = _build_fallback_decision(
            registry,
            tenant_ctx,
            allowed_agents,
            reason="empty message",
            fallback_reason_metric="empty_message",
            message=sanitized.cleaned,
        )
        if fb is None:
            raise ValueError(f"Tenant {tenant_ctx.tenant_id} has no allowed agents")
        agent, decision = fb
        decision.phase_latencies_ms = phase_latencies
        _record_and_audit(
            decision, sanitized, tenant_ctx, thresholds, t0,
        )
        return agent, decision

    # --- Phase 3: embedding routing ---
    candidates: list[CandidateAgent] = []
    if is_embeddings_ready() and _embedding_matrix is not None:
        candidates, embed_ms = _route_by_embedding(
            sanitized.cleaned,
            registry,
            tenant_ctx,
            allowed_indices,
            thresholds,
            settings_obj,
        )
        phase_latencies["embed_ms"] = embed_ms
    else:
        phase_latencies["embed_ms"] = 0.0

    # No candidates at all -> fallback (embeddings down or empty tenant set)
    if not candidates:
        fb = _build_fallback_decision(
            registry,
            tenant_ctx,
            allowed_agents,
            reason="no candidates",
            fallback_reason_metric="no_candidates",
            message=sanitized.cleaned,
        )
        if fb is None:
            raise ValueError(f"Tenant {tenant_ctx.tenant_id} has no allowed agents")
        agent, decision = fb
        decision.phase_latencies_ms = phase_latencies
        _record_and_audit(
            decision, sanitized, tenant_ctx, thresholds, t0,
        )
        return agent, decision

    # --- Phase 4: decision gate ---
    t_phase = time.monotonic()
    scores = [c.score for c in candidates]
    gate = decide_gate(scores, thresholds)
    phase_latencies["gate_ms"] = (time.monotonic() - t_phase) * 1000

    # --- Phase 5: LLM tiebreak, if the gate wants it ---
    llm_ms = 0.0
    llm_choice: CandidateAgent | None = None
    if gate.action in (GateAction.LLM_TIGHT, GateAction.LLM_WEAK):
        _metrics.record_routing_ambiguous()
        t_phase = time.monotonic()
        k = (
            settings_obj.routing_llm_tight_margin_candidates
            if gate.action == GateAction.LLM_TIGHT
            else settings_obj.routing_llm_weak_score_candidates
        )
        shortlist = candidates[:k]
        llm_choice = await _route_by_llm(
            sanitized.cleaned,
            shortlist,
            registry,
            tenant_ctx,
            settings_obj,
        )
        llm_ms = (time.monotonic() - t_phase) * 1000
    phase_latencies["llm_ms"] = llm_ms

    # --- Assemble the decision ---
    final: CandidateAgent
    source: str
    reason: str
    degraded = False

    if llm_choice is not None:
        final = llm_choice
        source = "llm"
        reason = f"LLM tiebreak: {gate.reason}"
    elif gate.action == GateAction.ACCEPT_EMBEDDING:
        final = candidates[0]
        source = "embedding"
        reason = gate.reason
    elif gate.action == GateAction.ACCEPT_MEDIUM:
        final = candidates[0]
        source = "embedding"
        reason = f"medium confidence accepted: {gate.reason}"
    elif gate.action == GateAction.FALLBACK:
        # Pass embedding candidates so the fallback can pick the top-
        # scoring match instead of alphabetic-first.
        fb = _build_fallback_decision(
            registry,
            tenant_ctx,
            allowed_agents,
            reason="scores below noise floor",
            fallback_reason_metric="low_confidence",
            candidates=candidates,
            message=sanitized.cleaned,
        )
        # Diagnostic: when fallback fires, record the top-3 scores so
        # we can tell from logs WHY embedding routing missed.
        try:
            _top3 = candidates[:3] if candidates else []
            logger.warning(
                "routing_fallback_low_confidence",
                top_candidates=[
                    {"agent_id": c.agent_id, "score": float(c.score)}
                    for c in _top3
                ],
                tenant_id=tenant_ctx.tenant_id,
                noise_threshold=thresholds.noisy,
            )
        # rationale: diagnostic best-effort; never block routing
        except Exception:
            pass
        if fb is None:
            raise ValueError(f"Tenant {tenant_ctx.tenant_id} has no allowed agents")
        agent, decision = fb
        decision.candidates = _serialize_candidates(candidates[:5])
        decision.phase_latencies_ms = phase_latencies
        # Scores below the noise floor AND no workspace default: this is
        # fundamentally ambiguous. Frontend should offer disambiguation
        # rather than silently running the fallback agent.
        if decision.source != "workspace_default":
            decision.is_ambiguous = True
        _record_and_audit(
            decision, sanitized, tenant_ctx, thresholds, t0,
        )
        return agent, decision
    else:
        # The gate asked for an LLM tiebreak but it returned no valid candidate
        # (router LLM disabled, rate-limited, circuit open, timed out, or
        # malformed JSON). Graceful degradation: if the top embedding candidate
        # is at least a medium-confidence match, accept it (source=embedding,
        # degraded) instead of dropping to the workspace/alphabetic fallback.
        # The embedding signal alone is a far better answer than the
        # deterministic fallback whenever top1 is decent, and this keeps routing
        # usable when the router LLM is unavailable (provider 429, Bedrock not
        # yet live, etc.).
        if candidates and candidates[0].score >= thresholds.medium:
            _metrics.record_routing_llm_outcome("degraded_to_embedding")
            final = candidates[0]
            source = "embedding"
            reason = (
                f"router LLM unavailable; accepted top embedding match "
                f"(degraded): {gate.reason}"
            )
            degraded = True
            # falls through to the common assembly below
        else:
            # Top match too weak to trust without the LLM — fall back
            # deterministically and flag ambiguous for an optional
            # disambiguation UI.
            reason_metric = (
                "llm_timeout"
                if gate.action == GateAction.LLM_TIGHT
                else "llm_down"
            )
            fb = _build_fallback_decision(
                registry,
                tenant_ctx,
                allowed_agents,
                reason="LLM tiebreak produced no valid candidate",
                fallback_reason_metric=reason_metric,
                candidates=candidates,
                message=sanitized.cleaned,
            )
            if fb is None:
                raise ValueError(f"Tenant {tenant_ctx.tenant_id} has no allowed agents")
            agent, decision = fb
            decision.candidates = _serialize_candidates(candidates[:5])
            decision.phase_latencies_ms = phase_latencies
            # Mark ambiguous if no workspace default was used — the caller
            # can then emit a routing_ambiguous SSE event.
            if decision.source != "workspace_default":
                decision.is_ambiguous = True
            _record_and_audit(
                decision, sanitized, tenant_ctx, thresholds, t0,
            )
            return agent, decision

    agent = registry.get(final.agent_id)
    if agent is None:
        # Hot reload race: the registry no longer has this agent. Fall back.
        fb = _build_fallback_decision(
            registry,
            tenant_ctx,
            allowed_agents,
            reason="chosen agent vanished from registry",
            fallback_reason_metric="no_candidates",
            message=sanitized.cleaned,
        )
        if fb is None:
            raise ValueError(f"Tenant {tenant_ctx.tenant_id} has no allowed agents")
        agent, decision = fb
        decision.phase_latencies_ms = phase_latencies
        _record_and_audit(decision, sanitized, tenant_ctx, thresholds, t0)
        return agent, decision

    # Defense-in-depth: verify the chosen agent is in the allowed set.
    # Phase 2 guarantees this, but tenant filtering is critical enough
    # to double-check.
    if agent.agent_id not in {a.agent_id for a in allowed_agents}:
        logger.error(
            "routing_tenant_filter_violation",
            chosen=agent.agent_id,
            tenant_id=tenant_ctx.tenant_id,
        )
        fb = _build_fallback_decision(
            registry,
            tenant_ctx,
            allowed_agents,
            reason="tenant filter violation (defense in depth)",
            fallback_reason_metric="no_candidates",
            message=sanitized.cleaned,
        )
        if fb is None:
            raise ValueError(f"Tenant {tenant_ctx.tenant_id} has no allowed agents")
        agent, decision = fb
        decision.phase_latencies_ms = phase_latencies
        _record_and_audit(decision, sanitized, tenant_ctx, thresholds, t0)
        return agent, decision

    tier = classify_confidence_tier(final.score, thresholds)
    decision = RouteDecision(
        agent_id=agent.agent_id,
        agent_name=agent.name,
        industry=agent.industry,
        confidence=final.score,
        reason=reason,
        source=source,
        confidence_tier=tier,
        candidates=_serialize_candidates(candidates[:5]),
        phase_latencies_ms=phase_latencies,
        routing_version=_routing_version,
    )

    if degraded:
        # Top embedding match accepted because the router LLM was unavailable —
        # flag for an optional disambiguation UI (the caller may emit a
        # routing_ambiguous SSE event).
        decision.is_ambiguous = True

    _record_and_audit(decision, sanitized, tenant_ctx, thresholds, t0)
    return agent, decision


def _serialize_candidates(candidates: list[CandidateAgent]) -> list[dict]:
    """Serialize candidates for the SSE event + audit table."""
    return [
        {
            "agent_id": c.agent_id,
            "score": round(c.score, 4),
            "industry": c.industry,
        }
        for c in candidates
    ]


def _record_and_audit(
    decision: RouteDecision,
    sanitized: SanitizedInput,
    tenant_ctx: TenantContext,
    thresholds: GateThresholds,
    t0: float,
) -> None:
    """Emit metrics and fire-and-forget audit write."""
    total_ms = (time.monotonic() - t0) * 1000
    decision.phase_latencies_ms["total_ms"] = round(total_ms, 2)

    _metrics.record_routing_decision(
        source=decision.source,
        confidence=decision.confidence,
        industry=decision.industry,
        latency_seconds=total_ms / 1000.0,
    )

    settings_obj = get_settings()
    if not settings_obj.routing_audit_enabled:
        return

    preview: str | None = None
    if not settings_obj.routing_audit_redact_messages:
        preview = sanitized.cleaned[:255] if sanitized.cleaned else None

    record = RoutingAuditRecord(
        tenant_id=tenant_ctx.tenant_id,
        stream_id=tenant_ctx.stream_id or "",
        request_id=tenant_ctx.request_id,
        user_id=tenant_ctx.user_id,
        workspace_id=tenant_ctx.workspace_id,
        conversation_id=tenant_ctx.conversation_id,
        message_hash=sanitized.fingerprint,
        message_preview=preview,
        message_length=sanitized.original_length,
        selected_agent_id=decision.agent_id,
        routing_source=decision.source,
        routing_confidence=decision.confidence,
        routing_latency_ms=round(total_ms, 2),
        confidence_tier=decision.confidence_tier,
        workspace_industry=tenant_ctx.workspace_industry,
        attachment_industry_hint=tenant_ctx.attachment_industry_hint,
        routing_version=_routing_version,
        candidates=decision.candidates,
        phase_latencies_ms=decision.phase_latencies_ms,
        thresholds_snapshot=thresholds.to_dict(),
    )
    persist_routing_decision(record)


# =============================================================================
# Legacy v1 path (kept for shadow-mode comparison, Commit H)
# =============================================================================


def _route_by_keywords_v1(
    message: str,
    agents: list[LoadedAgent],
    workspace_industry: str | None = None,
) -> RouteDecision:
    """Legacy keyword matcher. Preserved for shadow-mode comparison."""
    message_lower = message.lower()
    message_words = set(re.findall(r"\b\w+\b", message_lower))

    best_agent = agents[0] if agents else None
    best_score = 0.0

    for agent in agents:
        routing_text = _build_routing_text(agent).lower()
        routing_words = set(re.findall(r"\b\w+\b", routing_text))

        overlap = len(message_words & routing_words)
        score = overlap / max(len(message_words), 1)

        tags = {t.lower() for t in (agent.spec.get("tags") or [])}
        tag_overlap = len(message_words & tags)
        score += tag_overlap * 0.3

        if workspace_industry and agent.industry == workspace_industry:
            score *= 1.2

        if score > best_score:
            best_score = score
            best_agent = agent

    if best_agent is None:
        raise ValueError("no agents")

    return RouteDecision(
        agent_id=best_agent.agent_id,
        agent_name=best_agent.name,
        industry=best_agent.industry,
        confidence=min(best_score, 1.0),
        reason=f"v1 keyword score: {best_score:.3f}",
        source="keyword",
        confidence_tier=(
            "high" if best_score >= 0.65 else "medium" if best_score >= 0.45 else "low"
        ),
    )
