"""A checked table reaches a real working draft without invented acceptance.

This tests the production handoff, not model extraction or customer validation.
The table is controlled input; arithmetic, source admission, rendering, access
and retained output claims use the actual services.
"""

import hashlib
import io
from unittest.mock import AsyncMock

import pytest
from docx import Document
from sqlalchemy import select

from cyrenza.cre.tabular import build_tabular_output_context, execute_calculation, validate_cell_result
from cyrenza.models import (
    ArtifactProvenanceRow,
    ArtifactRow,
    ConversationRow,
    TabularCellRow,
    TabularColumnRow,
    TabularSubjectRow,
    TabularTableRow,
    VaultFileRow,
)
from cyrenza.tools.base import ToolContext
from cyrenza.tools.professional_production import ProfessionalProductionTool
from tests.production_ownership import own_production


@pytest.fixture
async def checked_lender_table(test_client, tmp_path, monkeypatch, request):
    from cyrenza.config import get_settings
    from cyrenza.cre.document_structure import create_or_replace_structure
    from cyrenza.cre.work_authority import admit_evidence
    from cyrenza.vault.storage import store_artifact

    monkeypatch.setattr(get_settings(), "storage_backend", "local")
    monkeypatch.setattr(get_settings(), "local_storage_path", str(tmp_path))
    monkeypatch.setattr("cyrenza.tools.artifact_preview.generate_preview", AsyncMock(return_value=None))
    monkeypatch.setattr("cyrenza.tools.create_artifact._should_run_synthesis", lambda _args: False)
    factory = test_client._transport.app.state.session_factory_test
    common = {"tenant_id":"test-tenant-456", "workspace_id":"test-ws-001"}
    async with factory() as session:
        session.add(ConversationRow(id="lender-draft-conversation", **common, user_id="test-user-123"))
        table = TabularTableRow(id="lender-draft-table", **common, title="Fixed-rate lender comparison",
                                row_subject_type="lender", status="needs_review",
                                created_by_user_id="test-user-123", owner_user_id="test-user-123")
        work = own_production(session, table)
        session.add(table)
        principal = TabularColumnRow(id="principal-column", **common, tabular_id=table.id, key="principal",
                                     label="Principal", mode="extraction", data_type="money", is_required=True,
                                     format_config={"currency":"USD"}, created_by_user_id="test-user-123")
        rate = TabularColumnRow(id="rate-column", **common, tabular_id=table.id, key="rate", label="Fixed annual rate",
                                mode="extraction", data_type="percent", position=1, is_required=True,
                                created_by_user_id="test-user-123")
        annual = TabularColumnRow(id="annual-column", **common, tabular_id=table.id, key="annual_interest",
                                  label="Annual interest before fees", mode="deterministic_calculation", data_type="money",
                                  position=2, is_required=True, format_config={"currency":"USD", "ranking":"lower"},
                                  dependency_column_ids=[principal.id, rate.id],
                                  calculation={"operation":"multiply", "operands":[{"column_id":principal.id}, {"column_id":rate.id}]},
                                  created_by_user_id="test-user-123")
        session.add_all([principal, rate, annual])
        for position, (name, percentage) in enumerate((("Bank A", 0.06), ("Bank B", 0.065))):
            text = f"Lender: {name}\nPrincipal: USD 1,000,000\nFixed annual interest: {percentage * 100:g}%"
            data, extension, extraction = text.encode(), "txt", {"text": text, "pages": [{"page": 1, "text": text}]}
            if getattr(request, "param", None) == "pdf":
                import pymupdf

                from cyrenza.vault.malware import scan_vault_bytes
                from cyrenza.vault.parser_boundary import extract_quality_bytes_isolated

                with pymupdf.open() as pdf:
                    page = pdf.new_page()
                    page.insert_text((50, 60), text)
                    pdf.xref_set_key(pdf.pdf_catalog(), "OpenAction", f"[{page.xref} 0 R /Fit]")
                    data, extension = pdf.tobytes(), "pdf"
                scan = await scan_vault_bytes(data, "pdf")
                assert "structural-pdf-v3" in scan.engine
                extraction = await extract_quality_bytes_isolated(data, "pdf")
                text = extraction["text"]
                assert "Principal: USD 1,000,000" in text
            path, _ = await store_artifact(f"controlled-source-{position}", f"{name}.{extension}", data, common["tenant_id"])
            source = VaultFileRow(id=f"lender-source-{position}", **common, owner_id="test-user-123",
                                  filename=f"{name}.{extension}", document_type=extension, status="ready", security_status="clean",
                                  storage_path=path, size_bytes=len(data),
                                  content_hash=hashlib.sha256(data).hexdigest())
            row = TabularSubjectRow(id=f"lender-row-{position}", **common, tabular_id=table.id, record_key=name,
                                    label=name, subject_type="lender", position=position, created_by_user_id="test-user-123")
            session.add_all([source, row])
            await session.flush()
            await create_or_replace_structure(session, file_row=source, extraction=extraction)
            evidence = await admit_evidence(session, work=work, user_id="test-user-123", caller_role="user",
                                            vault_file_id=source.id, role="primary", reason="Controlled comparison source")
            row.record_key = f"work_evidence:{evidence.id}"
            table.context_sources = [*(table.context_sources or []), {
                "source_type":"vault", "source_id":source.id, "row_id":row.id,
                "detail":{"work_evidence_id":evidence.id, "file_id":source.id},
            }]
            for column, value, quote in ((principal, 1000000, "Principal: USD 1,000,000"),
                                          (rate, percentage, f"Fixed annual interest: {percentage * 100:g}%")):
                checked = validate_cell_result(column, {"value":value, "sources":[{"source_key":source.id, "quoted_text":quote}]},
                                               [{"source_key":source.id, "content":text}])
                session.add(TabularCellRow(id=f"{row.id}-{column.key}", **common, tabular_id=table.id, row_id=row.id,
                                          column_id=column.id, value=checked["value"], execution_status="completed",
                                          provenance_sources=[{"vault_file_id":source.id, "filename":source.filename,
                                                               "quoted_text":quote, "source_hash":source.content_hash, "source_locator":{"page":1}}]))
            session.add(TabularCellRow(id=f"{row.id}-annual", **common, tabular_id=table.id, row_id=row.id,
                                      column_id=annual.id, execution_status="completed",
                                      value=execute_calculation(annual.calculation, {principal.id:1000000, rate.id:percentage})))
        await session.commit()
        snapshot = await build_tabular_output_context(session, table)
        assert not snapshot["exceptions"], snapshot["exceptions"]
    return factory, tmp_path


@pytest.mark.asyncio
@pytest.mark.parametrize('condition', ['current', 'legacy', 'corrupt', 'revoked'])
async def test_production_and_saved_read_use_the_actual_retained_document_text(checked_lender_table, condition):
    from datetime import UTC, datetime

    from cyrenza.auth.middleware import AuthContext
    from cyrenza.pipeline._chat_reviewer import review_basis
    from cyrenza.pipeline._tool_execution import _model_tool_result_content

    factory, _ = checked_lender_table
    async with factory() as db:
        ctx = ToolContext(tenant_id='test-tenant-456', workspace_id='test-ws-001', user_id='test-user-123',
            conversation_id='lender-draft-conversation', message_id='document-body-creation', db=db, redis=AsyncMock())
        produced = await ProfessionalProductionTool().safe_execute({'instruction': 'Produce the sourced comparison.',
            'title': 'Comparison', 'format': 'docx', 'tabular_ids': ['lender-draft-table'],
            'findings': {'key_metrics': [{'name': 'UNRENDERED PROPOSAL TEXT', 'value': 'Unverified suggestion'}]}}, ctx)
        assert not produced.is_error, produced.error_message
        body = produced.data['document_basis']
        assert body['contents_read'] and not body['free_form_findings_rendered']
        assert hashlib.sha256(body['content'].encode()).hexdigest() == body['content_sha256']
        assert 'USD 60,000.00' in body['content'] and 'UNRENDERED PROPOSAL TEXT' not in body['content']
        assert 'UNRENDERED PROPOSAL TEXT' not in _model_tool_result_content(produced, 'professional_production')
        artifact = await db.get(ArtifactRow, produced.data['artifact_id'])
        if condition in {'legacy', 'corrupt'}:
            manifest = dict(artifact.metadata_['tabular_document'])
            if condition == 'legacy':
                manifest.pop('rendered_text')
            else:
                manifest['rendered_text'] += ' fabricated content'
            artifact.metadata_ = {**artifact.metadata_, 'tabular_document': manifest}
        if condition == 'revoked':
            (await db.get(VaultFileRow, 'lender-source-0')).deleted_at = datetime.now(UTC)
        await db.commit()
        read = await ProfessionalProductionTool().safe_execute({'instruction': 'Inspect the saved file.',
            'document_id': artifact.id}, ctx)
        if condition in {'corrupt', 'revoked'}:
            assert read.is_error and not read.data
        else:
            assert not read.is_error, read.error_message
            assert read.data['document_basis']['contents_read'] is (condition == 'current')
            basis = await review_basis(messages=[], calls=[{'name': 'professional_production',
                'result_is_error': False, 'result_content': read.to_content_string()}], tabular_ids=set(),
                db=db, auth=AuthContext(tenant_id=ctx.tenant_id, user_id=ctx.user_id),
                conversation_id=ctx.conversation_id, message_id='later-document-read')
            document = next(item for item in basis['saved_documents'] if item['artifact_id'] == artifact.id)
            assert document['from_current_turn'] is False
            assert document['document_basis']['contents_read'] is (condition == 'current')


@pytest.mark.asyncio
async def test_followup_recommendations_do_not_turn_a_comparison_into_an_option_ranking(checked_lender_table):
    factory, storage = checked_lender_table
    async with factory() as session:
        ctx = ToolContext(tenant_id='test-tenant-456', workspace_id='test-ws-001', user_id='test-user-123',
            conversation_id='lender-draft-conversation', db=session, redis=AsyncMock(), tenant_role='user',
            user_instruction='Compare the supplied sources and report supported differences. Do not recommend an option.')
        args = {'instruction': 'Prepare the comparison.', 'title': 'Comparison', 'format': 'docx',
            'tabular_ids': ['lender-draft-table']}
        rejected = await ProfessionalProductionTool().safe_execute({**args,
            'findings': {'recommendations': [{'action': 'Investigate a discrepancy', 'rationale': 'Choose Bank B.'}]}}, ctx)
        assert rejected.is_error and rejected.effect_not_started
        assert (await session.scalars(select(ArtifactRow))).all() == []
        result = await ProfessionalProductionTool().safe_execute(args, ctx)
        assert not result.is_error, result.error_message
        artifact = await session.get(ArtifactRow, result.data['artifact_id'])
        assert artifact.metadata_['tabular_document']['kind'] == 'comparison'
        text = '\n'.join(paragraph.text for paragraph in Document(io.BytesIO((storage / artifact.storage_path).read_bytes())).paragraphs)
        assert 'leading position' not in text and 'USD 60,000.00' in text


@pytest.mark.asyncio
@pytest.mark.parametrize('revoked', [False, True])
async def test_queued_result_settlement_reads_current_cells_and_rechecks_access(checked_lender_table, monkeypatch, revoked):
    from datetime import UTC, datetime

    from fastapi import HTTPException

    from cyrenza.models import TabularRunRow
    from cyrenza.pipeline._tool_execution import _settle_tabular_result
    from cyrenza.tools.base import ToolResult

    factory, _ = checked_lender_table
    async with factory() as session:
        session.add(TabularRunRow(id='settlement-run', tenant_id='test-tenant-456', workspace_id='test-ws-001',
            tabular_id='lender-draft-table', idempotency_key='settlement', status='running', created_by_user_id='test-user-123'))
        cell = await session.get(TabularCellRow, 'lender-row-0-principal')
        cell.value, cell.execution_status = None, 'running'
        await session.commit()
    async def complete_worker(_seconds):
        async with factory() as worker:
            (await worker.get(TabularRunRow, 'settlement-run')).status = 'completed'
            cell = await worker.get(TabularCellRow, 'lender-row-0-principal')
            cell.value, cell.execution_status = 1000000, 'completed'
            if revoked:
                (await worker.get(VaultFileRow, 'lender-source-0')).deleted_at = datetime.now(UTC)
            await worker.commit()
    monkeypatch.setattr('asyncio.sleep', complete_worker)
    async with factory() as session:
        cached = await session.get(TabularCellRow, 'lender-row-0-principal')
        assert cached.value is None and cached.execution_status == 'running'
        ctx = ToolContext(tenant_id='test-tenant-456', workspace_id='test-ws-001', user_id='test-user-123',
            db=session, redis=AsyncMock(), tenant_role='user', enforce_authorization=True)
        queued = ToolResult.success({'tabular_id': 'lender-draft-table',
            'execution': {'run_id': 'settlement-run', 'status': 'queued', 'durable': True}})
        if revoked:
            with pytest.raises(HTTPException):
                await _settle_tabular_result(queued, ctx)
        else:
            result = await _settle_tabular_result(queued, ctx)
            assert not result.is_error, result.error_message
            assert result.data['execution']['status'] == 'completed'
            current = next(cell for cell in result.data['cells'] if cell['cell_id'] == cached.id)
            assert current['value'] == 1000000 and current['execution_status'] == 'completed'
            assert cached.value == 1000000


@pytest.mark.asyncio
@pytest.mark.parametrize("checked_lender_table", ["pdf"], indirect=True)
async def test_pdf_sources_firm_standard_and_assistant_document_use_one_retained_basis(checked_lender_table):
    """Real PDF scan/parser and production; extraction choices are controlled.

    This is not a live model-selection or professionally adjudicated test.
    """
    from cyrenza.cre.firm_policy import activate_policy_version
    from cyrenza.models import DealRow, FirmPolicyRuleRow, FirmPolicySetRow, FirmPolicyVersionRow, ProfessionalWorkRow
    from cyrenza.pipeline.context import _fetch_firm_intelligence_context

    factory, storage = checked_lender_table
    common = {"tenant_id": "test-tenant-456", "workspace_id": "test-ws-001"}
    async with factory() as db:
        table = await db.get(TabularTableRow, "lender-draft-table")
        work = await db.get(ProfessionalWorkRow, table.professional_work_id)
        deal = DealRow(id="controlled-financing", **common, name="Controlled financing",
            deal_type="debt_placement", created_by_user_id="test-user-123")
        db.add(deal)
        table.deal_id = deal.id
        work.deal_context_id = deal.id
        column = await db.get(TabularColumnRow, "annual-column")
        column.format_config = {**column.format_config, "firm_policy_path": "financing.annual_interest"}
        policy = FirmPolicySetRow(id="demo-policy", **common, name="Controlled financing cost limit", created_by_user_id="test-user-123")
        version = FirmPolicyVersionRow(id="demo-policy-v1", **common, policy_set_id=policy.id,
            version=1, status="draft", scope={"deal_types": ["debt_placement"]}, created_by_user_id="test-user-123")
        rule = FirmPolicyRuleRow(id="demo-limit-v1", **common, policy_version_id=version.id, rule_code="COST_LIMIT",
            category="credit", rule_type="threshold", severity="blocking", title="Annual interest limit",
            description="For this controlled test, annual interest must not exceed USD 62,000.",
            definition={"path": "financing.annual_interest", "operator": "lte", "value": 62000},
            failure_message="Annual interest exceeds the approved limit.")
        db.add_all([policy, version, rule])
        await db.commit()
        context = await _fetch_firm_intelligence_context(**common, query="Compare financing", deal_id=deal.id, db=db)
        assert not context.fragments  # A draft is not institutional authority.
        await activate_policy_version(db, version=version, user_id="test-user-123")
        await db.commit()
        ctx = ToolContext(**common, user_id="test-user-123", deal_id=deal.id,
            conversation_id="lender-draft-conversation", message_id="controlled-standards-result",
            db=db, redis=AsyncMock(), tenant_role="user")
        instruction = {"instruction": "Produce a financing comparison for review.", "title": "Controlled financing",
            "format": "docx", "tabular_ids": [table.id]}
        denied = await ProfessionalProductionTool().safe_execute(instruction, ctx)
        assert denied.is_error and "approved limit" in denied.error_message
        assert (await db.scalars(select(ArtifactRow))).all() == []
        revised = FirmPolicyVersionRow(id="demo-policy-v2", **common, policy_set_id=policy.id,
            version=2, status="draft", scope={"deal_types": ["debt_placement"]}, created_by_user_id="test-user-123")
        db.add_all([revised, FirmPolicyRuleRow(id="demo-limit-v2", **common, policy_version_id=revised.id,
            rule_code="COST_LIMIT", category="credit", rule_type="threshold", severity="blocking", title="Annual interest limit",
            description="For this controlled test, annual interest must not exceed USD 70,000.",
            definition={"path": "financing.annual_interest", "operator": "lte", "value": 70000},
            failure_message="Annual interest exceeds the approved limit.")])
        await db.flush()
        await activate_policy_version(db, version=revised, user_id="test-user-123")
        await db.commit()
        context = await _fetch_firm_intelligence_context(**common, query="Compare financing", deal_id=deal.id, db=db)
        assert [item.provenance.source_id for item in context.fragments] == [revised.id]
        result = await ProfessionalProductionTool().safe_execute(instruction, ctx)
        assert not result.is_error, result.error_message
        artifact = await db.get(ArtifactRow, result.data["artifact_id"])
        manifest = artifact.metadata_["tabular_document"]
        assert {check["policy_version_id"] for check in manifest["firm_standard_evaluations"]} == {revised.id}
        assert all(check["status"] == "passed" for check in manifest["firm_standard_evaluations"])
        data = (storage / artifact.storage_path).read_bytes()
        text = "\n".join(paragraph.text for paragraph in Document(io.BytesIO(data)).paragraphs)
        assert "Bank A.pdf" in text and "USD 60,000.00" in text and "USD 65,000.00" in text
        assert "Firm Standards applied" in text and "version 2" in text
        assert not manifest["human_decision"] and table.accepted_at is None


@pytest.mark.asyncio
async def test_run_retains_human_scope_without_exposing_it_as_table_activity(checked_lender_table, monkeypatch):
    from cyrenza.cre.tabular import bind_run_instruction, execute_run
    from cyrenza.models import TabularRunEventRow, TabularRunRow, UserRow
    from cyrenza.routers.cre_tabular import _tabular_activity
    from cyrenza.tools.tabular import TabularTool

    factory, _ = checked_lender_table
    monkeypatch.setattr('cyrenza.tools.tabular.schedule_tabular_run', lambda *_: None)
    original = 'Use only the supplied proposals as of 2008-09-30. Internal private instruction.'
    revised = 'Change the comparison date to 2008-10-31, using the same evidence limitations.'
    follow_up = 'Use the corrected fee evidence; retain the revised comparison date.'
    instructions = (original, revised, follow_up)
    scopes = []

    async def extracted(column, row, sources, dependencies, **kwargs):
        scopes.append(kwargs['assignment_scope'])
        value, quote = (1000000, 'Principal: USD 1,000,000') if column.key == 'principal' else (
            (0.06, 'Fixed annual interest: 6%') if row.label == 'Bank A' else
            (0.065, 'Fixed annual interest: 6.5%'))
        return {'value': value, 'sources': [{'source_key': sources[0]['source_key'], 'quoted_text': quote}]}

    monkeypatch.setattr('cyrenza.cre.tabular._execute_default_cell_batch', extracted)
    async with factory() as db:
        table = await db.get(TabularTableRow, 'lender-draft-table')
        ctx = ToolContext(tenant_id='test-tenant-456', workspace_id='test-ws-001', user_id='test-user-123',
            tenant_role='user', db=db, redis=AsyncMock(), professional_work_id=table.professional_work_id,
            user_instruction=original)
        for index, instruction in enumerate(instructions):
            ctx.user_instruction = instruction
            result = await TabularTool().safe_execute({'action': 'run', 'tabular_id': table.id,
                'idempotency_key': f'human-scope-{index}'}, ctx)
            assert not result.is_error, result.error_message
            run_id = result.data['run_id']
            event = await db.scalar(select(TabularRunEventRow).where(
                TabularRunEventRow.run_id == run_id, TabularRunEventRow.event_type == 'instruction_scope'))
            assert event is not None
            assert event.payload == {'instructions': list(instructions[:index + 1])}
            # An idempotent retry cannot rewrite the accepted scope.
            ctx.user_instruction = 'Different text must not replace the queued instruction.'
            await TabularTool().safe_execute({'action': 'run', 'tabular_id': table.id,
                'idempotency_key': f'human-scope-{index}'}, ctx)
            await db.refresh(event)
            assert event.payload['instructions'][-1] == instruction
            run = await execute_run(db, run_id)
            assert run.status == 'completed', run.error
            assert all(previous in scopes[-1] for previous in instructions[:index + 1])
        db.add(UserRow(id='other-scope-actor', tenant_id='test-tenant-456', email='other@example.test'))
        await db.flush()
        other_run = TabularRunRow(tenant_id='test-tenant-456', workspace_id='test-ws-001', tabular_id=table.id,
            idempotency_key='other-actor-scope', created_by_user_id='other-scope-actor')
        db.add(other_run)
        await db.flush()
        await bind_run_instruction(db, other_run, 'A different professional instruction.')
        other_scope = await db.scalar(select(TabularRunEventRow).where(
            TabularRunEventRow.run_id == other_run.id))
        assert other_scope.payload == {'instructions': ['A different professional instruction.']}
        activity = await _tabular_activity(db, review=table, offset=0, limit=100)
        assert 'Internal private instruction' not in str(activity)
        assert 'instruction_scope' not in str(activity)


@pytest.mark.asyncio
async def test_collective_coverage_never_supplies_another_subjects_financial_inputs(checked_lender_table):
    from cyrenza.cre.tabular import execute_run, mark_dependents_stale
    from cyrenza.models import TabularRunRow

    factory, _ = checked_lender_table
    async with factory() as db:
        table = await db.get(TabularTableRow, 'lender-draft-table')
        principal = await db.get(TabularColumnRow, 'principal-column')
        principal.format_config = {**principal.format_config, 'required_scope': 'at_least_one', 'ranking': 'lower'}
        unknown = await db.get(TabularCellRow, 'lender-row-1-principal')
        unknown.value = None
        unknown.provenance_sources = []
        await db.commit()
        snapshot = await build_tabular_output_context(db, table)
        assert snapshot['rankings'][principal.key] == []
        ctx = ToolContext(tenant_id=table.tenant_id, workspace_id=table.workspace_id, user_id='test-user-123',
            tenant_role='user', db=db, redis=AsyncMock(), conversation_id='lender-draft-conversation',
            message_id='unknown-comparison-input')
        ranked = await ProfessionalProductionTool().safe_execute({'instruction': 'Compare both options.',
            'title': 'Incomplete comparison', 'format': 'docx', 'tabular_ids': [table.id],
            'ranking': {'tabular_id': table.id, 'column_key': principal.key}}, ctx)
        assert ranked.is_error and 'Every selected subject' in ranked.error_message
        await mark_dependents_stale(db, tabular_id=table.id, source_column_id=principal.id, row_id=unknown.row_id)
        run = TabularRunRow(tenant_id=table.tenant_id, workspace_id=table.workspace_id,
            tabular_id=table.id, idempotency_key='unknown-per-subject-calculation',
            target_column_ids=['annual-column'], created_by_user_id='test-user-123')
        db.add(run)
        await db.commit()
        result = await execute_run(db, run.id)
        assert result.failed_cells == 1
        annual = await db.get(TabularCellRow, 'lender-row-1-annual', populate_existing=True)
        assert annual.value == 65000 and annual.is_stale and annual.execution_status == 'failed'
        assert unknown.value is None


@pytest.mark.asyncio
async def test_evidence_requirement_can_be_satisfied_by_one_source_without_filling_other_rows(checked_lender_table):
    factory, _ = checked_lender_table
    async with factory() as db:
        table = await db.get(TabularTableRow, 'lender-draft-table')
        question = TabularColumnRow(id='one-evidence-identity', tenant_id=table.tenant_id,
            workspace_id=table.workspace_id, tabular_id=table.id, key='evidence_identity',
            label='Named evidence issuer', mode='extraction', data_type='text', position=3,
            is_required=True, format_config={'required_scope': 'at_least_one'}, created_by_user_id='test-user-123')
        db.add(question)
        source = await db.get(VaultFileRow, 'lender-source-0')
        for index in range(2):
            db.add(TabularCellRow(tenant_id=table.tenant_id, workspace_id=table.workspace_id,
                tabular_id=table.id, row_id=f'lender-row-{index}', column_id=question.id,
                value='Bank A' if index == 0 else None, execution_status='completed',
                provenance_sources=[{'source_type': 'vault', 'source_id': source.id, 'vault_file_id': source.id,
                    'vault_file_version': 1, 'filename': source.filename, 'source_hash': source.content_hash,
                    'quoted_text': 'Lender: Bank A', 'source_locator': {'page': 1}}] if index == 0 else []))
        await db.commit()
        snapshot = await build_tabular_output_context(db, table)
        assert not snapshot['exceptions'], snapshot['exceptions']
        assert snapshot['rows'][1]['values']['evidence_identity'] is None
        ctx = ToolContext(tenant_id=table.tenant_id, workspace_id=table.workspace_id, user_id='test-user-123',
            tenant_role='user', db=db, redis=AsyncMock(), conversation_id='lender-draft-conversation',
            message_id='required-evidence-coverage')
        result = await ProfessionalProductionTool().safe_execute({'instruction': 'Produce the sourced comparison.',
            'title': 'Evidence comparison', 'format': 'docx', 'tabular_ids': [table.id]}, ctx)
        assert not result.is_error, result.error_message
        first = await db.scalar(select(TabularCellRow).where(TabularCellRow.column_id == question.id,
            TabularCellRow.row_id == 'lender-row-0'))
        first.is_stale = True
        await db.commit()
        snapshot = await build_tabular_output_context(db, table)
        assert any(issue['type'] == 'missing_required_value' for issue in snapshot['exceptions'])


@pytest.mark.asyncio
@pytest.mark.parametrize('answer_type', ['text', 'date'])
async def test_engine_derives_method_requirements_without_reextracting_report_facts(checked_lender_table, answer_type):
    factory, _ = checked_lender_table
    async with factory() as db:
        table = await db.get(TabularTableRow, 'lender-draft-table')
        question = TabularColumnRow(id='coverage-plan-text', tenant_id=table.tenant_id,
            workspace_id=table.workspace_id, tabular_id=table.id, key='shared_identity',
            label='Shared identity', mode='extraction', data_type=answer_type, position=3,
            instruction='Establish the shared identity from the selected source.',
            is_required=True, created_by_user_id='test-user-123')
        db.add(question)
        for index in range(2):
            db.add(TabularCellRow(tenant_id=table.tenant_id, workspace_id=table.workspace_id,
                tabular_id=table.id, row_id=f'lender-row-{index}', column_id=question.id,
                value=('Named issuer' if answer_type == 'text' else '2030-01-01') if index == 0 else None, execution_status='completed',
                provenance_sources=[{'source_type': 'vault', 'vault_file_id': 'lender-source-0',
                    'vault_file_version': 1, 'source_hash': 'a' * 64, 'quoted_text': 'Named issuer'}] if index == 0 else []))
        await db.commit()
        ctx = ToolContext(tenant_id=table.tenant_id, workspace_id=table.workspace_id, user_id='test-user-123',
            tenant_role='user', db=db, redis=AsyncMock(), conversation_id='lender-draft-conversation',
            message_id='repairable-text-coverage')
        args = {'instruction': 'Produce the comparison.', 'title': 'Coverage test',
            'format': 'docx', 'tabular_ids': [table.id]}
        from cyrenza.tools.review_tools import TabularAssistantTool

        before = {cell.id: (cell.value, cell.revision_number, cell.execution_status) for cell in
                  (await db.scalars(select(TabularCellRow).where(TabularCellRow.tabular_id == table.id))).all()}
        changed, error = await TabularAssistantTool()._synchronize_method_requirements(table.id, ctx)
        assert changed and error is None, error.error_message if error else None
        assert not question.is_required and not question.format_config
        assert {cell.id: (cell.value, cell.revision_number, cell.execution_status) for cell in
                (await db.scalars(select(TabularCellRow).where(TabularCellRow.tabular_id == table.id))).all()} == before
        assert all([(await db.get(TabularColumnRow, identifier)).is_required
                    for identifier in ('principal-column', 'rate-column', 'annual-column')])
        completed = await ProfessionalProductionTool().safe_execute(args, ctx)
        assert not completed.is_error, completed.error_message
        principal = await db.get(TabularCellRow, 'lender-row-1-principal')
        principal.value = None
        principal.provenance_sources = []
        await db.commit()
        incomplete = await ProfessionalProductionTool().safe_execute(args, ctx)
        assert incomplete.is_error and incomplete.error_code == 'incomplete_basis'
        assert 'Principal' in incomplete.error_message


@pytest.mark.asyncio
async def test_failed_extraction_is_not_classified_as_missing_client_evidence(checked_lender_table):
    factory, _ = checked_lender_table
    async with factory() as db:
        table = await db.get(TabularTableRow, 'lender-draft-table')
        cell = await db.get(TabularCellRow, 'lender-row-1-principal')
        original = cell.value
        cell.execution_status = 'failed'
        cell.is_stale = True
        cell.error = 'No returned source quotation could be verified against the admitted row evidence'
        await db.commit()
        ctx = ToolContext(tenant_id=table.tenant_id, workspace_id=table.workspace_id, user_id='test-user-123',
            tenant_role='user', db=db, redis=AsyncMock(), conversation_id='lender-draft-conversation',
            message_id='repair-extraction')
        args = {'instruction': 'Produce the comparison.', 'title': 'Extraction repair',
            'format': 'docx', 'tabular_ids': [table.id]}
        result = await ProfessionalProductionTool().safe_execute(args, ctx)
        assert result.is_error and result.error_code == 'validation_error'
        assert 'failed execution' in result.error_message
        assert not (await db.scalars(select(ArtifactRow))).all()
        assert cell.value == original and cell.is_stale
        # A genuinely unknown term is a different, still blocking result.
        cell.execution_status = 'completed'
        cell.is_stale = False
        cell.error = None
        cell.value = None
        cell.provenance_sources = []
        await db.commit()
        missing = await ProfessionalProductionTool().safe_execute(args, ctx)
        assert missing.is_error and missing.error_code == 'incomplete_basis'


@pytest.mark.asyncio
async def test_instruction_retry_preserves_plan_and_untouched_cells(checked_lender_table):
    from unittest.mock import patch

    from cyrenza.cre.tabular import TabularDomainError, execute_run, mark_dependents_stale, validate_run_cell_selection
    from cyrenza.models import TabularRunEventRow, TabularRunRow
    from cyrenza.tools.review_tools import TabularAssistantTool

    factory, _ = checked_lender_table
    async with factory() as db:
        table = await db.get(TabularTableRow, 'lender-draft-table')
        first = await db.get(TabularCellRow, 'lender-row-0-principal')
        second = await db.get(TabularCellRow, 'lender-row-1-rate')
        for cell in (first, second):
            cell.execution_status = 'failed'
            cell.is_stale = True
            cell.error = 'Invalid source quotation'
            await mark_dependents_stale(db, tabular_id=table.id, source_column_id=cell.column_id, row_id=cell.row_id)
        await db.commit()
        cells = (await db.scalars(select(TabularCellRow).where(TabularCellRow.tabular_id == table.id))).all()
        wanted = {cell.id for cell in cells if cell.is_stale}
        untouched = {cell.id: (cell.value, cell.revision_number) for cell in cells if cell.id not in wanted}
        version = table.version
        ctx = ToolContext(tenant_id=table.tenant_id, workspace_id=table.workspace_id, user_id='test-user-123',
            tenant_role='user', db=db, redis=AsyncMock(), conversation_id='lender-draft-conversation',
            message_id='same-entrusted-instruction')
        ctx._tool_use_id = 'retry-capability-action'
        ctx.tool_results_this_turn['tabular'] = [{'tabular_id': table.id}]
        scheduled = []
        with patch('cyrenza.tools.tabular.schedule_tabular_run', lambda run_id, tenant_id: scheduled.append(run_id)):
            result = await TabularAssistantTool().safe_execute({'instruction': 'Repair the failed results from the same evidence.',
                'tabular_id': table.id}, ctx)
        assert not result.is_error, result.error_message
        assert len(scheduled) == 1
        run_id = scheduled[0]
        scope = await db.scalar(select(TabularRunEventRow).where(TabularRunEventRow.run_id == run_id,
            TabularRunEventRow.event_type == 'instruction_scope'))
        assert set(scope.payload['cell_ids']) == wanted
        assert table.version == version
        calls = []

        async def extractor(column, row, sources, dependencies):
            calls.append((row.id, column.id))
            assert (row.id, column.id) in {(first.row_id, first.column_id), (second.row_id, second.column_id)}
            if column.key == 'principal':
                value, quote = 1000000, 'Principal: USD 1,000,000'
            else:
                value, quote = 0.065, 'Fixed annual interest: 6.5%'
            supporting = next(source for source in sources if quote in source['content'])
            return {'value': value, 'sources': [{'source_key': supporting['source_key'], 'quoted_text': quote}]}

        finished = await execute_run(db, run_id, executor=extractor)
        assert finished.status == 'completed' and finished.failed_cells == 0
        assert finished.total_cells == len(wanted)
        assert len(calls) == 2
        for cell_id, previous in untouched.items():
            cell = await db.get(TabularCellRow, cell_id, populate_existing=True)
            assert (cell.value, cell.revision_number) == previous
        assert not (await build_tabular_output_context(db, table))['exceptions']
        # Replaying the same capability action does not create another run.
        again = await TabularAssistantTool().safe_execute({'instruction': 'Repair the failed results from the same evidence.',
            'tabular_id': table.id}, ctx)
        assert not again.is_error, again.error_message
        assert len((await db.scalars(select(TabularRunRow).where(TabularRunRow.tabular_id == table.id))).all()) == 1
        wrong_scope = TabularRunRow(tabular_id=table.id, target_row_ids=[first.row_id],
            target_column_ids=[first.column_id])
        with pytest.raises(TabularDomainError, match='belong'):
            await validate_run_cell_selection(db, wrong_scope, [second.id])
        from cyrenza.routers.cre_tabular import _tabular_activity

        assert 'cell_ids' not in str(await _tabular_activity(db, review=table, offset=0, limit=100))
    async with factory() as reopened:
        persisted = await reopened.scalar(select(TabularRunEventRow).where(TabularRunEventRow.run_id == run_id,
            TabularRunEventRow.event_type == 'instruction_scope'))
        assert set(persisted.payload['cell_ids']) == wanted
        replay = await execute_run(reopened, run_id, executor=AsyncMock(side_effect=AssertionError('Duplicate effect')))
        assert replay.status == 'completed'


@pytest.mark.asyncio
@pytest.mark.parametrize('material_change', ['instruction', 'currency'])
async def test_coverage_correction_does_not_reextract_verified_facts(checked_lender_table, material_change):
    from cyrenza.cre.tabular_structure import update_work_schedule_column
    from cyrenza.models import ProfessionalWorkRow

    factory, _ = checked_lender_table
    async with factory() as db:
        table = await db.get(TabularTableRow, 'lender-draft-table')
        work = await db.get(ProfessionalWorkRow, table.professional_work_id)
        principal = await db.get(TabularColumnRow, 'principal-column')
        principal.instruction = 'Establish the stated loan principal.'
        await db.commit()
        before = {cell.id: (cell.value, cell.revision_number) for cell in
            (await db.scalars(select(TabularCellRow).where(TabularCellRow.tabular_id == table.id))).all()}
        await update_work_schedule_column(db, work=work, review=table, column_id='principal-column',
            user_id='test-user-123', changes={'expected_version': table.version, 'is_required': True,
                'format_config': {'currency': 'USD', 'required_scope': 'at_least_one'}})
        await db.commit()
        current = (await db.scalars(select(TabularCellRow).where(TabularCellRow.tabular_id == table.id))).all()
        assert all(not cell.is_stale and cell.execution_status == 'completed' for cell in current)
        assert {cell.id: (cell.value, cell.revision_number) for cell in current} == before
        changes = {'instruction': 'Establish the revised committed principal.'} if material_change == 'instruction' else {
            'format_config': {'currency': 'EUR', 'required_scope': 'at_least_one'}}
        await update_work_schedule_column(db, work=work, review=table, column_id='principal-column',
            user_id='test-user-123', changes={'expected_version': table.version, **changes})
        await db.commit()
        assert all(cell.is_stale for cell in (await db.scalars(select(TabularCellRow).where(
            TabularCellRow.column_id.in_(['principal-column', 'annual-column'])))).all())


@pytest.mark.asyncio
async def test_optional_source_absence_does_not_become_a_universal_document_gate(checked_lender_table):
    factory, _ = checked_lender_table
    async with factory() as db:
        table = await db.get(TabularTableRow, 'lender-draft-table')
        optional = TabularColumnRow(id='optional-contact', tenant_id=table.tenant_id,
            workspace_id=table.workspace_id, tabular_id=table.id, key='contact', label='Contact',
            data_type='text', mode='extraction', position=3, is_required=False, created_by_user_id='test-user-123')
        db.add(optional)
        for index in range(2):
            db.add(TabularCellRow(tenant_id=table.tenant_id, workspace_id=table.workspace_id,
                tabular_id=table.id, row_id=f'lender-row-{index}', column_id=optional.id,
                value=None, execution_status='completed', basis='Not established in the supplied source.'))
        await db.commit()
        snapshot = await build_tabular_output_context(db, table)
        assert not snapshot['exceptions'], snapshot['exceptions']
        args = {'instruction': 'Produce the sourced comparison with its limitations.', 'title': 'Source comparison',
                'format': 'docx', 'tabular_ids': [table.id]}
        ctx = ToolContext(tenant_id=table.tenant_id, workspace_id=table.workspace_id, user_id='test-user-123',
            tenant_role='user', db=db, redis=AsyncMock(), conversation_id='lender-draft-conversation',
            message_id='optional-source-absence')
        result = await ProfessionalProductionTool().safe_execute(args, ctx)
        assert not result.is_error, result.error_message
        assert result.data['artifact_id']
        optional.is_required = True
        await db.commit()
        ctx.message_id = 'required-source-absence'
        blocked = await ProfessionalProductionTool().safe_execute(args, ctx)
        assert blocked.is_error and blocked.error_code == 'incomplete_basis'
        assert 'Contact' in blocked.error_message


@pytest.mark.asyncio
async def test_assistant_repairs_changed_questions_and_dependents_not_current_inputs(checked_lender_table, monkeypatch):
    from cyrenza.models import TabularRunRow
    from cyrenza.tools.review_tools import TabularAssistantTool

    factory, _ = checked_lender_table
    monkeypatch.setattr('cyrenza.tools.tabular.schedule_tabular_run', lambda *_: None)
    async with factory() as db:
        table = await db.get(TabularTableRow, 'lender-draft-table')
        rate = await db.get(TabularColumnRow, 'rate-column')
        rate.key = 'fixed_annual_rate'
        await db.commit()
        result = await TabularAssistantTool().safe_execute({'instruction': 'Correct the rate extraction.',
            'tabular_id': table.id,
            'questions': [{'label': 'Fixed annual rate', 'instruction': 'Establish the current source-stated fixed annual rate.',
                'method': 'source_fact', 'answer_type': 'percent'}]},
            ToolContext(tenant_id='test-tenant-456', workspace_id='test-ws-001', user_id='test-user-123',
                tenant_role='user', db=db, redis=AsyncMock(), professional_work_id=table.professional_work_id,
                user_instruction='Correct the rate extraction without changing the current principal inputs.',
                message_id='targeted-assistant-repair'))
        assert not result.is_error, result.error_message
        run = await db.scalar(select(TabularRunRow).where(TabularRunRow.tabular_id == table.id))
        assert set(run.target_column_ids) == {'rate-column', 'annual-column'}
        assert run.total_cells == 4  # two subjects, not all six cells
        principal = await db.get(TabularCellRow, 'lender-row-0-principal')
        assert not principal.is_stale and principal.value == 1000000


@pytest.mark.asyncio
async def test_independent_work_run_honors_existing_subject_and_question_targets(checked_lender_table, monkeypatch):
    from cyrenza.models import TabularRunRow
    from cyrenza.tools.tabular import TabularTool

    factory, _ = checked_lender_table
    scheduled = []
    monkeypatch.setattr('cyrenza.tools.tabular.schedule_tabular_run', lambda *args: scheduled.append(args))
    async with factory() as db:
        table = await db.get(TabularTableRow, 'lender-draft-table')
        ctx = ToolContext(tenant_id='test-tenant-456', workspace_id='test-ws-001', user_id='test-user-123',
            tenant_role='user', db=db, redis=AsyncMock(), professional_work_id=table.professional_work_id)
        result = await TabularTool().safe_execute({'action': 'run', 'tabular_id': table.id,
            'idempotency_key': 'targeted-repair', 'column_ids': ['rate-column'], 'row_ids': ['lender-row-0']}, ctx)
        assert not result.is_error, result.error_message
        run = await db.get(TabularRunRow, result.data['run_id'])
        assert run.target_column_ids == ['rate-column']
        assert run.target_row_ids == ['lender-row-0']
        assert run.total_cells == 1
        for target in ({'column_ids': ['other-table-column']}, {'row_ids': ['other-table-row']}):
            invalid = await TabularTool().safe_execute({'action': 'run', 'tabular_id': table.id,
                'idempotency_key': 'invalid-repair', **target}, ctx)
            assert invalid.is_error and invalid.error_code == 'validation_error'
        assert len(scheduled) == 1


@pytest.mark.asyncio
async def test_independent_questions_run_together_but_calculations_wait_for_committed_inputs(checked_lender_table):
    import asyncio

    from cyrenza.cre.tabular import execute_run
    from cyrenza.models import TabularRunRow

    factory, _ = checked_lender_table
    release_principal = asyncio.Event()
    rate_committed = asyncio.Event()

    async def executor(column, row, sources, dependencies):
        if column.key == 'principal':
            await release_principal.wait()
            value, quote = 1000000, 'Principal: USD 1,000,000'
        else:
            value, quote = 0.06, 'Fixed annual interest: 6%'
        return {'value': value, 'sources': [{'source_key': sources[0]['source_key'], 'quoted_text': quote}]}

    async def notice(kind, payload):
        if kind == 'cell_completed' and payload['column_id'] == 'rate-column':
            rate_committed.set()

    async with factory() as db:
        run = TabularRunRow(tenant_id='test-tenant-456', workspace_id='test-ws-001',
            tabular_id='lender-draft-table', idempotency_key='independent-questions',
            target_row_ids=['lender-row-0'], created_by_user_id='test-user-123')
        db.add(run)
        await db.commit()
        task = asyncio.create_task(execute_run(db, run.id, executor=executor, event_callback=notice))
        try:
            await asyncio.wait_for(rate_committed.wait(), 1)
            async with factory() as reader:
                annual = await reader.get(TabularCellRow, 'lender-row-0-annual')
                assert annual.revision_number == 0  # not recomputed from old/uncommitted input
            assert not task.done()
            release_principal.set()
            result = await asyncio.wait_for(task, 5)
            assert result.status == 'completed'
            assert result.completed_cells == 3
            annual = await db.get(TabularCellRow, 'lender-row-0-annual', populate_existing=True)
            assert annual.value == 60000 and annual.revision_number == 1
        finally:
            release_principal.set()
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_completed_cell_is_committed_while_another_cell_is_still_working(checked_lender_table):
    import asyncio

    from cyrenza.cre.tabular import execute_run
    from cyrenza.models import TabularRunRow

    factory, _ = checked_lender_table
    release_slow = asyncio.Event()
    first_committed = asyncio.Event()

    async def executor(column, row, sources, dependencies):
        if row.label == "Bank B":
            await release_slow.wait()
        return {"value": 0.06 if row.label == "Bank A" else 0.065, "sources": [{
            "source_key": sources[0]["source_key"],
            "quoted_text": "Fixed annual interest: 6%" if row.label == "Bank A" else "Fixed annual interest: 6.5%",
        }]}

    async def notice(kind, payload):
        if kind == "cell_completed" and payload["row_id"] == "lender-row-0":
            first_committed.set()

    async with factory() as db:
        run = TabularRunRow(id="progressive-run", tenant_id="test-tenant-456", workspace_id="test-ws-001",
            tabular_id="lender-draft-table", idempotency_key="progressive-run", target_column_ids=["rate-column"],
            created_by_user_id="test-user-123")
        db.add(run)
        await db.commit()
        task = asyncio.create_task(execute_run(db, run.id, executor=executor, event_callback=notice))
        try:
            await asyncio.wait_for(first_committed.wait(), 5)
            assert not task.done()
            async with factory() as reader:
                fast = await reader.get(TabularCellRow, "lender-row-0-rate")
                slow = await reader.get(TabularCellRow, "lender-row-1-rate")
                assert fast.execution_status == "completed" and fast.revision_number == 1
                assert slow.execution_status == "running" and slow.revision_number == 0
            release_slow.set()
            finished = await asyncio.wait_for(task, 5)
            assert finished.status == "completed" and finished.completed_cells == 2
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("assignment_bound", [False, True])
async def test_selected_table_becomes_sourced_unaccepted_working_draft(checked_lender_table, assignment_bound):
    factory, storage = checked_lender_table
    async with factory() as session:
        table = await session.get(TabularTableRow, "lender-draft-table")
        ctx = ToolContext(tenant_id="test-tenant-456", workspace_id="test-ws-001", user_id="test-user-123",
                          conversation_id="lender-draft-conversation", message_id="lender-draft-answer",
                          db=session, redis=AsyncMock(), tenant_role="user",
                          professional_work_id=table.professional_work_id if assignment_bound else None,
                          accumulated_text="Incorrect conversational value: Bank A annual interest is 999999.")
        result = await ProfessionalProductionTool().safe_execute({
            "instruction":"Produce a comparison from this table for my review.", "title":"Lender comparison",
            "format":"docx", "tabular_ids":["lender-draft-table"],
        }, ctx)
        assert not result.is_error, result.error_message
        artifact = await session.get(ArtifactRow, result.data["artifact_id"])
        data = (storage / artifact.storage_path).read_bytes()
        text = "\n".join(paragraph.text for paragraph in Document(io.BytesIO(data)).paragraphs)
        assert "USD 60,000.00" in text and "USD 65,000.00" in text
        assert "999999" not in text
        assert "Bank A.txt" in text and "Fixed annual interest: 6%" in text
        assert "selected source-backed values" in text
        assert "not been professionally accepted" not in text
        assert artifact.review_status == "not_reviewed"
        assert artifact.metadata_["material_state"] == ("authoritative_professional_work" if assignment_bound else "conversation_working_material")
        if assignment_bound:
            assert result.data["output"]["status"] == "draft"
        assert not artifact.metadata_["tabular_document"]["human_decision"]
        claims = artifact.metadata_["tabular_document"]["claims"]
        original = [claim for claim in claims if not claim.get('input_claim_ids')]
        comparisons = [claim for claim in claims if claim.get('input_claim_ids')]
        assert len(original) == 6 and len(comparisons) == 3
        assert all(claim['kind'] == 'calculation' and claim['support'] == 'deterministic_comparison'
                   and len(claim['input_claim_ids']) == 2 for claim in comparisons)
        assert 'USD 5,000.00' in text and 'Verified differences' in text
        assert any(claim["kind"] == "calculation" and claim["value"] == 60000 for claim in claims)
        sources = (await session.scalars(select(ArtifactProvenanceRow).where(ArtifactProvenanceRow.artifact_id == artifact.id))).all()
        assert {source.source_file_id for source in sources} == {"lender-source-0", "lender-source-1"}
        table = await session.get(TabularTableRow, "lender-draft-table")
        assert table.status == "needs_review" and table.accepted_at is None
        # Exact persisted claims connect replacement evidence to the existing
        # output. Invalidation may mark it outdated but never rewrite its bytes.
        from cyrenza.cre.deal_documents import invalidate_replaced_vault_evidence

        invalidated = await invalidate_replaced_vault_evidence(
            session, previous_file_id="lender-source-0", replacement_file_id="revised-proposal",
            replacement_hash="b" * 64,
        )
        await session.commit()
        assert invalidated["artifacts"] == 1 and invalidated["tables"] == 1
        await session.refresh(artifact)
        assert artifact.metadata_["is_stale"]
        assert artifact.review_status == "not_reviewed"
        assert (storage / artifact.storage_path).read_bytes() == data
        refused = await ProfessionalProductionTool().safe_execute({
            "instruction":"Produce the updated comparison.", "title":"Updated comparison",
            "format":"docx", "tabular_ids":[table.id],
        }, ctx)
        assert refused.is_error
        assert len((await session.scalars(select(ArtifactRow))).all()) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["source", "value", "revoked"])
async def test_change_during_render_cannot_return_a_current_draft(checked_lender_table, monkeypatch, change):
    from datetime import UTC, datetime

    from cyrenza.tools.create_artifact import CreateArtifactTool

    factory, _ = checked_lender_table
    render = CreateArtifactTool.safe_execute

    async def changed_after_render(tool, args, ctx):
        result = await render(tool, args, ctx)
        assert not result.is_error, result.error_message
        # The initial artifact write already inherits the selected inputs,
        # before the claim register is attached by the production capability.
        artifact = await ctx.db.get(ArtifactRow, result.data["artifact_id"])
        assert ["tabular", "lender-draft-table"] in artifact.metadata_["_authorization_references"]
        if change == "value":
            cell = await ctx.db.get(TabularCellRow, "lender-row-0-annual")
            cell.value = 99000
        else:
            file = await ctx.db.get(VaultFileRow, "lender-source-0")
            if change == "source":
                file.content_hash = "changed-while-rendering"
            else:
                file.deleted_at = datetime.now(UTC)
        await ctx.db.commit()
        return result

    monkeypatch.setattr(CreateArtifactTool, "safe_execute", changed_after_render)
    async with factory() as session:
        result = await ProfessionalProductionTool().safe_execute({
            "instruction":"Produce the comparison.", "title":"Lender comparison", "format":"docx",
            "tabular_ids":["lender-draft-table"],
        }, ToolContext(tenant_id="test-tenant-456", workspace_id="test-ws-001", user_id="test-user-123",
                       conversation_id="lender-draft-conversation", db=session, redis=AsyncMock(), tenant_role="user"))
        assert result.is_error
        assert result.error_code in {"conflict", "permission_denied"}
        artifacts = (await session.scalars(select(ArtifactRow))).all()
        assert len(artifacts) == 1
        assert artifacts[0].metadata_["is_stale"]
        assert "assistant_effect_receipt" not in artifacts[0].metadata_


@pytest.mark.asyncio
@pytest.mark.parametrize("condition", ["stale", "missing", "revoked", "source_changed", "superseded"])
async def test_unusable_selected_table_cannot_fall_back_to_unsourced_draft(checked_lender_table, condition):
    factory, _ = checked_lender_table
    async with factory() as session:
        if condition == "stale":
            cell = await session.get(TabularCellRow, "lender-row-0-rate")
            cell.is_stale = True
        elif condition == "revoked":
            from datetime import UTC, datetime

            file = await session.get(VaultFileRow, "lender-source-0")
            file.deleted_at = datetime.now(UTC)
        elif condition == "source_changed":
            file = await session.get(VaultFileRow, "lender-source-0")
            file.content_hash = "changed-without-a-new-run"
        elif condition == "superseded":
            file = await session.get(VaultFileRow, "lender-source-0")
            file.is_latest = False
        await session.commit()
        result = await ProfessionalProductionTool().safe_execute({
            "instruction":"Produce the comparison.", "title":"Lender comparison", "format":"docx",
            "tabular_ids":["missing-table" if condition == "missing" else "lender-draft-table"],
        }, ToolContext(tenant_id="test-tenant-456", workspace_id="test-ws-001", user_id="test-user-123",
                       conversation_id="lender-draft-conversation", db=session, redis=AsyncMock(), tenant_role="user",
                       accumulated_text="A confident but unsupported recommendation must not replace unavailable evidence."))
        assert result.is_error
        if condition == "stale":
            assert result.error_code == "incomplete_basis"
        assert not (await session.scalars(select(ArtifactRow))).all()


@pytest.mark.asyncio
async def test_omitting_same_instruction_table_cannot_bypass_failed_production(checked_lender_table):
    factory, _ = checked_lender_table
    async with factory() as session:
        cell = await session.get(TabularCellRow, 'lender-row-0-rate')
        cell.is_stale = True
        await session.commit()
        result = await ProfessionalProductionTool().safe_execute({
            'instruction':'Produce the recommendation.', 'title':'Recommendation', 'format':'docx',
            'findings':{'key_metrics':[{'name':'Invented total', 'value':'999999'}]},
        }, ToolContext(tenant_id='test-tenant-456',workspace_id='test-ws-001',user_id='test-user-123',
            conversation_id='lender-draft-conversation',db=session,redis=AsyncMock(),tenant_role='user',
            tool_results_this_turn={'tabular':[{'tabular_id':'lender-draft-table'}]}))
        assert result.is_error
        assert not (await session.scalars(select(ArtifactRow))).all()


@pytest.mark.asyncio
async def test_native_work_source_locator_retains_a_real_vault_provenance_row(checked_lender_table):
    factory, _ = checked_lender_table
    async with factory() as session:
        for cell in (await session.scalars(select(TabularCellRow))).all():
            sources = []
            for source in cell.provenance_sources or []:
                item = dict(source)
                file_id = item.pop('vault_file_id')
                item.update(source_type='vault',source_id=file_id,
                            source_locator={**item.get('source_locator', {}),'vault_file_id':file_id})
                sources.append(item)
            cell.provenance_sources = sources
        await session.commit()
        result = await ProfessionalProductionTool().safe_execute({
            'instruction':'Produce the current comparison.', 'title':'Comparison', 'format':'docx',
            'tabular_ids':['lender-draft-table'],
        },ToolContext(tenant_id='test-tenant-456',workspace_id='test-ws-001',user_id='test-user-123',
            conversation_id='lender-draft-conversation',db=session,redis=AsyncMock(),tenant_role='user'))
        assert not result.is_error, result.error_message
        sources = (await session.scalars(select(ArtifactProvenanceRow).where(ArtifactProvenanceRow.artifact_id==result.data['artifact_id']))).all()
        assert {source.source_file_id for source in sources} == {'lender-source-0','lender-source-1'}
        assert all(source.resolution_status == 'resolved' for source in sources)


@pytest.mark.asyncio
@pytest.mark.parametrize('criterion', ['annual_interest', 'Annual interest before fees'])
async def test_document_recommendation_uses_the_established_criterion_not_model_winner(checked_lender_table, criterion):
    factory, storage = checked_lender_table
    async with factory() as session:
        result = await ProfessionalProductionTool().safe_execute({
            'instruction':'Recommend the lower annual interest on this stated criterion only.',
            'title':'Interest comparison', 'format':'docx',
            'ranking':{'tabular_id':'lender-draft-table','column_key':criterion},
            'findings':{'recommendations':[{'action':'Choose Bank B', 'rationale':'Unsupported model choice'}]},
        }, ToolContext(tenant_id='test-tenant-456',workspace_id='test-ws-001',user_id='test-user-123',
            conversation_id='lender-draft-conversation',db=session,redis=AsyncMock(),tenant_role='user'))
        assert not result.is_error, result.error_message
        artifact = await session.get(ArtifactRow, result.data['artifact_id'])
        document = Document(io.BytesIO((storage / artifact.storage_path).read_bytes()))
        text = '\n'.join(paragraph.text for paragraph in document.paragraphs)
        assert 'On Annual interest before fees alone' in text
        assert 'Bank A' in text
        assert 'Unsupported model choice' not in text
        assert artifact.metadata_['tabular_document']['kind'] == 'recommendation'
        assert not artifact.metadata_['tabular_document']['human_decision']


@pytest.mark.asyncio
@pytest.mark.parametrize('revoked', [False, True])
async def test_document_waits_for_same_instruction_worker_and_rechecks_access(checked_lender_table, monkeypatch, revoked):
    from datetime import UTC, datetime

    from fastapi import HTTPException

    from cyrenza.models import TabularRunRow
    from cyrenza.tools.professional_production import _prepare_tabular_draft

    factory, _ = checked_lender_table
    async with factory() as session:
        session.add(TabularRunRow(id='pending-draft-run', tenant_id='test-tenant-456',workspace_id='test-ws-001',
            tabular_id='lender-draft-table',idempotency_key='waiting',status='running',created_by_user_id='test-user-123'))
        await session.commit()
    waits = []
    async def finish_worker(seconds):
        waits.append(seconds)
        async with factory() as worker:
            (await worker.get(TabularRunRow, 'pending-draft-run')).status = 'completed'
            if revoked:
                (await worker.get(VaultFileRow, 'lender-source-0')).deleted_at = datetime.now(UTC)
            await worker.commit()
    monkeypatch.setattr('asyncio.sleep', finish_worker)
    async with factory() as session:
        ctx = ToolContext(tenant_id='test-tenant-456',workspace_id='test-ws-001',user_id='test-user-123',
            conversation_id='lender-draft-conversation',db=session,redis=AsyncMock(),tenant_role='user',
            tool_results_this_turn={'tabular':[{'tabular_id':'lender-draft-table'}]})
        args = {'tabular_ids':['lender-draft-table'], 'artifact':{'title':'Comparison', 'format':'docx'}}
        if revoked:
            with pytest.raises(HTTPException):
                await _prepare_tabular_draft(args, ctx)
        else:
            document, _ = await _prepare_tabular_draft(args, ctx)
            assert 'USD 60,000.00' in document['artifact']['content']
        assert waits == [0.5]
