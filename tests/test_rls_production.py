"""Cross-tenant isolation under RLS — real PostgreSQL.

These tests prove that even if application code forgets ``WHERE
tenant_id = X``, RLS still hides the other tenant's rows. They run
against a disposable real PostgreSQL instance configured explicitly by
``CYRENZA_TEST_DB_URL``. The test never guesses a developer database.

Skipped in the default unit-test job. Runs in the dedicated
``rls-integration`` CI job that boots a Postgres 15 service container.
"""

from __future__ import annotations

import os

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

pytestmark = pytest.mark.real_db


@pytest.mark.asyncio
async def test_provider_receipts_commit_independently_and_respect_rls(real_db, monkeypatch):
    from dataclasses import replace
    from datetime import UTC, datetime, timedelta

    from cyrenza.db import set_current_tenant
    from cyrenza.llm import usage
    from cyrenza.llm.reconciliation import reconcile_provider_statement
    from cyrenza.models import UsageEventRow
    from cyrenza.security.ai_egress import AIEgressDecision

    _, factory = real_db
    monkeypatch.setattr(usage, "get_session_factory", lambda: factory)
    decision = AIEgressDecision(
        tenant_id=TENANT_A, provider="openai", region="eu", purpose="test",
        data_class="authorized_professional_context", contract_reference="test-contract",
        zero_training=True, max_retention_days=0, authorized=True,
        reason="tenant_provider_contract", endpoint="https://eu.api.openai.com/v1",
        policy_fingerprint="test-policy",
        pricing={"test-model": {
            "version": "test-1", "source_reference": "test-only", "currency": "USD", "input_includes_cache": True,
            "usd_per_unit": {"input_tokens": "0.001", "output_tokens": "0.002", "cache_read_tokens": "0", "cache_write_tokens": "0"},
        }},
    )
    set_current_tenant(TENANT_A)
    attempt = await usage.begin_attempt(decision, "test-model")
    async with factory() as observer:
        row = await observer.get(UsageEventRow, attempt.id)
        assert row.metadata_["state"] == "started"
        assert row.metadata_["input_tokens"] is None

    set_current_tenant(TENANT_B)
    async with factory() as denied:
        assert await denied.get(UsageEventRow, attempt.id) is None
    assert not await usage.finish_attempt(replace(attempt, tenant_id=TENANT_B), state="failed")

    reported = dict(input_tokens=31, output_tokens=9, cache_read_tokens=0, cache_write_tokens=0)
    assert await usage.finish_attempt(attempt, state="completed", usage=reported, provider_request_id="pg-request-1")
    assert not await usage.finish_attempt(attempt, state="failed")
    async with factory() as observer:
        row = await observer.get(UsageEventRow, attempt.id)
        assert row.metadata_["state"] == "completed"
        assert row.metadata_["input_tokens"] == 31
        assert row.total_tokens == 0 and row.cost_usd == 0
        assert row.metadata_["cost"]["amount_usd"] == "0.049"
        statement = {
            "schema_version": "provider-statement-v1", "tenant_id": TENANT_A, "currency": "USD", "source_reference": "test-statement",
            "lines": [{"provider": "openai", "provider_request_id": "pg-request-1", "amount_usd": "0.049"}],
        }
        report = await reconcile_provider_statement(
            observer, tenant_id=TENANT_A, statement=statement,
            start=datetime.now(UTC) - timedelta(days=1), end=datetime.now(UTC) + timedelta(days=1),
        )
        assert report["fully_matched"]
        assert report["statement_authenticity_verified"] is False


def _test_db_url() -> str:
    url = os.environ.get("CYRENZA_TEST_DB_URL", "").strip()
    if not url:
        pytest.skip(
            "real_db tests require an explicit disposable CYRENZA_TEST_DB_URL"
        )
    if "postgresql" not in url:
        pytest.skip("real_db tests require PostgreSQL; got " + url)
    return url


TENANT_A = "tenant-aaaa"
TENANT_B = "tenant-bbbb"


@pytest.mark.asyncio
async def test_postgres_revocation_reaches_conversation_table_and_output(real_db, monkeypatch):
    from fastapi import HTTPException

    from cyrenza.auth.middleware import AuthContext
    from cyrenza.db import set_current_tenant
    from cyrenza.models import ConversationRow, VaultFileRow
    from cyrenza.security.derived_access import require_artifact_evidence_access, require_conversation_evidence_access
    from cyrenza.security.tabular_access import require_tabular_access
    from tests import test_derived_context_access as fixtures

    _, factory = real_db
    set_current_tenant(TENANT_A)
    monkeypatch.setattr(fixtures, "TENANT", TENANT_A)
    monkeypatch.setattr(fixtures, "OWNER", f"user-{TENANT_A}")
    await fixtures.seed_derived_result(factory=factory)
    auth = AuthContext(tenant_id=TENANT_A, user_id=fixtures.READER, role="user")
    async with factory() as db:
        conversation = await db.get(ConversationRow, "receipt-conversation")
        await require_conversation_evidence_access(conversation=conversation, auth=auth, session=db)
        await require_tabular_access(tabular_id="receipt-table", auth=auth, session=db)
        await require_artifact_evidence_access(artifact_id="receipt-artifact", auth=auth, session=db)
    async with factory() as writer:
        file = await writer.get(VaultFileRow, "receipt-file")
        file.access_level = "confidential"
        await writer.commit()
    async with factory() as db:
        conversation = await db.get(ConversationRow, "receipt-conversation")
        with pytest.raises(HTTPException) as denied:
            await require_conversation_evidence_access(conversation=conversation, auth=auth, session=db)
        assert denied.value.status_code == 404
        with pytest.raises(HTTPException):
            await require_tabular_access(tabular_id="receipt-table", auth=auth, session=db)
        with pytest.raises(HTTPException):
            await require_artifact_evidence_access(artifact_id="receipt-artifact", auth=auth, session=db)
    set_current_tenant(TENANT_B)
    async with factory() as db:
        assert await db.get(ConversationRow, "receipt-conversation") is None


@pytest.mark.asyncio
async def test_postgres_stream_uses_fresh_permission_state_between_frames(real_db, monkeypatch):
    import json

    from cyrenza.auth.middleware import AuthContext
    from cyrenza.db import set_current_tenant
    from cyrenza.models import VaultFileRow
    from cyrenza.pipeline.sse_accumulator import sse_frame
    from cyrenza.security.derived_access import guard_stream_output
    from tests import test_derived_context_access as fixtures

    _, factory = real_db
    set_current_tenant(TENANT_A)
    monkeypatch.setattr(fixtures, "TENANT", TENANT_A)
    monkeypatch.setattr(fixtures, "OWNER", f"user-{TENANT_A}")
    await fixtures.seed_derived_result(factory=factory)
    async def frames():
        yield sse_frame('text_delta', '1-0', json.dumps({'text':'BEFORE'}))
        async with factory() as writer:
            file = await writer.get(VaultFileRow, 'receipt-file')
            file.access_level = 'confidential'
            await writer.commit()
        yield sse_frame('text_delta', '2-0', json.dumps({'text':'AFTER REVOKE'}))
    result = b''.join([frame async for frame in guard_stream_output(frames(), auth=AuthContext(tenant_id=TENANT_A,user_id=fixtures.READER), session_factory=factory, stream_id='test',conversation_id='receipt-conversation')])
    assert b'BEFORE' in result
    assert b'AFTER REVOKE' not in result
    assert b'ACCESS_REVOKED' in result


@pytest.mark.asyncio
async def test_postgres_acceptance_waits_for_correction_and_rejects_old_basis(real_db, monkeypatch):
    import asyncio

    from fastapi import HTTPException

    from cyrenza.auth.middleware import AuthContext
    from cyrenza.cre.tabular_structure import update_work_schedule_cell
    from cyrenza.db import set_current_tenant
    from cyrenza.models import ProfessionalWorkRow, TabularCellRow, TabularColumnRow, TabularTableRow
    from cyrenza.routers.cre_tabular import TabularScheduleAcceptance, _accept_schedule, _schedule_position
    from tests import test_two_colleague_assignment as fixtures

    _, factory = real_db
    set_current_tenant(TENANT_A)
    monkeypatch.setattr(fixtures, "TENANT", TENANT_A)
    monkeypatch.setattr(fixtures, "PREPARER", f"user-{TENANT_A}")
    table_id, _ = await fixtures.fixture(factory=factory)
    auth = AuthContext(tenant_id=TENANT_A, user_id=fixtures.REVIEWER, role="user")
    async with factory() as reader, factory() as writer:
        viewed = await reader.get(TabularTableRow, table_id)
        inspected = await _schedule_position(reader, viewed)
        table = await writer.get(TabularTableRow, table_id)
        work = await writer.get(ProfessionalWorkRow, table.professional_work_id)
        column = await writer.scalar(select(TabularColumnRow).where(
            TabularColumnRow.tabular_id == table_id, TabularColumnRow.key == "upfront_fee"))
        cell = await writer.scalar(select(TabularCellRow).where(TabularCellRow.column_id == column.id).limit(1))
        changes = {"expected_revision": cell.revision_number, "display_value": "Origination fees only",
                   "reason": "Clarified while the reviewer had an old view open."}
        await update_work_schedule_cell(writer, work=work, review=table, cell_id=cell.id,
                                        user_id=fixtures.PREPARER, changes=changes, fields_set=set(changes))
        decision = TabularScheduleAcceptance(decision="accepted", note="Reviewing an earlier basis",
                                             expected_basis=inspected["basis_fingerprint"])
        task = asyncio.create_task(_accept_schedule(reader, review=viewed, auth=auth, body=decision))
        try:
            # The writer holds the existing authority lock; acceptance must
            # wait, then inspect committed state rather than its ORM cache.
            done, _ = await asyncio.wait({task}, timeout=0.05)
            assert not done
            await writer.commit()
            with pytest.raises(HTTPException) as changed:
                await asyncio.wait_for(task, timeout=5)
            assert changed.value.status_code == 409
            await reader.rollback()
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    async with factory() as reader:
        current = await reader.get(TabularTableRow, table_id)
        inspected = await _schedule_position(reader, current)
        accepted = await _accept_schedule(reader, review=current, auth=auth,
            body=TabularScheduleAcceptance(decision="accepted", note="Reviewed the corrected basis",
                                           expected_basis=inspected["basis_fingerprint"]))
        assert accepted["accepted_by_user_id"] == fixtures.REVIEWER


@pytest.mark.asyncio
async def test_postgres_account_retention_preflight_precedes_object_deletion(real_db, monkeypatch):
    from unittest.mock import AsyncMock

    from cyrenza.db import set_current_tenant
    from cyrenza.models import ArtifactRow, ProfessionalWorkRow, UserRow, VaultFileRow, WorkspaceRow
    from cyrenza.security.data_purge import PurgeDeferredError, execute_data_purge
    from tests.test_account_purge_retention import seed

    _, factory = real_db
    set_current_tenant("purge-firm")
    await seed(factory, retained=True)
    blob, vectors = AsyncMock(), AsyncMock()
    monkeypatch.setattr("cyrenza.vault.storage.delete_blob", blob)
    monkeypatch.setattr("cyrenza.rag.vector_store.get_vector_store", vectors)
    async with factory() as db:
        with pytest.raises(PurgeDeferredError):
            await execute_data_purge("departing", "purge-firm", db)
        assert await db.get(ProfessionalWorkRow,"retained-work") is not None
        assert await db.get(VaultFileRow,"preserve-file") is not None
        assert await db.get(ArtifactRow,"preserve-output") is not None
    blob.assert_not_awaited()
    vectors.assert_not_awaited()
    async with factory() as db:
        from datetime import UTC, datetime, timedelta

        db.add(UserRow(id="empty-account", tenant_id="purge-firm", email="empty-account@example.test",
                      role="user", status="deletion_pending", deletion_requested_at=datetime.now(UTC)-timedelta(days=31)))
        await db.flush()
        db.add(WorkspaceRow(id="empty-personal", tenant_id="purge-firm", owner_id="empty-account",
                            name="Empty", slug="empty-personal", is_personal=True))
        await db.commit()
        assert (await execute_data_purge("empty-account", "purge-firm", db))["user"] == 1
    async with factory() as db:
        assert await db.get(UserRow,"empty-account") is None
        assert await db.get(WorkspaceRow,"empty-personal") is None


@pytest.mark.asyncio
async def test_postgres_purge_acquisition_and_recovery_are_fenced(real_db, monkeypatch):
    import asyncio
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from cyrenza.db import set_current_tenant
    from cyrenza.models import ArtifactRow, GdprPurgeLockRow, UserRow, VaultFileRow
    from cyrenza.security import data_purge, purge_lock
    from tests.test_account_purge_retention import seed

    _, factory = real_db
    set_current_tenant(TENANT_A)
    async def acquire():
        async with factory() as db:
            return await purge_lock.acquire_purge_lock(db,"isolated-purge",tenant_id=TENANT_A)
    results = await asyncio.gather(acquire(), acquire())
    tokens = [token for token in results if token]
    assert len(tokens) == 1
    async with factory() as db:
        await db.execute(text("UPDATE gdpr_purge_locks SET lease_expires_at=:expired WHERE user_id='isolated-purge'"),
                         {"expired":datetime.now(UTC)-timedelta(seconds=1)})
        await db.commit()
        successor = await purge_lock.acquire_purge_lock(db,"isolated-purge",tenant_id=TENANT_A)
        assert successor and successor != tokens[0]
        assert not await purge_lock.release_purge_lock(db,"isolated-purge",tenant_id=TENANT_A,owner_token=tokens[0])
        assert not await purge_lock.renew_purge_lock(db,"isolated-purge",tenant_id=TENANT_A,owner_token=tokens[0])
        assert await purge_lock.renew_purge_lock(db,"isolated-purge",tenant_id=TENANT_A,owner_token=successor)
        await db.commit()

    set_current_tenant("purge-firm")
    await seed(factory)
    blobs = AsyncMock(return_value=True)
    delete_vectors = AsyncMock(side_effect=asyncio.CancelledError())
    monkeypatch.setattr("cyrenza.vault.storage.delete_blob",blobs)
    monkeypatch.setattr("cyrenza.rag.vector_store.get_vector_store",AsyncMock(
        return_value=SimpleNamespace(delete_by_source=delete_vectors)))
    async with factory() as db:
        with pytest.raises(asyncio.CancelledError):
            await data_purge.execute_data_purge("departing","purge-firm",db)
    async with factory() as db:
        assert await db.get(ArtifactRow,"preserve-output") is not None
        assert await db.get(VaultFileRow,"preserve-file") is not None
        assert (await db.get(UserRow,"departing")).deletion_started_at is not None
        assert await db.get(GdprPurgeLockRow,"departing") is None
        with pytest.raises(data_purge.PurgeDeferredError,match="started"):
            await data_purge.cancel_data_purge("departing","purge-firm",db)
    delete_vectors.side_effect = None
    delete_vectors.return_value = 0
    async with factory() as db:
        assert (await data_purge.execute_data_purge("departing","purge-firm",db))["user"] == 1


@pytest.mark.asyncio
async def test_postgres_account_write_and_cleanup_share_one_lock_boundary(real_db):
    import asyncio
    from datetime import UTC, datetime

    from sqlalchemy import update

    from cyrenza.db import set_current_tenant
    from cyrenza.models import UserRow
    from cyrenza.security.purge_lock import require_account_write_access

    _, factory = real_db
    set_current_tenant(TENANT_A)
    user_id = f"user-{TENANT_A}"
    async with factory() as writer:
        await require_account_write_access(writer,user_id,tenant_id=TENANT_A)
        async def start_cleanup():
            async with factory() as cleanup:
                await cleanup.execute(update(UserRow).where(UserRow.id==user_id).values(
                    deletion_started_at=datetime.now(UTC)))
                await cleanup.commit()
        task = asyncio.create_task(start_cleanup())
        try:
            done,_ = await asyncio.wait({task},timeout=0.05)
            assert not done
            await writer.commit()
            await asyncio.wait_for(task,timeout=5)
            # Reusing a session with an old ORM identity must not retain access.
            with pytest.raises(PermissionError):
                await require_account_write_access(writer,user_id,tenant_id=TENANT_A)
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task,return_exceptions=True)


@pytest.mark.asyncio
async def test_postgres_concurrent_imports_reserve_one_source_version(real_db,monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock

    from sqlalchemy import func

    from cyrenza.db import set_current_tenant
    from cyrenza.models import PendingIngestionRow, VaultFileRow, VaultFolderRow
    from cyrenza.vault.ingestion_task import store_and_ingest

    _,factory = real_db
    set_current_tenant(TENANT_A)
    async def upload(*args,**kwargs):
        await asyncio.sleep(0.03)
    storage = AsyncMock(side_effect=upload)
    monkeypatch.setattr("cyrenza.vault.storage.upload_bytes",storage)
    monkeypatch.setattr("cyrenza.observability.task_manager.spawn",lambda name,coro:coro.close())
    async def import_one(
        content=b"Controlled version one", reference="proposal-1",
        destination="Connected/Proposals",
    ):
        async with factory() as db:
            return await store_and_ingest(filename="Terms.txt",content_bytes=content,doc_type="txt",
                tenant_id=TENANT_A,workspace_id=f"ws-{TENANT_A}",user_id=f"user-{TENANT_A}",
                folder=destination,session=db,source_connector="google_drive",
                source_connector_id="synthetic-connector",source_reference=reference)
    ids = await asyncio.wait_for(asyncio.gather(*(import_one() for _ in range(4))),timeout=10)
    assert len(set(ids)) == 1 and storage.await_count == 1
    second = await import_one(b"Controlled version two")
    assert second != ids[0]
    assert await import_one(b"Controlled version two") == second
    assert storage.await_count == 2
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(PendingIngestionRow)) == 2
        source = await db.get(VaultFileRow,second)
        assert source.version == 2 and source.parent_file_id == ids[0]
        assert source.status == "quarantined"
        assert await db.scalar(select(func.count()).select_from(VaultFolderRow)) == 2

    # Different resources have different source locks but must share the same
    # destination hierarchy. Identical bytes do not collapse distinct sources.
    other_ids = await asyncio.wait_for(asyncio.gather(*(
        import_one(reference=f"other-proposal-{index}", destination="Shared/Incoming")
        for index in range(4)
    )), timeout=10)
    assert len(set(other_ids)) == 4
    assert not set(other_ids).intersection(ids)
    assert storage.await_count == 6
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(PendingIngestionRow)) == 6
        assert await db.scalar(select(func.count()).select_from(VaultFolderRow)) == 4


@pytest.mark.asyncio
async def test_postgres_retention_keeps_audit_content_and_transaction_usable(real_db, monkeypatch):
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace

    from cyrenza.db import set_current_tenant
    from cyrenza.models import ActivityLogRow
    from cyrenza.scheduler.runner import _purge_activity_logs

    _, factory = real_db
    set_current_tenant(TENANT_A)
    old = datetime.now(UTC)-timedelta(days=400)
    async with factory() as db:
        db.add_all([
            ActivityLogRow(id="retain-audit", tenant_id=TENANT_A, actor_id=f"user-{TENANT_A}",
                action="account.cleanup", immutable=True, created_at=old, details={"basis":"controlled"}),
            ActivityLogRow(id="expire-activity", tenant_id=TENANT_A, actor_id=f"user-{TENANT_A}",
                action="view", immutable=False, created_at=old),
        ])
        await db.commit()
    monkeypatch.setattr("cyrenza.config.get_settings", lambda: SimpleNamespace(activity_log_retention_days=365))
    async with factory() as db:
        await _purge_activity_logs(db)
        assert await db.scalar(text("SELECT 1")) == 1
        await db.commit()
        retained = await db.get(ActivityLogRow,"retain-audit")
        assert retained.archived_at is not None
        assert retained.created_at == old and retained.details == {"basis":"controlled"}
        assert await db.get(ActivityLogRow,"expire-activity") is None
        first_archive = retained.archived_at
        await _purge_activity_logs(db)
        await db.commit()
        await db.refresh(retained)
        assert retained.archived_at == first_archive


@pytest.mark.asyncio
async def test_postgres_concurrent_billing_rollover_and_replay(real_db, monkeypatch):
    import asyncio
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace

    from sqlalchemy import func

    from cyrenza.billing.usage import _billing_period, record_usage
    from cyrenza.db import set_current_tenant
    from cyrenza.models import TenantQuotaRow, UsageEventRow

    _, factory = real_db
    set_current_tenant(TENANT_A)
    start, end = _billing_period()
    async with factory() as db:
        db.add(TenantQuotaRow(tenant_id=TENANT_A, current_usage=999,
            period_start=start-timedelta(days=10), period_end=start))
        await db.commit()
    monkeypatch.setattr("cyrenza.billing.usage.get_settings", lambda: SimpleNamespace(stripe_api_key=""))
    monkeypatch.setattr("cyrenza.billing.usage._get_model_pricing", lambda _: {"input":0.01,"output":0.01})

    async def record(identifier):
        async with factory() as db:
            await record_usage(tenant_id=TENANT_A, workspace_id=f"ws-{TENANT_A}",
                user_id=f"user-{TENANT_A}", agent_id="assistant", conversation_id=None,
                model_id="controlled", input_tokens=2, output_tokens=1, db=db, message_id=identifier)
            assert await db.scalar(text("SELECT 1")) == 1
            await db.commit()
    await asyncio.wait_for(asyncio.gather(*(record(f"bill-{n}") for n in range(12))), timeout=15)
    await asyncio.wait_for(asyncio.gather(*(record("same-message") for _ in range(4))), timeout=15)
    async with factory() as db:
        quota = await db.scalar(select(TenantQuotaRow).where(TenantQuotaRow.tenant_id == TENANT_A))
        assert quota.current_usage == 39
        assert quota.period_start == start and quota.period_end == end
        assert await db.scalar(select(func.count()).select_from(UsageEventRow).where(
            UsageEventRow.tenant_id == TENANT_A, UsageEventRow.event_type == "agent_run",
        )) == 13
        assert datetime.now(UTC) < end


@pytest.mark.asyncio
async def test_postgres_preview_cannot_write_after_document_deletion(real_db, monkeypatch):
    import asyncio
    from datetime import UTC, datetime
    from unittest.mock import AsyncMock

    from sqlalchemy import update

    from cyrenza.db import set_current_tenant
    from cyrenza.models import ArtifactRow
    from cyrenza.tools.artifact_preview import generate_preview
    from cyrenza.vault.storage import artifact_storage_receipt

    _, factory = real_db
    set_current_tenant(TENANT_A)
    async with factory() as db:
        db.add(ArtifactRow(id="preview-retention", tenant_id=TENANT_A, workspace_id=f"ws-{TENANT_A}",
            title="Controlled preview", format="txt", storage_path="controlled/output.txt",
            metadata_={"storage_receipt":artifact_storage_receipt()}))
        await db.commit()
    entered, release = asyncio.Event(), asyncio.Event()
    async def render(*args, **kwargs):
        entered.set()
        await release.wait()
        return "/controlled/preview"
    rendering = AsyncMock(side_effect=render)
    monkeypatch.setattr("cyrenza.db._worker_session_factory", factory)
    monkeypatch.setattr("cyrenza.tools.artifact_preview._render_and_store_preview", rendering)
    preview = asyncio.create_task(generate_preview("preview-retention", "txt", "controlled/output.txt", TENANT_A))
    await asyncio.wait_for(entered.wait(), timeout=5)
    async def remove():
        async with factory() as db:
            await db.execute(update(ArtifactRow).where(ArtifactRow.id == "preview-retention").values(deleted_at=datetime.now(UTC)))
            await db.commit()
    deletion = asyncio.create_task(remove())
    try:
        await asyncio.sleep(0.08)
        assert not deletion.done()
        release.set()
        assert await asyncio.wait_for(preview, timeout=5) == "/controlled/preview"
        await asyncio.wait_for(deletion, timeout=5)
        assert await generate_preview("preview-retention", "txt", "controlled/output.txt", TENANT_A) is None
        assert rendering.await_count == 1
    finally:
        release.set()
        for task in (preview, deletion):
            if not task.done():
                task.cancel()
        await asyncio.gather(preview, deletion, return_exceptions=True)


@pytest.mark.asyncio
async def test_postgres_metering_only_delivers_committed_rows_once(real_db, monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from cyrenza.billing.usage import deliver_pending_metering, record_usage
    from cyrenza.db import set_current_tenant
    from cyrenza.models import TenantRow, UsageEventRow

    _, factory = real_db
    set_current_tenant(TENANT_A)
    settings = SimpleNamespace(stripe_api_key="controlled-key", stripe_meter_event_name="controlled")
    monkeypatch.setattr("cyrenza.billing.usage.get_settings", lambda: settings)
    monkeypatch.setattr("cyrenza.billing.usage._get_model_pricing", lambda _: {"input":0.01,"output":0.01})
    async def send(**kwargs):
        await asyncio.sleep(0.05)
    delivery = AsyncMock(side_effect=send)
    monkeypatch.setattr("cyrenza.billing.usage._report_to_stripe", delivery)
    async with factory() as db:
        tenant = await db.get(TenantRow,TENANT_A)
        tenant.settings = {"billing":{"stripe_customer_id":"cus_controlled"}}
        await db.commit()
    async def record(db, identity):
        await record_usage(tenant_id=TENANT_A,workspace_id=f"ws-{TENANT_A}",user_id=f"user-{TENANT_A}",
            agent_id="assistant", conversation_id=None, message_id=identity,
            model_id="controlled", input_tokens=10, output_tokens=5, db=db)
    async with factory() as writer:
        await record(writer,"rolled-back")
        async with factory() as drainer:
            assert await deliver_pending_metering(drainer) == 0
        await writer.rollback()
        await record(writer,"committed")
        await writer.commit()
    async def drain():
        async with factory() as db:
            return await deliver_pending_metering(db)
    assert sum(await asyncio.wait_for(asyncio.gather(*(drain() for _ in range(4))), timeout=10)) == 1
    assert delivery.await_count == 1
    async with factory() as db:
        events = list((await db.scalars(select(UsageEventRow).where(
            UsageEventRow.tenant_id==TENANT_A, UsageEventRow.event_type=="agent_run",
        ))).all())
        assert len(events)==1
        assert events[0].metadata_["stripe_metering"]["state"] == "delivered"


@pytest.mark.asyncio
async def test_postgres_late_document_scan_cannot_restore_an_old_current_version(real_db, monkeypatch):
    from unittest.mock import AsyncMock

    from cyrenza.db import set_current_tenant
    from cyrenza.models import VaultFileRow
    from cyrenza.vault.ingestion_task import _promote_latest_clean_version

    _, factory = real_db
    set_current_tenant(TENANT_A)
    invalidation = AsyncMock()
    monkeypatch.setattr("cyrenza.cre.deal_documents.invalidate_replaced_vault_evidence", invalidation)
    async with factory() as db:
        for version in range(1,4):
            db.add(VaultFileRow(id=f"chain-{version}", tenant_id=TENANT_A, workspace_id=f"ws-{TENANT_A}",
                filename="terms.txt", document_type="txt", size_bytes=20,
                storage_path=f"controlled/{version}", owner_id=f"user-{TENANT_A}",
                version=version, parent_file_id=f"chain-{version-1}" if version>1 else None,
                status="ready" if version==1 else "quarantined",
                security_status="clean" if version==1 else "pending", is_latest=version==1))
            await db.flush()
        await db.commit()
    for version in (3, 2):
        async with factory() as db:
            candidate = await db.get(VaultFileRow,f"chain-{version}")
            candidate.status, candidate.security_status = "ready", "clean"
            await _promote_latest_clean_version(db,candidate)
            await db.commit()
    async with factory() as db:
        current = list((await db.scalars(select(VaultFileRow.id).where(
            VaultFileRow.id.in_(["chain-1","chain-2","chain-3"]), VaultFileRow.is_latest.is_(True),
        ))).all())
        assert current==["chain-3"]
    assert invalidation.await_count==1
    assert invalidation.await_args.kwargs["previous_file_id"]=="chain-1"
    assert invalidation.await_args.kwargs["replacement_file_id"]=="chain-3"


@pytest.mark.asyncio
async def test_postgres_provider_budget_serializes_concurrent_dispatch_reservations(real_db,monkeypatch):
    import asyncio
    from dataclasses import replace
    from types import SimpleNamespace

    from cyrenza.db import set_current_tenant
    from cyrenza.llm import usage
    from cyrenza.models import UsageEventRow
    from tests.test_provider_attempt_receipts import DECISION

    _,factory=real_db
    set_current_tenant(TENANT_A)
    monkeypatch.setattr(usage,"get_session_factory",lambda:factory)
    monkeypatch.setattr(usage,"get_settings",lambda:SimpleNamespace(environment="production",tenant_daily_spend_usd_default=1.0))
    decision=replace(DECISION,tenant_id=TENANT_A,pricing={"search":{
        "version":"controlled","source_reference":"controlled-rate","currency":"USD",
        "usd_per_unit":{"requests":"0.30"},
    }})
    async def reserve():
        try:
            return await usage.begin_attempt(decision,"search",reservation_units={"requests":1})
        except usage.ProviderBudgetExceededError:
            return None
    async with factory() as caller:
        # The Assistant may hold tenant FK locks in its own transaction.
        # Independent provider reservation must not deadlock those locks.
        caller.add(UsageEventRow(tenant_id=TENANT_A,event_type="controlled_caller"))
        await caller.flush()
        results=await asyncio.wait_for(asyncio.gather(*(reserve() for _ in range(12))),timeout=10)
        await caller.rollback()
    assert sum(result is not None for result in results)==3
    async with factory() as db:
        rows=list((await db.scalars(select(UsageEventRow).where(
            UsageEventRow.tenant_id==TENANT_A,UsageEventRow.event_type=="provider_attempt",
        ))).all())
        assert len(rows)==3
        assert all(row.metadata_["spend_reservation"]["amount_usd"]=="0.30" for row in rows)


@pytest.mark.asyncio
async def test_postgres_maintenance_callback_is_exclusive_and_cancel_releases_lock(real_db,monkeypatch):
    import asyncio

    from cyrenza import db as database

    _,factory=real_db
    monkeypatch.setattr(database,"get_worker_session_factory",lambda:factory)
    database.set_current_tenant(TENANT_A)
    entered,release=asyncio.Event(),asyncio.Event()
    calls=[]
    async def callback():
        calls.append(database.get_current_tenant())
        entered.set()
        await release.wait()
    first=asyncio.create_task(database._run_exclusive_maintenance(callback,TENANT_A))
    try:
        await asyncio.wait_for(entered.wait(),timeout=5)
        await asyncio.wait_for(database._run_exclusive_maintenance(callback,TENANT_A),timeout=5)
        assert calls==[TENANT_A]
        first.cancel()
        await asyncio.gather(first,return_exceptions=True)
        release.set()
        await database._run_exclusive_maintenance(callback,TENANT_A)
        assert calls==[TENANT_A,TENANT_A]
    finally:
        release.set()
        if not first.done():
            first.cancel()
        await asyncio.gather(first,return_exceptions=True)


@pytest.mark.asyncio
async def test_postgres_saved_analysis_rechecks_source_access_after_revocation(real_db):
    from fastapi import HTTPException

    from cyrenza.auth.middleware import AuthContext
    from cyrenza.db import set_current_tenant
    from cyrenza.models import (
        DealDecisionPackageRow,
        DealDocumentRow,
        DealRow,
        DealUnderwritingRunRow,
        ProfessionalWorkRow,
        VaultFileRow,
        WallRow,
    )
    from cyrenza.security.derived_access import require_analysis_evidence_access, require_decision_evidence_access

    _, factory = real_db
    set_current_tenant(TENANT_A)
    async with factory() as db:
        for identifier in ("analysis-visible", "analysis-hidden"):
            db.add(DealRow(id=identifier, tenant_id=TENANT_A, workspace_id=f"ws-{TENANT_A}",
                name=identifier, deal_type="acquisition", created_by_user_id=f"user-{TENANT_A}"))
        db.add(VaultFileRow(id="analysis-source", tenant_id=TENANT_A, workspace_id=f"ws-{TENANT_A}",
            owner_id=f"user-{TENANT_A}", filename="statement.txt", document_type="txt", size_bytes=1,
            storage_path="controlled", status="ready", security_status="clean"))
        await db.flush()
        db.add(ProfessionalWorkRow(id="analysis-work", tenant_id=TENANT_A, workspace_id=f"ws-{TENANT_A}",
            deal_context_id="analysis-visible", title="Analysis", purpose="Controlled test",
            assignment_type="acquisition_analysis", created_by_user_id=f"user-{TENANT_A}"))
        await db.flush()
        db.add(DealUnderwritingRunRow(id="analysis-result", tenant_id=TENANT_A,
            workspace_id=f"ws-{TENANT_A}", professional_work_id="analysis-work", deal_id="analysis-visible",
            source_snapshot={"statement": {"vault_file_id": "analysis-source"}}, metrics={"noi": 42000},
            created_by_user_id=f"user-{TENANT_A}", status="completed"))
        await db.flush()
        db.add(DealDecisionPackageRow(id="decision-result", tenant_id=TENANT_A,
            workspace_id=f"ws-{TENANT_A}", deal_id="analysis-visible", underwriting_run_id="analysis-result",
            recommendation="approve", executive_summary="Controlled decision", submitted_by_user_id=f"user-{TENANT_A}"))
        await db.commit()
    auth = AuthContext(tenant_id=TENANT_A, user_id=f"user-{TENANT_A}", role="user")
    async with factory() as reader:
        run = await reader.get(DealUnderwritingRunRow, "analysis-result")
        assert await require_analysis_evidence_access(run=run, auth=auth, session=reader) is run
        package = await reader.get(DealDecisionPackageRow, "decision-result")
        references = await require_decision_evidence_access(package=package, auth=auth, session=reader)
        assert ("vault", "analysis-source") in references
    async with factory() as revoker:
        revoker.add(WallRow(tenant_id=TENANT_A, name="Analysis restriction", entity_type="deal",
            side_a_user_ids=[auth.user_id], side_a_entity_ids=["analysis-visible"],
            side_b_user_ids=[], side_b_entity_ids=["analysis-hidden"], active=True))
        revoker.add(DealDocumentRow(tenant_id=TENANT_A, workspace_id=f"ws-{TENANT_A}",
            deal_id="analysis-hidden", vault_file_id="analysis-source", document_kind="operating_statement",
            linked_by_user_id=auth.user_id))
        await revoker.commit()
    async with factory() as reader:
        run = await reader.get(DealUnderwritingRunRow, "analysis-result")
        with pytest.raises(HTTPException) as denied:
            await require_analysis_evidence_access(run=run, auth=auth, session=reader)
        assert denied.value.status_code == 404
        assert "42000" not in str(denied.value) and "analysis-source" not in str(denied.value)
        package = await reader.get(DealDecisionPackageRow, "decision-result")
        with pytest.raises(HTTPException):
            await require_decision_evidence_access(package=package, auth=auth, session=reader)


@pytest.mark.asyncio
async def test_postgres_deal_revision_rejects_concurrent_api_and_internal_writers(real_db):
    import asyncio

    from fastapi import HTTPException
    from sqlalchemy.orm.exc import StaleDataError

    from cyrenza.auth.middleware import AuthContext
    from cyrenza.db import set_current_tenant
    from cyrenza.models import ActivityLogRow, DealRow
    from cyrenza.routers.cre_deals import DealUpdate, update_deal

    _, factory = real_db
    set_current_tenant(TENANT_A)
    async with factory() as db:
        deal = DealRow(id="revision-deal", tenant_id=TENANT_A, workspace_id=f"ws-{TENANT_A}",
            name="Original", deal_type="refinance", created_by_user_id=f"user-{TENANT_A}")
        db.add(deal)
        await db.commit()
        original_revision = deal.updated_at
    auth = AuthContext(tenant_id=TENANT_A, user_id=f"user-{TENANT_A}", role="admin")
    async def correct(name):
        async with factory() as db:
            try:
                result = await update_deal("revision-deal", DealUpdate(name=name,
                    expected_updated_at=original_revision), auth, db)
                return result["deal"]["name"]
            except HTTPException as error:
                return error.status_code
    results = await asyncio.wait_for(asyncio.gather(correct("First"), correct("Second")), timeout=10)
    assert results.count(409) == 1
    winner = next(result for result in results if isinstance(result, str))
    async with factory() as first, factory() as stale:
        current = await first.get(DealRow, "revision-deal")
        old = await stale.get(DealRow, "revision-deal")
        assert current.name == winner
        current.currency = "USD"
        await first.commit()
        old.currency = "EUR"
        stale.add(ActivityLogRow(id="stale-correction-activity", tenant_id=TENANT_A,
            actor_id=auth.user_id, action="controlled_stale_write", resource_type="deal",
            resource_id=old.id))
        with pytest.raises(StaleDataError):
            await stale.commit()
        await stale.rollback()
    async with factory() as observer:
        current = await observer.get(DealRow, "revision-deal")
        assert current.currency == "USD" and current.updated_at > original_revision
        assert await observer.get(ActivityLogRow, "stale-correction-activity") is None


@pytest.mark.asyncio
async def test_postgres_ingestion_claim_recovery_and_effect_lock_fence_old_workers(real_db):
    import asyncio
    from datetime import UTC, datetime, timedelta

    from cyrenza.db import set_current_tenant
    from cyrenza.models import PendingIngestionRow, VaultFileRow
    from cyrenza.vault.ingestion_task import (
        IngestionLeaseLostError,
        _claim_ingestion,
        _lock_ingestion_lease,
        _renew_ingestion_lease,
    )

    _, factory = real_db
    set_current_tenant(TENANT_A)
    async with factory() as db:
        db.add(VaultFileRow(id="lease-file", tenant_id=TENANT_A, workspace_id=f"ws-{TENANT_A}",
            owner_id=f"user-{TENANT_A}", filename="lease.txt", document_type="txt", size_bytes=1,
            storage_path="controlled/lease", status="quarantined"))
        await db.flush()
        db.add(PendingIngestionRow(id="lease-job", file_id="lease-file", tenant_id=TENANT_A,
            workspace_id=f"ws-{TENANT_A}", filename="lease.txt", document_type="txt",
            storage_path="controlled/lease", status="pending"))
        await db.commit()
    async def claim(worker):
        async with factory() as db:
            result = await _claim_ingestion(db, pending_id="lease-job", worker_id=worker)
            return (result.lease_owner_id, result.lease_generation) if result is not None else None
    claims = await asyncio.wait_for(asyncio.gather(*(claim(f"worker-{i}") for i in range(8))), timeout=10)
    winners = [result for result in claims if result is not None]
    assert len(winners) == 1
    owner, generation = winners[0]
    assert generation == 1
    async with factory() as db:
        row = await db.get(PendingIngestionRow, "lease-job")
        row.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        await db.commit()

    async with factory() as owner_db:
        await _lock_ingestion_lease(owner_db, pending_id="lease-job", worker_id=owner, lease_generation=1)
        attempted = asyncio.Event()
        async def reclaim():
            attempted.set()
            return await claim("successor")
        successor = asyncio.create_task(reclaim())
        try:
            await attempted.wait()
            # The expired timestamp cannot permit concurrent vector replacement
            # while the current effect transaction owns the row lock.
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(asyncio.shield(successor), timeout=0.1)
            await owner_db.commit()
            assert await asyncio.wait_for(successor, timeout=5) == ("successor", 2)
        finally:
            if not successor.done():
                successor.cancel()
            await asyncio.gather(successor, return_exceptions=True)
    async with factory() as stale:
        with pytest.raises(IngestionLeaseLostError):
            await _lock_ingestion_lease(stale, pending_id="lease-job", worker_id=owner, lease_generation=1)
        with pytest.raises(IngestionLeaseLostError):
            await _renew_ingestion_lease(stale, pending_id="lease-job", worker_id=owner, lease_generation=1)
    set_current_tenant(TENANT_B)
    assert await claim("other-firm") is None
    set_current_tenant(TENANT_A)
    async with factory() as observer:
        row = await observer.get(PendingIngestionRow, "lease-job")
        assert row.lease_owner_id == "successor" and row.attempts == 2


@pytest.mark.asyncio
async def test_postgres_connector_writes_keep_ownership_across_commits_and_fence_reconnect(real_db, monkeypatch):
    from cyrenza import db as database
    from cyrenza.connectors.sync_engine import ConnectorLockUnavailableError, _connector_sync_session
    from cyrenza.models import TenantRow

    _, factory = real_db
    monkeypatch.setattr(database, "get_worker_session_factory", lambda: factory)
    database.set_current_tenant(TENANT_A)
    async with _connector_sync_session("controlled-import") as old:
        tenant = await old.get(TenantRow, TENANT_A)
        tenant.name = "first file committed"
        connection = await old.connection()
        await old.commit()
        async with factory() as observer:
            assert (await observer.get(TenantRow, TENANT_A)).name == "first file committed"
        with pytest.raises(ConnectorLockUnavailableError, match="already have an owner"):
            async with _connector_sync_session("controlled-import"):
                pytest.fail("A second writer was admitted after the first file committed")

        # Kill only this test's checked-out connection. A successor may now
        # acquire ownership, but the old session may not reconnect and write.
        await connection.invalidate()
        async with _connector_sync_session("controlled-import") as successor:
            current = await successor.get(TenantRow, TENANT_A)
            current.name = "successor committed"
            await successor.commit()
        tenant.name = "stale attempt"
        with pytest.raises(ConnectorLockUnavailableError, match="ownership was lost"):
            await old.commit()
        await old.rollback()
    async with factory() as observer:
        assert (await observer.get(TenantRow, TENANT_A)).name == "successor committed"
    # Neither cancellation/cleanup nor the connection pool may strand a lock.
    async with _connector_sync_session("controlled-import") as current:
        assert (await current.get(TenantRow, TENANT_A)).name == "successor committed"


@pytest.mark.asyncio
async def test_postgres_staged_upload_reservation_replays_once_and_versions_serialize(real_db,monkeypatch,tmp_path):
    import asyncio
    import hashlib
    from unittest.mock import AsyncMock

    from sqlalchemy import func

    from cyrenza.db import set_current_tenant
    from cyrenza.models import PendingIngestionRow, VaultFileRow
    from cyrenza.vault.storage import StagedUpload, store_staged_file

    _,factory=real_db
    set_current_tenant(TENANT_A)
    async def write(*args,**kwargs):
        await asyncio.sleep(0.03)
    upload=AsyncMock(side_effect=write)
    monkeypatch.setattr("cyrenza.vault.storage._store_local_file",upload)
    def staged(content):
        return StagedUpload(filename="Concurrent terms.txt",path=tmp_path/"staged.txt",
            content_hash=hashlib.sha256(content).hexdigest(),size_bytes=len(content),content_head=content)
    async def store(content,reservation):
        async with factory() as db:
            result=await store_staged_file(staged(content),TENANT_A,f"ws-{TENANT_A}",f"user-{TENANT_A}",None,db,
                reservation_id=reservation)
            return result.file_id
    first=await asyncio.wait_for(asyncio.gather(*(store(b"first terms","stable-import-item") for _ in range(4))),timeout=10)
    assert set(first)=={"stable-import-item"}
    assert upload.await_count==1
    await asyncio.wait_for(asyncio.gather(store(b"second terms",None),store(b"third terms",None)),timeout=10)
    async with factory() as db:
        rows=(await db.execute(select(VaultFileRow.version,VaultFileRow.parent_file_id).where(
            VaultFileRow.filename=="Concurrent terms.txt",
        ).order_by(VaultFileRow.version))).all()
        assert [row.version for row in rows]==[1,2,3]
        assert rows[1].parent_file_id=="stable-import-item"
        assert await db.scalar(select(func.count()).select_from(PendingIngestionRow))==3


@pytest.mark.asyncio
async def test_postgres_deal_context_retry_identity_is_concurrent_and_scope_bound(real_db):
    import asyncio

    from cyrenza.cre.deal_creation import create_authoritative_deal, find_context_establishment_replay
    from cyrenza.db import set_current_tenant
    from cyrenza.models import DealRow

    _,factory=real_db
    set_current_tenant(TENANT_A)
    payload={"name":"Controlled concurrent context","deal_type":"refinance","subject_label":"Controlled property"}
    async def establish():
        async with factory() as db:
            replay,receipt=await find_context_establishment_replay(db,tenant_id=TENANT_A,
                workspace_id=f"ws-{TENANT_A}",user_id=f"user-{TENANT_A}",key="controlled-retry",payload=payload)
            if replay is None:
                result=await create_authoritative_deal(db,tenant_id=TENANT_A,workspace_id=f"ws-{TENANT_A}",
                    user_id=f"user-{TENANT_A}",payload={**payload,"metadata":{"_context_establishment":receipt}})
                replay=result.deal
            await db.commit()
            return replay.id
    identifiers=await asyncio.wait_for(asyncio.gather(*(establish() for _ in range(4))),timeout=10)
    assert len(set(identifiers))==1
    async with factory() as db:
        assert len(list((await db.scalars(select(DealRow).where(DealRow.name==payload["name"]))).all()))==1


@pytest_asyncio.fixture
async def real_db():
    """Yields ``(engine, session_factory)`` against a real Postgres instance.

    Drops + recreates schema, applies RLS policies, registers the per-checkout
    tenant-context hook, seeds two tenants with data in representative tables,
    and disposes the engine on teardown.
    """
    from cyrenza.db import (
        _register_rls_hooks,
        clear_current_tenant,
    )
    from cyrenza.models import (
        ConversationRow,
        MemoryRow,
        MessageRow,
        TenantRow,
        UserRow,
        VaultFileRow,
        WorkspaceMemberRow,
        WorkspaceRow,
    )
    from cyrenza.security.rls import apply_rls_policies

    url = _test_db_url()
    owner_engine = create_async_engine(url, pool_pre_ping=True)
    engine = None

    try:
        import subprocess
        import sys
        from pathlib import Path

        try:
            async with owner_engine.begin() as conn:
                await conn.execute(text("DROP SCHEMA public CASCADE"))
                await conn.execute(text("CREATE SCHEMA public"))
        except OSError as exc:
            pytest.skip(f"PostgreSQL unreachable at {url}: {exc}")

        # Phase 1.3: build the schema with `alembic upgrade head` (the prod DDL
        # path) instead of create_all, so cross-tenant RLS is validated against
        # the SAME schema production actually runs — not create_all's idealized
        # one. Subprocess so env.py reads the overridden DATABASE_URL fresh
        # (sidesteps the get_settings() lru_cache hazard).
        _repo_root = Path(__file__).resolve().parent.parent
        _result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            env={
                **os.environ,
                "DATABASE_URL": url,
                "MIGRATION_DATABASE_URL": url,
            },
            cwd=str(_repo_root),
            capture_output=True,
            text=True,
            timeout=120,
        )
        if _result.returncode != 0:
            pytest.fail(
                "alembic upgrade head failed in real_db fixture:\n"
                f"stdout:\n{_result.stdout}\n\nstderr:\n{_result.stderr}"
            )

        await apply_rls_policies(owner_engine)

        async with owner_engine.begin() as conn:
            await conn.execute(text(
                "DO $$ BEGIN "
                "IF NOT EXISTS (SELECT 1 FROM pg_roles "
                "WHERE rolname = 'cyrenza_test_app') THEN "
                "CREATE ROLE cyrenza_test_app LOGIN PASSWORD 'cyrenza_test'; "
                "END IF; END $$"
            ))
            await conn.execute(text(
                "GRANT USAGE ON SCHEMA public TO cyrenza_test_app"
            ))
            await conn.execute(text(
                "GRANT SELECT, INSERT, UPDATE, DELETE "
                "ON ALL TABLES IN SCHEMA public TO cyrenza_test_app"
            ))
            await conn.execute(text(
                "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public "
                "TO cyrenza_test_app"
            ))
            await conn.execute(text(
                "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles "
                "WHERE rolname = 'cyrenza_test_worker') THEN "
                "CREATE ROLE cyrenza_test_worker LOGIN PASSWORD 'cyrenza_test_worker'; END IF; END $$"
            ))
            await conn.execute(text(
                "GRANT USAGE ON SCHEMA public TO cyrenza_test_worker"
            ))
            await conn.execute(text(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                "IN SCHEMA public TO cyrenza_test_worker"
            ))
            await conn.execute(text(
                "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public "
                "TO cyrenza_test_worker"
            ))

        app_url = make_url(url).set(
            username="cyrenza_test_app",
            password="cyrenza_test",
        ).render_as_string(hide_password=False)
        engine = create_async_engine(app_url, pool_pre_ping=True)
        _register_rls_hooks(engine)

        session_factory = async_sessionmaker(engine, expire_on_commit=False)
        worker_url = make_url(url).set(
            username="cyrenza_test_worker",
            password="cyrenza_test_worker",
        ).render_as_string(hide_password=False)
        worker_engine = create_async_engine(worker_url, pool_pre_ping=True)
        worker_factory = async_sessionmaker(worker_engine, expire_on_commit=False)

        async with worker_factory() as session:
            async with session.begin():
                for tid in (TENANT_A, TENANT_B):
                    # Fixtures must obey the same tenant predicate as workers;
                    # their former global seeding privilege has been removed.
                    await session.flush()
                    await session.execute(
                        text("SELECT set_config('app.current_tenant_id', :tenant, true)"),
                        {"tenant": tid},
                    )
                    session.add(TenantRow(id=tid, name=tid, slug=tid, plan="enterprise"))
                    # Flush between parent and child rows so FKs (tenants.id,
                    # users.id, workspaces.id) resolve before the dependent
                    # inserts hit the wire.
                    await session.flush()
                    session.add(UserRow(
                        id=f"user-{tid}", tenant_id=tid,
                        email=f"u@{tid}.example", username=f"u-{tid}",
                        password_hash="x", role="owner", status="active",
                        email_verified=True,
                    ))
                    await session.flush()
                    session.add(WorkspaceRow(
                        id=f"ws-{tid}", tenant_id=tid, name="ws", slug="ws",
                        owner_id=f"user-{tid}", is_personal=True,
                    ))
                    await session.flush()
                    session.add(WorkspaceMemberRow(
                        id=f"wm-{tid}", tenant_id=tid,
                        workspace_id=f"ws-{tid}", user_id=f"user-{tid}",
                        role="owner",
                    ))
                    session.add(ConversationRow(
                        id=f"conv-{tid}", tenant_id=tid, user_id=f"user-{tid}",
                        workspace_id=f"ws-{tid}", title=f"conv {tid}",
                    ))
                    session.add(MessageRow(
                        id=f"msg-{tid}", tenant_id=tid,
                        conversation_id=f"conv-{tid}", role="user",
                        content=f"hello from {tid}", sequence=0,
                    ))
                    await session.flush()
                    session.add(VaultFileRow(
                        id=f"vf-{tid}", tenant_id=tid,
                        workspace_id=f"ws-{tid}", owner_id=f"user-{tid}",
                        filename=f"f-{tid}.txt",
                        storage_path=f"/{tid}/f.txt",
                        document_type="text", size_bytes=10, status="ready",
                    ))
                    session.add(MemoryRow(
                        id=f"mem-{tid}", tenant_id=tid,
                        user_id=f"user-{tid}", workspace_id=f"ws-{tid}",
                        content=f"memory for {tid}", memory_type="fact",
                        importance=0.5, entities=[],
                    ))

        yield engine, session_factory

    finally:
        clear_current_tenant()
        if engine is not None:
            await engine.dispose()
        if "worker_engine" in locals():
            await worker_engine.dispose()
        await owner_engine.dispose()


async def _query_count(session, model) -> int:
    result = await session.execute(select(model))
    return len(result.scalars().all())


async def _query_ids(session, model) -> list[str]:
    result = await session.execute(select(model))
    return sorted(row.id for row in result.scalars().all())


@pytest.mark.asyncio
async def test_select_returns_only_active_tenant_rows(real_db):
    """The classic 'forgot the WHERE clause' attack — verify RLS catches it."""
    from cyrenza.db import set_current_tenant
    from cyrenza.models import (
        ConversationRow,
        MemoryRow,
        MessageRow,
        TenantRow,
        VaultFileRow,
        WorkspaceMemberRow,
    )

    _engine, session_factory = real_db

    set_current_tenant(TENANT_A)
    async with session_factory() as session:
        for model in (
            TenantRow, WorkspaceMemberRow, ConversationRow, MessageRow,
            MemoryRow, VaultFileRow,
        ):
            ids = await _query_ids(session, model)
            assert len(ids) == 1, f"{model.__name__}: leaked rows {ids}"
            assert ids[0].endswith(TENANT_A), f"{model.__name__}: wrong row {ids}"

    set_current_tenant(TENANT_B)
    async with session_factory() as session:
        for model in (
            TenantRow, WorkspaceMemberRow, ConversationRow, MessageRow,
            MemoryRow, VaultFileRow,
        ):
            ids = await _query_ids(session, model)
            assert len(ids) == 1
            assert ids[0].endswith(TENANT_B)


@pytest.mark.asyncio
async def test_insert_with_other_tenants_id_fails(real_db):
    """Tenant A authenticated cannot insert a row claiming to belong to tenant B."""
    from cyrenza.db import set_current_tenant
    from cyrenza.models import MemoryRow

    _engine, session_factory = real_db

    set_current_tenant(TENANT_A)
    async with session_factory() as session:
        async with session.begin():
            session.add(MemoryRow(
                id="mem-attack", tenant_id=TENANT_B,  # B, not A
                user_id=f"user-{TENANT_A}", workspace_id=f"ws-{TENANT_A}",
                content="cross-tenant write attempt",
                memory_type="fact", importance=0.5, entities=[],
            ))
            with pytest.raises(DBAPIError):
                # WITH CHECK fails on commit (or earlier on flush)
                await session.flush()


@pytest.mark.asyncio
async def test_update_cannot_touch_other_tenant_rows(real_db):
    """Tenant A cannot update tenant B's rows even with explicit ID."""
    from cyrenza.db import set_current_tenant
    from cyrenza.models import MemoryRow

    _engine, session_factory = real_db

    set_current_tenant(TENANT_A)
    async with session_factory() as session:
        async with session.begin():
            # Direct UPDATE bypassing the ORM — most pessimistic test.
            result = await session.execute(text(
                "UPDATE memories SET content = 'hacked' WHERE id = :id"
            ), {"id": f"mem-{TENANT_B}"})
            # RLS makes the row invisible — UPDATE matches zero rows.
            assert result.rowcount == 0

    # Confirm tenant B's row is unchanged when read with B's context.
    set_current_tenant(TENANT_B)
    async with session_factory() as session:
        row = await session.get(MemoryRow, f"mem-{TENANT_B}")
        assert row is not None
        assert row.content == f"memory for {TENANT_B}"


@pytest.mark.asyncio
async def test_delete_cannot_touch_other_tenant_rows(real_db):
    """Same for DELETE — RLS makes other tenant's rows invisible to the predicate."""
    from cyrenza.db import set_current_tenant
    from cyrenza.models import MemoryRow

    _engine, session_factory = real_db

    set_current_tenant(TENANT_A)
    async with session_factory() as session:
        async with session.begin():
            result = await session.execute(text(
                "DELETE FROM memories WHERE id = :id"
            ), {"id": f"mem-{TENANT_B}"})
            assert result.rowcount == 0

    set_current_tenant(TENANT_B)
    async with session_factory() as session:
        row = await session.get(MemoryRow, f"mem-{TENANT_B}")
        assert row is not None


@pytest.mark.asyncio
async def test_no_tenant_context_returns_zero_rows(real_db):
    """Without a tenant context set, RLS hides everything."""
    from cyrenza.db import clear_current_tenant
    from cyrenza.models import MemoryRow, TenantRow, WorkspaceMemberRow

    _engine, session_factory = real_db
    clear_current_tenant()

    async with session_factory() as session:
        for model in (TenantRow, WorkspaceMemberRow, MemoryRow):
            ids = await _query_ids(session, model)
            assert ids == [], f"{model.__name__} leaked with no tenant context"


@pytest.mark.asyncio
async def test_application_settable_guc_cannot_bypass_rls(real_db):
    """A custom setting controlled by application SQL grants no access."""
    from cyrenza.db import clear_current_tenant
    from cyrenza.models import MemoryRow

    _engine, session_factory = real_db
    clear_current_tenant()

    async with session_factory() as session:
        async with session.begin():
            await session.execute(text("SET LOCAL app.untrusted_flag = 'true'"))
            ids = await _query_ids(session, MemoryRow)
            assert ids == []


@pytest.mark.asyncio
async def test_join_does_not_leak_across_tenants(real_db):
    """A JOIN through workspace_id (no tenant_id on join column) still respects
    per-table RLS on each side."""
    from cyrenza.db import set_current_tenant

    _engine, session_factory = real_db

    set_current_tenant(TENANT_A)
    async with session_factory() as session:
        # workspaces RLS should hide tenant B's workspace; the join then has
        # nothing to match against tenant B's conversations either.
        result = await session.execute(text(
            "SELECT c.id FROM conversations c "
            "JOIN workspaces w ON c.workspace_id = w.id"
        ))
        rows = [r[0] for r in result]
        assert len(rows) == 1
        assert rows[0].endswith(TENANT_A)


@pytest.mark.asyncio
async def test_guc_is_visible_inside_application_transaction(real_db):
    """Targeted regression for the begin-event RLS hook.

    Pre-fix the hook ran on ``checkout`` with ``set_config(..., true)``. asyncpg
    runs ``cursor.execute`` outside any explicit transaction, so the LOCAL GUC
    landed in an autocommit micro-txn and was discarded before the application
    transaction even started. ``current_setting('app.current_tenant_id', true)``
    then returned '' inside the real query, so RLS predicates silently failed
    open or denied everything depending on policy shape.

    The fix moves the listener to ``begin`` so the GUC is set inside the real
    transaction. This test proves that — and that the binding survives across
    multiple statements in the same transaction, which is the actual contract
    every RLS predicate depends on.
    """
    from cyrenza.db import set_current_tenant

    _engine, session_factory = real_db

    set_current_tenant(TENANT_A)
    async with session_factory() as session:
        async with session.begin():
            for _ in range(3):
                result = await session.execute(text(
                    "SELECT current_setting('app.current_tenant_id', true)"
                ))
                assert result.scalar() == TENANT_A, (
                    "GUC must be visible to every statement in the txn — "
                    "this is the contract RLS USING clauses depend on"
                )


@pytest.mark.asyncio
async def test_postgres_work_authority_fails_closed_for_multi_deal_walls(real_db):
    """The production PostgreSQL path must authorize an exact Vault version
    from every Deal relationship before Work or any derived representation is
    returned."""
    from cyrenza.cre.work_authority import (
        WorkEvidenceAccessError,
        create_work,
        get_authorized_work,
    )
    from cyrenza.db import set_current_tenant
    from cyrenza.models import DealDocumentRow, DealRow, WallRow

    _engine, session_factory = real_db
    user_id = f"user-{TENANT_A}"
    workspace_id = f"ws-{TENANT_A}"
    file_id = f"vf-{TENANT_A}"
    visible_deal_id = "pg-wall-visible-deal"
    hidden_deal_id = "pg-wall-hidden-deal"

    set_current_tenant(TENANT_A)
    async with session_factory() as session:
        async with session.begin():
            session.add_all([
                DealRow(
                    id=visible_deal_id,
                    tenant_id=TENANT_A,
                    workspace_id=workspace_id,
                    name="Visible acquisition",
                    deal_type="acquisition",
                    stage="underwriting",
                    status="active",
                    currency="USD",
                    created_by_user_id=user_id,
                ),
                DealRow(
                    id=hidden_deal_id,
                    tenant_id=TENANT_A,
                    workspace_id=workspace_id,
                    name="Restricted acquisition",
                    deal_type="acquisition",
                    stage="underwriting",
                    status="active",
                    currency="USD",
                    created_by_user_id=user_id,
                ),
                WallRow(
                    tenant_id=TENANT_A,
                    name="PostgreSQL Work wall",
                    entity_type="deal",
                    side_a_user_ids=[user_id],
                    side_a_entity_ids=[visible_deal_id],
                    side_b_user_ids=["restricted-team-user"],
                    side_b_entity_ids=[hidden_deal_id],
                    active=True,
                ),
            ])
            # Persist protected Deals before their relationship rows. The
            # frozen PostgreSQL baseline enforces this foreign key even when
            # the ORM unit-of-work contains only scalar IDs and no relationship
            # attributes from which to infer insert ordering.
            await session.flush()
            session.add(DealDocumentRow(
                tenant_id=TENANT_A,
                workspace_id=workspace_id,
                deal_id=visible_deal_id,
                vault_file_id=file_id,
                document_kind="other",
                linked_by_user_id=user_id,
            ))
            await session.flush()
            work = await create_work(
                session,
                tenant_id=TENANT_A,
                workspace_id=workspace_id,
                user_id=user_id,
                assignment_type="structured_evidence_review",
                title="Permissioned evidence review",
                purpose="Establish the material terms from admitted evidence.",
                subjects=[{
                    "subject_type": "document",
                    "subject_id": file_id,
                    "role": "primary",
                }],
                expected_outputs=["source-connected review"],
                responsibility_manifest={
                    "cyrenza_produces": ["reviewable work"],
                    "client_provides": ["complete evidence"],
                    "client_retains": ["professional judgment"],
                },
                evidence=[{"vault_file_id": file_id, "role": "primary"}],
            )
            work_id = str(work.id)
            session.add(DealDocumentRow(
                tenant_id=TENANT_A,
                workspace_id=workspace_id,
                deal_id=hidden_deal_id,
                vault_file_id=file_id,
                document_kind="other",
                linked_by_user_id=user_id,
            ))
            await session.flush()

            with pytest.raises(WorkEvidenceAccessError):
                await get_authorized_work(
                    session,
                    work_id=work_id,
                    tenant_id=TENANT_A,
                    user_id=user_id,
                    caller_role="owner",
                )
            from types import SimpleNamespace

            from fastapi import HTTPException

            from cyrenza.cre.deal_documents import DealDocumentTargetNotFoundError, link_vault_file_to_deal
            from cyrenza.routers.cre_precedents import _compose_performance_learning
            from cyrenza.security.deal_access import require_deal_access

            auth = SimpleNamespace(tenant_id=TENANT_A,user_id=user_id,role="owner")
            with pytest.raises(HTTPException) as denial:
                await require_deal_access(deal_id=hidden_deal_id,auth=auth,session=session)
            assert denial.value.status_code==404
            visible = await require_deal_access(deal_id=visible_deal_id,auth=auth,session=session)
            with pytest.raises(DealDocumentTargetNotFoundError):
                await link_vault_file_to_deal(session,deal=visible,vault_file_id=file_id,
                    document_kind="other",linked_by_user_id=user_id,linked_by_tenant_role="owner")
            # A publishable visible period cannot launder the restricted
            # transaction's underwriting through a baseline reference.
            with pytest.raises(HTTPException) as publication_denial:
                await _compose_performance_learning(session, auth=auth,
                    period=SimpleNamespace(tenant_id=TENANT_A), property_row=None, work=None,
                    deal=visible, review=SimpleNamespace(baseline_deal_id=hidden_deal_id), detail=True)
            assert publication_denial.value.status_code==404
