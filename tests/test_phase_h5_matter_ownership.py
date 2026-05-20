"""Phase H.5 — matter-ownership enforcement.

Locks the contract that:

  * The chat-routing override pins to ``MatterRow.assigned_agent_id``
    when the request carries matter context (``entity_type`` + ``entity_id``)
    and the matter has an assigned agent. Bypassable via
    ``override_routing=True``.
  * The sub-task runner builds its system prompt from the assigned
    agent's spec when one is present; falls back to the generic
    maintainer prompt when no assignment exists or registry can't load.
  * The initiative decider does the same — agent's voice and domain
    bar inform the surface/silent decision.
  * ``PATCH /v1/matters/{id}`` reassigns the primary agent with audit
    logging and tenant + registry validation.
  * The cross-archetype delegation drift signal returns a reassignment
    suggestion only when consultations to a single secondary specialist
    dominate the window above the threshold.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from sqlalchemy import select

from cyrenza.matters import (
    resolve_matter,
    suggest_matter_reassignment,
)
from cyrenza.models import (
    AgentConsultationRow,
    MatterConversationLinkRow,
    MatterRow,
)
from cyrenza.workers.initiative_decider import _build_decider_system_prompt
from cyrenza.workers.sub_task_runner import _build_subtask_system_prompt


# =============================================================================
# Sub-task runner — agent-aware system prompt
# =============================================================================


@pytest.mark.asyncio
async def test_subtask_prompt_uses_assigned_agent_spec_when_present(
    db_session, agent_registry,
) -> None:
    """When the matter has an assigned_agent_id and the agent is loaded,
    the sub-task system prompt prepends the agent's own system_prompt
    so the cycle runs with the specialist's voice."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        assigned_agent_id="test-analyst",
    )

    # Patch get_registry so the helper picks up our test registry.
    with patch(
        "cyrenza.agents.registry.get_registry", return_value=agent_registry,
    ):
        prompt = _build_subtask_system_prompt(matter)

    # Agent's own system_prompt (from the test YAML's system_prompt field)
    # should be at the top.
    test_agent = agent_registry.get("test-analyst")
    assert test_agent is not None
    agent_prompt_snippet = (
        test_agent.spec.get("system_prompt") or ""
    ).strip()[:60]
    assert agent_prompt_snippet
    assert agent_prompt_snippet in prompt
    # Maintenance contract block must follow.
    assert "ASYNC MAINTENANCE TASK" in prompt
    assert "minimal change" in prompt
    # Generic-maintainer opener must NOT be the first sentence — agent's
    # own voice owns the opening.
    assert not prompt.startswith("You are an async maintainer")


@pytest.mark.asyncio
async def test_subtask_prompt_falls_back_when_no_assigned_agent(
    db_session,
) -> None:
    """A matter with no assigned_agent_id (legacy / pre-Phase-H.5)
    falls back to the generic maintainer prompt — no crash, just
    less domain context."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    # Force assigned_agent_id None even if resolver populated it.
    matter.assigned_agent_id = None

    prompt = _build_subtask_system_prompt(matter)
    assert prompt.startswith("You are an async maintainer")
    assert "ASYNC MAINTENANCE TASK" in prompt


@pytest.mark.asyncio
async def test_subtask_prompt_falls_back_when_agent_not_in_registry(
    db_session, agent_registry,
) -> None:
    """An assignment pointing at an agent the registry can't load
    (disabled tenant-wide between assignment and the cycle, or YAML
    deleted) falls back without raising."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        assigned_agent_id="ghost-agent-does-not-exist",
    )

    with patch(
        "cyrenza.agents.registry.get_registry", return_value=agent_registry,
    ):
        prompt = _build_subtask_system_prompt(matter)
    assert prompt.startswith("You are an async maintainer")


# =============================================================================
# Initiative decider — agent-aware system prompt
# =============================================================================


@pytest.mark.asyncio
async def test_decider_prompt_uses_assigned_agent_spec(
    db_session, agent_registry,
) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        assigned_agent_id="test-analyst",
    )

    with patch(
        "cyrenza.agents.registry.get_registry", return_value=agent_registry,
    ):
        prompt = _build_decider_system_prompt(matter)

    test_agent = agent_registry.get("test-analyst")
    assert test_agent is not None
    snippet = (test_agent.spec.get("system_prompt") or "").strip()[:60]
    assert snippet
    assert snippet in prompt
    assert "INITIATIVE DECISION TASK" in prompt
    # The "apply your own domain bar" instruction is what makes the
    # decision agent-aware. Lock that line so it can't be silently
    # removed — it's the whole point of folding the decider into the agent.
    assert "domain bar" in prompt


@pytest.mark.asyncio
async def test_decider_prompt_falls_back_for_unassigned_matter(
    db_session,
) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    matter.assigned_agent_id = None

    prompt = _build_decider_system_prompt(matter)
    assert prompt.startswith("You decide what an agent should do")


# =============================================================================
# Cross-archetype delegation drift signal
# =============================================================================


@pytest.mark.asyncio
async def test_reassignment_suggestion_returns_none_below_min_volume(
    db_session,
) -> None:
    """Quiet matter — fewer than min_consultations delegations means
    sample is too small for a confident reassignment signal."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        assigned_agent_id="legal_litigation",
    )
    # Link a conversation, add 2 consultations (below min=5).
    db_session.add(MatterConversationLinkRow(
        matter_id=matter.id, conversation_id="c1",
        tenant_id="t1",
    ))
    for i in range(2):
        db_session.add(AgentConsultationRow(
            id=f"c-{i}", tenant_id="t1", conversation_id="c1",
            user_id="u1",
            from_agent="legal_litigation", to_agent="legal_corporate",
            sub_question="?", answer_text="x",
        ))
    await db_session.commit()

    suggestion = await suggest_matter_reassignment(
        matter=matter, db=db_session,
    )
    assert suggestion is None


@pytest.mark.asyncio
async def test_reassignment_suggestion_fires_above_dominance_threshold(
    db_session,
) -> None:
    """7 of 10 consultations to legal_corporate (70% > 60% threshold)
    and >= 5 total → signal fires with that target."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        assigned_agent_id="legal_litigation",
    )
    db_session.add(MatterConversationLinkRow(
        matter_id=matter.id, conversation_id="c1",
        tenant_id="t1",
    ))
    # 7 to corporate, 2 to ip, 1 to regulatory — corporate dominates.
    targets = ["legal_corporate"] * 7 + ["legal_ip"] * 2 + ["legal_regulatory"] * 1
    for i, target in enumerate(targets):
        db_session.add(AgentConsultationRow(
            id=f"c-{i}", tenant_id="t1", conversation_id="c1",
            user_id="u1",
            from_agent="legal_litigation", to_agent=target,
            sub_question="?", answer_text="x",
        ))
    await db_session.commit()

    suggestion = await suggest_matter_reassignment(
        matter=matter, db=db_session,
    )
    assert suggestion is not None
    assert suggestion.suggested_agent_id == "legal_corporate"
    assert suggestion.consultations_to_suggested == 7
    assert suggestion.consultations_total == 10
    assert suggestion.ratio == 0.7


@pytest.mark.asyncio
async def test_reassignment_suggestion_silent_when_no_specialist_dominates(
    db_session,
) -> None:
    """Genuinely cross-domain work — no single secondary specialist
    crosses the threshold → no suggestion, matter stays where it is."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        assigned_agent_id="legal_litigation",
    )
    db_session.add(MatterConversationLinkRow(
        matter_id=matter.id, conversation_id="c1",
        tenant_id="t1",
    ))
    # Even split — no dominance.
    for i, target in enumerate(["legal_corporate"] * 4 + ["legal_ip"] * 4 + ["legal_regulatory"] * 4):
        db_session.add(AgentConsultationRow(
            id=f"c-{i}", tenant_id="t1", conversation_id="c1",
            user_id="u1",
            from_agent="legal_litigation", to_agent=target,
            sub_question="?", answer_text="x",
        ))
    await db_session.commit()

    suggestion = await suggest_matter_reassignment(
        matter=matter, db=db_session,
    )
    assert suggestion is None


@pytest.mark.asyncio
async def test_reassignment_suggestion_window_excludes_old_consultations(
    db_session,
) -> None:
    """A matter that USED to delegate to corporate but doesn't anymore
    should not get a suggestion — only the rolling window counts."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        assigned_agent_id="legal_litigation",
    )
    db_session.add(MatterConversationLinkRow(
        matter_id=matter.id, conversation_id="c1",
        tenant_id="t1",
    ))
    # Old (30 days ago) consultations to corporate — should not count.
    old = datetime.now(timezone.utc) - timedelta(days=30)
    for i in range(20):
        row = AgentConsultationRow(
            id=f"old-{i}", tenant_id="t1", conversation_id="c1",
            user_id="u1",
            from_agent="legal_litigation", to_agent="legal_corporate",
            sub_question="?", answer_text="x",
        )
        db_session.add(row)
        await db_session.flush()
        row.created_at = old
    await db_session.commit()

    suggestion = await suggest_matter_reassignment(
        matter=matter, db=db_session, window_days=7,
    )
    assert suggestion is None


@pytest.mark.asyncio
async def test_reassignment_suggestion_skips_self_consultations(
    db_session,
) -> None:
    """An agent consulting itself (e.g. delegate to refine an answer)
    should not become a reassignment suggestion to itself."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        assigned_agent_id="legal_litigation",
    )
    db_session.add(MatterConversationLinkRow(
        matter_id=matter.id, conversation_id="c1",
        tenant_id="t1",
    ))
    for i in range(8):
        db_session.add(AgentConsultationRow(
            id=f"c-{i}", tenant_id="t1", conversation_id="c1",
            user_id="u1",
            from_agent="legal_litigation", to_agent="legal_litigation",
            sub_question="?", answer_text="x",
        ))
    await db_session.commit()

    suggestion = await suggest_matter_reassignment(
        matter=matter, db=db_session,
    )
    assert suggestion is None


# =============================================================================
# PATCH /v1/matters/{id} reassignment endpoint
# =============================================================================


@pytest.mark.asyncio
async def test_patch_matter_reassigns_to_allowed_agent(test_client) -> None:
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        matter = await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="aurora", db=session,
            assigned_agent_id="other-agent",
        )
        await session.commit()
        matter_id = matter.id

    response = await test_client.patch(
        f"/v1/matters/{matter_id}",
        headers=auth_headers(),
        json={
            "assigned_agent_id": "test-analyst",
            "reason": "matter shifted to financial analysis",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["matter_id"] == matter_id
    assert body["prior_agent"] == "other-agent"
    assert body["assigned_agent_id"] == "test-analyst"
    assert body["reason"] == "matter shifted to financial analysis"

    # Confirm the row was actually mutated.
    async with factory() as session:
        row = (await session.execute(
            select(MatterRow).where(MatterRow.id == matter_id)
        )).scalar_one()
        assert row.assigned_agent_id == "test-analyst"


@pytest.mark.asyncio
async def test_patch_matter_rejects_unknown_agent(test_client) -> None:
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        matter = await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="aurora", db=session,
            assigned_agent_id="test-analyst",
        )
        await session.commit()
        matter_id = matter.id

    response = await test_client.patch(
        f"/v1/matters/{matter_id}",
        headers=auth_headers(),
        json={"assigned_agent_id": "ghost-agent-does-not-exist"},
    )
    assert response.status_code == 400
    assert "not found in registry" in response.json()["detail"]


@pytest.mark.asyncio
async def test_patch_matter_404_when_other_tenant(test_client) -> None:
    """Tenant isolation — admin on tenant A can't reassign tenant B's matter."""
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        matter = await resolve_matter(
            tenant_id="other-tenant-999", entity_type="matter",
            entity_id="aurora", db=session,
            assigned_agent_id="test-analyst",
        )
        await session.commit()
        matter_id = matter.id

    response = await test_client.patch(
        f"/v1/matters/{matter_id}",
        headers=auth_headers(),  # tenant: test-tenant-456
        json={"assigned_agent_id": "test-analyst"},
    )
    assert response.status_code == 404


# =============================================================================
# Chat routing override — matter-pinned agent wins
# =============================================================================


def _make_chat_request(
    *,
    message: str = "where are we on this",
    entity_type: str | None = None,
    entity_id: str | None = None,
    agent_id: str | None = None,
    conversation_id: str | None = None,
    override_routing: bool = False,
):
    """Build a real ChatRequest the resolver can read end-to-end."""
    from cyrenza.models import ChatRequest
    payload: dict[str, Any] = {
        "message": message,
        "workspace_id": "ws-1",
        "override_routing": override_routing,
    }
    if conversation_id is not None:
        payload["conversation_id"] = conversation_id
    if agent_id is not None:
        payload["agent_id"] = agent_id
    if entity_type is not None:
        payload["entity_type"] = entity_type
    if entity_id is not None:
        payload["entity_id"] = entity_id
    return ChatRequest(**payload)


def _make_auth(tenant_id: str = "t1", user_id: str = "u1"):
    from cyrenza.auth.middleware import AuthContext
    return AuthContext(
        user_id=user_id,
        tenant_id=tenant_id,
        email="t@cyrenza.com",
        role="admin",
    )


@pytest.mark.asyncio
async def test_resolve_agent_pins_to_matter_assigned_agent(
    db_session, agent_registry,
) -> None:
    """A chat scoped to a matter with assigned_agent_id routes to that
    agent — regardless of message text — so every turn on the matter
    has the same identity."""
    from cyrenza.pipeline.stream import _resolve_agent

    # Seed tenant so _build_tenant_context can resolve enabled industries.
    from cyrenza.models import TenantRow
    db_session.add(TenantRow(
        id="t1", name="Test", slug="test",
        plan="enterprise",
        enabled_industries=["finance"],
    ))
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        assigned_agent_id="test-analyst",
    )
    await db_session.commit()

    request = _make_chat_request(
        message="completely unrelated question about real estate",
        entity_type="matter", entity_id="aurora",
    )
    auth = _make_auth(tenant_id="t1")

    agent, decision = await _resolve_agent(
        request, auth, agent_registry, db=db_session,
    )
    # The matter's assigned agent wins — even though the message text
    # would have routed elsewhere.
    assert agent.agent_id == "test-analyst"
    assert decision.source == "matter_pinned"
    assert decision.confidence == 1.0
    assert "test-analyst" in decision.reason


@pytest.mark.asyncio
async def test_resolve_agent_explicit_agent_id_overrides_matter_pin(
    db_session, agent_registry,
) -> None:
    """Explicit ``request.agent_id`` always wins — that's the per-turn
    escape hatch for "actually, give me the corporate view on this clause"."""
    from cyrenza.pipeline.stream import _resolve_agent

    from cyrenza.models import TenantRow
    db_session.add(TenantRow(
        id="t1", name="Test", slug="test",
        plan="enterprise",
        enabled_industries=["finance"],
    ))
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        assigned_agent_id="test-analyst",
    )
    await db_session.commit()

    # Explicit agent_id different from the matter's assigned agent.
    # We use the same registry which has only test-analyst — so we
    # validate the path by passing test-analyst explicitly and
    # asserting source='explicit', not 'matter_pinned'.
    request = _make_chat_request(
        message="x",
        entity_type="matter", entity_id="aurora",
        agent_id="test-analyst",
    )
    auth = _make_auth(tenant_id="t1")

    agent, decision = await _resolve_agent(
        request, auth, agent_registry, db=db_session,
    )
    assert decision.source == "explicit"


@pytest.mark.asyncio
async def test_resolve_agent_override_routing_skips_matter_pin(
    db_session, agent_registry,
) -> None:
    """``override_routing=True`` skips the matter pin and falls through
    to the standard router. This is how a user pulls in a different
    specialist for one turn without reassigning the matter."""
    from cyrenza.pipeline.stream import _resolve_agent
    from cyrenza.models import TenantRow

    db_session.add(TenantRow(
        id="t1", name="Test", slug="test",
        plan="enterprise",
        enabled_industries=["finance"],
    ))
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        assigned_agent_id="test-analyst",
    )
    await db_session.commit()

    request = _make_chat_request(
        message="x",
        entity_type="matter", entity_id="aurora",
        override_routing=True,
    )
    auth = _make_auth(tenant_id="t1")

    agent, decision = await _resolve_agent(
        request, auth, agent_registry, db=db_session,
    )
    # Should NOT be matter_pinned — falls through to the auto-router.
    assert decision.source != "matter_pinned"


@pytest.mark.asyncio
async def test_resolve_agent_falls_through_when_assigned_agent_disabled(
    db_session, agent_registry,
) -> None:
    """A matter assigned to an agent that's been disabled tenant-wide
    falls back to the standard router rather than 500-ing or returning
    a disabled agent. Defense-in-depth."""
    from cyrenza.pipeline.stream import _resolve_agent
    from cyrenza.models import TenantRow

    db_session.add(TenantRow(
        id="t1", name="Test", slug="test",
        plan="enterprise",
        enabled_industries=["finance"],
        # disabled_agents lives in tenant.settings, not as a column.
        settings={"disabled_agents": ["test-analyst"]},
    ))
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        assigned_agent_id="test-analyst",
    )
    await db_session.commit()

    request = _make_chat_request(
        message="x",
        entity_type="matter", entity_id="aurora",
    )
    auth = _make_auth(tenant_id="t1")

    # The fall-through path may either succeed (router picks another
    # agent in finance) or raise if no agents are enabled. Either way,
    # the disabled assigned agent is NEVER the picked agent.
    try:
        agent, decision = await _resolve_agent(
            request, auth, agent_registry, db=db_session,
        )
        assert decision.source != "matter_pinned"
        assert agent.agent_id != "test-analyst"
    except ValueError:
        # Acceptable: no other agents available; the disabled-pin
        # fall-through correctly avoided returning the disabled agent.
        pass


@pytest.mark.asyncio
async def test_get_matter_includes_reassignment_suggestion(test_client) -> None:
    """Matter detail surfaces the drift suggestion when the threshold
    is crossed — FE can render a soft prompt to the operator."""
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        matter = await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="aurora", db=session,
            assigned_agent_id="legal_litigation",
        )
        session.add(MatterConversationLinkRow(
            matter_id=matter.id, conversation_id="c1",
            tenant_id="test-tenant-456",
        ))
        for i in range(8):
            session.add(AgentConsultationRow(
                id=f"c-{i}", tenant_id="test-tenant-456",
                conversation_id="c1", user_id="u1",
                from_agent="legal_litigation",
                to_agent="legal_corporate",
                sub_question="?", answer_text="x",
            ))
        await session.commit()
        matter_id = matter.id

    response = await test_client.get(
        f"/v1/matters/{matter_id}", headers=auth_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    suggestion = body["reassignment_suggestion"]
    assert suggestion is not None
    assert suggestion["suggested_agent_id"] == "legal_corporate"
    assert suggestion["consultations_to_suggested"] == 8
    assert suggestion["ratio"] == 1.0
