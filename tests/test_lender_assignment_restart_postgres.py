"""A source-to-recommendation assignment survives actual process death.

Assistant planning, extraction candidates and the prose judge are controlled.
Source reads, cell admission, deterministic arithmetic, durable workers, output
rendering, receipts, RLS and process-loss recovery use their real implementations.
This is not actual-model or independent professional acceptance.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import os
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from docx import Document
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.auth.middleware import AuthContext
from cyrenza.db import TenantWorkerSession
from cyrenza.models import (
    ArtifactRow,
    ChatRequest,
    CollectionFileRow,
    CollectionRow,
    ConversationRow,
    MessageRow,
    TabularCellRow,
    TabularColumnRow,
    TabularRunRow,
    TabularSubjectRow,
    TabularTableRow,
    UserRow,
    VaultFileRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)
from tests.test_stream_execution_postgres import isolated_stream_database  # noqa: F401

pytestmark = pytest.mark.real_db

INSTRUCTION = (
    "Compare the two Northbank lender proposals in this Collection. We need USD 1 million "
    "and will hold the financing for its full 24-month term. Establish nominal borrowing "
    "cost including stated interest and fees, excluding principal repayment. Produce a "
    "sourced comparison table and a short recommendation document. Recommend the "
    "lower-cost proposal if the other stated terms are comparable. Do not approve financing."
)


def _comparison(source_ids):
    questions = [{"label": label, "instruction": instruction, "answer_type": kind,
        **({"currency": "USD"} if kind == "money" else {})}
        for label, instruction, kind in (
            ("Principal", "Establish the stated loan principal.", "money"),
            ("Annual rate", "Establish the fixed annual interest rate.", "percent"),
            ("Term months", "Establish the full term in months.", "integer"),
            ("Origination fee", "Establish the origination fee paid separately.", "money"),
        )]
    questions += [
        {"label": "Total interest", "instruction": "Calculate full-term interest on the stated interest-only basis.",
         "method": "calculation", "answer_type": "money", "currency": "USD",
         "calculation": "interest_only_total_interest", "uses": ["Principal", "Annual rate", "Term months"]},
        {"label": "Total borrowing cost", "instruction": "Add full-term interest and the stated fee; exclude principal repayment.",
         "method": "calculation", "answer_type": "money", "currency": "USD", "preference": "lower",
         "calculation": "sum", "uses": ["Total interest", "Origination fee"]},
    ]
    return {"instruction": INSTRUCTION, "subjects": [
        {"label": name, "source_file_ids": [identifier]}
        for name, identifier in zip(("Alpha Bank", "Beta Bank"), source_ids, strict=True)],
        "questions": questions}


def _recommendation(table_id):
    return {"instruction": "Produce the supported full-term lower-cost recommendation from the completed comparison.",
        "title": "Northbank lender recommendation", "format": "docx", "tabular_ids": [table_id],
        "ranking": {"tabular_id": table_id, "column_key": "total_borrowing_cost"}}


async def _controlled_cell(column, row, sources, dependencies, **kwargs):
    patterns = {
        "principal": r"Principal advanced at closing: USD ([\d,]+)\.",
        "annual_rate": r"Fixed annual interest rate: ([\d.]+)%\.",
        "term_months": r"Term: (\d+) months\.",
        "origination_fee": r"Origination fee: USD ([\d,]+),",
    }
    for source in sources:
        match = re.search(patterns[column.key], source["content"])
        if match:
            value = float(match.group(1).replace(",", ""))
            if column.key == "annual_rate":
                value /= 100
            return {"value": value, "sources": [{"source_key": source["source_key"], "quoted_text": match.group(0)}]}
    return {"value": None, "sources": []}


async def _await_dead_turn_release(factory, tenant, stream_id):
    """OS process exit is not the database's lock-release acknowledgement."""
    from cyrenza.pipeline.stream_execution import StreamOwnershipLostError, owned_stream_session

    async with asyncio.timeout(5):
        while True:
            try:
                async with owned_stream_session(factory=factory, tenant_id=tenant, stream_id=stream_id):
                    return
            except StreamOwnershipLostError:
                await asyncio.sleep(0.01)


async def _run_child():
    """One production turn in the process the test will actually terminate."""
    from cyrenza import db as database
    from cyrenza.agents.registry import AgentRegistry
    from cyrenza.config import get_settings
    from cyrenza.llm.registry import get_model
    from cyrenza.pipeline import _chat_reviewer, _tool_execution, stream
    from cyrenza.pipeline.stream_execution import produce_stream
    from tests.test_pipeline import _provider

    engine = create_async_engine(os.environ["LENDER_TEST_WORKER_URL"])
    factory = async_sessionmaker(engine, class_=TenantWorkerSession, expire_on_commit=False)
    database.get_worker_session_factory = lambda: factory
    settings = get_settings()
    settings.storage_backend, settings.local_storage_path = "local", os.environ["LENDER_TEST_STORAGE"]
    registry = AgentRegistry("cyrenza/agents/definitions")
    registry.load()
    redis = AsyncMock()
    redis.get.return_value = None
    redis.xadd.side_effect = [f"{index}-0" for index in range(1000)]
    _chat_reviewer._judge_stream = AsyncMock(return_value='{"passed":true,"issues":[]}')
    stream._generate_title_inline = AsyncMock(return_value=None)
    stream.record_usage = AsyncMock()
    import cyrenza.cre.tabular as tabular
    import cyrenza.tools.professional_production as production

    tabular._execute_default_cell_batch = _controlled_cell
    mode = os.environ["LENDER_TEST_MODE"]
    if mode.startswith('pending_worker'):
        if mode == 'pending_worker_queued':
            tabular.schedule_tabular_run = lambda *args, **kwargs: None

            async def hold_queued_handoff(result, ctx):
                print('BOUNDARY', flush=True)
                await asyncio.Event().wait()
            _tool_execution._settle_tabular_result = hold_queued_handoff
        else:
            original_notify = tabular._notify_run_event
            original_settle = _tool_execution._settle_tabular_result
            dispatch_preserved = asyncio.Event()

            async def record_partial_handoff(result, ctx):
                dispatch_preserved.set()
                return await original_settle(result, ctx)
            _tool_execution._settle_tabular_result = record_partial_handoff

            async def hold_partial_worker(callback, event, payload):
                await original_notify(callback, event, payload)
                if event == 'cell_completed':
                    await dispatch_preserved.wait()
                    print('BOUNDARY', flush=True)
                    await asyncio.Event().wait()
            tabular._notify_run_event = hold_partial_worker
    if mode in {'completed_worker_before_model_handoff', 'handoff_wrong_run', 'handoff_source_revoked', 'handoff_plan_changed'}:
        async def hold_completed_handoff(result, ctx):
            await tabular.wait_for_tabular_completion(session=ctx.db, tabular_id=result.data['tabular_id'],
                auth=AuthContext(tenant_id=ctx.tenant_id, user_id=ctx.user_id, role=ctx.tenant_role))
            print('BOUNDARY', flush=True)
            await asyncio.Event().wait()
        _tool_execution._settle_tabular_result = hold_completed_handoff
    if mode == "document_committed":
        original = production._produce_working_material
        async def hold_after_save(*args, **kwargs):
            result = await original(*args, **kwargs)
            if result.is_error:
                raise RuntimeError(result.error_message)
            print("BOUNDARY", flush=True)
            await asyncio.Event().wait()
        production._produce_working_material = hold_after_save
    source_ids = json.loads(os.environ["LENDER_TEST_SOURCES"])
    tenant = os.environ["LENDER_TEST_TENANT"]
    count = 0
    revising = False

    async def provider(**kwargs):
        nonlocal count
        count += 1
        if count == 1:
            call = {"id": "read-proposals", "name": "vault_evidence", "input": {
                "instruction": "Read both supplied proposals.", "file_ids": source_ids}}
        elif count == 2:
            args = _comparison(source_ids)
            if revising:
                async with factory() as db:
                    await database.bind_tenant_to_session(db, tenant)
                    existing = await db.scalar(select(TabularTableRow.id).where(TabularTableRow.tenant_id == tenant))
                args = {"instruction": "Update the existing comparison from the revised Alpha fee; preserve the earlier output.",
                    "tabular_id": existing, "vault_file_ids": source_ids}
            call = {"id": "compare-proposals", "name": "tabular", "input": args}
        else:
            async with factory() as db:
                await database.bind_tenant_to_session(db, tenant)
                table_id = await db.scalar(select(TabularTableRow.id).where(TabularTableRow.tenant_id == tenant))
            if count == 3:
                call = {"id": "read-comparison", "name": "tabular", "input": {
                    "instruction": "Read the completed current comparison.", "tabular_id": table_id}}
            elif count == 4 and (mode in {"document_committed", "document_input_repaired", "document_ranking_repaired"}
                                or mode.startswith("revised_") and not revising):
                call = {"id": "produce-recommendation", "name": "professional_production", "input": _recommendation(table_id)}
                if mode == "document_input_repaired":
                    call["id"] = "rejected-document-input"
                    call["input"].pop("format")
                if mode == "document_ranking_repaired":
                    call["id"] = "rejected-document-ranking"
                    # One already-established objective is now resolved by
                    # production, not rejected as an extra model chore. Keep
                    # this recovery case at a genuine no-effect schema error.
                    call["input"]["ranking"].pop("column_key")
            elif count == 5 and mode in {"document_input_repaired", "document_ranking_repaired"}:
                call = {"id": "produce-recommendation", "name": "professional_production", "input": _recommendation(table_id)}
            elif count == 5 and mode.startswith("revised_") and not revising:
                return _provider("The sourced comparison and recommendation are saved.", None), get_model("claude-sonnet-4-6"), "anthropic"
            else:
                print("BOUNDARY", flush=True)
                await asyncio.Event().wait()
        return _provider("", [call]), get_model("claude-sonnet-4-6"), "anthropic"

    stream.stream_with_fallback = provider
    body = ChatRequest(workspace_id=f"w-{tenant}", conversation_id=f"c-{tenant}",
        collection_id=f"col-{tenant}", message=INSTRUCTION)
    async for _ in produce_stream(body=body, auth=AuthContext(tenant_id=tenant, user_id=f"u-{tenant}"),
        registry=registry, worker_factory=factory, reader_factory=factory, redis=redis,
        stream_id=f"s-{tenant}", pipeline=stream.run_pipeline, slot_reserved=True):
        pass
    if mode.startswith("revised_"):
        from cyrenza.collections import carry_collection_replacement
        from cyrenza.cre.deal_documents import invalidate_replaced_vault_evidence
        from cyrenza.cre.document_structure import create_or_replace_structure
        from cyrenza.vault.storage import store_artifact

        database.set_current_tenant(tenant)
        async with factory() as db:
            await database.bind_tenant_to_session(db, tenant)
            original = await db.get(VaultFileRow, source_ids[0])
            data = Path("tests/fixtures/lender_assignment/alpha.txt").read_bytes().replace(b"USD 20,000,", b"USD 2,500,")
            replacement_id = f"av2-{tenant}"
            path, _ = await store_artifact(replacement_id, "alpha.txt", data, tenant)
            replacement = VaultFileRow(id=replacement_id, tenant_id=tenant, workspace_id=body.workspace_id,
                owner_id=f"u-{tenant}", filename="alpha.txt", document_type="txt",
                storage_path=path, size_bytes=len(data), content_hash=hashlib.sha256(data).hexdigest(),
                status="ready", security_status="clean", version=2, parent_file_id=original.id)
            original.is_latest = False
            db.add(replacement)
            await db.flush()
            await create_or_replace_structure(db, file_row=replacement,
                extraction={"text": data.decode(), "pages": [{"page": 1, "text": data.decode()}]})
            await carry_collection_replacement(session=db, previous_file_id=original.id, replacement_file_id=replacement.id)
            await invalidate_replaced_vault_evidence(db, previous_file_id=original.id,
                replacement_file_id=replacement.id, replacement_hash=replacement.content_hash)
            db.add(ConversationRow(id=f"r-{tenant}", tenant_id=tenant, workspace_id=body.workspace_id,
                user_id=f"u-{tenant}", collection_id=body.collection_id, title="Revised lender comparison"))
            await db.commit()
        revising, count, source_ids = True, 0, [replacement_id, source_ids[1]]
        body = body.model_copy(update={"conversation_id": f"r-{tenant}", "message":
            "Alpha's revised proposal now has a USD 2,500 origination fee. Update the existing full-term comparison and recommendation, retaining the earlier output."})
        async for _ in produce_stream(body=body, auth=AuthContext(tenant_id=tenant, user_id=f"u-{tenant}"),
            registry=registry, worker_factory=factory, reader_factory=factory, redis=redis,
            stream_id=f"sr-{tenant}", pipeline=stream.run_pipeline, slot_reserved=True):
            pass


@pytest.mark.asyncio
@pytest.mark.parametrize("boundary", ["pending_worker_queued", "pending_worker_partial", "pending_worker_source_revoked", "pending_worker_source_changed", "pending_worker_plan_changed", "pending_worker_lease_exhausted", "pending_worker_cancelled", "pending_worker_budget_expired", "pending_worker_revoked_after_wait", "completed_worker_before_model_handoff", "handoff_wrong_run", "handoff_source_revoked", "handoff_plan_changed", "after_calculations", "document_committed", "document_input_repaired", "document_ranking_repaired", "revised_calculations", "revised_result_changed", "source_changed", "source_revoked"])
async def test_complete_lender_assignment_restart(isolated_stream_database, mock_redis, monkeypatch, tmp_path, boundary):  # noqa: F811
    from cyrenza import db as database
    from cyrenza.agents.registry import AgentRegistry
    from cyrenza.config import get_settings
    from cyrenza.cre.document_structure import create_or_replace_structure
    from cyrenza.models import StreamingMessageSnapshotRow
    from cyrenza.pipeline.stream_execution import _active
    from cyrenza.pipeline.stream_persistence import recover_stale_stream_snapshots
    from cyrenza.vault.storage import store_artifact
    from tests.test_pipeline import _stream

    factory, admin_engine, tenant, worker_url = isolated_stream_database
    admin = async_sessionmaker(admin_engine, expire_on_commit=False)
    ids = [f"a-{tenant}", f"b-{tenant}"]
    uid, wid, cid, col, sid = (f"{prefix}-{tenant}" for prefix in ("u", "w", "c", "col", "s"))
    revising = boundary.startswith("revised_")
    pending_worker = boundary.startswith('pending_worker')
    pending_success = boundary in {'pending_worker_queued', 'pending_worker_partial'}
    inspected_cid = f"r-{tenant}" if revising else cid
    if revising:
        sid = f"sr-{tenant}"
    monkeypatch.setattr(get_settings(), "storage_backend", "local")
    monkeypatch.setattr(get_settings(), "local_storage_path", str(tmp_path))
    process = None
    try:
        async with admin() as seed:
            seed.add(UserRow(id=uid, tenant_id=tenant, email=f"{uid}@example.test", status="active", role="user"))
            await seed.flush()
            seed.add(WorkspaceRow(id=wid, tenant_id=tenant, owner_id=uid, name="Controlled", slug=wid, is_personal=True))
            await seed.flush()
            seed.add_all([WorkspaceMemberRow(tenant_id=tenant, workspace_id=wid, user_id=uid, role="owner"),
                CollectionRow(id=col, tenant_id=tenant, workspace_id=wid, owner_id=uid, name="Northbank lender comparison")])
            await seed.flush()
            seed.add(ConversationRow(id=cid, tenant_id=tenant, workspace_id=wid, user_id=uid, collection_id=col, title="Controlled"))
            for identifier, lender in zip(ids, ("alpha", "beta"), strict=True):
                data = (Path("tests/fixtures/lender_assignment") / f"{lender}.txt").read_bytes()
                path, _ = await store_artifact(identifier, f"{lender}.txt", data, tenant)
                source = VaultFileRow(id=identifier, tenant_id=tenant, workspace_id=wid, owner_id=uid,
                    filename=f"{lender}.txt", document_type="txt", storage_path=path, size_bytes=len(data),
                    content_hash=hashlib.sha256(data).hexdigest(), status="ready", security_status="clean")
                seed.add(source)
                await seed.flush()
                await create_or_replace_structure(seed, file_row=source,
                    extraction={"text": data.decode(), "pages": [{"page": 1, "text": data.decode()}]})
                seed.add(CollectionFileRow(tenant_id=tenant, workspace_id=wid, collection_id=col,
                    vault_file_id=identifier, added_by_user_id=uid))
            await seed.commit()
        process = await asyncio.create_subprocess_exec(sys.executable, "-c",
            "import asyncio; from tests.test_lender_assignment_restart_postgres import _run_child; asyncio.run(_run_child())",
            env={**os.environ, "LENDER_TEST_WORKER_URL": worker_url, "LENDER_TEST_TENANT": tenant,
                "LENDER_TEST_STORAGE": str(tmp_path), "LENDER_TEST_SOURCES": json.dumps(ids),
                "LENDER_TEST_MODE": boundary}, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        child_errors = []
        child_output = []
        async with asyncio.timeout(45):
            while True:
                line = await process.stdout.readline()
                assert line, {'stdout': child_output[-12:], 'stderr': (await process.stderr.read()).decode()[-6000:]}
                child_output.append(line.decode()[:1600])
                if any(name in line for name in (b'tool_error', b'tool_validation_failed', b'pipeline_error')):
                    child_errors.append(line.decode()[:1200])
                if line.strip() == b"BOUNDARY":
                    break
        async with admin() as observer:
            snapshot = await observer.get(StreamingMessageSnapshotRow, sid)
            assert snapshot is not None
            message_id = snapshot.message_id
            table = await observer.scalar(select(TabularTableRow).where(TabularTableRow.tenant_id == tenant))
            assert table is not None, child_errors[-4:]
            table_id = table.id
            rows = (await observer.scalars(select(TabularSubjectRow).where(TabularSubjectRow.tabular_id == table_id))).all()
            row_ids = {row.id for row in rows}
            column = await observer.scalar(select(TabularColumnRow).where(
                TabularColumnRow.tabular_id == table_id, TabularColumnRow.key == "total_borrowing_cost"))
            cells = (await observer.scalars(select(TabularCellRow).where(TabularCellRow.column_id == column.id))).all()
            if pending_worker:
                assert not cells or not all(cell.execution_status == 'completed' for cell in cells)
            else:
                assert {next(row.label for row in rows if row.id == cell.row_id): cell.value for cell in cells} == {
                    "Alpha Bank": 122500 if revising else 140000, "Beta Bank": 135000}
                assert all(cell.execution_status == "completed" for cell in cells)
            retained_revisions = {cell.id: cell.revision_number for cell in (
                await observer.scalars(select(TabularCellRow).where(TabularCellRow.tabular_id == table_id,
                    TabularCellRow.execution_status == 'completed'))).all()}
            if pending_worker and boundary != 'pending_worker_queued':
                assert retained_revisions  # the process dies after real durable cell progress
            if revising:
                from cyrenza.pipeline.stream_execution import continuation_basis
                from cyrenza.security.derived_access import evidence_references
                referenced = {call["id"]: sorted(set(evidence_references(call))) for call in snapshot.tool_calls}
                assert ("vault", ids[0]) not in set(evidence_references(snapshot.tool_calls)), referenced
                await continuation_basis(session=observer, auth=AuthContext(tenant_id=tenant, user_id=uid),
                    tool_calls=snapshot.tool_calls)
            artifacts = (await observer.scalars(select(ArtifactRow).where(ArtifactRow.tenant_id == tenant))).all()
            old_hashes = {artifact.id: hashlib.sha256((tmp_path / artifact.storage_path).read_bytes()).hexdigest() for artifact in artifacts}
            assert len(artifacts) == int(revising or boundary in {"document_committed", "document_input_repaired", "document_ranking_repaired"})
            snapshot.updated_at = datetime.now(UTC) - timedelta(minutes=10)
            await observer.commit()
        async with factory() as scanner:
            assert await recover_stale_stream_snapshots(session=scanner) == 0  # A live owner is never taken over.
        process.kill()
        await asyncio.wait_for(process.wait(), 5)
        # Prove PostgreSQL has released the dead owner's actual connection
        # before asserting one recovery sweep. Do not retry recovery, change
        # its budget, force-unlock a live owner or manufacture a checkpoint.
        await _await_dead_turn_release(factory, tenant, sid)
        registry = AgentRegistry("cyrenza/agents/definitions")
        registry.load()
        monkeypatch.setattr(database, "get_redis", lambda: mock_redis)
        monkeypatch.setattr(database, "get_worker_session_factory", lambda: factory)
        monkeypatch.setattr("cyrenza.agents.registry.get_registry", lambda: registry)
        monkeypatch.setattr("cyrenza.pipeline.stream._generate_title_inline", AsyncMock(return_value=None))
        monkeypatch.setattr("cyrenza.pipeline.stream.record_usage", AsyncMock())
        monkeypatch.setattr("cyrenza.pipeline._chat_reviewer._judge_stream", AsyncMock(return_value='{"passed":true,"issues":[]}'))
        monkeypatch.setattr('cyrenza.cre.tabular._execute_default_cell_batch', _controlled_cell)
        final = "Beta Bank has the lower full-term borrowing cost: USD 135,000 versus Alpha Bank's USD 140,000. The sourced recommendation is saved."
        if revising:
            final = "Alpha Bank now has the lower full-term borrowing cost: USD 122,500 versus Beta Bank's USD 135,000. The revised sourced recommendation is saved."
        rounds = [] if boundary in {"document_committed", "document_input_repaired", "document_ranking_repaired"} else [("", [{"id": "produce-recommendation", "name": "professional_production", "input": _recommendation(table_id)}])]
        provider = _stream([*rounds, (final, None)])
        monkeypatch.setattr("cyrenza.pipeline.stream.stream_with_fallback", provider)
        mock_redis.get.return_value, mock_redis.ttl.return_value = "1", 1800
        mock_redis.xadd.side_effect = [f"{index}-0" for index in range(1000)]
        if boundary in {"source_changed", "source_revoked"}:
            async with admin() as change:
                source = await change.get(VaultFileRow, ids[0])
                if boundary == "source_changed":
                    source.content_hash = "b" * 64
                else:
                    source.deleted_at = datetime.now(UTC)
                await change.commit()
        if boundary == "revised_result_changed":
            async with admin() as change:
                cell = await change.get(TabularCellRow, cells[0].id)
                cell.value = 123456
                await change.commit()
        if boundary.startswith('handoff_'):
            async with admin() as change:
                if boundary == 'handoff_wrong_run':
                    run = await change.scalar(select(TabularRunRow).where(TabularRunRow.tabular_id == table_id))
                    run.idempotency_key = 'another-instruction'
                elif boundary == 'handoff_source_revoked':
                    (await change.get(VaultFileRow, ids[0])).deleted_at = datetime.now(UTC)
                elif boundary == 'handoff_plan_changed':
                    (await change.get(TabularTableRow, table_id)).version += 1
                await change.commit()
        if pending_worker:
            async with admin() as change:
                run = await change.scalar(select(TabularRunRow).where(TabularRunRow.tabular_id == table_id))
                run.lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
                if boundary == 'pending_worker_source_revoked':
                    (await change.get(VaultFileRow, ids[0])).deleted_at = datetime.now(UTC)
                elif boundary == 'pending_worker_source_changed':
                    (await change.get(VaultFileRow, ids[0])).content_hash = 'b' * 64
                elif boundary == 'pending_worker_plan_changed':
                    (await change.get(TabularTableRow, table_id)).version += 1
                elif boundary == 'pending_worker_lease_exhausted':
                    run.attempt_count = run.max_attempts
                elif boundary == 'pending_worker_cancelled':
                    run.status = 'cancelled'
                elif boundary == 'pending_worker_budget_expired':
                    mock_redis.ttl.return_value = -2
                await change.commit()
        async with factory() as scanner:
            assert await recover_stale_stream_snapshots(session=scanner) == 1
        if pending_success or boundary == 'pending_worker_revoked_after_wait':
            async with factory() as reader:
                held = await reader.get(StreamingMessageSnapshotRow, sid)
                assert held.status == 'streaming'
                assert held.updated_at < datetime.now(UTC) - timedelta(minutes=5)
                instruction = await reader.scalar(select(MessageRow).where(
                    MessageRow.conversation_id == cid, MessageRow.role == 'user'))
                assert not instruction.metadata_.get('restart_attempts')
                assert instruction.metadata_['restart_checkpoint']['phase'] == 'awaiting_tabular_receipt'
                assert not await reader.scalar(select(ArtifactRow.id).where(ArtifactRow.tenant_id == tenant))
            assert sid not in _active
            assert provider.count() == 0
            async with factory() as scanner:
                assert await recover_stale_stream_snapshots(session=scanner) == 1
            async with factory() as reader:
                instruction = await reader.get(MessageRow, instruction.id)
                assert not instruction.metadata_.get('restart_attempts')
        if boundary == 'pending_worker_revoked_after_wait':
            async with admin() as change:
                (await change.get(VaultFileRow, ids[0])).deleted_at = datetime.now(UTC)
                await change.commit()
            async with factory() as scanner:
                assert await recover_stale_stream_snapshots(session=scanner) == 1
        if pending_success:
            from cyrenza.cre.tabular import recover_tabular_runs

            assert await recover_tabular_runs(session_factory=factory) == 1
            async with asyncio.timeout(15):
                while True:
                    async with factory() as reader:
                        current = await reader.get(TabularRunRow, run.id)
                        if current.status == 'completed':
                            break
                    await asyncio.sleep(0.05)
            async with admin() as writer:
                (await writer.get(StreamingMessageSnapshotRow, sid)).updated_at = datetime.now(UTC) - timedelta(minutes=10)
                await writer.commit()
            async with factory() as scanner:
                assert await recover_stale_stream_snapshots(session=scanner) == 1
        if sid in _active:
            await asyncio.wait_for(_active[sid].task, 30)
        successful = pending_success or boundary in {"completed_worker_before_model_handoff", "after_calculations", "document_committed", "document_input_repaired", "document_ranking_repaired", "revised_calculations"}
        async with factory() as reader:
            snapshot = await reader.get(StreamingMessageSnapshotRow, sid)
            assert snapshot.status == ("completed" if successful else "interrupted")
            messages = (await reader.scalars(select(MessageRow).where(MessageRow.conversation_id == inspected_cid))).all()
            assert len([message for message in messages if message.role == "user"]) == 1
            answers = [message for message in messages if message.role == "assistant"]
            assert len(answers) == int(successful)
            if successful:
                assert answers[0].id == message_id and answers[0].content == snapshot.content == final
                if boundary in {"document_input_repaired", "document_ranking_repaired"}:
                    rejected = next(call for call in answers[0].tool_calls if call["result_is_error"])
                    assert rejected["effect_not_started"] is True
                    assert rejected["result_error_code"] == "validation_error"
                    assert ("format" if boundary == "document_input_repaired" else "column_key") in rejected["result_content"]
            tables = (await reader.scalars(select(TabularTableRow).where(TabularTableRow.tenant_id == tenant))).all()
            assert [table.id for table in tables] == [table_id]
            assert {row.id for row in (await reader.scalars(select(TabularSubjectRow).where(TabularSubjectRow.tabular_id == table_id))).all()} == row_ids
            runs = (await reader.scalars(select(TabularRunRow).where(TabularRunRow.tabular_id == table_id))).all()
            assert len(runs) == (2 if revising else 1)
            if not pending_worker or pending_success:
                assert all(run.status == "completed" for run in runs)
            if pending_success:
                from collections import Counter

                from cyrenza.models import TabularRunEventRow

                for identifier, revision in retained_revisions.items():
                    assert (await reader.get(TabularCellRow, identifier)).revision_number == revision
                events = (await reader.scalars(select(TabularRunEventRow).where(
                    TabularRunEventRow.run_id == runs[0].id, TabularRunEventRow.event_type == 'cell_completed'))).all()
                assert all(count == 1 for count in Counter(event.payload['cell_id'] for event in events).values())
                assert len(events) == 12
            artifacts = (await reader.scalars(select(ArtifactRow).where(ArtifactRow.tenant_id == tenant))).all()
            assert len(artifacts) == (int(successful) + 1 if revising else int(successful))
            for artifact in artifacts:
                data = (tmp_path / artifact.storage_path).read_bytes()
                if artifact.id in old_hashes:
                    assert hashlib.sha256(data).hexdigest() == old_hashes[artifact.id]
                    if revising:
                        assert artifact.metadata_["is_stale"] is True
                manifest = artifact.metadata_["tabular_document"]
                assert manifest["kind"] == "recommendation" and manifest["ranking"]["tabular_id"] == table_id
                assert artifact.review_status == "not_reviewed" and not manifest["human_decision"]
                document = Document(io.BytesIO(data))
                assert "Beta Bank" in "\n".join(paragraph.text for paragraph in document.paragraphs)
                if successful and artifact.id not in old_hashes:
                    text_content = "\n".join(paragraph.text for paragraph in document.paragraphs)
                    leading = "Alpha Bank" if revising else "Beta Bank"
                    assert re.search(rf"{leading}.*has the leading position", text_content)
            assert provider.count() == (len(rounds) + 1 if successful else 0)
            mock_redis.incr.assert_not_awaited()
    finally:
        if process and process.returncode is None:
            process.kill()
            await process.wait()
        async with admin_engine.begin() as cleanup:
            from cyrenza.db import Base
            await cleanup.execute(text("SET LOCAL session_replication_role = replica"))
            for table in reversed(Base.metadata.sorted_tables):
                if "tenant_id" in table.c:
                    await cleanup.execute(table.delete().where(table.c.tenant_id == tenant))
