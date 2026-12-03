"""Native snapshots use actual Vault reservation, quarantine and versioning.

Local object storage and structural security screening are real. Parsing and
embedding are controlled; these tests do not exercise an installed Office host.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from cyrenza.models import ConversationRow, MessageRow, PendingIngestionRow, VaultFileRow
from cyrenza.vault.ingestion_task import ingest_vault_file, store_and_ingest
from cyrenza.vault.storage import read_file_bytes


@pytest_asyncio.fixture
async def native_capture(db_session, seed_storage_identity, tmp_path, monkeypatch):
    from cyrenza.config import get_settings
    from cyrenza.vault.parser_boundary import IsolatedTextResult

    await seed_storage_identity(db_session, tenant_id="native-firm", user_id="native-user",
        workspace_id="native-account")
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_backend", "local")
    monkeypatch.setattr(settings, "local_storage_path", str(tmp_path / "objects"))
    monkeypatch.setattr(settings, "vault_malware_scan_mode", "structural")
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    monkeypatch.setattr("cyrenza.db._worker_session_factory", factory)
    # Intake still creates its durable PendingIngestionRow. Advance it explicitly
    # so the test can inspect the quarantine/currentness boundary before parsing.
    monkeypatch.setattr("cyrenza.observability.task_manager.spawn", lambda _name, coroutine: coroutine.close())

    async def parse(storage_path, document_type, *, backend=None, **kwargs):
        content = await read_file_bytes(storage_path, backend=backend)
        return IsolatedTextResult(text=content.decode(), extraction_method="digital",
            ocr_used=False, pages=())

    monkeypatch.setattr("cyrenza.vault.parser_boundary.extract_text_isolated", parse)
    index = AsyncMock(return_value=1)
    monkeypatch.setattr("cyrenza.rag.ingestion.ingest_document", index)
    monkeypatch.setattr("cyrenza.knowledge.document_graph.extract_and_store_entities", AsyncMock())
    return db_session, factory, index


def _capture(**changes):
    return {
        "filename": "Operating results.txt", "content_bytes": b"September actual expenses: USD 125000.",
        "doc_type": "txt", "tenant_id": "native-firm", "workspace_id": "native-account",
        "user_id": "native-user", "folder": None,
        "source_lineage": "binding-verified-by-native-service:sheet:results",
        "provenance_source": "user_upload", "firm_knowledge_class": "external_reference",
        **changes,
    }


async def _ingest(session, identifier):
    pending = await session.scalar(select(PendingIngestionRow).where(PendingIngestionRow.file_id == identifier))
    await session.commit()
    await ingest_vault_file(pending_id=pending.id)
    return await session.get(VaultFileRow, identifier, populate_existing=True)


@pytest.mark.asyncio
async def test_native_capture_reuses_snapshot_and_preserves_current_until_clean_replacement(native_capture):
    session, _, index = native_capture
    first = await store_and_ingest(session=session, **_capture())
    assert await store_and_ingest(session=session, **_capture()) == first
    initial = await session.get(VaultFileRow, first)
    assert initial.status == "quarantined" and initial.security_status == "pending"
    assert initial.metadata_["source_lineage"] == _capture()["source_lineage"]
    assert "source_connector_id" not in initial.metadata_
    assert await read_file_bytes(initial.storage_path, backend=initial.storage_backend) == _capture()["content_bytes"]
    initial = await _ingest(session, first)
    assert initial.status == "ready" and initial.security_status == "clean" and initial.is_indexed
    original_path = initial.storage_path

    session.add(ConversationRow(id="native-conversation", tenant_id="native-firm",
        workspace_id="native-account", user_id="native-user"))
    await session.flush()
    session.add(MessageRow(id="native-answer", tenant_id="native-firm",
        conversation_id="native-conversation", role="assistant", sequence=1,
        content="Expense variance: USD 25000.", metadata_={"context_receipt": {
            "items": [{"source_file_id": first}]}}))
    await session.commit()

    revised = _capture(filename="Renamed workbook section.txt",
        content_bytes=b"September corrected actual expenses: USD 115000.")
    second = await store_and_ingest(session=session, **revised)
    assert await store_and_ingest(session=session, **revised) == second
    candidate = await session.get(VaultFileRow, second)
    await session.refresh(initial)
    assert candidate.parent_file_id == first and candidate.version == 2
    assert initial.is_latest and not candidate.is_latest
    assert candidate.status == "quarantined"
    assert not (await session.get(MessageRow, "native-answer")).metadata_.get("stale")

    candidate = await _ingest(session, second)
    await session.refresh(initial)
    answer = await session.get(MessageRow, "native-answer", populate_existing=True)
    assert candidate.status == "ready" and candidate.security_status == "clean" and candidate.is_indexed
    assert candidate.is_latest and not initial.is_latest
    assert answer.metadata_["stale"] is True
    assert answer.metadata_["source_replacement"]["replacement_file_id"] == second
    assert answer.content == "Expense variance: USD 25000."
    assert await read_file_bytes(original_path, backend=initial.storage_backend) == _capture()["content_bytes"]
    assert await read_file_bytes(candidate.storage_path, backend=candidate.storage_backend) == revised["content_bytes"]
    assert await session.scalar(select(func.count()).select_from(VaultFileRow)) == 2
    assert await session.scalar(select(func.count()).select_from(PendingIngestionRow)) == 2
    assert index.await_count == 2


@pytest.mark.asyncio
async def test_rejected_native_replacement_cannot_displace_clean_snapshot(native_capture):
    session, _, index = native_capture
    first = await store_and_ingest(session=session, **_capture())
    initial = await _ingest(session, first)
    unsafe = _capture(content_bytes=b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*")
    second = await store_and_ingest(session=session, **unsafe)
    candidate = await _ingest(session, second)
    await session.refresh(initial)
    assert candidate.status == "rejected" and candidate.security_status == "rejected"
    assert initial.is_latest and not candidate.is_latest
    assert await store_and_ingest(session=session, **unsafe) == second
    assert (await session.get(VaultFileRow, second)).status == "rejected"
    assert index.await_count == 1


@pytest.mark.asyncio
async def test_failed_native_upload_reuses_reserved_file_object_and_ingestion(native_capture, monkeypatch):
    from cyrenza.vault import storage

    session, _, _ = native_capture
    upload = storage.upload_bytes
    monkeypatch.setattr(storage, "upload_bytes", AsyncMock(side_effect=OSError("controlled storage failure")))
    with pytest.raises(OSError, match="controlled storage failure"):
        await store_and_ingest(session=session, **_capture())
    failed = await session.scalar(select(VaultFileRow))
    identifier, object_key = failed.id, failed.storage_path
    assert failed.status == "failed"
    assert await session.scalar(select(func.count()).select_from(PendingIngestionRow)) == 0
    monkeypatch.setattr(storage, "upload_bytes", upload)
    assert await store_and_ingest(session=session, **_capture()) == identifier
    assert await store_and_ingest(session=session, **_capture()) == identifier
    assert (await session.get(VaultFileRow, identifier)).storage_path == object_key
    assert await read_file_bytes(object_key, backend="local") == _capture()["content_bytes"]
    assert await session.scalar(select(func.count()).select_from(VaultFileRow)) == 1
    assert await session.scalar(select(func.count()).select_from(PendingIngestionRow)) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("scope", ["lineage", "owner", "account", "firm"])
async def test_native_lineage_is_scoped_not_filename_based(native_capture, seed_storage_identity, scope):
    from cyrenza.models import UserRow, WorkspaceRow

    session, _, _ = native_capture
    first = await store_and_ingest(session=session, **_capture())
    changes = {}
    if scope == "lineage":
        changes["source_lineage"] = "a-different-verified-binding:sheet:results"
    elif scope == "owner":
        session.add(UserRow(id="native-colleague", tenant_id="native-firm",
            email="colleague@example.test", status="active", role="user"))
        await session.commit()
        changes["user_id"] = "native-colleague"
    elif scope == "account":
        # A historical non-private storage boundary remains possible in the
        # schema; native intake must not merge it with the actor's private one.
        session.add(WorkspaceRow(id="another-native-account", tenant_id="native-firm",
            owner_id="native-user", name="Retained account", slug="retained-account",
            is_personal=False))
        await session.commit()
        changes["workspace_id"] = "another-native-account"
    else:
        await seed_storage_identity(session, tenant_id="another-native-firm", user_id="another-native-user",
            workspace_id="another-native-account")
        changes.update(tenant_id="another-native-firm", user_id="another-native-user",
            workspace_id="another-native-account")
    second = await store_and_ingest(session=session, **_capture(**changes))
    assert second != first
    candidate = await session.get(VaultFileRow, second)
    assert candidate.parent_file_id is None and candidate.version == 1
    assert await session.scalar(select(func.count()).select_from(VaultFileRow)) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("lineage", ["", " ", "x" * 201, " leading", "trailing ", "null\x00byte", "line\nbreak"])
async def test_invalid_native_lineage_rejected_before_storage(native_capture, lineage):
    session, _, _ = native_capture
    with pytest.raises(ValueError, match="lineage"):
        await store_and_ingest(session=session, **_capture(source_lineage=lineage))
    assert await session.scalar(select(func.count()).select_from(VaultFileRow)) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("connector_field", ["source_connector", "source_connector_id", "source_reference"])
@pytest.mark.parametrize("value", ["gmail", ""])
async def test_native_lineage_cannot_masquerade_as_connector(native_capture, connector_field, value):
    session, _, _ = native_capture
    with pytest.raises(ValueError, match="impersonate"):
        await store_and_ingest(session=session, **_capture(**{connector_field: value}))
    assert await session.scalar(select(func.count()).select_from(VaultFileRow)) == 0
