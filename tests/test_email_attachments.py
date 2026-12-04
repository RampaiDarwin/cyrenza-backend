"""Provider HTTP/model are controlled; intake uses the real durable file path.

These tests prove quarantine, admission and retry boundaries, not scanner/OCR
quality or real Google/Microsoft consent. No mailbox or founder data is used.
"""
from __future__ import annotations

import hashlib
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from cyrenza.models import ConnectorConfigRow, MessageRow, PendingIngestionRow, VaultFileRow
from tests.test_email_instructions import mail_case  # noqa: F401

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("controlled_prose_review")]


@pytest.fixture
async def attachment_case(mail_case, monkeypatch, tmp_path):  # noqa: F811
    from cyrenza.config import get_settings
    from cyrenza.observability.task_manager import spawn

    monkeypatch.setattr(get_settings(), "storage_backend", "local")
    monkeypatch.setattr(get_settings(), "local_storage_path", str(tmp_path))
    # Keep the actual durable ingestion receipt; execute the worker separately.
    monkeypatch.setattr("cyrenza.observability.task_manager.spawn",
        lambda name, coroutine: coroutine.close() if name.startswith("vault_ingest:") else spawn(name, coroutine))
    mail_case.state.files = [{"id": "file-one", "filename": "terms.txt", "content": b"Loan fee is unknown; obtain a revised proposal."}]
    return mail_case


async def _files(case):
    async with case.factory() as db:
        return list((await db.scalars(select(VaultFileRow).order_by(VaultFileRow.id))).all())


async def _mark_processed(case, *, index="indexed", security="clean"):
    # Deliberately controlled worker outcome. Separate infrastructure tests own
    # scanner/parser quality; this must not become a production scan bypass.
    async with case.factory() as db:
        for row in (await db.scalars(select(VaultFileRow))).all():
            row.status, row.security_status = "ready", security
            row.is_indexed, row.indexing_status = index == "indexed", index
        await db.commit()


async def test_capture_is_durable_and_retry_waits_for_all_screened_evidence(attachment_case):
    from cyrenza.vault.storage import read_file_bytes

    case = attachment_case
    case.state.files.append({"id": "file-two", "filename": "budget.csv", "content": b"Expense,Budget\nUtilities,24000\n"})
    for _ in range(2):
        waiting = await case.receive()
        assert waiting.state == "pending" and waiting.response is None
    assert case.model.count() == 0
    files = await _files(case)
    assert len(files) == 2
    expected = {file["filename"]: file["content"] for file in case.state.files}
    for row in files:
        assert row.owner_id == case.actor.user_id and row.folder_id is None
        assert row.status == "quarantined" and row.security_status == "pending"
        assert row.metadata_["firm_knowledge_class"] == "unclassified"
        assert row.storage_path.startswith("quarantine/")
        payload = await read_file_bytes(row.storage_path, backend=row.storage_backend)
        assert payload == expected[row.filename]
        assert row.content_hash == hashlib.sha256(payload).hexdigest()
    async with case.factory() as db:
        assert await db.scalar(select(func.count()).select_from(PendingIngestionRow)) == 2
        assert await db.scalar(select(func.count()).select_from(MessageRow)) == 1
    await _mark_processed(case)
    first = await case.receive()
    assert first.state == "completed" and case.model.count() == 1
    repeat = await case.receive()
    assert repeat.duplicate and repeat.instruction_id == first.instruction_id and case.model.count() == 1
    assert len(await _files(case)) == 2
    async with case.factory() as db:
        instruction = await db.get(MessageRow, first.instruction_id)
        assert set(instruction.attachments["vault_file_ids"]) == {row.id for row in files}


@pytest.mark.parametrize("outcome", ["rejected", "failed", "unsupported", "not_clean"])
async def test_bad_or_unready_attachment_never_reaches_model(attachment_case, outcome):
    case = attachment_case
    assert (await case.receive()).state == "pending"
    await _mark_processed(case, index=outcome if outcome in {"failed", "unsupported"} else "indexed",
        security="rejected" if outcome == "rejected" else "pending" if outcome == "not_clean" else "clean")
    if outcome == "not_clean":
        assert (await case.receive()).state == "pending"
    else:
        with pytest.raises(HTTPException) as error:
            await case.receive()
        assert error.value.detail["code"] == f"email_evidence_{'rejected' if outcome == 'rejected' else 'failed'}"
    assert case.model.count() == 0 and not case.state.posts


@pytest.mark.parametrize("problem", ["bad_magic", "executable", "corrupt_base64", "oversize", "too_many", "duplicate_id"])
async def test_invalid_attachment_batch_writes_nothing(attachment_case, problem, monkeypatch):
    from cyrenza.connectors.email import channel

    case = attachment_case
    item = case.state.files[0]
    if problem == "bad_magic":
        item["filename"] = "lease.pdf"
    elif problem == "executable":
        item["filename"] = "run.exe"
    elif problem == "corrupt_base64":
        item["encoded"] = "!!!not base64!!!"
    elif problem == "oversize":
        monkeypatch.setattr(channel, "MAX_SOURCE_FILE_BYTES", 10)
    elif problem == "too_many":
        monkeypatch.setattr(channel, "MAX_SOURCE_ATTACHMENTS", 0)
    else:
        case.state.files.append(dict(item))
    with pytest.raises(HTTPException) as error:
        await case.receive()
    assert error.value.status_code in {413, 422}
    assert await _files(case) == [] and case.model.count() == 0


async def test_changed_attachment_conflicts_with_existing_instruction(attachment_case):
    case = attachment_case
    assert (await case.receive()).state == "pending"
    await _mark_processed(case)
    await case.receive()
    case.state.files[0]["content"] = b"Loan fee is confirmed at USD 50000, changed evidence."
    with pytest.raises(HTTPException) as conflict:
        await case.receive()
    assert conflict.value.status_code == 409
    assert case.model.count() == 1 and len(await _files(case)) == 1


async def test_retry_cannot_restore_a_removed_attachment(attachment_case):
    from datetime import UTC, datetime

    case = attachment_case
    assert (await case.receive()).state == "pending"
    async with case.factory() as db:
        row = await db.scalar(select(VaultFileRow))
        row.deleted_at = datetime.now(UTC)
        await db.commit()
    with pytest.raises(HTTPException) as missing:
        await case.receive()
    assert missing.value.status_code == 404
    assert len(await _files(case)) == 1 and case.model.count() == 0


async def test_corrective_message_keeps_conversation_and_prior_source_bytes(attachment_case):
    from cyrenza.vault.storage import read_file_bytes

    case = attachment_case
    assert (await case.receive()).state == "pending"
    await _mark_processed(case)
    first = await case.receive()
    original = (await _files(case))[0]
    old_bytes = await read_file_bytes(original.storage_path, backend=original.storage_backend)
    case.state.files[0]["content"] = b"Corrected proposal: the previously unknown fee is USD 50000."
    waiting = await case.receive("message-correction", "Use the corrected proposal for the same work.")
    assert waiting.state == "pending" and case.model.count() == 1
    await _mark_processed(case)
    correction = await case.receive("message-correction", "Use the corrected proposal for the same work.")
    assert correction.conversation_id == first.conversation_id and case.model.count() == 2
    assert len(await _files(case)) == 2
    assert await read_file_bytes(original.storage_path, backend=original.storage_backend) == old_bytes
    # A matching filename is not authority to replace or delete prior evidence.
    assert all(row.parent_file_id is None and row.version == 1 for row in await _files(case))


async def test_partial_storage_failure_reuses_prior_file_reservation(attachment_case, monkeypatch):
    from cyrenza.vault.storage import upload_bytes

    case = attachment_case
    case.state.files.append({"id": "file-two", "filename": "second.txt", "content": b"Second source with an explicit unknown input."})
    upload = AsyncMock(side_effect=[None, RuntimeError("controlled object outage")])
    monkeypatch.setattr("cyrenza.vault.storage.upload_bytes", upload)
    assert (await case.receive()).state == "pending"
    prior = {row.id for row in await _files(case)}
    monkeypatch.setattr("cyrenza.vault.storage.upload_bytes", upload_bytes)
    assert (await case.receive()).state == "pending"
    assert {row.id for row in await _files(case)} == prior and case.model.count() == 0


async def test_connection_revoked_during_intake_blocks_admission(attachment_case, monkeypatch):
    from cyrenza.vault.ingestion_task import store_and_ingest

    case = attachment_case

    async def revoking_store(**kwargs):
        identifier = await store_and_ingest(**kwargs)
        db = kwargs["session"]
        row = await db.get(VaultFileRow, identifier)
        row.status, row.security_status, row.is_indexed = "ready", "clean", True
        (await db.get(ConnectorConfigRow, "mail-connection")).is_active = False
        await db.commit()
        return identifier

    monkeypatch.setattr("cyrenza.vault.ingestion_task.store_and_ingest", revoking_store)
    with pytest.raises(HTTPException) as denied:
        await case.receive()
    assert denied.value.status_code in {403, 404} and case.model.count() == 0


async def test_gmail_inline_attachment_uses_the_same_intake(attachment_case):
    case = attachment_case
    if case.state.provider != "gmail":
        pytest.skip("Gmail-specific inline MessagePartBody")
    case.state.files[0]["inline"] = True
    assert (await case.receive()).state == "pending"
    assert len(await _files(case)) == 1
    assert not any("/attachments/" in call.url.path for call in case.state.gets)


async def test_outlook_reference_attachment_is_not_followed(attachment_case):
    case = attachment_case
    if case.state.provider != "outlook":
        pytest.skip("Graph-specific reference attachment")
    case.state.files[0]["kind"] = "#microsoft.graph.referenceAttachment"
    with pytest.raises(HTTPException) as unsupported:
        await case.receive()
    assert unsupported.value.status_code == 422
    assert await _files(case) == [] and case.model.count() == 0
    assert not any("/attachments/" in call.url.path for call in case.state.gets)


async def test_outlook_inline_files_cannot_be_hidden_by_attachment_flag(attachment_case):
    case = attachment_case
    if case.state.provider != "outlook":
        pytest.skip("Graph hasAttachments excludes inline attachments")
    case.state.attachment_flag = False
    assert (await case.receive()).state == "pending"
    assert len(await _files(case)) == 1 and case.model.count() == 0


async def test_capture_timeout_starts_no_instruction_or_upload(attachment_case, monkeypatch):
    from cyrenza.connectors.email.channel import MailChannel

    case = attachment_case
    monkeypatch.setattr(MailChannel, "read_attachments", AsyncMock(side_effect=TimeoutError))
    with pytest.raises(HTTPException) as failure:
        await case.receive()
    assert failure.value.status_code == 503
    assert "has not started" in failure.value.detail
    assert await _files(case) == [] and case.model.count() == 0


async def test_outlook_incomplete_listing_is_not_partial_success(attachment_case, monkeypatch):
    from cyrenza.connectors.email.channel import MailChannel

    case = attachment_case
    if case.state.provider != "outlook":
        pytest.skip("Graph-specific paging boundary")
    original = MailChannel._get

    async def paged(self, url, **kwargs):
        data = await original(self, url, **kwargs)
        if url.endswith("/attachments"):
            data["@odata.nextLink"] = "https://attacker.invalid/steal-token"
        return data

    monkeypatch.setattr(MailChannel, "_get", paged)
    with pytest.raises(HTTPException) as failure:
        await case.receive()
    assert failure.value.status_code == 413
    assert await _files(case) == [] and case.model.count() == 0
    assert all(call.url.host != "attacker.invalid" for call in case.state.gets)


@pytest.mark.parametrize("evidence", ["plain", "malware", "unreadable_pdf"])
async def test_existing_worker_screens_and_parses_captured_bytes(attachment_case, monkeypatch, evidence):
    from cyrenza.config import get_settings
    from cyrenza.knowledge.auto_classifier import ClassificationResult
    from cyrenza.vault.ingestion_task import ingest_vault_file

    case = attachment_case
    if evidence == "malware":
        case.state.files[0]["content"] = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR controlled malware signature"
    elif evidence == "unreadable_pdf":
        case.state.files[0].update(filename="unreadable.pdf", content=b"%PDF-1.4\nThis is not a readable PDF document.")
    assert (await case.receive()).state == "pending"
    monkeypatch.setattr("cyrenza.db._worker_session_factory", case.factory)
    monkeypatch.setattr(get_settings(), "vault_malware_scan_mode", "structural")
    monkeypatch.setattr(get_settings(), "vault_parser_isolation_mode", "resource")
    classifier = AsyncMock(return_value=ClassificationResult("unclassified", 0.0))
    indexer = AsyncMock(return_value=1)
    monkeypatch.setattr("cyrenza.knowledge.auto_classifier.classify_document", classifier)
    monkeypatch.setattr("cyrenza.rag.ingestion.ingest_document", indexer)
    monkeypatch.setattr("cyrenza.knowledge.document_graph.extract_and_store_entities", AsyncMock(return_value=0))
    async with case.factory() as db:
        pending = await db.scalar(select(PendingIngestionRow))
        identifier = pending.id
    await ingest_vault_file(pending_id=identifier)
    row = (await _files(case))[0]
    if evidence == "plain":
        assert row.status == "ready" and row.security_status == "clean" and row.is_indexed
        assert indexer.await_args.kwargs["content"] == case.state.files[0]["content"].decode()
        assert row.storage_path.startswith("trusted/")
        assert (await case.receive()).state == "completed"
    else:
        with pytest.raises(HTTPException) as failure:
            await case.receive()
        assert failure.value.detail["code"] in {"email_evidence_rejected", "email_evidence_failed"}
        indexer.assert_not_awaited()
        assert case.model.count() == 0
