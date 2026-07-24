"""Firm-disabled CRE skills can never be selected by routing."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from cyrenza.agents.router import CandidateAgent, TenantContext, route_to_agent

pytestmark = pytest.mark.asyncio


def make_ctx(
    disabled_agents: list[str] | None = None,
) -> TenantContext:
    return TenantContext(
        tenant_id="isolation-tenant",
        disabled_agents=disabled_agents or [],
        workspace_id="iso-ws",
    )


class TestFirmSkillFiltering:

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
            disabled = [
                agent.agent_id
                for agent in agent_registry.get_by_industry(
                    "commercial_real_estate"
                )
            ]
            with pytest.raises(ValueError, match="no enabled CRE skills"):
                await route_to_agent(
                    "any query",
                    agent_registry,
                    tenant_ctx=make_ctx(disabled_agents=disabled),
                )

    async def test_cre_skill_can_be_selected(self, agent_registry):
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
                tenant_ctx=make_ctx(),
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
