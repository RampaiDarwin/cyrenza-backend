"""Explicit correction detection, memory scope and persistence tests."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.memory.correction_detector import (
    CorrectionDetection,
    _has_correction_markers,
    _parse_classifier_output,
    detect_correction,
)
from cyrenza.memory.recall import recall_for_system_prompt
from cyrenza.memory.store import MEMORY_SCOPES, MEMORY_TRIGGERS, store_correction
from cyrenza.models import (
    MemoryRow,
    TenantRow,
    UserRow,
)

# ---------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------


TENANT = "t-t8"
USER = "u-t8"
WORKSPACE = "ws-t8"


async def _seed_tenant(db_session):
    t = TenantRow(id=TENANT, name="T8 Tenant", slug="t8-tenant")
    u = UserRow(
        id=USER, tenant_id=TENANT, email="u@t8.test",
        username="u-t8", role="user", status="active",
    )
    db_session.add(t)
    db_session.add(u)
    await db_session.flush()
    return t, u




def test_correction_markers_detected():
    assert _has_correction_markers("No, actually the FY ends March 31")
    assert _has_correction_markers("That's not right — it's $8.2M")
    assert _has_correction_markers("The correct figure is 12.3%")
    assert not _has_correction_markers("Thanks, ship it")
    assert not _has_correction_markers("Looks good to me.")


@pytest.mark.asyncio
async def test_detect_correction_short_circuits_without_markers():
    """Messages lacking any correction surface marker never reach the
    LLM — the regex pre-check is the only cost brake now that the
    feature is always on."""
    result = await detect_correction(
        user_message="Great, please proceed.",
        assistant_previous="Here is my analysis.",
    )
    assert not result.is_correction


def test_parse_classifier_output_handles_positive():
    raw = (
        "```json\n"
        '{"is_correction": true, "wrong_statement": "FY ends Dec 31",'
        ' "correct_fact": "FY ends March 31", "confidence": 0.95}\n'
        "```"
    )
    detection = _parse_classifier_output(raw)
    assert detection.is_correction is True
    assert detection.correct_fact == "FY ends March 31"
    assert detection.scope == "conversation"
    assert detection.confidence == pytest.approx(0.95)


def test_parse_classifier_output_handles_negative():
    raw = '```json\n{"is_correction": false}\n```'
    detection = _parse_classifier_output(raw)
    assert not detection.is_correction


def test_parse_classifier_output_tolerates_garbage():
    detection = _parse_classifier_output("this is not json at all")
    assert not detection.is_correction


@pytest.mark.asyncio
async def test_detect_correction_full_path():
    fake_reply = (
        "```json\n"
        '{"is_correction": true, "wrong_statement": "X",'
        ' "correct_fact": "actually Y", "confidence": 0.8}\n'
        "```"
    )
    with patch(
        "cyrenza.memory.correction_detector._call_classifier",
        new=AsyncMock(return_value=fake_reply),
    ):
        detection = await detect_correction(
            user_message="No, that's wrong — actually Y.",
            assistant_previous="The answer is X.",
        )
    assert detection.is_correction
    assert detection.correct_fact == "actually Y"
    assert detection.scope == "conversation"


# ---------------------------------------------------------------
# Loop C — memory scope in recall
# ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_recall_for_system_prompt_respects_scope(db_session, monkeypatch):
    """Only the current professional's current conversation is recalled."""
    await _seed_tenant(db_session)
    conv_a = "conv-aaaa"

    db_session.add_all([
        MemoryRow(
            id="m-conv", tenant_id=TENANT, user_id=USER,
            workspace_id=WORKSPACE, conversation_id=conv_a,
            content="conversation scoped",
            memory_type="user_correction", importance=0.8,
            scope="conversation", trigger="user_correction",
        ),
        MemoryRow(
            id="m-other-conv", tenant_id=TENANT, user_id=USER,
            workspace_id=WORKSPACE, conversation_id="conv-bbbb",
            content="other conversation scoped",
            memory_type="user_correction", importance=0.8,
            scope="conversation", trigger="user_correction",
        ),
    ])
    await db_session.commit()

    # Same conversation returns only its correction.
    block = await recall_for_system_prompt(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        conversation_id=conv_a, query="scoped", db=db_session,
        top_n=10,
    )
    assert "conversation scoped" in block
    assert "other conversation scoped" not in block

    # A different conversation returns neither correction.
    block = await recall_for_system_prompt(
        tenant_id=TENANT, user_id=USER, workspace_id="other-ws",
        conversation_id="different-conv", query="scoped", db=db_session,
        top_n=10,
    )
    assert "conversation scoped" not in block
    assert "other conversation scoped" not in block


# ---------------------------------------------------------------
# Loop C — store_correction + vocab constants
# ---------------------------------------------------------------


def test_memory_vocab_constants():
    assert MEMORY_SCOPES == ("conversation",)
    assert MEMORY_TRIGGERS == ("user_correction",)


@pytest.mark.asyncio
async def test_store_correction_skipped_on_low_confidence(db_session, monkeypatch):
    await _seed_tenant(db_session)

    detection = CorrectionDetection(
        is_correction=True, correct_fact="FY ends March 31.",
        scope="tenant", confidence=0.1,
    )
    memory_id = await store_correction(
        detection=detection, tenant_id=TENANT, user_id=USER,
        workspace_id=WORKSPACE, conversation_id="conv-low", agent_id="cy-x",
        db=db_session,
    )
    assert memory_id is None


@pytest.mark.asyncio
async def test_store_correction_happy_path(db_session, monkeypatch):
    await _seed_tenant(db_session)
    from cyrenza.models import ConversationRow, WorkspaceRow
    db_session.add(WorkspaceRow(id=WORKSPACE,tenant_id=TENANT,owner_id=USER,name="Controlled",slug="controlled-memory"))
    await db_session.flush()
    db_session.add(ConversationRow(id="conv-store",tenant_id=TENANT,workspace_id=WORKSPACE,user_id=USER,title="Controlled"))
    await db_session.flush()

    detection = CorrectionDetection(
        is_correction=True, correct_fact="Fiscal year ends March 31.",
        scope="user", confidence=0.9,
    )
    memory_id = await store_correction(
        detection=detection, tenant_id=TENANT, user_id=USER,
        workspace_id=WORKSPACE, conversation_id="conv-store", agent_id="cy-x",
        user_role="admin",
        db=db_session,
    )
    assert memory_id is not None
    # Verify the row made it into the DB with correct vocab.
    from sqlalchemy import select as _sel
    row = (await db_session.execute(
        _sel(MemoryRow).where(MemoryRow.id == memory_id),
    )).scalar_one()
    assert row.memory_type == "user_correction"
    assert row.scope == "conversation"
    assert row.trigger == "user_correction"
    assert row.auto_generated is True
    assert row.importance == pytest.approx(0.9)
