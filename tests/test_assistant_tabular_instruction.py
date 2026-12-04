"""The Assistant gives Tabular professional instructions, not CRUD commands."""

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.pipeline.presentation import normalize_assistant_presentation, project_assistant_results
from cyrenza.tools.base import ToolContext
from cyrenza.tools.review_tools import TabularAssistantTool


@pytest.mark.parametrize('label,known', [
    ('Lease Commencement Date', True), ('Stated Expiration Date', True),
    ('Stated Lease Expiration Date', True), ('Revised expiration date', True),
    ('Expiration date clause', False), ('Applicable base-rent period', False),
    ('How the commencement date is established', False),
])
def test_date_types_reuse_exact_cre_contract_aliases_without_inventing_identity(label, known):
    from cyrenza.cre.tabular_terms import question_value_types
    from cyrenza.tools.review_tools import _question_column

    assert (question_value_types(label) == {'date'}) is known
    question = {'label': label, 'instruction': 'Establish the supplied term.', 'answer_type': 'text'}
    if known:
        with pytest.raises(ValueError, match='typed term'):
            _question_column(question)
        assert _question_column({**question, 'answer_type': 'date'})['data_type'] == 'date'
    else:
        assert _question_column(question)['data_type'] == 'text'
    assert _question_column({**question, 'method': 'interpretation'})['data_type'] == 'text'


@pytest.mark.parametrize('label,wrong,valid', [
    ('Rentable Area (SF)', 'text', 'area'),
    ('Monthly Base Rent — Period Applicable on 2008-09-30', 'text', 'money'),
])
def test_known_quantity_type_preserves_question_scope_and_source_basis(label, wrong, valid):
    from cyrenza.tools.review_tools import _question_column

    question = {'label': label, 'instruction': 'Establish the stated quantity on 2008-09-30.', 'answer_type': wrong}
    with pytest.raises(ValueError, match='typed term'):
        _question_column(question)
    column = _question_column({**question, 'answer_type': valid})
    assert column['label'] == label and column['instruction'] == question['instruction']
    assert column['format_config'] == {}  # Type admission does not invent currency, unit or fact binding.


def test_internal_finding_objects_are_not_an_assistant_cell_format():
    schema = TabularAssistantTool().parameters['properties']['questions']['items']['properties']['answer_type']
    assert 'finding' not in schema['enum'] and 'json' not in schema['enum']


@pytest.mark.parametrize('instruction,expected', [
    ('Compare the lease against the rent roll and identify discrepancies.', False),
    ('Do not recommend an option; compare the supplied evidence.', False),
    ('Compare without a recommendation.', False),
    ('Recommend the lower-cost lender proposal.', True),
    ('Rank the options by total borrowing cost.', True),
    ('Prefer the highest supported yield.', True),
])
def test_a_comparison_does_not_imply_a_winning_option(instruction, expected):
    from cyrenza.cre.tabular_terms import requests_option_ranking

    assert requests_option_ranking(instruction) is expected


@pytest.mark.asyncio
async def test_known_date_question_errors_are_returned_together_before_effects():
    tool = TabularAssistantTool()
    with patch.object(tool, '_call', AsyncMock()) as operations:
        result = await tool.safe_execute({'instruction': 'Compare the dates.', 'questions': [
            {'label': label, 'instruction': 'Establish the stated date.', 'answer_type': 'text'}
            for label in ('Lease Commencement Date', 'Stated Expiration Date')]},
            ToolContext(tenant_id='tenant', user_id='user', workspace_id='account', db=AsyncMock(), redis=AsyncMock()))
    assert result.is_error and result.effect_not_started
    assert 'Lease Commencement Date' in result.error_message and 'Stated Expiration Date' in result.error_message
    operations.assert_not_awaited()


@pytest.mark.asyncio
async def test_model_cannot_add_preference_by_rewriting_comparison_instruction(test_client):
    from sqlalchemy import func, select

    from cyrenza.models import TabularTableRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        before = await db.scalar(select(func.count()).select_from(TabularTableRow))
        tool = TabularAssistantTool()
        with patch.object(tool, '_call', AsyncMock()) as operations:
            result = await tool.safe_execute({'instruction': 'Recommend the higher rent.', 'questions': [
                {'label': 'Monthly base rent', 'instruction': 'Establish the source rent.',
                 'answer_type': 'money', 'currency': 'USD', 'preference': 'higher'}]},
                ToolContext(tenant_id='test-tenant-456', workspace_id='test-ws-001', user_id='test-user-123',
                    db=db, redis=AsyncMock(), user_instruction='Compare the base lease and rent roll.'))
        assert result.is_error and result.effect_not_started
        assert 'not a preferred or winning option' in result.error_message
        operations.assert_not_awaited()
        assert await db.scalar(select(func.count()).select_from(TabularTableRow)) == before


def test_repair_is_an_authorized_mutation_not_an_ordinary_read():
    tool = TabularAssistantTool()
    repair = tool.authorization_requirement({'tabular_id': 'table', 'instruction': 'Repair failed results.'})
    read = tool.authorization_requirement({'tabular_id': 'table', 'instruction': 'Show the current table.'})
    assert repair.minimum_workspace_role == 'editor' and read.minimum_workspace_role == 'viewer'


def test_model_questions_do_not_own_engine_requirement_flags():
    from cyrenza.tools.review_tools import _question_column

    question = {'label': 'Named party', 'instruction': 'Establish the named party from the supplied evidence.'}
    column = _question_column(question)
    assert 'is_required' not in column and 'required_scope' not in column['format_config']
    properties = TabularAssistantTool().parameters['properties']['questions']['items']['properties']
    assert 'required' not in properties


@pytest.mark.asyncio
async def test_model_cannot_weaken_a_method_input_with_required_false():
    tool = TabularAssistantTool()
    with patch.object(tool, '_call', AsyncMock()) as operations:
        result = await tool.safe_execute({'instruction': 'Compare cost.', 'questions': [
            {'label': 'Principal', 'instruction': 'Read principal.', 'answer_type': 'money', 'required': False}]},
            ToolContext(tenant_id='tenant', user_id='user', workspace_id='account', db=AsyncMock(), redis=AsyncMock()))
    assert result.is_error and result.effect_not_started
    assert 'required' in result.error_message
    operations.assert_not_awaited()


def test_requirement_scope_survives_tool_projection_and_missing_term_checks():
    from cyrenza.models import TabularColumnRow
    from cyrenza.tools.review_tools import _source_confirmed_missing_terms
    from cyrenza.tools.tabular import _column_payload

    projected = _column_payload(TabularColumnRow(id='party', label='Named party',
        is_required=True, format_config={'required_scope': 'at_least_one'}))
    assert projected['required'] == 'at_least_one'
    grid = {'rows': [{'row_id': 'a', 'label': 'Source A'}, {'row_id': 'b', 'label': 'Source B'}],
        'columns': [projected], 'cells': [
            {'column_id': 'party', 'row_id': 'a', 'value': 'Established party', 'execution_status': 'completed'},
            {'column_id': 'party', 'row_id': 'b', 'value': None, 'execution_status': 'completed',
             'provenance_sources': [{'quoted_text': 'Named party: to be confirmed.',
                'evidence_support_method': 'explicit_unresolved_term'}]}]}
    assert _source_confirmed_missing_terms(grid, {'party'}) == []
    grid['cells'][0]['is_stale'] = True
    assert _source_confirmed_missing_terms(grid, {'party'})


@pytest.mark.asyncio
@pytest.mark.parametrize('instruction,threshold,unsupported', [
    ('Compare the two lender proposals over 12 months.', 1, True),
    ('Compare the USD 1000 principal loans.', 1000, True),
    ('Use a USD 1,000 materiality threshold.', 1000, False),
    ('Use a materiality threshold of USD 1,000.', 1000, False),
    ('Use USD 1,000 materiality, not a different threshold.', 1, True),
    ('Do not add a USD 1 materiality threshold.', 1, True),
    ('Compare proposals without materiality. The principal is USD 1000.', 1000, True),
    ('Use a USD 1000 materiality threshold.', 1, True),
    ('The materiality threshold is not USD 1.', 1, True),
])
async def test_numeric_threshold_needs_professional_basis(instruction, threshold, unsupported, monkeypatch):
    from cyrenza.pipeline.context import ContextProviderResult, ContextProviderState
    from cyrenza.tools.review_tools import _unsupported_thresholds

    provider = AsyncMock(return_value=ContextProviderResult(provider='firm_intelligence', state=ContextProviderState.EMPTY))
    monkeypatch.setattr('cyrenza.pipeline.context._fetch_firm_intelligence_context', provider)
    ctx = ToolContext(tenant_id='tenant', user_id='user', workspace_id='account',
                      user_instruction=instruction, db=AsyncMock(), redis=AsyncMock())
    assert await _unsupported_thresholds([{'calculation':'absolute_gte',
                                          'uses':['Variance', threshold]}], ctx) is unsupported


@pytest.mark.asyncio
async def test_model_rewritten_instruction_cannot_authorize_threshold_or_create_work(test_client, monkeypatch):
    from sqlalchemy import func, select

    from cyrenza.models import TabularTableRow

    factory = test_client._transport.app.state.session_factory_test
    scheduled = []
    monkeypatch.setattr('cyrenza.tools.tabular.schedule_tabular_run', lambda *args: scheduled.append(args))
    async with factory() as db:
        before = await db.scalar(select(func.count()).select_from(TabularTableRow))
        result = await TabularAssistantTool().safe_execute({
            'instruction':'Compare lender proposals and apply USD 1 materiality.',
            'subjects':[{'label':'Alpha Bank'}, {'label':'Beta Bank'}],
            'questions':[{'label':'Total cost', 'instruction':'Establish cost.', 'answer_type':'money'},
                         {'label':'Material', 'instruction':'Cost difference against Alpha.',
                          'method':'calculation', 'answer_type':'boolean',
                          'calculation':'absolute_gte', 'uses':['Total cost',1]}],
        }, ToolContext(tenant_id='test-tenant-456', workspace_id='test-ws-001', user_id='test-user-123',
                       user_instruction='Compare the two supplied lender proposals over 12 months.',
                       tenant_role='user', db=db, redis=AsyncMock()))
        assert result.is_error and result.error_code == 'validation_error'
        assert 'Omit the unrequested test' in result.error_message
        assert await db.scalar(select(func.count()).select_from(TabularTableRow)) == before
        assert scheduled == []


@pytest.mark.asyncio
async def test_sourced_threshold_and_conversion_still_use_existing_evidence_and_methods():
    from cyrenza.tools.review_tools import _unsupported_thresholds

    ctx = ToolContext(tenant_id='tenant', user_id='user', workspace_id='account', db=AsyncMock(), redis=AsyncMock())
    assert not await _unsupported_thresholds([
        {'calculation':'absolute_gte', 'uses':['Variance','Sourced threshold']},
        {'calculation':'divide', 'uses':['Annual interest',12]},
    ], ctx)


@pytest.mark.asyncio
async def test_threshold_uses_only_current_applicable_governed_guidance(test_client):
    from cyrenza.models import FirmPolicyRuleRow, FirmPolicySetRow, FirmPolicyVersionRow
    from cyrenza.tools.review_tools import _unsupported_thresholds

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        common = {'tenant_id':'test-tenant-456', 'workspace_id':'test-ws-001'}
        db.add(FirmPolicySetRow(id='threshold-set', **common, name='Operating analysis', created_by_user_id='test-user-123'))
        await db.flush()
        version = FirmPolicyVersionRow(id='threshold-v1', **common, policy_set_id='threshold-set',
                                      version=1, status='active', scope={}, created_by_user_id='test-user-123')
        db.add(version)
        await db.flush()
        db.add(FirmPolicyRuleRow(id='threshold-rule', **common, policy_version_id='threshold-v1',
            rule_code='OPERATING_MATERIALITY', rule_type='threshold', category='operating_analysis',
            title='Operating materiality', description='Operating expenses only.', severity='information',
            definition={'path':'operating.variance_absolute','operator':'gte','value':1000}, failure_message='Report variance.'))
        await db.commit()
        questions = [{'calculation':'absolute_gte', 'uses':['Variance',1000]}]
        ctx = ToolContext(**common, user_id='test-user-123', db=db, redis=AsyncMock(),
                          user_instruction='Reconcile actual operating expenses against budget; identify material variances.')
        assert not await _unsupported_thresholds(questions, ctx)
        assert await _unsupported_thresholds([{'calculation':'absolute_gte','uses':['Variance',1]}], ctx)
        ctx.user_instruction = 'Compare lender proposals.'
        assert await _unsupported_thresholds(questions, ctx)
        ctx.user_instruction = 'Compare the constructed rent roll against the base lease.'
        assert await _unsupported_thresholds(questions, ctx)
        ctx.user_instruction = 'Explain the published operating materiality Standard.'
        assert await _unsupported_thresholds(questions, ctx)  # inspectable is not applicable
        ctx.user_instruction = 'Reconcile operating expenses against budget.'
        ctx.tenant_id = 'unrelated-tenant'
        assert await _unsupported_thresholds(questions, ctx)
        ctx.tenant_id = common['tenant_id']
        version.status = 'retired'
        await db.commit()
        assert await _unsupported_thresholds(questions, ctx)


def test_source_confirmed_missing_term_excludes_unknown_or_unrequired_cells():
    from cyrenza.tools.review_tools import _source_confirmed_missing_terms

    grid = {"rows": [{"row_id": "beta", "label": "Beta Bank"}],
            "columns": [{"column_id": "fee", "label": "Origination Fee"}],
            "cells": [{"row_id": "beta", "column_id": "fee", "value": None,
                       "execution_status": "completed", "is_stale": False,
                       "provenance_sources": [{"quoted_text": "Origination fee: to be confirmed by the lender.",
                           "source_locator": {"evidence_support_method": "explicit_unresolved_term"}}]}]}
    assert _source_confirmed_missing_terms(grid, {"fee"}) == [
        "Beta Bank — Origination Fee: Origination fee: to be confirmed by the lender."]
    assert _source_confirmed_missing_terms(grid, set()) == []
    grid["cells"][0]["provenance_sources"] = []
    assert _source_confirmed_missing_terms(grid, {"fee"}) == []


@pytest.mark.asyncio
async def test_same_turn_unconfirmed_required_term_stops_table_rework(test_client, monkeypatch):
    from sqlalchemy import select

    from cyrenza.models import TabularCellRow, TabularColumnRow, TabularRunRow, TabularSubjectRow

    monkeypatch.setattr('cyrenza.tools.tabular.schedule_tabular_run', lambda *_args: None)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        ctx = ToolContext(tenant_id='test-tenant-456', workspace_id='test-ws-001',
            user_id='test-user-123', tenant_role='user', db=db, redis=AsyncMock(),
            conversation_id='fee-comparison', message_id='one-instruction',
            user_instruction='Compare and recommend the lower origination fee.')
        first = await TabularAssistantTool().safe_execute({
            'instruction': 'Compare these lender proposals.',
            'subjects': [{'label': 'Beta Bank'}],
            'questions': [{'label': 'Origination Fee', 'instruction': 'Establish the fee.',
                           'answer_type': 'money', 'preference': 'lower'}],
        }, ctx)
        assert not first.is_error, first.error_message
        table_id = first.data['tabular_id']
        column = await db.scalar(select(TabularColumnRow).where(TabularColumnRow.tabular_id == table_id))
        row = await db.scalar(select(TabularSubjectRow).where(TabularSubjectRow.tabular_id == table_id))
        run = await db.scalar(select(TabularRunRow).where(TabularRunRow.tabular_id == table_id))
        run.status = 'partial'
        cell = await db.scalar(select(TabularCellRow).where(
            TabularCellRow.row_id == row.id, TabularCellRow.column_id == column.id))
        cell.value = None
        cell.execution_status = 'completed'
        cell.provenance_sources = [{
            'quoted_text': 'Origination fee: to be confirmed by the lender.',
            'source_locator': {'evidence_support_method': 'explicit_unresolved_term'},
        }]
        await db.commit()
        ctx.tool_results_this_turn['tabular'] = [{'tabular_id': table_id}]
        second = await TabularAssistantTool().safe_execute({
            'instruction': 'Add another fee question and rerun the table.',
            'tabular_id': table_id,
            'questions': [{'label': 'Origination Fee Again', 'instruction': 'Establish the fee.',
                           'answer_type': 'money'}],
        }, ctx)
        assert second.is_error and second.error_code == 'incomplete_basis'
        assert 'Beta Bank — Origination Fee' in second.error_message
        assert 'to be confirmed by the lender' in second.error_message
        columns = (await db.scalars(select(TabularColumnRow).where(
            TabularColumnRow.tabular_id == table_id))).all()
        assert len(columns) == 1


@pytest.mark.asyncio
async def test_one_instruction_constructs_subjects_questions_and_table(test_client) -> None:
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        scheduled: list[tuple[str, str]] = []
        with patch(
            "cyrenza.tools.tabular.schedule_tabular_run",
            lambda run_id, tenant_id: scheduled.append((run_id, tenant_id)),
        ):
            result = await TabularAssistantTool().safe_execute(
                {
                    "instruction": "Compare the base and downside acquisition scenarios.",
                    "subjects": [{"label": "Base"}, {"label": "Downside"}],
                    "questions": [
                        {
                            "label": "Scenario",
                            "instruction": "Use the supplied scenario name.",
                            "method": "source_fact",
                        },
                        {
                            "label": "NOI",
                            "instruction": "Establish the supported scenario NOI.",
                            "method": "source_fact",
                            "answer_type": "money",
                        },
                    ],
                },
                ToolContext(
                    tenant_id="test-tenant-456",
                    workspace_id="test-ws-001",
                    user_id="test-user-123",
                    db=session,
                    redis=AsyncMock(),
                    tenant_role="admin",
                    conversation_id="assistant-tabular-conversation",
                    message_id="assistant-tabular-instruction",
                    enforce_authorization=False,
                ),
            )

    assert result.is_error is False, result.error_message
    assert result.data["tabular_id"]
    assert {row["label"] for row in result.data["rows"]} == {"Base", "Downside"}
    assert {column["key"] for column in result.data["columns"]} == {
        "scenario",
        "noi",
    }

    assert len(scheduled) == 1
    assert result.data["cells"] == []
    assert result.data["previous_values_omitted"] is True
    assert result.data["current_result_available"] is False
    assert scheduled[0][1] == "test-tenant-456"
    assert result.data["execution"] == {
        "run_id": scheduled[0][0],
        "status": "queued",
        "durable": True,
        "completion_mode": "automatic",
        "user_action_required_to_finish": False,
    }
    assert result.presentation["reference"]["id"] == result.data["tabular_id"]
    assert "rows" not in result.presentation
    assert result.presentation["kind"] == "resource"
    live = normalize_assistant_presentation(result.presentation)
    assert live is not None
    restored = project_assistant_results([{"presentation": result.presentation}])
    assert restored[0]["presentation"] == live


def test_model_facing_tabular_contract_contains_no_operational_actions() -> None:
    properties = TabularAssistantTool().parameters["properties"]
    assert "action" not in properties
    for forbidden in (
        "add_row", "add_column", "sync_evidence", "run", "get_grid", "expected_version", "professional_work_id",
    ):
        assert forbidden not in properties


@pytest.mark.asyncio
async def test_repeated_unchanged_questions_preserve_cells_version_and_run(test_client, monkeypatch):
    from sqlalchemy import select

    from cyrenza.cre.tabular_structure import update_work_schedule_column
    from cyrenza.models import ProfessionalWorkRow, TabularCellRow, TabularColumnRow, TabularRunRow, TabularTableRow

    scheduled = []
    monkeypatch.setattr('cyrenza.tools.tabular.schedule_tabular_run', lambda *args: scheduled.append(args))
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        ctx = ToolContext(tenant_id='test-tenant-456', workspace_id='test-ws-001',
            user_id='test-user-123', tenant_role='user', db=db, redis=AsyncMock())
        questions = [
            {'label': 'Principal', 'instruction': 'Establish principal.', 'answer_type': 'money', 'currency': 'USD'},
            {'label': 'Scaled principal', 'instruction': 'Calculate twice principal.',
             'method': 'calculation', 'answer_type': 'money', 'currency': 'USD',
             'calculation': 'multiply', 'uses': ['Principal', 2]},
        ]
        tool = TabularAssistantTool()
        first = await tool.safe_execute({'instruction': 'Compare supplied terms.',
            'subjects': [{'label': 'Alpha Bank'}], 'questions': questions}, ctx)
        assert not first.is_error, first.error_message
        identifier = first.data['tabular_id']
        table = await db.get(TabularTableRow, identifier)
        run = await db.scalar(select(TabularRunRow).where(TabularRunRow.tabular_id == identifier))
        run.status = 'completed'
        cells = (await db.scalars(select(TabularCellRow).where(TabularCellRow.tabular_id == identifier))).all()
        for cell in cells:
            cell.value = 1000000
            cell.execution_status = 'completed'
            cell.is_stale = False
        await db.commit()
        version = table.version
        repeated = await tool.safe_execute({'instruction': 'Read the same comparison.',
            'tabular_id': identifier, 'questions': questions}, ctx)
        assert not repeated.is_error, repeated.error_message
        assert len(scheduled) == 1
        assert table.version == version
        assert all(cell.execution_status == 'completed' and not cell.is_stale for cell in cells)
        assert 'execution' not in repeated.data
        # The no-op still enforces the existing optimistic-write boundary.
        column = await db.scalar(select(TabularColumnRow).where(
            TabularColumnRow.tabular_id == identifier, TabularColumnRow.key == 'principal'))
        work = await db.get(ProfessionalWorkRow, table.professional_work_id)
        with pytest.raises(ValueError, match='changed; reload'):
            await update_work_schedule_column(db, work=work, review=table,
                column_id=column.id, user_id=ctx.user_id,
                changes={'expected_version': version - 1, 'label': column.label})
        changed_questions = [dict(questions[1], uses=['Principal', 3])]
        changed = await tool.safe_execute({'instruction': 'Calculate three times principal.',
            'tabular_id': identifier, 'questions': changed_questions}, ctx)
        assert not changed.is_error, changed.error_message
        assert table.version > version
        assert len(scheduled) == 2


@pytest.mark.asyncio
async def test_invalid_financial_method_is_rejected_before_assignment_creation():
    tool = TabularAssistantTool()
    ctx = ToolContext(tenant_id="tenant", workspace_id="account", user_id="user", db=AsyncMock(), redis=AsyncMock())
    with patch.object(tool._operations, "safe_execute", new_callable=AsyncMock) as execute:
        result = await tool.safe_execute({"instruction": "Compare monthly interest payments.",
            "questions": [{"label": "Monthly payment", "instruction": "Calculate the monthly interest-only payment.",
                "method": "calculation", "answer_type": "money", "currency": "USD",
                "calculation": "interest_only_payment", "uses": ["Annual rate"]}]}, ctx)
    assert result.is_error and result.error_code == "validation_error" and result.effect_not_started
    assert "exactly 2 operands" in result.error_message
    execute.assert_not_awaited()
    ctx.db.add.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("skip_intermediate", [False, True], ids=["next-version", "skipped-version"])
async def test_named_proposals_bind_evidence_once_without_recipe_columns(test_client, tmp_path, monkeypatch, skip_intermediate):
    import hashlib

    from sqlalchemy import select

    from cyrenza.config import get_settings
    from cyrenza.cre.tabular_structure import work_row_sources
    from cyrenza.models import TabularSubjectRow, TabularTableRow, VaultFileRow
    from cyrenza.vault.storage import store_artifact

    monkeypatch.setattr(get_settings(), 'storage_backend', 'local')
    monkeypatch.setattr(get_settings(), 'local_storage_path', str(tmp_path))
    monkeypatch.setattr('cyrenza.tools.tabular.schedule_tabular_run', lambda *_args: None)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        for label, identifier in [('Alpha Bank', 'alpha'), ('Beta Bank', 'beta')]:
            data = f'Lender: {label}\nPrincipal: USD 1,000,000'.encode()
            path, _ = await store_artifact(identifier, identifier+'.txt', data, 'test-tenant-456')
            db.add(VaultFileRow(id=identifier, tenant_id='test-tenant-456', workspace_id='test-ws-001',
                owner_id='test-user-123', filename=identifier+'.txt', document_type='txt', storage_path=path,
                status='ready', security_status='clean', size_bytes=len(data), content_hash=hashlib.sha256(data).hexdigest()))
        await db.commit()
        ctx = ToolContext(tenant_id='test-tenant-456', workspace_id='test-ws-001', user_id='test-user-123',
                          tenant_role='user', db=db, redis=AsyncMock(), vault_file_ids=('alpha', 'beta'))
        args = {'instruction': 'Compare these lender proposals.',
            'subjects': [{'label':'Alpha Bank','source_file_ids':['alpha']}, {'label':'Beta Bank','source_file_ids':['beta']}],
            'questions':[{'label':'Principal', 'instruction':'Establish the stated principal.', 'answer_type':'money'}]}
        result = await TabularAssistantTool().safe_execute(args, ctx)
        assert not result.is_error, result.error_message
        assert len(result.data['rows']) == 2
        assert len(result.data['columns']) == 1
        table = await db.get(TabularTableRow, result.data['tabular_id'])
        rows = (await db.scalars(select(TabularSubjectRow).where(TabularSubjectRow.tabular_id == table.id))).all()
        for row in rows:
            sources = await work_row_sources(db, row=row, review=table)
            assert sources
            assert all(row.label in source['content'] for source in sources)
        from cyrenza.pipeline.stream import _compact_tool_result_for_turn_log
        assert _compact_tool_result_for_turn_log('tabular', result.data) == [{'tabular_id':table.id}]
        # New exact file version keeps the named lender row, not a third offer.
        from cyrenza.cre.tabular_structure import bound_work_evidence_ids, sync_work_evidence_rows
        from cyrenza.cre.work_authority import admit_evidence
        from cyrenza.models import ProfessionalWorkRow

        original_ids = {row.label:row.id for row in rows}
        original = await db.get(VaultFileRow, 'alpha')
        original.is_latest = False
        if skip_intermediate:
            db.add(VaultFileRow(id='alpha-intermediate',tenant_id=ctx.tenant_id,workspace_id=ctx.workspace_id,
                owner_id=ctx.user_id,filename='alpha.txt',document_type='txt',storage_path=original.storage_path,
                size_bytes=original.size_bytes,content_hash=original.content_hash,status='ready',security_status='clean',
                version=2,parent_file_id='alpha',is_latest=False))
            await db.flush()
        revised = VaultFileRow(id='alpha-v2',tenant_id=ctx.tenant_id,workspace_id=ctx.workspace_id,owner_id=ctx.user_id,
            filename='alpha.txt',document_type='txt',storage_path=original.storage_path,size_bytes=original.size_bytes,
            content_hash=original.content_hash,status='ready',security_status='clean',
            version=3 if skip_intermediate else 2,parent_file_id='alpha-intermediate' if skip_intermediate else 'alpha')
        db.add(revised)
        await db.flush()
        work = await db.get(ProfessionalWorkRow, table.professional_work_id)
        current = await admit_evidence(db,work=work,user_id=ctx.user_id,caller_role='user',vault_file_id='alpha-v2',role='primary',reason='Explicit revised proposal')
        alpha = next(row for row in rows if row.label == 'Alpha Bank')
        original_basis = bound_work_evidence_ids(row=alpha,review=table)
        alpha.is_locked = True
        await db.flush()
        with pytest.raises(ValueError, match='authorized correction'):
            await sync_work_evidence_rows(db,work=work,review=table,user_id=ctx.user_id)
        assert bound_work_evidence_ids(row=alpha,review=table) == original_basis
        alpha.is_locked = False
        await db.flush()
        await sync_work_evidence_rows(db,work=work,review=table,user_id=ctx.user_id)
        await sync_work_evidence_rows(db,work=work,review=table,user_id=ctx.user_id)
        updated = (await db.scalars(select(TabularSubjectRow).where(TabularSubjectRow.tabular_id == table.id))).all()
        assert {row.label:row.id for row in updated} == original_ids
        alpha = next(row for row in updated if row.label == 'Alpha Bank')
        assert bound_work_evidence_ids(row=alpha,review=table) == [current.id]
        from cyrenza.cre.tabular import execute_calculation
        from cyrenza.models import TabularColumnRow

        ctx.vault_file_ids = ()
        instruction = {'instruction':'Calculate three times principal.', 'tabular_id':table.id,
            'questions':[{'label':'Scaled principal','instruction':'Scale the supplied principal.',
                          'answer_type':'money','method':'calculation','calculation':'multiply','uses':['Principal',2]}]}
        first = await TabularAssistantTool().safe_execute(instruction, ctx)
        assert not first.is_error, first.error_message
        instruction['questions'][0]['uses'] = ['Principal',3]
        revised_calculation = await TabularAssistantTool().safe_execute(instruction, ctx)
        assert not revised_calculation.is_error, revised_calculation.error_message
        calculated = await db.scalar(select(TabularColumnRow).where(TabularColumnRow.tabular_id==table.id,TabularColumnRow.key=='scaled_principal'))
        principal = await db.scalar(select(TabularColumnRow).where(TabularColumnRow.tabular_id==table.id,TabularColumnRow.key=='principal'))
        assert calculated.dependency_column_ids == [principal.id]
        assert execute_calculation(calculated.calculation,{principal.id:1000000}) == 3000000


@pytest.mark.asyncio
@pytest.mark.parametrize('subject_type', ['document', 'custom'])
async def test_source_revision_updates_existing_rows_even_when_new_row_already_admitted_it(test_client, tmp_path, monkeypatch, subject_type):
    import hashlib

    from sqlalchemy import select

    from cyrenza.config import get_settings
    from cyrenza.cre.tabular_structure import bound_work_evidence_ids, sync_work_evidence_rows
    from cyrenza.models import (
        ProfessionalWorkEvidenceRow,
        ProfessionalWorkRow,
        TabularRunRow,
        TabularSubjectRow,
        TabularTableRow,
        VaultFileRow,
    )
    from cyrenza.vault.storage import store_artifact

    monkeypatch.setattr(get_settings(), 'storage_backend', 'local')
    monkeypatch.setattr(get_settings(), 'local_storage_path', str(tmp_path))
    monkeypatch.setattr('cyrenza.tools.tabular.schedule_tabular_run', lambda *_args: None)
    async with test_client._transport.app.state.session_factory_test() as db:
        common = dict(tenant_id='test-tenant-456', workspace_id='test-ws-001', owner_id='test-user-123',
                      document_type='txt', status='ready', security_status='clean')
        for identifier in ['actual', 'budget']:
            content = f'{identifier}: Repairs and Insurance'.encode()
            path, _ = await store_artifact(identifier, identifier+'.txt', content, common['tenant_id'])
            db.add(VaultFileRow(id=identifier, **common, filename=identifier+'.txt', storage_path=path,
                size_bytes=len(content), content_hash=hashlib.sha256(content).hexdigest()))
        await db.commit()
        ctx = ToolContext(tenant_id=common['tenant_id'], workspace_id=common['workspace_id'], user_id=common['owner_id'],
            tenant_role='user', db=db, redis=AsyncMock(), message_id='initial-operating')
        first = await TabularAssistantTool().safe_execute({'instruction': 'Reconcile actual expenses against budget.',
            'subjects': [{'label': name, 'source_file_ids': ['actual', 'budget']} for name in ['Repairs', 'Insurance']],
            'questions': [{'label': 'Actual', 'instruction': 'Actual expense.', 'answer_type': 'money'}]}, ctx)
        assert not first.is_error, first.error_message
        table = await db.get(TabularTableRow, first.data['tabular_id'])
        table.row_subject_type = subject_type
        original = await db.get(VaultFileRow, 'actual')
        original.is_latest = False
        db.add(VaultFileRow(id='actual-v2', **common, filename='actual.txt', storage_path=original.storage_path,
            size_bytes=original.size_bytes, content_hash=original.content_hash, parent_file_id='actual', version=2))
        for run in (await db.scalars(select(TabularRunRow))).all():
            run.status = 'completed'
        await db.commit()
        original_ids = {row['label']: row['row_id'] for row in first.data['rows']}
        changed = await TabularAssistantTool().safe_execute({'instruction': 'Use corrected actuals and add Utilities.',
            'tabular_id': table.id, 'subjects': [{'label': 'Utilities', 'source_file_ids': ['actual-v2', 'budget']}]}, ctx)
        assert not changed.is_error, changed.error_message
        work = await db.get(ProfessionalWorkRow, table.professional_work_id)
        # Sync remains idempotent even though the new row already bound v2.
        await sync_work_evidence_rows(db, work=work, review=table, user_id=ctx.user_id)
        evidence = dict((await db.execute(select(ProfessionalWorkEvidenceRow.id, ProfessionalWorkEvidenceRow.vault_file_id)
            .where(ProfessionalWorkEvidenceRow.professional_work_id == work.id))).all())
        rows = (await db.scalars(select(TabularSubjectRow).where(TabularSubjectRow.tabular_id == table.id))).all()
        assert {row.label for row in rows} == {'Repairs', 'Insurance', 'Utilities'}
        for row in rows:
            if row.label in original_ids:
                assert row.id == original_ids[row.label]
            assert {evidence[item] for item in bound_work_evidence_ids(row=row, review=table)} == {'actual-v2', 'budget'}
        assert 'actual' in evidence.values()  # retained, never silently deleted


@pytest.mark.asyncio
async def test_rejected_source_revision_rolls_back_admission_and_retries_without_duplicates(test_client, tmp_path, monkeypatch):
    import hashlib

    from sqlalchemy import select

    from cyrenza.config import get_settings
    from cyrenza.cre.tabular_structure import bound_work_evidence_ids
    from cyrenza.models import (
        ProfessionalWorkEvidenceRow,
        ProfessionalWorkRow,
        TabularRunRow,
        TabularSubjectRow,
        TabularTableRow,
        VaultFileRow,
    )
    from cyrenza.vault.storage import store_artifact

    monkeypatch.setattr(get_settings(), "storage_backend", "local")
    monkeypatch.setattr(get_settings(), "local_storage_path", str(tmp_path))
    scheduled = []
    monkeypatch.setattr("cyrenza.tools.tabular.schedule_tabular_run", lambda *args: scheduled.append(args))
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        common = {"tenant_id": "test-tenant-456", "workspace_id": "test-ws-001", "owner_id": "test-user-123"}
        for lender in ("alpha", "beta"):
            content = f"Lender: {lender}\nPrincipal: USD 1,000,000".encode()
            path, _ = await store_artifact(f"revision-{lender}", f"{lender}.txt", content, common["tenant_id"])
            db.add(VaultFileRow(id=f"revision-{lender}", **common, filename=f"{lender}.txt", document_type="txt",
                storage_path=path, size_bytes=len(content), content_hash=hashlib.sha256(content).hexdigest(),
                status="ready", security_status="clean"))
        await db.commit()
        ctx = ToolContext(tenant_id=common["tenant_id"], workspace_id=common["workspace_id"], user_id=common["owner_id"],
            tenant_role="user", db=db, redis=AsyncMock(), message_id="revision-instruction")
        created = await TabularAssistantTool().safe_execute({"instruction": "Compare these lender proposals.",
            "subjects": [{"label": lender, "source_file_ids": [f"revision-{lender}"]} for lender in ("alpha", "beta")],
            "questions": [{"label": "Principal", "instruction": "Establish the stated principal.", "answer_type": "money"}]}, ctx)
        assert not created.is_error, created.error_message
        table_id = created.data["tabular_id"]
        table = await db.get(TabularTableRow, table_id)
        work = await db.get(ProfessionalWorkRow, table.professional_work_id)
        rows = (await db.scalars(select(TabularSubjectRow).where(TabularSubjectRow.tabular_id == table_id))).all()
        original_ids = {row.label: row.id for row in rows}
        original_basis = {row.id: bound_work_evidence_ids(row=row, review=table) for row in rows}
        for run in (await db.scalars(select(TabularRunRow))).all():
            run.status = "completed"
        await db.commit()
        alias = await TabularAssistantTool().safe_execute({"instruction": "Use the existing Beta proposal.",
            "tabular_id": table_id, "subjects": [{"label": "Beta Bank Proposal", "source_file_ids": ["revision-beta"]}]}, ctx)
        assert not alias.is_error, alias.error_message
        assert {row["row_id"] for row in alias.data["rows"]} == set(original_ids.values())
        assert len(scheduled) == 1
        for lender in ("alpha", "beta"):
            original = await db.get(VaultFileRow, f"revision-{lender}")
            original.is_latest = False
            db.add(VaultFileRow(id=f"revision-{lender}-v2", **common, filename=original.filename,
                document_type=original.document_type, storage_path=original.storage_path, size_bytes=original.size_bytes,
                content_hash=original.content_hash, status="ready", security_status="clean", version=2,
                parent_file_id=original.id))
        next(row for row in rows if row.label == "beta").is_locked = True
        for run in (await db.scalars(select(TabularRunRow))).all():
            run.status = "completed"
        await db.commit()
        original_version, original_work_version = table.version, work.version
        request = {"instruction": "Update the comparison with the revised proposals.", "tabular_id": table_id,
                   "vault_file_ids": ["revision-alpha-v2", "revision-beta-v2"]}
        rejected = await TabularAssistantTool().safe_execute(request, ctx)
        assert rejected.is_error and "authorized correction" in rejected.error_message
    async with factory() as db:
        table = await db.get(TabularTableRow, table_id)
        work = await db.get(ProfessionalWorkRow, table.professional_work_id)
        assert table.version == original_version and work.version == original_work_version
        evidence = (await db.scalars(select(ProfessionalWorkEvidenceRow).where(
            ProfessionalWorkEvidenceRow.professional_work_id == work.id))).all()
        assert {item.vault_file_id for item in evidence} == {"revision-alpha", "revision-beta"}
        rows = (await db.scalars(select(TabularSubjectRow).where(TabularSubjectRow.tabular_id == table_id))).all()
        assert {row.id: bound_work_evidence_ids(row=row, review=table) for row in rows} == original_basis
        assert len(scheduled) == 1
        next(row for row in rows if row.label == "beta").is_locked = False
        await db.commit()
        ctx.db = db
        revised = await TabularAssistantTool().safe_execute(request, ctx)
        assert not revised.is_error, revised.error_message
        assert {row["label"]: row["row_id"] for row in revised.data["rows"]} == original_ids
        assert len(scheduled) == 2
        for run in (await db.scalars(select(TabularRunRow))).all():
            run.status = "completed"
        await db.commit()
        repeated = await TabularAssistantTool().safe_execute(request, ctx)
        assert not repeated.is_error, repeated.error_message
        assert len(scheduled) == 2
        evidence = (await db.scalars(select(ProfessionalWorkEvidenceRow).where(
            ProfessionalWorkEvidenceRow.professional_work_id == table.professional_work_id))).all()
        assert len(evidence) == 4


def test_calculated_question_preserves_order_and_conversion_constants():
    from cyrenza.tools.review_tools import _question_column

    column = _question_column({'label':'Monthly interest', 'instruction':'Divide annual interest by 12.',
                               'method':'calculation', 'calculation':'divide', 'uses':['Annual interest',12]})
    assert column['dependency_column_keys'] == ['annual_interest']
    assert column['calculation'] == {'operation':'divide','operands':[{'column_key':'annual_interest'},{'constant':12}]}
    from cyrenza.cre.tabular import execute_calculation
    assert execute_calculation({'operation':'divide','operands':[{'constant':60000},{'constant':12}]}, {}) == 5000
    with pytest.raises(ValueError, match='exact integer'):
        _question_column({'label':'Monthly', 'instruction':'Annual divided by 12.', 'method':'calculation',
                          'calculation':'multiply','uses':['Annual interest',0.083333]})


def test_same_subject_subtraction_cannot_impersonate_a_between_subject_difference():
    from cyrenza.tools.review_tools import _question_column

    with pytest.raises(ValueError, match='same input'):
        _question_column({'label':'Rent roll minus lease', 'instruction':'Compare the two sources.',
            'method':'calculation', 'answer_type':'money', 'calculation':'subtract',
            'uses':['Monthly Base Rent', 'Monthly Base Rent']})
    valid = _question_column({'label':'Actual minus budget', 'instruction':'Reconcile expenses.',
        'method':'calculation', 'answer_type':'money', 'calculation':'subtract',
        'uses':['Actual', 'Budget']})
    assert valid['dependency_column_keys'] == ['actual','budget']


@pytest.mark.asyncio
async def test_assistant_cannot_leave_a_manual_assumption_column_for_the_user_to_fill(test_client, monkeypatch):
    scheduled = []
    monkeypatch.setattr('cyrenza.tools.tabular.schedule_tabular_run', lambda *args: scheduled.append(args))
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        result = await TabularAssistantTool().safe_execute({
            'instruction':'Organize these scenario assumptions.', 'subjects':[{'label':'Base'}, {'label':'Downside'}],
            'questions':[{'label':'Assumption', 'instruction':'Retain the professional assumption.', 'method':'assumption'}],
        }, ToolContext(tenant_id='test-tenant-456',workspace_id='test-ws-001',user_id='test-user-123',
                       tenant_role='user',db=db,redis=AsyncMock()))
        assert result.is_error
        assert 'parameter.questions[0].method must be one of' in result.error_message
        assert 'execution' not in result.data
        assert not scheduled
