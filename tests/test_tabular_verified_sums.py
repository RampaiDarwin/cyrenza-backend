"""Shared recorded arithmetic is not a new source fact or financial conclusion."""
import copy
import json
from unittest.mock import AsyncMock

import pytest

from cyrenza.cre.tabular_outputs import verified_column_sums, verified_relative_changes
from cyrenza.pipeline._chat_reviewer import _focused_table_basis, review_chat_response
from cyrenza.pipeline._tool_execution import _tabular_model_data


def _table():
    return {'tabular_id': 'operating', 'tabular_version': 2, 'exceptions': [],
        'columns': [{'key': 'variance', 'label': 'Expense variance', 'column_id': 'variance',
            'mode': 'deterministic_calculation', 'data_type': 'money', 'format': {'currency': 'USD'}}],
        'rows': [{'row_id': f'r{index}', 'label': label, 'values': {'variance': value},
            'cells': {'variance': {'cell_id': f'cell-{index}', 'revision_number': 2,
                'execution_status': 'completed', 'is_stale': False}}}
            for index, (label, value) in enumerate([('Repairs', 6500), ('Management fee', 1500), ('Utilities', -200)])]}


def test_signed_sum_retains_exact_cells_and_never_claims_economic_consolidation():
    table = _table()
    before = copy.deepcopy(table)
    total, = verified_column_sums(table)
    assert total['value'] == '7800' and total['currency'] == 'USD'
    assert [item['cell_id'] for item in total['inputs']] == ['cell-0', 'cell-1', 'cell-2']
    assert [item['value'] for item in total['inputs']] == ['6500', '1500', '-200']
    assert total['meaning'] == 'arithmetic_sum_of_listed_cells_not_verified_economic_consolidation'
    assert table == before


@pytest.mark.parametrize('change', ['missing', 'boolean', 'nan', 'stale', 'failed', 'flag', 'row_flag',
    'rejected', 'unquoted_extraction', 'unknown_currency', 'ratio', 'omitted', 'partial', 'duplicate'])
def test_incomplete_or_nonadditive_inputs_never_produce_a_total(change):
    table = _table()
    cell = table['rows'][0]['cells']['variance']
    if change in {'missing', 'boolean', 'nan'}:
        table['rows'][0]['values']['variance'] = {'missing': None, 'boolean': True, 'nan': 'NaN'}[change]
    elif change == 'stale':
        cell['is_stale'] = True
    elif change == 'failed':
        cell['execution_status'] = 'failed'
    elif change == 'flag':
        cell['flag'] = 'conflict'
    elif change == 'row_flag':
        table['rows'][0]['flag'] = 'conflict'
    elif change == 'rejected':
        cell['review_status'] = 'rejected'
    elif change == 'unquoted_extraction':
        table['columns'][0]['mode'] = 'extraction'
    elif change == 'unknown_currency':
        table['columns'][0]['format'] = {}
    elif change == 'ratio':
        table['columns'][0]['data_type'] = 'percent'
    elif change == 'omitted':
        table['omitted_rows'] = 1
    elif change == 'partial':
        table['total_rows'] = 4
    else:
        table['rows'][1]['row_id'] = table['rows'][0]['row_id']
    assert verified_column_sums(table) == []


def test_model_projection_and_reviewer_receive_identical_recorded_sums():
    table = _table()
    raw = {'rows': table['rows'], 'columns': table['columns'], 'cells': [
        {**row['cells']['variance'], 'row_id': row['row_id'], 'column_id': 'variance',
            'value': row['values']['variance']} for row in table['rows']]}
    assert _tabular_model_data(raw)['verified_column_sums'] == verified_column_sums(table)
    assert _focused_table_basis(table, 'Explain the recorded variances.')['verified_column_sums'] == verified_column_sums(table)


def _changes():
    table = _table()
    table['columns'] = [
        {'column_id': key, 'key': key, 'label': key, 'mode': 'manual',
            'data_type': 'money', 'format': {'currency': 'USD'}} for key in ('actual', 'budget', 'variance')]
    table['columns'][-1].update(mode='deterministic_calculation', calculation={
        'operation': 'subtract', 'operands': [{'column_id': 'actual'}, {'column_id': 'budget'}]})
    for row, actual, budget in zip(table['rows'], (18500, 9000, 8000), (12000, 7500, 8200), strict=True):
        row['values'].update(actual=actual, budget=budget)
        row['cells'].update({key: {'cell_id': row['row_id'] + key, 'revision_number': 1,
            'execution_status': 'completed'} for key in ('actual', 'budget')})
    return table


def test_relative_movements_use_existing_method_and_exact_denominator_not_labels():
    changes = verified_relative_changes(_changes())
    assert changes[0]['rounded_percent'] == ['54', '54.2', '54.17']
    assert changes[1]['percent'] == '20.0'
    assert changes[2]['rounded_percent'] == ['-2', '-2.4', '-2.44']
    assert all(item['meaning'] == 'arithmetic_relative_movement_not_cause_materiality_or_forecast' for item in changes)


@pytest.mark.parametrize('change', ['zero', 'stale', 'currency', 'unsupported_method'])
def test_relative_change_never_invents_denominator_or_uses_unaligned_inputs(change):
    table = _changes()
    if change == 'zero':
        for row in table['rows']:
            row['values']['budget'] = 0
    elif change == 'stale':
        for row in table['rows']:
            row['cells']['budget']['is_stale'] = True
    elif change == 'currency':
        table['columns'][0]['format']['currency'] = 'EUR'
    else:
        table['columns'][-1]['calculation']['operation'] = 'add'
    assert verified_relative_changes(table) == []


@pytest.mark.asyncio
async def test_percentage_is_checked_against_recorded_movement_without_an_extra_model_calculation():
    judge = AsyncMock(return_value=json.dumps({'passed': True, 'issues': []}))
    verdict = await review_chat_response(assistant_text='Repairs were USD 6,500, or 54% above budget.',
        evidence={'current_tables': [_focused_table_basis(_changes(), 'Repairs')]}, stream_fn=judge)
    assert verdict.passed
    bad = await review_chat_response(assistant_text='Repairs were 55% above budget.',
        evidence={'current_tables': [_focused_table_basis(_changes(), 'Repairs')]}, stream_fn=judge)
    assert not bad.passed


@pytest.mark.asyncio
@pytest.mark.parametrize('amount,passed', [(7800, True), (7600, False)])
async def test_prose_accepts_only_computed_sum_while_judge_still_checks_its_meaning(amount, passed):
    judge = AsyncMock(return_value=json.dumps({'passed': True, 'issues': []}))
    verdict = await review_chat_response(assistant_text=f'The sum across the three listed expense variances is USD {amount}.',
        evidence={'current_tables': [_focused_table_basis(_table(), '')]}, stream_fn=judge)
    assert verdict.passed is passed
    if passed:
        payload = json.loads(judge.await_args.kwargs['messages'][0]['content'])
        total, = payload['basis']['current_tables'][0]['verified_column_sums']
        assert total['value'] == '7800' and len(total['inputs']) == 3
        assert 'do not' in judge.await_args.kwargs['system_prompt'].casefold()
    else:
        judge.assert_not_awaited()
