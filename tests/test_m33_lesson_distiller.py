"""M3.3 — agent-learned lessons: distillation + recall + scoping.

Two surfaces under test:

  * :func:`cyrenza.learning.lesson_distiller.distill_lessons_for_tenant`
    — turns mature workflow-edit clusters into firm-wide,
    industry-scoped ``lesson`` memories (idempotent).
  * :func:`cyrenza.pipeline.context._fetch_agent_lessons` — recalls
    those lessons into the per-turn context as ``agent_learned``-layer
    ``## FIRM LESSONS`` fragments, scoped to the running agent's
    vertical.

The new ``[FIRM-LESSON:...]`` citation marker is deliberately out of
scope here — lessons surface as recalled context, not citations.
"""

from __future__ import annotations

import types
import uuid
from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select

from cyrenza import models as _models  # noqa: F401 — ensure mappers registered
from cyrenza.models import (
    MemoryRow,
    MessageRow,
    WorkflowOutputEditRow,
    WorkflowRevisionRow,
    WorkflowRow,
)

# A representative "additions" edit — enough chars that classify_edit
# buckets it as `additions` (chars_added > 200, net > 100).
_EDIT_DIFF = {"chars_added": 320, "chars_removed": 0, "net_change": 320}
_SAMPLE_EDIT_TEXT = (
    "Executive summary first, then the risk table. We always lead with the "
    "bottom-line recommendation and a one-paragraph rationale before any "
    "supporting detail, and every figure cites its source inline."
)


def _registry_returning(industry: str | None):
    """Build a stub registry whose ``.get(agent_id)`` resolves to an
    object carrying ``.industry`` (or None to simulate an unresolvable
    agent)."""
    reg = MagicMock()
    if industry is None:
        reg.get.return_value = None
    else:
        reg.get.return_value = types.SimpleNamespace(industry=industry)
    return reg


@contextmanager
def _patched_embedding():
    """store_memory embeds into the vector store on write — stub both
    sides so the unit test never touches a real embedder / Weaviate."""
    with patch("cyrenza.rag.embeddings.async_embed_text", new_callable=AsyncMock), \
         patch("cyrenza.rag.vector_store.get_vector_store", new_callable=AsyncMock):
        yield


async def _seed_cluster(
    db, *, tenant_id="t1", workflow_id="wf-1", agent_id="finance-credit",
    n_edits=8,
):
    """Seed a mature edit cluster: ``n_edits`` additions edits, each with
    a backing MessageRow (so run_edit_clustering attaches samples), plus a
    WorkflowRow + current revision whose spec pins ``agent_id``."""
    conv_id = str(uuid.uuid4())
    for _ in range(n_edits):
        msg_id = str(uuid.uuid4())
        db.add(MessageRow(
            id=msg_id, conversation_id=conv_id, tenant_id=tenant_id,
            role="assistant", content=_SAMPLE_EDIT_TEXT, sequence=1,
        ))
        db.add(WorkflowOutputEditRow(
            tenant_id=tenant_id, workflow_id=workflow_id,
            run_id=str(uuid.uuid4()), message_id=msg_id,
            edited_by="u1", original_length=1000, edited_length=1320,
            diff_summary=dict(_EDIT_DIFF),
        ))

    rev_id = str(uuid.uuid4())
    db.add(WorkflowRow(
        id=workflow_id, tenant_id=tenant_id, workspace_id="ws1",
        created_by="u1", name="Credit memo", current_revision_id=rev_id,
    ))
    db.add(WorkflowRevisionRow(
        id=rev_id, workflow_id=workflow_id, revision_number=1,
        created_by="u1", spec={"agent_id": agent_id},
    ))
    await db.commit()


# ---------------------------------------------------------------------------
# Recall — _fetch_agent_lessons
# ---------------------------------------------------------------------------

class TestFetchAgentLessons:
    @pytest.mark.asyncio
    async def test_recalls_industry_scoped_lesson_as_agent_learned(self, db_session):
        from cyrenza.pipeline.context import (
            MEMORY_LAYER_AGENT_LEARNED,
            FragmentType,
            _fetch_agent_lessons,
        )

        db_session.add(MemoryRow(
            id=str(uuid.uuid4()), tenant_id="t1", user_id="u1",
            workspace_id="ws1", content="The firm prefers an executive "
            "summary before any supporting detail.",
            memory_type="lesson", importance=0.8, scope="tenant",
            entity_type="industry", entity_id="finance",
        ))
        await db_session.commit()

        with patch(
            "cyrenza.agents.registry.get_registry",
            return_value=_registry_returning("finance"),
        ):
            frags = await _fetch_agent_lessons(
                "t1", db_session, agent_id="finance-credit",
            )

        assert len(frags) == 1
        assert frags[0].fragment_type == FragmentType.LESSON
        assert frags[0].layer == MEMORY_LAYER_AGENT_LEARNED
        assert "executive summary" in frags[0].content.lower()
        assert frags[0].provenance.source_type == "lesson"

    @pytest.mark.asyncio
    async def test_excludes_other_industry_but_keeps_firmwide(self, db_session):
        from cyrenza.pipeline.context import FragmentType, _fetch_agent_lessons

        # A legal-scoped lesson (must NOT bleed into a finance agent),
        db_session.add(MemoryRow(
            id=str(uuid.uuid4()), tenant_id="t1", user_id="u1",
            workspace_id="ws1", content="The firm cites the controlling "
            "authority in the first sentence of each argument.",
            memory_type="lesson", importance=0.8, scope="tenant",
            entity_type="industry", entity_id="legal",
        ))
        # plus a firm-wide (unscoped) lesson (must recall everywhere).
        db_session.add(MemoryRow(
            id=str(uuid.uuid4()), tenant_id="t1", user_id="u1",
            workspace_id="ws1", content="The firm avoids hedging language "
            "in client-facing deliverables.",
            memory_type="lesson", importance=0.7, scope="tenant",
            entity_type=None, entity_id=None,
        ))
        await db_session.commit()

        with patch(
            "cyrenza.agents.registry.get_registry",
            return_value=_registry_returning("finance"),
        ):
            frags = await _fetch_agent_lessons(
                "t1", db_session, agent_id="finance-credit",
            )

        contents = " ".join(f.content.lower() for f in frags)
        assert all(f.fragment_type == FragmentType.LESSON for f in frags)
        assert "hedging" in contents          # firm-wide lesson recalled
        assert "controlling authority" not in contents  # legal lesson excluded
        assert len(frags) == 1

    @pytest.mark.asyncio
    async def test_unresolvable_agent_recalls_only_firmwide(self, db_session):
        from cyrenza.pipeline.context import _fetch_agent_lessons

        db_session.add(MemoryRow(
            id=str(uuid.uuid4()), tenant_id="t1", user_id="u1",
            workspace_id="ws1", content="The firm prefers tables over prose "
            "for comparative data.",
            memory_type="lesson", importance=0.7, scope="tenant",
            entity_type="industry", entity_id="finance",
        ))
        db_session.add(MemoryRow(
            id=str(uuid.uuid4()), tenant_id="t1", user_id="u1",
            workspace_id="ws1", content="The firm expects every deliverable "
            "to open with a recommendation.",
            memory_type="lesson", importance=0.7, scope="tenant",
            entity_type=None, entity_id=None,
        ))
        await db_session.commit()

        # No agent_id → industry can't be resolved → only firm-wide recalls.
        frags = await _fetch_agent_lessons("t1", db_session, agent_id=None)
        assert len(frags) == 1
        assert "recommendation" in frags[0].content.lower()

    @pytest.mark.asyncio
    async def test_only_lesson_type_recalled(self, db_session):
        from cyrenza.pipeline.context import _fetch_agent_lessons

        # A non-lesson memory of the same tenant must not surface here.
        db_session.add(MemoryRow(
            id=str(uuid.uuid4()), tenant_id="t1", user_id="u1",
            workspace_id="ws1", content="Client prefers Friday updates.",
            memory_type="preference", importance=0.9, scope="tenant",
        ))
        await db_session.commit()

        frags = await _fetch_agent_lessons("t1", db_session, agent_id=None)
        assert frags == []


# ---------------------------------------------------------------------------
# Distillation — distill_lessons_for_tenant
# ---------------------------------------------------------------------------

class TestDistillLessons:
    @pytest.mark.asyncio
    async def test_writes_industry_scoped_lesson(self, db_session):
        from cyrenza.learning.lesson_distiller import (
            _lesson_importance,
            distill_lessons_for_tenant,
        )

        await _seed_cluster(db_session, n_edits=8, agent_id="finance-credit")

        lesson_text = "The firm prefers a bottom-line recommendation before detail."
        with patch(
            "cyrenza.learning.lesson_distiller.llm_distill_lesson",
            new=AsyncMock(return_value=lesson_text),
        ), patch(
            "cyrenza.agents.registry.get_registry",
            return_value=_registry_returning("finance"),
        ), _patched_embedding():
            produced = await distill_lessons_for_tenant(
                "t1", db_session, window_days=30, min_cluster=8,
            )

        assert len(produced) == 1
        assert produced[0].industry == "finance"
        assert produced[0].supporting_edit_count == 8

        rows = (await db_session.execute(
            select(MemoryRow).where(
                MemoryRow.tenant_id == "t1",
                MemoryRow.memory_type == "lesson",
            )
        )).scalars().all()
        assert len(rows) == 1
        row = rows[0]
        assert row.content == lesson_text
        assert row.entity_type == "industry"
        assert row.entity_id == "finance"
        assert row.scope == "tenant"
        assert row.auto_generated is True
        assert row.importance == pytest.approx(_lesson_importance(8))

    @pytest.mark.asyncio
    async def test_idempotent_no_duplicate_on_rerun(self, db_session):
        from cyrenza.learning.lesson_distiller import distill_lessons_for_tenant

        await _seed_cluster(db_session, n_edits=8, agent_id="finance-credit")

        lesson_text = "The firm prefers a bottom-line recommendation before detail."
        with patch(
            "cyrenza.learning.lesson_distiller.llm_distill_lesson",
            new=AsyncMock(return_value=lesson_text),
        ), patch(
            "cyrenza.agents.registry.get_registry",
            return_value=_registry_returning("finance"),
        ), _patched_embedding():
            first = await distill_lessons_for_tenant(
                "t1", db_session, window_days=30, min_cluster=8,
            )
            second = await distill_lessons_for_tenant(
                "t1", db_session, window_days=30, min_cluster=8,
            )

        assert len(first) == 1
        assert len(second) == 0   # near-duplicate skipped

        rows = (await db_session.execute(
            select(MemoryRow).where(MemoryRow.memory_type == "lesson")
        )).scalars().all()
        assert len(rows) == 1

    @pytest.mark.asyncio
    async def test_below_threshold_produces_no_lesson(self, db_session):
        from cyrenza.learning.lesson_distiller import distill_lessons_for_tenant

        # Only 5 edits — below the maturity threshold (8).
        await _seed_cluster(db_session, n_edits=5, agent_id="finance-credit")

        with patch(
            "cyrenza.learning.lesson_distiller.llm_distill_lesson",
            new=AsyncMock(return_value="The firm prefers X."),
        ), patch(
            "cyrenza.agents.registry.get_registry",
            return_value=_registry_returning("finance"),
        ), _patched_embedding():
            produced = await distill_lessons_for_tenant(
                "t1", db_session, window_days=30, min_cluster=8,
            )

        assert produced == []
        rows = (await db_session.execute(
            select(MemoryRow).where(MemoryRow.memory_type == "lesson")
        )).scalars().all()
        assert rows == []

    @pytest.mark.asyncio
    async def test_no_lesson_sentinel_skips_cluster(self, db_session):
        from cyrenza.learning.lesson_distiller import distill_lessons_for_tenant

        await _seed_cluster(db_session, n_edits=8, agent_id="finance-credit")

        with patch(
            "cyrenza.learning.lesson_distiller.llm_distill_lesson",
            new=AsyncMock(return_value="NO LESSON"),
        ), patch(
            "cyrenza.agents.registry.get_registry",
            return_value=_registry_returning("finance"),
        ), _patched_embedding():
            produced = await distill_lessons_for_tenant(
                "t1", db_session, window_days=30, min_cluster=8,
            )

        assert produced == []
        rows = (await db_session.execute(
            select(MemoryRow).where(MemoryRow.memory_type == "lesson")
        )).scalars().all()
        assert rows == []

    @pytest.mark.asyncio
    async def test_dry_run_does_not_persist(self, db_session):
        from cyrenza.learning.lesson_distiller import distill_lessons_for_tenant

        await _seed_cluster(db_session, n_edits=8, agent_id="finance-credit")

        with patch(
            "cyrenza.learning.lesson_distiller.llm_distill_lesson",
            new=AsyncMock(return_value="The firm prefers concise openings."),
        ), patch(
            "cyrenza.agents.registry.get_registry",
            return_value=_registry_returning("finance"),
        ), _patched_embedding():
            produced = await distill_lessons_for_tenant(
                "t1", db_session, window_days=30, min_cluster=8, dry_run=True,
            )

        assert len(produced) == 1
        rows = (await db_session.execute(
            select(MemoryRow).where(MemoryRow.memory_type == "lesson")
        )).scalars().all()
        assert rows == []


# ---------------------------------------------------------------------------
# End-to-end — distil then recall (the full M3.3 loop)
# ---------------------------------------------------------------------------

class TestDistillThenRecall:
    @pytest.mark.asyncio
    async def test_distilled_lesson_recalls_for_same_vertical(self, db_session):
        from cyrenza.learning.lesson_distiller import distill_lessons_for_tenant
        from cyrenza.pipeline.context import FragmentType, _fetch_agent_lessons

        await _seed_cluster(db_session, n_edits=9, agent_id="finance-credit")

        lesson_text = "The firm prefers leading with the recommendation."
        with patch(
            "cyrenza.learning.lesson_distiller.llm_distill_lesson",
            new=AsyncMock(return_value=lesson_text),
        ), patch(
            "cyrenza.agents.registry.get_registry",
            return_value=_registry_returning("finance"),
        ), _patched_embedding():
            await distill_lessons_for_tenant(
                "t1", db_session, window_days=30, min_cluster=8,
            )

            # A finance agent recalls it...
            finance_frags = await _fetch_agent_lessons(
                "t1", db_session, agent_id="finance-credit",
            )

        with patch(
            "cyrenza.agents.registry.get_registry",
            return_value=_registry_returning("legal"),
        ):
            # ...a legal agent does not (cross-vertical exclusion).
            legal_frags = await _fetch_agent_lessons(
                "t1", db_session, agent_id="legal-litigation",
            )

        assert len(finance_frags) == 1
        assert finance_frags[0].fragment_type == FragmentType.LESSON
        assert finance_frags[0].content == lesson_text
        assert legal_frags == []
