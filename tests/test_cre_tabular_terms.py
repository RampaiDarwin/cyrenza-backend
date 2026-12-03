"""Field identity and partial amendments are tested without an LLM deciding authority."""

from datetime import UTC, date, datetime
from unittest.mock import patch

import pytest

from cyrenza.cre.tabular import TabularDomainError, default_cell_executor, validate_cell_result
from cyrenza.cre.tabular_terms import bind_admitted_field_sources, evidence_binding, resolve_effective_field
from cyrenza.models import DealDocumentRelationshipRow, ExtractedFieldRow, ExtractedFieldSourceRow
from tests.test_cre_tabular_engine import _column


def _field(identifier, value, *, key="lease.base_rent", subject="lease-a", supersedes=None, effective=None):
    return ExtractedFieldRow(
        id=identifier, tenant_id="tenant", deal_id="deal", canonical_key=key,
        scope_type="lease", scope_id=subject, value=value, data_type="money", unit="per_month", currency="USD",
        review_status="approved", is_current=True, supersedes_field_id=supersedes, effective_date=effective,
    )


def _amendment(new="amendment", old="base", effective=date(2026, 8, 1)):
    return DealDocumentRelationshipRow(
        id=new + old, tenant_id="tenant", workspace_id="workspace", deal_id="deal",
        from_document_id=new, to_document_id=old, relationship_type="amends", status="confirmed",
        confirmed_by_user_id="user", confirmed_at=datetime(2026, 8, 1, tzinfo=UTC), effective_date=effective,
    )


def test_partial_amendment_changes_only_its_field_and_respects_historical_date():
    base = _field("base-rent", 100, effective=date(2026, 1, 1))
    amendment = _field("new-rent", 120, supersedes=base.id, effective=date(2026, 8, 1))
    documents = {base.id: {"base"}, amendment.id: {"amendment"}}
    field, receipt = resolve_effective_field([base, amendment], documents, [_amendment()], as_of=date(2026, 8, 27))
    assert field.id == amendment.id
    assert [entry["field_id"] for entry in receipt] == [amendment.id, base.id]
    assert receipt[0]["relationships"][0]["relationship_type"] == "amends"
    historical, _ = resolve_effective_field([base, amendment], documents, [_amendment()], as_of=date(2026, 7, 1))
    assert historical.id == base.id
    expiry = _field("expiry", "2030-06-30", key="lease.expiration_date")
    unchanged, _ = resolve_effective_field([expiry], {expiry.id: {"base"}}, [_amendment()], as_of=date(2026, 8, 27))
    assert unchanged.id == expiry.id


@pytest.mark.parametrize("failure", ["unconfirmed", "undated", "rejected", "wrong_subject", "branch", "missing", "cycle"])
def test_ambiguous_or_unconfirmed_effective_terms_cannot_be_selected(failure):
    base = _field("base-rent", 100, effective=date(2026, 1, 1))
    changed = _field("new-rent", 120, supersedes=base.id, effective=date(2026, 8, 1))
    relation = _amendment()
    fields = [base, changed]
    if failure == "unconfirmed":
        relation.confirmed_by_user_id = None
    elif failure == "undated":
        changed.effective_date = None
    elif failure == "rejected":
        changed.review_status = "rejected"
    elif failure == "wrong_subject":
        changed.scope_id = "lease-b"
    elif failure == "branch":
        changed.supersedes_field_id = None
    elif failure == "missing":
        fields = [changed]
    elif failure == "cycle":
        base.supersedes_field_id = changed.id
    with pytest.raises(ValueError):
        resolve_effective_field(fields, {base.id: {"base"}, changed.id: {"amendment"}}, [relation], as_of=date(2026, 8, 27))


def test_typed_contract_rejects_unknown_fields_and_incompatible_types():
    column = _column(data_type="money")
    column.format_config = {"evidence_contract": {"canonical_key": "lease.base_rent"}}
    assert evidence_binding(column)["canonical_key"] == "lease.base_rent"
    column.data_type = "date"
    with pytest.raises(ValueError, match="data type"):
        evidence_binding(column)
    column.format_config = {"evidence_contract": {"canonical_key": "made.up"}}
    with pytest.raises(ValueError, match="versioned"):
        evidence_binding(column)


@pytest.mark.asyncio
async def test_semantic_execution_uses_admitted_field_and_exact_source_without_model(db_session):
    from cyrenza.models import TabularSubjectRow

    column = _column(data_type="money")
    column.format_config = {"evidence_contract": {"canonical_key": "lease.base_rent", "currency": "USD"}}
    row = TabularSubjectRow(id="row", subject_type="lease", subject_id="lease-a", label="Lease A")
    base = _field("base-rent", 100, effective=date(2026, 1, 1))
    new = _field("new-rent", 120, supersedes=base.id, effective=date(2026, 8, 1))
    sources = []
    for field, document in [(base, "base"), (new, "amendment")]:
        text = f"Base rent: USD {field.value} per month"
        db_session.add(field)
        db_session.add(ExtractedFieldSourceRow(
            id=field.id + "source", tenant_id="tenant", deal_id="deal", extracted_field_id=field.id,
            deal_document_id=document, page_number=1, quoted_text=text, source_hash="node-hash-" + document,
        ))
        sources.append({"source_key": document, "deal_document_id": document, "source_type": "deal_document",
                        "source_hash": "file-hash-" + document, "content": text,
                        "source_locator": {"page": 1, "node_id": "page:1", "node_hash": "node-hash-" + document}})
    await db_session.flush()
    bound = await bind_admitted_field_sources(db_session, column=column, row=row, sources=sources,
                                             relationships=[_amendment()], as_of=date(2026, 8, 27))
    assert len(bound) == 1
    with patch("cyrenza.cre.tabular._execute_default_cell_batch", side_effect=AssertionError("Must not call model")):
        result = await default_cell_executor(column, row, bound, {})
    assert result["value"] == 120
    receipt = result["sources"][0]["source_locator"]["semantic_field"]
    assert receipt["scope_id"] == "lease-a"
    assert receipt["field_id"] == new.id
    # A valid quote cannot support a model substitution of another number.
    with pytest.raises(TabularDomainError):
        validate_cell_result(column, {**result, "value": 100}, bound)
    with pytest.raises(ValueError, match="current source evidence"):
        await bind_admitted_field_sources(db_session, column=column, row=row, sources=sources[:1],
                                         relationships=[_amendment()], as_of=date(2026, 8, 27))
    column.format_config = {"evidence_contract": {"canonical_key": "lease.base_rent", "currency": "EUR"}}
    with pytest.raises(ValueError, match="currency"):
        await bind_admitted_field_sources(db_session, column=column, row=row, sources=sources,
                                         relationships=[_amendment()], as_of=date(2026, 8, 27))


def test_narrative_semantics_rejects_right_number_under_wrong_field():
    from cyrenza.cre.document_interpretation import CandidateInput, _candidate_findings
    from cyrenza.cre.evidence_contracts import evidence_contract

    spec = evidence_contract("lease").field("lease.base_rent")
    candidate = CandidateInput(canonical_key=spec.key, value=5000, display_value="5000", data_type="money",
                               source_node_id="p1", quoted_text="Security deposit: USD 5,000",
                               extraction_method="model_contract", confidence=0.99)
    findings = _candidate_findings(candidate, node={"text": candidate.quoted_text}, spec=spec)
    assert "semantic_field_not_established" in {finding["code"] for finding in findings}
    candidate.quoted_text = "Base rent means USD 5,000"
    assert not _candidate_findings(candidate, node={"text": candidate.quoted_text}, spec=spec)


def test_semantic_quote_checks_preserve_signs_and_decimal_punctuation():
    from cyrenza.cre.document_interpretation import CandidateInput, _candidate_findings
    from cyrenza.cre.evidence_contracts import evidence_contract

    spec = evidence_contract("lease").field("lease.base_rent")
    candidate = CandidateInput(canonical_key=spec.key, value=5000, display_value="5000", data_type="money",
                               source_node_id="p1", quoted_text="Base rent: USD 5000",
                               extraction_method="model_contract", confidence=0.99)
    findings = _candidate_findings(candidate, node={"text": "Base rent: USD -5000"}, spec=spec)
    assert "source_quote_not_resolved" in {finding["code"] for finding in findings}


def test_all_conflicting_labeled_terms_are_retained_instead_of_first_match_winning():
    from cyrenza.cre.document_interpretation import _apply_cross_candidate_checks, _find_labeled_values
    from cyrenza.cre.evidence_contracts import evidence_contract
    from cyrenza.models import DocumentCandidateFactRow

    spec = evidence_contract("lease").field("lease.base_rent")
    matches = _find_labeled_values('"Base rent" means USD 5,000\nBase rent: USD 5,500', spec)
    assert len(matches) == 2
    candidates = [DocumentCandidateFactRow(canonical_key=spec.key, scope_type="lease", scope_id="a",
                                          value=value, validation_findings=[]) for value in (5000, 5500)]
    _apply_cross_candidate_checks([(candidate, None, spec) for candidate in candidates])
    assert all(candidate.validation_status == "requires_review" for candidate in candidates)
    assert all(candidate.validation_findings[0]["code"] == "conflicting_values_in_subject" for candidate in candidates)


@pytest.mark.asyncio
async def test_locked_values_and_dependents_become_stale_when_the_question_changes(test_client):
    from unittest.mock import AsyncMock

    from sqlalchemy import select

    from cyrenza.models import TabularCellRow, TabularColumnRow
    from cyrenza.tools.base import ToolContext
    from cyrenza.tools.review_tools import TabularOperationsTool
    from tests.conftest import auth_headers
    from tests.test_api_cre_tabular import _deal_with_documents

    deal_id, _ = await _deal_with_documents(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        created = await TabularOperationsTool().safe_execute(
            {
                "action": "create",
                "title": "Sources",
                "purpose": "Establish the current source values.",
                "row_subject_type": "document",
                "columns": [
                    {
                        "key": "document_name",
                        "label": "Document",
                        "mode": "manual",
                        "data_type": "text",
                    }
                ],
            },
            ToolContext(
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                db=session,
                redis=AsyncMock(),
                tenant_role="admin",
                deal_id=deal_id,
            ),
        )
        assert created.is_error is False, created.error_message
        tabular_id = created.data["tabular_id"]
    prefix = f"/v1/tabular/{tabular_id}"
    for index in (1, 2):
        row = await test_client.post(
            f"{prefix}/rows",
            headers=auth_headers(),
            json={
                "record_key": f"document-{index}",
                "label": f"Document {index}",
                "subject_type": "document",
            },
        )
        assert row.status_code == 201, row.text
    added = await test_client.post(f"{prefix}/columns", headers=auth_headers(), json={
        "key": "rent", "label": "Rent", "mode": "extraction", "data_type": "money", "instruction": "Establish rent",
    })
    assert added.status_code == 201, added.text
    column_id = added.json()["id"]
    dependent = await test_client.post(f"{prefix}/columns", headers=auth_headers(), json={
        "key": "annual", "label": "Annual rent", "mode": "deterministic_calculation", "data_type": "money",
        "dependency_column_ids": [column_id],
        "calculation": {"operation": "multiply", "operands": [{"column_id": column_id}, {"constant": 12}]},
    })
    assert dependent.status_code == 201, dependent.text
    column_ids = [column_id, dependent.json()["id"]]
    async with factory() as session:
        column = await session.get(TabularColumnRow, column_id)
        cells = list((await session.scalars(select(TabularCellRow).where(TabularCellRow.column_id.in_(column_ids)))).all())
        for cell in cells:
            cell.is_locked = True
            cell.value = 5000
            cell.execution_status = "completed"
        assert column is not None
        await session.commit()
    current = await test_client.get(prefix, headers=auth_headers())
    assert current.status_code == 200, current.text
    updated = await test_client.patch(f"{prefix}/columns/{column_id}", headers=auth_headers(),
                                      json={"instruction": "Establish annual rent", "expected_version": current.json()["version"]})
    assert updated.status_code == 200, updated.text
    async with factory() as session:
        cells = list((await session.scalars(select(TabularCellRow).where(TabularCellRow.column_id.in_(column_ids)))).all())
        assert len(cells) == 4
        assert all(cell.is_stale and cell.is_locked and cell.value == 5000 for cell in cells)
