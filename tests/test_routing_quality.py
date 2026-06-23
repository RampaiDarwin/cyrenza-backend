"""
Agent routing quality regression suite.

This is THE test that catches silent routing regressions. It runs the real
`route_to_agent` against the real 80-agent registry with real embeddings
and asserts every ground-truth query routes to an acceptable agent.

=============================================================================
Auto-skip behavior
=============================================================================

These tests REQUIRE an OpenAI API key to compute agent embeddings. In CI
environments without one, the whole file skips cleanly via the
`real_agent_registry_with_embeddings` fixture (see conftest.py). Run
locally with `OPENAI_API_KEY` set to exercise.

=============================================================================
What gets tested
=============================================================================

1. Every query in ALL_GROUND_TRUTH routes to an agent in its
   `acceptable_agents` set.
2. The chosen agent belongs to `expected_industry`.
3. The decision source is NOT "fallback" (every ground-truth query has a
   real correct answer; fallback means routing failed).
4. All 8 industries are covered (defensive check against accidental
   deletion).

=============================================================================
How to interpret failures
=============================================================================

A single failure means ONE query drifted. Read the failure output —
pytest shows which query, what routing chose, and what was expected.

- If routing chose the wrong industry entirely: a routing_profile or
  tags edit broke discrimination. Fix the YAML or widen the ground
  truth (with sign-off).

- If routing stayed in the right industry but picked a different agent
  within that industry: likely a minor drift; widen `acceptable_agents`
  if the new choice is defensible.

- If routing chose source="fallback": something is catastrophically
  wrong — embeddings down, tenant filter misconfigured, or the query
  genuinely doesn't match any agent profile. Debug upstream.
"""
from __future__ import annotations

from collections import Counter

import pytest

from tests.routing_ground_truth import (
    ALL_GROUND_TRUTH,
    GroundTruthPair,
)

# =============================================================================
# Coverage sanity checks
# =============================================================================


class TestGroundTruthCoverage:
    """Defensive checks against accidental ground-truth deletion."""

    def test_minimum_pair_count(self):
        """Suite must carry a meaningful number of ground-truth pairs.

        Re-scoped after the CRE refocus: the pre-pivot floor of 100 assumed
        8 verticals. CRE alone carries the suite now, so the floor is 30.
        """
        assert len(ALL_GROUND_TRUTH) >= 30, (
            f"Ground truth has only {len(ALL_GROUND_TRUTH)} pairs — "
            "must be >= 30"
        )

    def test_cre_is_well_covered(self):
        """Commercial real estate (the live vertical) must be well covered.

        Re-scoped after the CRE refocus: the other 7 verticals are shelved,
        so the old all-8-industries assertion is structurally impossible. We
        assert CRE depth instead; a small finance holdover (the cross-vertical
        credit-memo pair) is allowed but not required.
        """
        per_industry = Counter(p.expected_industry for p in ALL_GROUND_TRUTH)
        cre = per_industry.get("commercial_real_estate", 0)
        assert cre >= 15, (
            f"commercial_real_estate has only {cre} ground-truth pairs — "
            "must be >= 15 (CRE is the live vertical)"
        )

    def test_every_pair_has_acceptable_agents(self):
        """No pair can have an empty acceptable_agents set."""
        empty = [p for p in ALL_GROUND_TRUTH if not p.acceptable_agents]
        assert not empty, (
            f"{len(empty)} pairs have empty acceptable_agents: "
            f"{[p.label for p in empty]}"
        )

    def test_every_pair_has_query(self):
        """No pair can have an empty query."""
        empty = [p for p in ALL_GROUND_TRUTH if not p.query.strip()]
        assert not empty


# =============================================================================
# End-to-end routing quality — requires real registry + real embeddings
# =============================================================================


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "pair",
    ALL_GROUND_TRUTH,
    ids=lambda p: p.label if hasattr(p, "label") else str(p),
)
async def test_ground_truth_routing(
    pair: GroundTruthPair,
    real_agent_registry_with_embeddings,
    permissive_tenant_context,
):
    """
    Run one ground-truth query through the full router and assert the
    chosen agent is in the acceptable set AND the industry matches.

    Auto-skipped when the fixture cannot provide real embeddings.
    """
    from cyrenza.agents.router import route_to_agent

    agent, decision = await route_to_agent(
        pair.query,
        real_agent_registry_with_embeddings,
        tenant_ctx=permissive_tenant_context,
    )

    # Industry match is the stricter bar — always required.
    assert agent.industry == pair.expected_industry, (
        f"'{pair.label}' routed to {agent.agent_id} in industry "
        f"{agent.industry!r} but expected {pair.expected_industry!r}. "
        f"source={decision.source} confidence={decision.confidence:.3f} "
        f"candidates={decision.candidates[:3]}"
    )

    # Agent_id must be in the acceptable set.
    assert agent.agent_id in pair.acceptable_agents, (
        f"'{pair.label}' routed to {agent.agent_id!r} but "
        f"acceptable agents are {sorted(pair.acceptable_agents)}. "
        f"source={decision.source} confidence={decision.confidence:.3f}"
    )

    # Fallback means routing didn't work for a query we KNOW has a
    # correct answer.
    assert decision.source != "fallback", (
        f"'{pair.label}' resolved via fallback — routing is degraded. "
        f"agent={agent.agent_id} confidence={decision.confidence:.3f} "
        f"reason={decision.reason}"
    )


# =============================================================================
# Aggregate quality metrics
# =============================================================================


@pytest.mark.asyncio
class TestQualityMetrics:
    """End-to-end metrics computed across the full ground-truth suite.

    These are informational — not per-pair assertions. They surface
    trends that might not trip individual tests but indicate drift.
    """

    async def test_industry_accuracy_summary(
        self,
        real_agent_registry_with_embeddings,
        permissive_tenant_context,
    ):
        """
        Assert per-industry accuracy is >= 80% (every industry).

        This catches cases where one industry systematically mis-routes
        (e.g., marketing queries going to consulting) without tripping
        individual pair assertions.
        """
        from cyrenza.agents.router import route_to_agent

        results_by_industry: dict[str, dict] = {}

        for pair in ALL_GROUND_TRUTH:
            ind = pair.expected_industry
            if ind not in results_by_industry:
                results_by_industry[ind] = {"total": 0, "correct": 0}
            results_by_industry[ind]["total"] += 1

            agent, decision = await route_to_agent(
                pair.query,
                real_agent_registry_with_embeddings,
                tenant_ctx=permissive_tenant_context,
            )
            if (
                agent.industry == pair.expected_industry
                and agent.agent_id in pair.acceptable_agents
            ):
                results_by_industry[ind]["correct"] += 1

        failures = []
        for ind, stats in results_by_industry.items():
            accuracy = stats["correct"] / stats["total"]
            if accuracy < 0.80:
                failures.append(
                    f"  {ind}: {stats['correct']}/{stats['total']} "
                    f"({accuracy:.0%})"
                )

        assert not failures, (
            "Per-industry accuracy below 80%:\n" + "\n".join(failures)
        )
