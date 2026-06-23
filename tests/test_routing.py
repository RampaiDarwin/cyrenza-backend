"""
Routing tests — message → correct agent.

These tests exercise the hardened 7-phase router via the `route_to_agent`
public API. They use synthetic test agents from the `agent_registry` fixture
(3 agents); real-YAML regression tests live in `test_routing_quality.py`.

All routing calls go through a `TenantContext` built with
`make_permissive_tenant_context()` so tenant filtering is permissive by
default (all industries allowed). For tenant-isolation tests see
`test_routing_tenant_isolation.py`.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.agents.router import (
    CandidateAgent,
    TenantContext,
    route_to_agent,
)


def make_permissive_tenant_context(
    tenant_id: str = "test-tenant",
    workspace_industry: str | None = None,
) -> TenantContext:
    """Build a TenantContext that allows all industries and agents.

    Used by unit tests that don't care about tenant filtering. Real-world
    callers build this from the database; tests construct it directly.
    """
    return TenantContext(
        tenant_id=tenant_id,
        enabled_industries=[],  # empty means "all industries allowed"
        disabled_agents=[],
        workspace_id="test-workspace",
        workspace_industry=workspace_industry,
        workspace_default_agent=None,
        attachment_industry_hint=None,
        user_id="test-user",
        conversation_id=None,
    )


def _mock_embed_return(top_agent_id: str, top_industry: str) -> list[CandidateAgent]:
    """Build a deterministic mocked embedding result for unit tests.

    Real-world semantic routing is exercised by the regression suite
    against the full agent catalog with real embeddings. These unit
    tests just need to prove the decision gate dispatches correctly.
    """
    return [
        CandidateAgent(agent_id=top_agent_id, score=0.82, industry=top_industry),
        CandidateAgent(
            agent_id="general-assistant", score=0.32, industry="business",
        ),
    ]


class TestBasicRouting:
    """Route real messages through the full cascade against synthetic agents.

    Tests in this class mock `_route_by_embedding` because the test
    environment has no OpenAI access and the 3 synthetic agents would
    not produce meaningful cosine similarity anyway. The realistic
    end-to-end routing quality is verified by `test_routing_quality.py`
    against the real 80-agent registry.
    """

    @pytest.mark.asyncio
    async def test_finance_query_routes_to_finance(self, agent_registry):
        candidates = _mock_embed_return("test-analyst", "finance")
        with (
            patch(
                "cyrenza.agents.router.is_embeddings_ready",
                return_value=True,
            ),
            patch(
                "cyrenza.agents.router._embedding_matrix",
                new=object(),
            ),
            patch(
                "cyrenza.agents.router._route_by_embedding",
                return_value=(candidates, 5.0),
            ),
        ):
            agent, decision = await route_to_agent(
                "Analyze the credit risk profile of this corporate borrower",
                agent_registry,
                tenant_ctx=make_permissive_tenant_context(),
            )
        assert agent.industry == "finance"
        assert decision.agent_id == agent.agent_id
        assert decision.source == "embedding"

    @pytest.mark.asyncio
    async def test_cre_query_routes_to_cre(self, agent_registry):
        candidates = _mock_embed_return("cre-valuation", "commercial_real_estate")
        with (
            patch(
                "cyrenza.agents.router.is_embeddings_ready",
                return_value=True,
            ),
            patch(
                "cyrenza.agents.router._embedding_matrix",
                new=object(),
            ),
            patch(
                "cyrenza.agents.router._route_by_embedding",
                return_value=(candidates, 5.0),
            ),
        ):
            agent, decision = await route_to_agent(
                "Calculate the cap rate for this commercial property with NOI of $500K",
                agent_registry,
                tenant_ctx=make_permissive_tenant_context(),
            )
        assert agent.industry == "commercial_real_estate"

    @pytest.mark.asyncio
    async def test_general_query_gets_an_agent(self, agent_registry):
        """Off-topic queries land on SOME agent (fallback path)."""
        agent, decision = await route_to_agent(
            "What's the weather like?",
            agent_registry,
            tenant_ctx=make_permissive_tenant_context(),
        )
        assert agent is not None
        assert agent.agent_id is not None
        assert decision.agent_id == agent.agent_id

    @pytest.mark.asyncio
    async def test_industry_bias_routes_to_biased_industry(self, agent_registry):
        """When workspace industry is set AND mocked embedding is strong on
        the biased agent, routing picks it."""
        candidates = _mock_embed_return("cre-valuation", "commercial_real_estate")
        with (
            patch(
                "cyrenza.agents.router.is_embeddings_ready",
                return_value=True,
            ),
            patch(
                "cyrenza.agents.router._embedding_matrix",
                new=object(),
            ),
            patch(
                "cyrenza.agents.router._route_by_embedding",
                return_value=(candidates, 5.0),
            ),
        ):
            agent_cre_bias, decision = await route_to_agent(
                "property valuation",
                agent_registry,
                tenant_ctx=make_permissive_tenant_context(
                    workspace_industry="commercial_real_estate",
                ),
            )
        assert agent_cre_bias.industry == "commercial_real_estate"

    @pytest.mark.asyncio
    async def test_empty_message_returns_fallback(self, agent_registry):
        """Empty messages short-circuit to deterministic fallback."""
        agent, decision = await route_to_agent(
            "",
            agent_registry,
            tenant_ctx=make_permissive_tenant_context(),
        )
        assert agent is not None
        # Empty messages always take the fallback path
        assert decision.source == "fallback"

    @pytest.mark.asyncio
    async def test_long_message_doesnt_crash(self, agent_registry):
        """Very long messages are capped and routed successfully."""
        long_msg = "financial analysis " * 500
        agent, decision = await route_to_agent(
            long_msg,
            agent_registry,
            tenant_ctx=make_permissive_tenant_context(),
        )
        assert agent is not None

    @pytest.mark.asyncio
    async def test_decision_has_all_required_fields(self, agent_registry):
        """RouteDecision shape is stable for audit persistence + SSE emission."""
        agent, decision = await route_to_agent(
            "Help me review a contract",
            agent_registry,
            tenant_ctx=make_permissive_tenant_context(),
        )
        assert decision.agent_id
        assert decision.agent_name
        assert decision.industry
        assert decision.source in (
            "embedding", "llm", "keyword", "fallback",
            "explicit", "continuation", "workspace_default",
        )
        assert decision.confidence_tier in ("high", "medium", "low")
        assert isinstance(decision.phase_latencies_ms, dict)

    @pytest.mark.asyncio
    async def test_source_is_never_unknown(self, agent_registry):
        """Routing can never produce an undocumented source label."""
        for query in [
            "legal contract review",
            "xyzzy nothing matches",
            "",
            "financial modeling",
        ]:
            _, decision = await route_to_agent(
                query,
                agent_registry,
                tenant_ctx=make_permissive_tenant_context(),
            )
            assert decision.source in (
                "embedding", "llm", "keyword", "fallback",
                "explicit", "continuation", "workspace_default",
            ), f"Unknown source {decision.source!r} for query {query!r}"


class TestAgentRegistry:
    def test_load_agents(self, agent_registry):
        assert agent_registry.count == 3

    def test_get_by_id(self, agent_registry):
        agent = agent_registry.get("test-analyst")
        assert agent is not None
        assert agent.name == "Test Financial Analyst"

    def test_get_missing_agent(self, agent_registry):
        assert agent_registry.get("nonexistent") is None

    def test_get_by_industry(self, agent_registry):
        finance_agents = agent_registry.get_by_industry("finance")
        assert len(finance_agents) == 1
        assert finance_agents[0].agent_id == "test-analyst"

    def test_list_all(self, agent_registry):
        all_agents = agent_registry.list_all()
        assert len(all_agents) == 3

    def test_industries(self, agent_registry):
        industries = agent_registry.industries
        assert "finance" in industries
        assert "commercial_real_estate" in industries


class TestRoutingCascadeMocked:
    """
    Cascade tests with the embedding/LLM phases mocked.

    These tests prove the decision gate logic works as designed without
    requiring real OpenAI/Gemini calls. Real end-to-end cascade testing
    happens in the regression suite against the real registry.
    """

    @pytest.mark.asyncio
    async def test_high_confidence_embedding_skips_llm(self, agent_registry):
        """top >= 0.65 with clear margin → accept, no LLM call."""
        candidates = [
            CandidateAgent(
                agent_id="test-analyst",
                score=0.82,
                industry="finance",
            ),
            CandidateAgent(
                agent_id="cre-valuation",
                score=0.35,
                industry="commercial_real_estate",
            ),
        ]

        with (
            patch(
                "cyrenza.agents.router.is_embeddings_ready",
                return_value=True,
            ),
            patch(
                "cyrenza.agents.router._embedding_matrix",
                new=object(),  # truthy sentinel
            ),
            patch(
                "cyrenza.agents.router._route_by_embedding",
                return_value=(candidates, 5.0),
            ),
            patch(
                "cyrenza.agents.router._route_by_llm",
                new_callable=AsyncMock,
            ) as mock_llm,
        ):
            agent, decision = await route_to_agent(
                "credit risk analysis for corporate borrower",
                agent_registry,
                tenant_ctx=make_permissive_tenant_context(),
            )

        assert decision.source == "embedding"
        assert decision.agent_id == "test-analyst"
        mock_llm.assert_not_called()

    @pytest.mark.asyncio
    async def test_tight_margin_triggers_llm_tiebreak(self, agent_registry):
        """top is strong but tight with second → LLM tiebreak runs."""
        candidates = [
            CandidateAgent(
                agent_id="test-analyst",
                score=0.75,
                industry="finance",
            ),
            CandidateAgent(
                agent_id="cre-valuation",
                score=0.74,
                industry="commercial_real_estate",
            ),
        ]
        llm_pick = CandidateAgent(
            agent_id="cre-valuation",
            score=0.74,
            industry="commercial_real_estate",
        )
        with (
            patch(
                "cyrenza.agents.router.is_embeddings_ready",
                return_value=True,
            ),
            patch(
                "cyrenza.agents.router._embedding_matrix",
                new=object(),
            ),
            patch(
                "cyrenza.agents.router._route_by_embedding",
                return_value=(candidates, 5.0),
            ),
            patch(
                "cyrenza.agents.router._route_by_llm",
                new_callable=AsyncMock,
                return_value=llm_pick,
            ) as mock_llm,
        ):
            agent, decision = await route_to_agent(
                "valuation analysis",
                agent_registry,
                tenant_ctx=make_permissive_tenant_context(),
            )

        assert decision.source == "llm"
        assert decision.agent_id == "cre-valuation"
        mock_llm.assert_called_once()

    @pytest.mark.asyncio
    async def test_low_signal_escalates_to_llm_tiebreak(self, agent_registry):
        """top < noisy threshold → LLM tiebreak still runs (NEW CONTRACT).

        The earlier shape was "below noise floor, skip LLM, deterministic
        fallback" — but that produced bad routing decisions for
        legitimate prompts whose embedding score was muddied by
        numerical content (e.g. M&A fairness-opinion prompts loaded
        with dollar figures). The new contract: every uncertain case
        escalates to LLM tiebreak. Only the empty-candidates case
        (embedding service down) returns the alphabetic fallback.
        """
        candidates = [
            CandidateAgent(
                agent_id="general-assistant",
                score=0.15,
                industry="business",
            ),
            CandidateAgent(
                agent_id="test-analyst",
                score=0.10,
                industry="finance",
            ),
        ]
        # When LLM tiebreak picks one of the candidates, that wins.
        with (
            patch(
                "cyrenza.agents.router.is_embeddings_ready",
                return_value=True,
            ),
            patch(
                "cyrenza.agents.router._embedding_matrix",
                new=object(),
            ),
            patch(
                "cyrenza.agents.router._route_by_embedding",
                return_value=(candidates, 5.0),
            ),
            patch(
                "cyrenza.agents.router._route_by_llm",
                new_callable=AsyncMock,
                return_value=candidates[0],  # LLM picks general-assistant
            ) as mock_llm,
        ):
            agent, decision = await route_to_agent(
                "qwerty asdf zxcv",
                agent_registry,
                tenant_ctx=make_permissive_tenant_context(),
            )

        # New contract: LLM tiebreak ALWAYS runs for low-confidence cases.
        mock_llm.assert_called_once()
        assert decision.source == "llm"
        assert decision.agent_id == "general-assistant"

    @pytest.mark.asyncio
    async def test_low_signal_llm_failure_falls_back(self, agent_registry):
        """When LLM tiebreak fires AND fails, semantic fallback fires.

        The fallback decision now picks the top-embedding-score candidate
        (semantic guess) instead of the alphabetic-first agent. This
        protects against the "actuarial-modeling always wins because it
        sorts first" failure mode.
        """
        candidates = [
            CandidateAgent(
                agent_id="general-assistant",
                score=0.15,
                industry="business",
            ),
            CandidateAgent(
                agent_id="test-analyst",
                score=0.10,
                industry="finance",
            ),
        ]
        with (
            patch(
                "cyrenza.agents.router.is_embeddings_ready",
                return_value=True,
            ),
            patch(
                "cyrenza.agents.router._embedding_matrix",
                new=object(),
            ),
            patch(
                "cyrenza.agents.router._route_by_embedding",
                return_value=(candidates, 5.0),
            ),
            patch(
                "cyrenza.agents.router._route_by_llm",
                new_callable=AsyncMock,
                return_value=None,  # LLM picks nothing
            ) as mock_llm,
        ):
            agent, decision = await route_to_agent(
                "qwerty asdf zxcv",
                agent_registry,
                tenant_ctx=make_permissive_tenant_context(),
            )

        # LLM was given the chance even at low signal
        mock_llm.assert_called_once()
        assert decision.source == "fallback"
        # Semantic fallback: picks the TOP embedding candidate, not alphabet
        assert decision.agent_id == "general-assistant"

    @pytest.mark.asyncio
    async def test_llm_returns_none_degrades_to_top_embedding(self, agent_registry):
        """LLM unavailable (None) but top embedding match is decent (>= medium)
        → graceful degradation to source=embedding (flagged ambiguous), NOT
        fallback.

        This is the graceful-degradation contract: when the gate wants an LLM
        tiebreak but the router LLM is down/timed-out/'none', a top1 at or above
        the medium threshold is still a far better answer than the deterministic
        fallback, so we accept it as source=embedding and set is_ambiguous so the
        caller can optionally offer disambiguation. Contrast
        test_low_signal_llm_failure_falls_back, where top1 is below the noise
        floor and fallback IS the correct outcome.
        """
        candidates = [
            CandidateAgent(
                agent_id="test-analyst",
                score=0.55,  # >= medium threshold (0.45) → degrade, don't fall back
                industry="finance",
            ),
            CandidateAgent(
                agent_id="cre-valuation",
                score=0.54,
                industry="commercial_real_estate",
            ),
        ]
        with (
            patch(
                "cyrenza.agents.router.is_embeddings_ready",
                return_value=True,
            ),
            patch(
                "cyrenza.agents.router._embedding_matrix",
                new=object(),
            ),
            patch(
                "cyrenza.agents.router._route_by_embedding",
                return_value=(candidates, 5.0),
            ),
            patch(
                "cyrenza.agents.router._route_by_llm",
                new_callable=AsyncMock,
                return_value=None,  # LLM said 'none' or timed out
            ),
        ):
            agent, decision = await route_to_agent(
                "ambiguous request",
                agent_registry,
                tenant_ctx=make_permissive_tenant_context(),
            )

        assert decision.source == "embedding"
        assert agent.agent_id == "test-analyst"  # the top embedding candidate
        assert decision.is_ambiguous is True

    @pytest.mark.asyncio
    async def test_no_embeddings_no_candidates_falls_back(self, agent_registry):
        """When embeddings are unavailable, fall back deterministically."""
        with (
            patch(
                "cyrenza.agents.router.is_embeddings_ready",
                return_value=False,
            ),
            patch(
                "cyrenza.agents.router._embedding_matrix",
                new=None,
            ),
        ):
            agent, decision = await route_to_agent(
                "any query",
                agent_registry,
                tenant_ctx=make_permissive_tenant_context(),
            )

        assert agent is not None
        assert decision.source == "fallback"
        # Fallback source must report low confidence tier
        assert decision.confidence_tier == "low"


class TestFallbackIsDeterministic:
    """D4 fix — fallback picks the alphabetically-first agent in the allowed set,
    NOT whatever the filesystem iterated first."""

    @pytest.mark.asyncio
    async def test_fallback_agent_is_deterministic(self, agent_registry):
        """Fallback picks the same agent twice for the same tenant."""
        with (
            patch(
                "cyrenza.agents.router.is_embeddings_ready",
                return_value=False,
            ),
            patch(
                "cyrenza.agents.router._embedding_matrix",
                new=None,
            ),
        ):
            a1, d1 = await route_to_agent(
                "",
                agent_registry,
                tenant_ctx=make_permissive_tenant_context(),
            )
            a2, d2 = await route_to_agent(
                "",
                agent_registry,
                tenant_ctx=make_permissive_tenant_context(),
            )

        assert a1.agent_id == a2.agent_id
        assert d1.source == d2.source == "fallback"

    @pytest.mark.asyncio
    async def test_keyword_fallback_beats_alphabetic_when_embeddings_down(
        self, agent_registry
    ):
        """Embeddings down + a real query: degrade to KEYWORD routing, not
        alphabetic luck.

        ``cre-valuation`` sorts first alphabetically, so the pre-fix path sent
        every message there while embeddings were dead (the founder's "routing
        always picks the same agent"). With finance keywords in the message,
        the degraded path must still land on ``test-analyst``.
        """
        with (
            patch(
                "cyrenza.agents.router.is_embeddings_ready",
                return_value=False,
            ),
            patch(
                "cyrenza.agents.router._embedding_matrix",
                new=None,
            ),
        ):
            agent, decision = await route_to_agent(
                "credit risk valuation portfolio assessment",
                agent_registry,
                tenant_ctx=make_permissive_tenant_context(),
            )

        assert agent.agent_id == "test-analyst"  # keyword winner, not alphabetic
        assert decision.source == "fallback"
        assert decision.confidence_tier == "low"
        assert "keyword fallback" in decision.reason
