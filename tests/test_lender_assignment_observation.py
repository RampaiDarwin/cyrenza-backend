"""A model-written answer cannot satisfy the live assignment diagnostic."""
import json
import os

import pytest

from scripts.evaluate_lender_assignment import (
    configure,
    mechanical_checks,
    operating_expected,
    operating_source_bytes,
    public_turn_completed,
)


def test_prose_arithmetic_and_unbound_document_do_not_pass():
    checks = mechanical_checks({'messages':[{'content':'Alpha 140000; Beta 135000. Done.'}],
                                'documents':[{'metadata':{}}]})
    assert not any(checks.values())


def test_service_calculation_and_source_claims_are_separate_requirements():
    report = {'tables':[{'id':'table','columns':[{'id':'cost','label':'Total borrowing cost','mode':'deterministic_calculation'}],
        'rows':[{'id':'a','label':'Alpha Bank'}, {'id':'b','label':'Beta Bank'}],
        'cells':[{'row_id':'a','column_id':'cost','value':140000,'status':'completed'},
                 {'row_id':'b','column_id':'cost','value':135000,'status':'completed'}]}],
        'documents':[{'metadata':{'tabular_document':{'claims':[{'tabular_id':'table'}]}}}]}
    checks = mechanical_checks(report)
    assert checks['one_table_two_subjects']
    assert checks['correct_service_calculated_costs']
    assert checks['document_preserves_table_claims']
    assert not checks['professional_recommendation_adjudicated']
    report['tables'][0]['cells'][0]['value'] = 1440000
    assert not mechanical_checks(report)['correct_service_calculated_costs']


def _diagnostic_environment(monkeypatch):
    monkeypatch.setattr('scripts.run_local.load_repository_environment', lambda: None)
    for name in ('DATABASE_URL', 'WORKER_DATABASE_URL', 'IDENTITY_DATABASE_URL',
                 'PLATFORM_DATABASE_URL', 'MIGRATION_DATABASE_URL'):
        monkeypatch.setenv(name, 'postgresql+asyncpg://ordinary-role@localhost:5433/cyrenza_development')
    monkeypatch.delenv('CYRENZA_TEST_DB_URL', raising=False)
    monkeypatch.delenv('CYRENZA_WORKER_TEST_DB_URL', raising=False)
    # configure deliberately changes these within its diagnostic process.
    for name in ('STORAGE_BACKEND', 'LOCAL_STORAGE_PATH'):
        monkeypatch.setenv(name, 'test-original')


def test_live_diagnostic_uses_explicit_restricted_disposable_roles(monkeypatch, tmp_path):
    _diagnostic_environment(monkeypatch)
    target = 'cyrenza_assignment_test_roles'
    owner = f'postgresql+asyncpg://test-owner@localhost:5433/{target}'
    worker = f'postgresql+asyncpg://test-worker@localhost:5433/{target}'
    monkeypatch.setenv('CYRENZA_TEST_DB_URL', owner)
    monkeypatch.setenv('CYRENZA_WORKER_TEST_DB_URL', worker)
    storage = configure(target, tmp_path)
    assert storage.parent == tmp_path and storage.name.startswith('cyrenza-lender-evaluation-')
    assert os.environ['MIGRATION_DATABASE_URL'] == owner
    assert all(os.environ[key] == worker for key in ('DATABASE_URL', 'WORKER_DATABASE_URL',
        'IDENTITY_DATABASE_URL', 'PLATFORM_DATABASE_URL'))


@pytest.mark.parametrize('owner,worker', [
    ('postgresql+asyncpg://owner@localhost/cyrenza_assignment_test_roles', None),
    ('postgresql+asyncpg://owner@remote.example/cyrenza_assignment_test_roles',
     'postgresql+asyncpg://worker@remote.example/cyrenza_assignment_test_roles'),
    ('postgresql+asyncpg://owner@localhost/cyrenza_development',
     'postgresql+asyncpg://worker@localhost/cyrenza_development'),
    ('postgresql+asyncpg://owner@localhost/cyrenza_assignment_test_roles',
     'postgresql+asyncpg://owner@localhost/cyrenza_assignment_test_roles'),
])
def test_live_diagnostic_rejects_ambiguous_or_nonisolated_role_targets(monkeypatch, tmp_path, owner, worker):
    _diagnostic_environment(monkeypatch)
    monkeypatch.setenv('CYRENZA_TEST_DB_URL', owner)
    if worker:
        monkeypatch.setenv('CYRENZA_WORKER_TEST_DB_URL', worker)
    with pytest.raises(ValueError):
        configure('cyrenza_assignment_test_roles', tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('revised', [False, True])
def test_operating_package_truth_and_signed_calculation_checks_are_independent(revised):
    data = operating_source_bytes(revised=revised)
    assert b'Management fee: USD 7,500.' in data['budget']
    assert (b'Management fee: USD 7,500.' in data['actuals']) is revised
    expected = operating_expected(revised=revised)
    rows = [{'id': str(index), 'label': label} for index, label in enumerate(expected['variances_usd'])]
    cells = [{'row_id': row['id'], 'column_id': 'variance', 'value': expected['variances_usd'][row['label']],
        'status': 'completed'} for row in rows]
    report = {'case': 'operating', 'deal_context_ids': [], 'independent_expected': expected,
        'events': ['event: message_stop\nid: done\ndata: {"stop_reason":"end_turn"}\n\n'],
        'tables': [{'id': 'op-table', 'columns': [{'id': 'variance', 'label': 'Expense variance',
            'mode': 'deterministic_calculation'}], 'rows': rows, 'cells': cells}],
        'documents': [{'id': 'new-doc', 'format': 'docx', 'metadata': {'tabular_document': {
            'claims': [{'tabular_id': 'op-table'}]}}}]}
    checks = mechanical_checks(report)
    assert all(value for name, value in checks.items() if name != 'professional_commentary_adjudicated')
    assert checks['professional_commentary_adjudicated'] is False
    cells[-1]['value'] = 200
    assert not mechanical_checks(report)['correct_signed_service_variances']
    cells[-1]['value'] = False
    assert not mechanical_checks(report)['correct_signed_service_variances']
    cells[-1]['value'] = None
    assert not mechanical_checks(report)['correct_signed_service_variances']


@pytest.mark.parametrize('stop,error,budget,expected', [
    ('end_turn', False, False, True), ('error', False, False, False),
    ('end_turn', True, False, False), ('end_turn', False, True, False),
])
def test_saved_documents_do_not_replace_actual_assistant_completion(stop, error, budget, expected):
    events = ['event: message_stop\nid: stop\ndata: ' + json.dumps({'stop_reason': stop}) + '\n\n']
    if error:
        events.insert(0, 'event: stream_error\nid: failure\ndata: {"error_code":"failed"}\n\n')
    report = {'documents': [{'id': 'saved-but-not-proof'}], 'events': events,
        'provider_call_budget_exhausted': budget}
    assert public_turn_completed(report) is expected
    assert not public_turn_completed({'documents': report['documents']})
