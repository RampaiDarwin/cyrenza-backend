"""Accepted work becomes real DOCX/PDF bytes and inspectable claims."""

import copy
import io

import pytest

from cyrenza.cre.tabular_outputs import build_tabular_document


def _context():
    return {
        "tabular_id": "review", "tabular_version": 3, "title": "Lender terms", "production_ready": True,
        "columns": [{"column_id": "rate", "key": "rate", "label": "All-in rate", "data_type": "percent",
                     "mode": "deterministic_calculation", "calculation": {"operation": "add"},
                     "format": {"ranking": "lower"}},
                    {"column_id": "condition", "key": "condition", "label": "Conditions", "data_type": "text",
                     "mode": "analysis", "format": {}}],
        "rows": [
            {"row_id": name, "label": name, "values": {"rate": rate, "condition": "Subject to credit approval"},
             "cells": {"rate": {"cell_id": name + "rate", "revision_number": 2}},
             "sources": {"rate": [{"vault_file_id": name + "file", "filename": name + ".pdf", "page_number": 1,
                                    "source_hash": "a" * 64, "quoted_text": "Spread: 2.5% plus reference rate",
                                    "source_locator": {"page": 1}}]}}
            for name, rate in [("Bank A", 0.0625), ("Bank B", 0.07)]
        ],
        "firm_standard_evaluations": [{"row_id": "Bank B", "column_id": "rate", "rule_id": "rate-limit",
                                       "status": "failed", "severity": "advisory", "message": "Above target rate"}],
    }


@pytest.mark.parametrize('condition', ['current', 'stale', 'failed', 'missing_source', 'flagged'])
def test_field_coverage_is_calculated_from_current_supported_cells(condition):
    from cyrenza.cre.tabular_outputs import verified_field_coverage

    columns = [{'key': f'q{index}', 'label': f'Question {index}', 'mode': 'extraction'} for index in range(9)]
    rows = [{'row_id': label, 'label': label,
        'values': {column['key']: None if label == 'Supplement' and index < 4 else 0
                   for index, column in enumerate(columns)},
        'cells': {column['key']: {'execution_status': 'completed'} for column in columns},
        'sources': {column['key']: [{'quoted_text': '0'}] for index, column in enumerate(columns)
                    if not (label == 'Supplement' and index < 4)}} for label in ('Primary', 'Supplement')]
    if condition == 'stale':
        rows[0]['cells']['q5']['is_stale'] = True
    elif condition == 'failed':
        rows[0]['cells']['q5']['execution_status'] = 'failed'
    elif condition == 'missing_source':
        rows[0]['sources']['q5'] = []
    elif condition == 'flagged':
        rows[0]['cells']['q5']['flag'] = 'conflict'
    coverage = verified_field_coverage({'columns': columns, 'rows': rows})
    assert coverage['field_count'] == 9 and coverage['subject_count'] == 2
    assert coverage['established_in_some'] == {'count': 4, 'fields': [f'Question {index}' for index in range(4)]}
    assert coverage['established_in_all']['count'] == (5 if condition == 'current' else 4)
    assert coverage['unestablished_in_all']['count'] == 0
    assert coverage['unresolved']['count'] == (0 if condition == 'current' else 1)
    assert sum(coverage[group]['count'] for group in
               ('established_in_all', 'established_in_some', 'unestablished_in_all', 'unresolved')) == 9


def test_printed_selection_and_assistant_share_internal_coverage_without_another_report_panel():
    from cyrenza.cre.tabular_outputs import rendered_document_basis, verified_field_coverage

    context = _context()
    document = build_tabular_document([context], title='Selected terms', options={
        'selection': {'review': {'column_keys': ['rate']}}})
    coverage, = document['manifest']['selected_field_coverage']
    assert coverage == {'tabular_id': 'review', 'tabular_version': 3,
        **verified_field_coverage({'columns': context['columns'][:1], 'rows': context['rows']})}
    assert rendered_document_basis(document['manifest'])['selected_field_coverage'] == [coverage]
    assert 'Selected field coverage' not in document['artifact']['content']


def test_pdf_section_heading_stays_with_its_first_paragraph():
    import fitz

    from cyrenza.tools.create_artifact import _create_pdf

    # Sweep the actual page boundary, rather than depend on one accidental
    # title length or font metric. The gap after a heading must not end its
    # keep-with-next chain before the paragraph.
    for lines in range(22, 38):
        data = _create_pdf('Controlled pagination', '', sections=[
            {'title': 'Comparison', 'content': '\n\n'.join(['Recorded source value.'] * lines)},
            {'title': 'Recommendation section', 'content': 'Recommendation paragraph begins here. ' * 12},
        ])
        with fitz.open(stream=data, filetype='pdf') as document:
            pages = [page.get_text() for page in document]
        heading_page = next(index for index, text in enumerate(pages) if 'Recommendation section' in text)
        paragraph_page = next(index for index, text in enumerate(pages) if 'Recommendation paragraph begins here.' in text)
        assert heading_page == paragraph_page


@pytest.mark.parametrize("output_format", ["docx", "pdf"])
def test_documents_render_real_values_sources_and_claim_types(output_format):
    from cyrenza.tools._artifact_helpers import _should_run_synthesis
    from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec

    document = build_tabular_document([_context()], title="Financing comparison", options={"format": output_format})
    request = document["artifact"]
    assert not _should_run_synthesis(request)
    data = RENDERERS[output_format].render(RenderSpec(title=request["title"], content=request["content"],
                                                   sections=request["sections"]))
    if output_format == "docx":
        from docx import Document

        text = "\n".join(paragraph.text for paragraph in Document(io.BytesIO(data)).paragraphs)
    else:
        import fitz

        with fitz.open(stream=data, filetype="pdf") as pdf:
            text = "\n".join(page.get_text() for page in pdf)
    assert "6.25%" in text
    assert "Bank A.pdf" in text
    assert "Spread: 2.5% plus reference rate" in text
    assert "E1" in text
    assert document["manifest"]["claims"][0]["kind"] == "calculation"
    assert document["manifest"]["claims"][0]["cell"]["revision_number"] == 2
    assert document["manifest"]["claims"][1]["kind"] == "interpretation"
    assert not document["manifest"]["human_decision"]


def test_recommendation_uses_accepted_criterion_and_handles_ties_without_inventing_winner():
    context = _context()
    context["rows"][1]["values"]["rate"] = 0.0625
    options = {"kind": "recommendation", "ranking": {"tabular_id": "review", "column_key": "rate"}}
    result = build_tabular_document([context], title="Lender review", options=options)
    content = result["artifact"]["content"]
    assert "tie for the leading position" in content
    assert "not an overall investment or credit recommendation" in content
    context["columns"][0]["format"] = {}
    with pytest.raises(ValueError, match="accepted ranking"):
        build_tabular_document([context], title="Lender review", options=options)


def test_working_draft_does_not_weaken_accepted_output_gate():
    context = _context()
    context["production_ready"] = False
    context["exceptions"] = []
    with pytest.raises(ValueError, match="accepted"):
        build_tabular_document([context], title="Terms", options={})
    draft = build_tabular_document([context], title="Terms", options={}, working_draft=True)
    assert draft["manifest"]["working_draft"]
    assert all(claim["support"] == "unreviewed_schedule" for claim in draft["manifest"]["claims"])
    assert "selected accepted schedules" not in draft["artifact"]["content"]
    context["exceptions"] = [{"type":"missing_required_value"}]
    with pytest.raises(ValueError, match="exception-free"):
        build_tabular_document([context], title="Terms", options={}, working_draft=True)


def test_calculation_register_preserves_recorded_method_and_inputs():
    context = _context()
    context["rows"][0]["cells"]["rate"]["basis"] = "Add\nReference rate: 0.0375\nSpread: 0.025"
    document = build_tabular_document([context], title="Terms", options={})
    assert "Method and inputs: Add; Reference rate: 0.0375; Spread: 0.025" in document["artifact"]["content"]


def test_rate_difference_is_percentage_points_not_relative_percentage_savings():
    context = _context()
    for row in context['rows']:
        row['cells']['rate']['execution_status'] = 'completed'
    document = build_tabular_document([context], title='Rate comparison', options={})
    assert 'Absolute difference: 0.75 percentage points' in document['artifact']['content']
    claim = next(claim for claim in document['manifest']['claims'] if claim.get('input_claim_ids'))
    assert claim['value'] == '0.0075'
    assert claim['display_value'] == '0.75 percentage points'


def test_comparison_document_explains_verified_differences_and_marks_absence_as_unknown():
    context = _context()
    context['columns'] = [
        {'column_id': 'rent', 'key': 'rent', 'label': 'Monthly rent', 'mode': 'extraction',
         'data_type': 'money', 'format': {'currency': 'USD'}},
        {'column_id': 'expiry', 'key': 'expiry', 'label': 'Expiration', 'mode': 'extraction',
         'data_type': 'date', 'format': {}},
        {'column_id': 'issuer', 'key': 'issuer', 'label': 'Issuer', 'mode': 'extraction',
         'data_type': 'text', 'format': {}},
    ]
    for row, rent, expiry, issuer in zip(context['rows'], (1200, 1150),
            ('2030-01-31', '2030-01-01'), ('Named issuer', None), strict=True):
        row['values'] = {'rent': rent, 'expiry': expiry, 'issuer': issuer}
        row['cells'] = {key: {'execution_status': 'completed', 'revision_number': 1}
                        for key in row['values']}
        row['sources'] = {key: [{'filename': row['label'] + '.pdf',
            'vault_file_id': row['label'] + 'file', 'quoted_text': str(value)}]
            for key, value in row['values'].items() if value is not None}
    document = build_tabular_document([context], title='Source comparison', options={})
    content = document['artifact']['content']
    assert 'Verified differences' in content
    assert 'USD 50.00' in content
    assert '30 calendar days' in content
    assert 'calendar days calendar days' not in content
    absent = next(claim for claim in document['manifest']['claims']
                  if claim.get('row_id') == 'Bank B' and claim.get('column_key') == 'issuer')
    assert absent['kind'] == 'unestablished'
    derived = [claim for claim in document['manifest']['claims'] if claim.get('input_claim_ids')]
    assert len(derived) == 2
    assert all(claim['kind'] == 'calculation' and len(claim['input_claim_ids']) == 2 for claim in derived)
    assert all(len(claim['sources']) == 2 for claim in derived)
    assert 'cause is not established' in content
    # No comparison of a selected subset against an omitted subject.
    selected = build_tabular_document([context], title='Extract', options={
        'selection': {'review': {'row_ids': ['Bank A']}}})
    assert 'Verified differences' not in selected['artifact']['content']


@pytest.mark.parametrize('state', ['stale', 'failed', 'rejected', 'flagged', 'unknown', 'invalid_date'])
def test_date_comparison_never_uses_unavailable_or_invalid_input(state):
    from cyrenza.cre.tabular_outputs import verified_numeric_comparisons

    table = {'columns': [{'key': 'expiry', 'data_type': 'date'}], 'rows': [
        {'label': label, 'values': {'expiry': value},
         'cells': {'expiry': {'execution_status': 'completed'}}}
        for label, value in [('A', '2030-01-31'), ('B', '2030-01-01')]]}
    second = table['rows'][1]
    cell = second['cells']['expiry']
    if state == 'stale':
        cell['is_stale'] = True
    elif state == 'failed':
        cell['execution_status'] = 'failed'
    elif state == 'rejected':
        cell['review_status'] = 'rejected'
    elif state == 'flagged':
        cell['flag'] = 'conflicting'
    elif state == 'unknown':
        second['values']['expiry'] = None
    else:
        second['values']['expiry'] = '2030-02-31'
    assert verified_numeric_comparisons(table) == []


def test_issue_register_is_scoped_to_real_recorded_checks_and_claims():
    result = build_tabular_document([_context()], title="Recorded matters", options={"kind": "issue_register"})
    assert "Above target rate" in result["artifact"]["content"]
    assert "rule rate-limit, E3" in result["artifact"]["content"]


def test_selected_schedule_keeps_values_and_source_claims_without_mutating_original():
    context = _context()
    original = copy.deepcopy(context)
    result = build_tabular_document([context], title="Selected terms", options={
        "selection": {"review": {"row_ids": ["Bank A"], "column_keys": ["rate"]}},
    })
    assert len(result["manifest"]["claims"]) == 1
    assert "Bank B" not in result["artifact"]["content"]
    assert context == original
    with pytest.raises(ValueError, match="unknown"):
        build_tabular_document([context], title="Invalid", options={"selection": {"review": {"row_ids": ["unknown"]}}})


@pytest.mark.asyncio
async def test_claims_persist_in_existing_artifact_provenance(db_session, mock_redis):
    from sqlalchemy import select

    from cyrenza.models import ArtifactProvenanceRow, ArtifactRow
    from cyrenza.tools.base import ToolContext
    from cyrenza.tools.professional_production import _retain_tabular_claims

    artifact = ArtifactRow(id="output", tenant_id="tenant", title="Terms", format="docx", storage_path="output.docx")
    db_session.add(artifact)
    await db_session.flush()
    ctx = ToolContext(tenant_id="tenant", workspace_id="workspace", user_id="user", db=db_session, redis=mock_redis)
    manifest = build_tabular_document([_context()], title="Terms", options={})["manifest"]
    await _retain_tabular_claims(ctx, artifact, manifest)
    await db_session.commit()
    rows = list((await db_session.scalars(select(ArtifactProvenanceRow))).all())
    assert len(rows) == 2
    assert rows[0].source_file_id == "Bank Afile"
    assert rows[0].provenance_detail["reference"] == "E1"
    assert rows[0].provenance_detail["cell"]["revision_number"] == 2
    assert artifact.metadata_["tabular_document"] == manifest
