"""Integration test — surgery applied inside _persist call path.

End-to-end coverage: the violation-laced ``assistant_text`` passed
into ``_persist`` results in a clean ``MessageRow.content`` after
the function returns. Tests the actual wiring from stream.py, not
just the surgery function in isolation.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.db import Base
from cyrenza.models import (
    ConversationRow,
    MessageRow,
    TenantRow,
    UserRow,
    WorkspaceRow,
)


@pytest_asyncio.fixture
async def isolated_db(tmp_path):
    db_path = tmp_path / "persist_surgery_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    async with sf() as s:
        yield s
    await engine.dispose()


def _make_fake_auth(tenant_id="t1", user_id="u1"):
    auth = MagicMock()
    auth.tenant_id = tenant_id
    auth.user_id = user_id
    return auth


def _make_fake_request(workspace_id="w1"):
    req = MagicMock()
    req.workspace_id = workspace_id
    req.conversation_id = None
    req.matter_id = None
    req.entity_type = None
    req.entity_id = None
    req.preferred_audience = None
    req.requested_audience_variants = None
    return req


def _make_fake_agent(agent_id="discovery-research"):
    agent = MagicMock()
    agent.agent_id = agent_id
    agent.name = "Discovery Research Agent"
    agent.industry = "legal"
    agent.spec = {}
    return agent


async def _seed_minimal(db, tenant_id="t1", user_id="u1", workspace_id="w1"):
    db.add(TenantRow(id=tenant_id, name=tenant_id, slug=tenant_id, plan="pro"))
    db.add(UserRow(
        id=user_id, tenant_id=tenant_id,
        email=f"{user_id}@x.test", username=user_id,
        password_hash="x", role="owner",
    ))
    db.add(WorkspaceRow(
        id=workspace_id, tenant_id=tenant_id, name="ws", slug="ws",
        owner_id=user_id, is_personal=True,
    ))
    conv = ConversationRow(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id, workspace_id=workspace_id, user_id=user_id,
        agent_id="discovery-research", title="Test",
    )
    db.add(conv)
    await db.commit()
    return conv


SLOP = (
    "Reviewing the entire investigation file across the deal materials.\n\n"
    "```json\n"
    '{\n  "folder_id": "16bcdbd4-b86f-4ae6-ac92-05871a99e9b2",\n'
    '  "query": "workers comp claims register Riverside facility"\n}\n'
    "```\n\n"
    "Retrieving the claim file 02_5_Year_Claims_Register.xlsx.\n\n"
    "```json\n"
    '{\n  "file_id": "6c439283-7d0b-43b8-b203-d1e6a20db208",\n'
    '  "max_rows": 500\n}\n'
    "```\n\n"
    "The Polaris workers-comp claims register reveals a clear cluster of "
    "suspicious activity at the Riverside facility. Three claims filed in "
    "the same week of February 2024 share identical injury types.\n\n"
    "Flags: same-week filings; same shift; same injury type.\n\n"
    "Flags: (1) same-week filings cluster February 2024; (2) all night "
    "shift Riverside; (3) identical injury type (lumbar strain)."
)


@pytest.mark.asyncio
async def test_persist_surgery_strips_violation_patterns_end_to_end(
    isolated_db,
):
    """Fire _persist with the exact pattern the user reported, then
    read back the persisted MessageRow and confirm:

      1. No `file_id` / `folder_id` / `max_rows` UUIDs survived
      2. No tool-narration preamble survived
      3. Only ONE Flags line remains (the numbered one)
      4. The actual analytical content is preserved
    """
    from cyrenza.pipeline.stream import _persist

    conv = await _seed_minimal(isolated_db)

    message_id = str(uuid.uuid4())

    # _persist takes many kwargs but most can be defaulted/None.
    # We pass the violation-laced assistant_text and let surgery run.
    await _persist(
        db=isolated_db,
        auth=_make_fake_auth(tenant_id=conv.tenant_id, user_id=conv.user_id),
        request=_make_fake_request(workspace_id=conv.workspace_id),
        agent=_make_fake_agent(),
        conv=conv,
        message_id=message_id,
        user_message="Investigate Polaris claims register",
        assistant_text=SLOP,
        tool_calls=[],
        input_tokens=100,
        output_tokens=200,
        model_id="gpt-5.4",
    )
    await isolated_db.commit()

    # Read back the assistant message.
    stmt = select(MessageRow).where(
        MessageRow.id == message_id,
    )
    persisted = (await isolated_db.execute(stmt)).scalar_one_or_none()
    assert persisted is not None, "Assistant message should have been persisted"

    content = persisted.content

    # 1. UUIDs / tool-arg keys must NOT survive
    assert "file_id" not in content, (
        f"file_id leaked into persisted content:\n{content}"
    )
    assert "folder_id" not in content
    assert "max_rows" not in content
    assert "16bcdbd4" not in content  # the literal UUID
    assert "6c439283" not in content

    # 2. Tool-narration preambles must NOT survive
    assert "Reviewing the entire investigation file" not in content
    assert "Retrieving the claim file" not in content

    # 3. Only one Flags line — the prose version (the FIRST one).
    # Surgery flipped from keep-last to keep-first on 2026-05-11 to
    # match the live-stream guard; see test_visible_surgery for the
    # rationale.
    assert content.count("Flags:") == 1
    assert "Flags: same-week filings; same shift; same injury type." in content
    # The numbered rewrite should be gone
    assert "(1) same-week filings" not in content

    # 4. Substance preserved
    assert "Polaris workers-comp claims register" in content
    assert "Riverside facility" in content
    assert "February 2024" in content


@pytest.mark.asyncio
async def test_persist_clean_text_unchanged_end_to_end(isolated_db):
    """When the agent's response is already clean, _persist must not
    mutate it. This is the no-op contract: surgery is invisible to
    well-behaved outputs."""
    from cyrenza.pipeline.stream import _persist

    conv = await _seed_minimal(isolated_db)
    message_id = str(uuid.uuid4())

    clean = (
        "The Polaris credit position is well-collateralised. The term "
        "loan B carries 23% covenant headroom against the trailing "
        "twelve-month leverage covenant, which sits comfortably above "
        "our 20% threshold.\n\n"
        "Flags: customer concentration top-3 at 47%; sector-wide demand "
        "softness; upcoming refi window 2027."
    )

    await _persist(
        db=isolated_db,
        auth=_make_fake_auth(tenant_id=conv.tenant_id, user_id=conv.user_id),
        request=_make_fake_request(workspace_id=conv.workspace_id),
        agent=_make_fake_agent(),
        conv=conv,
        message_id=message_id,
        user_message="Credit analysis on Polaris",
        assistant_text=clean,
        tool_calls=[],
        input_tokens=50,
        output_tokens=100,
        model_id="claude-opus-4-6",
    )
    await isolated_db.commit()

    stmt = select(MessageRow).where(MessageRow.id == message_id)
    persisted = (await isolated_db.execute(stmt)).scalar_one()
    assert persisted.content.strip() == clean.strip()
