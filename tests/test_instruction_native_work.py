"""No-portal production and correction using the existing Assistant engine.

Planning, extraction candidates and prose review are controlled. Evidence reads,
admission, calculations, queue execution, DOCX rendering and retained history are
real. No HTTP Request, browser, Collection, Deal, email receiver or send is used.
This is engineering proof, not actual-model or professional acceptance.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import re
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from docx import Document
from sqlalchemy import func, select, text

from cyrenza.assistant.instructions import execute_instruction, instruction_for_actor
from cyrenza.auth.middleware import AuthContext
from cyrenza.models import (
    ArtifactRow,
    Base,
    CollectionRow,
    ConversationRow,
    DealRow,
    MessageRow,
    TabularCellRow,
    TabularColumnRow,
    TabularSubjectRow,
    TabularTableRow,
    UserRow,
    VaultFileRow,
)
from tests.test_lender_assignment_restart_postgres import (
    INSTRUCTION,
    _comparison,
    _controlled_cell,
    _recommendation,
)
from tests.test_pipeline import _provider
from tests.test_stream_execution_postgres import isolated_stream_database  # noqa: F401

pytestmark = [pytest.mark.real_db, pytest.mark.usefixtures("controlled_prose_review")]


@pytest.fixture
async def native_instruction_store(isolated_stream_database):  # noqa: F811
    factory, admin_engine, tenant, _ = isolated_stream_database
    auth = AuthContext(user_id=f"n-{tenant}", tenant_id=tenant, role="user")
    try:
        async with factory() as db:
            yield db, auth, factory, f"na-{tenant}"
    finally:
        # Disposable random test tenant only. Preserve production history guards;
        # disable immutable-record triggers only in this administrator cleanup.
        async with admin_engine.begin() as cleanup:
            await cleanup.execute(text("SET LOCAL session_replication_role = replica"))
            for table in reversed(Base.metadata.sorted_tables):
                if "tenant_id" in table.c:
                    await cleanup.execute(table.delete().where(table.c.tenant_id == tenant))


def _operating_comparison(sources):
    return {"instruction": "Reconcile September 2026 actual expenses against budget in USD; report actual minus budget.",
        "subjects": [{"label": label, "source_file_ids": sources} for label in
            ("Repairs and maintenance", "Management fee", "Utilities")],
        "questions": [
            {"label": "Actual expense", "instruction": "Establish September actual expense from the operating statement.",
                "answer_type": "money", "currency": "USD"},
            {"label": "Budget expense", "instruction": "Establish September expense from the budget.",
                "answer_type": "money", "currency": "USD"},
            {"label": "Expense variance", "instruction": "Calculate actual minus budget for September.",
                "answer_type": "money", "currency": "USD", "method": "calculation",
                "calculation": "subtract", "uses": ["Actual expense", "Budget expense"]},
        ]}


async def _operating_candidate(column, row, sources, dependencies, **kwargs):
    filename = "actuals.txt" if column.key == "actual_expense" else "budget.txt"
    for source in sources:
        if source.get("filename") != filename:
            continue
        match = re.search(re.escape(row.label) + r": USD ([\d,]+)\.", source["content"])
        if match:
            return {"value": float(match.group(1).replace(",", "")), "sources": [
                {"source_key": source["source_key"], "quoted_text": match.group(0)}]}
    return {"value": None, "sources": []}


@pytest.mark.asyncio
@pytest.mark.parametrize("family", ["financing", "operating"])
@pytest.mark.parametrize("mail_provider", [None, "gmail", "outlook"])
async def test_native_assignment_and_correction_need_no_portal(
    native_instruction_store, seed_storage_identity, agent_registry, mock_redis,
    tmp_path, monkeypatch, family, mail_provider,
):
    from cyrenza import db as database
    from cyrenza.config import get_settings
    from cyrenza.cre.deal_documents import invalidate_replaced_vault_evidence
    from cyrenza.cre.document_structure import create_or_replace_structure
    from cyrenza.llm.registry import get_model
    from cyrenza.security.derived_access import require_artifact_evidence_access
    from cyrenza.vault.storage import store_artifact

    db_session, auth_context, factory, account_id = native_instruction_store
    await seed_storage_identity(db_session, tenant_id=auth_context.tenant_id,
        user_id=auth_context.user_id, workspace_id=account_id)
    await db_session.commit()
    monkeypatch.setattr(database, "get_worker_session_factory", lambda: factory)
    monkeypatch.setattr(get_settings(), "storage_backend", "local")
    monkeypatch.setattr(get_settings(), "local_storage_path", str(tmp_path))
    monkeypatch.setattr("cyrenza.pipeline.stream.record_usage", AsyncMock())
    monkeypatch.setattr("cyrenza.pipeline.stream._generate_title_inline", AsyncMock(return_value=None))
    monkeypatch.setattr("cyrenza.tools.artifact_preview.generate_preview", AsyncMock(return_value=None))
    monkeypatch.setattr("cyrenza.cre.tabular._execute_default_cell_batch",
        _controlled_cell if family == "financing" else _operating_candidate)
    mail = None
    if mail_provider:
        from tests.test_email_instructions import install_mail_case

        actor = await db_session.get(UserRow, auth_context.user_id)
        actor.email_verified = True
        await db_session.commit()
        mail = await install_mail_case(factory=factory, actor=auth_context, account_id=account_id,
            agent_registry=agent_registry, mock_redis=mock_redis, monkeypatch=monkeypatch,
            provider=mail_provider, address=actor.email)

    if family == "financing":
        files = [(name + ".txt", (Path("tests/fixtures/lender_assignment") / (name + ".txt")).read_bytes())
            for name in ("alpha", "beta")]
        instruction = INSTRUCTION.replace(" in this Collection", "")
        revised_bytes = files[0][1].replace(b"USD 20,000,", b"USD 2,500,")
        correction = "Alpha's revised proposal has a USD 2,500 origination fee. Update the same full-term comparison and recommendation; preserve the earlier document."
        target_column, initial_expected, revised_expected = "total_borrowing_cost", {"Alpha Bank": 140000, "Beta Bank": 135000}, {"Alpha Bank": 122500, "Beta Bank": 135000}
    else:
        files = [
            ("actuals.txt", b"CONTROLLED FICTIONAL OPERATING STATEMENT - SEPTEMBER 2026 - USD\nRepairs and maintenance: USD 18,500.\nManagement fee: USD 9,000.\nUtilities: USD 8,000.\n"),
            ("budget.txt", b"CONTROLLED FICTIONAL PROPERTY BUDGET - SEPTEMBER 2026 - USD\nRepairs and maintenance: USD 12,000.\nManagement fee: USD 7,500.\nUtilities: USD 8,200.\n"),
        ]
        instruction = "Reconcile September 2026 property actual expenses against budget in USD and produce a sourced owner update in DOCX. Calculate actual minus budget. Do not infer causes not established by evidence."
        revised_bytes = files[0][1].replace(b"USD 9,000.", b"USD 7,500.")
        correction = "Use the corrected management fee in the attached September statement. Update the same comparison and owner document, retaining the earlier document."
        target_column, initial_expected, revised_expected = "expense_variance", {"Repairs and maintenance": 6500, "Management fee": 1500, "Utilities": -200}, {"Repairs and maintenance": 6500, "Management fee": 0, "Utilities": -200}

    async def store_source(identifier, filename, data, parent=None):
        path, _ = await store_artifact(identifier, filename, data, auth_context.tenant_id)
        source = VaultFileRow(id=identifier, tenant_id=auth_context.tenant_id,
            workspace_id=account_id, owner_id=auth_context.user_id,
            filename=filename, document_type="txt", storage_path=path,
            size_bytes=len(data), content_hash=hashlib.sha256(data).hexdigest(),
            status="ready", security_status="clean", version=2 if parent else 1,
            parent_file_id=parent)
        db_session.add(source)
        await db_session.flush()
        await create_or_replace_structure(db_session, file_row=source,
            extraction={"text": data.decode(), "pages": [{"page": 1, "text": data.decode()}]})
        await db_session.commit()
        return source

    source_ids = [f"native-{index}" for index in range(2)]
    for identifier, (filename, data) in zip(source_ids, files, strict=True):
        await store_source(identifier, filename, data)

    table_id = None
    revising = False
    round_number = 0

    async def provider(**kwargs):
        nonlocal round_number, table_id
        round_number += 1
        if round_number == 1:
            call = {"id": "read-inputs", "name": "vault_evidence", "input": {
                "instruction": "Read the supplied current sources.",
                "file_ids": ["native-revised"] if revising else source_ids}}
        elif round_number == 2:
            if revising:
                arguments = {"instruction": correction, "tabular_id": table_id,
                    "vault_file_ids": ["native-revised"]}
            else:
                arguments = _comparison(source_ids) if family == "financing" else _operating_comparison(source_ids)
                arguments["instruction"] = instruction
            call = {"id": "perform-comparison", "name": "tabular", "input": arguments}
        elif round_number == 3:
            async with factory() as read:
                table_id = await read.scalar(select(TabularTableRow.id))
            arguments = _recommendation(table_id) if family == "financing" else {
                "instruction": "Produce the sourced September owner update from this current comparison; do not infer causes.",
                "title": "September property owner update", "format": "docx", "tabular_ids": [table_id]}
            call = {"id": "produce-native-document", "name": "professional_production", "input": arguments}
        else:
            assert round_number == 4
            return _provider("The sourced comparison and document are ready."), get_model("claude-sonnet-4-6"), "anthropic"
        return _provider("", [call]), get_model("claude-sonnet-4-6"), "anthropic"

    monkeypatch.setattr("cyrenza.pipeline.stream.stream_with_fallback", provider)

    async def run(message, files, conversation_id=None):
        if mail:
            from cyrenza.assistant.email import EmailInstructionIn, receive_email_instruction

            result = await receive_email_instruction(body=EmailInstructionIn(connector_id="mail-connection",
                provider_message_id="correction" if conversation_id else "initial", instruction=message,
                conversation_id=conversation_id, vault_file_ids=files, deliver_to_requester=True),
                auth=auth_context, registry=agent_registry, session_factory=factory, redis_factory=lambda: mock_redis)
            assert result.delivery.state == "accepted"
            return result.response
        request = await instruction_for_actor(message=message, auth=auth_context,
            session=db_session, conversation_id=conversation_id, vault_file_ids=files)
        async with asyncio.timeout(20):
            return await execute_instruction(request=request, auth=auth_context,
                registry=agent_registry, db=db_session, redis_factory=lambda: mock_redis)

    initial = await run(instruction, source_ids)
    assert initial.error is None and initial.stop_reason == "end_turn", initial.model_dump()
    document = next(result.document for result in initial.results if result.document)
    artifact = await db_session.get(ArtifactRow, document.artifact_id, populate_existing=True)
    original_path = tmp_path / artifact.storage_path
    original_bytes = original_path.read_bytes()
    original_sha = hashlib.sha256(original_bytes).hexdigest()
    assert Document(io.BytesIO(original_bytes)).paragraphs

    async def current_values():
        async with factory() as read:
            column = await read.scalar(select(TabularColumnRow).where(TabularColumnRow.key == target_column))
            rows = {row.id: row.label for row in (await read.scalars(select(TabularSubjectRow))).all()}
            cells = (await read.scalars(select(TabularCellRow).where(TabularCellRow.column_id == column.id))).all()
            assert all(cell.execution_status == "completed" for cell in cells)
            return {rows[cell.row_id]: cell.value for cell in cells}

    assert await current_values() == initial_expected
    original = await db_session.get(VaultFileRow, source_ids[0], populate_existing=True)
    original.is_latest = False
    await db_session.commit()
    replacement = await store_source("native-revised", files[0][0], revised_bytes, parent=original.id)
    await invalidate_replaced_vault_evidence(db_session, previous_file_id=original.id,
        replacement_file_id=replacement.id, replacement_hash=replacement.content_hash)
    await db_session.commit()
    revising, round_number = True, 0
    revised = await run(correction, [replacement.id], initial.conversation_id)
    assert revised.error is None and revised.stop_reason == "end_turn", revised.model_dump()
    assert revised.conversation_id == initial.conversation_id
    assert await current_values() == revised_expected
    revised_document = next(result.document for result in revised.results if result.document)
    assert revised_document.artifact_id != document.artifact_id
    assert hashlib.sha256(original_path.read_bytes()).hexdigest() == original_sha
    revised_artifact = await db_session.get(ArtifactRow, revised_document.artifact_id, populate_existing=True)
    await require_artifact_evidence_access(artifact_id=revised_artifact.id, auth=auth_context, session=db_session)
    word = Document(io.BytesIO((tmp_path / revised_artifact.storage_path).read_bytes()))
    rendered = "\n".join(paragraph.text for paragraph in word.paragraphs)
    assert "122,500" in rendered if family == "financing" else "6,500" in rendered
    assert "alpha.txt" in rendered if family == "financing" else "actuals.txt" in rendered
    assert await db_session.scalar(select(func.count()).select_from(CollectionRow)) == 0
    assert await db_session.scalar(select(func.count()).select_from(DealRow)) == 0
    assert await db_session.scalar(select(func.count()).select_from(TabularTableRow)) == 1
    assert await db_session.scalar(select(func.count()).select_from(ConversationRow)) == 1
    assert await db_session.scalar(select(func.count()).select_from(ArtifactRow)) == 2
    messages = (await db_session.scalars(select(MessageRow).order_by(MessageRow.sequence))).all()
    assert [message.role for message in messages] == ["user", "assistant", "user", "assistant"]
    if mail:
        import base64
        import json
        from email import policy
        from email.parser import BytesParser

        assert len(mail.state.posts) == 2
        for position, post in enumerate(mail.state.posts):
            raw = base64.urlsafe_b64decode(json.loads(post.content)["raw"]) if mail_provider == "gmail" else base64.b64decode(post.content)
            mime = BytesParser(policy=policy.default).parsebytes(raw)
            assert mime["To"] == mail.state.mailbox and mime["Cc"] is None and mime["Bcc"] is None
            attachments = list(mime.iter_attachments())
            assert {item.get_filename().rsplit(".", 1)[-1] for item in attachments} == {"xlsx", "docx"}
            native_document = next(item.get_payload(decode=True) for item in attachments if item.get_filename().endswith("docx"))
            assert Document(io.BytesIO(native_document)).paragraphs
            from decimal import Decimal

            from openpyxl import load_workbook

            workbook = load_workbook(io.BytesIO(next(item.get_payload(decode=True) for item in attachments
                if item.get_filename().endswith("xlsx"))), read_only=True, data_only=True)
            grid = list(workbook["Review"].values)
            heading = "Total borrowing cost" if family == "financing" else "Expense variance"
            index = grid[0].index(heading)
            expected = initial_expected if position == 0 else revised_expected
            for row in grid[1:]:
                if row[0] not in expected:
                    continue
                text_value = str(row[index])
                numeric = re.sub(r"[^0-9.\-]", "", text_value)
                if "(" in text_value:
                    numeric = "-" + numeric
                assert Decimal(numeric) == expected[row[0]]
            workbook.close()
