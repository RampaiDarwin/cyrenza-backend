"""Phase 5 — agent-scoped recall bias.

Verifies that `recall_memories(agent_scope=X)` boosts same-agent memories
without filtering out memories from other agents. Cross-agent visibility
is preserved; only ranking is nudged.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio

from cyrenza import models as _models  # noqa: F401


async def _seed_memory(
    db_session, *, tenant="t1", user="u1", agent_id=None,
    content="fact content", importance=0.7, memory_type="fact",
):
    from cyrenza.models import MemoryRow

    mem_id = str(uuid.uuid4())
    row = MemoryRow(
        id=mem_id,
        tenant_id=tenant,
        user_id=user,
        workspace_id="w1",
        agent_id=agent_id,
        content=content,
        memory_type=memory_type,
        importance=importance,
        entities=[],
    )
    db_session.add(row)
    await db_session.commit()
    return row


class TestAgentScopeSignature:
    def test_recall_accepts_agent_scope_param(self):
        import inspect

        from cyrenza.memory.recall import recall_memories

        sig = inspect.signature(recall_memories)
        assert "agent_scope" in sig.parameters

    @pytest.mark.asyncio
    async def test_scope_unset_behaves_like_pre_phase5(self, db_session):
        """Without agent_scope, recall acts exactly as before."""
        from cyrenza.memory.recall import recall_memories

        await _seed_memory(db_session, agent_id="finance-agent", content="alpha")
        await _seed_memory(db_session, agent_id="legal-agent", content="beta")

        # Semantic recall will be a no-op without a real vector store; keyword
        # path returns both.
        results = await recall_memories(
            tenant_id="t1", user_id="u1", query="alpha beta",
            db=db_session, limit=10,
        )
        assert len(results) == 2
        for m in results:
            # Pre-phase-5 baseline: no boost annotation present.
            assert not hasattr(m, "_agent_boost") or getattr(m, "_agent_boost") == 1.0

    @pytest.mark.asyncio
    async def test_same_agent_gets_boost(self, db_session):
        from cyrenza.memory.recall import recall_memories

        fin = await _seed_memory(db_session, agent_id="finance-agent", content="alpha fact")
        leg = await _seed_memory(db_session, agent_id="legal-agent", content="alpha fact")

        results = await recall_memories(
            tenant_id="t1", user_id="u1", query="alpha fact",
            db=db_session, limit=10,
            agent_scope="finance-agent",
        )
        assert len(results) == 2
        by_id = {m.id: m for m in results}

        # finance memory boosted, legal not.
        assert getattr(by_id[fin.id], "_agent_boost") > 1.0
        assert getattr(by_id[leg.id], "_agent_boost") == 1.0

    @pytest.mark.asyncio
    async def test_other_agent_not_penalized(self, db_session):
        """Cross-agent memories must still appear — boost is additive, not a filter."""
        from cyrenza.memory.recall import recall_memories

        await _seed_memory(db_session, agent_id="legal-agent", content="tenant-wide fact")
        results = await recall_memories(
            tenant_id="t1", user_id="u1", query="tenant-wide fact",
            db=db_session, limit=10,
            agent_scope="finance-agent",
        )
        assert len(results) == 1  # legal memory is still visible

    @pytest.mark.asyncio
    async def test_null_agent_memory_still_recalled(self, db_session):
        """Legacy memories with agent_id=NULL still surface under scope."""
        from cyrenza.memory.recall import recall_memories

        await _seed_memory(db_session, agent_id=None, content="legacy memory")
        results = await recall_memories(
            tenant_id="t1", user_id="u1", query="legacy memory",
            db=db_session, limit=10,
            agent_scope="finance-agent",
        )
        assert len(results) == 1
        # Null-agent memories get boost=1.0 (no penalty, no boost).
        assert getattr(results[0], "_agent_boost") == 1.0


class TestCompositeScore:
    @pytest.mark.asyncio
    async def test_boost_folds_into_importance(self, db_session):
        """`format_memories_for_context` should multiply importance by the boost."""
        from cyrenza.memory.recall import (
            _AGENT_BOOST_ATTR,
            format_memories_for_context,
            recall_memories,
        )

        fin = await _seed_memory(
            db_session, agent_id="finance-agent", content="x", importance=0.5,
        )
        # Attach boost as if recall did it.
        setattr(fin, _AGENT_BOOST_ATTR, 1.3)

        frags = format_memories_for_context([fin], query="x")
        assert len(frags) == 1
        # 0.5 * 1.3 = 0.65; allow float wiggle.
        assert abs(frags[0].importance_score - 0.65) < 1e-6

    @pytest.mark.asyncio
    async def test_boost_setting_is_configurable(self, db_session, monkeypatch):
        from cyrenza.memory.recall import recall_memories

        await _seed_memory(db_session, agent_id="finance-agent", content="alpha")

        from cyrenza.config import Settings

        class _S(Settings):
            agent_scope_boost: float = 2.0

        monkeypatch.setattr("cyrenza.memory.recall.get_settings", lambda: _S(), raising=False)

        # The recall function imports get_settings locally — patch via config module.
        with patch("cyrenza.config.get_settings", return_value=_S()):
            results = await recall_memories(
                tenant_id="t1", user_id="u1", query="alpha",
                db=db_session, limit=5,
                agent_scope="finance-agent",
            )

        assert len(results) == 1
        assert getattr(results[0], "_agent_boost") == 2.0


class TestFetchMemoryThreading:
    @pytest.mark.asyncio
    async def test_fetch_memory_passes_agent_id(self):
        """`context._fetch_memory(agent_id=X)` must call `recall_memories(agent_scope=X)`."""
        from cyrenza.pipeline.context import _fetch_memory

        captured = {}

        async def _fake_recall(**kwargs):
            captured.update(kwargs)
            return []

        with patch("cyrenza.memory.recall.recall_memories", new=_fake_recall):
            await _fetch_memory(
                user_id="u1", tenant_id="t1", query="q",
                db=None, agent_id="my-agent",
            )

        assert captured.get("agent_scope") == "my-agent"

    def test_compile_context_accepts_agent_id(self):
        import inspect

        from cyrenza.pipeline.context import compile_context

        sig = inspect.signature(compile_context)
        assert "agent_id" in sig.parameters
