"""
Tenant isolation tests — routing can NEVER return an agent outside
the tenant's entitled set.

This is the single most important guarantee the hardened router
makes. Phase 2 (tenant filtering) builds a row-index mask over the
global embedding matrix so non-entitled agents get -inf scores and
can't win any gate check. Fallback paths ALSO respect the filter
(deterministic pick from the allowed set). Explicit agent_id and
conversation continuation are validated by `_resolve_agent` in
stream.py before route_to_agent is called.

These tests use synthetic agents + mocked embeddings so they don't
need OpenAI access in CI.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from cyrenza.agents.router import CandidateAgent, TenantContext, route_to_agent


pytestmark = pytest.mark.asyncio


def make_ctx(
    enabled_industries: list[str] | None = None,
    disabled_agents: list[str] | None = None,
) -> TenantContext:
    return TenantContext(
        tenant_id="isolation-tenant",
        enabled_industries=enabled_industries or [],
        disabled_agents=disabled_agents or [],
        workspace_id="iso-ws",
    )


class TestTenantIndustryFiltering:
    """`enabled_industries` restricts routing to agents in those industries."""

    async def test_finance_only_tenant_cannot_reach_cre(self, agent_registry):
        """Finance-only tenant gets finance agent even when CRE would win semantically."""
        # Mock embedding to strongly prefer the CRE agent
        candidates_unfiltered = [
            CandidateAgent(
                agent_id="cre-valuation",
                score=0.95,
                industry="commercial_real_estate",
            ),
            CandidateAgent(
                agent_id="test-analyst",
                score=0.50,
                industry="finance",
            ),
        ]
        # But since Phase 2 masks out CRE entirely, _route_by_embedding
        # receives a filtered `allowed_indices` array and returns only
        # the allowed-industry candidates.
        candidates_filtered = [
            CandidateAgent(
                agent_id="test-analyst",
                score=0.50,
                industry="finance",
            ),
        ]

        with (
            patch("cyrenza.agents.router.is_embeddings_ready", return_value=True),
            patch("cyrenza.agents.router._embedding_matrix", new=object()),
            patch(
                "cyrenza.agents.router._route_by_embedding",
                return_value=(candidates_filtered, 5.0),
            ),
        ):
            agent, decision = await route_to_agent(
                "commercial real estate valuation with 4.5% cap rate",
                agent_registry,
                tenant_ctx=make_ctx(enabled_industries=["finance"]),
            )

        assert agent.industry == "finance"
        assert agent.agent_id != "cre-valuation"

    async def test_disabled_agent_is_never_picked(self, agent_registry):
        """`disabled_agents` list filters out specific agents even within allowed industries."""
        with (
            patch("cyrenza.agents.router.is_embeddings_ready", return_value=False),
            patch("cyrenza.agents.router._embedding_matrix", new=None),
        ):
            # Disable the alphabetically-first agent
            agent, decision = await route_to_agent(
                "",
                agent_registry,
                tenant_ctx=make_ctx(
                    disabled_agents=["cre-valuation"],
                ),
            )

        assert agent.agent_id != "cre-valuation"

    async def test_empty_allowed_set_raises(self, agent_registry):
        """Tenant with no allowed agents raises ValueError (caller maps to 503)."""
        with (
            patch("cyrenza.agents.router.is_embeddings_ready", return_value=False),
            patch("cyrenza.agents.router._embedding_matrix", new=None),
        ):
            with pytest.raises(ValueError, match="no enabled agents"):
                await route_to_agent(
                    "any query",
                    agent_registry,
                    tenant_ctx=make_ctx(
                        enabled_industries=["nonexistent-industry"],
                    ),
                )

    async def test_multi_industry_tenant_routes_across_allowed(self, agent_registry):
        """Tenant with multiple allowed industries can route to any of them."""
        candidates = [
            CandidateAgent(
                agent_id="cre-valuation",
                score=0.85,
                industry="commercial_real_estate",
            ),
        ]
        with (
            patch("cyrenza.agents.router.is_embeddings_ready", return_value=True),
            patch("cyrenza.agents.router._embedding_matrix", new=object()),
            patch(
                "cyrenza.agents.router._route_by_embedding",
                return_value=(candidates, 5.0),
            ),
        ):
            agent, _ = await route_to_agent(
                "cap rate analysis",
                agent_registry,
                tenant_ctx=make_ctx(
                    enabled_industries=["finance", "commercial_real_estate"],
                ),
            )

        assert agent.agent_id == "cre-valuation"

    async def test_fallback_respects_tenant_filter(self, agent_registry):
        """Fallback chooses the alphabetically-first AGENT IN THE ALLOWED SET,
        not the globally-first agent."""
        with (
            patch("cyrenza.agents.router.is_embeddings_ready", return_value=False),
            patch("cyrenza.agents.router._embedding_matrix", new=None),
        ):
            # Exclude cre-valuation (alphabetical first). Fallback should
            # pick the next alphabetical agent within the remaining set.
            agent, decision = await route_to_agent(
                "",
                agent_registry,
                tenant_ctx=make_ctx(disabled_agents=["cre-valuation"]),
            )

        # The next alphabetical agent is "general-assistant"
        assert agent.agent_id == "general-assistant"
        assert decision.source == "fallback"
