"""Portability includes native receipts without bypassing current evidence access.

These tests read the actual export ZIP and local evidence bytes. They do not
exercise Office, provider identity, hosted storage or retention-policy approval.
"""

from __future__ import annotations

import io
import json
import zipfile
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
import pytest_asyncio

from cyrenza.models import (
    ArtifactRow,
    ConversationRow,
    MessageRow,
    NativeContextRow,
    NativeEditRow,
    VaultFileRow,
)
from cyrenza.security.data_export import generate_user_export
from cyrenza.vault.storage import upload_bytes


@pytest_asyncio.fixture
async def native_export_case(db_session, seed_storage_identity, monkeypatch, tmp_path):
    from cyrenza.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "storage_backend", "local")
    monkeypatch.setattr(settings, "local_storage_path", str(tmp_path / "objects"))
    owner, tenant, workspace = "export-owner", "export-firm", "export-account"
    await seed_storage_identity(db_session, tenant_id=tenant, user_id=owner, workspace_id=workspace)
    await seed_storage_identity(db_session, tenant_id=tenant, user_id="export-colleague",
        workspace_id="export-colleague-account")
    await seed_storage_identity(db_session, tenant_id="other-export-firm", user_id="other-export-owner",
        workspace_id="other-export-account")
    db_session.add_all([
        ConversationRow(id="export-conversation", tenant_id=tenant, workspace_id=workspace, user_id=owner),
        ConversationRow(id="colleague-conversation", tenant_id=tenant,
            workspace_id="export-colleague-account", user_id="export-colleague"),
        ConversationRow(id="foreign-conversation", tenant_id="other-export-firm",
            workspace_id="other-export-account", user_id="other-export-owner"),
    ])
    await db_session.flush()
    snapshots = {}
    for identifier in ("base-capture", "current-capture", "observed-capture"):
        data = json.dumps({"text": f"Exact {identifier} professional content."}).encode()
        path = f"{tenant}/{identifier}.json"
        await upload_bytes(data, path, backend="local")
        db_session.add(VaultFileRow(id=identifier, tenant_id=tenant, workspace_id=workspace,
            owner_id=owner, filename=f"{identifier}.json", document_type="json", size_bytes=len(data),
            storage_path=path, storage_backend="local", status="ready", security_status="clean",
            is_latest=identifier == "current-capture", version=2 if identifier == "current-capture" else 1))
        snapshots[identifier] = data
    result_bytes = b"Current professional commentary."
    await upload_bytes(result_bytes, f"artifacts/{tenant}/export-result.txt", backend="local")
    db_session.add(ArtifactRow(id="export-result", tenant_id=tenant, workspace_id=workspace,
        conversation_id="export-conversation", title="Commentary", format="txt",
        storage_path=f"artifacts/{tenant}/export-result.txt", size_bytes=len(result_bytes)))
    await db_session.flush()
    db_session.add_all([
        NativeContextRow(id="export-context", tenant_id=tenant, workspace_id=workspace, owner_id=owner,
            conversation_id="export-conversation", host="word", object_key_hash="a" * 64,
            target_id="commentary-section", current_capture_file_id="current-capture",
            result_kind="artifact", result_id="export-result", content_hash="b" * 64,
            external_version="host-version-2", revision=2,
            metadata_={"provider_secret": "never-export-provider-secrets"}),
        NativeContextRow(id="colleague-context", tenant_id=tenant, workspace_id="export-colleague-account",
            owner_id="export-colleague", conversation_id="colleague-conversation", host="word",
            object_key_hash="c" * 64, target_id="private-colleague-target"),
        NativeContextRow(id="foreign-context", tenant_id="other-export-firm", workspace_id="other-export-account",
            owner_id="other-export-owner", conversation_id="foreign-conversation", host="word",
            object_key_hash="d" * 64, target_id="private-other-firm-target"),
    ])
    await db_session.flush()
    db_session.add(NativeEditRow(id="export-edit", tenant_id=tenant, owner_id=owner,
        context_id="export-context", idempotency_key="e" * 64, base_revision=1,
        base_capture_file_id="base-capture", observed_file_id="observed-capture",
        after_hash="f" * 64, status="applied",
        result_basis={"kind": "artifact", "id": "export-result", "fingerprint": "g" * 64},
        operation={"after": {"text": "Do not duplicate operation content in receipt export."}}))
    await db_session.commit()
    return SimpleNamespace(db=db_session, owner=owner, tenant=tenant, snapshots=snapshots)


async def _archive(case):
    return zipfile.ZipFile(io.BytesIO(await generate_user_export(case.owner, case.tenant, case.db)))


@pytest.mark.asyncio
async def test_portability_archive_contains_native_history_and_exact_capture_bytes(native_export_case):
    case = native_export_case
    with await _archive(case) as archive:
        assert {"native_contexts.json", "native_edits.json"} <= set(archive.namelist())
        contexts = json.loads(archive.read("native_contexts.json"))
        edits = json.loads(archive.read("native_edits.json"))
        assert [context["id"] for context in contexts] == ["export-context"]
        assert contexts[0]["target_id"] == "commentary-section"
        assert contexts[0]["revision"] == 2
        assert contexts[0]["external_version"] == "host-version-2"
        assert contexts[0]["current_capture_file_id"] == "current-capture"
        assert [edit["id"] for edit in edits] == ["export-edit"]
        assert edits[0]["status"] == "applied" and edits[0]["base_revision"] == 1
        assert edits[0]["base_capture_file_id"] == "base-capture"
        assert edits[0]["observed_file_id"] == "observed-capture"
        assert edits[0]["after_hash"] == "f" * 64
        assert "operation" not in edits[0] and "result_basis" not in edits[0]
        for identifier, data in case.snapshots.items():
            assert archive.read(f"files/{identifier}/{identifier}.json") == data
        assert archive.read("artifacts/export-result/Commentary.txt") == b"Current professional commentary."
        for name in archive.namelist():
            content = archive.read(name)
            assert b"private-colleague-target" not in content
            assert b"private-other-firm-target" not in content
            assert b"never-export-provider-secrets" not in content


@pytest.mark.asyncio
@pytest.mark.parametrize("unavailable", ["current-capture", "base-capture", "observed-capture", "export-result"])
async def test_native_receipt_export_rechecks_current_source_and_result_access(native_export_case, unavailable):
    case = native_export_case
    row = await case.db.get(ArtifactRow if unavailable == "export-result" else VaultFileRow, unavailable)
    row.deleted_at = datetime.now(UTC)
    await case.db.commit()
    with await _archive(case) as archive:
        contexts = json.loads(archive.read("native_contexts.json"))
        edits = json.loads(archive.read("native_edits.json"))
        assert edits == []
        assert [context["id"] for context in contexts] == (
            ["export-context"] if unavailable in {"base-capture", "observed-capture"} else [])
        if unavailable in case.snapshots:
            assert f"files/{unavailable}/{unavailable}.json" not in archive.namelist()
        else:
            assert "artifacts/export-result/Commentary.txt" not in archive.namelist()
    # Withholding revoked material does not destroy its preserved history.
    assert await case.db.get(NativeContextRow, "export-context") is not None
    assert await case.db.get(NativeEditRow, "export-edit") is not None


@pytest.mark.asyncio
async def test_native_export_cannot_recover_a_conversation_with_revoked_evidence(native_export_case):
    case = native_export_case
    case.db.add(MessageRow(id="revoked-basis-answer", tenant_id=case.tenant,
        conversation_id="export-conversation", role="assistant", sequence=1,
        content="Retained history is not a permanent evidence grant.",
        metadata_={"context_receipt": {"items": [{"source_file_id": "base-capture"}]}}))
    (await case.db.get(VaultFileRow, "base-capture")).deleted_at = datetime.now(UTC)
    await case.db.commit()
    with await _archive(case) as archive:
        assert json.loads(archive.read("native_contexts.json")) == []
        assert json.loads(archive.read("native_edits.json")) == []
        assert json.loads(archive.read("conversations.json")) == []
        assert json.loads(archive.read("artifacts.json")) == []


@pytest.mark.asyncio
async def test_export_without_native_work_has_explicit_empty_receipt_sections(db_session, seed_storage_identity):
    await seed_storage_identity(db_session, tenant_id="empty-export-firm", user_id="empty-export-owner",
        workspace_id="empty-export-account")
    raw = await generate_user_export("empty-export-owner", "empty-export-firm", db_session)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        assert json.loads(archive.read("native_contexts.json")) == []
        assert json.loads(archive.read("native_edits.json")) == []
