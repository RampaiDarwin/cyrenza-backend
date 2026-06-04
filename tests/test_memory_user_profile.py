"""Phase 5 — user-profile synthesis.

Verifies the weekly job that turns a user's preference/decision memories
into a single `memory_type='user_profile'` row, and verifies the prompt
builder renders a `## USER PROFILE` section when such a memory is present.
"""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

from cyrenza import models as _models  # noqa: F401


async def _seed_user_and_memories(
    db_session, *, user_id="u1", tenant_id="t1",
    pref_count=5, dec_count=6, importance=0.7,
):
    from cyrenza.models import MemoryRow, UserRow

    user = UserRow(
        id=user_id,
        tenant_id=tenant_id,
        email=f"{user_id}@example.com",
        username=user_id,
        role="analyst",
        profile={"display_name": "Sarah Test"},
    )
    db_session.add(user)

    for i in range(pref_count):
        db_session.add(MemoryRow(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id, user_id=user_id, workspace_id="w1",
            agent_id="finance-agent",
            content=f"Prefers concise redlines ({i})",
            memory_type="preference",
            importance=importance,
            entities=[],
        ))

    for i in range(dec_count):
        db_session.add(MemoryRow(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id, user_id=user_id, workspace_id="w1",
            agent_id="legal-agent",
            content=f"Decided to pass on deal {i}",
            memory_type="decision",
            importance=importance,
            entities=[],
        ))

    await db_session.commit()


class TestSynthesizeUserProfile:
    @pytest.mark.asyncio
    async def test_creates_new_profile_when_absent(self, db_session):
        from sqlalchemy import select

        from cyrenza.memory.profile import synthesize_user_profile
        from cyrenza.models import MemoryRow

        await _seed_user_and_memories(db_session)

        fake_profile = "Sarah is a senior analyst who prefers concise redlines."

        async def _fake_stream(*a, **kw):
            from cyrenza.llm.providers import BlockDelta, MessageEnd
            yield BlockDelta("text_delta", text=fake_profile)
            yield MessageEnd("end_turn", 0, 0)

        fake_provider = MagicMock()
        fake_provider.stream = lambda *a, **kw: _fake_stream()

        with patch(
            "cyrenza.llm.providers.get_provider", return_value=fake_provider,
        ), patch(
            "cyrenza.memory.store.store_memory",
            new=AsyncMock(return_value="new-profile-id"),
        ):
            mid = await synthesize_user_profile("u1", "t1", db_session)

        assert mid == "new-profile-id"

    @pytest.mark.asyncio
    async def test_upserts_existing_profile(self, db_session):
        """Second run updates the existing row rather than creating a duplicate."""
        from cyrenza.memory.profile import synthesize_user_profile
        from cyrenza.models import MemoryRow

        await _seed_user_and_memories(db_session)

        # Pre-seed one profile row.
        existing = MemoryRow(
            id=str(uuid.uuid4()),
            tenant_id="t1", user_id="u1", workspace_id="w1",
            content="old profile content",
            memory_type="user_profile",
            importance=0.5,
            entities=["Sarah Test"],
        )
        db_session.add(existing)
        await db_session.commit()

        new_text = "Refreshed profile for Sarah — senior analyst, concise style."

        async def _fake_stream(*a, **kw):
            from cyrenza.llm.providers import BlockDelta, MessageEnd
            yield BlockDelta("text_delta", text=new_text)
            yield MessageEnd("end_turn", 0, 0)

        fake_provider = MagicMock()
        fake_provider.stream = lambda *a, **kw: _fake_stream()

        # Stub the vector store so we don't try to embed in the test.
        fake_store = MagicMock()
        fake_store.store_memory_vector = AsyncMock(return_value=None)

        with patch(
            "cyrenza.llm.providers.get_provider", return_value=fake_provider,
        ), patch(
            "cyrenza.rag.vector_store.get_vector_store",
            new=AsyncMock(return_value=fake_store),
        ), patch(
            "cyrenza.rag.embeddings.async_embed_text",
            new=AsyncMock(return_value=[0.0] * 10),
        ):
            mid = await synthesize_user_profile("u1", "t1", db_session)

        # Same row, updated content.
        assert mid == existing.id
        await db_session.refresh(existing)
        assert existing.content == new_text
        assert existing.importance == 0.9

    @pytest.mark.asyncio
    async def test_skipped_below_threshold(self, db_session):
        from cyrenza.memory.profile import synthesize_user_profile

        # Only 3 memories — below the 10-memory threshold.
        await _seed_user_and_memories(db_session, pref_count=2, dec_count=1)

        mid = await synthesize_user_profile("u1", "t1", db_session)
        assert mid is None

    @pytest.mark.asyncio
    async def test_llm_failure_returns_none(self, db_session):
        from cyrenza.memory.profile import synthesize_user_profile

        await _seed_user_and_memories(db_session)

        async def _broken_stream(*a, **kw):
            raise RuntimeError("llm down")
            yield  # pragma: no cover

        fake_provider = MagicMock()
        fake_provider.stream = lambda *a, **kw: _broken_stream()

        with patch(
            "cyrenza.llm.providers.get_provider", return_value=fake_provider,
        ):
            mid = await synthesize_user_profile("u1", "t1", db_session)
        assert mid is None


class TestProfileFragmentRouting:
    def test_user_profile_fragment_type_exists(self):
        from cyrenza.pipeline.context import FragmentType

        assert FragmentType.USER_PROFILE.value == "user_profile"

    def test_type_order_has_user_profile(self):
        from cyrenza.pipeline.context import TYPE_ORDER, FragmentType

        assert FragmentType.USER_PROFILE in TYPE_ORDER
        # Should appear early — between IDENTITY and WORKSPACE.
        i_identity = TYPE_ORDER.index(FragmentType.IDENTITY)
        i_profile = TYPE_ORDER.index(FragmentType.USER_PROFILE)
        i_workspace = TYPE_ORDER.index(FragmentType.WORKSPACE)
        assert i_identity < i_profile < i_workspace

    def test_type_header_for_user_profile(self):
        from cyrenza.pipeline.context import TYPE_HEADERS, FragmentType

        assert TYPE_HEADERS[FragmentType.USER_PROFILE] == "## USER PROFILE"

    @pytest.mark.asyncio
    async def test_user_profile_memory_routes_to_user_profile_fragment(self, db_session):
        """A MemoryRow with memory_type='user_profile' should produce a
        ContextFragment of type USER_PROFILE, not MEMORY."""
        from cyrenza.memory.recall import format_memories_for_context
        from cyrenza.models import MemoryRow
        from cyrenza.pipeline.context import FragmentType

        row = MemoryRow(
            id=str(uuid.uuid4()),
            tenant_id="t1", user_id="u1", workspace_id="w1",
            content="Sarah is a senior analyst.",
            memory_type="user_profile",
            importance=0.9,
            entities=["Sarah"],
        )
        db_session.add(row)
        await db_session.commit()

        frags = format_memories_for_context([row], query="who am I")
        assert len(frags) == 1
        assert frags[0].fragment_type == FragmentType.USER_PROFILE


class TestGlobalProfileSync:
    @pytest.mark.asyncio
    async def test_feature_flag_disabled_returns_early(self, db_session):
        from cyrenza.config import Settings
        from cyrenza.memory.profile import run_global_profile_sync

        class _Off(Settings):
            user_profile_sync_enabled: bool = False

        class _Factory:
            def __call__(self, *a, **kw):
                return self

            async def __aenter__(self):
                return db_session

            async def __aexit__(self, *exc):
                return False

        with patch("cyrenza.config.get_settings", return_value=_Off()):
            result = await run_global_profile_sync(_Factory())

        assert result == {"status": "disabled"}
