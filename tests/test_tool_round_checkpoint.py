"""Saved professional context and citations may not silently change on restart."""

import copy
import json

import pytest

from cyrenza.pipeline.prov_streaming import StreamCitationBuffer
from cyrenza.pipeline.stream_execution import tool_round_can_resume


@pytest.mark.asyncio
async def test_artifact_api_does_not_expose_private_completion_receipts(test_client):
    from cyrenza.models import ArtifactRow, ConversationRow
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    metadata = {
        "material_state":"conversation_working_material",
        "assistant_effect_receipt":{"tool_use_id":"private-tool-call", "request_hash":"private-hash"},
        "content_sha256":"a" * 64, "storage_receipt":{"location_fingerprint":"private-location"},
        "_authorization_references":[],
    }
    async with factory() as session:
        session.add(ConversationRow(id="receipt-api-conversation", tenant_id="test-tenant-456", workspace_id="test-ws-001", user_id="test-user-123"))
        await session.flush()
        session.add(ArtifactRow(id="receipt-api-document", tenant_id="test-tenant-456", workspace_id="test-ws-001", conversation_id="receipt-api-conversation",
                                title="Draft", format="docx", storage_path="controlled.docx", metadata_=metadata))
        await session.commit()
    response = await test_client.get("/v1/artifacts/receipt-api-document", headers=auth_headers())
    assert response.status_code == 200, response.text
    assert response.json()["metadata"] == {"material_state":"conversation_working_material"}
    assert "private-tool-call" not in response.text
    async with factory() as session:
        artifact = await session.get(ArtifactRow, "receipt-api-document")
        assert artifact.metadata_["assistant_effect_receipt"] == metadata["assistant_effect_receipt"]


def test_only_completed_standalone_drafts_gain_document_continuation():
    call = {"name":"professional_production", "input":{}, "result_is_error":False}
    assert tool_round_can_resume([{**call, "result_content":json.dumps({"artifact_id":"draft", "material_state":"conversation_working_material"})}])
    for state in ("authoritative_professional_work", "authoritative_deal_work", "accepted", ""):
        assert not tool_round_can_resume([{**call, "result_content":json.dumps({"artifact_id":"draft", "material_state":state})}])


def test_own_draft_history_is_not_confused_with_changed_input_context():
    from cyrenza.pipeline.stream_execution import continuation_context_hash

    call = {"name":"professional_production", "artifact":{"artifact_id":"new-draft"}}
    initial = {"items":[], "provider_states":{"artifacts":"empty"}}
    restored = {"items":[{"source_type":"artifact", "source_id":"new-draft"}], "provider_states":{"artifacts":"found"}}
    assert continuation_context_hash(initial, [call]) == continuation_context_hash(restored, [call])
    restored["items"].append({"source_type":"artifact", "source_id":"other-draft"})
    assert continuation_context_hash(initial, [call]) != continuation_context_hash(restored, [call])


def test_own_table_revision_is_verified_as_an_effect_not_changed_input():
    from cyrenza.pipeline.stream_execution import continuation_context_hash

    call = {"name": "tabular", "result_is_error": False, "result_content": json.dumps({
        "tabular_id": "same-table", "execution": {"run_id": "same-run", "status": "queued"}})}
    initial = {"items": [{"source_type": "tabular", "source_id": "same-table", "version": "2"},
        {"source_type": "vault", "source_id": "terms", "content_hash": "current-source"}],
        "provider_states": {"collection": "found"}}
    restored = copy.deepcopy(initial)
    restored["items"][0]["version"] = "5"
    assert continuation_context_hash(initial, [call]) == continuation_context_hash(restored, [call])
    # Input sources and unrelated work still participate in the receipt. The
    # changed table's exact post-effect basis is checked separately on restart.
    restored["items"][1]["content_hash"] = "changed-source"
    assert continuation_context_hash(initial, [call]) != continuation_context_hash(restored, [call])
    assert continuation_context_hash(initial, []) != continuation_context_hash(restored, [])


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["superseded", "parent-version", "governed", "no-hash"])
async def test_draft_version_and_authority_boundaries_fail_closed(change, monkeypatch):
    from types import SimpleNamespace

    from cyrenza.pipeline.stream_execution import verify_checkpoint_document

    receipt = {"backend":"local", "location_fingerprint":"controlled"}
    artifact = SimpleNamespace(metadata_={"material_state":"conversation_working_material", "storage_receipt":receipt, "content_sha256":"a"*64},
                               size_bytes=1, deal_id=None, parent_artifact_id=None, is_latest=True)
    monkeypatch.setattr("cyrenza.vault.storage.artifact_storage_receipt", lambda: receipt)
    if change == "superseded":
        artifact.is_latest = False
    elif change == "parent-version":
        artifact.parent_artifact_id = "previous-draft"
    elif change == "governed":
        artifact.deal_id = "deal"
    else:
        artifact.metadata_.pop("content_sha256")
    with pytest.raises(ValueError):
        await verify_checkpoint_document(artifact)


@pytest.mark.asyncio
async def test_draft_keeps_uncited_input_access_and_source_version_basis(test_client, tmp_path, monkeypatch):
    import hashlib
    from datetime import UTC, datetime

    from fastapi import HTTPException

    from cyrenza.auth.middleware import AuthContext
    from cyrenza.config import get_settings
    from cyrenza.models import ArtifactRow, ConversationRow, VaultFileRow
    from cyrenza.pipeline.stream_execution import continuation_basis
    from cyrenza.tools._artifact_persistence import persist_artifact
    from cyrenza.tools.base import ToolContext
    from cyrenza.vault.storage import store_artifact

    monkeypatch.setattr(get_settings(), "storage_backend", "local")
    monkeypatch.setattr(get_settings(), "local_storage_path", str(tmp_path))
    factory = test_client._transport.app.state.session_factory_test
    auth = AuthContext(user_id="test-user-123", tenant_id="test-tenant-456", role="user")
    async with factory() as session:
        session.add(ConversationRow(id="draft-conversation", tenant_id=auth.tenant_id, workspace_id="test-ws-001", user_id=auth.user_id))
        session.add(VaultFileRow(id="draft-source", tenant_id=auth.tenant_id, workspace_id="test-ws-001", owner_id=auth.user_id,
                                filename="terms.txt", document_type="txt", status="ready", storage_path="controlled",
                                size_bytes=12, content_hash="original", is_latest=True))
        await session.commit()
        content = b"A draft with inherited evidence access."
        path, url = await store_artifact("draft-proof", "draft.txt", content, auth.tenant_id)
        ctx = ToolContext(tenant_id=auth.tenant_id, user_id=auth.user_id, workspace_id="test-ws-001", db=session, redis=None,
                          conversation_id="draft-conversation", vault_file_ids=("draft-source",))
        await persist_artifact(ctx=ctx, artifact_id="draft-proof", title="Draft", fmt="txt", storage_path=path, download_url=url,
                               file_bytes=content, content=content.decode(), args={}, synthesis_used=False, synthesis_result=None,
                               review_status="not_reviewed", reviewer_model_used=None, review_issues_payload=None, review_retry_count_value=0,
                               prov_resolution_report=None, metadata={"material_state":"conversation_working_material"})
        await session.commit()
        artifact = await session.get(ArtifactRow, "draft-proof")
        assert artifact.metadata_["content_sha256"] == hashlib.sha256(content).hexdigest()
        assert artifact.metadata_["_authorization_references"] == [["vault", "draft-source"]]
        calls = [{"artifact":{"artifact_id":"draft-proof"}}]
        before = await continuation_basis(session=session, auth=auth, tool_calls=calls)
        artifact.preview_url = "/controlled-preview.png"
        await session.commit()
        assert before == await continuation_basis(session=session, auth=auth, tool_calls=calls)
        source = await session.get(VaultFileRow, "draft-source")
        source.content_hash = "revised terms"
        await session.commit()
        after = await continuation_basis(session=session, auth=auth, tool_calls=calls)
        assert before != after
        assert artifact.review_status == "not_reviewed"
        source.deleted_at = datetime.now(UTC)
        await session.commit()
        with pytest.raises(HTTPException):
            await continuation_basis(session=session, auth=auth, tool_calls=calls)


@pytest.mark.parametrize("name", ["professional_production", "transaction_analysis", "market_data", "firm_intelligence", "decision_material", "request_user_action"])
def test_unproven_effect_families_do_not_silently_gain_automatic_replay(name):
    assert not tool_round_can_resume([{"name":name, "input":{}, "result_content":"{}", "result_is_error":False}])


def test_pending_truncated_or_mutating_intake_results_cannot_resume():
    completed = {"name":"deal_context", "input":{}, "result_content":"{}", "result_is_error":False}
    assert tool_round_can_resume([completed])
    assert not tool_round_can_resume([{**completed, "result_truncated": True}])
    assert not tool_round_can_resume([{**completed, "input":{"context":{"name":"A new matter"}}}])
    assert not tool_round_can_resume([{key:value for key,value in completed.items() if key != "result_content"}])


@pytest.mark.parametrize("status", ["queued", "running", "partial", "failed", "cancelled", None])
def test_ready_checkpoint_cannot_treat_an_unfinished_table_dispatch_as_completed(status):
    call = {"name": "tabular", "input": {}, "result_is_error": False,
        "result_content": json.dumps({"tabular_id": "same-table",
            "execution": {"run_id": "same-run", "status": status}})}
    assert not tool_round_can_resume([call])
    completed = {**call, "result_content": json.dumps({"tabular_id": "same-table",
        "execution": {"run_id": "same-run", "status": "completed"}})}
    assert tool_round_can_resume([completed])


def test_rejected_input_is_not_confused_with_an_uncertain_effect():
    rejected = {"name": "professional_production", "input": {"instruction": "Produce a note."},
        "result_is_error": True, "result_content": "Error (validation_error): Missing required parameter: 'format'",
        "result_error_code": "validation_error", "effect_not_started": True}
    completed = {"name": "professional_production", "input": {}, "result_is_error": False,
        "result_content": json.dumps({"artifact_id": "draft", "material_state": "conversation_working_material"})}
    assert tool_round_can_resume([rejected, completed])
    assert not tool_round_can_resume([{**rejected, "effect_not_started": False}, completed])
    assert not tool_round_can_resume([{**rejected, "result_error_code": "timeout"}, completed])
    assert not tool_round_can_resume([{**rejected, "result_truncated": True}, completed])
    assert not tool_round_can_resume([{**rejected, "name": "firm_intelligence"}, completed])
    spoofed = {key: value for key, value in rejected.items() if key != "effect_not_started"}
    spoofed["input"]["effect_not_started"] = True
    assert not tool_round_can_resume([spoofed, completed])  # Model data cannot assert non-execution.


def test_citation_checkpoint_preserves_ordinals_and_pending_marker():
    original = StreamCitationBuffer()
    original.feed("Source [PROV:chunk1:file1:2] and [WEB:abc123:example.com:2026-09-09]. ")
    original.feed("More [PROV:")
    saved = original.checkpoint()
    restored = StreamCitationBuffer.from_checkpoint(saved)
    assert restored.citations_as_dicts() == original.citations_as_dicts()
    expected = original.feed("chunk2:file2:3] and [PROV:chunk1:file1:2]")
    actual = restored.feed("chunk2:file2:3] and [PROV:chunk1:file1:2]")
    assert actual == expected
    assert "[^2]" in actual[0]
    assert "[^1]" in actual[0]
    invalid = copy.deepcopy(saved)
    invalid["citations"][0]["ordinal"] = 99
    with pytest.raises(ValueError, match="sequence"):
        StreamCitationBuffer.from_checkpoint(invalid)


@pytest.mark.asyncio
async def test_basis_changes_after_a_source_correction_and_denies_revocation(test_client):
    from datetime import UTC, datetime

    from fastapi import HTTPException

    from cyrenza.auth.middleware import AuthContext
    from cyrenza.models import VaultFileRow
    from cyrenza.pipeline.stream_execution import continuation_basis

    factory = test_client._transport.app.state.session_factory_test
    auth = AuthContext(user_id="test-user-123", tenant_id="test-tenant-456", role="user")
    async with factory() as session:
        session.add(VaultFileRow(id="checkpoint-source", tenant_id=auth.tenant_id, workspace_id="test-ws-001",
                                owner_id=auth.user_id, filename="lease.txt", document_type="txt", status="ready",
                                storage_path="controlled", size_bytes=10, content_hash="original", is_latest=True))
        await session.commit()
        calls = [{"_authorization_references": [["vault", "checkpoint-source"]]}]
        first = await continuation_basis(session=session, auth=auth, tool_calls=calls)
        source = await session.get(VaultFileRow, "checkpoint-source")
        source.content_hash = "corrected"
        await session.commit()
        changed = await continuation_basis(session=session, auth=auth, tool_calls=calls)
        assert first != changed
        source.is_latest = False
        await session.commit()
        with pytest.raises(ValueError, match="newer version"):
            await continuation_basis(session=session, auth=auth, tool_calls=calls)
        source.is_latest = True
        source.deleted_at = datetime.now(UTC)
        await session.commit()
        with pytest.raises(HTTPException):
            await continuation_basis(session=session, auth=auth, tool_calls=calls)
