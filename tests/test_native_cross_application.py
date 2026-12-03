"""One controlled backend assignment across Outlook, Excel and Word contexts.

The native service, canonical instruction admission, Vault quarantine/versioning,
Tabular arithmetic, DOCX rendering and retained history are exercised together.
Graph responses, parsing/indexing, extraction candidates and model decisions are
controlled. Client read-back is an authenticated report, not Microsoft host or
cloud-save attestation. These tests do not install Office, send mail, establish
SSO, or claim actual-model / independently adjudicated CRE acceptance.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import re
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from docx import Document
from fastapi import HTTPException
from sqlalchemy import func, select

from cyrenza.assistant.instructions import execute_instruction, instruction_for_actor
from cyrenza.assistant.native import (
    NativeActorIn,
    NativeBeginIn,
    NativeBindIn,
    NativeCaptureIn,
    NativeCorrectionIn,
    NativeGrid,
    NativePlanIn,
    NativeReadbackIn,
    NativeResultRef,
    NativeText,
    begin_edit,
    bind_context,
    capture_context,
    content_bytes,
    correct_captured_table,
    inspect_context,
    observe_edit,
    plan_edit,
)
from cyrenza.models import (
    ArtifactRow,
    CollectionRow,
    ConnectorConfigRow,
    ConversationRow,
    DealRow,
    MessageRow,
    NativeContextReference,
    NativeEditRow,
    PendingIngestionRow,
    TabularCellRow,
    TabularColumnRow,
    TabularSubjectRow,
    TabularTableRow,
    TenantRow,
    UserRow,
    VaultFileRow,
)
from tests.test_email_instructions import install_mail_case
from tests.test_native_context_postgres import native_database  # noqa: F401
from tests.test_office_native_consent import install_native_consent
from tests.test_pipeline import _provider

pytestmark = [pytest.mark.asyncio, pytest.mark.real_db, pytest.mark.usefixtures("controlled_prose_review")]


@pytest.fixture
async def cross_application(native_database, seed_storage_identity,  # noqa: F811
    agent_registry, mock_redis, tmp_path, monkeypatch):
    from cyrenza import db as database
    from cyrenza.auth.middleware import AuthContext
    from cyrenza.config import get_settings
    from cyrenza.observability import task_manager
    from cyrenza.vault.ingestion_task import ingest_vault_file
    from cyrenza.vault.parser_boundary import IsolatedTextResult
    from cyrenza.vault.storage import read_file_bytes

    identifier = uuid.uuid4().hex[:16]
    tenant_id, account_id, user_id = (f"{prefix}-{identifier}" for prefix in ("cross", "account", "member"))
    async with native_database.administrator() as seed:
        seed.add(TenantRow(id=tenant_id, name="Controlled cross-application proof", slug=tenant_id))
        await seed.commit()
    factory = native_database.factory
    token = database._current_tenant_id.set(tenant_id)
    actor = AuthContext(user_id=user_id, tenant_id=tenant_id)
    async with factory() as db:
        await seed_storage_identity(db, tenant_id=actor.tenant_id,
            user_id=actor.user_id, workspace_id=account_id)
        member = await db.get(UserRow, actor.user_id)
        member.email_verified = True
        await db.commit()
        address = member.email
    case = await install_mail_case(factory=factory, actor=actor, account_id=account_id,
        agent_registry=agent_registry, mock_redis=mock_redis,
        monkeypatch=monkeypatch, provider="outlook", address=address)
    await install_native_consent(case, monkeypatch)
    monkeypatch.setattr(get_settings(), "storage_backend", "local")
    monkeypatch.setattr(get_settings(), "local_storage_path", str(tmp_path / "objects"))
    monkeypatch.setattr(get_settings(), "vault_malware_scan_mode", "structural")
    monkeypatch.setattr(database, "_worker_session_factory", case.factory)
    monkeypatch.setattr(database, "get_worker_session_factory", lambda: case.factory)
    monkeypatch.setattr("cyrenza.tools.artifact_preview.generate_preview", AsyncMock(return_value=None))

    original_spawn = task_manager.spawn

    def spawn(name, coroutine, **kwargs):
        # Keep durable quarantine records visible before advancing ingestion.
        # Unrelated production tasks retain their real execution semantics.
        if name.startswith("vault_ingest"):
            coroutine.close()
            return None
        return original_spawn(name, coroutine, **kwargs)

    monkeypatch.setattr(task_manager, "spawn", spawn)

    async def parse(storage_path, document_type, *, backend=None, **kwargs):
        raw = await read_file_bytes(storage_path, backend=backend)
        return IsolatedTextResult(text=raw.decode(), extraction_method="digital", ocr_used=False, pages=())

    monkeypatch.setattr("cyrenza.vault.parser_boundary.extract_text_isolated", parse)
    monkeypatch.setattr("cyrenza.rag.ingestion.ingest_document", AsyncMock(return_value=1))
    monkeypatch.setattr("cyrenza.knowledge.document_graph.extract_and_store_entities", AsyncMock())
    monkeypatch.setattr("cyrenza.memory.correction_detector._call_classifier",
        AsyncMock(return_value='{"is_correction":false}'))

    async def advance():
        async with case.factory() as db:
            pending = list((await db.scalars(select(PendingIngestionRow).where(
                PendingIngestionRow.status == "pending"))).all())
        for receipt in pending:
            await ingest_vault_file(pending_id=receipt.id)

    try:
        yield SimpleNamespace(case=case, advance=advance, objects=tmp_path / "objects")
    finally:
        database._current_tenant_id.reset(token)


def _actor(object_id, target_id):
    return {"connector_id": "mail-connection", "object_id": object_id, "target_id": target_id}


def _comparison(source_id):
    return {
        "instruction": "Reconcile September 2026 repairs expense against budget in USD; report actual minus budget.",
        "subjects": [{"label": "Repairs and maintenance", "source_file_ids": [source_id]}],
        "questions": [
            {"label": "Actual expense", "instruction": "Establish the September actual repairs expense.",
                "answer_type": "money", "currency": "USD"},
            {"label": "Budget expense", "instruction": "Establish the September budget repairs expense.",
                "answer_type": "money", "currency": "USD"},
            {"label": "Expense variance", "instruction": "Calculate September actual minus budget.",
                "answer_type": "money", "currency": "USD", "method": "calculation",
                "calculation": "subtract", "uses": ["Actual expense", "Budget expense"]},
            {"label": "Expense variance percentage", "instruction": "Calculate expense variance divided by budget.",
                "answer_type": "percent", "method": "calculation", "calculation": "divide",
                "uses": ["Expense variance", "Budget expense"]},
        ],
    }


async def _candidate(column, row, sources, dependencies, **kwargs):
    """Controlled extraction still quotes actual captured bytes and source keys."""
    label = "Actual expense" if column.key == "actual_expense" else "Budget expense"
    for source in sources:
        content = source["content"]
        match = re.search(re.escape(label) + r": USD ([\d,]+)\.", content)
        if match is None:
            match = re.search('"' + re.escape(label) + r'",\s*([\d.]+)', content)
        if match:
            return {"value": float(match.group(1).replace(",", "")), "sources": [
                {"source_key": source["source_key"], "quoted_text": match.group(0)}]}
    return {"value": None, "sources": []}


async def _clean_capture(environment, context, actor, content, version):
    body = NativeCaptureIn(**actor, expected_revision=context.revision,
        external_version=version, content=content)
    pending = await capture_context(identifier=context.id, body=body,
        auth=environment.case.actor, session_factory=environment.case.factory)
    assert pending.state == "processing" and pending.revision == context.revision
    await environment.advance()
    ready = await inspect_context(identifier=context.id, body=NativeActorIn(**actor),
        auth=environment.case.actor, session_factory=environment.case.factory)
    assert ready.state == "ready" and ready.revision == context.revision + 1
    async with environment.case.factory() as db:
        source = await db.get(VaultFileRow, ready.capture_file_id)
        assert source.security_status == "clean" and source.is_indexed and source.is_latest
        assert source.metadata_["native_capture"]["authority"] == "authenticated_client_snapshot"
    return ready


async def _apply(environment, context, actor, before, version, reference, key):
    plan = await plan_edit(identifier=context.id, body=NativePlanIn(**actor,
        expected_revision=context.revision, idempotency_key=key, result=reference),
        auth=environment.case.actor, session_factory=environment.case.factory)
    assert plan.state == "planned" and plan.operation is None
    repeated = await plan_edit(identifier=context.id, body=NativePlanIn(**actor,
        expected_revision=context.revision, idempotency_key=key, result=reference),
        auth=environment.case.actor, session_factory=environment.case.factory)
    assert repeated.id == plan.id
    issued = await begin_edit(identifier=context.id, edit_id=plan.id, body=NativeBeginIn(**actor,
        expected_revision=context.revision, external_version=version, content=before),
        auth=environment.case.actor, session_factory=environment.case.factory)
    assert issued.state == "applying" and issued.operation["scope"] == "bound_target_only"
    assert issued.operation["strings_are_literal"] is True
    after = NativeGrid(**issued.operation["after"]) if context.host == "excel" else NativeText(**issued.operation["after"])
    observed = NativeReadbackIn(**actor, expected_revision=issued.base_revision,
        external_version=version + "-applied", content=after)
    pending = await observe_edit(identifier=context.id, edit_id=plan.id, body=observed,
        auth=environment.case.actor, session_factory=environment.case.factory)
    assert pending.state == "applying" and pending.verification == "not_observed"
    await environment.advance()
    applied = await observe_edit(identifier=context.id, edit_id=plan.id, body=observed,
        auth=environment.case.actor, session_factory=environment.case.factory)
    assert applied.state == "applied" and applied.verification == "client_readback_matched"
    replay = await begin_edit(identifier=context.id, edit_id=plan.id, body=NativeBeginIn(**actor,
        expected_revision=context.revision, external_version=version, content=before),
        auth=environment.case.actor, session_factory=environment.case.factory)
    assert replay.state == "applied" and replay.operation is None
    return after, plan.id


async def test_one_controlled_assignment_retains_context_results_correction_and_history_across_hosts(
    cross_application, agent_registry, mock_redis, monkeypatch,
):
    from cyrenza.llm.registry import get_model
    from cyrenza.vault.storage import read_file_bytes

    environment, case = cross_application, cross_application.case
    outlook_actor = _actor("outlook-message-one", "message-body")
    outlook = await bind_context(body=NativeBindIn(**outlook_actor, host="outlook"),
        auth=case.actor, session_factory=case.factory)
    assert outlook.state == "empty" and outlook.revision == 0
    initial_source = NativeText(text="CONTROLLED FICTIONAL SEPTEMBER 2026 OPERATING RESULTS - USD. "
        "Repairs and maintenance. Actual expense: USD 125,000. Budget expense: USD 100,000. "
        "The reason for the difference has not been established.")
    outlook = await _clean_capture(environment, outlook, outlook_actor, initial_source, "message-v1")
    duplicate = await capture_context(identifier=outlook.id, body=NativeCaptureIn(**outlook_actor,
        expected_revision=0, external_version="message-v1", content=initial_source),
        auth=case.actor, session_factory=case.factory)
    assert duplicate.capture_file_id == outlook.capture_file_id and duplicate.revision == outlook.revision

    phase, rounds, table_id = "initial", 0, None
    current_context, current_actor = outlook, outlook_actor
    monkeypatch.setattr("cyrenza.cre.tabular._execute_default_cell_batch", _candidate)

    async def provider(**kwargs):
        nonlocal rounds, table_id
        rounds += 1
        if rounds == 1:
            call = {"id": phase + "-evidence", "name": "vault_evidence", "input": {
                "instruction": "Read the supplied current client snapshot, preserving its source status.",
                "file_ids": [current_context.capture_file_id]}}
        elif rounds == 2:
            arguments = _comparison(current_context.capture_file_id) if phase == "initial" else {
                "instruction": "Update the existing comparison from its recorded professional correction. "
                    "Recalculate affected quantities; do not infer a cause or alter the original source.",
                "tabular_id": table_id}
            call = {"id": phase + "-comparison", "name": "tabular", "input": arguments}
        elif rounds == 3:
            async with case.factory() as db:
                table_id = await db.scalar(select(TabularTableRow.id))
            call = {"id": phase + "-document", "name": "professional_production", "input": {
                "instruction": "Prepare a sourced owner update from the current completed comparison. "
                    "State actual, budget and actual-minus-budget variance; no cause is established.",
                "title": "September repairs owner update", "format": "docx", "tabular_ids": [table_id]}}
        else:
            assert rounds == 4
            return _provider("The sourced comparison and owner update are saved."), get_model("claude-sonnet-4-6"), "anthropic"
        return _provider("", [call]), get_model("claude-sonnet-4-6"), "anthropic"

    monkeypatch.setattr("cyrenza.pipeline.stream.stream_with_fallback", provider)

    async def run(instruction):
        async with case.factory() as db:
            request = await instruction_for_actor(message=instruction, auth=case.actor,
                session=db, conversation_id=outlook.conversation_id)
            request.native_contexts = [NativeContextReference(context_id=current_context.id,
                **current_actor, expected_revision=current_context.revision)]
            async with asyncio.timeout(45):
                response = await execute_instruction(request=request, auth=case.actor,
                    registry=agent_registry, db=db, redis_factory=lambda: mock_redis)
        assert response.error is None and response.stop_reason == "end_turn", response.model_dump()
        assert response.conversation_id == outlook.conversation_id
        return next(result.document for result in response.results if result.document)

    async def values():
        async with case.factory() as db:
            assert await db.scalar(select(func.count()).select_from(TabularSubjectRow)) == 1, "An evidence correction must not create another professional subject"
            cells = (await db.execute(select(TabularColumnRow.key, TabularCellRow.value,
                TabularCellRow.provenance_sources).join(TabularCellRow,
                    TabularCellRow.column_id == TabularColumnRow.id))).all()
            return {key: value for key, value, _ in cells}, {key: sources for key, _, sources in cells}

    original_document = await run("Reconcile the supplied September repairs actuals against budget in USD. "
        "Produce a sourced comparison and an owner update in DOCX. Do not invent the cause of a variance.")
    initial_values, initial_sources = await values()
    assert initial_values == {"actual_expense": 125000, "budget_expense": 100000,
        "expense_variance": 25000, "expense_variance_percentage": 0.25}
    assert initial_sources["actual_expense"]
    async with case.factory() as db:
        original_artifact = await db.get(ArtifactRow, original_document.artifact_id)
        original_bytes = await read_file_bytes(original_artifact.storage_path, backend="local")
    original_hash = hashlib.sha256(original_bytes).hexdigest()
    assert "25,000" in "\n".join(paragraph.text for paragraph in Document(io.BytesIO(original_bytes)).paragraphs)

    excel_actor = _actor("workbook-one", "OwnerComparison!A1:E2")
    table_reference = NativeResultRef(kind="tabular", id=table_id)
    excel = await bind_context(body=NativeBindIn(**excel_actor, host="excel",
        conversation_id=outlook.conversation_id, result=table_reference),
        auth=case.actor, session_factory=case.factory)
    blank_grid = NativeGrid(values=[[None] * 5 for _ in range(2)])
    excel = await _clean_capture(environment, excel, excel_actor, blank_grid, "workbook-v1")
    applied_grid, first_edit_id = await _apply(environment, excel, excel_actor, blank_grid,
        "workbook-v1", table_reference, "initial-table")
    assert applied_grid.values == [["Subject", "Actual expense", "Budget expense", "Expense variance", "Expense variance percentage"],
        ["Repairs and maintenance", 125000, 100000, 25000, 0.25]]
    excel = await inspect_context(identifier=excel.id, body=NativeActorIn(**excel_actor),
        auth=case.actor, session_factory=case.factory)
    assert excel.conversation_id == outlook.conversation_id and excel.result == table_reference
    with pytest.raises(HTTPException) as copied_tag:
        await inspect_context(identifier=excel.id, body=NativeActorIn(**{
            **excel_actor, "object_id": "a-forwarded-workbook-copy"}),
            auth=case.actor, session_factory=case.factory)
    assert copied_tag.value.status_code == 409 and rounds == 4

    correction = applied_grid.model_copy(deep=True)
    correction.values[1][1] = 115000
    excel = await _clean_capture(environment, excel, excel_actor, correction, "workbook-professional-correction")
    correction_body = NativeCorrectionIn(**excel_actor, expected_revision=excel.revision,
        applied_edit_id=first_edit_id, reason="Use my corrected actual repairs expense for this assignment; the cause is not established.")
    corrected = await correct_captured_table(identifier=excel.id, body=correction_body,
        auth=case.actor, session_factory=case.factory)
    assert len(corrected.changed_cell_ids) == 1 and corrected.basis == "professional_input"
    duplicate_correction = await correct_captured_table(identifier=excel.id, body=correction_body,
        auth=case.actor, session_factory=case.factory)
    assert duplicate_correction == corrected
    phase, rounds, current_context, current_actor = "corrected", 0, excel, excel_actor
    revised_document = await run("Use my current captured Excel correction: actual repairs expense is USD 115,000. "
        "Keep budget at USD 100,000. Update the same comparison and owner commentary; preserve the original source and document.")
    revised_values, revised_sources = await values()
    expected_revised = {"actual_expense": 115000, "budget_expense": 100000,
        "expense_variance": 15000, "expense_variance_percentage": 0.15}
    if revised_values != expected_revised:
        async with case.factory() as db:
            diagnostics = list((await db.execute(select(TabularColumnRow.key, TabularCellRow.value,
                TabularCellRow.execution_status, TabularCellRow.is_stale, TabularColumnRow.calculation,
                TabularColumnRow.dependency_column_ids, TabularCellRow.basis).join(TabularCellRow,
                    TabularCellRow.column_id == TabularColumnRow.id))).all())
        pytest.fail(f"The current correction did not propagate through its calculation dependencies: {diagnostics!r}")
    assert revised_sources["actual_expense"] != initial_sources["actual_expense"]
    assert revised_document.artifact_id != original_document.artifact_id

    revised_grid, _ = await _apply(environment, excel, excel_actor, correction,
        "workbook-professional-correction", table_reference, "corrected-table")
    assert revised_grid.values[-1][-2:] == [15000, 0.15]
    word_actor = _actor("owner-update-document", "managed-owner-commentary")
    word = await bind_context(body=NativeBindIn(**word_actor, host="word",
        conversation_id=outlook.conversation_id,
        result=NativeResultRef(kind="artifact", id=original_document.artifact_id)),
        auth=case.actor, session_factory=case.factory)
    local_commentary = NativeText(text="The original owner commentary, kept until controlled replacement.")
    word = await _clean_capture(environment, word, word_actor, local_commentary, "document-v1")
    revised_text, _ = await _apply(environment, word, word_actor, local_commentary,
        "document-v1", NativeResultRef(kind="artifact", id=revised_document.artifact_id), "corrected-commentary")
    assert "15,000" in revised_text.text and "115,000" in revised_text.text and "100,000" in revised_text.text
    # Historical source quotations must survive. 125,000 contains the string
    # 25,000, so inspect the current claim rather than banning source history.
    assert "Expense variance: USD 25,000" not in revised_text.text
    async with case.factory() as db:
        revised_artifact = await db.get(ArtifactRow, revised_document.artifact_id)
        claims = revised_artifact.metadata_["tabular_document"]["claims"]
        actual_claim = next(claim for claim in claims if claim["column_key"] == "actual_expense")
        assert actual_claim["value"] == 115000 and actual_claim["kind"] == "professional_input"
        assert any(source.get("vault_file_id") == excel.capture_file_id
            and source.get("source_type") == "professional_correction" for source in actual_claim["sources"])

    # Fresh sessions model reopening the association, not replaying production.
    reopened = await bind_context(body=NativeBindIn(**word_actor, host="word",
        conversation_id=outlook.conversation_id,
        result=NativeResultRef(kind="artifact", id=revised_document.artifact_id)),
        auth=case.actor, session_factory=case.factory)
    assert reopened.id == word.id and reopened.state == "ready" and reopened.revision == word.revision + 1
    async with case.factory() as db:
        original_artifact = await db.get(ArtifactRow, original_document.artifact_id)
        retained = await read_file_bytes(original_artifact.storage_path, backend="local")
        assert hashlib.sha256(retained).hexdigest() == original_hash
        original_capture = await db.get(VaultFileRow, outlook.capture_file_id)
        assert original_capture.content_hash == outlook.content_hash
        assert await read_file_bytes(original_capture.storage_path, backend=original_capture.storage_backend) == content_bytes(initial_source)
        assert await db.scalar(select(func.count()).select_from(ConversationRow)) == 1
        assert await db.scalar(select(func.count()).select_from(TabularTableRow)) == 1
        assert await db.scalar(select(func.count()).select_from(ArtifactRow)) == 2
        assert await db.scalar(select(func.count()).select_from(CollectionRow)) == 0
        assert await db.scalar(select(func.count()).select_from(DealRow)) == 0
        assert (await db.get(NativeEditRow, first_edit_id)).status == "applied"
        messages = list((await db.scalars(select(MessageRow).order_by(MessageRow.sequence))).all())
        assert [message.role for message in messages] == ["user", "assistant", "user", "assistant"]
        assert messages[0].attachments["vault_file_ids"] == [outlook.capture_file_id]
        assert messages[2].attachments["vault_file_ids"] == [excel.capture_file_id]
    assert not case.state.posts

    # Removing the connection revokes even an already-open/read-back view.
    async with case.factory() as db:
        connection = await db.get(ConnectorConfigRow, "mail-connection")
        connection.is_active = False
        await db.commit()
    with pytest.raises(HTTPException) as revoked:
        await inspect_context(identifier=word.id, body=NativeActorIn(**word_actor),
            auth=case.actor, session_factory=case.factory)
    assert revoked.value.status_code in {403, 404}
