"""Storage-layer tests for the agent-consultation foundation (PR-1).

Covers the migration 055 artefacts:
  * ``AgentConsultationRow`` CRUD.
  * ``MemoryRow`` with ``scope='consultation'`` + pair key + FK pointer.
  * ``_is_near_duplicate`` dedup exemption when scope='consultation'.
  * ``run_tenant_consolidation`` excludes consultation-scoped rows.
  * ``recall_consultation_history`` returns (rows, memories) for the pair.

Vector-search paths are mocked — this test file is concerned only with
what the database and the Python-side exemptions enforce, not semantic
search quality (that's covered in test_memory.py).
"""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza import models as _models  # noqa: F401
from datetime import UTC


class TestAgentConsultationRow:
    @pytest.mark.asyncio
    async def test_row_roundtrip(self, db_session):
        from sqlalchemy import select

        from cyrenza.models import AgentConsultationRow

        row = AgentConsultationRow(
            id=str(uuid.uuid4()),
            tenant_id="t1",
            conversation_id="c1",
            user_id="u1",
            workspace_id="w1",
            from_agent="cre-investment-memo",
            to_agent="credit-risk",
            sub_question="What LTV covenants trigger at this deal's DSCR?",
            context_summary="Sea Point 3BR, R5.2M, 65% LTV proposed.",
            expected_answer_shape="verdict",
            deadline_seconds=45,
            answer_text="DSCR below 1.25 triggers cash sweep; see tier 2 covenant.",
            confidence=0.82,
            caveats_json=["requires lender-specific schedule"],
            sources_json=[{"marker_id": "W1", "domain": "sec.gov"}],
            tokens_used=1800,
            duration_ms=4200,
            status="completed",
        )
        db_session.add(row)
        await db_session.commit()

        stmt = select(AgentConsultationRow).where(
            AgentConsultationRow.tenant_id == "t1",
        )
        result = await db_session.execute(stmt)
        loaded = result.scalar_one()
        assert loaded.from_agent == "cre-investment-memo"
        assert loaded.to_agent == "credit-risk"
        assert loaded.confidence == pytest.approx(0.82)
        assert loaded.caveats_json == ["requires lender-specific schedule"]
        assert loaded.sources_json[0]["domain"] == "sec.gov"
        assert loaded.status == "completed"

    @pytest.mark.asyncio
    async def test_pair_index_multiple_rows_ordered(self, db_session):
        """The pair query used by build_consultation_context gets rows
        newest-first for the (tenant, from_agent, to_agent) triple."""
        from datetime import datetime, timedelta, timezone

        from sqlalchemy import select

        from cyrenza.models import AgentConsultationRow

        now = datetime.now(UTC)
        for i, delta in enumerate([timedelta(hours=3), timedelta(hours=1), timedelta(hours=2)]):
            db_session.add(AgentConsultationRow(
                id=str(uuid.uuid4()),
                tenant_id="t1",
                user_id="u1",
                from_agent="from-a",
                to_agent="to-b",
                sub_question=f"q{i}",
                answer_text=f"a{i}",
                confidence=0.5,
                created_at=now - delta,
            ))
        # Different pair — must not appear in the filtered query.
        db_session.add(AgentConsultationRow(
            id=str(uuid.uuid4()),
            tenant_id="t1",
            user_id="u1",
            from_agent="from-a",
            to_agent="to-DIFFERENT",
            sub_question="unrelated",
            answer_text="unrelated",
            confidence=0.5,
            created_at=now,
        ))
        await db_session.commit()

        stmt = (
            select(AgentConsultationRow)
            .where(
                AgentConsultationRow.tenant_id == "t1",
                AgentConsultationRow.from_agent == "from-a",
                AgentConsultationRow.to_agent == "to-b",
            )
            .order_by(AgentConsultationRow.created_at.desc())
        )
        result = await db_session.execute(stmt)
        rows = list(result.scalars().all())
        assert len(rows) == 3
        # Newest first: delta=1h, 2h, 3h.
        assert rows[0].sub_question == "q1"
        assert rows[1].sub_question == "q2"
        assert rows[2].sub_question == "q0"

    @pytest.mark.asyncio
    async def test_tenant_isolation_via_where_clause(self, db_session):
        """SQLite doesn't enforce RLS — this test verifies the
        application-side WHERE tenant_id filter is intact. RLS is
        separately validated in @pytest.mark.real_db suites."""
        from sqlalchemy import select

        from cyrenza.models import AgentConsultationRow

        for tid in ("t1", "t2"):
            db_session.add(AgentConsultationRow(
                id=str(uuid.uuid4()),
                tenant_id=tid,
                user_id="u1",
                from_agent="a",
                to_agent="b",
                sub_question="q",
                answer_text="a",
                confidence=0.5,
            ))
        await db_session.commit()

        stmt = select(AgentConsultationRow).where(
            AgentConsultationRow.tenant_id == "t1",
        )
        result = await db_session.execute(stmt)
        rows = list(result.scalars().all())
        assert len(rows) == 1
        assert rows[0].tenant_id == "t1"


class TestConsultationScopedMemory:
    @pytest.mark.asyncio
    async def test_scope_consultation_round_trip(self, db_session):
        from sqlalchemy import select

        from cyrenza.memory.store import store_memory
        from cyrenza.models import MemoryRow

        with patch(
            "cyrenza.rag.embeddings.async_embed_text",
            new=AsyncMock(return_value=[0.0] * 8),
        ), patch(
            "cyrenza.rag.vector_store.get_vector_store",
            new=AsyncMock(return_value=AsyncMock(store_memory_vector=AsyncMock())),
        ):
            mem_id = await store_memory(
                tenant_id="t1",
                user_id="u1",
                workspace_id="w1",
                content="A→B consulted on LTV covenants; B said DSCR<1.25 sweeps cash.",
                memory_type="fact",
                importance=0.7,
                db=db_session,
                scope="consultation",
                trigger="consultation",
                consultation_id="consult-xyz",
                consultation_pair_key="from-a:to-b",
            )

        stmt = select(MemoryRow).where(MemoryRow.id == mem_id)
        result = await db_session.execute(stmt)
        mem = result.scalar_one()
        assert mem.scope == "consultation"
        assert mem.consultation_id == "consult-xyz"
        assert mem.consultation_pair_key == "from-a:to-b"
        assert mem.trigger == "consultation"

    @pytest.mark.asyncio
    async def test_dedup_exempt_for_consultation_scope(self):
        """Two identical consultation summaries must BOTH be stored —
        repeat exchanges are the signal, not noise."""
        from cyrenza.memory.store import _is_near_duplicate

        existing = ["A consulted B about LTV covenants on Sea Point deal"]
        new_content = "A consulted B about LTV covenants on Sea Point deal"

        # Default scope — would dedup.
        assert _is_near_duplicate(new_content, existing) is True
        # Consultation scope — always stored.
        assert _is_near_duplicate(new_content, existing, scope="consultation") is False

    @pytest.mark.asyncio
    async def test_consolidation_excludes_consultation_scope(self, db_session):
        """Seed 12 consultation-scoped entity memories + 12 workspace-scoped
        ones about the same entity. Run the scanner. Only the workspace
        ones should be counted toward consolidation."""
        from unittest.mock import AsyncMock, patch

        from cyrenza.memory.consolidation import run_tenant_consolidation
        from cyrenza.models import MemoryRow

        # Workspace-scoped — should be consolidated.
        for i in range(12):
            db_session.add(MemoryRow(
                id=str(uuid.uuid4()),
                tenant_id="t1",
                user_id="u1",
                workspace_id="w1",
                agent_id="finance",
                content=f"Workspace fact {i} about Acme",
                memory_type="entity",
                importance=0.7,
                entities=["Acme"],
                scope="workspace",
            ))
        # Consultation-scoped — must be excluded.
        for i in range(12):
            db_session.add(MemoryRow(
                id=str(uuid.uuid4()),
                tenant_id="t1",
                user_id="u1",
                workspace_id="w1",
                agent_id="finance",
                content=f"Consultation exchange {i} about Acme",
                memory_type="fact",
                importance=0.8,
                entities=["Acme"],
                scope="consultation",
                consultation_pair_key="finance:legal",
            ))
        await db_session.commit()

        calls: list[dict] = []

        async def _spy(*, tenant_id, user_id, entity_name, db):
            calls.append({"entity": entity_name, "tenant_id": tenant_id})
            return "consolidated-id"

        with patch(
            "cyrenza.memory.store.consolidate_entity_memories",
            new=AsyncMock(side_effect=_spy),
        ):
            summary = await run_tenant_consolidation("t1", db_session)

        # Exactly one consolidation fired (workspace bucket hit 12,
        # which is ≥ MIN_LIVE_MEMORIES=10). The consultation bucket was
        # never counted even though it also had 12 entries.
        assert summary["consolidated"] == 1
        assert len(calls) == 1
        assert calls[0]["entity"] == "Acme"


class TestRecallConsultationHistory:
    @pytest.mark.asyncio
    async def test_returns_rows_and_memories_for_pair(self, db_session):
        """build_consultation_context feeds off this — assert both
        structured rows and consultation-memory rows surface."""
        from cyrenza.memory.recall import recall_consultation_history
        from cyrenza.models import AgentConsultationRow, MemoryRow

        # Seed 3 consultation rows for the target pair; 1 for a noise pair.
        for i in range(3):
            db_session.add(AgentConsultationRow(
                id=str(uuid.uuid4()),
                tenant_id="t1",
                user_id="u1",
                from_agent="cre-investment-memo",
                to_agent="credit-risk",
                sub_question=f"q{i}",
                answer_text=f"a{i}",
                confidence=0.6 + i * 0.1,
            ))
        db_session.add(AgentConsultationRow(
            id=str(uuid.uuid4()),
            tenant_id="t1",
            user_id="u1",
            from_agent="cre-investment-memo",
            to_agent="other-agent",
            sub_question="noise",
            answer_text="noise",
            confidence=0.5,
        ))
        # And 2 scope='consultation' memories for the pair.
        for i in range(2):
            db_session.add(MemoryRow(
                id=str(uuid.uuid4()),
                tenant_id="t1",
                user_id="u1",
                workspace_id="w1",
                content=f"Pair memory {i}",
                memory_type="fact",
                scope="consultation",
                consultation_pair_key="cre-investment-memo:credit-risk",
                importance=0.7,
            ))
        # Noise pair memory — must not surface.
        db_session.add(MemoryRow(
            id=str(uuid.uuid4()),
            tenant_id="t1",
            user_id="u1",
            workspace_id="w1",
            content="Different pair — ignore",
            memory_type="fact",
            scope="consultation",
            consultation_pair_key="something:else",
            importance=0.7,
        ))
        await db_session.commit()

        # Embed + vector store are stubbed — recall_consultation_history
        # falls back to the pair-keyword query.
        with patch(
            "cyrenza.rag.embeddings.async_embed_text",
            new=AsyncMock(side_effect=RuntimeError("no embed in test")),
        ):
            rows, memories = await recall_consultation_history(
                tenant_id="t1",
                from_agent="cre-investment-memo",
                to_agent="credit-risk",
                sub_question="LTV covenants",
                db=db_session,
                limit=5,
            )

        assert len(rows) == 3
        assert all(r.to_agent == "credit-risk" for r in rows)
        assert len(memories) == 2
        assert all(m.consultation_pair_key == "cre-investment-memo:credit-risk" for m in memories)

    @pytest.mark.asyncio
    async def test_cross_tenant_isolation(self, db_session):
        """Pair history for tenant A must never surface for tenant B."""
        from cyrenza.memory.recall import recall_consultation_history
        from cyrenza.models import AgentConsultationRow

        db_session.add(AgentConsultationRow(
            id=str(uuid.uuid4()),
            tenant_id="tenant-a",
            user_id="u1",
            from_agent="f", to_agent="t",
            sub_question="A-side", answer_text="A", confidence=0.5,
        ))
        db_session.add(AgentConsultationRow(
            id=str(uuid.uuid4()),
            tenant_id="tenant-b",
            user_id="u1",
            from_agent="f", to_agent="t",
            sub_question="B-side", answer_text="B", confidence=0.5,
        ))
        await db_session.commit()

        with patch(
            "cyrenza.rag.embeddings.async_embed_text",
            new=AsyncMock(side_effect=RuntimeError("no embed")),
        ):
            rows_a, _ = await recall_consultation_history(
                tenant_id="tenant-a",
                from_agent="f", to_agent="t",
                sub_question="x", db=db_session,
            )
            rows_b, _ = await recall_consultation_history(
                tenant_id="tenant-b",
                from_agent="f", to_agent="t",
                sub_question="x", db=db_session,
            )

        assert [r.sub_question for r in rows_a] == ["A-side"]
        assert [r.sub_question for r in rows_b] == ["B-side"]
