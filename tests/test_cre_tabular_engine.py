"""Deterministic admission and calculation boundaries for Tabular work."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.cre.tabular import (
    TabularDomainError,
    default_cell_executor,
    evaluate_tabular_standards,
    execute_calculation,
    validate_cell_result,
)
from cyrenza.models import (
    DealRow,
    DealTabularCellRow,
    DealTabularColumnRow,
    DealTabularReviewRow,
    DealTabularSubjectRow,
    FirmPolicyRuleRow,
    FirmPolicySetRow,
    FirmPolicyVersionRow,
    PropertyRow,
    TenantRow,
    UserRow,
    WorkspaceRow,
)


def _column(*, data_type: str = "text", mode: str = "extraction") -> DealTabularColumnRow:
    return DealTabularColumnRow(
        id="column",
        tenant_id="tenant",
        workspace_id="workspace",
        deal_id="deal",
        review_id="review",
        key="answer",
        label="Answer",
        instruction="Establish the answer.",
        data_type=data_type,
        mode=mode,
        position=0,
        created_by_user_id="user",
    )


def _constants(*values):
    return [{"constant": value} for value in values]


def test_tabular_admission_requires_typed_value_and_verified_quotation() -> None:
    column = _column(data_type="money")
    sources = [{
        "deal_document_id": "document",
        "content": "The agreed purchase price is USD 42,000,000.",
        "source_hash": "document-v1",
    }]
    result = validate_cell_result(column, {
        "value": "42000000",
        "display_value": "$42.0m",
        "confidence": 0.98,
        "basis": "Agreed price",
        "sources": [{
            "deal_document_id": "document",
            "page_number": 4,
            "quoted_text": "purchase price is USD 42,000,000",
        }],
    }, sources)
    assert result["value"] == 42000000.0
    assert result["sources"][0]["source_hash"] == "document-v1"

    with pytest.raises(TabularDomainError, match="No returned source quotation"):
        validate_cell_result(column, {
            "value": 42000000,
            "sources": [{
                "deal_document_id": "document",
                "page_number": 9,
                "quoted_text": "a price the document never stated",
            }],
        }, sources)

    with pytest.raises(TabularDomainError, match="not numeric"):
        validate_cell_result(column, {
            "value": "forty-two million",
            "sources": [],
        }, sources)

    located_sources = [{
        "source_key": "deal_document:document:node:page:4",
        "source_type": "deal_document",
        "source_id": "document",
        "deal_document_id": "document",
        "content": "The agreed purchase price is USD 42,000,000.",
        "source_hash": "document-v1",
        "source_locator": {"node_id": "page:4", "page": 4},
    }]
    admitted = validate_cell_result(column, {
        "value": 42000000,
        "sources": [{
            "source_key": "deal_document:document:node:page:4",
            "page_number": 4,
            "quoted_text": "purchase price is USD 42,000,000",
        }],
    }, located_sources)
    assert admitted["sources"][0]["source_locator"]["node_id"] == "page:4"
    with pytest.raises(TabularDomainError, match="No returned source quotation"):
        validate_cell_result(column, {
            "value": 42000000,
            "sources": [{
                "source_key": "deal_document:document:node:page:4",
                "page_number": 9,
                "quoted_text": "purchase price is USD 42,000,000",
            }],
        }, located_sources)


@pytest.mark.asyncio
async def test_default_executor_processes_every_source_batch_and_fails_on_conflict() -> None:
    column = _column(data_type="text")
    sources = [{
        "source_key": f"source:{index}",
        "source_type": "vault",
        "source_id": str(index),
        "filename": f"Source {index}",
        "content": "evidence",
    } for index in range(401)]
    row = type("Row", (), {"label": "Subject", "subject_type": "property"})()
    agreeing = AsyncMock(side_effect=[{
        "value": "Pass", "display_value": "Pass", "confidence": 0.9,
        "basis": "Established", "sources": [],
    }, {
        "value": "Pass", "display_value": "Pass", "confidence": 0.8,
        "basis": "Confirmed", "sources": [],
    }, {
        "value": "Pass", "display_value": "Pass", "confidence": 0.85,
        "basis": "Confirmed", "sources": [],
    }])
    with patch("cyrenza.cre.tabular._execute_default_cell_batch", agreeing):
        result = await default_cell_executor(column, row, sources, {})
    assert agreeing.await_count == 3
    assert result["value"] == "Pass"
    assert result["confidence"] == 0.8

    conflicting = AsyncMock(side_effect=[{
        "value": "Pass", "sources": [],
    }, {
        "value": "Fail", "sources": [],
    }, {
        "value": None, "sources": [],
    }])
    with patch("cyrenza.cre.tabular._execute_default_cell_batch", conflicting):
        with pytest.raises(TabularDomainError, match="conflicting values"):
            await default_cell_executor(column, row, sources, {})


@pytest.mark.asyncio
async def test_tabular_applies_active_versioned_firm_standard(db_session) -> None:
    from datetime import UTC, datetime

    tenant = TenantRow(id="policy-t", name="Policy tenant", slug="policy-t")
    user = UserRow(id="policy-u", tenant_id=tenant.id, email="policy@example.com")
    workspace = WorkspaceRow(
        id="policy-w", tenant_id=tenant.id, name="Policy workspace",
        slug="policy-w", owner_id=user.id,
    )
    property_row = PropertyRow(
        id="policy-p", tenant_id=tenant.id, workspace_id=workspace.id,
        name="Policy property", asset_class="industrial",
    )
    deal = DealRow(
        id="policy-d", tenant_id=tenant.id, workspace_id=workspace.id,
        property_id=property_row.id, name="Policy Deal", deal_type="acquisition",
    )
    review = DealTabularReviewRow(
        id="policy-review", tenant_id=tenant.id, workspace_id=workspace.id,
        deal_id=deal.id, title="Debt yield review", row_subject_type="custom",
        owner_user_id=user.id, created_by_user_id=user.id,
    )
    column = DealTabularColumnRow(
        id="policy-column", tenant_id=tenant.id, workspace_id=workspace.id,
        deal_id=deal.id, review_id=review.id, key="debt_yield",
        label="Debt yield", mode="manual", data_type="debt_yield", position=0,
        format_config={"firm_policy_path": "analysis.base.debt_yield"},
        created_by_user_id=user.id,
    )
    subject = DealTabularSubjectRow(
        id="policy-row", tenant_id=tenant.id, workspace_id=workspace.id,
        deal_id=deal.id, review_id=review.id, record_key="base", label="Base",
        subject_type="custom", created_by_user_id=user.id,
    )
    cell = DealTabularCellRow(
        id="policy-cell", tenant_id=tenant.id, workspace_id=workspace.id,
        deal_id=deal.id, review_id=review.id, row_id=subject.id,
        column_id=column.id, value=0.075, execution_status="completed",
    )
    policy_set = FirmPolicySetRow(
        id="policy-set", tenant_id=tenant.id, workspace_id=workspace.id,
        name="Acquisition criteria", created_by_user_id=user.id,
    )
    version = FirmPolicyVersionRow(
        id="policy-version", tenant_id=tenant.id, workspace_id=workspace.id,
        policy_set_id=policy_set.id, version=1, status="active",
        scope={"deal_types": ["acquisition"]}, effective_from=datetime.now(UTC),
        created_by_user_id=user.id,
    )
    rule = FirmPolicyRuleRow(
        id="policy-rule", tenant_id=tenant.id, workspace_id=workspace.id,
        policy_version_id=version.id, rule_code="MIN_DY", category="credit",
        rule_type="threshold", severity="blocking", title="Minimum debt yield",
        description="Base debt yield must be at least 8.5%.",
        definition={
            "path": "analysis.base.debt_yield", "operator": "gte", "value": 0.085,
        },
        failure_message="Debt yield is below the Firm Standard.",
    )
    db_session.add_all([
        tenant, user, workspace, property_row, deal, review, column, subject,
        cell, policy_set, version, rule,
    ])
    await db_session.commit()
    evaluations = await evaluate_tabular_standards(db_session, review=review)
    assert len(evaluations) == 1
    assert evaluations[0]["status"] == "failed"
    assert evaluations[0]["actual"] == 0.075
    assert evaluations[0]["expected"] == 0.085
    assert evaluations[0]["policy_version_id"] == version.id
    assert evaluations[0]["rule_id"] == rule.id


def test_tabular_deterministic_cre_calculations() -> None:
    assert execute_calculation({
        "operation": "npv",
        "operands": _constants(0.10, [-100, 60, 60]),
    }, {}) == pytest.approx(4.1322314)
    assert execute_calculation({
        "operation": "irr",
        "operands": _constants([-100, 60, 60]),
    }, {}) == pytest.approx(0.1306624)
    assert execute_calculation({
        "operation": "loan_payment",
        "operands": _constants(100000, 0.06, 360),
    }, {}) == pytest.approx(599.5505)
    assert execute_calculation({
        "operation": "cost_to_complete",
        "operands": _constants(25000000, 9000000),
    }, {}) == 16000000.0
    assert execute_calculation({
        "operation": "net_sale_proceeds",
        "operands": _constants(50000000, 1000000, 24000000),
    }, {}) == 25000000.0
    assert execute_calculation({
        "operation": "date_diff_months",
        "operands": _constants("2026-01-31", "2027-03-30"),
    }, {}) == 13
    assert execute_calculation({
        "operation": "net_effective_rent",
        "operands": _constants(1_200_000, 100_000, 150_000, 50_000, 10_000, 60),
    }, {}) == pytest.approx(18.0)
    assert execute_calculation({
        "operation": "development_draw_interest",
        "operands": _constants([1_000_000, 2_000_000, 3_000_000], 0.12, 12),
    }, {}) == pytest.approx(60_000)
    assert execute_calculation({
        "operation": "weighted_average",
        "operands": _constants([0.05, 0.07], [20, 80]),
    }, {}) == pytest.approx(0.066)
    assert execute_calculation({
        "operation": "xirr",
        "operands": _constants([-100, 110], ["2026-01-01", "2027-01-01"]),
    }, {}) == pytest.approx(0.1)
