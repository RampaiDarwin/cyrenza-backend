"""Authority and scope rules for explicit Assistant corrections."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from cyrenza.models import MemoryRow, TenantRow, UserRow, WorkspaceRow


@dataclass
class _Detection:
    is_correction: bool = True
    correct_fact: str = "Correct Deal fact"
    confidence: float = 0.95
    scope: str = "conversation"


async def _seed(db_session) -> None:
    db_session.add(TenantRow(id="t1", name="T", slug="correction-t1"))
    db_session.add(UserRow(
        id="u1", tenant_id="t1", email="u1@correction.test",
        username="u1", role="user", status="active",
    ))
    db_session.add(WorkspaceRow(
        id="w1", tenant_id="t1", name="W", slug="correction-w1", owner_id="u1",
    ))
    await db_session.flush()


async def _stored_scope(db_session, *, requested: str, role: str) -> str:
    from cyrenza.memory.store import store_correction

    memory_id = await store_correction(
        detection=_Detection(scope=requested),
        tenant_id="t1",
        user_id="u1",
        workspace_id="w1",
        conversation_id="c1",
        agent_id=None,
        user_role=role,
        db=db_session,
    )
    row = await db_session.get(MemoryRow, memory_id)
    assert row is not None
    return row.scope


@pytest.mark.asyncio
async def test_automatic_workspace_scope_is_confined_to_conversation(db_session):
    await _seed(db_session)
    assert await _stored_scope(db_session, requested="workspace", role="member") == "conversation"


@pytest.mark.asyncio
async def test_automatic_user_scope_is_confined_to_conversation(db_session):
    await _seed(db_session)
    assert await _stored_scope(db_session, requested="user", role="admin") == "conversation"


@pytest.mark.asyncio
async def test_conversation_scope_is_preserved(db_session):
    await _seed(db_session)
    assert await _stored_scope(db_session, requested="conversation", role="member") == "conversation"


@pytest.mark.asyncio
async def test_automatic_correction_without_conversation_is_not_persisted(db_session):
    from cyrenza.memory.store import store_correction

    await _seed(db_session)
    memory_id = await store_correction(
        detection=_Detection(),
        tenant_id="t1",
        user_id="u1",
        workspace_id="w1",
        conversation_id=None,
        agent_id=None,
        db=db_session,
    )
    assert memory_id is None
