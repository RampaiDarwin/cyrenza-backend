"""Tool-layer tests for the rewritten delegate_to_agent (network-effects PR-2).

Covers the new consultation protocol:
  * Input schema validation (sub_question required).
  * Structured tail-JSON parsing — well-formed, malformed fallback,
    partial (missing `answer`).
  * build_consultation_context — empty on first call, populated on
    second, cross-tenant isolation.
  * Deadline wrap returns status='timeout' with caveats.
  * Depth ceiling regression.
  * consultation_id stability (same inputs + same timestamp → same id).

Vector embed + LLM provider are mocked throughout — this file is about
the tool's control flow, not the receiver's quality.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza import models as _models  # noqa: F401
from cyrenza.tools.base import ToolContext


# ---------------------------------------------------------------------------
# Parser unit tests — no LLM, no DB, pure function
# ---------------------------------------------------------------------------

class TestStructuredReturnParser:
    def test_well_formed_tail_json(self):
        from cyrenza.tools.delegate_agent import _parse_structured_return

        text = (
            "The DSCR floor is 1.25x, below which the cash sweep kicks in.\n\n"
            '{"answer": "DSCR<1.25 triggers sweep", "confidence": 0.82, '
            '"sources": ["WEB:abc"], "caveats": ["lender-specific"]}'
        )
        result = _parse_structured_return(text)
        assert result.answer == "DSCR<1.25 triggers sweep"
        assert result.confidence == pytest.approx(0.82)
        assert result.sources == ["WEB:abc"]
        assert result.caveats == ["lender-specific"]

    def test_malformed_json_falls_back(self):
        from cyrenza.tools.delegate_agent import _parse_structured_return

        text = "Detailed analysis here. {this is not json at all"
        result = _parse_structured_return(text)
        assert result.answer == text
        assert result.confidence == 0.5
        assert "structured_return_unavailable" in result.caveats

    def test_missing_answer_field_uses_non_json_prefix(self):
        from cyrenza.tools.delegate_agent import _parse_structured_return

        text = (
            "The LTV covenants cap at 65% senior-secured, 75% mezzanine.\n"
            '{"confidence": 0.7, "sources": [], "caveats": []}'
        )
        result = _parse_structured_return(text)
        # answer key absent in JSON → parser should return the non-JSON prefix.
        assert "LTV covenants" in result.answer
        assert "confidence" not in result.answer
        assert result.confidence == pytest.approx(0.7)

    def test_confidence_clamped_to_unit_interval(self):
        from cyrenza.tools.delegate_agent import _parse_structured_return

        text = '{"answer": "x", "confidence": 1.7, "sources": [], "caveats": []}'
        assert _parse_structured_return(text).confidence == 1.0
        text = '{"answer": "x", "confidence": -0.3, "sources": [], "caveats": []}'
        assert _parse_structured_return(text).confidence == 0.0

    def test_markdown_fenced_json_still_parsed(self):
        from cyrenza.tools.delegate_agent import _parse_structured_return

        text = (
            "Main body of analysis.\n\n"
            '```json\n'
            '{"answer": "DSCR 1.25", "confidence": 0.6, "sources": [], "caveats": []}\n'
            '```'
        )
        result = _parse_structured_return(text)
        assert result.answer == "DSCR 1.25"
        assert result.confidence == pytest.approx(0.6)


# ---------------------------------------------------------------------------
# consultation_id determinism
# ---------------------------------------------------------------------------

class TestConsultationId:
    def test_deterministic_for_same_inputs(self):
        from cyrenza.tools.delegate_agent import _compute_consultation_id

        when = datetime(2026, 4, 19, 10, 0, 0, tzinfo=timezone.utc)
        a = _compute_consultation_id(
            tenant_id="t1", from_agent="a", to_agent="b",
            sub_question="q", created_at=when,
        )
        b = _compute_consultation_id(
            tenant_id="t1", from_agent="a", to_agent="b",
            sub_question="q", created_at=when,
        )
        assert a == b
        assert len(a) == 12
        assert all(c in "0123456789abcdef" for c in a)

    def test_different_inputs_different_ids(self):
        from cyrenza.tools.delegate_agent import _compute_consultation_id

        when = datetime(2026, 4, 19, 10, 0, 0, tzinfo=timezone.utc)
        a = _compute_consultation_id(
            tenant_id="t1", from_agent="a", to_agent="b",
            sub_question="q1", created_at=when,
        )
        b = _compute_consultation_id(
            tenant_id="t1", from_agent="a", to_agent="b",
            sub_question="q2", created_at=when,
        )
        assert a != b


# ---------------------------------------------------------------------------
# Input validation — schema rejects missing required params
# ---------------------------------------------------------------------------

class TestInputValidation:
    @pytest.mark.asyncio
    async def test_missing_sub_question(self):
        from cyrenza.tools.delegate_agent import DelegateAgentTool

        tool = DelegateAgentTool()
        ctx = ToolContext(
            tenant_id="t1", workspace_id="w1", user_id="u1",
            conversation_id="c1", db=AsyncMock(), redis=AsyncMock(),
        )
        result = await tool.execute({"agent_id": "some-agent"}, ctx)
        assert result.is_error
        assert "sub_question" in (result.error_message or "").lower()

    @pytest.mark.asyncio
    async def test_missing_agent_id(self):
        from cyrenza.tools.delegate_agent import DelegateAgentTool

        tool = DelegateAgentTool()
        ctx = ToolContext(
            tenant_id="t1", workspace_id="w1", user_id="u1",
            conversation_id="c1", db=AsyncMock(), redis=AsyncMock(),
        )
        result = await tool.execute({"sub_question": "what"}, ctx)
        assert result.is_error
        assert "agent_id" in (result.error_message or "").lower()


# ---------------------------------------------------------------------------
# build_consultation_context — cold first call, second call populated
# ---------------------------------------------------------------------------

class TestBuildConsultationContext:
    @pytest.mark.asyncio
    async def test_empty_on_first_call(self, db_session):
        from cyrenza.tools.delegate_agent import build_consultation_context

        # Stub vector embed so the semantic recall path fails gracefully.
        with patch(
            "cyrenza.rag.embeddings.async_embed_text",
            new=AsyncMock(side_effect=RuntimeError("no embed in test")),
        ):
            block = await build_consultation_context(
                from_agent="a", to_agent="b",
                tenant_id="t1", sub_question="anything",
                db=db_session,
            )
        assert block == ""

    @pytest.mark.asyncio
    async def test_populated_on_second_call(self, db_session):
        """Seed one consultation for the pair; assert build returns a
        block containing the prior sub_question + answer summary."""
        from cyrenza.models import AgentConsultationRow
        from cyrenza.tools.delegate_agent import build_consultation_context

        db_session.add(AgentConsultationRow(
            id=str(uuid.uuid4()),
            tenant_id="t1", user_id="u1",
            from_agent="cre-investment-memo", to_agent="credit-risk",
            sub_question="What DSCR triggers cash sweep?",
            answer_text="DSCR below 1.25 triggers cash sweep on senior tranche.",
            confidence=0.8, caveats_json=["tier-2 covenant only"],
        ))
        await db_session.commit()

        with patch(
            "cyrenza.rag.embeddings.async_embed_text",
            new=AsyncMock(side_effect=RuntimeError("no embed")),
        ):
            block = await build_consultation_context(
                from_agent="cre-investment-memo",
                to_agent="credit-risk",
                tenant_id="t1",
                sub_question="new question",
                db=db_session,
            )

        assert "DSCR triggers cash sweep" in block
        assert "DSCR below 1.25" in block
        assert "conf 0.80" in block
        assert "tier-2 covenant only" in block

    @pytest.mark.asyncio
    async def test_cross_tenant_isolation(self, db_session):
        """Tenant A has pair history; tenant B gets nothing."""
        from cyrenza.models import AgentConsultationRow
        from cyrenza.tools.delegate_agent import build_consultation_context

        db_session.add(AgentConsultationRow(
            id=str(uuid.uuid4()),
            tenant_id="tenant-a", user_id="u1",
            from_agent="a", to_agent="b",
            sub_question="leaky question",
            answer_text="secret answer",
            confidence=0.5,
        ))
        await db_session.commit()

        with patch(
            "cyrenza.rag.embeddings.async_embed_text",
            new=AsyncMock(side_effect=RuntimeError("no embed")),
        ):
            block_b = await build_consultation_context(
                from_agent="a", to_agent="b",
                tenant_id="tenant-b", sub_question="any",
                db=db_session,
            )
        assert block_b == ""
        assert "secret answer" not in block_b


# ---------------------------------------------------------------------------
# End-to-end — structured return, fallback, deadline, depth cap
# ---------------------------------------------------------------------------

def _mock_provider(stream_events):
    """Helper: construct a mock provider whose stream() yields given events.

    ``stream`` accepts BOTH positional and keyword args: the real
    failover path (``providers._validated_stream``) calls
    ``provider.stream(model, system_prompt, messages, ...)`` positionally,
    so a kwargs-only signature would raise and trip the fallback chain."""
    async def _gen(*_args, **_kwargs):
        for ev in stream_events:
            yield ev

    provider = MagicMock()
    provider.stream = MagicMock(side_effect=lambda *a, **kw: _gen())
    return provider


def _make_registry(agent_id: str):
    """Minimal agent_registry that returns a target agent spec."""
    target = MagicMock()
    target.name = f"{agent_id} agent"
    target.spec = {
        "agent_id": agent_id,
        "tools": [],
        "model": {"temperature": 0.2},
    }
    target.agent_id = agent_id

    registry = MagicMock()
    registry.get.return_value = target
    registry.list_all.return_value = [target]
    return registry


@pytest.mark.asyncio
class TestExecuteHappyPath:
    async def test_structured_return_parsed_into_envelope(self, db_session):
        from cyrenza.llm.providers import BlockDelta, BlockStop, MessageEnd
        from cyrenza.tools.delegate_agent import DelegateAgentTool

        tool = DelegateAgentTool()
        ctx = ToolContext(
            tenant_id="t1", workspace_id="w1", user_id="u1",
            conversation_id="c1", db=db_session, redis=AsyncMock(),
            agent_registry=_make_registry("credit-risk"),
        )

        # Receiver emits analysis + structured JSON tail.
        events = [
            BlockDelta(delta_type="text_delta", text="The DSCR floor is 1.25x. "),
            BlockDelta(
                delta_type="text_delta",
                text=(
                    "Below that, the senior lender's sweep kicks in.\n\n"
                    '{"answer": "DSCR below 1.25 triggers sweep", '
                    '"confidence": 0.85, "sources": ["WEB:abc123"], '
                    '"caveats": ["lender-specific schedule"]}'
                ),
            ),
            BlockStop(),
            MessageEnd(stop_reason="end_turn", input_tokens=150, output_tokens=60),
        ]

        with (
            patch("cyrenza.llm.registry.resolve_model",
                  return_value=MagicMock(provider="anthropic")),
            patch("cyrenza.llm.providers.get_provider",
                  return_value=_mock_provider(events)),
            patch("cyrenza.pipeline.prompt.build_system_prompt",
                  return_value="specialist system prompt"),
            # Keep memory write quiet.
            patch("cyrenza.rag.embeddings.async_embed_text",
                  new=AsyncMock(return_value=[0.0] * 8)),
            patch(
                "cyrenza.rag.vector_store.get_vector_store",
                new=AsyncMock(return_value=AsyncMock(store_memory_vector=AsyncMock())),
            ),
        ):
            result = await tool.execute(
                {
                    "agent_id": "credit-risk",
                    "sub_question": "What DSCR triggers cash sweep?",
                    "context_summary": "Sea Point 3BR deal, 65% LTV proposed.",
                    "expected_answer_shape": "verdict",
                },
                ctx,
            )

        assert not result.is_error
        assert result.data["answer"] == "DSCR below 1.25 triggers sweep"
        assert result.data["confidence"] == pytest.approx(0.85)
        assert result.data["sources"] == ["WEB:abc123"]
        assert result.data["caveats"] == ["lender-specific schedule"]
        assert result.data["marker"].startswith("[CONSULT:")
        assert "credit-risk" in result.data["marker"]
        assert result.data["status"] == "completed"

        # Row was persisted.
        from sqlalchemy import select

        from cyrenza.models import AgentConsultationRow

        rows = (await db_session.execute(
            select(AgentConsultationRow).where(
                AgentConsultationRow.tenant_id == "t1",
            )
        )).scalars().all()
        assert len(rows) == 1
        assert rows[0].to_agent == "credit-risk"
        assert rows[0].confidence == pytest.approx(0.85)
        assert rows[0].status == "completed"
        assert rows[0].sources_json == ["WEB:abc123"]

        # And threaded into tool_results_this_turn for artifact join —
        # rich payload under "agent_consultation" key (renderers + persistence
        # use this surface); the pipeline's compact projector separately
        # writes to "delegate_to_agent" (turn-log scanning only).
        assert "agent_consultation" in ctx.tool_results_this_turn
        threaded = ctx.tool_results_this_turn["agent_consultation"][0]
        assert threaded["consultation_id"] == result.data["consultation_id"]
        assert threaded["from_agent"] == "unknown"  # ctx had no agent_name set
        assert threaded["to_agent"] == "credit-risk"
        assert threaded["answer_summary"] == result.data["answer"]
        assert threaded["confidence"] == pytest.approx(0.85)

    async def test_malformed_structured_return_falls_back(self, db_session):
        from cyrenza.llm.providers import BlockDelta, BlockStop, MessageEnd
        from cyrenza.tools.delegate_agent import DelegateAgentTool

        tool = DelegateAgentTool()
        ctx = ToolContext(
            tenant_id="t1", workspace_id="w1", user_id="u1",
            conversation_id="c1", db=db_session, redis=AsyncMock(),
            agent_registry=_make_registry("analyst"),
        )

        # No JSON tail at all → fallback.
        events = [
            BlockDelta(delta_type="text_delta",
                       text="Here is my analysis. No structured envelope."),
            BlockStop(),
            MessageEnd(stop_reason="end_turn", input_tokens=50, output_tokens=20),
        ]

        with (
            patch("cyrenza.llm.registry.resolve_model",
                  return_value=MagicMock(provider="anthropic")),
            patch("cyrenza.llm.providers.get_provider",
                  return_value=_mock_provider(events)),
            patch("cyrenza.pipeline.prompt.build_system_prompt",
                  return_value="sp"),
            patch("cyrenza.rag.embeddings.async_embed_text",
                  new=AsyncMock(return_value=[0.0] * 8)),
            patch(
                "cyrenza.rag.vector_store.get_vector_store",
                new=AsyncMock(return_value=AsyncMock(store_memory_vector=AsyncMock())),
            ),
        ):
            result = await tool.execute(
                {"agent_id": "analyst", "sub_question": "q"},
                ctx,
            )

        assert not result.is_error
        assert "Here is my analysis" in result.data["answer"]
        assert result.data["confidence"] == 0.5
        assert "structured_return_unavailable" in result.data["caveats"]


@pytest.mark.asyncio
class TestDeadlineTimeout:
    async def test_overrun_sets_timeout_status(self, db_session):
        """wait_for overrun → status='timeout' + deadline_exceeded caveat."""
        from cyrenza.tools.delegate_agent import DelegateAgentTool

        tool = DelegateAgentTool()
        ctx = ToolContext(
            tenant_id="t1", workspace_id="w1", user_id="u1",
            conversation_id="c1", db=db_session, redis=AsyncMock(),
            agent_registry=_make_registry("slow-agent"),
        )

        async def _slow_loop(**_kw):
            await asyncio.sleep(5)   # way longer than deadline_seconds=1
            raise RuntimeError("should not reach")

        with (
            patch(
                "cyrenza.tools.delegate_agent._run_delegated_loop",
                new=AsyncMock(side_effect=_slow_loop),
            ),
            patch("cyrenza.pipeline.prompt.build_system_prompt",
                  return_value="sp"),
            patch("cyrenza.rag.embeddings.async_embed_text",
                  new=AsyncMock(return_value=[0.0] * 8)),
            patch(
                "cyrenza.rag.vector_store.get_vector_store",
                new=AsyncMock(return_value=AsyncMock(store_memory_vector=AsyncMock())),
            ),
        ):
            result = await tool.execute(
                {
                    "agent_id": "slow-agent",
                    "sub_question": "anything",
                    "deadline_seconds": 1,
                },
                ctx,
            )

        assert not result.is_error
        assert result.data["status"] == "timeout"
        assert "deadline_exceeded" in result.data["caveats"]

        # Consultation row was still persisted with status='timeout'.
        from sqlalchemy import select

        from cyrenza.models import AgentConsultationRow

        rows = (await db_session.execute(
            select(AgentConsultationRow).where(AgentConsultationRow.tenant_id == "t1"),
        )).scalars().all()
        assert len(rows) == 1
        assert rows[0].status == "timeout"


@pytest.mark.asyncio
class TestDepthCap:
    async def test_depth_cap_regression(self):
        from cyrenza.tools.delegate_agent import DelegateAgentTool

        tool = DelegateAgentTool()
        ctx = ToolContext(
            tenant_id="t1", workspace_id="w1", user_id="u1",
            conversation_id="c1", db=AsyncMock(), redis=AsyncMock(),
            delegation_depth=5,   # way past any plausible cap
        )
        result = await tool.execute(
            {"agent_id": "any", "sub_question": "q"},
            ctx,
        )
        assert result.is_error
        assert "depth" in (result.error_message or "").lower()
