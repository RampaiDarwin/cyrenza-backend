"""Actual PostgreSQL connection/process loss, on an explicitly isolated DB."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.db import TenantWorkerSession, clear_current_tenant, set_current_tenant
from cyrenza.pipeline.stream_execution import StreamOwnershipLostError, owned_stream_session
from cyrenza.pipeline.stream_persistence import recover_stale_stream_snapshots

pytestmark = pytest.mark.real_db


@pytest.mark.asyncio
@pytest.mark.parametrize("condition", ["safe", "completed-tool", "completed-tool-text", "table-created", "table-changed", "table-cell-changed", "table-repeat", "document-created", "document-committed", "document-returned", "document-returned-mismatch", "document-receipt-missing", "document-receipt-mismatch", "document-receipt-ambiguous", "document-missing", "document-tampered", "document-location-changed", "document-repeat", "document-reviewed", "valuation-created", "valuation-source-changed", "valuation-assumption-changed", "valuation-reviewed", "valuation-repeat", "checkpoint-context-changed", "checkpoint-call-unresolved", "checkpoint-contract-changed", "checkpoint-newer-text", "tool-intended", "partial-output", "output-delivered", "revoked", "role-changed", "retry-limit", "newer-instruction", "deadline-expired", "stopped", "collection-completed-tool", "collection-document-created", "collection-document-committed", "collection-source-changed", "collection-source-revoked", "collection-checkpoint-context-changed"])
async def test_restart_admission_and_same_turn_completion(
    isolated_stream_database, mock_redis, monkeypatch, condition, tmp_path,
):
    from datetime import UTC, datetime, timedelta
    from unittest.mock import AsyncMock

    from sqlalchemy import select

    from cyrenza import db as database
    from cyrenza.agents.registry import AgentRegistry
    from cyrenza.config import get_settings
    from cyrenza.models import (
        ArtifactRow,
        ChatRequest,
        CollectionFileRow,
        CollectionRow,
        ConversationRow,
        DealDocumentRow,
        DealRow,
        DealValuationRunRow,
        ExtractedFieldRow,
        ExtractedFieldSourceRow,
        MessageRow,
        StreamingMessageSnapshotRow,
        TabularCellRow,
        TabularRunRow,
        TabularTableRow,
        UserRow,
        VaultFileRow,
        WorkspaceMemberRow,
        WorkspaceRow,
    )
    from cyrenza.pipeline.stream_execution import _active
    from tests.test_pipeline import _stream

    factory, admin_engine, tenant, worker_url = isolated_stream_database
    agent_registry = AgentRegistry("cyrenza/agents/definitions")
    agent_registry.load()
    collection_case = condition.startswith("collection-")
    condition = condition.removeprefix("collection-")
    uid, wid, cid, sid = (f"{prefix}-{tenant}" for prefix in ("u", "w", "c", "s"))
    collection_id = f"collection-{tenant}" if collection_case else None
    expected_message_id = f"answer-{tenant}"
    child_required = condition in {"safe", "completed-tool", "completed-tool-text", "source-changed", "source-revoked"} or condition.startswith(("checkpoint-", "table-", "document-", "valuation-"))
    should_complete = condition in {"safe", "completed-tool", "completed-tool-text", "table-created", "document-created", "document-committed", "document-returned", "valuation-created"}
    valuation_instruction = {"instruction":"Value the property using the supplied NOI and cap rate.", "kind":"valuation", "valuation_date":"2026-09-12", "currency":"USD",
                             "inputs":{"methods":["direct_capitalization"], "direct_capitalization":{"noi_field_id":f"noi-{tenant}", "cap_rate":"0.075", "cap_rate_basis":"Explicit controlled assumption"}}}
    document_instruction = {"instruction":"Produce the draft financing note.", "title":"Draft financing note", "format":"docx"}
    monkeypatch.setattr(get_settings(), "storage_backend", "local")
    monkeypatch.setattr(get_settings(), "local_storage_path", str(tmp_path))
    table_instruction = {
        "instruction": "Compare base and downside acquisition scenarios.",
        "subjects": [{"label":label, "source_file_ids":[f"sc-{label[0].lower()}-{tenant}"]}
                     for label in ("Base", "Downside")],
        # Keep an executable question and let its real worker finish before
        # killing the Assistant. Pending-worker recovery has separate cases.
        "questions": [{"label":"Scenario", "instruction":"Describe the supplied scenario.", "method":"interpretation"}],
    }
    created_table_id = None
    created_document_id = None
    created_valuation_id = None
    document_path = None
    document_hash = None
    administrator = async_sessionmaker(admin_engine, expire_on_commit=False)
    try:
        async with administrator() as seed:
            seed.add(UserRow(id=uid, tenant_id=tenant, email=f"{uid}@example.test", status="active" if condition != "revoked" else "disabled", role="user"))
            await seed.flush()
            seed.add(WorkspaceRow(id=wid, tenant_id=tenant, owner_id=uid, name="Controlled", slug=wid, is_personal=True))
            await seed.flush()
            seed.add(WorkspaceMemberRow(id=f"member-{tenant}", tenant_id=tenant, workspace_id=wid, user_id=uid, role="owner"))
            if collection_case:
                seed.add(CollectionRow(id=collection_id, tenant_id=tenant, workspace_id=wid,
                    owner_id=uid, name="Controlled financing notes"))
                seed.add(VaultFileRow(id=f"cs-{tenant}", tenant_id=tenant,
                    workspace_id=wid, owner_id=uid, filename="Terms.txt", document_type="txt",
                    size_bytes=10, storage_path="controlled", status="ready", security_status="clean",
                    content_hash="a" * 64))
                await seed.flush()
                seed.add(CollectionFileRow(tenant_id=tenant, workspace_id=wid,
                    collection_id=collection_id, vault_file_id=f"cs-{tenant}",
                    added_by_user_id=uid))
            if condition.startswith("table-"):
                for label in ("Base", "Downside"):
                    content = f"The supplied scenario is {label}.".encode()
                    filename = f"{label}.txt"
                    (tmp_path / filename).write_bytes(content)
                    seed.add(VaultFileRow(id=f"sc-{label[0].lower()}-{tenant}",
                        tenant_id=tenant, workspace_id=wid, owner_id=uid,
                        filename=filename, document_type="txt", size_bytes=len(content),
                        storage_path=filename, status="ready", security_status="clean",
                        content_hash=hashlib.sha256(content).hexdigest(), is_latest=True))
            deal_id = f"deal-{tenant}" if condition.startswith("valuation-") else None
            if deal_id:
                seed.add(DealRow(id=deal_id, tenant_id=tenant, workspace_id=wid, name="Controlled valuation", deal_type="acquisition", currency="USD", created_by_user_id=uid))
                seed.add(VaultFileRow(id=f"vf-{tenant}", tenant_id=tenant, workspace_id=wid, owner_id=uid, filename="NOI.xlsx", document_type="xlsx", size_bytes=100,
                                     storage_path="controlled", status="ready", security_status="clean", content_hash="b"*64, is_latest=True))
                await seed.flush()
                seed.add(DealDocumentRow(id=f"dd-{tenant}", tenant_id=tenant, workspace_id=wid, deal_id=deal_id, vault_file_id=f"vf-{tenant}",
                                         document_kind="operating_statement", extraction_status="completed", review_status="approved", is_primary=True))
                seed.add(ExtractedFieldRow(id=f"noi-{tenant}", tenant_id=tenant, deal_id=deal_id, canonical_key="operating_statement.normalized_noi", scope_type="deal",
                                          value="7500000", data_type="currency", currency="USD", review_status="approved", is_current=True, reviewed_by_user_id=uid))
                await seed.flush()
                seed.add(ExtractedFieldSourceRow(id=f"ns-{tenant}", tenant_id=tenant, deal_id=deal_id, extracted_field_id=f"noi-{tenant}",
                                                deal_document_id=f"dd-{tenant}", sheet_name="NOI", cell_range="B42", source_hash="b"*64))
            seed.add(ConversationRow(id=cid, tenant_id=tenant, workspace_id=wid, user_id=uid, deal_id=deal_id,
                collection_id=collection_id, title="Controlled", message_count=0 if child_required else 1))
            await seed.flush()
            request = ChatRequest(workspace_id=wid, conversation_id=cid, collection_id=collection_id, message="Explain a cap rate.")
            seed.add(MessageRow(id=f"instruction-{tenant}", tenant_id=tenant, conversation_id=cid, role="user", sequence=1, content=request.message,
                                metadata_={"stream_id":sid, "restart_has_public_output":condition == "output-delivered", "restart_slot_reserved":True, "restart_role":"admin" if condition == "role-changed" else "user", "restart_request":request.model_dump(mode="json"), "restart_attempts":2 if condition == "retry-limit" else 0}))
            if condition == "newer-instruction":
                seed.add(MessageRow(id=f"newer-{tenant}", tenant_id=tenant, conversation_id=cid, role="user", sequence=2, content="Do something else"))
            seed.add(StreamingMessageSnapshotRow(stream_id=sid, tenant_id=tenant, conversation_id=cid, message_id=f"answer-{tenant}", user_id=uid, status="interrupted" if condition == "stopped" else "streaming",
                                                content="Partial answer" if condition == "partial-output" else "",
                                                tool_calls=[{"id":"pending", "name":"professional_production"}] if condition == "tool-intended" else None,
                                                updated_at=datetime.now(UTC)-timedelta(minutes=10),
                                                started_at=datetime.now(UTC)-timedelta(days=1) if condition == "deadline-expired" else datetime.now(UTC)))
            await seed.commit()
            if child_required:
                # The child must create the actual accepted instruction and
                # snapshot through the production loop, not a hand-seeded
                # approximation of its restart contract.
                await seed.execute(text("DELETE FROM messages WHERE tenant_id=:tenant"), {"tenant":tenant})
                await seed.execute(text("DELETE FROM streaming_message_snapshots WHERE tenant_id=:tenant"), {"tenant":tenant})
                await seed.commit()
        mock_redis.incr.return_value = 1
        mock_redis.get.return_value = "1"
        mock_redis.ttl.return_value = 1800
        mock_redis.xadd.side_effect = [f"{index}-0" for index in range(100)]
        monkeypatch.setattr(database, "get_redis", lambda: mock_redis)
        monkeypatch.setattr(database, "get_worker_session_factory", lambda: factory)
        monkeypatch.setattr("cyrenza.agents.registry.get_registry", lambda: agent_registry)
        provider = _stream([
            ("", [{"id":"repeat-create", "name":"tabular", "input":table_instruction}])
            if condition == "table-repeat" else
            ("", [{"id":"repeat-draft", "name":"professional_production", "input":document_instruction}])
            if condition == "document-repeat" else
            ("", [{"id":"repeat-valuation", "name":"transaction_analysis", "input":valuation_instruction}])
            if condition == "valuation-repeat" else ("A cap rate compares annual NOI with value.", None)
        ])
        async def checked_provider(**kwargs):
            if condition in {"completed-tool", "completed-tool-text"}:
                assert any(block.get("type") == "tool_result" and block.get("tool_use_id") == "completed-read"
                           for message in kwargs["messages"] if isinstance(message.get("content"), list)
                           for block in message["content"])
            if collection_case and condition.startswith("document-"):
                result_ids = {block.get("tool_use_id") for message in kwargs["messages"]
                    if isinstance(message.get("content"), list) for block in message["content"]
                    if block.get("type") == "tool_result"}
                assert {"completed-evidence", "completed-read"} <= result_ids
            return await provider(**kwargs)

        monkeypatch.setattr("cyrenza.pipeline.stream.stream_with_fallback", checked_provider)
        monkeypatch.setattr("cyrenza.pipeline.stream.record_usage", AsyncMock())
        monkeypatch.setattr("cyrenza.pipeline.stream._generate_title_inline", AsyncMock(return_value=None))
        monkeypatch.setattr("cyrenza.pipeline._chat_reviewer._judge_stream",
            AsyncMock(return_value='{"passed":true,"issues":[]}'))
        if child_required:
            # A separate process owns the persisted accepted turn, then dies.
            # The parent recovery pass must not resume it while it is alive.
            child_code = """
import asyncio, os, json
from unittest.mock import AsyncMock
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from cyrenza.agents.registry import AgentRegistry
from cyrenza.auth.middleware import AuthContext
from cyrenza import db as database
from cyrenza.db import TenantWorkerSession
from cyrenza.models import ChatRequest
from cyrenza.pipeline import stream
from cyrenza.pipeline import _chat_reviewer
from cyrenza.pipeline.stream_execution import produce_stream
from cyrenza.llm.providers import BlockStart, BlockDelta, BlockStop, MessageEnd
from cyrenza.llm.registry import get_model
import cyrenza.cre.tabular as tabular
import cyrenza.tools.create_artifact as artifact_tool
import cyrenza.tools.artifact_preview as preview
import cyrenza.tools.professional_production as production
from cyrenza.config import get_settings
async def main():
    engine = create_async_engine(os.environ['STREAM_TEST_WORKER_URL'])
    factory = async_sessionmaker(engine, class_=TenantWorkerSession, expire_on_commit=False)
    # Match application startup: incremental snapshots use a short, separate
    # worker transaction, not the uninitialized-factory test fallback.
    database.get_worker_session_factory = lambda: factory
    registry = AgentRegistry('cyrenza/agents/definitions')
    registry.load()
    redis = AsyncMock()
    redis.get.return_value = None
    redis.xadd.side_effect = [f'{index}-0' for index in range(100)]
    # Exercise actual table/run creation, source reads, admission and worker
    # completion. Only the extraction candidate is controlled, as is the
    # Assistant provider. Never pretend a queued run completed.
    async def scenario_candidate(column, row, sources, dependencies, **kwargs):
        source = sources[0]
        return {'value': row.label, 'sources': [{'source_key': source['source_key'],
                'quoted_text': source['content'].strip()}]}
    tabular._execute_default_cell_batch = scenario_candidate
    get_settings().storage_backend = 'local'
    get_settings().local_storage_path = os.environ['STREAM_STORAGE_PATH']
    # The controlled provider supplies the text; this test exercises actual
    # DOCX rendering, storage and persistence, not a second live synthesis LLM.
    artifact_tool._should_run_synthesis = lambda _args: False
    preview.generate_preview = AsyncMock(return_value=None)
    if os.environ['STREAM_TEST_MODE'] == 'document-committed' or os.environ['STREAM_TEST_MODE'].startswith('document-receipt-'):
        original_production = production._produce_working_material
        async def committed_draft(*args, **kwargs):
            result = await original_production(*args, **kwargs)
            if result.is_error:
                raise RuntimeError('Controlled draft did not complete')
            print('OWNED', flush=True)
            await asyncio.Event().wait()
        production._produce_working_material = committed_draft
    if os.environ['STREAM_TEST_MODE'].startswith('document-returned'):
        from cyrenza.pipeline import stream_persistence
        original_snapshot = stream_persistence.update_snapshot
        async def returned_draft(**kwargs):
            saved = await original_snapshot(**kwargs)
            calls = kwargs.get('tool_calls') or []
            if calls and calls[-1].get('name') == 'professional_production' and 'result_content' in calls[-1]:
                if not saved:
                    raise RuntimeError('Controlled result snapshot did not commit')
                print('OWNED', flush=True)
                await asyncio.Event().wait()
            return saved
        stream_persistence.update_snapshot = returned_draft
    async def read_deals():
        if os.environ['STREAM_TEST_MODE'] == 'completed-tool-text':
            yield BlockStart(block_type='text', block_id='introduction')
            yield BlockDelta(delta_type='text_delta', text='Saved introduction. ')
            yield BlockStop()
        is_table = os.environ['STREAM_TEST_MODE'].startswith('table-')
        is_document = os.environ['STREAM_TEST_MODE'].startswith('document-')
        is_valuation = os.environ['STREAM_TEST_MODE'].startswith('valuation-')
        collection_lookup = bool(os.environ.get('STREAM_COLLECTION_ID')) and is_document and calls == 1
        if is_document and not collection_lookup:
            yield BlockStart(block_type='text', block_id='draft-content')
            yield BlockDelta(delta_type='text_delta', text='Draft financing note. This controlled note records the financing question and the available evidence. The lender proposals must be compared on a consistent basis, including rates, fees, maturity and covenants. Missing information remains unresolved and this draft does not exercise investment authority. The professional retains judgment and must examine the source basis before making a financing decision. This is controlled test material, not a real client recommendation. ')
            yield BlockStop()
        yield BlockStart(block_type='tool_use', block_id='completed-evidence' if collection_lookup else 'completed-read', tool_name='vault_evidence' if collection_lookup else 'transaction_analysis' if is_valuation else 'professional_production' if is_document else 'tabular' if is_table else 'deal_context')
        arguments = {'instruction':'Find the material already supplied in this Collection.'} if collection_lookup else json.loads(os.environ['STREAM_VALUATION_INSTRUCTION']) if is_valuation else json.loads(os.environ['STREAM_DOCUMENT_INSTRUCTION']) if is_document else json.loads(os.environ['STREAM_TABLE_INSTRUCTION']) if is_table else {'instruction':'List Deals.'}
        yield BlockDelta(delta_type='input_json_delta', partial_json=json.dumps(arguments))
        yield BlockStop()
        yield MessageEnd(stop_reason='tool_use', input_tokens=20, output_tokens=10)
    calls = 0
    async def provider(**kwargs):
        nonlocal calls
        calls += 1
        rounds = 2 if os.environ.get('STREAM_COLLECTION_ID') and os.environ['STREAM_TEST_MODE'].startswith('document-') else 1
        if os.environ['STREAM_TEST_MODE'] != 'safe' and calls <= rounds:
            return read_deals(), get_model('claude-sonnet-4-6'), 'anthropic'
        print('OWNED', flush=True)
        await asyncio.Event().wait()
    stream.stream_with_fallback = provider
    _chat_reviewer._judge_stream = AsyncMock(return_value='{"passed":true,"issues":[]}')
    stream._generate_title_inline = AsyncMock(return_value=None)
    tenant = os.environ['STREAM_TEST_TENANT']
    body = ChatRequest(workspace_id='w-'+tenant, conversation_id='c-'+tenant, message='Explain a cap rate.',
                       collection_id=os.environ.get('STREAM_COLLECTION_ID') or None,
                       deal_id='deal-'+tenant if os.environ['STREAM_TEST_MODE'].startswith('valuation-') else None)
    auth = AuthContext(user_id='u-'+tenant, tenant_id=tenant, role='user')
    async for frame in produce_stream(body=body, auth=auth, registry=registry, worker_factory=factory, reader_factory=factory,
                                     redis=redis, stream_id=os.environ['STREAM_TEST_ID'], pipeline=stream.run_pipeline, slot_reserved=True):
        pass
asyncio.run(main())
"""
            process = await asyncio.create_subprocess_exec(
                sys.executable, "-c", child_code,
                env={**os.environ, "STREAM_TEST_WORKER_URL": worker_url, "STREAM_TEST_TENANT": tenant, "STREAM_TEST_ID": sid, "STREAM_TEST_MODE": condition,
                     "STREAM_TABLE_INSTRUCTION":json.dumps(table_instruction),
                     "STREAM_COLLECTION_ID":collection_id or "",
                     "STREAM_DOCUMENT_INSTRUCTION":json.dumps(document_instruction), "STREAM_STORAGE_PATH":str(tmp_path),
                     "STREAM_VALUATION_INSTRUCTION":json.dumps(valuation_instruction)},
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
            try:
                assert process.stdout is not None
                while True:
                    line = await asyncio.wait_for(process.stdout.readline(), 10)
                    assert line, "Child exited without owning the accepted turn"
                    if line.strip() == b"OWNED":
                        break
                async with administrator() as inspect:
                    recorded = await inspect.get(StreamingMessageSnapshotRow, sid)
                    assert recorded is not None
                    expected_message_id = recorded.message_id
                    if condition != "safe":
                        original_instruction = await inspect.scalar(select(MessageRow).where(MessageRow.conversation_id == cid, MessageRow.role == "user"))
                        assert original_instruction.metadata_["restart_checkpoint"]["next_round"] == (
                            2 if collection_case and condition.startswith("document-") else 1)
                        if condition == "document-committed" or condition.startswith("document-receipt-"):
                            assert original_instruction.metadata_["restart_checkpoint"]["phase"] == "awaiting_draft_receipt"
                            assert "result_content" not in recorded.tool_calls[-1]
                        if condition.startswith("document-returned"):
                            assert original_instruction.metadata_["restart_checkpoint"]["phase"] == "awaiting_draft_receipt"
                            assert "result_content" in recorded.tool_calls[-1]
                    if condition.startswith("table-"):
                        tables = (await inspect.scalars(select(TabularTableRow).where(TabularTableRow.tenant_id == tenant))).all()
                        assert len(tables) == 1
                        created_table_id = tables[0].id
                        runs = (await inspect.scalars(select(TabularRunRow).where(TabularRunRow.tabular_id == created_table_id))).all()
                        assert len(runs) == 1
                        assert runs[0].status == "completed"
                    if condition.startswith("document-"):
                        artifacts = (await inspect.scalars(select(ArtifactRow).where(ArtifactRow.tenant_id == tenant))).all()
                        assert len(artifacts) == 1
                        artifact = artifacts[0]
                        created_document_id = artifact.id
                        document_path = tmp_path / artifact.storage_path
                        document_hash = hashlib.sha256(document_path.read_bytes()).hexdigest()
                        assert artifact.metadata_["content_sha256"] == document_hash
                        assert artifact.review_status == "not_reviewed"
                        assert artifact.metadata_["material_state"] == "conversation_working_material"
                    if condition.startswith("valuation-"):
                        runs = (await inspect.scalars(select(DealValuationRunRow).where(DealValuationRunRow.tenant_id == tenant))).all()
                        assert len(runs) == 1
                        created_valuation_id = runs[0].id
                        assert runs[0].conclusion["reconciled_value"] == "100000000.00"
                        assert runs[0].review_status == "pending"
                    recorded.updated_at = datetime.now(UTC)-timedelta(minutes=10)
                    await inspect.commit()
                async with factory() as scanner:
                    assert await recover_stale_stream_snapshots(session=scanner) == 0
                assert provider.count() == 0
            finally:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
        async with administrator() as change:
            if collection_case:
                # Title generation and this turn's own saved file are finding
                # aids, not newly supplied professional input. Both must survive
                # the actual process-loss path without redoing the saved effect.
                (await change.get(ConversationRow, cid)).title = "Named after acceptance"
            if condition == "checkpoint-context-changed":
                workspace = await change.get(WorkspaceRow, wid)
                workspace.name = "Material workspace context changed"
            elif condition == "source-changed":
                (await change.get(VaultFileRow, f"cs-{tenant}")).content_hash = "b" * 64
            elif condition == "source-revoked":
                (await change.get(VaultFileRow, f"cs-{tenant}")).deleted_at = datetime.now(UTC)
            elif condition == "table-changed":
                table = await change.get(TabularTableRow, created_table_id)
                table.version += 1
            elif condition == "table-cell-changed":
                cell = await change.scalar(select(TabularCellRow).where(TabularCellRow.tabular_id == created_table_id).limit(1))
                assert cell is not None
                cell.value = "A newly established value"
            elif condition == "document-missing":
                document_path.unlink()
            elif condition == "document-tampered":
                original = document_path.read_bytes()
                document_path.write_bytes(b"X" + original[1:])
            elif condition == "document-location-changed":
                monkeypatch.setattr(get_settings(), "local_storage_path", str(tmp_path / "different-root"))
            elif condition == "document-reviewed":
                artifact = await change.get(ArtifactRow, created_document_id)
                artifact.review_status = "passed"
            elif condition == "document-returned-mismatch":
                import copy

                snapshot = await change.get(StreamingMessageSnapshotRow, sid)
                calls = copy.deepcopy(snapshot.tool_calls)
                calls[-1]["result_content"] = '{"artifact_id":"different-document"}'
                snapshot.tool_calls = calls
                snapshot.updated_at = datetime.now(UTC)-timedelta(minutes=10)
            elif condition.startswith("document-receipt-"):
                import copy

                artifact = await change.get(ArtifactRow, created_document_id)
                metadata = copy.deepcopy(artifact.metadata_)
                if condition == "document-receipt-missing":
                    metadata.pop("assistant_effect_receipt")
                elif condition == "document-receipt-ambiguous":
                    # A corrupted/duplicated completion receipt must never
                    # pick whichever matching file happens to be returned first.
                    change.add(ArtifactRow(
                        id=f"ambiguous-{tenant}", tenant_id=tenant, workspace_id=wid,
                        conversation_id=cid, message_id=expected_message_id,
                        title=artifact.title, format=artifact.format,
                        storage_path=artifact.storage_path, metadata_=metadata,
                    ))
                else:
                    metadata["assistant_effect_receipt"]["request_hash"] = "mismatched-instruction"
                artifact.metadata_ = metadata
            elif condition == "valuation-source-changed":
                field = await change.get(ExtractedFieldRow, f"noi-{tenant}")
                field.value = "9000000"
            elif condition == "valuation-assumption-changed":
                valuation = await change.get(DealValuationRunRow, created_valuation_id)
                valuation.assumptions = {"direct_capitalization":{"cap_rate":"0.08"}}
            elif condition == "valuation-reviewed":
                valuation = await change.get(DealValuationRunRow, created_valuation_id)
                valuation.review_status = "approved"
            elif condition == "checkpoint-call-unresolved":
                snapshot = await change.get(StreamingMessageSnapshotRow, sid)
                snapshot.tool_calls = [*snapshot.tool_calls, {"id":"unresolved", "name":"professional_production", "input":{}}]
                snapshot.updated_at = datetime.now(UTC)-timedelta(minutes=10)
            elif condition == "checkpoint-newer-text":
                snapshot = await change.get(StreamingMessageSnapshotRow, sid)
                snapshot.content = "Newer uncheckpointed partial text"
                snapshot.updated_at = datetime.now(UTC)-timedelta(minutes=10)
            elif condition == "checkpoint-contract-changed":
                import copy

                instruction = await change.scalar(select(MessageRow).where(MessageRow.conversation_id == cid, MessageRow.role == "user"))
                metadata = copy.deepcopy(instruction.metadata_)
                metadata["restart_checkpoint"]["contract_hash"] = "different-execution-contract"
                instruction.metadata_ = metadata
            await change.commit()
        async with factory() as scanner:
            assert await recover_stale_stream_snapshots(session=scanner) == (0 if condition == "stopped" else 1)
        if sid in _active:
            await asyncio.wait_for(_active[sid].task, 10)
        async with factory() as reader:
            snapshot = await reader.get(StreamingMessageSnapshotRow, sid)
            messages = (await reader.scalars(select(MessageRow).where(MessageRow.conversation_id == cid))).all()
            assert snapshot.status == ("completed" if should_complete else "interrupted")
            assert len([row for row in messages if row.role == "user"]) == (2 if condition == "newer-instruction" else 1)
            answers = [row for row in messages if row.role == "assistant"]
            assert len(answers) == (1 if should_complete else 0)
            if answers:
                assert answers[0].id == expected_message_id
                assert answers[0].content == snapshot.content
                assert "restart_checkpoint" not in next(row for row in messages if row.role == "user").metadata_
            assert provider.count() == (1 if should_complete or condition in {"table-repeat", "document-repeat", "valuation-repeat"} else 0)
            if condition.startswith("valuation-"):
                runs = (await reader.scalars(select(DealValuationRunRow).where(DealValuationRunRow.tenant_id == tenant))).all()
                assert [run.id for run in runs] == [created_valuation_id]
                assert runs[0].conclusion["reconciled_value"] == "100000000.00"
                assert runs[0].review_status == ("approved" if condition == "valuation-reviewed" else "pending")
            if condition.startswith("document-"):
                artifacts = (await reader.scalars(select(ArtifactRow).where(ArtifactRow.tenant_id == tenant))).all()
                expected_artifacts = {created_document_id}
                if condition == "document-receipt-ambiguous":
                    expected_artifacts.add(f"ambiguous-{tenant}")
                assert {artifact.id for artifact in artifacts} == expected_artifacts
                original = next(artifact for artifact in artifacts if artifact.id == created_document_id)
                assert original.review_status == ("passed" if condition == "document-reviewed" else "not_reviewed")
                assert original.deal_id is None
                if condition not in {"document-missing", "document-tampered"}:
                    assert hashlib.sha256(document_path.read_bytes()).hexdigest() == document_hash
                if condition in {"document-created", "document-committed", "document-returned"}:
                    import zipfile

                    with zipfile.ZipFile(document_path) as archive:
                        assert b"Draft financing note" in archive.read("word/document.xml")
                    assert snapshot.tool_calls[-1]["artifact"]["artifact_id"] == created_document_id
                if condition in {"document-committed", "document-returned"}:
                    streamed_results = [json.loads(call.args[1]["data"]) for call in mock_redis.xadd.await_args_list
                                        if call.args[1]["event_type"] == "result"]
                    assert any(result.get("document", {}).get("artifact_id") == created_document_id for result in streamed_results)
            if condition.startswith("table-"):
                tables = (await reader.scalars(select(TabularTableRow).where(TabularTableRow.tenant_id == tenant))).all()
                runs = (await reader.scalars(select(TabularRunRow).where(TabularRunRow.tenant_id == tenant))).all()
                assert [table.id for table in tables] == [created_table_id]
                assert len(runs) == 1
            if condition in {"completed-tool", "completed-tool-text"}:
                assert len(snapshot.tool_calls) == 1
                assert snapshot.tool_calls[0]["id"] == "completed-read"
            if condition == "completed-tool-text":
                assert snapshot.content.count("Saved introduction.") == 1
            mock_redis.incr.assert_not_awaited()
    finally:
        async with admin_engine.begin() as clean:
            from cyrenza.db import Base

            # Test-only cleanup in the explicitly isolated database. Production
            # immutable-history triggers are exercised elsewhere, not bypassed
            # by application code. This connection setting is transaction-local.
            await clean.execute(text("SET LOCAL session_replication_role = replica"))
            for table in reversed(Base.metadata.sorted_tables):
                if "tenant_id" in table.c:
                    await clean.execute(table.delete().where(table.c.tenant_id == tenant))


@pytest.fixture
async def isolated_stream_database():
    worker_url = os.environ.get("CYRENZA_WORKER_TEST_DB_URL", "")
    admin_url = os.environ.get("CYRENZA_TEST_DB_URL", "")
    if not worker_url or not admin_url:
        pytest.skip("Explicit isolated worker and administrator test URLs are required")
    worker_target, admin_target = make_url(worker_url), make_url(admin_url)
    if "test" not in (worker_target.database or "") or worker_target.database != admin_target.database:
        pytest.fail("Stream process-loss tests require the same explicitly named test database")
    worker_engine = create_async_engine(worker_url, pool_pre_ping=True)
    admin_engine = create_async_engine(admin_url)
    tenant_id = f"stream-{uuid.uuid4().hex[:16]}"
    factory = async_sessionmaker(worker_engine, class_=TenantWorkerSession, expire_on_commit=False)
    async with admin_engine.begin() as db:
        await db.execute(text("INSERT INTO tenants (id,name,slug,plan,is_active,settings) VALUES (:id,:id,:id,'enterprise',true,'{}')"), {"id": tenant_id})
    set_current_tenant(tenant_id)
    try:
        yield factory, admin_engine, tenant_id, worker_url
    finally:
        await worker_engine.dispose()
        async with admin_engine.begin() as db:
            await db.execute(text("DELETE FROM streaming_message_snapshots WHERE tenant_id=:id"), {"id": tenant_id})
            await db.execute(text("DELETE FROM tenants WHERE id=:id"), {"id": tenant_id})
        await admin_engine.dispose()
        clear_current_tenant()


@pytest.mark.asyncio
async def test_turn_owner_survives_commits_and_fences_reconnected_writer(isolated_stream_database):
    factory, admin_engine, tenant, _ = isolated_stream_database
    async with owned_stream_session(factory=factory, tenant_id=tenant, stream_id="same-turn") as old:
        pid = await old.scalar(text("SELECT pg_backend_pid()"))
        assert await old.scalar(text("SELECT current_setting('app.current_tenant_id')")) == tenant
        await old.commit()
        assert await old.scalar(text("SELECT current_setting('app.current_tenant_id')")) == tenant
        await old.commit()
        with pytest.raises(StreamOwnershipLostError, match="already"):
            async with owned_stream_session(factory=factory, tenant_id=tenant, stream_id="same-turn"):
                pytest.fail("A concurrent owner was allowed")
        async with admin_engine.begin() as admin:
            await admin.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": pid})
        with pytest.raises(DBAPIError):
            await old.execute(text("SELECT 1"))
        await old.rollback()
        async with owned_stream_session(factory=factory, tenant_id=tenant, stream_id="same-turn") as replacement:
            assert await replacement.scalar(text("SELECT pg_backend_pid()")) != pid
            with pytest.raises(StreamOwnershipLostError, match="lost"):
                await old.execute(text("SELECT 1"))
            from cyrenza.pipeline.stream_persistence import _checkpoint_session

            with pytest.raises(StreamOwnershipLostError, match="lost"):
                async with _checkpoint_session(old):
                    pytest.fail("An old worker opened an independent checkpoint writer")


@pytest.mark.asyncio
async def test_killed_process_releases_turn_without_losing_committed_checkpoint(isolated_stream_database):
    factory, _, tenant, worker_url = isolated_stream_database
    child = """
import asyncio, os
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from cyrenza.db import TenantWorkerSession
from cyrenza.pipeline.stream_execution import owned_stream_session
async def main():
    engine = create_async_engine(os.environ['STREAM_TEST_WORKER_URL'])
    factory = async_sessionmaker(engine, class_=TenantWorkerSession, expire_on_commit=False)
    async with owned_stream_session(factory=factory, tenant_id=os.environ['STREAM_TEST_TENANT'], stream_id=os.environ['STREAM_TEST_TENANT']) as session:
        await session.execute(text("INSERT INTO streaming_message_snapshots (stream_id,tenant_id,conversation_id,message_id,user_id,content,status,updated_at) VALUES (:sid,:tid,'controlled-conversation','controlled-message','controlled-user','Committed checkpoint','streaming',CURRENT_TIMESTAMP - INTERVAL '10 minutes')"), {'sid':os.environ['STREAM_TEST_TENANT'], 'tid':os.environ['STREAM_TEST_TENANT']})
        await session.commit()
        print('CHECKPOINT_COMMITTED', flush=True)
        await asyncio.Event().wait()
asyncio.run(main())
"""
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-c", child,
        env={**os.environ, "STREAM_TEST_WORKER_URL": worker_url, "STREAM_TEST_TENANT": tenant},
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    try:
        assert process.stdout is not None
        while True:
            line = await asyncio.wait_for(process.stdout.readline(), 10)
            assert line, "Child exited before committing the checkpoint"
            if line.strip() == b"CHECKPOINT_COMMITTED":
                break
        with pytest.raises(StreamOwnershipLostError):
            async with owned_stream_session(factory=factory, tenant_id=tenant, stream_id=tenant):
                pytest.fail("The child still owns this turn")
        # Silence is not death: no in-memory registry is shared with the child.
        # The actual execution lock, not a timer, protects its active snapshot.
        async with factory() as recovery:
            assert await recover_stale_stream_snapshots(session=recovery) == 0
        process.kill()
        await asyncio.wait_for(process.wait(), 5)
        async with factory() as recovery:
            assert await recover_stale_stream_snapshots(session=recovery) == 1
        async with owned_stream_session(factory=factory, tenant_id=tenant, stream_id=tenant) as replacement:
            saved = await replacement.scalar(text("SELECT content FROM streaming_message_snapshots WHERE stream_id=:sid"), {"sid": tenant})
            assert saved == "Committed checkpoint"
            assert await replacement.scalar(text("SELECT status FROM streaming_message_snapshots WHERE stream_id=:sid"), {"sid": tenant}) == "interrupted"
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
