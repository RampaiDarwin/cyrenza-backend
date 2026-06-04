"""Phase H verification (2026-05-16) — end-to-end bellwether scenario.

Closes Phase H with the integration scenarios the plan called for:

  1. **Seed → approve → cite loop**: tenant uploads zip of legacy
     memos via seed endpoint → admin approves → memos are tagged
     ``firm_authored_legacy`` and visible to firm_knowledge_search
     under ``mode='all_firm'`` (the broadened H.1 default).
  2. **Reject path**: tenant uploads → admin rejects → memos
     soft-deleted, zero embedding cost paid, never visible to
     retrieval.
  3. **Cross-source bellwether**: a mixed corpus (vault uploads +
     Cyrenza artifacts + connector syncs + seed-job legacy)
     surfaces through ``firm_knowledge_corpus_search`` with the
     right source-type badges + per-class counts.
  4. **Per-connector tag flow**: stub email + drive + chat
     connectors stage files via the H.5 base classes; chunks
     land with the expected ``firm_knowledge_class``.

This module exercises the H.1 + H.2 + H.3 + H.4 + H.5 pieces
together — proving the durable-moat story is operationally complete.
"""
from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from unittest.mock import patch

import pytest
from sqlalchemy import select

from cyrenza.connectors.base import ConnectorContext, SyncOptions
from cyrenza.connectors.chat._chat_base import (
    ChatConnectorBase,
    NormalisedChatMessage,
)
from cyrenza.connectors.drive._file_base import (
    FileConnectorBase,
    NormalisedFile,
)
from cyrenza.connectors.email._email_base import (
    EmailConnectorBase,
    NormalisedMessage,
)
from cyrenza.knowledge.corpus_aggregator import (
    firm_knowledge_corpus_search,
)
from cyrenza.knowledge.policies import (
    FIRM_GENERATED_SOURCE_TYPE,
    FIRM_WORK_CLASSES,
    FirmKnowledgeClass,
    ProvenanceSource,
)
from cyrenza.knowledge.seed_orchestrator import (
    SeedJobStatus,
    StagedFile,
    approve_seed_job,
    create_seed_job,
    process_seed_job,
    reject_seed_job,
)
from cyrenza.models import (
    FirmKnowledgeSeedJobRow,
    PendingIngestionRow,
    TenantRow,
    UserRow,
    VaultFileRow,
    WorkspaceRow,
)

TENANT = "t-h-verify"
ADMIN = "u-h-verify-admin"
WORKSPACE = "ws-h-verify"


async def _seed_tenant(db_session) -> None:
    db_session.add(TenantRow(id=TENANT, name="T", slug="t-h-verify"))
    db_session.add(UserRow(
        id=ADMIN, tenant_id=TENANT, email="admin@cyrenza.com",
        username="admin", role="admin", status="active",
    ))
    db_session.add(WorkspaceRow(
        id=WORKSPACE, tenant_id=TENANT, name="ws",
        slug="ws", description="", owner_id=ADMIN,
    ))
    await db_session.flush()


# ---------------------------------------------------------------------------
# Seed → approve → cite loop.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_seed_approve_loop_makes_legacy_memos_visible_to_firm_search(
    db_session,
):
    """Bellwether scenario from the plan: tenant uploads 5 legacy
    memos via the seed endpoint, admin approves, every memo is now
    visible to firm_knowledge_search as ``firm_authored_legacy`` so
    Verification-Before-Denial can find them."""
    await _seed_tenant(db_session)

    job = await create_seed_job(
        tenant_id=TENANT, workspace_id=WORKSPACE, created_by=ADMIN,
        source_kind="zip", source_descriptor="firm-archive-2018-2026.zip",
        firm_knowledge_class=FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value,
        session=db_session,
    )

    # Stage 5 memos.
    legacy_memos = [
        StagedFile(
            filename=f"memo-{i}-cap-table-allocation.txt",
            content_bytes=f"Memo {i}: cap-table allocation framework body".encode(),
            doc_type="txt",
        )
        for i in range(1, 6)
    ]

    async def _fake_upload(*args, **kwargs):
        return None

    spawned_pending_ids: list[str] = []

    def _fake_spawn(name, coro):
        # Capture the pending_id from the task name so we can
        # verify ingest was queued for each staged file.
        if name.startswith("seed_ingest:"):
            spawned_pending_ids.append(name.split(":", 1)[1])
        coro.close()

    with patch(
        "cyrenza.vault.storage.upload_bytes", _fake_upload,
    ), patch(
        "cyrenza.observability.task_manager.spawn", _fake_spawn,
    ):
        # Phase 1: stage.
        staged_job = await process_seed_job(
            job_id=job.id, files=legacy_memos, session=db_session,
        )
        assert staged_job.status == SeedJobStatus.AWAITING_APPROVAL
        assert staged_job.files_total == 5
        assert staged_job.files_processed == 5
        assert staged_job.files_failed == 0

        # Discoverability gate: pre-approval there's NO
        # PendingIngestionRow for the staged files; chunks don't
        # exist yet so firm_knowledge_search returns nothing for
        # them. This is the H.3 invariant.
        pending = list(
            (await db_session.execute(
                select(PendingIngestionRow).where(
                    PendingIngestionRow.tenant_id == TENANT,
                )
            )).scalars().all()
        )
        assert pending == [], (
            "Pre-approval there must be ZERO PendingIngestionRows "
            "— chunking is gated behind admin approval"
        )

        # Phase 2: admin approves.
        approved = await approve_seed_job(
            job_id=job.id, reviewed_by=ADMIN, session=db_session,
            note="Reviewed; ready to seed firm knowledge base.",
        )
        assert approved.status == SeedJobStatus.APPROVED
        assert approved.reviewed_by == ADMIN

    # Post-approval: every staged file has a PendingIngestionRow
    # queued for chunking.
    pending_after = list(
        (await db_session.execute(
            select(PendingIngestionRow).where(
                PendingIngestionRow.tenant_id == TENANT,
            )
        )).scalars().all()
    )
    assert len(pending_after) == 5, (
        "Approval should have queued 5 PendingIngestionRows "
        "for chunking"
    )

    # Every staged VaultFileRow carries the firm_authored_legacy
    # tag on its metadata (so when chunking runs, the chunks land
    # in Weaviate with the right class for firm_knowledge_search
    # to find them via FIRM_WORK_CLASSES gate).
    vault_rows = list(
        (await db_session.execute(
            select(VaultFileRow).where(VaultFileRow.tenant_id == TENANT)
        )).scalars().all()
    )
    assert len(vault_rows) == 5
    for vr in vault_rows:
        meta = vr.metadata_ or {}
        assert meta.get("firm_knowledge_class") == (
            FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value
        )
        assert "_seed_pending" not in meta, (
            "_seed_pending should be cleared on approval"
        )

    # AND the class IS in the FIRM_WORK_CLASSES set, so
    # firm_knowledge_search(mode='all_firm') would accept it as
    # firm work for Verification-Before-Denial.
    assert (
        FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value in FIRM_WORK_CLASSES
    )


@pytest.mark.asyncio
async def test_seed_reject_loop_soft_deletes_with_zero_embedding_cost(
    db_session,
):
    """Reject path: admin rejects the seed job, every staged file
    is soft-deleted, NO chunking is triggered."""
    await _seed_tenant(db_session)
    job = await create_seed_job(
        tenant_id=TENANT, workspace_id=WORKSPACE, created_by=ADMIN,
        source_kind="zip",
        source_descriptor="contains-confidential-leak.zip",
        session=db_session,
    )

    async def _fake_upload(*args, **kwargs):
        return None

    with patch(
        "cyrenza.vault.storage.upload_bytes", _fake_upload,
    ):
        await process_seed_job(
            job_id=job.id,
            files=[
                StagedFile(filename="a.txt", content_bytes=b"x", doc_type="txt"),
                StagedFile(filename="b.txt", content_bytes=b"y", doc_type="txt"),
            ],
            session=db_session,
        )
        rejected = await reject_seed_job(
            job_id=job.id, reviewed_by=ADMIN,
            session=db_session,
            note="Contains client-confidential material; do not seed.",
        )

    assert rejected.status == SeedJobStatus.REJECTED

    # Every staged file soft-deleted.
    vault_rows = list(
        (await db_session.execute(
            select(VaultFileRow).where(VaultFileRow.tenant_id == TENANT)
        )).scalars().all()
    )
    assert len(vault_rows) == 2
    for vr in vault_rows:
        assert vr.deleted_at is not None
        assert vr.deleted_by == ADMIN

    # And NO PendingIngestionRow — zero embedding cost paid.
    pending = list(
        (await db_session.execute(
            select(PendingIngestionRow).where(
                PendingIngestionRow.tenant_id == TENANT,
            )
        )).scalars().all()
    )
    assert pending == []


# ---------------------------------------------------------------------------
# Cross-source bellwether — corpus_aggregator surfaces mixed corpus.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_corpus_aggregator_surfaces_mixed_source_corpus_with_badges():
    """A mixed corpus (vault uploads + Cyrenza artifacts + connector
    syncs + seeded legacy) surfaces through the H.4 aggregator with
    the right source-type badges + per-class counts."""

    # Each hit has the right provenance_source + firm_knowledge_class
    # tags so the aggregator can derive the source-type badge.
    raw_hits = [
        # Cyrenza-generated artifact (highest boost).
        {
            "source_id": "art-1", "source_name": "Q3 memo.docx",
            "content": "...", "score": 0.9, "chunk_id": "c1",
            "provenance_source": ProvenanceSource.CYRENZA_ARTIFACT.value,
            "firm_knowledge_class": FirmKnowledgeClass.FIRM_GENERATED.value,
            "source_type": FIRM_GENERATED_SOURCE_TYPE,
        },
        # Connector-synced firm-authored email (firm_authored_legacy).
        {
            "source_id": "em-1", "source_name": "Re_ deal status.txt",
            "content": "...", "score": 0.8, "chunk_id": "c2",
            "provenance_source": ProvenanceSource.CONNECTOR_SYNC.value,
            "firm_knowledge_class": (
                FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value
            ),
            "source_type": "",
        },
        # Connector-synced counterparty email (firm_received — not
        # firm work, surfaces in corpus but no boost).
        {
            "source_id": "em-2", "source_name": "redline-draft.txt",
            "content": "...", "score": 0.7, "chunk_id": "c3",
            "provenance_source": ProvenanceSource.CONNECTOR_SYNC.value,
            "firm_knowledge_class": (
                FirmKnowledgeClass.FIRM_RECEIVED.value
            ),
            "source_type": "",
        },
        # Plain vault upload (firm_authored_legacy after seeding).
        {
            "source_id": "vu-1", "source_name": "memo-2024.pdf",
            "content": "...", "score": 0.65, "chunk_id": "c4",
            "provenance_source": ProvenanceSource.USER_UPLOAD.value,
            "firm_knowledge_class": (
                FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value
            ),
            "source_type": "",
        },
    ]

    async def _fake_search(*args, **kwargs):
        # Decorate with the boost flag the real path would produce.
        out = []
        for h in raw_hits:
            d = dict(h)
            if h["firm_knowledge_class"] in FIRM_WORK_CLASSES:
                d["boost_applied"] = True
            else:
                d["boost_applied"] = False
            out.append(d)
        return out

    class _Settings:
        enabled = True
        discoverability_default = "tenant_wide"
        discoverable_by = "tenant_wide"

    async def _fake_settings(*args, **kwargs):
        return _Settings()

    async def _fake_get_store():
        return _FakeStore(_fake_search)

    with patch(
        "cyrenza.rag.vector_store.get_vector_store", _fake_get_store,
    ), patch(
        "cyrenza.knowledge.retrieval.get_tenant_settings", _fake_settings,
    ):
        result = await firm_knowledge_corpus_search(
            query_vector=[0.0] * 8, query_text="Project Atlas",
            tenant_id=TENANT, user_id=ADMIN, workspace_id=WORKSPACE,
            top_k=10, db=None,
        )

    assert result.total_hits == 4
    # Every badge represented in the source mix.
    assert result.counts_by_badge == {
        "cyrenza_artifact": 1,
        "connector_sync": 2,
        "vault_user_upload": 1,
    }
    # All 4 source_ids surface (exact ranking depends on the boost
    # weights — firm-work classes get 1.25× / 1.10× which can shuffle
    # the original score order; we just verify presence).
    source_ids = {h.source_id for h in result.hits}
    assert source_ids == {"art-1", "em-1", "em-2", "vu-1"}
    # Top hit MUST be a firm-work-class chunk (the boost works).
    assert result.hits[0].firm_knowledge_class in (
        FirmKnowledgeClass.FIRM_GENERATED.value,
        FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value,
    )


class _FakeStore:
    def __init__(self, search_fn):
        self._search_fn = search_fn

    async def search(self, *args, **kwargs):
        return await self._search_fn(*args, **kwargs)


# ---------------------------------------------------------------------------
# Per-connector tag flow — emails / files / chat all stage with the
# right firm_knowledge_class.
# ---------------------------------------------------------------------------


class _OneMessageEmailConnector(EmailConnectorBase):
    @property
    def connector_type(self): return "stub_email_verify"
    @property
    def display_name(self): return "x"
    @property
    def auth_method(self): return "api_key"
    async def authenticate(self, c, x): return True
    async def test_connection(self, x):
        from cyrenza.connectors.base import ConnectionStatus
        return ConnectionStatus(connected=True)
    async def list_resources(self, x): return []
    async def _authenticated_user_email(self, ctx):
        return "partner@cyrenza.com"
    async def _fetch_messages(self, ctx, *, since=None, resource_ids=None):
        yield NormalisedMessage(
            message_id="m1", thread_id=None,
            subject="Outbound", from_addr="partner@cyrenza.com",
            to_addrs=["client@external.co"], cc_addrs=[],
            sent_at_iso="2026-05-16", body_text="body",
        )


class _OneFileDriveConnector(FileConnectorBase):
    @property
    def connector_type(self): return "stub_drive_verify"
    @property
    def display_name(self): return "x"
    @property
    def auth_method(self): return "api_key"
    async def authenticate(self, c, x): return True
    async def test_connection(self, x):
        from cyrenza.connectors.base import ConnectionStatus
        return ConnectionStatus(connected=True)
    async def list_resources(self, x): return []
    async def _authenticated_user_email(self, ctx):
        return "partner@cyrenza.com"
    async def _fetch_files(self, ctx, *, since=None, resource_ids=None):
        yield NormalisedFile(
            file_id="f1", name="firm-memo.pdf",
            mime_type="application/pdf", content_bytes=b"%PDF",
            owner_email="partner@cyrenza.com",
        )


class _OneChatConnector(ChatConnectorBase):
    @property
    def connector_type(self): return "stub_chat_verify"
    @property
    def display_name(self): return "x"
    @property
    def auth_method(self): return "api_key"
    async def authenticate(self, c, x): return True
    async def test_connection(self, x):
        from cyrenza.connectors.base import ConnectionStatus
        return ConnectionStatus(connected=True)
    async def list_resources(self, x): return []
    async def _authenticated_user_email(self, ctx):
        return "partner@cyrenza.com"
    async def _fetch_messages(self, ctx, *, since=None, resource_ids=None):
        yield NormalisedChatMessage(
            message_id="m1", channel_id="C",
            channel_name="firm-internal",
            thread_id=None, author_id="U1", author_name="Hannah",
            author_email="hannah@cyrenza.com",
            is_bot=False, is_guest=False,
            text="hi", sent_at_iso="2026-05-16",
        )


@pytest.mark.asyncio
async def test_per_connector_tag_flow_each_kind_tags_firm_authored_legacy():
    """Bellwether: a partner's own email + own drive file + own chat
    message all classify as firm_authored_legacy — the per-connector
    classification routes them to the right Phase H class so a single
    sync from any of the three connector kinds builds firm-work
    corpus."""
    ctx = ConnectorContext(
        tenant_id="t", workspace_id="w", user_id="u",
        db=None, redis=None,
    )
    captured: dict[str, str] = {}

    async def _fake_store_and_ingest(**kwargs):
        captured[kwargs["filename"][:30]] = kwargs["firm_knowledge_class"]
        return "f"

    with patch(
        "cyrenza.vault.ingestion_task.store_and_ingest",
        _fake_store_and_ingest,
    ):
        await _OneMessageEmailConnector().sync(ctx, SyncOptions())
        await _OneFileDriveConnector().sync(ctx, SyncOptions())
        await _OneChatConnector().sync(ctx, SyncOptions())

    # All three captured calls tagged firm_authored_legacy.
    assert len(captured) == 3
    for fn, cls in captured.items():
        assert cls == FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value, (
            f"connector tagged {fn!r} as {cls!r}, expected firm_authored_legacy"
        )
