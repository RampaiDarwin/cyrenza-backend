"""Tier E1 #E1.2 — per-cluster LLM narrative pass.

Before this module, a corpus run produced stats + dedup'd themes +
flag counts. At 50+ clusters the aggregate stops being human-legible:
the reviewer sees 500 pattern strings and no story.

This module turns each cluster's structured findings into a
**2-paragraph narrative**:

* **Paragraph 1** — what this cluster is *about* (dominant doc type,
  key subjects, common patterns).
* **Paragraph 2** — risks / anomalies / actions (top flags, outliers,
  recommended next steps).

One expert-tier LLM call per cluster. Cost bound at 500 docs ≈ $30
per corpus run — a rounding error against the per-extraction spend.
Reuses the ``insight_synthesis`` pattern from
:mod:`cyrenza.tools.batch.cross_intel` (model-resolve → provider.stream
→ fence-strip).

Best-effort: every failure path returns ``""`` so the orchestrator
keeps running. The aggregate still ships even if narratives broke.
"""

from __future__ import annotations

import json
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


# Keep the model tier bounded — per-cluster narrative is a summarisation
# task, not extraction. Expert tier is overkill at 500+ clusters; standard
# is the cost-quality sweet spot. Override via settings when we have
# data to say it matters.
_NARRATIVE_TIER = "standard"
_NARRATIVE_MAX_TOKENS = 1024
_NARRATIVE_TEMPERATURE = 0.2


_SYSTEM_PROMPT = (
    "You are a corpus analyst. Given structured findings about one "
    "thematic cluster of documents, write a 2-paragraph narrative for "
    "an executive reviewer.\n\n"
    "Paragraph 1: describe what this cluster is about — dominant "
    "document type, key subjects, common patterns observed across the "
    "docs. Specific, not generic.\n\n"
    "Paragraph 2: risks, anomalies, and actionable recommendations. "
    "Concrete, scoped to what the findings support. Do not speculate "
    "beyond the data.\n\n"
    "Respond with plain prose only — no JSON, no bullets, no headings. "
    "Total length 120–250 words."
)


def _build_user_prompt(
    *,
    cluster_id: int,
    file_count: int,
    stats: dict[str, Any],
    insights: dict[str, Any],
    flags: list[dict[str, Any]],
    agent_prompt: str,
    agent_industry: str,
) -> str:
    """Assemble the structured findings into a user turn the model
    can narrate over. Caps per-section to keep total tokens bounded."""
    parts: list[str] = []
    if agent_industry:
        parts.append(f"Industry context: {agent_industry}.")
    if agent_prompt:
        # Compact — just the first 500 chars of the agent's own system
        # prompt so the narrative voice matches. Full prompt would
        # easily blow past the model's attention budget.
        parts.append(
            "Calling agent's framework (excerpt): "
            f"{agent_prompt[:500]}"
        )
    parts.append(
        f"Cluster id: {cluster_id}. "
        f"Document count: {file_count}."
    )
    # Stats block — field distributions + avg completeness.
    if stats:
        parts.append(
            "Cluster statistics:\n"
            f"{json.dumps(stats, default=str, indent=1)[:2000]}"
        )
    # Insights block — patterns / anomalies / recommendations.
    if insights:
        parts.append(
            "Cross-document insights:\n"
            f"{json.dumps(insights, default=str, indent=1)[:2000]}"
        )
    # Top flags — at most 10, preserve file references for grounding.
    if flags:
        top_flags = flags[:10]
        parts.append(
            "Top consistency flags:\n"
            f"{json.dumps(top_flags, default=str, indent=1)[:1500]}"
        )
    return "\n\n".join(parts)


async def summarise_cluster(
    *,
    cluster_id: int,
    file_count: int,
    batch_result: dict[str, Any] | None,
    agent_prompt: str = "",
    agent_industry: str = "",
) -> str:
    """Generate a 2-paragraph narrative for one cluster.

    Returns ``""`` on any failure — the caller (hierarchical
    orchestrator) treats narrative generation as a strictly-additive
    layer that must never break the aggregate path.
    """
    if not batch_result:
        return ""

    ci = batch_result.get("cross_document_intelligence") or {}
    stats = ci.get("statistical_summary") or {}
    insights = ci.get("insights") or {}
    flags = batch_result.get("consistency_flags") or []

    # Skip the LLM call when the cluster has nothing substantive to
    # narrate over — avoids burning tokens on near-empty clusters
    # (e.g. a single-file cluster with no cross-document stats).
    if not stats and not insights and not flags:
        return ""

    user_prompt = _build_user_prompt(
        cluster_id=cluster_id, file_count=file_count,
        stats=stats, insights=insights, flags=flags,
        agent_prompt=agent_prompt, agent_industry=agent_industry,
    )

    try:
        from cyrenza.llm.capacity import get_capacity_limiter
        from cyrenza.llm.providers import BlockDelta, get_provider
        from cyrenza.llm.registry import live_equivalent_model, resolve_model

        # Redirect the billing-dead model id to the live equivalent so the
        # direct provider.stream() call never hits a dead provider (the
        # all-Bedrock config maps the OpenAI tier model to Claude on Bedrock).
        # stream_with_fallback does this for the main loop.
        model = live_equivalent_model(resolve_model(_NARRATIVE_TIER))
        provider = get_provider(model.provider)
        limiter = get_capacity_limiter(model.provider, _NARRATIVE_TIER)

        # Tier F1 — cache the system prompt. Every cluster in a
        # corpus run sees the same _SYSTEM_PROMPT, so N-1 of the N
        # cluster narrative calls hit the Anthropic cache.
        cacheable_system: str | list[dict[str, Any]] = _SYSTEM_PROMPT
        if getattr(model, "supports_prompt_cache", False):
            from cyrenza.llm.cache_control import (
                build_cacheable_system_prompt,
            )
            cacheable_system = build_cacheable_system_prompt(
                cached_prefix=_SYSTEM_PROMPT,
            )

        chunks: list[str] = []
        async with limiter:
            async for event in provider.stream(
                model=model, system_prompt=cacheable_system,
                messages=[{"role": "user", "content": user_prompt}],
                tools=None,
                temperature=_NARRATIVE_TEMPERATURE,
                max_tokens=_NARRATIVE_MAX_TOKENS,
            ):
                if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                    chunks.append(event.text)
        narrative = "".join(chunks).strip()
        if not narrative:
            _record_outcome(agent_industry, "empty")
            return ""
        _record_outcome(agent_industry, "success")
        return narrative
    # rationale: cluster narrative is additive — any failure degrades
    # silently to an empty string and the aggregate still ships.
    except Exception as exc:
        logger.debug(
            "cluster_narrative_failed",
            cluster_id=cluster_id, error=str(exc)[:200],
        )
        _record_outcome(agent_industry, "error")
        return ""


def _record_outcome(agent_industry: str, outcome: str) -> None:
    try:
        from cyrenza.observability.metrics import (
            record_corpus_cluster_narrative,
        )
        record_corpus_cluster_narrative(
            agent_industry=agent_industry or "unknown",
            outcome=outcome,
        )
    # rationale: metric emission best-effort
    except Exception:
        pass


__all__ = ["summarise_cluster"]
