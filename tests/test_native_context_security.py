"""Real native services with controlled Graph and parsing, never an Office host.

Storage, quarantine, admission, result checks and edit receipts run normally.
These local cases do not establish Office SSO or provider-attested read-back.
"""
from __future__ import annotations

import hashlib
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select

from cyrenza.assistant import native
from cyrenza.assistant.instructions import admit_instruction
from cyrenza.auth.middleware import AuthContext
from cyrenza.models import (
    ArtifactRow,
    ChatRequest,
    ConnectorConfigRow,
    ConversationRow,
    MessageRow,
    NativeContextReference,
    NativeContextRow,
    NativeEditRow,
    PendingIngestionRow,
    ProfessionalWorkEvidenceRow,
    ProfessionalWorkRow,
    TabularCellRevisionRow,
    TabularCellRow,
    TabularColumnRow,
    TabularSubjectRow,
    TabularTableRow,
    VaultFileRow,
)
from tests.test_email_instructions import install_mail_case
from tests.test_office_native_consent import install_native_consent

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def native_security_case(test_client, agent_registry, mock_redis, monkeypatch, tmp_path):
    from cyrenza.config import get_settings
    from cyrenza.vault.parser_boundary import IsolatedTextResult
    from cyrenza.vault.storage import read_file_bytes

    case = await install_mail_case(factory=test_client._transport.app.state.session_factory_test,
        actor=AuthContext(user_id="test-user-123", tenant_id="test-tenant-456"),
        account_id="test-ws-001", agent_registry=agent_registry, mock_redis=mock_redis,
        monkeypatch=monkeypatch, provider="outlook")
    await install_native_consent(case, monkeypatch)
    settings = get_settings()
    monkeypatch.setattr(settings, "local_storage_path", str(tmp_path / "objects"))
    monkeypatch.setattr(settings, "storage_backend", "local")
    monkeypatch.setattr(settings, "vault_malware_scan_mode", "structural")
    monkeypatch.setattr("cyrenza.db._worker_session_factory", case.factory)
    monkeypatch.setattr("cyrenza.observability.task_manager.spawn", lambda _name, coroutine: coroutine.close())

    async def parse(path, _type, *, backend=None, **kwargs):
        raw = await read_file_bytes(path, backend=backend)
        return IsolatedTextResult(text=raw.decode(), extraction_method="digital", ocr_used=False, pages=())

    monkeypatch.setattr("cyrenza.vault.parser_boundary.extract_text_isolated", parse)
    monkeypatch.setattr("cyrenza.rag.ingestion.ingest_document", AsyncMock(return_value=1))
    monkeypatch.setattr("cyrenza.knowledge.document_graph.extract_and_store_entities", AsyncMock())
    case.actor_ref = dict(connector_id="mail-connection", object_id="onedrive-stable-document-id",
        target_id="variance-commentary")

    async def bind(**changes):
        return await native.bind_context(body=native.NativeBindIn(host="word", **case.actor_ref, **changes),
            auth=case.actor, session_factory=case.factory)

    async def inspect(context_id, **changes):
        return await native.inspect_context(identifier=context_id,
            body=native.NativeActorIn(**{**case.actor_ref, **changes}),
            auth=case.actor, session_factory=case.factory)

    async def capture(context, text="Original professional text.", version="v1", expected=None):
        return await native.capture_context(identifier=context.id,
            body=native.NativeCaptureIn(**case.actor_ref,
                expected_revision=context.revision if expected is None else expected,
                external_version=version, content=native.NativeText(text=text)),
            auth=case.actor, session_factory=case.factory)

    async def ingest_all():
        from cyrenza.vault.ingestion_task import ingest_vault_file

        async with case.factory() as db:
            identifiers = list((await db.scalars(select(PendingIngestionRow.id)
                .where(PendingIngestionRow.status.in_(["pending", "queued"])))).all())
        for identifier in identifiers:
            await ingest_vault_file(pending_id=identifier)

    async def ready():
        context = await bind()
        await capture(context)
        await ingest_all()
        context = await inspect(context.id)
        assert context.state == "ready" and context.revision == 1
        return context

    async def artifact(context, text="Revised commentary supported by the result."):
        async with case.factory() as db:
            row = ArtifactRow(tenant_id=case.actor.tenant_id, workspace_id=context.workspace_id,
                conversation_id=context.conversation_id, title="Commentary", format="docx",
                storage_path="controlled-result.docx", metadata_={"tabular_document": {
                    "rendered_text": text, "content_sha256": hashlib.sha256(text.encode()).hexdigest()}})
            db.add(row)
            await db.commit()
            return native.NativeResultRef(kind="artifact", id=row.id)

    async def plan(context, result=None, key="planned-change"):
        result = result or await artifact(context)
        return await native.plan_edit(identifier=context.id,
            body=native.NativePlanIn(**case.actor_ref, expected_revision=context.revision,
                idempotency_key=key, result=result), auth=case.actor, session_factory=case.factory)

    async def begin(context, edit, **changes):
        return await native.begin_edit(identifier=context.id, edit_id=edit.id,
            body=native.NativeBeginIn(**{**case.actor_ref, "expected_revision": context.revision,
                "external_version": context.external_version,
                "content": native.NativeText(text="Original professional text."), **changes}),
            auth=case.actor, session_factory=case.factory)

    case.bind, case.inspect, case.capture = bind, inspect, capture
    case.ingest_all, case.ready, case.artifact = ingest_all, ready, artifact
    case.plan, case.begin = plan, begin
    return case


@pytest_asyncio.fixture
async def native_correction_case(native_security_case, request):
    """Real applied table; its independent source is not the writable target."""
    from cyrenza.cre.tabular import build_tabular_output_context

    case = native_security_case
    source = await case.ready()
    context = await native.bind_context(body=native.NativeBindIn(**case.actor_ref, host="excel",
        conversation_id=source.conversation_id), auth=case.actor, session_factory=case.factory)
    width = 5 if getattr(request, "param", None) == "optional_text" else 4
    before = native.NativeGrid(values=[[""] * width, [""] * width])
    await native.capture_context(identifier=context.id,
        body=native.NativeCaptureIn(**case.actor_ref, expected_revision=0,
            external_version="workbook-v1", content=before),
        auth=case.actor, session_factory=case.factory)
    await case.ingest_all()
    context = await case.inspect(context.id)
    async with case.factory() as db:
        scope = {"tenant_id": case.actor.tenant_id, "workspace_id": context.workspace_id}
        work = ProfessionalWorkRow(id="correction-work", **scope, created_by_user_id=case.actor.user_id,
            assignment_type="asset_management", title="Expense comparison", purpose="Inspect corrected input")
        db.add(work)
        await db.flush()
        source_file = await db.get(VaultFileRow, source.capture_file_id)
        db.add(ProfessionalWorkEvidenceRow(id="correction-source", **scope,
            professional_work_id=work.id, vault_file_id=source_file.id, vault_file_version=source_file.version,
            content_hash=source_file.content_hash, admitted_by_user_id=case.actor.user_id))
        table = TabularTableRow(id="correction-table", **scope, professional_work_id=work.id,
            created_by_user_id=case.actor.user_id, owner_user_id=case.actor.user_id,
            title="Expense comparison", table_kind="flexible", row_subject_type="custom")
        db.add(table)
        await db.flush()
        common = {**scope, "tabular_id": table.id}
        columns = [TabularColumnRow(id=key, **common, key=key, label=label, position=index,
            data_type="money", mode="deterministic_calculation" if key == "variance" else "manual",
            dependency_column_ids=["actual", "budget"] if key == "variance" else [],
            calculation={"operation": "subtract", "operands": [
                {"column_id": "actual"}, {"column_id": "budget"}]} if key == "variance" else {},
            format_config={"currency": "USD"}, created_by_user_id=case.actor.user_id)
            for index, (key, label) in enumerate((("actual", "Actual expense"), ("budget", "Budget expense"),
                ("variance", "Expense variance")))]
        if getattr(request, "param", None) == "optional_text":
            columns.append(TabularColumnRow(id="optional-comment", **common, key="comment",
                label="Professional comment", position=3, data_type="text", mode="manual",
                is_required=False, created_by_user_id=case.actor.user_id))
        subject = TabularSubjectRow(id="correction-subject", **common,
            record_key="work_evidence:correction-source", label="Repairs", subject_type="custom",
            created_by_user_id=case.actor.user_id)
        db.add_all([*columns, subject])
        await db.flush()
        db.add_all([TabularCellRow(id="cell-" + key, **common, row_id=subject.id, column_id=key,
            value=value, execution_status="completed") for key, value in (
                ("actual", 125000), ("budget", 100000), ("variance", 25000))])
        if getattr(request, "param", None) == "optional_text":
            db.add(TabularCellRow(id="cell-optional-comment", **common, row_id=subject.id,
                column_id="optional-comment", value=None, execution_status="completed"))
        db.add(MessageRow(tenant_id=case.actor.tenant_id, conversation_id=context.conversation_id,
            role="assistant", sequence=1, content="The expense comparison is ready.", tool_calls=[{
                "id": "correction-table-result", "name": "tabular", "result_is_error": False,
                "presentation": {"kind": "resource", "title": table.title,
                    "reference": {"kind": "tabular", "id": table.id, "title": table.title}}}]))
        await db.commit()
        assert not (await build_tabular_output_context(db, table))["exceptions"]
    reference = native.NativeResultRef(kind="tabular", id="correction-table")
    planned = await case.plan(context, result=reference)
    issued = await case.begin(context, planned, content=before)
    applied_content = native.NativeGrid.model_validate(issued.operation["after"])
    readback = native.NativeReadbackIn(**case.actor_ref, expected_revision=context.revision,
        external_version="workbook-applied", content=applied_content)
    await native.observe_edit(identifier=context.id, edit_id=planned.id, body=readback,
        auth=case.actor, session_factory=case.factory)
    await case.ingest_all()
    assert (await native.observe_edit(identifier=context.id, edit_id=planned.id, body=readback,
        auth=case.actor, session_factory=case.factory)).state == "applied"
    context = await case.inspect(context.id)

    async def capture(content, *, ready=True):
        current = await case.inspect(context.id)
        value = await native.capture_context(identifier=context.id,
            body=native.NativeCaptureIn(**case.actor_ref, expected_revision=current.revision,
                external_version="professional-change", content=content),
            auth=case.actor, session_factory=case.factory)
        if ready:
            await case.ingest_all()
            value = await case.inspect(context.id)
        return value

    async def correct(current, **changes):
        return await native.correct_captured_table(identifier=context.id,
            body=native.NativeCorrectionIn(**{**case.actor_ref, "expected_revision": current.revision,
                "applied_edit_id": planned.id, "reason": "Use the professional's explicit corrected expense.",
                **changes}), auth=case.actor, session_factory=case.factory)

    return SimpleNamespace(case=case, context=context, source=source, edit=planned,
        applied=applied_content, capture=capture, correct=correct)


async def test_copied_object_or_target_tag_cannot_open_original_work(native_security_case):
    case = native_security_case
    context = await case.bind()
    for change in ({"object_id": "a-copy-of-the-document"}, {"target_id": "some-other-paragraph"}):
        with pytest.raises(HTTPException) as error:
            await case.inspect(context.id, **change)
        assert error.value.status_code == 409
    assert not case.state.posts and case.model.count() == 0


@pytest.mark.parametrize("scope", ["owner", "firm"])
async def test_binding_record_scope_is_not_replaced_by_a_matching_tag(native_security_case, scope):
    case = native_security_case
    context = await case.bind()
    async with case.factory() as db:
        row = await db.get(NativeContextRow, context.id)
        setattr(row, "owner_id" if scope == "owner" else "tenant_id", "foreign-identity")
        await db.commit()
    with pytest.raises(HTTPException) as error:
        await case.inspect(context.id)
    assert error.value.status_code == 404


async def test_changed_revision_blocks_capture_without_creating_evidence(native_security_case):
    case = native_security_case
    context = await case.bind()
    with pytest.raises(HTTPException) as error:
        await case.capture(context, expected=10)
    assert error.value.status_code == 409
    async with case.factory() as db:
        assert await db.scalar(select(func.count()).select_from(VaultFileRow)) == 0


@pytest.mark.parametrize("state", ["processing", "rejected", "failed"])
async def test_unready_capture_never_enters_instruction_or_edit_plan(native_security_case, state):
    case = native_security_case
    context = await case.bind()
    await case.capture(context)
    if state != "processing":
        async with case.factory() as db:
            row = await db.scalar(select(VaultFileRow))
            row.status = state
            row.security_status = "rejected" if state == "rejected" else "pending"
            await db.commit()
    resolved = await case.inspect(context.id)
    assert resolved.state == state and resolved.revision == 0
    async with case.factory() as db:
        with pytest.raises(HTTPException) as error:
            await admit_instruction(ChatRequest(message="Explain these results.",
                workspace_id=context.workspace_id, conversation_id=context.conversation_id,
                native_contexts=[NativeContextReference(context_id=context.id,
                    expected_revision=1, **case.actor_ref)]), auth=case.actor, session=db)
        assert error.value.status_code == 409
    with pytest.raises(HTTPException) as error:
        await native.plan_edit(
            identifier=context.id, body=native.NativePlanIn(**case.actor_ref, expected_revision=1,
                idempotency_key="not-ready", result=await case.artifact(context)),
            auth=case.actor, session_factory=case.factory)
    assert error.value.status_code == 409


async def test_native_admission_rejects_browser_collection_selection(native_security_case):
    case = native_security_case
    context = await case.ready()
    async with case.factory() as db:
        with pytest.raises(HTTPException) as error:
            await admit_instruction(ChatRequest(message="Explain these results.",
                workspace_id=context.workspace_id, conversation_id=context.conversation_id,
                collection_id="last-browser-collection", native_contexts=[NativeContextReference(
                    context_id=context.id, expected_revision=context.revision, **case.actor_ref)]),
                auth=case.actor, session=db)
    assert error.value.status_code == 422


async def test_native_context_cannot_move_to_another_conversation(native_security_case):
    case = native_security_case
    context = await case.ready()
    async with case.factory() as db:
        db.add(ConversationRow(id="other-conversation", tenant_id=case.actor.tenant_id,
            workspace_id=context.workspace_id, user_id=case.actor.user_id))
        await db.commit()
        with pytest.raises(HTTPException) as error:
            await admit_instruction(ChatRequest(message="Explain these results.",
                workspace_id=context.workspace_id, conversation_id="other-conversation",
                native_contexts=[NativeContextReference(context_id=context.id,
                    expected_revision=context.revision, **case.actor_ref)]), auth=case.actor, session=db)
    assert error.value.status_code == 409


@pytest.mark.parametrize("field,value", [("script", "Office.run(evil)"), ("operation", {"kind": "execute"}),
    ("replacement", "arbitrary client text")])
async def test_change_plan_never_accepts_client_provided_script_or_replacement(native_security_case, field, value):
    case = native_security_case
    with pytest.raises(ValidationError):
        native.NativePlanIn(**case.actor_ref, expected_revision=1, idempotency_key="not-a-script",
            result={"kind": "artifact", "id": "result"}, **{field: value})
    assert not case.state.gets


async def test_duplicate_begin_never_reissues_operation_and_readback_is_idempotent(native_security_case):
    case = native_security_case
    context = await case.ready()
    plan = await case.plan(context)
    begun = await case.begin(context, plan)
    assert begun.state == "applying" and begun.operation["scope"] == "bound_target_only"
    repeated = await case.begin(context, plan)
    assert repeated.state == "uncertain" and repeated.operation is None
    body = native.NativeReadbackIn(**case.actor_ref, expected_revision=context.revision, external_version="v2",
        content=begun.operation["after"])
    waiting = await native.observe_edit(identifier=context.id, edit_id=plan.id, body=body,
        auth=case.actor, session_factory=case.factory)
    assert waiting.state == "uncertain" and waiting.verification == "not_observed"
    await case.ingest_all()
    applied = await native.observe_edit(identifier=context.id, edit_id=plan.id, body=body,
        auth=case.actor, session_factory=case.factory)
    assert applied.state == "applied" and applied.verification == "client_readback_matched"
    assert (await native.observe_edit(identifier=context.id, edit_id=plan.id, body=body,
        auth=case.actor, session_factory=case.factory)) == applied
    assert (await case.inspect(context.id)).revision == context.revision + 1
    async with case.factory() as db:
        assert await db.scalar(select(func.count()).select_from(NativeEditRow)) == 1


@pytest.mark.parametrize("problem", ["revision", "version", "content"])
async def test_compare_before_write_conflict_never_releases_operation(native_security_case, problem):
    case = native_security_case
    context = await case.ready()
    plan = await case.plan(context)
    changes = {"expected_revision": 999} if problem == "revision" else {
        "external_version": "concurrent-edit"} if problem == "version" else {
        "content": native.NativeText(text="Unrelated professional edit must not disappear.")}
    result = await case.begin(context, plan, **changes)
    assert result.state == "conflict" and result.operation is None


async def test_conflicting_readback_cannot_leave_old_target_current(native_security_case):
    case = native_security_case
    context = await case.ready()
    plan = await case.plan(context)
    await case.begin(context, plan)
    readback = native.NativeReadbackIn(**case.actor_ref, expected_revision=context.revision,
        external_version="changed-by-colleague",
        content=native.NativeText(text="A colleague's edit must not be represented by the old snapshot."))
    await native.observe_edit(identifier=context.id, edit_id=plan.id, body=readback,
        auth=case.actor, session_factory=case.factory)
    await case.ingest_all()
    conflict = await native.observe_edit(identifier=context.id, edit_id=plan.id, body=readback,
        auth=case.actor, session_factory=case.factory)
    assert conflict.state == "conflict" and conflict.verification == "client_readback_conflict"
    current = await case.inspect(context.id)
    assert current.state != "ready" or current.revision > context.revision
    async with case.factory() as db:
        with pytest.raises(HTTPException) as error:
            await admit_instruction(ChatRequest(message="Use the target currently open.",
                workspace_id=context.workspace_id, conversation_id=context.conversation_id,
                native_contexts=[NativeContextReference(context_id=context.id,
                    expected_revision=context.revision, **case.actor_ref)]), auth=case.actor, session=db)
        assert error.value.status_code == 409


async def test_result_from_another_conversation_is_not_a_native_write_source(native_security_case):
    case = native_security_case
    context = await case.ready()
    async with case.factory() as db:
        db.add(ConversationRow(id="another-result-conversation", tenant_id=case.actor.tenant_id,
            workspace_id=context.workspace_id, user_id=case.actor.user_id))
        await db.commit()
    reference = await case.artifact(context.model_copy(update={"conversation_id": "another-result-conversation"}))
    with pytest.raises(HTTPException) as error:
        await case.plan(context, result=reference)
    assert error.value.status_code == 404


async def test_late_apply_readback_does_not_overwrite_a_newer_capture(native_security_case):
    case = native_security_case
    context = await case.ready()
    plan = await case.plan(context)
    begun = await case.begin(context, plan)
    await case.capture(context, text="Newer professional edit after the operation was issued.", version="v3")
    await case.ingest_all()
    newer = await case.inspect(context.id)
    assert newer.revision > context.revision and newer.external_version == "v3"
    delayed = native.NativeReadbackIn(**case.actor_ref, expected_revision=context.revision, external_version="v2",
        content=begun.operation["after"])
    try:
        await native.observe_edit(identifier=context.id, edit_id=plan.id, body=delayed,
            auth=case.actor, session_factory=case.factory)
        await case.ingest_all()
        result = await native.observe_edit(identifier=context.id, edit_id=plan.id, body=delayed,
            auth=case.actor, session_factory=case.factory)
        assert result.state in {"conflict", "outdated", "uncertain"}
    except HTTPException as error:
        assert error.status_code == 409
    current = await case.inspect(context.id)
    assert current.revision >= newer.revision and current.external_version == "v3"
    assert current.content_hash == newer.content_hash


async def test_two_planned_changes_cannot_both_issue_apply_payloads(native_security_case):
    case = native_security_case
    context = await case.ready()
    reference = await case.artifact(context)
    first = await case.plan(context, result=reference, key="first-client")
    second = await case.plan(context, result=reference, key="second-client")
    begun = await case.begin(context, first)
    assert begun.state == "applying" and begun.operation is not None
    with pytest.raises(HTTPException) as error:
        await case.begin(context, second)
    assert error.value.status_code == 409
    async with case.factory() as db:
        assert (await db.get(NativeEditRow, second.id)).status == "planned"
    repeated = await case.begin(context, first)
    assert repeated.state == "uncertain" and repeated.operation is None
    with pytest.raises(HTTPException) as error:
        await case.begin(context, second)
    assert error.value.status_code == 409


@pytest.mark.parametrize("after_apply", [False, True])
async def test_identical_content_new_external_version_does_not_replace_input_evidence(native_security_case, after_apply):
    case = native_security_case
    context = await case.ready()
    original_file = context.capture_file_id
    source = native.NativeText(text="Original professional text.")
    reference = await case.artifact(context)
    async with case.factory() as db:
        artifact = await db.get(ArtifactRow, reference.id)
        artifact.metadata_ = {**artifact.metadata_, "_authorization_references": [["vault", original_file]]}
        db.add(MessageRow(id="native-answer-using-input", tenant_id=case.actor.tenant_id,
            conversation_id=context.conversation_id, role="assistant", sequence=1,
            content="The original supplied text remains the evidence basis.", metadata_={"context_receipt": {
                "items": [{"source_file_id": original_file}]}}))
        await db.commit()
    if after_apply:
        plan = await case.plan(context, result=reference)
        issued = await case.begin(context, plan)
        source = native.NativeText.model_validate(issued.operation["after"])
        readback = native.NativeReadbackIn(**case.actor_ref, expected_revision=context.revision,
            external_version="applied-unsaved", content=source)
        await native.observe_edit(identifier=context.id, edit_id=plan.id, body=readback,
            auth=case.actor, session_factory=case.factory)
        await case.ingest_all()
        applied = await native.observe_edit(identifier=context.id, edit_id=plan.id, body=readback,
            auth=case.actor, session_factory=case.factory)
        assert applied.state == "applied"
        context = await case.inspect(context.id)
    async with case.factory() as db:
        file_count = await db.scalar(select(func.count()).select_from(VaultFileRow))
        ingestion_count = await db.scalar(select(func.count()).select_from(PendingIngestionRow))
    saved = await native.capture_context(identifier=context.id,
        body=native.NativeCaptureIn(**case.actor_ref, expected_revision=context.revision,
            external_version="same-content-new-cloud-version", content=source),
        auth=case.actor, session_factory=case.factory)
    assert saved.state == "ready" and saved.revision == context.revision + 1
    assert saved.capture_file_id == context.capture_file_id and saved.content_hash == context.content_hash
    assert saved.external_version == "same-content-new-cloud-version"
    async with case.factory() as db:
        assert await db.scalar(select(func.count()).select_from(VaultFileRow)) == file_count
        assert await db.scalar(select(func.count()).select_from(PendingIngestionRow)) == ingestion_count
        original = await db.get(VaultFileRow, original_file)
        assert original.is_latest and original.status == "ready"
        assert not (await db.get(MessageRow, "native-answer-using-input")).metadata_.get("stale")
        artifact = await db.get(ArtifactRow, reference.id)
        assert artifact.is_latest and not artifact.metadata_.get("stale") and not artifact.metadata_.get("is_stale")


@pytest.mark.parametrize("location", ["heading", "subject", "value"])
@pytest.mark.parametrize("prefix", ["=", "+", "-", "@", "'"])
async def test_formula_like_outbound_table_text_is_blocked_before_planning(native_security_case, location, prefix):
    from cyrenza.cre.tabular import build_tabular_output_context

    case = native_security_case
    context = await native.bind_context(body=native.NativeBindIn(**case.actor_ref, host="excel"),
        auth=case.actor, session_factory=case.factory)
    await native.capture_context(identifier=context.id,
        body=native.NativeCaptureIn(**case.actor_ref, expected_revision=0, external_version="sheet-v1",
            content=native.NativeGrid(values=[["Existing professional data"]])),
        auth=case.actor, session_factory=case.factory)
    await case.ingest_all()
    context = await case.inspect(context.id)
    formula_like = "  " + prefix + "1+1"
    async with case.factory() as db:
        scope = {"tenant_id": case.actor.tenant_id, "workspace_id": context.workspace_id}
        work = ProfessionalWorkRow(id="native-literal-work", **scope, created_by_user_id=case.actor.user_id,
            assignment_type="lease_review", title="Native literal safety", purpose="Inspect professional input")
        db.add(work)
        await db.flush()
        source = await db.get(VaultFileRow, context.capture_file_id)
        db.add(ProfessionalWorkEvidenceRow(id="native-literal-evidence", **scope,
            professional_work_id=work.id, vault_file_id=source.id, vault_file_version=source.version,
            content_hash=source.content_hash, admitted_by_user_id=case.actor.user_id))
        table = TabularTableRow(id="native-literal-table", **scope, professional_work_id=work.id,
            created_by_user_id=case.actor.user_id, owner_user_id=case.actor.user_id,
            title="Current native result", table_kind="flexible", row_subject_type="custom")
        db.add(table)
        await db.flush()
        column = TabularColumnRow(id="native-literal-column", **scope, tabular_id=table.id,
            key="professional_input", label=formula_like if location == "heading" else "Professional input",
            data_type="text", mode="manual", created_by_user_id=case.actor.user_id)
        subject = TabularSubjectRow(id="native-literal-subject", **scope, tabular_id=table.id,
            record_key="work_evidence:native-literal-evidence", label=formula_like if location == "subject" else "Property",
            subject_type="custom", created_by_user_id=case.actor.user_id)
        db.add_all([column, subject])
        await db.flush()
        db.add(TabularCellRow(id="native-literal-cell", **scope, tabular_id=table.id, row_id=subject.id,
            column_id=column.id, value=formula_like if location == "value" else "Recorded input",
            execution_status="completed"))
        db.add(MessageRow(tenant_id=case.actor.tenant_id, conversation_id=context.conversation_id,
            role="assistant", content="The current table is ready.", sequence=1, tool_calls=[{
                "id": "native-literal-result", "name": "tabular", "result_is_error": False,
                "presentation": {"kind": "resource", "title": table.title,
                    "reference": {"kind": "tabular", "id": table.id, "title": table.title}}}]))
        await db.commit()
        assert not (await build_tabular_output_context(db, table))["exceptions"]
    with pytest.raises(HTTPException) as error:
        await case.plan(context, result=native.NativeResultRef(kind="tabular", id=table.id))
    assert error.value.status_code == 409 and "Formula-like text" in error.value.detail
    async with case.factory() as db:
        assert await db.scalar(select(func.count()).select_from(NativeEditRow)) == 0
        assert (await db.get(TabularCellRow, "native-literal-cell")).value == (
            formula_like if location == "value" else "Recorded input")
    assert not case.state.posts and case.model.count() == 0


async def test_captured_professional_correction_is_idempotent_with_provenance(native_correction_case):
    environment = native_correction_case
    case = environment.case
    corrected = environment.applied.model_copy(deep=True)
    corrected.values[1][1] = 115000
    current = await environment.capture(corrected)
    first = await environment.correct(current)
    assert first.changed_cell_ids == ["cell-actual"] and first.basis == "professional_input"
    async with case.factory() as db:
        cell = await db.get(TabularCellRow, "cell-actual")
        assert cell.value == 115000 and cell.revision_number == 1
        support = next(item for item in cell.provenance_sources if item["source_type"] == "professional_correction")
        assert support["vault_file_id"] == current.capture_file_id
        assert support["input_authority"] == "authenticated_professional_input"
        assert support["native_context_id"] == current.id
        derived = await db.get(TabularCellRow, "cell-variance")
        assert derived.is_stale and derived.value == 25000
        assert await db.scalar(select(func.count()).select_from(TabularCellRevisionRow)) == 1
        assert await db.scalar(select(func.count()).select_from(ProfessionalWorkEvidenceRow)
            .where(ProfessionalWorkEvidenceRow.vault_file_id == current.capture_file_id,
                ProfessionalWorkEvidenceRow.role == "supporting")) == 1
    assert await environment.correct(current) == first
    async with case.factory() as db:
        assert (await db.get(TabularCellRow, "cell-actual")).revision_number == 1
        assert await db.scalar(select(func.count()).select_from(TabularCellRevisionRow)) == 1
    with pytest.raises(HTTPException) as error:
        await environment.correct(current, reason="A different instruction is not the same correction.")
    assert error.value.status_code == 409


async def test_repeated_correction_does_not_bypass_revoked_supporting_evidence(native_correction_case):
    from datetime import UTC, datetime

    environment = native_correction_case
    case = environment.case
    corrected = environment.applied.model_copy(deep=True)
    corrected.values[1][1] = 115000
    current = await environment.capture(corrected)
    await environment.correct(current)
    async with case.factory() as db:
        (await db.get(VaultFileRow, current.capture_file_id)).deleted_at = datetime.now(UTC)
        await db.commit()
    with pytest.raises(HTTPException) as error:
        await environment.correct(current)
    assert error.value.status_code in {403, 404}
    async with case.factory() as db:
        assert (await db.get(TabularCellRow, "cell-actual")).value == 115000
        assert (await db.get(TabularCellRow, "cell-actual")).revision_number == 1
        assert await db.scalar(select(func.count()).select_from(TabularCellRevisionRow)) == 1


@pytest.mark.parametrize("native_correction_case", ["optional_text"], indirect=True)
async def test_missing_optional_text_can_receive_a_declared_text_correction(native_correction_case):
    environment = native_correction_case
    changed = environment.applied.model_copy(deep=True)
    assert changed.values[1][4] is None
    changed.values[1][4] = "The professional supplied this explicit comment."
    current = await environment.capture(changed)
    receipt = await environment.correct(current)
    assert receipt.changed_cell_ids == ["cell-optional-comment"]
    async with environment.case.factory() as db:
        cell = await db.get(TabularCellRow, "cell-optional-comment")
        assert cell.value == changed.values[1][4] and cell.revision_number == 1
        assert next(item for item in cell.provenance_sources if item["source_type"] == "professional_correction")[
            "input_authority"] == "authenticated_professional_input"


@pytest.mark.parametrize("action", ["plan", "begin", "correction"])
async def test_running_table_with_completed_old_cells_cannot_be_written_or_corrected(native_correction_case, action):
    environment = native_correction_case
    case = environment.case
    current = environment.context
    planned = None
    if action == "begin":
        planned = await case.plan(current, result=native.NativeResultRef(kind="tabular", id="correction-table"),
            key="after-success-new-operation")
    elif action == "correction":
        content = environment.applied.model_copy(deep=True)
        content.values[1][1] = 115000
        current = await environment.capture(content)
    async with case.factory() as db:
        table = await db.get(TabularTableRow, "correction-table")
        table.status = "running"
        assert (await db.get(TabularCellRow, "cell-actual")).execution_status == "completed"
        await db.commit()
    with pytest.raises(HTTPException) as error:
        if action == "plan":
            await case.plan(current, result=native.NativeResultRef(kind="tabular", id="correction-table"),
                key="table-now-running")
        elif action == "begin":
            await case.begin(current, planned, content=environment.applied)
        else:
            await environment.correct(current)
    assert error.value.status_code == 409
    async with case.factory() as db:
        assert (await db.get(TabularCellRow, "cell-actual")).value == 125000
        assert await db.scalar(select(func.count()).select_from(TabularCellRevisionRow)) == 0
        if planned:
            assert (await db.get(NativeEditRow, planned.id)).status == "planned"


@pytest.mark.parametrize("rows,columns", [(1, 1), (1, 4), (2, 3)])
async def test_native_begin_never_implicitly_resizes_the_bound_range(native_correction_case, rows, columns):
    environment = native_correction_case
    case = environment.case
    smaller = native.NativeGrid(values=[[None] * columns for _ in range(rows)])
    current = await environment.capture(smaller)
    planned = await case.plan(current,
        result=native.NativeResultRef(kind="tabular", id="correction-table"), key="different-range-shape")
    result = await case.begin(current, planned, content=smaller)
    assert result.state == "conflict" and result.operation is None
    async with case.factory() as db:
        assert (await db.get(NativeEditRow, planned.id)).status == "conflict"
        assert (await db.get(TabularCellRow, "cell-actual")).value == 125000
        assert await db.scalar(select(func.count()).select_from(TabularCellRevisionRow)) == 0


@pytest.mark.parametrize("problem", ["heading", "subject", "added_row", "formulas", "derived", "numeric_type", "boolean"])
async def test_native_correction_rejects_structural_derived_or_type_changes(native_correction_case, problem):
    environment = native_correction_case
    changed = environment.applied.model_copy(deep=True)
    if problem == "heading":
        changed.values[0][1] = "A different professional question"
    elif problem == "subject":
        changed.values[1][0] = "A different subject"
    elif problem == "added_row":
        changed.values.append(["Another subject", 10, 20, -10])
        changed.formulas.append(["", "", "", ""])
    elif problem == "formulas":
        changed.formulas[1][1] = "=115000"
        changed.values[1][1] = 115000
    elif problem == "derived":
        changed.values[1][3] = 15000
    else:
        changed.values[1][1] = True if problem == "boolean" else "115000"
    current = await environment.capture(changed)
    with pytest.raises(HTTPException) as error:
        await environment.correct(current)
    assert error.value.status_code == (422 if problem in {"numeric_type", "boolean"} else 409)
    async with environment.case.factory() as db:
        assert (await db.get(TabularCellRow, "cell-actual")).value == 125000
        assert (await db.get(TabularCellRow, "cell-variance")).value == 25000
        assert await db.scalar(select(func.count()).select_from(TabularCellRevisionRow)) == 0


@pytest.mark.parametrize("problem", ["stale_cell", "table_version", "wrong_edit", "wrong_revision", "processing", "rejected", "revoked"])
async def test_native_correction_rechecks_current_authority_and_basis(native_correction_case, problem):
    environment = native_correction_case
    case = environment.case
    changed = environment.applied.model_copy(deep=True)
    changed.values[1][1] = 115000
    current = await environment.capture(changed, ready=problem not in {"processing", "rejected"})
    if problem not in {"processing", "wrong_edit", "wrong_revision"}:
        async with case.factory() as db:
            if problem == "stale_cell":
                (await db.get(TabularCellRow, "cell-actual")).is_stale = True
            elif problem == "table_version":
                (await db.get(TabularTableRow, "correction-table")).version += 1
            elif problem == "rejected":
                context = await db.get(NativeContextRow, current.id)
                capture = await db.get(VaultFileRow, context.metadata_["pending_capture"]["file_id"])
                capture.status, capture.security_status = "rejected", "rejected"
            elif problem == "revoked":
                (await db.get(ConnectorConfigRow, "mail-connection")).is_active = False
            await db.commit()
    changes = {"applied_edit_id": "not-this-applied-edit"} if problem == "wrong_edit" else {
        "expected_revision": current.revision + 1} if problem == "wrong_revision" else {}
    with pytest.raises(HTTPException) as error:
        await environment.correct(current, **changes)
    assert error.value.status_code in ({403, 404} if problem == "revoked" else {404} if problem == "wrong_edit" else {409})
    async with case.factory() as db:
        assert (await db.get(TabularCellRow, "cell-actual")).value == 125000
        assert await db.scalar(select(func.count()).select_from(TabularCellRevisionRow)) == 0


@pytest.mark.parametrize("pending_state", ["processing", "rejected", "failed"])
async def test_newer_unready_snapshot_blocks_a_previously_planned_operation(native_security_case, pending_state):
    case = native_security_case
    context = await case.ready()
    plan = await case.plan(context)
    await case.capture(context, text="A newer unverified target.", version="v2")
    if pending_state != "processing":
        async with case.factory() as db:
            row = await db.scalar(select(NativeContextRow).where(NativeContextRow.id == context.id))
            capture = await db.get(VaultFileRow, row.metadata_["pending_capture"]["file_id"])
            capture.status = pending_state
            capture.security_status = "rejected" if pending_state == "rejected" else "pending"
            await db.commit()
    assert (await case.inspect(context.id)).state == pending_state
    with pytest.raises(HTTPException) as error:
        await case.begin(context, plan)
    assert error.value.status_code == 409
