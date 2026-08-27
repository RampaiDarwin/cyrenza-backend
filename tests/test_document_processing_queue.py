"""Document production runs survive duplicate scheduling and worker exits."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest


async def _seed(test_client, *, suffix: str):
    from cyrenza.models import DealDocumentRow, DealRow, PropertyRow, VaultFileRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        property_row = PropertyRow(
            id=f"property-queue-{suffix}",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Queue Property",
            asset_class="office",
            currency="USD",
            created_by_user_id="test-user-123",
        )
        deal = DealRow(
            id=f"deal-queue-{suffix}",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            name="Queue Deal",
            deal_type="acquisition",
            currency="USD",
            created_by_user_id="test-user-123",
        )
        file_row = VaultFileRow(
            id=f"file-queue-{suffix}",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="lease.pdf",
            document_type="pdf",
            size_bytes=100,
            storage_path=f"test/queue-{suffix}.pdf",
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
        )
        document = DealDocumentRow(
            id=f"document-queue-{suffix}",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            vault_file_id=file_row.id,
            document_kind="lease",
            linked_by_user_id="test-user-123",
        )
        session.add_all([property_row, deal, file_row, document])
        await session.commit()
    return factory, document.id


@pytest.mark.asyncio
async def test_enqueue_is_idempotent_until_force_requests_a_new_run(test_client) -> None:
    from cyrenza.cre.document_processing import enqueue_deal_document_processing
    from cyrenza.models import DealDocumentRow

    factory, document_id = await _seed(test_client, suffix="idempotent")
    async with factory() as session:
        document = await session.get(DealDocumentRow, document_id)
        first = await enqueue_deal_document_processing(
            session, document=document,
        )
        second = await enqueue_deal_document_processing(
            session, document=document,
        )
        forced = await enqueue_deal_document_processing(
            session, document=document, force=True,
        )
        await session.commit()

    assert first.id == second.id
    assert forced.id != first.id
    assert first.status == "queued"


@pytest.mark.asyncio
async def test_failed_attempt_is_persisted_with_retry_time(
    test_client, monkeypatch,
) -> None:
    from cyrenza.cre.document_processing import (
        enqueue_deal_document_processing,
        process_deal_document_run,
    )
    from cyrenza.models import DealDocumentInterpretationRunRow, DealDocumentRow

    factory, document_id = await _seed(test_client, suffix="retry")
    async with factory() as session:
        document = await session.get(DealDocumentRow, document_id)
        run = await enqueue_deal_document_processing(session, document=document)
        run_id = run.id
        await session.commit()
    monkeypatch.setattr(
        "cyrenza.cre.document_processing._execute_document_pipeline",
        AsyncMock(side_effect=RuntimeError("parser worker exited")),
    )

    await process_deal_document_run(run_id, session_factory=factory)

    async with factory() as session:
        persisted = await session.get(DealDocumentInterpretationRunRow, run_id)
        assert persisted.status == "retrying"
        assert persisted.attempts == 1
        assert persisted.next_retry_at is not None
        assert persisted.error == "parser worker exited"


@pytest.mark.asyncio
async def test_recovery_requeues_stale_work_and_closes_exhausted_attempts(
    test_client, monkeypatch,
) -> None:
    from cyrenza.cre.document_processing import recover_document_processing_runs
    from cyrenza.models import DealDocumentInterpretationRunRow

    factory, document_id = await _seed(test_client, suffix="recovery")
    async with factory() as session:
        stale = DealDocumentInterpretationRunRow(
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id="deal-queue-recovery",
            deal_document_id=document_id,
            status="processing",
            attempts=1,
            max_attempts=3,
            started_at=datetime.now(UTC) - timedelta(hours=1),
            declared_document_kind="lease",
        )
        exhausted = DealDocumentInterpretationRunRow(
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id="deal-queue-recovery",
            deal_document_id=document_id,
            status="processing",
            attempts=3,
            max_attempts=3,
            started_at=datetime.now(UTC) - timedelta(hours=1),
            declared_document_kind="lease",
        )
        session.add_all([stale, exhausted])
        await session.commit()
        stale_id = stale.id
        exhausted_id = exhausted.id
    scheduled: list[str] = []
    monkeypatch.setattr(
        "cyrenza.cre.document_processing.schedule_deal_document_processing",
        scheduled.append,
    )

    count = await recover_document_processing_runs(
        session_factory=factory, stale_after_minutes=15,
    )

    assert count == 1
    assert scheduled == [stale_id]
    async with factory() as session:
        stale = await session.get(DealDocumentInterpretationRunRow, stale_id)
        exhausted = await session.get(
            DealDocumentInterpretationRunRow, exhausted_id,
        )
        assert stale.status == "retrying"
        assert stale.next_retry_at is not None
        assert exhausted.status == "failed"
        assert exhausted.completed_at is not None
