"""Firm Intelligence corpus and memory tests.

Covers the retained product behavior:

Artifact → Knowledge
  * tenant settings read + default safe
  * quality classification
  * ingest (stub vector store) stores firm-generated chunks
  * retrieval applies the boost and respects discoverability

Correction → Memory
  * correction detector short-circuits without markers
  * correction detector parses a fenced JSON LLM reply
  * store_correction persists a user_correction memory
  * memory scope filtering in recall_for_system_prompt
  * remember tool refuses empty content / bad scope / too-long content
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.knowledge.ingest import (
    ArtifactIngestInput,
    ingest_artifact,
)
from cyrenza.knowledge.policies import (
    FirmKnowledgeQuality,
    classify_quality,
    get_tenant_settings,
)
from cyrenza.knowledge.retrieval import (
    FIRM_GENERATED_BOOST,
    _discoverable_for,
    firm_knowledge_search,
)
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
    TenantQuotaRow,
    TenantRow,
    UserRow,
)
from cyrenza.tools.base import ToolContext
from cyrenza.tools.remember import RememberTool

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


async def _enable_firm_knowledge(db_session, *, auto_index: bool = True):
    q = TenantQuotaRow(
        tenant_id=TENANT,
        firm_knowledge_auto_index=auto_index,
        firm_knowledge_retention_days=365,
        firm_knowledge_discoverable_by="tenant_wide",
    )
    db_session.add(q)
    await db_session.flush()
    return q


# ---------------------------------------------------------------
# Loop A — policies
# ---------------------------------------------------------------


def test_quality_classification_branches():
    assert classify_quality(had_user_edits=False, was_rejected=False) == FirmKnowledgeQuality.HIGH
    assert classify_quality(had_user_edits=True, was_rejected=False) == FirmKnowledgeQuality.MEDIUM
    assert classify_quality(had_user_edits=False, was_rejected=True) == FirmKnowledgeQuality.LOW
    # Rejection trumps edits.
    assert classify_quality(had_user_edits=True, was_rejected=True) == FirmKnowledgeQuality.LOW


@pytest.mark.asyncio
async def test_tenant_settings_fail_safe_to_defaults(db_session):
    """No tenant_quotas row uses the CRE product default."""
    settings = await get_tenant_settings(tenant_id="no-such-tenant", db=db_session)
    assert settings.auto_index is True
    assert settings.retention_days == 365
    assert settings.discoverable_by == "tenant_wide"
    assert settings.enabled is True


@pytest.mark.asyncio
async def test_tenant_settings_read_when_enabled(db_session):
    await _seed_tenant(db_session)
    await _enable_firm_knowledge(db_session, auto_index=True)
    settings = await get_tenant_settings(tenant_id=TENANT, db=db_session)
    assert settings.auto_index is True
    assert settings.enabled is True


# ---------------------------------------------------------------
# Loop A — ingest
# ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_ingest_no_op_when_feature_off(db_session):
    await _seed_tenant(db_session)
    await _enable_firm_knowledge(db_session, auto_index=False)
    result = await ingest_artifact(
        ArtifactIngestInput(
            artifact_id="a1", tenant_id=TENANT, user_id=USER,
            workspace_id=WORKSPACE, agent_id="cy-legal",
            title="Contract Review", content="Body body body.",
            artifact_type="contract_review", audience="client",
            format="docx",
        ),
        db=db_session,
    )
    assert result.indexed is False
    assert result.reason == "firm_knowledge_auto_index_off"


@pytest.mark.asyncio
async def test_ingest_empty_content_skipped(db_session):
    await _seed_tenant(db_session)
    await _enable_firm_knowledge(db_session, auto_index=True)
    result = await ingest_artifact(
        ArtifactIngestInput(
            artifact_id="a1", tenant_id=TENANT, user_id=USER,
            workspace_id=WORKSPACE, agent_id="cy-legal",
            title="Empty", content="   ",
            artifact_type="report", audience="client",
            format="docx",
        ),
        db=db_session,
    )
    assert result.indexed is False
    assert result.reason == "empty_content"


@pytest.mark.asyncio
async def test_ingest_stores_with_firm_metadata(db_session, monkeypatch):
    await _seed_tenant(db_session)
    await _enable_firm_knowledge(db_session, auto_index=True)

    # Stub embeddings + vector store.
    captured_chunks: list[dict] = []

    class _FakeStore:
        async def delete_by_source(self, *a, **kw):
            return None

        async def store(self, chunks, vectors, tenant_id):
            captured_chunks.extend(chunks)
            return len(chunks)

    async def _fake_embed_batch(texts):
        return [[0.0] * 4 for _ in texts]

    # Both helpers are imported inside the function body in ingest.py,
    # so we patch at the real source modules.
    monkeypatch.setattr(
        "cyrenza.rag.embeddings.async_embed_batch",
        AsyncMock(side_effect=_fake_embed_batch),
    )
    monkeypatch.setattr(
        "cyrenza.rag.vector_store.get_vector_store",
        AsyncMock(return_value=_FakeStore()),
    )

    result = await ingest_artifact(
        ArtifactIngestInput(
            artifact_id="a1", tenant_id=TENANT, user_id=USER,
            workspace_id=WORKSPACE, agent_id="cy-legal-contract-review",
            title="Contract Review v1", content="Term one. Term two. Term three.",
            artifact_type="contract_review", audience="client",
            format="docx",
        ),
        db=db_session,
    )
    assert result.indexed is True
    assert result.chunks > 0
    # Every captured chunk carries firm-knowledge tags.
    assert captured_chunks, "no chunks were sent to the store"
    for c in captured_chunks:
        assert c["source_type"] == "firm_generated"
        assert c["firm_knowledge_agent_id"] == "cy-legal-contract-review"
        assert c["firm_knowledge_creator_id"] == USER
        assert c["firm_knowledge_quality"] == "high"


# ---------------------------------------------------------------
# Loop A — retrieval
# ---------------------------------------------------------------


def test_discoverability_tenant_wide_allows_everyone():
    from cyrenza.knowledge.policies import FirmKnowledgeSettings
    s = FirmKnowledgeSettings(
        tenant_id=TENANT, auto_index=True, retention_days=365,
        discoverable_by="tenant_wide",
    )
    assert _discoverable_for(
        {"firm_knowledge_discoverable_by": "tenant_wide"},
        settings=s, caller_user_id="u-other", caller_workspace_id="ws-other",
    )


def test_discoverability_workspace_only_blocks_cross_workspace():
    from cyrenza.knowledge.policies import FirmKnowledgeSettings
    s = FirmKnowledgeSettings(
        tenant_id=TENANT, auto_index=True, retention_days=365,
        discoverable_by="workspace_only",
    )
    assert not _discoverable_for(
        {
            "firm_knowledge_discoverable_by": "workspace_only",
            "firm_knowledge_workspace_id": "ws-A",
        },
        settings=s, caller_user_id=USER, caller_workspace_id="ws-B",
    )
    assert _discoverable_for(
        {
            "firm_knowledge_discoverable_by": "workspace_only",
            "firm_knowledge_workspace_id": "ws-A",
        },
        settings=s, caller_user_id=USER, caller_workspace_id="ws-A",
    )


def test_discoverability_creator_only():
    from cyrenza.knowledge.policies import FirmKnowledgeSettings
    s = FirmKnowledgeSettings(
        tenant_id=TENANT, auto_index=True, retention_days=365,
        discoverable_by="creator_only",
    )
    assert _discoverable_for(
        {
            "firm_knowledge_discoverable_by": "creator_only",
            "firm_knowledge_creator_id": USER,
        },
        settings=s, caller_user_id=USER, caller_workspace_id="irrelevant",
    )
    assert not _discoverable_for(
        {
            "firm_knowledge_discoverable_by": "creator_only",
            "firm_knowledge_creator_id": USER,
        },
        settings=s, caller_user_id="u-other", caller_workspace_id="irrelevant",
    )


@pytest.mark.asyncio
async def test_firm_knowledge_search_applies_boost(db_session, monkeypatch):
    await _seed_tenant(db_session)
    await _enable_firm_knowledge(db_session, auto_index=True)

    # Two hits: one firm, one vault. Firm hit starts lower; boost should rank it up.
    raw_hits = [
        {
            "content": "vault hit", "score": 0.80, "source_id": "f-1",
            "source_type": "",
            "firm_knowledge_discoverable_by": "",
            "firm_knowledge_workspace_id": "",
            "firm_knowledge_creator_id": "",
        },
        {
            "content": "firm hit", "score": 0.70, "source_id": "artifact:a1",
            "source_type": "firm_generated",
            "firm_knowledge_discoverable_by": "tenant_wide",
            "firm_knowledge_workspace_id": WORKSPACE,
            "firm_knowledge_creator_id": USER,
        },
    ]

    class _FakeStore:
        async def search(self, **kwargs):
            return list(raw_hits)

    monkeypatch.setattr(
        "cyrenza.rag.vector_store.get_vector_store",
        AsyncMock(return_value=_FakeStore()),
    )

    results = await firm_knowledge_search(
        query_vector=[0.0] * 4, query_text="clause",
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        top_k=5, db=db_session,
    )
    assert results, "no results returned"
    # Firm hit should now rank first because 0.70 * 1.25 = 0.875 > 0.80.
    assert results[0]["content"] == "firm hit"
    assert results[0]["boost_applied"] is True
    assert results[0]["score"] == pytest.approx(0.70 * FIRM_GENERATED_BOOST)


# ---------------------------------------------------------------
# Correction detector
# ---------------------------------------------------------------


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
        ' "correct_fact": "FY ends March 31", '
        '"scope": "tenant", "confidence": 0.95}\n'
        "```"
    )
    detection = _parse_classifier_output(raw)
    assert detection.is_correction is True
    assert detection.correct_fact == "FY ends March 31"
    assert detection.scope == "tenant"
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
        ' "correct_fact": "actually Y", '
        '"scope": "workspace", "confidence": 0.8}\n'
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
    assert detection.scope == "workspace"


# ---------------------------------------------------------------
# Loop C — memory scope in recall
# ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_recall_for_system_prompt_respects_scope(db_session, monkeypatch):
    """Seed three memories (conversation, workspace, tenant) and assert
    recall_for_system_prompt only surfaces the scope-matching ones."""
    await _seed_tenant(db_session)
    conv_a = "conv-aaaa"

    db_session.add_all([
        MemoryRow(
            id="m-conv", tenant_id=TENANT, user_id=USER,
            workspace_id=WORKSPACE, conversation_id=conv_a,
            content="conversation scoped",
            memory_type="fact", importance=0.8,
            scope="conversation", trigger="remember_tool",
        ),
        MemoryRow(
            id="m-ws", tenant_id=TENANT, user_id=USER,
            workspace_id=WORKSPACE, conversation_id=None,
            content="workspace scoped",
            memory_type="fact", importance=0.8,
            scope="workspace", trigger="extraction",
        ),
        MemoryRow(
            id="m-tenant", tenant_id=TENANT, user_id=USER,
            workspace_id="other-ws", conversation_id=None,
            content="tenant scoped",
            memory_type="fact", importance=0.8,
            scope="tenant", trigger="remember_tool",
        ),
    ])
    await db_session.commit()

    # Patch recall_memories to just return everything we seeded (bypass
    # Weaviate). The scope filter is what we're exercising.
    from sqlalchemy import select as _sel
    all_rows = (await db_session.execute(_sel(MemoryRow))).scalars().all()
    monkeypatch.setattr(
        "cyrenza.memory.recall.recall_memories",
        AsyncMock(return_value=list(all_rows)),
    )

    # Case 1: same workspace, same conversation → all three visible.
    block = await recall_for_system_prompt(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        conversation_id=conv_a, query="scoped", db=db_session,
        top_n=10,
    )
    assert "conversation scoped" in block
    assert "workspace scoped" in block
    assert "tenant scoped" in block

    # Case 2: different workspace → conversation + workspace hidden,
    # tenant stays.
    block = await recall_for_system_prompt(
        tenant_id=TENANT, user_id=USER, workspace_id="other-ws",
        conversation_id="different-conv", query="scoped", db=db_session,
        top_n=10,
    )
    assert "conversation scoped" not in block
    assert "workspace scoped" not in block
    assert "tenant scoped" in block


# ---------------------------------------------------------------
# Loop C — store_correction + vocab constants
# ---------------------------------------------------------------


def test_memory_vocab_constants():
    # Phase D added "consultation" scope — agent-to-agent consultation
    # memories are exempt from dedup + consolidation because two agents
    # consulting twice on the same topic is a valuable signal, not noise.
    assert MEMORY_SCOPES == (
        "conversation", "workspace", "tenant", "consultation",
    )
    assert "user_correction" in MEMORY_TRIGGERS
    assert "remember_tool" in MEMORY_TRIGGERS


@pytest.mark.asyncio
async def test_store_correction_skipped_on_low_confidence(db_session, monkeypatch):
    await _seed_tenant(db_session)
    monkeypatch.setattr(
        "cyrenza.rag.embeddings.async_embed_text",
        AsyncMock(return_value=[0.0] * 4),
    )
    class _FakeStore:
        async def store_memory_vector(self, **kw):
            return None
    monkeypatch.setattr(
        "cyrenza.rag.vector_store.get_vector_store",
        AsyncMock(return_value=_FakeStore()),
    )

    detection = CorrectionDetection(
        is_correction=True, correct_fact="FY ends March 31.",
        scope="tenant", confidence=0.1,
    )
    memory_id = await store_correction(
        detection=detection, tenant_id=TENANT, user_id=USER,
        workspace_id=WORKSPACE, conversation_id=None, agent_id="cy-x",
        db=db_session,
    )
    assert memory_id is None


@pytest.mark.asyncio
async def test_store_correction_happy_path(db_session, monkeypatch):
    await _seed_tenant(db_session)

    monkeypatch.setattr(
        "cyrenza.rag.embeddings.async_embed_text",
        AsyncMock(return_value=[0.0] * 4),
    )
    class _FakeStore:
        async def store_memory_vector(self, **kw):
            return None
    monkeypatch.setattr(
        "cyrenza.rag.vector_store.get_vector_store",
        AsyncMock(return_value=_FakeStore()),
    )

    detection = CorrectionDetection(
        is_correction=True, correct_fact="Fiscal year ends March 31.",
        scope="tenant", confidence=0.9,
    )
    # PR2.B2 — non-admin tenant-scope corrections get downgraded
    # to workspace. Pass user_role="admin" to keep the legacy
    # tenant-scope assertion below valid.
    memory_id = await store_correction(
        detection=detection, tenant_id=TENANT, user_id=USER,
        workspace_id=WORKSPACE, conversation_id=None, agent_id="cy-x",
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
    assert row.scope == "tenant"
    assert row.trigger == "user_correction"
    assert row.auto_generated is True
    assert row.importance == pytest.approx(0.9)


# ---------------------------------------------------------------
# Loop C — remember tool
# ---------------------------------------------------------------


def _ctx(db_session):
    return ToolContext(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        db=db_session, redis=None, conversation_id="c-x",
    )


@pytest.mark.asyncio
async def test_remember_tool_requires_content_and_reason(db_session, monkeypatch):
    await _seed_tenant(db_session)
    monkeypatch.setattr(
        "cyrenza.tools.tool_audit.record_invocation",
        AsyncMock(return_value=None),
    )
    tool = RememberTool()

    assert tool.name == "remember"
    r = await tool.execute({"content": "", "reason": ""}, _ctx(db_session))
    assert r.is_error
    assert "content" in r.error_message.lower()

    r = await tool.execute({"content": "ok", "reason": ""}, _ctx(db_session))
    assert r.is_error
    assert "reason" in r.error_message.lower()


@pytest.mark.asyncio
async def test_remember_tool_rejects_bad_scope(db_session, monkeypatch):
    await _seed_tenant(db_session)
    monkeypatch.setattr(
        "cyrenza.tools.tool_audit.record_invocation",
        AsyncMock(return_value=None),
    )
    tool = RememberTool()
    r = await tool.execute(
        {"content": "fact", "reason": "because", "scope": "galaxy"},
        _ctx(db_session),
    )
    assert r.is_error
    assert "scope" in r.error_message.lower()


@pytest.mark.asyncio
async def test_remember_tool_persists(db_session, monkeypatch):
    await _seed_tenant(db_session)
    monkeypatch.setattr(
        "cyrenza.tools.tool_audit.record_invocation",
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(
        "cyrenza.rag.embeddings.async_embed_text",
        AsyncMock(return_value=[0.0] * 4),
    )
    class _FakeStore:
        async def store_memory_vector(self, **kw):
            return None
    monkeypatch.setattr(
        "cyrenza.rag.vector_store.get_vector_store",
        AsyncMock(return_value=_FakeStore()),
    )

    tool = RememberTool()
    r = await tool.execute(
        {
            "content": "User confirmed Q3 is their busy season.",
            "reason": "repeated mentions across three conversations.",
            "scope": "workspace",
            "importance": 0.8,
        },
        _ctx(db_session),
    )
    assert not r.is_error, r.error_message
    assert r.data["memory_id"]
    assert r.data["scope"] == "workspace"

    from sqlalchemy import select as _sel
    row = (await db_session.execute(
        _sel(MemoryRow).where(MemoryRow.id == r.data["memory_id"]),
    )).scalar_one()
    assert row.trigger == "remember_tool"
    assert row.auto_generated is False   # tool-initiated is explicit
    assert row.scope == "workspace"
