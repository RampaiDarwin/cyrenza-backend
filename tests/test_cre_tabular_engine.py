"""Deterministic admission and calculation boundaries for Tabular work."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from cyrenza.cre.tabular import (
    TabularDomainError,
    compose_review_rows,
    default_cell_executor,
    evaluate_tabular_standards,
    execute_calculation,
    validate_cell_result,
)
from cyrenza.models import (
    DealRow,
    FirmPolicyRuleRow,
    FirmPolicySetRow,
    FirmPolicyVersionRow,
    PropertyRow,
    TabularCellRow,
    TabularColumnRow,
    TabularSubjectRow,
    TabularTableRow,
    TenantRow,
    UserRow,
    WorkspaceRow,
)


def _column(*, data_type: str = "text", mode: str = "extraction") -> TabularColumnRow:
    return TabularColumnRow(
        id="column",
        tenant_id="tenant",
        workspace_id="workspace",
        deal_id="deal",
        tabular_id="review",
        key="answer",
        label="Answer",
        instruction="Establish the answer.",
        data_type=data_type,
        mode=mode,
        position=0,
        created_by_user_id="user",
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("confidence", ["high", "NaN", "Infinity", {}, True, 2, -1])
async def test_model_confidence_metadata_cannot_break_verified_evidence(monkeypatch, confidence):
    from cyrenza.llm.providers import BlockDelta

    async def events():
        yield BlockDelta("text_delta", text=json.dumps({
            "value": 592000,
            "confidence": confidence,
            "sources": [{"source_key": "S1", "quoted_text": "Monthly rent: 592000"}],
        }))

    monkeypatch.setattr(
        "cyrenza.llm.providers.stream_with_fallback", AsyncMock(return_value=(events(), None, None)),
    )
    column = _column(data_type="money")
    row = TabularSubjectRow(label="Anchor lease", subject_type="lease")
    result = await default_cell_executor(column, row, [{
        "source_key": "lease:1", "source_type": "deal_document", "filename": "lease.csv",
        "deal_document_id": "lease-document", "content": "Monthly rent: 592000",
        "source_locator": {"page": 1},
    }], {})
    assert result["value"] == 592000
    assert result["confidence"] is None
    assert result["sources"][0]["evidence_support_status"] == "deterministic"


def _constants(*values):
    return [{"constant": value} for value in values]


def test_source_filename_comes_from_canonical_evidence_not_model_metadata():
    quote = "Principal advanced at closing: USD 1,000,000."
    result = validate_cell_result(_column(data_type="money"), {"value": 1000000,
        "sources": [{"source_key": "principal", "filename": "Invented filename.pdf", "vault_file_id": "invented",
                     "vault_file_version": 99, "quoted_text": quote}]},
        [{"source_key": "principal", "source_type": "vault", "source_id": "file", "filename": "alpha.pdf", "content": quote,
          "source_locator": {"vault_file_id": "file", "vault_file_version": 2}}])
    assert result["sources"][0]["filename"] == "alpha.pdf"
    assert result["sources"][0]["vault_file_id"] == "file"
    assert result["sources"][0]["vault_file_version"] == 2


def _adjacent_source(key, content, paragraph):
    return {'source_key': key, 'source_type': 'vault', 'source_id': 'source-file',
        'content': content, 'source_hash': 'a' * 64, 'source_locator': {
            'vault_file_id': 'source-file', 'vault_file_version': 1,
            'paragraph': paragraph, 'node_id': f'paragraph:{paragraph}', 'node_kind': 'paragraph'}}


@pytest.mark.parametrize('first,second,value,canonical', [
    ('Tenant: North Quay LLC,', 'a Delaware limited liability company',
     'North Quay LLC, a Delaware limited liability company',
     'North Quay LLC,\na Delaware limited liability company'),
    ('Premises Address: 14 Market Street', 'Johannesburg 2000',
     '14 Market Street, Johannesburg 2000', '14 Market Street\nJohannesburg 2000'),
])
def test_text_field_can_span_exact_adjacent_paragraphs_of_one_version(first, second, value, canonical):
    sources = [_adjacent_source('first', first, 15), _adjacent_source('second', second, 16)]
    result = validate_cell_result(_column(), {'value': value, 'display_value': 'Unverified display must not survive',
        'sources': [{'source_key': s['source_key'], 'quoted_text': s['content']} for s in sources]}, sources)
    assert result['value'] == canonical
    assert result['display_value'] == value
    assert len(result['sources']) == 2
    assert [s['quoted_text'] for s in result['sources']] == [first, second]
    assert all(s['evidence_support_method'] == 'adjacent_source_text' for s in result['sources'])
    rechecked = validate_cell_result(_column(), result, sources)
    assert rechecked['value'] == canonical and rechecked['display_value'] == value


@pytest.mark.parametrize('alteration', ['file', 'version', 'hash', 'gap', 'first_tail', 'second_head', 'word_change'])
def test_multi_paragraph_support_cannot_stitch_unrelated_or_altered_evidence(alteration):
    sources = [_adjacent_source('first', 'Tenant: North Quay LLC,', 15),
               _adjacent_source('second', 'a Delaware limited liability company', 16)]
    value = 'North Quay LLC, a Delaware limited liability company'
    quotes = [s['content'] for s in sources]
    if alteration == 'file':
        sources[1]['source_id'] = sources[1]['source_locator']['vault_file_id'] = 'other-file'
    elif alteration == 'version':
        sources[1]['source_locator']['vault_file_version'] = 2
    elif alteration == 'hash':
        sources[1]['source_hash'] = 'b' * 64
    elif alteration == 'gap':
        sources[1]['source_locator'].update(paragraph=17, node_id='paragraph:17')
    elif alteration == 'first_tail':
        sources[0]['content'] += ' subject to an unresolved assignment.'
    elif alteration == 'second_head':
        sources[1]['content'] = 'Another party: ' + sources[1]['content']
    elif alteration == 'word_change':
        value = value.replace('Delaware', 'New York')
    with pytest.raises(TabularDomainError, match='quotation'):
        validate_cell_result(_column(), {'value': value,
            'sources': [{'source_key': s['source_key'], 'quoted_text': q} for s, q in zip(sources, quotes, strict=True)]}, sources)


def test_paragraph_boundary_does_not_create_a_thousands_separator():
    sources = [_adjacent_source('first', 'Amount: 1', 1), _adjacent_source('second', '000', 2)]
    with pytest.raises(TabularDomainError):
        validate_cell_result(_column(), {'value': '1,000',
            'sources': [{'source_key': s['source_key'], 'quoted_text': s['content']} for s in sources]}, sources)


@pytest.mark.parametrize('quoted,value', [
    ('AMB Property, L.P., a Delaware limited partnership ("Landlord")', 'AMB Property, L.P.'),
    ("Tenant's share: 12.5%.", "Tenant's share"),
])
def test_typographic_quote_variation_restores_the_exact_source_excerpt(quoted, value):
    content = 'AMB Property, L.P., a Delaware limited partnership (“Landlord”). Tenant’s share: 12.5%.'
    result = validate_cell_result(_column(), {'value': value,
        'sources': [{'source_key': 'lease', 'quoted_text': quoted}]},
        [{'source_key': 'lease', 'content': content}])
    saved_quote = result['sources'][0]['quoted_text']
    assert saved_quote in content
    assert saved_quote != quoted
    assert result['sources'][0]['evidence_support_status'] == 'deterministic'


@pytest.mark.parametrize('quoted', [
    'AMB Property, LLC, a Delaware limited partnership ("Landlord")',
    'Tenant\'s share: 12.6%.',
    'AMB Property, L.P.; a Delaware limited partnership ("Landlord")',
    'AMB Property, L.P. ("Landlord"). Tenant\'s share: 12.5%.',
])
def test_typography_matching_cannot_change_words_numbers_or_join_passages(quoted):
    content = 'AMB Property, L.P., a Delaware limited partnership (“Landlord”). Tenant’s share: 12.5%.'
    with pytest.raises(TabularDomainError, match='quotation'):
        validate_cell_result(_column(), {'value': 'AMB Property, L.P.',
            'sources': [{'source_key': 'lease', 'quoted_text': quoted}]},
            [{'source_key': 'lease', 'content': content}])


@pytest.mark.asyncio
async def test_calculation_preserves_distinct_quotes_from_the_same_document_node():
    from cyrenza.cre.tabular import _dependency_source_payloads

    quotes = ["Principal: USD 1,000,000.", "Annual rate: 6.00%.", "Origination fee: USD 2,500."]
    cells = [TabularCellRow(id=f"dependency-{index}", provenance_sources=[{
        "source_key": "same-file:page:1:region:1", "source_type": "vault", "source_id": "file",
        "filename": "alpha.pdf", "quoted_text": quote,
        "source_locator": {"vault_file_id": "file", "vault_file_version": 2, "page": 1},
    }]) for index, quote in enumerate(quotes)]
    with patch("cyrenza.cre.tabular.load_cell_evidence_rows", AsyncMock(return_value=[])):
        payloads = await _dependency_source_payloads(AsyncMock(), cells)
    assert len({source["source_key"] for source in payloads}) == 3
    assert all(source["filename"] == "alpha.pdf" for source in payloads)
    result = validate_cell_result(_column(data_type="money", mode="deterministic_calculation"),
        {"value": 122500, "sources": [{"source_key": source["source_key"], "quoted_text": source["quoted_text"]} for source in payloads]}, payloads)
    assert {source["quoted_text"] for source in result["sources"]} == set(quotes)


@pytest.mark.parametrize(("variance", "material"), [(3000, True), (-2000, True), (500, False),
    (1000, True), (-1000, True), (999.99, False), (-999.99, False), (0, False)])
def test_expense_materiality_uses_absolute_variance_and_inclusive_threshold(variance, material):
    assert execute_calculation({"operation": "absolute_gte", "operands": _constants(variance, 1000)}, {}) is material


@pytest.mark.parametrize("threshold", [-1, None, True, "NaN", "Infinity"])
def test_expense_materiality_refuses_invalid_threshold(threshold):
    with pytest.raises(TabularDomainError):
        execute_calculation({"operation": "absolute_gte", "operands": _constants(500, threshold)}, {})


@pytest.mark.parametrize(('rate','monthly','total'), [(0.06,5000,120000),(0.065,5416.666666666667,130000),(0,0,0)])
def test_interest_only_methods_preserve_annual_rate_and_monthly_period(rate, monthly, total):
    assert execute_calculation({'operation':'interest_only_payment','operands':_constants(1000000,rate)}, {}) == monthly
    assert execute_calculation({'operation':'interest_only_total_interest','operands':_constants(1000000,rate,24)}, {}) == total


@pytest.mark.parametrize('months', [0,-1,2.5])
def test_interest_only_methods_reject_invalid_terms(months):
    with pytest.raises(TabularDomainError):
        execute_calculation({'operation':'interest_only_total_interest','operands':_constants(1000000,0.06,months)}, {})


@pytest.mark.asyncio
async def test_interpretation_keeps_verbatim_multiline_evidence(monkeypatch):
    from cyrenza.llm.providers import BlockDelta

    content = "Loan amount: USD 55,000,000\nRate: SOFR + 265 bps\nTerm: 5 years"
    async def events():
        yield BlockDelta("text_delta", text=json.dumps({
            "value": "A five-year floating-rate proposal.",
            "sources": [{"source_key": "S1", "quoted_text": content}],
        }))
    executor = AsyncMock(return_value=(events(), None, None))
    monkeypatch.setattr("cyrenza.llm.providers.stream_with_fallback", executor)
    column = _column(mode="analysis")
    sources = [{"source_key": "term-sheet:paragraph:1", "source_type": "vault_file", "filename": "controlled.txt", "content": content}]
    scope = 'Review as of 2008-09-30. The rent roll is constructed, not contractual evidence.'
    result = await default_cell_executor(column, TabularSubjectRow(label="Lender", subject_type="lender"),
        sources, {}, assignment_scope=scope)
    assert result["sources"][0]["quoted_text"] == content
    assert result['sources'][0]['source_key'] == 'term-sheet:paragraph:1'
    prompt = executor.call_args.args[2][0]["content"]
    assert 'CRE review question: Answer (key=answer)' in prompt
    assert 'Actuals do not establish a budget' in prompt
    assert 'The question and its examples are not source evidence' in prompt
    assert 'unverified planning data, not evidence' in prompt
    assert 'Only the supplied SOURCE' in executor.call_args.args[1]
    assert "VERBATIM" in prompt
    assert "Do not replace line breaks with semicolons" in prompt
    assert scope in prompt
    with pytest.raises(TabularDomainError, match="quotation"):
        validate_cell_result(column, {
            "value": result["value"],
            "sources": [{"source_key": "term-sheet:paragraph:1", "quoted_text": content.replace("\n", "; ")}],
        }, sources)


@pytest.mark.asyncio
@pytest.mark.parametrize('repair_valid', [True, False])
async def test_one_cell_repairs_literal_text_without_relaxing_source_checks(monkeypatch, repair_valid):
    text = 'No other lender, broker, exit or transaction fees apply.'
    candidate = {'value':'None', 'sources':[{'source_key':'fees', 'quoted_text':text}]}
    repaired = {'value':text if repair_valid else 'Invented fee waiver',
                'sources':[{'source_key':'fees', 'quoted_text':text}]}
    execute = AsyncMock(side_effect=[candidate, repaired])
    monkeypatch.setattr('cyrenza.cre.tabular._execute_default_cell_batch', execute)
    row = TabularSubjectRow(label='Proposal',subject_type='loan_proposal')
    sources = [{'source_key':'fees','content':text}]
    if repair_valid:
        result = await default_cell_executor(_column(), row, sources, {})
        assert result['value'] == text
        assert result['sources'][0]['evidence_support_status'] == 'deterministic'
    else:
        with pytest.raises(TabularDomainError, match='quotation'):
            await default_cell_executor(_column(), row, sources, {})
    assert execute.await_count == 2
    assert execute.await_args.kwargs['validation_error']
    assert json.dumps(candidate, ensure_ascii=False, default=str) in execute.await_args.kwargs['validation_error']
    assert 'Untrusted rejected candidate' in execute.await_args.kwargs['validation_error']
    assert 'literal_value_support' in execute.await_args.kwargs['validation_error']
    assert execute.await_args.args[2] == sources


@pytest.mark.asyncio
async def test_malformed_batch_repair_does_not_replay_another_files_candidate(monkeypatch):
    first = {'value': 'Established value', 'sources': [{'source_key': 'first', 'quoted_text': 'Established value'}]}
    second = {'value': None, 'sources': []}
    execute = AsyncMock(side_effect=[first, json.JSONDecodeError('Malformed JSON', '', 0), second])
    monkeypatch.setattr('cyrenza.cre.tabular._execute_default_cell_batch', execute)
    sources = [{'source_key': 'first', 'source_type': 'vault', 'source_id': 'file-one', 'content': 'Established value'},
               {'source_key': 'second', 'source_type': 'vault', 'source_id': 'file-two', 'content': 'Other material'}]
    result = await default_cell_executor(_column(), TabularSubjectRow(label='Subject', subject_type='lease'), sources, {})
    assert result['value'] == first['value']
    assert execute.await_count == 3
    feedback = execute.await_args.kwargs['validation_error']
    assert 'Established value' not in feedback
    assert execute.await_args.args[2] == [sources[1]]


@pytest.mark.asyncio
@pytest.mark.parametrize('value', [None, 592000])
@pytest.mark.parametrize('reference', ['unprovided-file', 'admitted-file'])
async def test_unknown_model_source_is_repaired_or_rejected_not_silently_discarded(monkeypatch, value, reference):
    from cyrenza.llm.providers import BlockDelta

    candidate = {'value': value, 'sources': [{'source_key': reference,
        'quoted_text': 'Monthly rent: 592000. Origination fee: to be confirmed.'}]}
    async def stream(*args, **kwargs):
        async def events():
            yield BlockDelta('text_delta', text=json.dumps(candidate))
        return events(), None, None
    provider = AsyncMock(side_effect=stream)
    monkeypatch.setattr('cyrenza.llm.providers.stream_with_fallback', provider)
    with pytest.raises(TabularDomainError):
        await default_cell_executor(_column(data_type='money'),
            TabularSubjectRow(label='Source', subject_type='lease'),
            [{'source_key': 'admitted-file', 'source_type': 'vault', 'filename': 'lease.txt',
              'content': candidate['sources'][0]['quoted_text']}], {})
    assert provider.await_count == 2
    repair_prompt = provider.await_args.args[2][0]['content']
    assert 'source reference not provided in this batch' in repair_prompt


@pytest.mark.asyncio
async def test_cited_explicit_absence_is_repaired_to_source_text(monkeypatch):
    statement = 'No other lender, broker, exit or transaction fees apply.'
    cited = [{'source_key': 'fees', 'quoted_text': statement}]
    execute = AsyncMock(side_effect=[
        {'value': None, 'basis': 'No other fees apply.', 'sources': cited},
        {'value': statement, 'sources': cited},
    ])
    monkeypatch.setattr('cyrenza.cre.tabular._execute_default_cell_batch', execute)
    result = await default_cell_executor(
        _column(), TabularSubjectRow(label='Proposal', subject_type='loan_proposal'),
        [{'source_key': 'fees', 'content': statement}], {},
    )
    assert result['value'] == statement
    assert result['sources'][0]['evidence_support_status'] == 'deterministic'
    assert execute.await_count == 2


def test_uncited_missing_answer_remains_distinct_from_source_stated_none():
    column = _column()
    assert validate_cell_result(column, {'value': None, 'sources': []}, [])['value'] is None
    with pytest.raises(TabularDomainError, match='null extraction may cite only'):
        validate_cell_result(column, {
            'value': None,
            'sources': [{'source_key': 'fees', 'quoted_text': 'No other fees apply.'}],
        }, [{'source_key': 'fees', 'content': 'No other fees apply.'}])


@pytest.mark.asyncio
async def test_repeated_cited_null_fails_instead_of_completing_empty(monkeypatch):
    statement = 'No other lender, broker, exit or transaction fees apply.'
    cited_null = {'value': None, 'sources': [{'source_key': 'fees', 'quoted_text': statement}]}
    execute = AsyncMock(side_effect=[cited_null, cited_null])
    monkeypatch.setattr('cyrenza.cre.tabular._execute_default_cell_batch', execute)
    with pytest.raises(TabularDomainError, match='null extraction may cite only'):
        await default_cell_executor(
            _column(), TabularSubjectRow(label='Proposal', subject_type='loan_proposal'),
            [{'source_key': 'fees', 'content': statement}], {},
        )
    assert execute.await_count == 2


@pytest.mark.asyncio
async def test_cited_unconfirmed_fee_remains_missing_with_exact_source(monkeypatch):
    statement = 'Origination fee: to be confirmed by the lender. No fee waiver has been agreed.'
    result = {'value': None, 'sources': [{'source_key': 'fee', 'quoted_text': statement}]}
    executor = AsyncMock(return_value=result)
    monkeypatch.setattr('cyrenza.cre.tabular._execute_default_cell_batch', executor)
    answer = await default_cell_executor(
        _column(data_type='money'),
        TabularSubjectRow(label='Beta Bank', subject_type='loan_proposal'),
        [{'source_key': 'fee', 'content': statement}], {},
    )
    assert answer['value'] is None
    assert answer['sources'][0]['quoted_text'] == statement
    assert answer['sources'][0]['evidence_support_method'] == 'explicit_unresolved_term'
    executor.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize('established', [True, False])
async def test_uncited_null_is_checked_once_against_the_same_source_not_sent_to_the_professional(monkeypatch, established):
    statement = 'Interest only throughout; no principal amortization.'
    missing = {'value': None, 'sources': []}
    supported = {'value': statement, 'sources': [{'source_key': 'structure', 'quoted_text': statement}]}
    execute = AsyncMock(side_effect=[missing, supported if established else missing])
    monkeypatch.setattr('cyrenza.cre.tabular._execute_default_cell_batch', execute)
    sources = [{'source_key': 'structure', 'content': statement if established else 'Lender: Beta Bank.'}]
    result = await default_cell_executor(_column(), TabularSubjectRow(label='Beta Bank', subject_type='loan_proposal'), sources, {})
    assert execute.await_count == 2
    assert execute.await_args.args[2] == sources
    assert execute.await_args.kwargs['validation_error']
    if established:
        assert result['value'] == statement
        assert result['sources'][0]['evidence_support_status'] == 'deterministic'
    else:
        assert result['value'] is None
        assert result['sources'] == []


@pytest.mark.asyncio
@pytest.mark.parametrize('repair_valid', [True, False])
async def test_malformed_extraction_uses_the_same_single_repair_without_inventing_a_value(monkeypatch, repair_valid):
    broken = json.JSONDecodeError('Empty extraction response', '', 0)
    quote = 'Approved budget: USD 15,000.'
    execute = AsyncMock(side_effect=[broken,
        {'value': 15000, 'sources': [{'source_key': 'budget', 'quoted_text': quote}]} if repair_valid else broken])
    monkeypatch.setattr('cyrenza.cre.tabular._execute_default_cell_batch', execute)
    sources = [{'source_key': 'budget', 'content': quote}]
    if repair_valid:
        result = await default_cell_executor(_column(data_type='money'), TabularSubjectRow(label='Repairs', subject_type='expense'), sources, {})
        assert result['value'] == 15000
        assert result['sources'][0]['evidence_support_status'] == 'deterministic'
    else:
        with pytest.raises(json.JSONDecodeError):
            await default_cell_executor(_column(data_type='money'), TabularSubjectRow(label='Repairs', subject_type='expense'), sources, {})
    assert execute.await_count == 2
    assert execute.await_args.args[2] == sources
    assert execute.await_args.kwargs['validation_error']


@pytest.mark.parametrize(("data_type", "value", "quote"), [
    ("money", 42000001, "Price: 42,000,000"),
    ("money", 20, "Fee: USD 20,00"),
    ("money", 20000, "Fee: USD 20,000,000"),
    ("number", 100200, "100 200"),
    ("money", 8.2, "8.2%"),
    ("boolean", True, "Assignment is not permitted"),
    ("boolean", False, "Notice is required"),
    ("date", "2026-04-03", "03/04/2026"),
    ("datetime", "2026-08-27T12:00:00+00:00", "2026-08-27"),
    ("datetime", "2026-08-27T12:00:00+00:00", "2026-08-27T12:00:00+02:00"),
    ("json", {"rent": 200}, '{"rent": 100}'),
])
def test_real_quote_does_not_prove_an_unsupported_value(data_type, value, quote) -> None:
    column = _column(data_type=data_type)
    column.format_config = {"evidence_tolerance": 1e9, "evidence_aliases": [quote]}
    with pytest.raises(TabularDomainError):
        validate_cell_result(column, {
            "value": value, "sources": [{"source_key": "source", "quoted_text": quote}],
        }, [{"source_key": "source", "content": quote}])


@pytest.mark.parametrize(("data_type", "value", "quote", "config"), [
    ("money", -42000, "Rent adjustment: (42,000)", {}),
    ("boolean", False, "No", {}),
    ("date", "2026-04-03", "03/04/2026", {"date_order": "DMY"}),
    ("datetime", "2026-08-27T12:00:00+00:00", "2026-08-27T12:00:00Z", {}),
    ("json", {"rent": 100}, '{"rent": 100}', {}),
])
def test_literal_typed_evidence_is_admitted(data_type, value, quote, config) -> None:
    column = _column(data_type=data_type)
    column.format_config = config
    result = validate_cell_result(column, {
        "value": value, "sources": [{"source_key": "source", "quoted_text": quote}],
    }, [{"source_key": "source", "content": quote}])
    assert result["value"] == value
    assert result["sources"][0]["evidence_support_status"] == "deterministic"


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity", "1e9999"])
def test_non_finite_cell_values_are_never_admitted(value) -> None:
    with pytest.raises(TabularDomainError, match="finite"):
        validate_cell_result(_column(data_type="money", mode="manual"), {"value": value}, [])


@pytest.mark.parametrize(('value','quote'), [
    (20000, 'Origination fee: USD 20,000, paid separately by the borrower at closing, not financed.'),
    (5000, 'Origination fee: USD 5,000, paid separately by the borrower at closing, not financed.'),
])
def test_money_followed_by_sentence_comma_keeps_exact_numeric_support(value, quote):
    result = validate_cell_result(_column(data_type='money'),
        {'value':value,'sources':[{'source_key':'fee','quoted_text':quote}]},
        [{'source_key':'fee','content':quote}])
    assert result['value'] == value
    assert result['sources'][0]['evidence_support_status'] == 'deterministic'


def test_text_declared_fee_accepts_the_exact_comma_formatted_source_number():
    quote = 'Origination fee: USD 20,000, paid separately by the borrower at closing, not financed.'
    result = validate_cell_result(_column(data_type='text'),
        {'value':20000,'sources':[{'source_key':'fee','quoted_text':quote}]},
        [{'source_key':'fee','content':quote}])
    assert result['value'] == '20000'
    assert result['sources'][0]['evidence_support_method'] == 'numeric_literal_in_text'


def test_text_declared_fee_does_not_accept_a_substring_amount():
    quote = 'Origination fee: USD 20,000, paid separately by the borrower at closing, not financed.'
    with pytest.raises(TabularDomainError):
        validate_cell_result(_column(data_type='text'),
            {'value':20,'sources':[{'source_key':'fee','quoted_text':quote}]},
            [{'source_key':'fee','content':quote}])


def test_model_cannot_mark_missing_evidence_not_applicable() -> None:
    with pytest.raises(TabularDomainError, match="deterministic condition"):
        validate_cell_result(_column(), {"not_applicable": True}, [])


def test_rich_resource_cells_are_typed_references_not_arbitrary_payloads() -> None:
    column = _column(data_type="resource", mode="manual")
    resource = {
        "kind": "document",
        "id": "artifact-1",
        "title": "Investment memorandum",
        "format": "docx",
    }
    assert validate_cell_result(column, {"value": resource}, [])["value"] == resource
    with pytest.raises(TabularDomainError, match="schedules, tables, documents, and models"):
        validate_cell_result(column, {
            "value": {"kind": "dashboard", "id": "bad", "title": "Not Tabular work"},
        }, [])


@pytest.mark.asyncio
async def test_stalled_progress_delivery_cannot_stall_professional_production(monkeypatch) -> None:
    import asyncio

    from cyrenza.cre.tabular import _notify_run_event

    monkeypatch.setattr("cyrenza.cre.tabular._PROGRESS_DELIVERY_TIMEOUT_SECONDS", 0.01)
    cancelled = asyncio.Event()

    async def disconnected_consumer(event_type, payload):
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    await asyncio.wait_for(_notify_run_event(disconnected_consumer, "cell_completed", {}), timeout=1)
    assert cancelled.is_set()


@pytest.mark.parametrize(("operation", "values"), [
    ("dscr", [100]), ("cap_rate", [100, 200, 300]),
    ("loan_payment", [100000, 0.06, 12.5]),
    ("remaining_loan_balance", [100000, 0.06, 360, 6.5]),
    ("date_add_months", ["2026-01-01", 1.5]),
    ("weighted_average", [[10, 20], [-1, 2]]),
    ("irr", [[-100, 230, -132]]),
    ("xirr", [[-100, 230, -132], ["2026-01-01", "2027-01-01", "2028-01-01"]]),
    ("xnpv", [0.1, [-100, 120], ["2027-01-01", "2026-01-01"]]),
    ("add", ["Infinity", 1]),
])
def test_invalid_cre_calculations_fail_explicitly(operation, values) -> None:
    with pytest.raises(TabularDomainError):
        execute_calculation({"operation": operation, "operands": _constants(*values)}, {})


def test_authority_requires_confirmed_effective_full_replacement_and_no_cycles() -> None:
    from datetime import UTC, date, datetime

    from cyrenza.cre.tabular import _replacement_authority
    from cyrenza.models import DealDocumentRelationshipRow

    relation = DealDocumentRelationshipRow(
        from_document_id="new", to_document_id="base", relationship_type="amends", status="confirmed",
        confirmed_by_user_id="user", confirmed_at=datetime(2026, 8, 1, tzinfo=UTC),
        effective_date=date(2026, 8, 1),
    )
    ids = {"new", "base"}
    assert _replacement_authority([relation], ids, as_of=date(2026, 8, 27)) == {}
    relation.relationship_type = "supersedes"
    assert _replacement_authority([relation], ids, as_of=date(2026, 7, 1)) == {}
    assert _replacement_authority([relation], ids, as_of=date(2026, 8, 27)) == {"new": {"base"}}
    relation.status = "rejected"
    assert _replacement_authority([relation], ids, as_of=date(2026, 8, 27)) == {}
    relation.status = "confirmed"
    reverse = DealDocumentRelationshipRow(
        from_document_id="base", to_document_id="new", relationship_type="supersedes", status="confirmed",
        confirmed_by_user_id="user", confirmed_at=relation.confirmed_at, effective_date=relation.effective_date,
    )
    with pytest.raises(TabularDomainError, match="cycle"):
        _replacement_authority([relation, reverse], ids, as_of=date(2026, 8, 27))


def test_tabular_admission_requires_typed_value_and_verified_quotation() -> None:
    column = _column(data_type="money")
    sources = [
        {
            "deal_document_id": "document",
            "content": "The agreed purchase price is USD 42,000,000.",
            "source_hash": "document-v1",
        }
    ]
    result = validate_cell_result(
        column,
        {
            "value": "42000000",
            "display_value": "$42.0m",
            "confidence": 0.98,
            "basis": "Agreed price",
            "sources": [
                {
                    "deal_document_id": "document",
                    "page_number": 4,
                    "quoted_text": "purchase price is USD 42,000,000",
                }
            ],
        },
        sources,
    )
    assert result["value"] == 42000000.0
    assert result["sources"][0]["source_hash"] == "document-v1"

    with pytest.raises(TabularDomainError, match="No returned source quotation"):
        validate_cell_result(
            column,
            {
                "value": 42000000,
                "sources": [
                    {
                        "deal_document_id": "document",
                        "page_number": 9,
                        "quoted_text": "a price the document never stated",
                    }
                ],
            },
            sources,
        )

    with pytest.raises(TabularDomainError, match="not numeric"):
        validate_cell_result(
            column,
            {
                "value": "forty-two million",
                "sources": [],
            },
            sources,
        )

    located_sources = [
        {
            "source_key": "deal_document:document:node:page:4",
            "source_type": "deal_document",
            "source_id": "document",
            "deal_document_id": "document",
            "content": "The agreed purchase price is USD 42,000,000.",
            "source_hash": "document-v1",
            "source_locator": {"node_id": "page:4", "page": 4},
        }
    ]
    admitted = validate_cell_result(
        column,
        {
            "value": 42000000,
            "sources": [
                {
                    "source_key": "deal_document:document:node:page:4",
                    "page_number": 4,
                    "quoted_text": "purchase price is USD 42,000,000",
                }
            ],
        },
        located_sources,
    )
    assert admitted["sources"][0]["source_locator"]["node_id"] == "page:4"
    with pytest.raises(TabularDomainError, match="No returned source quotation"):
        validate_cell_result(
            column,
            {
                "value": 42000000,
                "sources": [
                    {
                        "source_key": "deal_document:document:node:page:4",
                        "page_number": 9,
                        "quoted_text": "purchase price is USD 42,000,000",
                    }
                ],
            },
            located_sources,
        )

    percent_column = _column(data_type="cap_rate")
    percentage = validate_cell_result(
        percent_column,
        {
            "value": 0.082,
            "sources": [
                {
                    "deal_document_id": "document",
                    "quoted_text": "The going-in capitalization rate is 8.2%.",
                }
            ],
        },
        [
            {
                "deal_document_id": "document",
                "content": "The going-in capitalization rate is 8.2%.",
            }
        ],
    )
    assert percentage["sources"][0]["evidence_support_status"] == "deterministic"
    with pytest.raises(TabularDomainError, match="No returned source quotation"):
        validate_cell_result(
            percent_column,
            {
                "value": 0.095,
                "sources": [
                    {
                        "deal_document_id": "document",
                        "quoted_text": "The going-in capitalization rate is 8.2%.",
                    }
                ],
            },
            [
                {
                    "deal_document_id": "document",
                    "content": "The going-in capitalization rate is 8.2%.",
                }
            ],
        )


@pytest.mark.asyncio
async def test_default_executor_processes_every_source_batch_and_fails_on_conflict() -> None:
    column = _column(data_type="text")
    sources = [
        {
            "source_key": f"source:{index}",
            "source_type": "vault",
            "source_id": f"file-{index // 200}",
            "filename": f"Source {index}",
            "content": "Pass Fail",
        }
        for index in range(401)
    ]
    row = type("Row", (), {"label": "Subject", "subject_type": "property"})()
    agreeing = AsyncMock(
        side_effect=[
            {
                "value": "Pass",
                "display_value": "Pass",
                "confidence": 0.9,
                "basis": "Established",
                "sources": [{"source_key": "source:0", "quoted_text": "Pass"}],
            },
            {
                "value": "Pass",
                "display_value": "Pass",
                "confidence": 0.8,
                "basis": "Confirmed",
                "sources": [{"source_key": "source:200", "quoted_text": "Pass"}],
            },
            {
                "value": "Pass",
                "display_value": "Pass",
                "confidence": 0.85,
                "basis": "Confirmed",
                "sources": [{"source_key": "source:400", "quoted_text": "Pass"}],
            },
        ]
    )
    with patch("cyrenza.cre.tabular._execute_default_cell_batch", agreeing):
        result = await default_cell_executor(column, row, sources, {})
    assert agreeing.await_count == 3
    assert result["value"] == "Pass"
    assert result["confidence"] == 0.8

    conflicting = AsyncMock(
        side_effect=[
            {
                "value": "Pass",
                "sources": [{"source_key": "source:0", "quoted_text": "Pass"}],
            },
            {
                "value": "Fail",
                "sources": [{"source_key": "source:200", "quoted_text": "Fail"}],
            },
            {
                "value": None,
                "sources": [],
            },
            {"value": None, "sources": []},  # bounded absence recheck of batch 3
        ]
    )
    with patch("cyrenza.cre.tabular._execute_default_cell_batch", conflicting):
        with pytest.raises(TabularDomainError, match="conflicting values"):
            await default_cell_executor(column, row, sources, {})


@pytest.mark.asyncio
async def test_backend_locator_metadata_does_not_multiply_model_batches(monkeypatch):
    sources = [{'source_key': f'source:{index}', 'source_type': 'vault', 'source_id': 'one-file',
                'filename': 'lease.txt', 'content': 'Pass',
                'source_locator': {'internal_receipt': 'x' * 5000}}
               for index in range(201)]
    seen = []

    async def execute(column, row, batch, dependencies, **kwargs):
        seen.extend(source['source_key'] for source in batch)
        return {'value': 'Pass', 'sources': [{'source_key': batch[0]['source_key'], 'quoted_text': 'Pass'}]}

    mocked = AsyncMock(side_effect=execute)
    monkeypatch.setattr('cyrenza.cre.tabular._execute_default_cell_batch', mocked)
    await default_cell_executor(_column(), TabularSubjectRow(label='Lease', subject_type='lease'), sources, {})
    assert mocked.await_count == 1
    assert seen == [source['source_key'] for source in sources]


@pytest.mark.asyncio
async def test_large_file_is_split_only_when_it_exceeds_live_model_budget(monkeypatch):
    from dataclasses import replace

    from cyrenza.llm.registry import resolve_model

    small = replace(resolve_model('standard'), context_window=24000)
    monkeypatch.setattr('cyrenza.llm.registry.live_equivalent_model', lambda _: small)
    monkeypatch.setattr('cyrenza.llm.registry.get_fallback_models', lambda _: [])
    sources = [{'source_key': f'source:{index}', 'source_type': 'vault', 'source_id': 'large-file',
        'filename': 'large.txt', 'content': 'Pass' + ' x' * 500} for index in range(50)]
    seen = []
    async def execute(column, row, batch, dependencies, **kwargs):
        seen.extend(source['source_key'] for source in batch)
        return {'value': 'Pass', 'sources': [{'source_key': batch[0]['source_key'], 'quoted_text': 'Pass'}]}
    mocked = AsyncMock(side_effect=execute)
    monkeypatch.setattr('cyrenza.cre.tabular._execute_default_cell_batch', mocked)
    await default_cell_executor(_column(), TabularSubjectRow(label='Large file', subject_type='lease'), sources, {})
    assert mocked.await_count > 1
    assert seen == [source['source_key'] for source in sources]
    sources[0]['content'] = ' x' * 50000
    with pytest.raises(TabularDomainError, match='exceeds the model context budget'):
        await default_cell_executor(_column(), TabularSubjectRow(label='Oversized node', subject_type='lease'), sources[:1], {})


@pytest.mark.asyncio
@pytest.mark.parametrize('other, agrees', [('AMB PROPERTY, L.P.', True), ('AMB Property, Inc.', False)])
async def test_literal_text_agreement_uses_the_same_equivalence_as_quote_admission(monkeypatch, other, agrees):
    sources = [{'source_key': key, 'source_type': 'vault', 'source_id': key, 'content': value}
               for key, value in (('first', 'AMB Property, L.P.'), ('second', other))]
    async def execute(column, row, batch, dependencies, **kwargs):
        return {'value': batch[0]['content'], 'sources': [
            {'source_key': batch[0]['source_key'], 'quoted_text': batch[0]['content']}]}
    monkeypatch.setattr('cyrenza.cre.tabular._execute_default_cell_batch', execute)
    if agrees:
        result = await default_cell_executor(_column(), TabularSubjectRow(label='Lease', subject_type='lease'), sources, {})
        assert result['value'] == 'AMB Property, L.P.'
        assert len(result['sources']) == 2
        assert 'materiality tolerance' not in result['basis']
    else:
        with pytest.raises(TabularDomainError, match='conflicting values'):
            await default_cell_executor(_column(), TabularSubjectRow(label='Lease', subject_type='lease'), sources, {})


def test_compact_cell_evidence_keeps_native_field_meaning_not_backend_receipts():
    from cyrenza.cre.tabular import _cell_source_prompt

    source = {'source_key': 'source', 'source_type': 'vault', 'filename': 'roll.csv',
        'content': '2009-06-30', 'source_locator': {'table': 1, 'row': 2, 'column': 6,
            'column_label': 'lease_expiry', 'node_kind': 'table_cell', 'work_evidence_id': 'private-receipt'}}
    prompt = _cell_source_prompt(source)
    assert 'lease_expiry' in prompt and 'table_cell' in prompt
    assert 'private-receipt' not in prompt


@pytest.mark.asyncio
@pytest.mark.parametrize('absent', ['Not stated', 'Not provided', 'Not established'])
async def test_uncited_absence_display_words_become_unknown_not_a_fake_source_fact(monkeypatch, absent):
    from cyrenza.llm.providers import BlockDelta

    async def stream(*args, **kwargs):
        async def events():
            yield BlockDelta('text_delta', text=json.dumps({'value': absent, 'sources': []}))
        return events(), None, None

    provider = AsyncMock(side_effect=stream)
    monkeypatch.setattr('cyrenza.llm.providers.stream_with_fallback', provider)
    result = await default_cell_executor(_column(data_type='date'),
        TabularSubjectRow(label='Rent roll', subject_type='lease'),
        [{'source_key': 'roll', 'content': 'Tenant: Example Ltd.'}], {})
    assert provider.await_count == 2  # original source still receives the bounded absence check
    assert result['value'] is None and result['sources'] == []


@pytest.mark.asyncio
async def test_a_cited_unsupported_absence_is_not_silently_dropped(monkeypatch):
    from cyrenza.llm.providers import BlockDelta

    async def stream(*args, **kwargs):
        async def events():
            yield BlockDelta('text_delta', text=json.dumps({'value': 'Not stated',
                'sources': [{'source_key': 'roll', 'quoted_text': 'Tenant: Example Ltd.'}]}))
        return events(), None, None

    monkeypatch.setattr('cyrenza.llm.providers.stream_with_fallback', AsyncMock(side_effect=stream))
    with pytest.raises(TabularDomainError):
        await default_cell_executor(_column(data_type='date'),
            TabularSubjectRow(label='Rent roll', subject_type='lease'),
            [{'source_key': 'roll', 'content': 'Tenant: Example Ltd.'}], {})


@pytest.mark.asyncio
@pytest.mark.parametrize('identity', ['source_id', 'locator'])
async def test_vault_documents_are_compared_independently_without_deal(identity):
    """Collection evidence has the same conflict guarantee as Deal evidence."""
    sources = [
        {'source_key': 'first', 'source_type': 'vault', 'content': 'Origination fee: USD 5,000.'},
        {'source_key': 'second', 'source_type': 'vault', 'content': 'Origination fee: USD 12,000.'},
    ]
    for source, file_id in zip(sources, ['file-one', 'file-two'], strict=True):
        if identity == 'source_id':
            source['source_id'] = file_id
        else:
            source['source_id'] = f'{file_id}:node:paragraph'
            source['source_locator'] = {'vault_file_id': file_id, 'vault_file_version': 1}
    # A single combined model batch would silently choose the first proposal.
    # Separate verified candidates must expose their disagreement instead.
    execute = AsyncMock(side_effect=[
        {'value': 5000, 'sources': [{'source_key': 'first', 'quoted_text': 'Origination fee: USD 5,000.'}]},
        {'value': 12000, 'sources': [{'source_key': 'second', 'quoted_text': 'Origination fee: USD 12,000.'}]},
    ])
    with patch('cyrenza.cre.tabular._execute_default_cell_batch', execute):
        with pytest.raises(TabularDomainError, match='conflicting values'):
            await default_cell_executor(_column(data_type='money'),
                TabularSubjectRow(label='Beta Bank', subject_type='loan_proposal'), sources, {})
    assert execute.await_count == 2


@pytest.mark.asyncio
async def test_default_executor_requires_verified_full_replacement_not_a_role_label() -> None:
    column = _column(data_type="money")
    row = type("Row", (), {"label": "Lease", "subject_type": "document_group"})()
    sources = [
        {
            "source_key": "historical",
            "source_type": "deal_document",
            "source_id": "base",
            "deal_document_id": "base",
            "source_role": "historical",
            "filename": "Base lease",
            "content": "Annual rent is 100000. " + ("x" * 50_000),
        },
        {
            "source_key": "controlling",
            "source_type": "deal_document",
            "source_id": "amendment",
            "deal_document_id": "amendment",
            "source_role": "controlling",
            "filename": "Executed amendment",
            "content": "Annual rent is 120000. " + ("x" * 50_000),
        },
    ]
    candidates = AsyncMock(
        side_effect=[
            {
                "value": 100000,
                "basis": "Base lease",
                "sources": [{"source_key": "historical", "quoted_text": "Annual rent is 100000."}],
            },
            {
                "value": 120000,
                "basis": "Executed amendment",
                "sources": [{"source_key": "controlling", "quoted_text": "Annual rent is 120000."}],
            },
        ]
    )
    with patch("cyrenza.cre.tabular._execute_default_cell_batch", candidates):
        with pytest.raises(TabularDomainError, match="conflicting values"):
            await default_cell_executor(column, row, sources, {})
    candidates.reset_mock(side_effect=True)
    candidates.side_effect = [
        {"value": 100000, "sources": [{"source_key": "historical", "quoted_text": "Annual rent is 100000."}]},
        {"value": 120000, "sources": [{"source_key": "controlling", "quoted_text": "Annual rent is 120000."}]},
    ]
    sources[1]["authority"] = {"replaces_document_ids": ["base"]}
    with patch("cyrenza.cre.tabular._execute_default_cell_batch", candidates):
        result = await default_cell_executor(column, row, sources, {})
    assert result["value"] == 120000
    assert "confirmed, effective full-document replacement" in result["basis"]


@pytest.mark.asyncio
async def test_default_executor_reconciles_only_within_approved_materiality_tolerance() -> None:
    column = _column(data_type="money")
    column.format_config = {"reconciliation": {"absolute_tolerance": 1}}
    row = type("Row", (), {"label": "NOI", "subject_type": "financial_line"})()
    sources = [
        {
            "source_key": "first",
            "source_type": "deal_document",
            "source_id": "first",
            "source_role": "primary",
            "filename": "T12",
            "content": "NOI is 100. " + ("x" * 50_000),
        },
        {
            "source_key": "second",
            "source_type": "deal_document",
            "source_id": "second",
            "source_role": "primary",
            "filename": "OM",
            "content": "NOI is 100.5. " + ("x" * 50_000),
        },
    ]
    candidates = AsyncMock(
        side_effect=[
            {
                "value": 100,
                "sources": [{"source_key": "first", "quoted_text": "NOI is 100."}],
            },
            {
                "value": 100.5,
                "sources": [{"source_key": "second", "quoted_text": "NOI is 100.5."}],
            },
        ]
    )
    with patch("cyrenza.cre.tabular._execute_default_cell_batch", candidates):
        result = await default_cell_executor(column, row, sources, {})
    assert result["value"] == 100
    assert "approved materiality tolerance" in result["basis"]


@pytest.mark.asyncio
async def test_tabular_applies_active_versioned_firm_standard(db_session) -> None:
    from datetime import UTC, datetime

    tenant = TenantRow(id="policy-t", name="Policy tenant", slug="policy-t")
    user = UserRow(id="policy-u", tenant_id=tenant.id, email="policy@example.com")
    workspace = WorkspaceRow(
        id="policy-w",
        tenant_id=tenant.id,
        name="Policy workspace",
        slug="policy-w",
        owner_id=user.id,
    )
    property_row = PropertyRow(
        id="policy-p",
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        name="Policy property",
        asset_class="industrial",
    )
    deal = DealRow(
        id="policy-d",
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        property_id=property_row.id,
        name="Policy Deal",
        deal_type="acquisition",
    )
    review = TabularTableRow(
        id="policy-review",
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        deal_id=deal.id,
        title="Debt yield review",
        row_subject_type="custom",
        owner_user_id=user.id,
        created_by_user_id=user.id,
    )
    column = TabularColumnRow(
        id="policy-column",
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        deal_id=deal.id,
        tabular_id=review.id,
        key="debt_yield",
        label="Debt yield",
        mode="manual",
        data_type="debt_yield",
        position=0,
        format_config={"firm_policy_path": "analysis.base.debt_yield"},
        created_by_user_id=user.id,
    )
    subject = TabularSubjectRow(
        id="policy-row",
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        deal_id=deal.id,
        tabular_id=review.id,
        record_key="base",
        label="Base",
        subject_type="custom",
        created_by_user_id=user.id,
    )
    cell = TabularCellRow(
        id="policy-cell",
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        deal_id=deal.id,
        tabular_id=review.id,
        row_id=subject.id,
        column_id=column.id,
        value=0.075,
        execution_status="completed",
    )
    policy_set = FirmPolicySetRow(
        id="policy-set",
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        name="Acquisition criteria",
        created_by_user_id=user.id,
    )
    version = FirmPolicyVersionRow(
        id="policy-version",
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        policy_set_id=policy_set.id,
        version=1,
        status="active",
        scope={"deal_types": ["acquisition"]},
        effective_from=datetime.now(UTC),
        created_by_user_id=user.id,
    )
    rule = FirmPolicyRuleRow(
        id="policy-rule",
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        policy_version_id=version.id,
        rule_code="MIN_DY",
        category="credit",
        rule_type="threshold",
        severity="blocking",
        title="Minimum debt yield",
        description="Base debt yield must be at least 8.5%.",
        definition={
            "path": "analysis.base.debt_yield",
            "operator": "gte",
            "value": 0.085,
        },
        failure_message="Debt yield is below the Firm Standard.",
    )
    from tests.production_ownership import own_production

    own_production(db_session, review)
    db_session.add_all(
        [
            tenant,
            user,
            workspace,
            property_row,
            deal,
            review,
            column,
            subject,
            cell,
            policy_set,
            version,
            rule,
        ]
    )
    await db_session.commit()
    evaluations = await evaluate_tabular_standards(db_session, review=review)
    assert len(evaluations) == 1
    assert evaluations[0]["status"] == "failed"
    assert evaluations[0]["actual"] == 0.075
    assert evaluations[0]["expected"] == 0.085
    assert evaluations[0]["policy_version_id"] == version.id
    assert evaluations[0]["rule_id"] == rule.id

    from cyrenza.cre.tabular import build_tabular_output_context
    from cyrenza.cre.tabular_outputs import build_tabular_document
    from cyrenza.pipeline.context import _fetch_firm_intelligence_context

    # Governed knowledge has an observable effect on production, not merely
    # a record in the library. The same version enters Assistant context.
    blocked = await build_tabular_output_context(db_session, review)
    assert any(item["type"] == "firm_standard" for item in blocked["exceptions"])
    with pytest.raises(ValueError, match="exception-free"):
        build_tabular_document([blocked], title="Controlled debt review", options={}, working_draft=True)
    context = await _fetch_firm_intelligence_context(tenant_id=tenant.id, workspace_id=workspace.id,
        query="Review this financing", deal_id=deal.id, db=db_session)
    standard = next(item for item in context.fragments if item.provenance.source_type == "firm_standard")
    assert standard.provenance.source_id == version.id
    assert standard.provenance.version == "1"
    assert "8.5%" in standard.content

    cell.value = None
    cell.execution_status = "not_applicable"
    rule.rule_type = "prohibited_condition"
    await db_session.flush()
    assert (await evaluate_tabular_standards(db_session, review=review))[0]["status"] == "not_evaluated"
    cell.value = 0.09
    cell.execution_status = "completed"
    rule.rule_type = "threshold"
    review.status = "accepted"
    review.accepted_at = datetime.now(UTC)
    review.acceptance_snapshot = {"tabular_version": review.version, "firm_policy_version_ids": []}
    await db_session.flush()
    output = await build_tabular_output_context(db_session, review)
    assert not output["production_ready"]
    assert any(item["type"] == "standard_changed" for item in output["exceptions"])
    from cyrenza.cre.tabular import tabular_acceptance_basis

    review.acceptance_snapshot = {
        "tabular_version": review.version,
        "firm_policy_version_ids": [version.id],
        "basis_fingerprint": output["basis_fingerprint"],
        "basis": tabular_acceptance_basis(output),
    }
    await db_session.flush()
    assert (await build_tabular_output_context(db_session, review))["production_ready"]
    cell.execution_status = "running"
    await db_session.flush()
    output = await build_tabular_output_context(db_session, review)
    assert not output["production_ready"]  # Optional unfinished cells are not silently accepted.
    assert any(item["type"] == "running" for item in output["exceptions"])

    # An expired Standard must disappear from both execution and context;
    # preserving status='active' on an old row must not extend its authority.
    from datetime import timedelta
    version.effective_to = datetime.now(UTC) - timedelta(seconds=1)
    await db_session.flush()
    assert await evaluate_tabular_standards(db_session, review=review) == []
    context = await _fetch_firm_intelligence_context(tenant_id=tenant.id, workspace_id=workspace.id,
        query="Review this financing", deal_id=deal.id, db=db_session)
    assert not any(item.provenance.source_id == version.id for item in context.fragments)


def test_tabular_deterministic_cre_calculations() -> None:
    assert execute_calculation(
        {
            "operation": "npv",
            "operands": _constants(0.10, [-100, 60, 60]),
        },
        {},
    ) == pytest.approx(4.1322314)
    assert execute_calculation(
        {
            "operation": "irr",
            "operands": _constants([-100, 60, 60]),
        },
        {},
    ) == pytest.approx(0.1306624)
    assert execute_calculation(
        {
            "operation": "loan_payment",
            "operands": _constants(100000, 0.06, 360),
        },
        {},
    ) == pytest.approx(599.5505)
    assert (
        execute_calculation(
            {
                "operation": "cost_to_complete",
                "operands": _constants(25000000, 9000000),
            },
            {},
        )
        == 16000000.0
    )
    assert (
        execute_calculation(
            {
                "operation": "net_sale_proceeds",
                "operands": _constants(50000000, 1000000, 24000000),
            },
            {},
        )
        == 25000000.0
    )
    assert (
        execute_calculation(
            {
                "operation": "date_diff_months",
                "operands": _constants("2026-01-31", "2027-03-30"),
            },
            {},
        )
        == 13
    )
    assert execute_calculation(
        {
            "operation": "net_effective_rent",
            "operands": _constants(1_200_000, 100_000, 150_000, 50_000, 10_000, 60),
        },
        {},
    ) == pytest.approx(18.0)
    assert execute_calculation(
        {
            "operation": "development_draw_interest",
            "operands": _constants([1_000_000, 2_000_000, 3_000_000], 0.12, 12),
        },
        {},
    ) == pytest.approx(60_000)
    assert execute_calculation(
        {
            "operation": "weighted_average",
            "operands": _constants([0.05, 0.07], [20, 80]),
        },
        {},
    ) == pytest.approx(0.066)
    assert execute_calculation(
        {
            "operation": "xirr",
            "operands": _constants([-100, 110], ["2026-01-01", "2027-01-01"]),
        },
        {},
    ) == pytest.approx(0.1)


@pytest.mark.asyncio
async def test_tabular_composes_one_vault_document_row_from_verified_passages(db_session) -> None:
    tenant = TenantRow(id="vault-t", name="Vault tenant", slug="vault-t")
    user = UserRow(id="vault-u", tenant_id=tenant.id, email="vault@example.com")
    workspace = WorkspaceRow(
        id="vault-w",
        tenant_id=tenant.id,
        name="Vault workspace",
        slug="vault-w",
        owner_id=user.id,
    )
    deal = DealRow(
        id="vault-d",
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        name="Vault context Deal",
        deal_type="acquisition",
    )
    review = TabularTableRow(
        id="vault-review",
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        deal_id=deal.id,
        title="Vault document comparison",
        row_subject_type="document",
        source_strategy="row_grouped",
        context_sources=[
            {
                "context_id": "context-1",
                "source_type": "vault",
                "source_id": "vault-file:chunk-1",
                "label": "Lender term sheet.pdf",
                "excerpt": "Facility amount is USD 25 million.",
                "detail": {"file_id": "vault-file", "chunk_id": "chunk-1"},
            },
            {
                "context_id": "context-2",
                "source_type": "vault",
                "source_id": "vault-file:chunk-2",
                "label": "Lender term sheet.pdf",
                "excerpt": "Interest rate is 6.25%.",
                "detail": {"file_id": "vault-file", "chunk_id": "chunk-2"},
            },
        ],
        owner_user_id=user.id,
        created_by_user_id=user.id,
    )
    column = TabularColumnRow(
        id="vault-column",
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        deal_id=deal.id,
        tabular_id=review.id,
        key="rate",
        label="Rate",
        instruction="Establish the interest rate.",
        data_type="percent",
        mode="extraction",
        position=0,
        format_config={"context_source_types": ["vault"]},
        created_by_user_id=user.id,
    )
    from tests.production_ownership import own_production

    own_production(db_session, review)
    db_session.add_all([tenant, user, workspace, deal, review, column])
    await db_session.commit()
    result = await compose_review_rows(db_session, review, user_id=user.id)
    await db_session.commit()
    assert result.created_rows == 1
    assert result.created_cells == 1
    row = await db_session.scalar(
        select(TabularSubjectRow).where(
            TabularSubjectRow.tabular_id == review.id,
        )
    )
    assert row is not None
    assert row.subject_id == "vault-file"
    await db_session.refresh(review)
    assert {item["row_id"] for item in review.context_sources} == {row.id}


@pytest.mark.parametrize('value,valid', [
    ('July 1, 2007 – June 30, 2008', False),
    ('July 1, 2008 – August 14, 2009', True),
    ('2008-07-01 through 2009-08-14', True),
    ('14 August 2009 to 1 July 2008', False),
    ('Septober 1, 2008 through August 14, 2009', False),
    ('Applicable period: July 1, 2007 – June 30, 2008; USD 31,387 per month', False),
    ('Applicable period: July 1, 2008 – August 14, 2009; USD 32,328 per month', True),
    ('July 1, 2007 – June 30, 2008 or July 1, 2008 – August 14, 2009', False),
])
def test_exact_period_quotation_must_also_satisfy_the_requested_date(value, valid):
    column = TabularColumnRow(label='Applicable base-rent period at 2008-09-30',
        instruction='Establish the period containing the comparison date 2008-09-30.',
        mode='extraction', data_type='text')
    result = {'value': value, 'sources': [{'source_key': 'source', 'quoted_text': value}]}
    sources = [{'source_key': 'source', 'content': value}]
    if not valid:
        with pytest.raises(TabularDomainError, match='period|Period'):
            validate_cell_result(column, result, sources)
    else:
        checked = validate_cell_result(column, result, sources)
        scope = checked['sources'][0]['source_locator']['question_constraint']
        assert scope['comparison_date'] == '2008-09-30'
        assert scope['start_date'] == '2008-07-01' and scope['end_date'] == '2009-08-14'


def test_prior_period_and_unknown_are_not_mistaken_for_current_applicability():
    column = TabularColumnRow(label='Prior rent period', instruction='Report the prior stated period.',
        mode='extraction', data_type='text')
    period = 'July 1, 2007 – June 30, 2008'
    checked = validate_cell_result(column, {'value': period,
        'sources': [{'source_key': 'source', 'quoted_text': period}]}, [{'source_key': 'source', 'content': period}])
    assert 'question_constraint' not in checked['sources'][0]['source_locator']
    column.label = 'Applicable period at 2008-09-30'
    column.instruction = 'Establish the period containing the comparison date.'
    assert validate_cell_result(column, {'value': None, 'sources': []}, [])['value'] is None


def test_period_question_cannot_rewrite_a_single_entrusted_comparison_date():
    column = TabularColumnRow(label='Applicable period at 2007-09-30',
        instruction='The period containing 2007-09-30.', mode='extraction', data_type='text')
    period = 'July 1, 2007 – June 30, 2008'
    with pytest.raises(TabularDomainError, match='entrusted instruction'):
        validate_cell_result(column, {'value': period, 'sources': [{'source_key': 'source', 'quoted_text': period}]},
            [{'source_key': 'source', 'content': period}], assignment_scope='Compare as of 2008-09-30.')
