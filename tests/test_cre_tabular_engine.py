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
            "sources": [{"source_key": "lease:1", "quoted_text": "Monthly rent: 592000"}],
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


@pytest.mark.parametrize(("data_type", "value", "quote"), [
    ("money", 42000001, "Price: 42,000,000"),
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
            "source_id": str(index),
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
        ]
    )
    with patch("cyrenza.cre.tabular._execute_default_cell_batch", conflicting):
        with pytest.raises(TabularDomainError, match="conflicting values"):
            await default_cell_executor(column, row, sources, {})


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
    review.acceptance_snapshot = {"tabular_version": review.version, "firm_policy_version_ids": [version.id]}
    await db_session.flush()
    assert (await build_tabular_output_context(db_session, review))["production_ready"]
    cell.execution_status = "running"
    await db_session.flush()
    output = await build_tabular_output_context(db_session, review)
    assert not output["production_ready"]  # Optional unfinished cells are not silently accepted.
    assert any(item["type"] == "running" for item in output["exceptions"])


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
