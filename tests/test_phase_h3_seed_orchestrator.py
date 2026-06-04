"""Phase H.3 (2026-05-16) — historical-seeding orchestrator tests.

Locks in:

  1. ``create_seed_job`` produces a pending FirmKnowledgeSeedJobRow.
  2. ``process_seed_job`` stages each file as a VaultFileRow with
     ``_seed_pending`` + ``_seed_job_id`` metadata, increments
     counters, lands in ``awaiting_approval``.
  3. Approval triggers chunking via PendingIngestionRow + flips
     ``_seed_pending`` off; status → approved.
  4. Rejection soft-deletes the staged vault rows; status → rejected.
  5. Per-file failures don't sink the batch (a bad file lands in
     files_failed; the rest stage).
  6. State-machine guards: can't approve a pending job, can't
     reject an approved job, etc.
  7. Source-kind / class validation at job-creation time.

We stub ``upload_bytes`` + ``ingest_vault_file`` so the tests don't
touch real storage / Weaviate.
"""
from __future__ import annotations

import io
import uuid
from unittest.mock import patch

import pytest
from sqlalchemy import select

from cyrenza.knowledge.policies import FirmKnowledgeClass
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

TENANT = "t-h3-seed"
USER = "u-h3-admin"
WORKSPACE = "ws-h3-seed"


async def _seed_tenant(db_session) -> None:
    db_session.add(TenantRow(id=TENANT, name="T", slug="t-h3-seed"))
    db_session.add(UserRow(
        id=USER, tenant_id=TENANT, email="admin@test.com",
        username="admin", role="admin", status="active",
    ))
    db_session.add(WorkspaceRow(
        id=WORKSPACE, tenant_id=TENANT, name="ws", slug="ws",
        description="", owner_id=USER,
    ))
    await db_session.flush()


def _staged(filename: str, body: bytes = b"sample memo body") -> StagedFile:
    """Build a StagedFile that will pass the magic-byte validator —
    we use .txt + plain text body."""
    return StagedFile(
        filename=filename, content_bytes=body, doc_type="txt",
    )


# ---------------------------------------------------------------------------
# create_seed_job.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_seed_job_produces_pending_row(db_session):
    await _seed_tenant(db_session)
    job = await create_seed_job(
        tenant_id=TENANT, workspace_id=WORKSPACE, created_by=USER,
        source_kind="zip", source_descriptor="legacy-memos.zip",
        session=db_session,
    )
    assert job.status == SeedJobStatus.PENDING
    assert job.firm_knowledge_class == FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value
    assert job.files_total == 0
    assert job.files_processed == 0
    assert job.files_failed == 0


@pytest.mark.asyncio
async def test_create_seed_job_rejects_unknown_source_kind(db_session):
    await _seed_tenant(db_session)
    with pytest.raises(ValueError):
        await create_seed_job(
            tenant_id=TENANT, workspace_id=WORKSPACE, created_by=USER,
            source_kind="not_a_real_kind", source_descriptor="x",
            session=db_session,
        )


@pytest.mark.asyncio
async def test_create_seed_job_rejects_unknown_class(db_session):
    await _seed_tenant(db_session)
    with pytest.raises(ValueError):
        await create_seed_job(
            tenant_id=TENANT, workspace_id=WORKSPACE, created_by=USER,
            source_kind="zip", source_descriptor="x",
            firm_knowledge_class="bogus_class",
            session=db_session,
        )


# ---------------------------------------------------------------------------
# process_seed_job — staging.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_process_seed_job_stages_files_without_pending_ingestion(
    db_session,
):
    """Every staged file lands as a VaultFileRow with the seed
    markers on metadata; NO PendingIngestionRow is created (chunking
    is gated behind approval)."""
    await _seed_tenant(db_session)
    job = await create_seed_job(
        tenant_id=TENANT, workspace_id=WORKSPACE, created_by=USER,
        source_kind="zip", source_descriptor="legacy-memos.zip",
        session=db_session,
    )

    async def _fake_upload(*args, **kwargs):
        return None

    with patch(
        "cyrenza.vault.storage.upload_bytes", _fake_upload,
    ):
        updated = await process_seed_job(
            job_id=job.id,
            files=[
                _staged("memo-1.txt"),
                _staged("memo-2.txt"),
                _staged("memo-3.txt"),
            ],
            session=db_session,
        )

    assert updated.status == SeedJobStatus.AWAITING_APPROVAL
    assert updated.files_total == 3
    assert updated.files_processed == 3
    assert updated.files_failed == 0

    # 3 VaultFileRows with the seed markers.
    rows = list(
        (await db_session.execute(
            select(VaultFileRow).where(VaultFileRow.tenant_id == TENANT)
        )).scalars().all()
    )
    assert len(rows) == 3
    for r in rows:
        meta = r.metadata_ or {}
        assert meta.get("_seed_job_id") == job.id
        assert meta.get("_seed_pending") is True
        assert meta.get("firm_knowledge_class") == "firm_authored_legacy"
        assert meta.get("source_connector") == "seed_job:zip"
        assert r.status == "ready"

    # CRUCIAL: NO PendingIngestionRows yet — chunking is gated.
    pending_rows = list(
        (await db_session.execute(
            select(PendingIngestionRow).where(
                PendingIngestionRow.tenant_id == TENANT,
            )
        )).scalars().all()
    )
    assert pending_rows == [], (
        "Chunking should NOT trigger until approval; found "
        f"{len(pending_rows)} PendingIngestionRows"
    )


@pytest.mark.asyncio
async def test_process_seed_job_continues_past_per_file_failure(db_session):
    """A bad file (failed magic-byte validation) shouldn't sink the
    batch. The good files stage; the bad file lands in files_failed
    + the error_summary."""
    await _seed_tenant(db_session)
    job = await create_seed_job(
        tenant_id=TENANT, workspace_id=WORKSPACE, created_by=USER,
        source_kind="zip", source_descriptor="mixed.zip",
        session=db_session,
    )

    async def _fake_upload(*args, **kwargs):
        return None

    # We stub validate_file_content so the second file fails the
    # validator while the others pass. Calls go in order so the
    # second call (i.e., second file) raises.
    call_count = [0]
    real_validate = None

    def _failing_validate(*args, **kwargs):
        call_count[0] += 1
        if call_count[0] == 2:
            raise ValueError("synthesised magic-byte failure")
        return None

    with patch(
        "cyrenza.vault.storage.upload_bytes", _fake_upload,
    ), patch(
        "cyrenza.knowledge.seed_orchestrator.validate_file_content",
        _failing_validate,
        create=True,
    ):
        # The orchestrator imports validate_file_content inside
        # _stage_one_file via the security module path; patching at
        # source ensures the import inside the function picks it up.
        with patch(
            "cyrenza.security.file_validation.validate_file_content",
            _failing_validate,
        ):
            updated = await process_seed_job(
                job_id=job.id,
                files=[
                    _staged("ok-1.txt"),
                    _staged("bad.txt"),
                    _staged("ok-3.txt"),
                ],
                session=db_session,
            )

    assert updated.status == SeedJobStatus.AWAITING_APPROVAL
    assert updated.files_total == 3
    assert updated.files_processed == 2
    assert updated.files_failed == 1
    assert updated.error_summary is not None
    assert "bad.txt" in updated.error_summary


@pytest.mark.asyncio
async def test_process_seed_job_rejects_wrong_status(db_session):
    """Approved jobs can't be re-staged — protects against double
    staging of the same files."""
    await _seed_tenant(db_session)
    job = await create_seed_job(
        tenant_id=TENANT, workspace_id=WORKSPACE, created_by=USER,
        source_kind="zip", source_descriptor="x",
        session=db_session,
    )
    job.status = SeedJobStatus.APPROVED
    await db_session.flush()
    with pytest.raises(ValueError, match="Cannot stage files"):
        await process_seed_job(
            job_id=job.id, files=[], session=db_session,
        )


# ---------------------------------------------------------------------------
# approve_seed_job.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_approve_seed_job_triggers_chunking_via_pending_ingestion(
    db_session,
):
    """Approval creates a PendingIngestionRow for every staged file
    + spawns the chunking task. The _seed_pending flag flips off."""
    await _seed_tenant(db_session)
    job = await create_seed_job(
        tenant_id=TENANT, workspace_id=WORKSPACE, created_by=USER,
        source_kind="zip", source_descriptor="x",
        session=db_session,
    )

    async def _fake_upload(*args, **kwargs):
        return None

    def _fake_spawn(name, coro):
        coro.close()

    with patch(
        "cyrenza.vault.storage.upload_bytes", _fake_upload,
    ), patch(
        "cyrenza.observability.task_manager.spawn", _fake_spawn,
    ):
        await process_seed_job(
            job_id=job.id,
            files=[_staged("a.txt"), _staged("b.txt")],
            session=db_session,
        )
        updated = await approve_seed_job(
            job_id=job.id, reviewed_by=USER, session=db_session,
            note="LGTM",
        )

    assert updated.status == SeedJobStatus.APPROVED
    assert updated.reviewed_by == USER
    assert updated.reviewed_at is not None
    assert "LGTM" in (updated.note or "")

    # Both files should now have a PendingIngestionRow.
    pending = list(
        (await db_session.execute(
            select(PendingIngestionRow).where(
                PendingIngestionRow.tenant_id == TENANT,
            )
        )).scalars().all()
    )
    assert len(pending) == 2

    # And _seed_pending should be gone from the VaultFileRows.
    rows = list(
        (await db_session.execute(
            select(VaultFileRow).where(VaultFileRow.tenant_id == TENANT)
        )).scalars().all()
    )
    for r in rows:
        meta = r.metadata_ or {}
        assert "_seed_pending" not in meta
        # firm_knowledge_class survives so the chunking task tags
        # the chunks correctly.
        assert meta.get("firm_knowledge_class") == "firm_authored_legacy"


@pytest.mark.asyncio
async def test_approve_seed_job_rejects_wrong_status(db_session):
    await _seed_tenant(db_session)
    job = await create_seed_job(
        tenant_id=TENANT, workspace_id=WORKSPACE, created_by=USER,
        source_kind="zip", source_descriptor="x",
        session=db_session,
    )
    # Job is in PENDING — must be AWAITING_APPROVAL to approve.
    with pytest.raises(ValueError, match="Cannot approve"):
        await approve_seed_job(
            job_id=job.id, reviewed_by=USER, session=db_session,
        )


# ---------------------------------------------------------------------------
# reject_seed_job.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_reject_seed_job_soft_deletes_staged_files(db_session):
    await _seed_tenant(db_session)
    job = await create_seed_job(
        tenant_id=TENANT, workspace_id=WORKSPACE, created_by=USER,
        source_kind="zip", source_descriptor="x",
        session=db_session,
    )

    async def _fake_upload(*args, **kwargs):
        return None

    with patch(
        "cyrenza.vault.storage.upload_bytes", _fake_upload,
    ):
        await process_seed_job(
            job_id=job.id,
            files=[_staged("legacy-a.txt"), _staged("legacy-b.txt")],
            session=db_session,
        )
        updated = await reject_seed_job(
            job_id=job.id, reviewed_by=USER,
            session=db_session, note="confidential leak risk",
        )

    assert updated.status == SeedJobStatus.REJECTED
    assert updated.reviewed_by == USER
    assert "confidential leak risk" in (updated.note or "")

    # All staged files soft-deleted.
    rows = list(
        (await db_session.execute(
            select(VaultFileRow).where(VaultFileRow.tenant_id == TENANT)
        )).scalars().all()
    )
    assert len(rows) == 2
    for r in rows:
        assert r.deleted_at is not None
        assert r.deleted_by == USER

    # And NO PendingIngestionRows — chunking was correctly gated.
    pending = list(
        (await db_session.execute(
            select(PendingIngestionRow).where(
                PendingIngestionRow.tenant_id == TENANT,
            )
        )).scalars().all()
    )
    assert pending == []


@pytest.mark.asyncio
async def test_reject_seed_job_rejects_wrong_status(db_session):
    await _seed_tenant(db_session)
    job = await create_seed_job(
        tenant_id=TENANT, workspace_id=WORKSPACE, created_by=USER,
        source_kind="zip", source_descriptor="x",
        session=db_session,
    )
    with pytest.raises(ValueError, match="Cannot reject"):
        await reject_seed_job(
            job_id=job.id, reviewed_by=USER, session=db_session,
        )


# ---------------------------------------------------------------------------
# Cross-tenant safety.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_approve_unknown_job_id_raises(db_session):
    await _seed_tenant(db_session)
    with pytest.raises(LookupError):
        await approve_seed_job(
            job_id=str(uuid.uuid4()), reviewed_by=USER, session=db_session,
        )
