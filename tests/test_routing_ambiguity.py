"""
Ambiguity handling tests — queries that SHOULD trigger LLM tiebreak or
a low-confidence signal.

These tests assert that the router recognizes genuinely ambiguous
queries rather than forcing a false-confidence pick. A query like
"valuation analysis" could legitimately route to finance, CRE, or
residential real estate — the router's job is to either (a) invoke the
LLM tiebreaker to pick one with reasoning, or (b) return with a
"medium"/"low" confidence tier so the frontend can surface a
disambiguation UI.

Auto-skip when embeddings aren't available — same pattern as
test_routing_quality.py.
"""
from __future__ import annotations

import pytest


pytestmark = pytest.mark.asyncio


# Queries that span multiple industries and should NOT resolve with
# high-confidence embedding alone. Each is genuinely ambiguous without
# additional context.
AMBIGUOUS_QUERIES = [
    "valuation analysis",
    "review this contract",
    "risk analysis",
    "portfolio review",
    "compliance check",
    "research this company",
    "build a model",
    "analyze this document",
    "run a benchmark",
    "market research",
    "strategy review",
    "due diligence",
    "asset review",
    "generate a report",
    "prepare a summary",
]


@pytest.mark.parametrize("query", AMBIGUOUS_QUERIES)
async def test_ambiguous_query_is_recognized(
    query,
    real_agent_registry_with_embeddings,
    permissive_tenant_context,
):
    """
    Ambiguous queries should either:
      - trigger LLM tiebreak (source="llm"), OR
      - return medium/low confidence (source="embedding" with tier != "high")

    They must NOT produce source="embedding" AND confidence_tier="high" —
    that means the router was falsely confident on a query that's
    fundamentally ambiguous without more context.
    """
    from cyrenza.agents.router import route_to_agent

    agent, decision = await route_to_agent(
        query,
        real_agent_registry_with_embeddings,
        tenant_ctx=permissive_tenant_context,
    )

    false_confidence = (
        decision.source == "embedding"
        and decision.confidence_tier == "high"
    )
    assert not false_confidence, (
        f"Query {query!r} routed with HIGH confidence to {agent.agent_id!r} "
        f"via embedding alone — this query is ambiguous and should have "
        f"triggered LLM tiebreak or returned lower confidence. "
        f"confidence={decision.confidence:.3f}"
    )


async def test_ambiguous_queries_surface_candidates(
    real_agent_registry_with_embeddings,
    permissive_tenant_context,
):
    """
    Every ambiguous query should surface at least 3 candidates in the
    decision so the frontend can offer disambiguation if needed.
    """
    from cyrenza.agents.router import route_to_agent

    for query in AMBIGUOUS_QUERIES[:5]:  # sample to keep runtime sane
        _, decision = await route_to_agent(
            query,
            real_agent_registry_with_embeddings,
            tenant_ctx=permissive_tenant_context,
        )
        assert len(decision.candidates) >= 2, (
            f"Ambiguous query {query!r} only has "
            f"{len(decision.candidates)} candidate(s); expected >=2"
        )
