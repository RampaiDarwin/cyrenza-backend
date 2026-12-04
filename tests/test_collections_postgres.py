"""Collection identity and evidence links obey real PostgreSQL RLS."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select, text

from cyrenza.db import set_current_tenant
from cyrenza.models import CollectionFileRow, CollectionRow, ConversationRow
from tests.test_rls_production import TENANT_A, TENANT_B, real_db  # noqa: F401

pytestmark = pytest.mark.real_db


@pytest.mark.asyncio
async def test_saved_result_pages_keep_native_timestamp_order_and_recheck_revoked_boundary(real_db):  # noqa: F811
    import base64
    import json
    from datetime import UTC, datetime, timedelta

    from fastapi import HTTPException

    from cyrenza.auth.middleware import AuthContext
    from cyrenza.models import ArtifactRow, MessageRow, VaultFileRow
    from cyrenza.routers.collections import list_results

    _, factory = real_db
    auth = AuthContext(tenant_id=TENANT_A, user_id=f'user-{TENANT_A}', role='user')
    set_current_tenant(TENANT_A)
    stamp = datetime(2026, 10, 14, 0, 0, 0, 123456, tzinfo=UTC)
    async with factory() as writer:
        writer.add(CollectionRow(id='paged-collection', tenant_id=TENANT_A,
            workspace_id=f'ws-{TENANT_A}', owner_id=auth.user_id, name='Continuing comparisons'))
        await writer.flush()
        for index in range(3):
            writer.add(ConversationRow(id=f'paged-conversation-{index}', tenant_id=TENANT_A,
                workspace_id=f'ws-{TENANT_A}', user_id=auth.user_id,
                collection_id='paged-collection', title=f'Private comparison {index}'))
            writer.add(VaultFileRow(id=f'paged-file-{index}', tenant_id=TENANT_A,
                workspace_id=f'ws-{TENANT_A}', owner_id=auth.user_id,
                filename=f'proposal-{index}.txt', storage_path='controlled', document_type='txt',
                size_bytes=10, status='ready', security_status='clean'))
        await writer.flush()
        for index, count in enumerate((65, 1, 1)):
            calls = []
            for number in range(count):
                identifier = f'page-output-{index}-{number}'
                document = {'artifact_id': identifier, 'title': f'Comparison {index}-{number}',
                    'format': 'pdf', 'filename': 'comparison.pdf', 'size_bytes': 10,
                    'download_url': f'/v1/artifacts/{identifier}/download'}
                writer.add(ArtifactRow(id=identifier, tenant_id=TENANT_A, workspace_id=f'ws-{TENANT_A}',
                    conversation_id=f'paged-conversation-{index}', title=document['title'],
                    format='pdf', storage_path='controlled', metadata_={
                        '_authorization_references': [['vault', f'paged-file-{index}']]}))
                calls.append({'name': 'professional_production', 'result_is_error': False,
                              'result_content': json.dumps(document)})
            writer.add(MessageRow(id=f'page-message-{index}', tenant_id=TENANT_A,
                conversation_id=f'paged-conversation-{index}', role='assistant', sequence=1,
                content='Saved work.', created_at=stamp, tool_calls=calls))
        await writer.commit()
    identifiers, cursor = [], None
    for _ in range(8):
        async with factory() as reader:
            page = await list_results(collection_id='paged-collection', limit=11, cursor=cursor, auth=auth, session=reader)
        identifiers.extend(entry.result.document.artifact_id for entry in page.items)
        cursor = page.next_cursor
        if not cursor:
            break
    assert identifiers == [f'page-output-0-{number}' for number in range(65)] + ['page-output-1-0', 'page-output-2-0']
    assert cursor is None
    async with factory() as reader:
        first = await list_results(collection_id='paged-collection', limit=11, cursor=None, auth=auth, session=reader)
    async with factory() as writer:
        (await writer.get(VaultFileRow, 'paged-file-0')).deleted_at = datetime.now(UTC)
        writer.add(MessageRow(id='newer-page-message', tenant_id=TENANT_A,
            conversation_id='paged-conversation-2', role='assistant', sequence=2,
            content='Newer work.', created_at=stamp + timedelta(seconds=1),
            tool_calls=(await writer.get(MessageRow, 'page-message-2')).tool_calls))
        await writer.commit()
    async with factory() as reader:
        page = await list_results(collection_id='paged-collection', limit=11, cursor=first.next_cursor, auth=auth, session=reader)
        assert [entry.message_id for entry in page.items] == ['page-message-1', 'page-message-2']
        assert page.next_cursor is None
        invalid = json.loads(base64.urlsafe_b64decode(first.next_cursor + '=' * (-len(first.next_cursor) % 4)))
        invalid['created_at'] = '2026-10-14T00:00:00'
        cursor = base64.urlsafe_b64encode(json.dumps(invalid).encode()).decode()
        with pytest.raises(HTTPException) as malformed:
            await list_results(collection_id='paged-collection', limit=11, cursor=cursor, auth=auth, session=reader)
        assert malformed.value.status_code == 422
    set_current_tenant(TENANT_B)
    async with factory() as reader:
        with pytest.raises(HTTPException) as denied:
            await list_results(collection_id='paged-collection', limit=11, cursor=first.next_cursor,
                auth=AuthContext(tenant_id=TENANT_B, user_id=f'user-{TENANT_B}', role='owner'), session=reader)
        assert denied.value.status_code == 404


@pytest.mark.asyncio
async def test_collection_and_files_cannot_cross_tenants(real_db):  # noqa: F811 — imported pytest fixture
    _, factory = real_db
    set_current_tenant(TENANT_A)
    async with factory() as writer:
        writer.add(CollectionRow(id="private-collection-a", tenant_id=TENANT_A,
            workspace_id=f"ws-{TENANT_A}", owner_id=f"user-{TENANT_A}",
            name="Asset operations"))
        await writer.flush()
        writer.add(CollectionFileRow(id="private-link-a", tenant_id=TENANT_A,
            workspace_id=f"ws-{TENANT_A}", collection_id="private-collection-a",
            vault_file_id=f"vf-{TENANT_A}", added_by_user_id=f"user-{TENANT_A}"))
        conversation = await writer.get(ConversationRow, f"conv-{TENANT_A}")
        conversation.collection_id = "private-collection-a"
        await writer.commit()

    set_current_tenant(TENANT_B)
    async with factory() as reader:
        assert await reader.get(CollectionRow, "private-collection-a") is None
        assert await reader.get(CollectionFileRow, "private-link-a") is None
        assert await reader.scalar(select(ConversationRow.collection_id).where(
            ConversationRow.id == f"conv-{TENANT_A}")) is None
    set_current_tenant(TENANT_A)
    async with factory() as owner:
        assert (await owner.get(CollectionRow, "private-collection-a")).name == "Asset operations"
        assert (await owner.get(CollectionFileRow, "private-link-a")).vault_file_id == f"vf-{TENANT_A}"


@pytest.mark.asyncio
async def test_collection_admission_retries_serialize_to_one_link(real_db):  # noqa: F811
    import asyncio

    from cyrenza.auth.middleware import AuthContext
    from cyrenza.collections import add_collection_files, require_collection

    _, factory = real_db
    set_current_tenant(TENANT_A)
    async with factory() as writer:
        writer.add(CollectionRow(id="concurrent-collection", tenant_id=TENANT_A,
            workspace_id=f"ws-{TENANT_A}", owner_id=f"user-{TENANT_A}", name="Concurrent asset work"))
        await writer.commit()
    auth = AuthContext(tenant_id=TENANT_A, user_id=f"user-{TENANT_A}", role="user")

    async def admit():
        async with factory() as writer:
            row = await require_collection("concurrent-collection", auth=auth, session=writer, min_role="editor")
            await add_collection_files(collection=row, file_ids=[f"vf-{TENANT_A}"], auth=auth, session=writer)
            await writer.commit()
    await asyncio.wait_for(asyncio.gather(*(admit() for _ in range(8))), timeout=15)
    async with factory() as reader:
        assert await reader.scalar(select(func.count()).select_from(CollectionFileRow).where(
            CollectionFileRow.collection_id == "concurrent-collection")) == 1
        privileges = (await reader.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user"))).one()
        assert privileges == (False, False)


@pytest.mark.asyncio
async def test_collection_link_cannot_be_inserted_with_another_tenant(real_db):  # noqa: F811
    from sqlalchemy.exc import DBAPIError

    _, factory = real_db
    set_current_tenant(TENANT_A)
    async with factory() as writer:
        writer.add(CollectionRow(id="write-protected-collection", tenant_id=TENANT_A,
            workspace_id=f"ws-{TENANT_A}", owner_id=f"user-{TENANT_A}", name="Protected source"))
        await writer.commit()
    set_current_tenant(TENANT_B)
    async with factory() as attacker:
        attacker.add(CollectionFileRow(tenant_id=TENANT_A, workspace_id=f"ws-{TENANT_A}",
            collection_id="write-protected-collection", vault_file_id=f"vf-{TENANT_A}",
            added_by_user_id=f"user-{TENANT_A}"))
        with pytest.raises(DBAPIError):
            await attacker.commit()
        await attacker.rollback()


@pytest.mark.asyncio
async def test_selection_and_archive_writes_do_not_deadlock_or_lose_other_preferences(real_db):  # noqa: F811
    import asyncio

    from cyrenza.auth.middleware import AuthContext
    from cyrenza.collections import require_collection, set_collection_archived, set_selected_collection
    from cyrenza.models import UserRow

    _, factory = real_db
    set_current_tenant(TENANT_A)
    auth = AuthContext(tenant_id=TENANT_A, user_id=f"user-{TENANT_A}", role="user")
    async with factory() as writer:
        user = await writer.get(UserRow, auth.user_id)
        user.preferences = {"theme": "dark", "professional": {"response_detail": "concise"}}
        writer.add_all([CollectionRow(id=identifier, tenant_id=TENANT_A,
            workspace_id=f"ws-{TENANT_A}", owner_id=auth.user_id, name=identifier)
            for identifier in ("selected-folder", "archived-folder")])
        await writer.commit()

    async def choose():
        async with factory() as writer:
            await set_selected_collection(auth=auth, session=writer,
                workspace_id=f"ws-{TENANT_A}", collection_id="selected-folder")
            await writer.commit()

    async def archive():
        async with factory() as writer:
            row = await require_collection("archived-folder", auth=auth, session=writer)
            await set_collection_archived(auth=auth, session=writer, collection=row, archived=True)
            await writer.commit()

    await asyncio.wait_for(asyncio.gather(*(choose() if i % 2 else archive() for i in range(8))), timeout=15)
    async with factory() as reader:
        user = await reader.get(UserRow, auth.user_id)
        assert user.preferences["theme"] == "dark"
        assert user.preferences["professional"] == {"response_detail": "concise"}
        assert user.preferences["selected_collection_by_account"][f"ws-{TENANT_A}"] == "selected-folder"
        assert (await reader.get(CollectionRow, "archived-folder")).archived_at is not None


@pytest.mark.asyncio
async def test_readable_unindexed_collection_search_retains_scope_and_revocation(real_db):  # noqa: F811
    from datetime import UTC, datetime
    from unittest.mock import AsyncMock

    from cyrenza.auth.middleware import AuthContext
    from cyrenza.collections import add_collection_files
    from cyrenza.models import VaultFileRow
    from cyrenza.tools.base import ToolContext
    from cyrenza.tools.vault_evidence import VaultEvidenceTool

    _, factory = real_db
    set_current_tenant(TENANT_A)
    auth = AuthContext(tenant_id=TENANT_A, user_id=f"user-{TENANT_A}", role="user")
    async with factory() as writer:
        collection = CollectionRow(id="unindexed-collection-a", tenant_id=TENANT_A,
            workspace_id=f"ws-{TENANT_A}", owner_id=auth.user_id, name="Lender comparison")
        writer.add(collection)
        await writer.flush()
        source = await writer.get(VaultFileRow, f"vf-{TENANT_A}")
        source.security_status = "clean"
        source.is_indexed = False
        source.indexing_status = "pending"
        writer.add(VaultFileRow(id="unrelated-source-a", tenant_id=TENANT_A,
            workspace_id=collection.workspace_id, owner_id=auth.user_id, filename="lender.txt",
            storage_path="controlled/unrelated.txt", document_type="txt", size_bytes=10,
            status="ready", security_status="clean", is_indexed=False))
        await writer.flush()
        await add_collection_files(collection=collection, file_ids=[source.id], auth=auth, session=writer)
        await writer.commit()

    request = {"instruction": "Find the borrowing terms.", "query": "borrowing terms", "entity": "Northbank"}
    async with factory() as reader:
        ctx = ToolContext(tenant_id=TENANT_A, workspace_id=f"ws-{TENANT_A}", user_id=auth.user_id,
            collection_id="unindexed-collection-a", db=reader, redis=AsyncMock(), enforce_authorization=True)
        found = await VaultEvidenceTool().safe_execute(request, ctx)
        assert not found.is_error, found.error_message
        assert found.data["results"] == [] and found.data["retrieval_state"] == "degraded"
        assert [source["file_id"] for source in found.data["available_sources"]] == [f"vf-{TENANT_A}"]
        privileges = (await reader.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user"))).one()
        assert privileges == (False, False)

    set_current_tenant(TENANT_B)
    async with factory() as reader:
        denied = await VaultEvidenceTool().safe_execute(request, ToolContext(
            tenant_id=TENANT_B, workspace_id=f"ws-{TENANT_B}", user_id=f"user-{TENANT_B}",
            collection_id="unindexed-collection-a", db=reader, redis=AsyncMock(), enforce_authorization=True))
        assert denied.is_error and not denied.data.get("available_sources")
        assert "unrelated-source-a" not in str(denied.data)

    set_current_tenant(TENANT_A)
    async with factory() as writer:
        (await writer.get(VaultFileRow, f"vf-{TENANT_A}")).deleted_at = datetime.now(UTC)
        await writer.commit()
    async with factory() as reader:
        ctx.db = reader
        denied = await VaultEvidenceTool().safe_execute(request, ctx)
        assert denied.is_error and denied.data["retrieval_state"] == "denied"
        assert not denied.data.get("available_sources")


@pytest.mark.asyncio
async def test_collection_prior_work_context_retains_pg_scope_and_revocation(real_db):  # noqa: F811
    from unittest.mock import AsyncMock

    from fastapi import HTTPException

    from cyrenza.models import (
        ArtifactRow,
        MessageRow,
        ProfessionalWorkEvidenceRow,
        ProfessionalWorkRow,
        TabularTableRow,
        VaultFileRow,
    )
    from cyrenza.pipeline.context import _fetch_collection_context
    from cyrenza.tools.base import ToolContext
    from cyrenza.tools.professional_production import ProfessionalProductionTool

    _, factory = real_db
    set_current_tenant(TENANT_A)
    async with factory() as writer:
        collection = CollectionRow(id="prior-work-collection-a", tenant_id=TENANT_A,
            workspace_id=f"ws-{TENANT_A}", owner_id=f"user-{TENANT_A}", name="Asset budget")
        work = ProfessionalWorkRow(id="prior-work-authority-a", tenant_id=TENANT_A,
            workspace_id=collection.workspace_id, created_by_user_id=collection.owner_id,
            title="Operating budget reconciliation", purpose="Review budget inputs",
            assignment_type="operating_reconciliation", status="in_progress")
        writer.add_all([collection, work])
        await writer.flush()
        conversation = await writer.get(ConversationRow, f"conv-{TENANT_A}")
        conversation.collection_id = collection.id
        file = await writer.get(VaultFileRow, f"vf-{TENANT_A}")
        file.security_status = "clean"
        writer.add(CollectionFileRow(tenant_id=TENANT_A, workspace_id=collection.workspace_id,
            collection_id=collection.id, vault_file_id=file.id, added_by_user_id=collection.owner_id))
        writer.add(ProfessionalWorkEvidenceRow(tenant_id=TENANT_A, workspace_id=collection.workspace_id,
            professional_work_id=work.id, vault_file_id=file.id, vault_file_version=1,
            role="primary", admitted_by_user_id=collection.owner_id))
        table = TabularTableRow(id="prior-budget-table-a", tenant_id=TENANT_A,
            workspace_id=collection.workspace_id, professional_work_id=work.id,
            title=work.title, row_subject_type="period", version=7, status="ready",
            owner_user_id=collection.owner_id, created_by_user_id=collection.owner_id)
        writer.add(table)
        await writer.flush()
        writer.add(MessageRow(tenant_id=TENANT_A, conversation_id=conversation.id,
            role="assistant", content="Do not import this answer as a new fact.", sequence=1,
            tool_calls=[{"id": "prior-budget-call-a", "name": "tabular", "result_is_error": False,
                "presentation": {"kind": "resource", "title": table.title,
                    "reference": {"kind": "tabular", "id": table.id, "title": table.title}}}]))
        writer.add(ArtifactRow(id="prior-budget-document-a", tenant_id=TENANT_A,
            workspace_id=collection.workspace_id, conversation_id=conversation.id,
            title="Operating budget memorandum", format="docx", version=3,
            storage_path="controlled/budget.docx",
            metadata_={"_authorization_references": [["vault", file.id]]}))
        await writer.commit()
    async with factory() as reader:
        context = await _fetch_collection_context(collection_id="prior-work-collection-a", tenant_id=TENANT_A,
            workspace_id=f"ws-{TENANT_A}", user_id=f"user-{TENANT_A}", db=reader, query="Operating budget")
        fragment = next(fragment for fragment in context.fragments if fragment.provenance.source_type == "tabular")
        assert fragment.provenance.source_id == "prior-budget-table-a" and fragment.provenance.version == "7"
        assert "Do not import this answer" not in str(context.fragments)
        document = next(fragment for fragment in context.fragments if fragment.provenance.source_type == "artifact")
        assert document.provenance.source_id == "prior-budget-document-a" and document.provenance.version == "3"
        opened = await ProfessionalProductionTool().safe_execute({
            "instruction": "Open the earlier budget memorandum.", "document_id": "prior-budget-document-a"},
            ToolContext(tenant_id=TENANT_A, workspace_id=f"ws-{TENANT_A}", user_id=f"user-{TENANT_A}",
                collection_id="prior-work-collection-a", db=reader, redis=AsyncMock(), enforce_authorization=True))
        assert not opened.is_error, opened.error_message
        assert opened.data["artifact_id"] == "prior-budget-document-a" and opened.data["effects"] == []
    set_current_tenant(TENANT_B)
    async with factory() as reader:
        with pytest.raises(HTTPException) as denied:
            await _fetch_collection_context(collection_id="prior-work-collection-a", tenant_id=TENANT_B,
                workspace_id=f"ws-{TENANT_B}", user_id=f"user-{TENANT_B}", db=reader, query="Operating budget")
        assert denied.value.status_code == 404
        opened = await ProfessionalProductionTool().safe_execute({
            "instruction": "Open the earlier budget memorandum.", "document_id": "prior-budget-document-a"},
            ToolContext(tenant_id=TENANT_B, workspace_id=f"ws-{TENANT_B}", user_id=f"user-{TENANT_B}",
                db=reader, redis=AsyncMock(), enforce_authorization=True))
        assert opened.is_error and "Operating budget" not in opened.error_message
    set_current_tenant(TENANT_A)
    async with factory() as writer:
        from datetime import UTC, datetime

        (await writer.get(VaultFileRow, f"vf-{TENANT_A}")).deleted_at = datetime.now(UTC)
        await writer.commit()
    async with factory() as reader:
        denied = await _fetch_collection_context(collection_id="prior-work-collection-a", tenant_id=TENANT_A,
            workspace_id=f"ws-{TENANT_A}", user_id=f"user-{TENANT_A}", db=reader, query="Operating budget")
        assert denied.state.value == "denied" and denied.fragments == []
        opened = await ProfessionalProductionTool().safe_execute({
            "instruction": "Open the earlier budget memorandum.", "document_id": "prior-budget-document-a"},
            ToolContext(tenant_id=TENANT_A, workspace_id=f"ws-{TENANT_A}", user_id=f"user-{TENANT_A}",
                collection_id="prior-work-collection-a", db=reader, redis=AsyncMock(), enforce_authorization=True))
        assert opened.is_error
