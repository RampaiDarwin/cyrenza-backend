"""
Determinism tests — same query, same tenant, same agent, every time.

A routing system that sometimes picks different agents for identical
inputs is unusable as a foundation for audit logging, billing, or
quality regression testing. The hardened router makes several
promises about determinism:

  - No iteration-order bias (D4): fallback picks alphabetically-first
    agent, not filesystem-order first.
  - No LLM drift: LLM tiebreak only fires when the decision gate says
    so, and when it does fire, the candidate list is deterministic
    (top-K from the same embedding scores).
  - Phase 3 (embedding) is deterministic by construction — same query
    through the same embedding model yields the same vector.
  - Phase 4 (gate) is a pure function of scores + thresholds.

These tests run each query N times and assert identical output.
Run with mocked embeddings so there's no randomness leak from the
LLM path.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from cyrenza.agents.router import CandidateAgent, TenantContext, route_to_agent


pytestmark = pytest.mark.asyncio


def make_ctx() -> TenantContext:
    return TenantContext(
        tenant_id="determinism-tenant",
        enabled_industries=[],
        disabled_agents=[],
        workspace_id="det-ws",
    )


class TestRoutingDeterminism:
    async def test_same_mocked_candidates_produces_same_agent(self, agent_registry):
        """Routing the same query with fixed mock output always picks the same agent."""
        candidates = [
            CandidateAgent(agent_id="test-analyst", score=0.85, industry="finance"),
            CandidateAgent(
                agent_id="cre-valuation",
                score=0.30,
                industry="commercial_real_estate",
            ),
        ]
        results = []
        with (
            patch("cyrenza.agents.router.is_embeddings_ready", return_value=True),
            patch("cyrenza.agents.router._embedding_matrix", new=object()),
            patch(
                "cyrenza.agents.router._route_by_embedding",
                return_value=(candidates, 5.0),
            ),
        ):
            for _ in range(10):
                agent, _ = await route_to_agent(
                    "credit risk analysis",
                    agent_registry,
                    tenant_ctx=make_ctx(),
                )
                results.append(agent.agent_id)

        assert len(set(results)) == 1, (
            f"Non-deterministic routing: got {set(results)} across 10 runs"
        )

    async def test_fallback_is_deterministic(self, agent_registry):
        """When embeddings are unavailable, fallback picks the same agent each time."""
        results = []
        with (
            patch("cyrenza.agents.router.is_embeddings_ready", return_value=False),
            patch("cyrenza.agents.router._embedding_matrix", new=None),
        ):
            for _ in range(10):
                agent, decision = await route_to_agent(
                    "anything at all",
                    agent_registry,
                    tenant_ctx=make_ctx(),
                )
                results.append((agent.agent_id, decision.source))

        assert len(set(results)) == 1, (
            f"Non-deterministic fallback: got {set(results)} across 10 runs"
        )
        assert results[0][1] == "fallback"

    async def test_empty_message_fallback_is_deterministic(self, agent_registry):
        """Empty messages consistently fall back to the same agent."""
        results = []
        for _ in range(10):
            agent, _ = await route_to_agent(
                "",
                agent_registry,
                tenant_ctx=make_ctx(),
            )
            results.append(agent.agent_id)

        assert len(set(results)) == 1, (
            f"Non-deterministic empty fallback: got {set(results)} across 10 runs"
        )

    async def test_fallback_picks_alphabetically_first_agent(self, agent_registry):
        """D4 fix — fallback is alphabetical by agent_id, not filesystem order."""
        with (
            patch("cyrenza.agents.router.is_embeddings_ready", return_value=False),
            patch("cyrenza.agents.router._embedding_matrix", new=None),
        ):
            agent, _ = await route_to_agent(
                "",
                agent_registry,
                tenant_ctx=make_ctx(),
            )

        # The fixture has 3 agents: cre-valuation, general-assistant, test-analyst.
        # Alphabetical first is "cre-valuation".
        assert agent.agent_id == "cre-valuation", (
            f"Expected alphabetically-first agent 'cre-valuation', "
            f"got {agent.agent_id!r}"
        )
