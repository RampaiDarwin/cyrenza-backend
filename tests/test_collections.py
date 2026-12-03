"""Collections bind continuing context without inventing a Deal or sharing it."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from cyrenza.models import (
    ArtifactRow,
    CollectionFileRow,
    CollectionRow,
    ConversationRow,
    DealRow,
    MessageRow,
    UserRow,
    VaultFileRow,
    WorkspaceMemberRow,
)
from tests.conftest import auth_headers

TENANT = "test-tenant-456"
WORKSPACE = "test-ws-001"
OWNER = "test-user-123"

pytestmark = pytest.mark.usefixtures("controlled_prose_review")


async def _create(client, name="Northbank Asset Operations"):
    response = await client.post("/v1/collections", headers=auth_headers(),
        json={"workspace_id": WORKSPACE, "name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


@pytest.mark.asyncio
async def test_collection_is_optional_private_and_not_a_deal(test_client):
    collection_id = await _create(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        row = await db.get(CollectionRow, collection_id)
        assert row.owner_id == OWNER and row.deal_id is None
        assert (await db.get(DealRow, collection_id)) is None
        db.add(UserRow(id="colleague", tenant_id=TENANT, email="colleague@example.test", role="user", status="active"))
        await db.flush()
        db.add(WorkspaceMemberRow(tenant_id=TENANT, workspace_id=WORKSPACE, user_id="colleague", role="editor"))
        await db.commit()
    other = auth_headers(user_id="colleague")
    assert (await test_client.get("/v1/collections", headers=other, params={"workspace_id": WORKSPACE})).status_code == 403
    assert (await test_client.get(f"/v1/collections/{collection_id}", headers=other)).status_code == 404
    assert (await test_client.get(f"/v1/collections/{collection_id}/files", headers=other)).status_code == 404


@pytest.mark.asyncio
async def test_new_instruction_uses_explicit_or_recent_collection_without_reopening_a_conversation(test_client):
    recent = await _create(test_client, "Recent operating review")
    selected = await _create(test_client, "Selected lender work")
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        db.add(ConversationRow(id="recent-collection-conversation", tenant_id=TENANT,
            workspace_id=WORKSPACE, user_id=OWNER, collection_id=recent,
            title="Recent budget review"))
        await db.flush()
        db.add(MessageRow(id="recent-collection-instruction", tenant_id=TENANT,
            conversation_id="recent-collection-conversation", role="user", sequence=1,
            content="Reconcile the operating results.", created_at=datetime(2030, 1, 1, tzinfo=UTC)))
        await db.commit()
    headers = auth_headers()
    listed = await test_client.get("/v1/collections", headers=headers, params={"workspace_id": WORKSPACE})
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [recent, selected]
    fallback = await test_client.get("/v1/collections/selection", headers=headers,
                                     params={"workspace_id": WORKSPACE})
    assert fallback.json() == {"collection_id": recent, "source": "recent_activity"}
    chosen = await test_client.put("/v1/collections/selection", headers=headers,
        json={"workspace_id": WORKSPACE, "collection_id": selected})
    assert chosen.status_code == 200
    assert chosen.json() == {"collection_id": selected, "source": "last_selected"}
    missing_choice = await test_client.put("/v1/collections/selection", headers=headers,
                                           json={"workspace_id": WORKSPACE})
    assert missing_choice.status_code == 422
    assert (await test_client.get("/v1/collections/selection", headers=headers,
        params={"workspace_id": WORKSPACE})).json() == chosen.json()
    none = await test_client.put("/v1/collections/selection", headers=headers,
        json={"workspace_id": WORKSPACE, "collection_id": None})
    assert none.json() == {"collection_id": None, "source": "explicit_none"}
    assert (await test_client.get("/v1/collections/selection", headers=headers,
        params={"workspace_id": WORKSPACE})).json() == none.json()
    async with factory() as db:
        assert await db.scalar(select(ConversationRow.id).where(
            ConversationRow.collection_id == selected)) is None


@pytest.mark.asyncio
async def test_recent_collection_tracks_work_not_folder_or_conversation_renames(test_client):
    recent = await _create(test_client, "Current operations")
    older = await _create(test_client, "Earlier review")
    unused = await _create(test_client, "Unused folder")
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        for identifier, year in ((recent, 2024), (older, 2022)):
            folder = await db.get(CollectionRow, identifier)
            folder.created_at = folder.updated_at = datetime(2020, 1, 1, tzinfo=UTC)
            conversation = ConversationRow(id="activity-" + identifier, tenant_id=TENANT,
                workspace_id=WORKSPACE, user_id=OWNER, collection_id=identifier,
                title="Reviewed budget", created_at=datetime(2020, 1, 1, tzinfo=UTC),
                updated_at=datetime(2025, 1, 1, tzinfo=UTC))
            db.add(conversation)
            await db.flush()
            db.add(MessageRow(tenant_id=TENANT, conversation_id=conversation.id,
                role="user", content="Analyse the budget.", sequence=1,
                created_at=datetime(year, 1, 1, tzinfo=UTC)))
        await db.commit()
    renamed = await test_client.patch(f"/v1/collections/{older}", headers=auth_headers(),
                                      json={"name": "Renamed today"})
    assert renamed.status_code == 200
    selected = await test_client.get("/v1/collections/selection", headers=auth_headers(),
                                     params={"workspace_id": WORKSPACE})
    assert selected.json() == {"collection_id": recent, "source": "recent_activity"}
    listed = await test_client.get("/v1/collections", headers=auth_headers(),
                                  params={"workspace_id": WORKSPACE})
    assert [item["id"] for item in listed.json()] == [recent, older, unused]


@pytest.mark.asyncio
async def test_collection_rename_archive_restore_and_empty_only_delete(test_client):
    collection_id = await _create(test_client, "Old folder name")
    headers = auth_headers()
    invalid = await test_client.patch(f"/v1/collections/{collection_id}", headers=headers,
                                      json={"name": "   "})
    assert invalid.status_code == 422
    renamed = await test_client.patch(f"/v1/collections/{collection_id}", headers=headers,
                                      json={"name": "  Asset operations  "})
    assert renamed.status_code == 200 and renamed.json()["name"] == "Asset operations"
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        db.add(ConversationRow(id="retained-collection-history", tenant_id=TENANT,
            workspace_id=WORKSPACE, user_id=OWNER, collection_id=collection_id,
            title="Retained history"))
        await db.commit()
    await test_client.put("/v1/collections/selection", headers=headers,
        json={"workspace_id": WORKSPACE, "collection_id": collection_id})
    archived = await test_client.post(f"/v1/collections/{collection_id}/archive", headers=headers)
    assert archived.status_code == 200 and archived.json()["archived_at"] is not None
    assert (await test_client.get("/v1/collections", headers=headers,
        params={"workspace_id": WORKSPACE})).json() == []
    retained = await test_client.get("/v1/collections", headers=headers,
        params={"workspace_id": WORKSPACE, "include_archived": True})
    assert [item["id"] for item in retained.json()] == [collection_id]
    assert (await test_client.get("/v1/conversations/retained-collection-history", headers=headers)).status_code == 200
    assert (await test_client.get("/v1/collections/selection", headers=headers,
        params={"workspace_id": WORKSPACE})).json() == {"collection_id": None, "source": "none"}
    restored = await test_client.post(f"/v1/collections/{collection_id}/restore", headers=headers)
    assert restored.status_code == 200 and restored.json()["archived_at"] is None
    assert (await test_client.get("/v1/collections/selection", headers=headers,
        params={"workspace_id": WORKSPACE})).json() == {"collection_id": collection_id, "source": "recent_activity"}

    blocked = await test_client.delete(f"/v1/collections/{collection_id}", headers=headers)
    assert blocked.status_code == 409
    assert (await test_client.get("/v1/conversations/retained-collection-history", headers=headers)).status_code == 200
    empty = await _create(test_client, "Empty folder")
    assert (await test_client.delete(f"/v1/collections/{empty}", headers=headers)).status_code == 204
    assert (await test_client.get(f"/v1/collections/{empty}", headers=headers)).status_code == 404


@pytest.mark.asyncio
async def test_colleague_cannot_select_or_mutate_another_professionals_collection(test_client):
    collection_id = await _create(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        db.add(UserRow(id="collection-colleague", tenant_id=TENANT,
            email="collection-colleague@example.test", role="user", status="active"))
        await db.flush()
        db.add(WorkspaceMemberRow(tenant_id=TENANT, workspace_id=WORKSPACE,
                                  user_id="collection-colleague", role="editor"))
        await db.commit()
    other = auth_headers(user_id="collection-colleague")
    assert (await test_client.put("/v1/collections/selection", headers=other,
        json={"workspace_id": WORKSPACE, "collection_id": collection_id})).status_code in {403, 404}
    assert (await test_client.patch(f"/v1/collections/{collection_id}", headers=other,
        json={"name": "Taken"})).status_code == 404
    assert (await test_client.post(f"/v1/collections/{collection_id}/archive", headers=other)).status_code == 404
    assert (await test_client.delete(f"/v1/collections/{collection_id}", headers=other)).status_code == 404


@pytest.mark.asyncio
async def test_file_added_in_one_conversation_is_scoped_to_the_next_and_revocation_is_visible(test_client):
    from cyrenza.llm.providers import BlockDelta, BlockStart, BlockStop, MessageEnd
    from cyrenza.llm.registry import get_model

    collection_id = await _create(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        for file_id in ("collection-terms", "unrelated-terms"):
            db.add(VaultFileRow(id=file_id, tenant_id=TENANT, workspace_id=WORKSPACE, owner_id=OWNER,
                filename=f"{file_id}.txt", document_type="txt", size_bytes=30,
                storage_path=f"controlled/{file_id}", status="ready", security_status="clean",
                indexing_status="indexed", is_indexed=True, chunk_count=1,
                content_hash=file_id.ljust(64, "0")))
        await db.commit()

    searched_scopes = []

    async def search(**kwargs):
        searched_scopes.append(kwargs.get("source_ids"))
        assert set(kwargs.get("source_ids") or []) == {"collection-terms"}
        return [{"source_id": "collection-terms", "chunk_id": "source-chunk",
            "source_name": "collection-terms.txt", "content": "Fixed annual rate: 6%.",
            "score": 0.92, "page": 1, "domain": "commercial_real_estate"}]

    observed_messages = []

    async def provider(**kwargs):
        observed_messages.append(str(kwargs.get("messages")))
        async def events():
            yield BlockStart(block_type="text", block_id="answer")
            yield BlockDelta(delta_type="text_delta", text="The sourced rate is 6%.")
            yield BlockStop()
            yield MessageEnd(stop_reason="end_turn", input_tokens=20, output_tokens=12)
        return events(), get_model("claude-sonnet-4-6"), "anthropic"

    with patch("cyrenza.routers.chat.get_redis", return_value=AsyncMock()), \
         patch("cyrenza.rag.query.semantic_search", search), \
         patch("cyrenza.pipeline.stream.stream_with_fallback", provider), \
         patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock):
        first = await test_client.post("/v1/chat/completions", headers=auth_headers(), json={
            "workspace_id": WORKSPACE, "collection_id": collection_id,
            "vault_file_ids": ["collection-terms"], "message": "Read the rate.", "stream": False,
        })
        assert first.status_code == 200, first.text
        second = await test_client.post("/v1/chat/completions", headers=auth_headers(), json={
            "workspace_id": WORKSPACE, "collection_id": collection_id,
            "message": "What rate did the proposal state?", "stream": False,
        })
        assert second.status_code == 200, second.text

    assert first.json()["conversation_id"] != second.json()["conversation_id"]
    assert "Fixed annual rate: 6%." in observed_messages[-1]
    assert searched_scopes and all(set(scope or []) == {"collection-terms"} for scope in searched_scopes)
    async with factory() as db:
        conversations = (await db.scalars(select(ConversationRow).where(
            ConversationRow.collection_id == collection_id))).all()
        assert {row.id for row in conversations} == {first.json()["conversation_id"], second.json()["conversation_id"]}
        links = (await db.scalars(select(CollectionFileRow).where(
            CollectionFileRow.collection_id == collection_id))).all()
        assert [row.vault_file_id for row in links] == ["collection-terms"]
        assert (await db.get(DealRow, collection_id)) is None
    listed = await test_client.get("/v1/conversations", headers=auth_headers(), params={
        "workspace_id": WORKSPACE, "collection_id": collection_id,
    })
    assert {item["conversation_id"] for item in listed.json()} == {first.json()["conversation_id"], second.json()["conversation_id"]}
    assert all(item["collection_id"] == collection_id for item in listed.json())

    async with factory() as db:
        file = await db.get(VaultFileRow, "collection-terms")
        file.deleted_at = datetime.now(UTC)
        await db.commit()
    detail = await test_client.get(f"/v1/collections/{collection_id}/files", headers=auth_headers())
    assert detail.status_code == 200 and detail.json() == {"files": [], "unavailable_material": True}


@pytest.mark.asyncio
async def test_collection_rejects_ephemeral_and_foreign_material(test_client):
    collection_id = await _create(test_client)
    inline = await test_client.post("/v1/chat/completions", headers=auth_headers(), json={
        "workspace_id": WORKSPACE, "collection_id": collection_id, "message": "Read the file.",
        "inline_files": [{"filename": "terms.txt", "content_type": "text/plain",
                          "content_base64": "dGVybXM=", "size_bytes": 5}], "stream": False,
    })
    assert inline.status_code == 422
    legacy_inline = await test_client.post("/v1/chat/completions", headers=auth_headers(), json={
        "workspace_id": WORKSPACE, "collection_id": collection_id, "message": "Read the file.",
        "context": {"inline_files": [{"filename": "terms.txt", "content_base64": "dGVybXM="}]}, "stream": False,
    })
    assert legacy_inline.status_code == 422
    foreign = await test_client.post(f"/v1/collections/{collection_id}/files", headers=auth_headers(),
        json={"file_ids": ["unrelated-file"]})
    assert foreign.status_code == 404
    assert (await test_client.get(f"/v1/collections/{collection_id}/files", headers=auth_headers())).json()["files"] == []
    no_orphan = await test_client.post("/v1/collections", headers=auth_headers(), json={
        "workspace_id": WORKSPACE, "name": "Invalid source", "file_ids": ["unrelated-file"],
    })
    assert no_orphan.status_code == 404
    listed = await test_client.get("/v1/collections", headers=auth_headers(), params={"workspace_id": WORKSPACE})
    assert all(row["name"] != "Invalid source" for row in listed.json())


@pytest.mark.asyncio
async def test_collection_metadata_is_exported_without_unauthorized_material(test_client):
    import io
    import json
    import zipfile

    collection_id = await _create(test_client, "Quarterly asset review")
    response = await test_client.post("/v1/users/me/export-data", headers=auth_headers())
    assert response.status_code == 200, response.text
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        rows = json.loads(archive.read("collections.json"))
    assert rows == [{"id": collection_id, "name": "Quarterly asset review",
        "deal_id": None, "file_ids": [], "archived_at": None,
        "created_at": rows[0]["created_at"]}]


@pytest.mark.asyncio
async def test_collection_scopes_file_capability_and_cannot_take_over_another_conversation(test_client):
    from cyrenza.tools.base import ToolContext, ToolResult
    from cyrenza.tools.vault_evidence import VaultEvidenceTool

    first = await _create(test_client)
    second = await _create(test_client, "Different research")
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        db.add(VaultFileRow(id="scope-file", tenant_id=TENANT, workspace_id=WORKSPACE,
            owner_id=OWNER, filename="scope.txt", document_type="txt", size_bytes=5,
            storage_path="controlled/scope.txt", status="ready", security_status="clean"))
        db.add(ConversationRow(id="first-collection-conversation", tenant_id=TENANT,
            workspace_id=WORKSPACE, user_id=OWNER, collection_id=first))
        await db.commit()

    attached = await test_client.post(f"/v1/collections/{first}/files", headers=auth_headers(),
        json={"file_ids": ["scope-file"]})
    assert attached.status_code == 200, attached.text
    with patch("cyrenza.tools.vault_search.VaultSearchTool.execute",
               new_callable=AsyncMock, return_value=ToolResult.success({"query":"rental terms", "results":[]})) as search:
        async with factory() as db:
            ctx = ToolContext(tenant_id=TENANT, workspace_id=WORKSPACE, user_id=OWNER,
                db=db, redis=AsyncMock(), collection_id=first)
            with patch("cyrenza.tools.vault_entity_search.VaultEntitySearchTool.safe_execute", new_callable=AsyncMock) as entity:
                for request in (
                    {"instruction": "Find terms", "query": "rental terms"},
                    {"instruction": "Find terms", "query": "rental terms", "entity": "Northbank"},
                    {"instruction": "Find terms", "entity": "Northbank"},
                ):
                    result = await VaultEvidenceTool().safe_execute(request, ctx)
                    assert not result.is_error, result.error_message
                    assert search.await_args.args[0]["scope_source_ids"] == ["scope-file"]
                assert search.await_args.args[0]["query"] == "Northbank"
                entity.assert_not_awaited()  # A Collection finding description is never an account-wide entity grant.
        assert search.await_args.args[0]["scope_source_ids"] == ["scope-file"]

    with patch("cyrenza.tools.vault_fetch_file.VaultFetchFileTool.execute", new_callable=AsyncMock) as read:
        async with factory() as db:
            ctx = ToolContext(tenant_id=TENANT, workspace_id=WORKSPACE, user_id=OWNER,
                db=db, redis=AsyncMock(), collection_id=second)
            denied = await VaultEvidenceTool().safe_execute({"instruction":"Read terms", "file_ids":["scope-file"]}, ctx)
        assert denied.is_error
        read.assert_not_awaited()

    mismatch = await test_client.post("/v1/chat/completions", headers=auth_headers(), json={
        "workspace_id": WORKSPACE, "conversation_id":"first-collection-conversation",
        "collection_id": second, "message":"Continue.", "stream": False,
    })
    assert mismatch.status_code == 409

    async with factory() as db:
        source = await db.get(VaultFileRow, "scope-file")
        source.is_latest = False
        await db.commit()
    with patch("cyrenza.tools.vault_fetch_file.VaultFetchFileTool.execute", new_callable=AsyncMock) as read:
        async with factory() as db:
            ctx = ToolContext(tenant_id=TENANT, workspace_id=WORKSPACE, user_id=OWNER,
                db=db, redis=AsyncMock(), collection_id=first)
            stale = await VaultEvidenceTool().safe_execute({"instruction":"Read the current terms",
                "file_ids":["scope-file"]}, ctx)
        assert stale.is_error
        read.assert_not_awaited()


@pytest.mark.asyncio
async def test_collection_results_are_found_across_conversations_but_not_after_source_revocation(test_client):
    import json

    collection_id = await _create(test_client)
    factory = test_client._transport.app.state.session_factory_test
    document = {"artifact_id":"collection-document", "title":"Operating comparison",
        "format":"docx", "filename":"comparison.docx", "size_bytes":1000,
        "download_url":"/v1/artifacts/collection-document/download"}
    async with factory() as db:
        db.add(VaultFileRow(id="result-source", tenant_id=TENANT, workspace_id=WORKSPACE,
            owner_id=OWNER, filename="budget.txt", document_type="txt", size_bytes=5,
            storage_path="controlled/budget.txt", status="ready", security_status="clean"))
        db.add(ConversationRow(id="collection-result-conversation", tenant_id=TENANT,
            workspace_id=WORKSPACE, user_id=OWNER, collection_id=collection_id,
            title="Operating results"))
        await db.flush()
        db.add(ArtifactRow(id=document["artifact_id"], tenant_id=TENANT,
            workspace_id=WORKSPACE, conversation_id="collection-result-conversation",
            title=document["title"], format="docx", size_bytes=1000,
            download_url=document["download_url"], storage_path="controlled/comparison.docx",
            metadata_={"_authorization_references":[["vault","result-source"]]}))
        db.add(MessageRow(id="collection-result-message", tenant_id=TENANT,
            conversation_id="collection-result-conversation", role="assistant", sequence=1,
            content="Saved comparison.", tool_calls=[{"name":"professional_production",
                "result_is_error":False, "result_content":json.dumps(document)}]))
        await db.commit()
    listed = await test_client.get(f"/v1/collections/{collection_id}/results", headers=auth_headers())
    assert listed.status_code == 200, listed.text
    assert [item["result"]["document"]["artifact_id"] for item in listed.json()['items']] == ["collection-document"]
    assert listed.json()['next_cursor'] is None
    async with factory() as db:
        file = await db.get(VaultFileRow, "result-source")
        file.deleted_at = datetime.now(UTC)
        await db.commit()
    denied = await test_client.get(f"/v1/collections/{collection_id}/results", headers=auth_headers())
    assert denied.status_code == 200
    assert denied.json() == {'items': [], 'next_cursor': None}
    assert "Operating comparison" not in denied.text


async def _seed_paged_results(client, collection_id, *, count=4, same_message=False, noise=0):
    import json
    from datetime import timedelta

    factory = client._transport.app.state.session_factory_test
    stamp = datetime(2026, 10, 1, tzinfo=UTC)
    async with factory() as db:
        conversations = [ConversationRow(id=f'paged-conversation-{index}', tenant_id=TENANT,
            workspace_id=WORKSPACE, user_id=OWNER, collection_id=collection_id,
            title=f'Comparison {index}') for index in range(1 if same_message else count)]
        db.add_all(conversations)
        db.add_all([VaultFileRow(id=f'paged-source-{index}', tenant_id=TENANT,
            workspace_id=WORKSPACE, owner_id=OWNER, filename=f'proposal-{index}.txt',
            document_type='txt', size_bytes=10, storage_path='controlled',
            status='ready', security_status='clean') for index in range(count)])
        await db.flush()
        calls = []
        for index in range(count):
            identifier = f'paged-document-{index}'
            conversation = conversations[0 if same_message else index]
            document = {'artifact_id': identifier, 'title': f'Saved comparison {index}',
                'format': 'pdf', 'filename': f'comparison-{index}.pdf', 'size_bytes': 100,
                'download_url': f'/v1/artifacts/{identifier}/download'}
            db.add(ArtifactRow(id=identifier, tenant_id=TENANT, workspace_id=WORKSPACE,
                conversation_id=conversation.id, title=document['title'], format='pdf',
                size_bytes=100, download_url=document['download_url'], storage_path='controlled',
                metadata_={'_authorization_references': [['vault', f'paged-source-{index}']]}))
            call = {'name': 'professional_production', 'result_is_error': False,
                    'result_content': json.dumps(document)}
            if same_message:
                calls.append(call)
            else:
                db.add(MessageRow(id=f'paged-message-{index}', tenant_id=TENANT,
                    conversation_id=conversation.id, role='assistant', sequence=1,
                    created_at=stamp, content='Saved comparison.', tool_calls=[call]))
        if same_message:
            db.add(MessageRow(id='paged-message-0', tenant_id=TENANT,
                conversation_id=conversations[0].id, role='assistant', sequence=1,
                created_at=stamp, content='Saved comparisons.', tool_calls=calls))
        db.add_all([MessageRow(id=f'non-result-{index}', tenant_id=TENANT,
            conversation_id=conversations[0].id, role='assistant', sequence=index + 2,
            created_at=stamp + timedelta(days=1), content='No saved output.', tool_calls=[])
            for index in range(noise)])
        await db.commit()


@pytest.mark.asyncio
@pytest.mark.parametrize('same_message,noise', [(True, 0), (False, 0), (False, 605)])
async def test_collection_result_pages_reach_all_work_without_message_or_candidate_truncation(test_client, same_message, noise):
    collection_id = await _create(test_client)
    await _seed_paged_results(test_client, collection_id, count=65, same_message=same_message, noise=noise)
    cursor = None
    identifiers = []
    for _ in range(10):
        response = await test_client.get(f'/v1/collections/{collection_id}/results', headers=auth_headers(),
            params={'limit': 11, **({'cursor': cursor} if cursor else {})})
        assert response.status_code == 200, response.text
        page = response.json()
        identifiers.extend(item['result']['document']['artifact_id'] for item in page['items'])
        assert len(page['items']) <= 11
        cursor = page['next_cursor']
        if not cursor:
            break
    assert cursor is None
    assert identifiers == ([f'paged-document-{index}' for index in range(65)] if same_message else
                           [f'paged-document-{index}' for index in sorted(range(65), key=lambda number: f'paged-message-{number}')])


@pytest.mark.asyncio
async def test_collection_result_cursor_survives_new_work_and_rechecks_revoked_boundary(test_client):
    import json
    from datetime import timedelta

    collection_id = await _create(test_client)
    await _seed_paged_results(test_client, collection_id)
    first = await test_client.get(f'/v1/collections/{collection_id}/results', headers=auth_headers(), params={'limit': 2})
    assert first.status_code == 200, first.text
    cursor = first.json()['next_cursor']
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        (await db.get(VaultFileRow, 'paged-source-1')).deleted_at = datetime.now(UTC)
        original = await db.get(MessageRow, 'paged-message-3')
        db.add(MessageRow(id='newer-result', tenant_id=TENANT, conversation_id=original.conversation_id,
            role='assistant', sequence=2, created_at=original.created_at + timedelta(days=2),
            content='Newer work.', tool_calls=json.loads(json.dumps(original.tool_calls))))
        await db.commit()
    second = await test_client.get(f'/v1/collections/{collection_id}/results', headers=auth_headers(),
        params={'limit': 2, 'cursor': cursor})
    assert second.status_code == 200, second.text
    assert [entry['result']['document']['artifact_id'] for entry in second.json()['items']] == ['paged-document-2', 'paged-document-3']
    assert second.json()['next_cursor'] is None
    assert 'Saved comparison 1' not in second.text and 'newer-result' not in second.text


@pytest.mark.asyncio
async def test_collection_result_cursor_is_bound_to_collection_and_rejects_invalid_input(test_client):
    collection_id = await _create(test_client)
    other = await _create(test_client, 'Other continuing work')
    await _seed_paged_results(test_client, collection_id)
    first = await test_client.get(f'/v1/collections/{collection_id}/results', headers=auth_headers(), params={'limit': 1})
    assert first.status_code == 200, first.text
    cursor = first.json()['next_cursor']
    for target, supplied in ((other, cursor), (collection_id, 'not-a-valid-cursor')):
        response = await test_client.get(f'/v1/collections/{target}/results', headers=auth_headers(),
            params={'cursor': supplied})
        assert response.status_code == 422, response.text
        assert 'Saved comparison' not in response.text


@pytest.mark.asyncio
async def test_collection_result_page_scans_past_denied_outputs_without_exposing_them(test_client):
    from sqlalchemy import update

    collection_id = await _create(test_client)
    await _seed_paged_results(test_client, collection_id, count=3, noise=405)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        calls = (await db.get(MessageRow, 'paged-message-0')).tool_calls
        await db.execute(update(MessageRow).where(MessageRow.id.like('non-result-%')).values(tool_calls=calls))
        (await db.get(VaultFileRow, 'paged-source-0')).deleted_at = datetime.now(UTC)
        await db.commit()
    first = await test_client.get(f'/v1/collections/{collection_id}/results', headers=auth_headers(), params={'limit': 1})
    assert first.status_code == 200, first.text
    assert [entry['result']['document']['artifact_id'] for entry in first.json()['items']] == ['paged-document-1']
    assert 'Saved comparison 0' not in first.text and 'non-result-' not in first.text
    second = await test_client.get(f'/v1/collections/{collection_id}/results', headers=auth_headers(),
        params={'limit': 1, 'cursor': first.json()['next_cursor']})
    assert second.status_code == 200, second.text
    assert [entry['result']['document']['artifact_id'] for entry in second.json()['items']] == ['paged-document-2']
    assert second.json()['next_cursor'] is None


@pytest.mark.asyncio
async def test_collection_result_cursor_uses_exact_database_timestamp_order(test_client):
    from sqlalchemy import func, update

    collection_id = await _create(test_client)
    await _seed_paged_results(test_client, collection_id)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        await db.execute(update(MessageRow).where(MessageRow.id.like('paged-message-%')).values(created_at=func.current_timestamp()))
        await db.commit()
    found, cursor = [], None
    for _ in range(5):
        response = await test_client.get(f'/v1/collections/{collection_id}/results', headers=auth_headers(),
            params={'limit': 1, **({'cursor': cursor} if cursor else {})})
        assert response.status_code == 200, response.text
        page = response.json()
        found.extend(entry['result']['document']['artifact_id'] for entry in page['items'])
        cursor = page['next_cursor']
        if not cursor:
            break
    assert found == [f'paged-document-{index}' for index in range(4)]
    assert cursor is None


@pytest.mark.asyncio
async def test_collection_result_authorization_failure_is_not_an_empty_page(test_client):
    from fastapi import HTTPException

    collection_id = await _create(test_client)
    await _seed_paged_results(test_client, collection_id, count=1)
    with patch('cyrenza.security.derived_access.require_conversation_evidence_access',
               AsyncMock(side_effect=HTTPException(503, 'Authorization unavailable'))):
        response = await test_client.get(f'/v1/collections/{collection_id}/results', headers=auth_headers())
    assert response.status_code == 503
    assert 'Saved comparison' not in response.text


@pytest.mark.asyncio
async def test_collection_listing_never_falls_back_to_account_files_and_reports_processing(test_client):
    from cyrenza.pipeline.context import ContextProviderState, _fetch_rag_context
    from cyrenza.tools.base import ToolContext
    from cyrenza.tools.vault_evidence import VaultEvidenceTool

    collection_id = await _create(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        for identifier, status in (("pending-source", "quarantined"), ("unrelated-private", "ready")):
            db.add(VaultFileRow(id=identifier, tenant_id=TENANT, workspace_id=WORKSPACE,
                owner_id=OWNER, filename=identifier + ".txt", document_type="txt", size_bytes=5,
                storage_path="controlled/" + identifier, status=status, security_status="pending" if status == "quarantined" else "clean"))
        await db.commit()
    await test_client.post(f"/v1/collections/{collection_id}/files", headers=auth_headers(), json={"file_ids": ["pending-source"]})
    with patch("cyrenza.tools.vault_evidence._browse_folder", new_callable=AsyncMock) as browse, \
         patch("cyrenza.rag.query.semantic_search", new_callable=AsyncMock) as semantic:
        async with factory() as db:
            ctx = ToolContext(tenant_id=TENANT, workspace_id=WORKSPACE, user_id=OWNER,
                db=db, redis=AsyncMock(), collection_id=collection_id)
            listing = await VaultEvidenceTool().safe_execute({"instruction": "What material did I provide?"}, ctx)
            assert listing.data["retrieval_state"] == "processing"
            assert [file["file_id"] for file in listing.data["files"]] == ["pending-source"]
            queried = await VaultEvidenceTool().safe_execute({"instruction": "Find the rate", "query": "rate"}, ctx)
            assert queried.data["retrieval_state"] == "processing"
            direct = await VaultEvidenceTool().safe_execute({"instruction": "Read the rate", "file_ids": ["pending-source"]}, ctx)
            assert direct.is_error and direct.data["retrieval_state"] == "processing"
            rag = await _fetch_rag_context("rate", TENANT, WORKSPACE, OWNER, db, collection_id=collection_id)
            assert rag.state == ContextProviderState.PROCESSING
        browse.assert_not_awaited()
        semantic.assert_not_awaited()
    async with factory() as db:
        file = await db.get(VaultFileRow, "pending-source")
        file.status = "failed"
        await db.commit()
    with patch("cyrenza.rag.query.semantic_search", new_callable=AsyncMock) as semantic:
        async with factory() as db:
            ctx = ToolContext(tenant_id=TENANT, workspace_id=WORKSPACE, user_id=OWNER,
                db=db, redis=AsyncMock(), collection_id=collection_id)
            failed = await VaultEvidenceTool().safe_execute({"instruction": "Find the rate", "query": "rate"}, ctx)
            assert failed.data["retrieval_state"] == "failed"
            rag = await _fetch_rag_context("rate", TENANT, WORKSPACE, OWNER, db, collection_id=collection_id)
            assert rag.state == ContextProviderState.FAILED
        semantic.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('search_state', ['empty', 'found', 'degraded'])
async def test_collection_search_exposes_readable_sources_not_false_absence(test_client, search_state):
    from cyrenza.tools.base import ToolContext, ToolResult
    from cyrenza.tools.vault_evidence import VaultEvidenceTool

    collection_id = await _create(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        for identifier, status, latest, indexed in (
            ("readable-proposal", "ready", True, False),
            ("indexed-proposal", "ready", True, True),
            ("quarantined-proposal", "quarantined", True, False),
            ("unrelated-proposal", "ready", True, False),
        ):
            db.add(VaultFileRow(id=identifier, tenant_id=TENANT, workspace_id=WORKSPACE,
                owner_id=OWNER, filename=identifier + ".txt", document_type="txt", size_bytes=5,
                storage_path="controlled/" + identifier, status=status, is_latest=latest,
                security_status="pending" if status == "quarantined" else "clean",
                is_indexed=indexed, indexing_status="indexed" if indexed else "pending"))
        await db.commit()
    response = await test_client.post(f"/v1/collections/{collection_id}/files", headers=auth_headers(),
        json={"file_ids": ["readable-proposal", "indexed-proposal", "quarantined-proposal"]})
    assert response.status_code == 200, response.text
    request = {"instruction": "Find the borrowing terms.", "query": "borrowing terms"}
    hits = [{"file_id": "readable-proposal", "filename": "readable-proposal.txt"}] if search_state == 'found' else []
    with patch("cyrenza.tools.vault_search.VaultSearchTool.execute", new_callable=AsyncMock,
               return_value=ToolResult.success({"results": hits, "total_found": len(hits), "retrieval_state": search_state})):
        async with factory() as db:
            ctx = ToolContext(tenant_id=TENANT, workspace_id=WORKSPACE, user_id=OWNER,
                db=db, redis=AsyncMock(), collection_id=collection_id)
            found = await VaultEvidenceTool().safe_execute(request, ctx)
            assert not found.is_error and found.data["retrieval_state"] == "degraded"
            assert found.data["results"] == hits  # Finding aids are not content matches.
            assert {item['file_id']: item for item in found.data["available_sources"]} == {
                "readable-proposal": {"file_id": "readable-proposal", "filename": "readable-proposal.txt", "version": 1, "indexing_status": "pending"},
                "indexed-proposal": {"file_id": "indexed-proposal", "filename": "indexed-proposal.txt", "version": 1, "indexing_status": "indexed"},
            }
            assert found.data["available_sources_truncated"] is False
            assert "not evidence" in found.data["retrieval_note"]
            if not hits:
                assert found.presentation is None  # No empty result table for a retrieval fallback.

    # An outage or denial is never presented as successful evidence discovery.
    for state in ("denied", "failed"):
        with patch("cyrenza.tools.vault_search.VaultSearchTool.execute", new_callable=AsyncMock,
                   return_value=ToolResult(is_error=state != "degraded", data={"results": [], "retrieval_state": state})):
            async with factory() as db:
                ctx = ToolContext(tenant_id=TENANT, workspace_id=WORKSPACE, user_id=OWNER,
                    db=db, redis=AsyncMock(), collection_id=collection_id)
                result = await VaultEvidenceTool().safe_execute(request, ctx)
                assert not result.data.get("available_sources")

    async with factory() as db:
        file = await db.get(VaultFileRow, "readable-proposal")
        file.deleted_at = datetime.now(UTC)
        await db.commit()
    with patch("cyrenza.tools.vault_search.VaultSearchTool.execute", new_callable=AsyncMock) as search:
        async with factory() as db:
            ctx = ToolContext(tenant_id=TENANT, workspace_id=WORKSPACE, user_id=OWNER,
                db=db, redis=AsyncMock(), collection_id=collection_id)
            denied = await VaultEvidenceTool().safe_execute(request, ctx)
            assert denied.is_error and denied.data["retrieval_state"] == "denied"
            assert not denied.data.get("available_sources")
        search.assert_not_awaited()


@pytest.mark.asyncio
async def test_small_upload_is_collection_bound_before_blob_write_and_names_do_not_cross_collections(test_client):
    from cyrenza.models import PendingIngestionRow
    from cyrenza.vault import storage

    first = await _create(test_client, "Asset one")
    second = await _create(test_client, "Asset two")
    factory = test_client._transport.app.state.session_factory_test
    uploads = []

    async def write(storage_path, staged_path, settings):
        # Observe through another DB session before the object write. Even a
        # process loss at this boundary must retain the intended Collection.
        async with factory() as observer:
            files = list((await observer.scalars(select(VaultFileRow).where(VaultFileRow.status == "pending"))).all())
            assert len(files) == 1
            link = await observer.scalar(select(CollectionFileRow).where(CollectionFileRow.vault_file_id == files[0].id))
            assert link is not None
            uploads.append((link.collection_id, files[0].id))

    with patch.object(storage, "_store_local_file", side_effect=write), \
         patch("cyrenza.vault.ingestion_task.ingest_vault_file", new_callable=AsyncMock):
        for identifier, contents in ((first, b"Budget one."), (second, b"Budget two.")):
            response = await test_client.post("/v1/vault/upload", headers=auth_headers(),
                params={"workspace_id": WORKSPACE, "collection_id": identifier},
                files={"file": ("Budget.txt", contents, "text/plain")})
            assert response.status_code == 200, response.text
            async with factory() as db:
                file = await db.get(VaultFileRow, response.json()["file_id"])
                assert file.version == 1 and file.parent_file_id is None
                assert file.status == "quarantined" and file.security_status == "pending"
                pending = await db.scalar(select(PendingIngestionRow).where(PendingIngestionRow.file_id == file.id))
                assert pending is not None
    assert [item[0] for item in uploads] == [first, second]


@pytest.mark.asyncio
async def test_clean_replacement_follows_collection_without_rewriting_prior_work(test_client):
    from cyrenza.collections import carry_collection_replacement
    from cyrenza.pipeline.context import ContextProviderState, _fetch_collection_context, _fetch_rag_context
    from cyrenza.vault.ingestion_task import _promote_latest_clean_version

    collection_id = await _create(test_client, "Operating results")
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        for identifier, parent, version, latest, status in (
            ("original-budget", None, 1, True, "ready"),
            ("revised-budget", "original-budget", 2, False, "quarantined"),
            ("unrelated-budget", None, 2, True, "ready"),
        ):
            db.add(VaultFileRow(id=identifier, tenant_id=TENANT, workspace_id=WORKSPACE,
                owner_id=OWNER, filename="budget.txt", document_type="txt", size_bytes=5,
                storage_path="controlled/" + identifier, status=status,
                security_status="clean" if status == "ready" else "pending", parent_file_id=parent,
                version=version, is_latest=latest, is_indexed=True, indexing_status="indexed"))
            await db.flush()
        db.add(ConversationRow(id="old-budget-conversation", tenant_id=TENANT, workspace_id=WORKSPACE,
            user_id=OWNER, collection_id=collection_id, title="Original budget"))
        await db.flush()
        db.add(MessageRow(id="old-budget-answer", tenant_id=TENANT, conversation_id="old-budget-conversation",
            role="assistant", sequence=1, content="The original budget is retained.", metadata_={"context_receipt": {
                "items": [{"source_type": "vault", "source_id": "original-budget", "version": "1"}]}}))
        db.add(ArtifactRow(id="old-budget-document", tenant_id=TENANT, workspace_id=WORKSPACE,
            conversation_id="old-budget-conversation", title="Original operating review", format="docx",
            storage_path="controlled/old-review.docx", metadata_={"_authorization_references": [["vault", "original-budget"]]}))
        await db.commit()
    assert (await test_client.post(f"/v1/collections/{collection_id}/files", headers=auth_headers(),
        json={"file_ids": ["original-budget"]})).status_code == 200
    async with factory() as db:
        with pytest.raises(ValueError, match="does not descend"):
            await carry_collection_replacement(session=db, previous_file_id="original-budget", replacement_file_id="unrelated-budget")
        candidate = await db.get(VaultFileRow, "revised-budget")
        candidate.status, candidate.security_status = "ready", "clean"
        await _promote_latest_clean_version(db, candidate)
        await db.commit()
    async with factory() as db:
        links = (await db.scalars(select(CollectionFileRow).where(CollectionFileRow.collection_id == collection_id))).all()
        assert {link.vault_file_id for link in links} == {"original-budget", "revised-budget"}
        original = await db.get(MessageRow, "old-budget-answer")
        assert original.content == "The original budget is retained."
        assert original.metadata_["stale"] is True
        assert original.metadata_["context_receipt"]["items"][0]["source_id"] == "original-budget"
        prior = await db.get(ArtifactRow, "old-budget-document")
        assert prior.metadata_["is_stale"] is True
        context = await _fetch_collection_context(collection_id=collection_id, tenant_id=TENANT,
            workspace_id=WORKSPACE, user_id=OWNER, db=db)
        assert context.state == ContextProviderState.FOUND
        assert '"unresolved_replacement_count": 0' in context.fragments[0].content
        previous = next(fragment for fragment in context.fragments if fragment.provenance.source_type == "artifact")
        assert previous.provenance.stale is True  # retained receipt, not duplicated execution state in a finding aid
        with patch("cyrenza.rag.query.semantic_search", new_callable=AsyncMock, return_value=[]) as search:
            await _fetch_rag_context("budget", TENANT, WORKSPACE, OWNER, db, collection_id=collection_id)
        assert search.await_args.kwargs["source_ids"] == ["revised-budget"]


@pytest.mark.asyncio
async def test_collection_context_never_reuses_revoked_conversation_titles(test_client):
    from cyrenza.pipeline.context import _fetch_collection_context

    collection_id = await _create(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        db.add(ConversationRow(id="unavailable-history", tenant_id=TENANT, workspace_id=WORKSPACE,
            user_id=OWNER, collection_id=collection_id, title="Restricted client economics"))
        await db.flush()
        db.add(MessageRow(id="unavailable-history-message", tenant_id=TENANT, conversation_id="unavailable-history",
            role="assistant", sequence=1, content="Restricted", metadata_={"context_receipt": {
                "items": [{"source_type": "vault", "source_id": "revoked-source"}]}}))
        await db.commit()
    async with factory() as db:
        context = await _fetch_collection_context(collection_id=collection_id, tenant_id=TENANT,
            workspace_id=WORKSPACE, user_id=OWNER, db=db)
        assert "Restricted client economics" not in str(context.fragments)


@pytest.mark.asyncio
async def test_collection_folder_and_bulk_intake_reuse_document_pipeline(test_client):
    from tests.test_vault_folder_import import _folder_files, _manifest

    collection_id = await _create(test_client)
    other = await _create(test_client, "Unrelated collection")
    headers = {**auth_headers(), "Idempotency-Key": "collection-folder-import-test"}
    folder = await test_client.post("/v1/vault/upload/folder", headers=headers,
        params={"workspace_id": WORKSPACE, "collection_id": collection_id},
        data={"manifest": _manifest()}, files=_folder_files())
    assert folder.status_code == 200, folder.text
    repeated = await test_client.post("/v1/vault/upload/folder", headers=headers,
        params={"workspace_id": WORKSPACE, "collection_id": collection_id},
        data={"manifest": _manifest()}, files=_folder_files())
    assert repeated.status_code == 200 and repeated.json()["import_id"] == folder.json()["import_id"]
    redirected = await test_client.post("/v1/vault/upload/folder", headers=headers,
        params={"workspace_id": WORKSPACE, "collection_id": other},
        data={"manifest": _manifest()}, files=_folder_files())
    assert redirected.status_code == 409
    bulk = await test_client.post("/v1/vault/upload/bulk", headers=auth_headers(),
        params={"workspace_id": WORKSPACE, "collection_id": collection_id},
        files=[("files", ("Budget.txt", b"Controlled budget", "text/plain"))])
    assert bulk.status_code == 200, bulk.text
    current = await test_client.get(f"/v1/collections/{collection_id}/files", headers=auth_headers())
    assert {file["filename"] for file in current.json()["files"]} == {"OM.pdf", "T12.pdf", "Budget.txt"}
    assert (await test_client.get(f"/v1/collections/{other}/files", headers=auth_headers())).json()["files"] == []


@pytest.mark.asyncio
async def test_pending_replacement_does_not_discard_prior_clean_evidence(test_client):
    from cyrenza.collections import unresolved_collection_versions
    from cyrenza.pipeline.context import ContextProviderState, _fetch_rag_context

    collection_id = await _create(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        original = VaultFileRow(id="clean-prior", tenant_id=TENANT, workspace_id=WORKSPACE, owner_id=OWNER,
            filename="rates.txt", document_type="txt", size_bytes=5, storage_path="controlled/clean",
            status="ready", security_status="clean", is_indexed=True, indexing_status="indexed")
        candidate = VaultFileRow(id="pending-next", tenant_id=TENANT, workspace_id=WORKSPACE, owner_id=OWNER,
            filename="rates.txt", document_type="txt", size_bytes=5, storage_path="controlled/pending",
            status="quarantined", security_status="pending", is_latest=False, parent_file_id=original.id, version=2)
        db.add_all([original, candidate])
        await db.commit()
    response = await test_client.post(f"/v1/collections/{collection_id}/files", headers=auth_headers(),
        json={"file_ids": ["clean-prior", "pending-next"]})
    assert response.status_code == 200
    with patch("cyrenza.rag.query.semantic_search", new_callable=AsyncMock, return_value=[]) as search:
        async with factory() as db:
            files = list((await db.scalars(select(VaultFileRow).where(VaultFileRow.id.in_(["clean-prior", "pending-next"])))).all())
            assert not await unresolved_collection_versions(files, session=db)
            result = await _fetch_rag_context("rate", TENANT, WORKSPACE, OWNER, db, collection_id=collection_id)
            assert result.state == ContextProviderState.DEGRADED
        assert search.await_args.kwargs["source_ids"] == ["clean-prior"]


async def _seed_earlier_collection_work(client):
    from cyrenza.models import (
        ProfessionalWorkEvidenceRow,
        ProfessionalWorkRow,
        TabularCellRow,
        TabularColumnRow,
        TabularSubjectRow,
        TabularTableRow,
    )

    collection_id = await _create(client, "Quarterly asset operations")
    unrelated = await _create(client, "Unrelated account work")
    factory = client._transport.app.state.session_factory_test
    common = {"tenant_id": TENANT, "workspace_id": WORKSPACE}
    async with factory() as db:
        source = VaultFileRow(id="continuity-budget-source", **common, owner_id=OWNER,
            filename="Operating budget.txt", document_type="txt", size_bytes=25,
            storage_path="controlled/budget.txt", status="ready", security_status="clean",
            content_hash="a" * 64)
        work = ProfessionalWorkRow(id="continuity-budget-work", **common,
            assignment_type="operating_reconciliation", title="Budget reconciliation",
            purpose="Reconcile actual operating expense against budget.",
            status="in_progress", created_by_user_id=OWNER)
        origin = ConversationRow(id="continuity-original", **common, user_id=OWNER,
            collection_id=collection_id, title="Earlier quarterly review",
            created_at=datetime(2020, 1, 1, tzinfo=UTC), updated_at=datetime(2020, 1, 1, tzinfo=UTC))
        other = ConversationRow(id="continuity-unrelated", **common, user_id=OWNER,
            collection_id=unrelated, title="Other client operating budget")
        db.add_all([source, work, origin, other])
        await db.flush()
        db.add(ProfessionalWorkEvidenceRow(**common, professional_work_id=work.id,
            vault_file_id=source.id, vault_file_version=1, role="primary", admitted_by_user_id=OWNER))
        table = TabularTableRow(id="continuity-budget-table", **common, professional_work_id=work.id,
            title="Operating budget reconciliation", purpose=work.purpose, row_subject_type="period",
            status="ready", version=3, owner_user_id=OWNER, created_by_user_id=OWNER,
            context_sources=[{"source_type": "vault", "source_id": source.id}])
        db.add(table)
        await db.flush()
        column = TabularColumnRow(id="continuity-budget-column", **common, tabular_id=table.id,
            key="budget", label="Budget", mode="manual", data_type="money", created_by_user_id=OWNER)
        subject = TabularSubjectRow(id="continuity-budget-period", **common, tabular_id=table.id,
            record_key="q1", label="Q1", subject_type="period", created_by_user_id=OWNER)
        db.add_all([column, subject])
        await db.flush()
        db.add(TabularCellRow(id="continuity-budget-cell", **common, tabular_id=table.id,
            row_id=subject.id, column_id=column.id, value=100000, display_value="USD 100,000",
            execution_status="completed", basis="Controlled budget input", revision_number=1,
            provenance_sources=[{"vault_file_id": source.id, "filename": source.filename}]))
        db.add(ArtifactRow(id="continuity-budget-document", **common, conversation_id=origin.id,
            title="Operating budget memorandum", format="docx", version=2,
            storage_path="controlled/budget-review.docx", metadata_={"_authorization_references": [["vault", source.id]], "is_stale": True,
                "tabular_document": {"kind": "comparison", "claims": [{"tabular_id": table.id, "tabular_version": 3}]}}))
        db.add(ArtifactRow(id="continuity-unrelated-document", **common, conversation_id=other.id,
            title="Operating budget — private other Collection", format="docx", storage_path="controlled/other.docx"))
        db.add(MessageRow(id="continuity-original-result", tenant_id=TENANT, conversation_id=origin.id,
            role="assistant", content="OLD_CHAT_FIGURE_MUST_NOT_BE_RECALLED", sequence=1,
            created_at=datetime(2020, 1, 1, tzinfo=UTC), tool_calls=[{
                "id": "continuity-saved-tool", "name": "tabular", "result_is_error": False,
                "presentation": {"kind": "resource", "title": table.title,
                    "reference": {"kind": "tabular", "id": table.id, "title": table.title}},
            }]))
        for number in range(20):
            later = ConversationRow(id=f"continuity-later-{number}", **common, user_id=OWNER,
                collection_id=collection_id, title="Insurance review", updated_at=datetime(2025, 1, 1, tzinfo=UTC))
            db.add(later)
            await db.flush()
            db.add(ArtifactRow(id=f"continuity-insurance-{number}", **common, conversation_id=later.id,
                title="Insurance schedule", format="docx", storage_path=f"controlled/insurance-{number}.docx"))
        await db.commit()
    admitted = await client.post(f"/v1/collections/{collection_id}/files", headers=auth_headers(),
                                json={"file_ids": ["continuity-budget-source"]})
    assert admitted.status_code == 200
    return collection_id, factory


@pytest.mark.asyncio
async def test_collection_recall_finds_requested_output_after_source_change_details(test_client):
    from cyrenza.pipeline.context import _fetch_collection_context

    collection_id, factory = await _seed_earlier_collection_work(test_client)
    async with factory() as db:
        context = await _fetch_collection_context(collection_id=collection_id, tenant_id=TENANT,
            workspace_id=WORKSPACE, user_id=OWNER, db=db, query=(
                "Alpha has revised its origination fee to USD 2,500. The revised proposal replaces "
                "its earlier proposal; all other terms are unchanged. Update the operating budget "
                "reconciliation and memorandum, keeping the earlier output intact."))
        assert "continuity-budget-document" in {fragment.provenance.source_id for fragment in context.fragments}
        import json
        previous = next(fragment for fragment in context.fragments if fragment.provenance.source_id == "continuity-budget-document")
        result = json.loads(previous.content)["saved_document"]
        assert result["result_kind"] == "comparison" and result["format"] == "docx"
        assert previous.provenance.stale is True
        assert result["produced_from_tables"] == [{"tabular_id": "continuity-budget-table", "version": 3}]
        assert "continuity-unrelated-document" not in {fragment.provenance.source_id for fragment in context.fragments}


@pytest.mark.asyncio
async def test_active_conversation_is_not_duplicated_as_collection_prior_work(test_client):
    from cyrenza.pipeline.context import _fetch_collection_context

    collection_id, factory = await _seed_earlier_collection_work(test_client)
    current_id = "continuity-later-0"
    async with factory() as db:
        before = await _fetch_collection_context(collection_id=collection_id, tenant_id=TENANT,
            workspace_id=WORKSPACE, user_id=OWNER, db=db, conversation_id=current_id,
            query="Operating budget reconciliation")
        (await db.get(ConversationRow, current_id)).title = "Operating budget current instruction"
        db.add(ArtifactRow(id="current-turn-budget-document", tenant_id=TENANT, workspace_id=WORKSPACE,
            conversation_id=current_id, title="Operating budget current document", format="docx",
            storage_path="controlled/current-budget.docx"))
        await db.commit()
        after = await _fetch_collection_context(collection_id=collection_id, tenant_id=TENANT,
            workspace_id=WORKSPACE, user_id=OWNER, db=db, conversation_id=current_id,
            query="Operating budget reconciliation")
        assert [(fragment.provenance.source_id, fragment.provenance.source_hash, fragment.content)
                for fragment in before.fragments] == [
                    (fragment.provenance.source_id, fragment.provenance.source_hash, fragment.content)
                    for fragment in after.fragments]
        assert {fragment.provenance.source_id for fragment in after.fragments} >= {
            "continuity-budget-table", "continuity-budget-document"}
        # These remain navigable in the Collection and readable by the active
        # conversation provider; only duplicated prior-work context is excluded.
        whole = await _fetch_collection_context(collection_id=collection_id, tenant_id=TENANT,
            workspace_id=WORKSPACE, user_id=OWNER, db=db, query="Operating budget reconciliation")
        assert "current-turn-budget-document" in {fragment.provenance.source_id for fragment in whole.fragments}


@pytest.mark.asyncio
async def test_collection_finds_older_relevant_work_with_current_receipts_not_prior_chat(test_client):
    import json

    from cyrenza.models import TabularCellRow, TabularTableRow
    from cyrenza.pipeline.context import _fetch_collection_context, build_context_receipt

    collection_id, factory = await _seed_earlier_collection_work(test_client)
    async with factory() as db:
        context = await _fetch_collection_context(collection_id=collection_id, tenant_id=TENANT,
            workspace_id=WORKSPACE, user_id=OWNER, db=db,
            query="Show the operating budget reconciliation and memorandum.")
        referenced = {fragment.provenance.source_type: fragment for fragment in context.fragments}
        assert referenced["tabular"].provenance.source_id == "continuity-budget-table"
        assert referenced["tabular"].provenance.version == "3"
        assert referenced["artifact"].provenance.source_id == "continuity-budget-document"
        assert referenced["artifact"].provenance.stale is True
        table_finding = json.loads(referenced["tabular"].content)
        document_finding = json.loads(referenced["artifact"].content)
        assert not {'status', 'stale', 'cell_states'} & table_finding['saved_tabular'].keys()
        assert not {'stale', 'is_latest'} & document_finding['saved_document'].keys()
        assert 'instruction start' in table_finding['scope_note']
        assert 'instruction start' in document_finding['scope_note']
        body = " ".join(fragment.content for fragment in context.fragments)
        assert "OLD_CHAT_FIGURE_MUST_NOT_BE_RECALLED" not in body
        assert "private other Collection" not in body
        assert "Insurance schedule" not in body
        receipt = build_context_receipt(tenant_id=TENANT, workspace_id=WORKSPACE, user_id=OWNER,
            collection_id=collection_id, conversation_id=None, deal_id=None,
            query="Operating budget", provider_states={"collection": "found"}, fragments=context.fragments)
        assert any(item.source_type == "tabular" and item.source_id == "continuity-budget-table" for item in receipt.items)
        table = await db.get(TabularTableRow, "continuity-budget-table")
        table.version += 1
        (await db.get(TabularCellRow, "continuity-budget-cell")).is_stale = True
        await db.commit()
    async with factory() as db:
        changed = await _fetch_collection_context(collection_id=collection_id, tenant_id=TENANT,
            workspace_id=WORKSPACE, user_id=OWNER, db=db, query="Operating budget reconciliation")
        table_ref = next(fragment for fragment in changed.fragments if fragment.provenance.source_type == "tabular")
        assert table_ref.provenance.version == "4" and table_ref.provenance.stale is True
        assert 'cell_states' not in json.loads(table_ref.content)['saved_tabular']
        assert table_ref.provenance.source_hash != referenced["tabular"].provenance.source_hash
        source = await db.get(VaultFileRow, "continuity-budget-source")
        source.deleted_at = datetime.now(UTC)
        await db.commit()
    async with factory() as db:
        denied = await _fetch_collection_context(collection_id=collection_id, tenant_id=TENANT,
            workspace_id=WORKSPACE, user_id=OWNER, db=db, query="Operating budget reconciliation")
        assert denied.state.value == "denied" and denied.fragments == []


@pytest.mark.asyncio
async def test_fresh_collection_conversation_reopens_existing_table_without_file_reattachment(test_client):
    import json

    from sqlalchemy import func

    from cyrenza.llm.providers import BlockDelta, BlockStart, BlockStop, MessageEnd
    from cyrenza.llm.registry import get_model
    from cyrenza.models import TabularTableRow

    collection_id, factory = await _seed_earlier_collection_work(test_client)
    calls = 0

    async def provider(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            prompt = str(kwargs["messages"])
            assert "continuity-budget-table" in prompt
            assert "OLD_CHAT_FIGURE_MUST_NOT_BE_RECALLED" not in prompt
        async def events():
            if calls == 1:
                yield BlockStart(block_type="tool_use", block_id="open-prior-table", tool_name="tabular")
                yield BlockDelta(delta_type="input_json_delta", partial_json=json.dumps({
                    "instruction": "Open the saved operating budget reconciliation.", "tabular_id": "continuity-budget-table"}))
                yield BlockStop()
                yield MessageEnd(stop_reason="tool_use", input_tokens=20, output_tokens=10)
            else:
                yield BlockStart(block_type="text", block_id="answer")
                yield BlockDelta(delta_type="text_delta", text="Here is the saved operating budget reconciliation.")
                yield BlockStop()
                yield MessageEnd(stop_reason="end_turn", input_tokens=20, output_tokens=10)
        return events(), get_model("claude-sonnet-4-6"), "anthropic"

    with patch("cyrenza.routers.chat.get_redis", return_value=AsyncMock()), \
         patch("cyrenza.pipeline.stream.stream_with_fallback", provider), \
         patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock):
        response = await test_client.post("/v1/chat/completions", headers=auth_headers(), json={
            "workspace_id": WORKSPACE, "collection_id": collection_id,
            "message": "Open the earlier operating budget reconciliation.", "stream": False,
        })
    assert response.status_code == 200, response.text
    assert calls == 2
    assert response.json()["conversation_id"] != "continuity-original"
    assert any((result.get("presentation") or {}).get("reference", {}).get("id") == "continuity-budget-table"
               for result in response.json()["results"])
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(TabularTableRow)) == 1
        row = await db.scalar(select(MessageRow).where(MessageRow.conversation_id == response.json()["conversation_id"], MessageRow.role == "assistant"))
        assert any(item["source_type"] == "tabular" and item["source_id"] == "continuity-budget-table"
                   for item in row.metadata_["context_receipt"]["items"])


@pytest.mark.asyncio
async def test_assistant_can_return_the_same_saved_document_without_new_production(test_client):
    from cyrenza.tools.base import ToolContext
    from cyrenza.tools.professional_production import ProfessionalProductionTool

    collection_id, factory = await _seed_earlier_collection_work(test_client)
    tool = ProfessionalProductionTool()
    with patch.object(tool._operations, "safe_execute", new_callable=AsyncMock) as production:
        async with factory() as db:
            ctx = ToolContext(tenant_id=TENANT, workspace_id=WORKSPACE, user_id=OWNER,
                db=db, redis=AsyncMock(), collection_id=collection_id)
            reopened = await tool.safe_execute({"instruction": "Show the earlier operating budget memorandum.",
                "document_id": "continuity-budget-document"}, ctx)
            assert not reopened.is_error, reopened.error_message
            assert reopened.data["artifact_id"] == "continuity-budget-document"
            assert reopened.data["version"] == 2 and reopened.data["stale"] is True
            assert reopened.data["effects"] == []
            denied = await tool.safe_execute({"instruction": "Show the other memorandum.",
                "document_id": "continuity-unrelated-document"}, ctx)
            assert denied.is_error and "private other Collection" not in denied.error_message
            wrong = await tool.safe_execute({"instruction": "Rename the earlier memorandum.",
                "document_id": "continuity-budget-document", "title": "Renamed", "format": "docx"}, ctx)
            assert wrong.is_error
        production.assert_not_awaited()
    async with factory() as db:
        (await db.get(VaultFileRow, "continuity-budget-source")).deleted_at = datetime.now(UTC)
        await db.commit()
    async with factory() as db:
        revoked = await tool.safe_execute({"instruction": "Open the memorandum.",
            "document_id": "continuity-budget-document"}, ToolContext(tenant_id=TENANT,
            workspace_id=WORKSPACE, user_id=OWNER, db=db, redis=AsyncMock(), collection_id=collection_id))
        assert revoked.is_error


@pytest.mark.asyncio
async def test_collection_saved_document_is_one_result_live_and_reopened(test_client):
    import json

    from sqlalchemy import func

    from cyrenza.llm.providers import BlockDelta, BlockStart, BlockStop, MessageEnd
    from cyrenza.llm.registry import get_model
    from cyrenza.pipeline.sse_accumulator import _parse_sse_frame

    collection_id, factory = await _seed_earlier_collection_work(test_client)
    calls = 0

    async def provider(**kwargs):
        nonlocal calls
        calls += 1
        prompt = str(kwargs["messages"])
        if calls == 1:
            assert "continuity-budget-document" in prompt
            assert "OLD_CHAT_FIGURE_MUST_NOT_BE_RECALLED" not in prompt
        else:
            assert '"produced_this_turn": false' in prompt and '"stale": true' in prompt

        async def events():
            if calls == 1:
                yield BlockStart(block_type="tool_use", block_id="return-prior-document", tool_name="professional_production")
                yield BlockDelta(delta_type="input_json_delta", partial_json=json.dumps({
                    "instruction": "Open the earlier operating budget memorandum.",
                    "document_id": "continuity-budget-document"}))
                yield BlockStop()
                yield MessageEnd(stop_reason="tool_use", input_tokens=20, output_tokens=10)
            else:
                yield BlockStart(block_type="text", block_id="answer")
                yield BlockDelta(delta_type="text_delta", text="Here is the earlier operating budget memorandum. It is out of date, not a revised analysis.")
                yield BlockStop()
                yield MessageEnd(stop_reason="end_turn", input_tokens=20, output_tokens=10)
        return events(), get_model("claude-sonnet-4-6"), "anthropic"

    redis = AsyncMock()
    redis.incr.return_value = 1
    redis.xadd.side_effect = [f"{index}-0" for index in range(100)]
    with patch("cyrenza.routers.chat.get_redis", return_value=redis), \
         patch("cyrenza.pipeline.stream.stream_with_fallback", provider), \
         patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock):
        response = await test_client.post("/v1/chat/completions", headers=auth_headers(), json={
            "workspace_id": WORKSPACE, "collection_id": collection_id,
            "message": "Open the earlier operating budget memorandum.", "stream": True,
        })
    assert response.status_code == 200, response.text
    frames = [_parse_sse_frame(frame + b"\n\n") for frame in response.content.split(b"\n\n") if frame.strip()]
    events = [(frame[0], json.loads(frame[2])) for frame in frames if frame and frame[0] != "ping"]
    live = [event for kind, event in events if kind == "result"]
    assert len(live) == 1 and live[0]["document"]["artifact_id"] == "continuity-budget-document"
    assert live[0]["document"]["actions"] == []
    assert calls == 2
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(ArtifactRow)) == 22
        new_message = await db.scalar(select(MessageRow).where(MessageRow.role == "assistant",
            MessageRow.conversation_id != "continuity-original"))
        receipt = new_message.metadata_["context_receipt"]
        assert any(item["source_type"] == "artifact" and item["source_id"] == "continuity-budget-document"
                   and item["version"] == "2" and item["stale"] for item in receipt["items"])
        reopened = await test_client.get(f"/v1/conversations/{new_message.conversation_id}", headers=auth_headers())
    assert reopened.status_code == 200, reopened.text
    restored = next(message for message in reopened.json()["messages"] if message["role"] == "assistant")
    assert restored["results"] == [{key: live[0][key] for key in ("result_id", "kind", "document")}]
    assert "out of date" in restored["content"]
    async with factory() as db:
        (await db.get(VaultFileRow, "continuity-budget-source")).deleted_at = datetime.now(UTC)
        await db.commit()
    assert (await test_client.get(live[0]["document"]["download_url"], headers=auth_headers())).status_code == 404
    assert (await test_client.get(f"/v1/conversations/{new_message.conversation_id}", headers=auth_headers())).status_code == 404
