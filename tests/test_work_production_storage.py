"""Tabular storage, planning, and single-path production invariants."""

from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from cyrenza import models
from cyrenza.tools.base import ToolContext
from cyrenza.tools.review_tools import TabularOperationsTool
from tests.test_professional_work_authority import _seed_subjects

PARENTS = (
    models.TabularTableRow,
    models.DealUnderwritingRunRow,
    models.DealValuationRunRow,
    models.DealDiligenceIssueRow,
    models.DealProductionDeliverableRow,
)


@pytest.mark.parametrize("model", PARENTS)
def test_native_production_has_required_authority_and_optional_deal_context(model):
    columns = model.__table__.c
    assert columns.professional_work_id.nullable is False
    assert any(
        fk.target_fullname == "professional_work.id" and fk.ondelete == "RESTRICT"
        for fk in columns.professional_work_id.foreign_keys
    )
    assert columns.deal_id.nullable is True
    assert all(fk.ondelete == "SET NULL" for fk in columns.deal_id.foreign_keys)


@pytest.mark.parametrize(
    "model",
    (
        models.TabularColumnRow,
        models.TabularSubjectRow,
        models.TabularSubjectSourceRow,
        models.TabularCellRow,
        models.TabularCellSourceRow,
        models.TabularCellRevisionRow,
        models.TabularCommentRow,
        models.TabularActivityRow,
        models.TabularRunRow,
        models.TabularRunEventRow,
        models.DealUnderwritingScenarioRow,
    ),
)
def test_production_children_cannot_be_cascade_deleted_by_a_deal(model):
    column = model.__table__.c.deal_id
    assert column.nullable is True
    assert all(fk.ondelete == "SET NULL" for fk in column.foreign_keys)


@pytest.mark.asyncio
async def test_home_instruction_builds_and_expands_one_table_without_a_deal(test_client):
    subjects = await _seed_subjects(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        conversation = models.ConversationRow(
            id="home-tabular-conversation",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            user_id="test-user-123",
            title="Compare lenders",
        )
        session.add(conversation)
        await session.commit()
        ctx = ToolContext(
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            user_id="test-user-123",
            db=session,
            redis=AsyncMock(),
            tenant_role="admin",
            conversation_id=conversation.id,
            message_id="home-tabular-instruction",
            vault_file_ids=(subjects["file_id"],),
        )
        tool = TabularOperationsTool()
        planned = await tool.safe_execute(
            {
                "action": "plan",
                "title": "Lender proposal comparison",
                "purpose": "Compare lender proposals and calculate all-in cost.",
                "deal_type": "debt_placement",
            },
            ctx,
        )
        assert planned.is_error is False, planned.error_message
        created = await tool.safe_execute(
            {
                "action": "create",
                "title": "Lender proposal comparison",
                "purpose": "Compare lender proposals and calculate all-in cost.",
                "row_subject_type": planned.data["row_subject_type"],
                "columns": planned.data["columns"],
            },
            ctx,
        )
        assert created.is_error is False, created.error_message
        tabular_id = created.data["tabular_id"]
        table = await session.get(models.TabularTableRow, tabular_id)
        assert table is not None
        work = await session.get(models.ProfessionalWorkRow, table.professional_work_id)
        assert work is not None and work.deal_context_id is None
        await session.refresh(conversation)
        assert conversation.metadata_["active_tabular_context"]["tabular_id"] == tabular_id

        second_file = models.VaultFileRow(
            id="home-tabular-second-file",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="beta-bank-proposal.pdf",
            storage_path="test/beta-bank-proposal.pdf",
            document_type="pdf",
            size_bytes=512,
            status="ready",
            security_status="clean",
            content_hash="home-tabular-second-file-v1",
            owner_id="test-user-123",
        )
        session.add(second_file)
        await session.commit()
        synced = await tool.safe_execute(
            {"action": "sync_evidence", "tabular_id": tabular_id},
            replace(ctx, professional_work_id=None, vault_file_ids=(second_file.id,)),
        )
        assert synced.is_error is False, synced.error_message
        grid = await tool.safe_execute(
            {"action": "get_grid", "tabular_id": tabular_id},
            replace(ctx, professional_work_id=None, vault_file_ids=()),
        )
        assert len(grid.data["rows"]) == 2
        assert len(grid.data["cells"]) == len(grid.data["columns"]) * 2


@pytest.mark.asyncio
async def test_home_can_create_empty_tabular_before_sources_exist(test_client):
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        result = await TabularOperationsTool().safe_execute(
            {
                "action": "create",
                "title": "Market comparison",
                "purpose": "Add market evidence as it is found.",
                "row_subject_type": "market_record",
                "columns": [
                    {
                        "key": "market",
                        "label": "Market",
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
                conversation_id="empty-tabular-conversation",
                message_id="empty-tabular-instruction",
            ),
        )
        assert result.is_error is False, result.error_message
        grid = await TabularOperationsTool().safe_execute(
            {"action": "get_grid", "tabular_id": result.data["tabular_id"]},
            ToolContext(
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                db=session,
                redis=AsyncMock(),
                tenant_role="admin",
            ),
        )
        assert grid.data["rows"] == []


def test_tabular_planner_covers_every_cre_transaction_type():
    from cyrenza.cre.tabular_planner import plan_tabular
    from cyrenza.cre.taxonomy import DEAL_TYPES

    for deal_type in DEAL_TYPES:
        plan = plan_tabular(
            objective=f"Establish the material {deal_type.replace('_', ' ')} position",
            deal_type=deal_type,
        )
        assert plan.title
        assert plan.row_subject_type
        assert plan.columns


@pytest.mark.parametrize(
    ("objective", "plan_kind", "row_subject_type"),
    (
        ("Reconcile this rent roll", "lease_rent_roll_reconciliation", "tenant"),
        ("Review the T12 operating statement", "operating_statement", "financial_line"),
        ("Establish the current terms across these lease amendments", "lease_review", "lease"),
        ("Compare these lender proposals", "loan_proposal", "loan_proposal"),
        ("Review every development draw request", "development_draw", "draw"),
        ("Compare the downside and base scenarios", "scenario_comparison", "scenario"),
        ("Build a comparable transaction table", "comparable_transactions", "comparable_transaction"),
        ("Create a material findings register", "findings_register", "finding"),
        ("Compare properties against our criteria", "property_comparison", "property"),
        ("Compare Deals across our active pipeline", "deal_comparison", "deal"),
        ("Review these documents", "document_review", "document"),
    ),
)
def test_tabular_planner_follows_professional_objective(
    objective,
    plan_kind,
    row_subject_type,
):
    from cyrenza.cre.tabular_planner import plan_tabular

    plan = plan_tabular(objective=objective)
    assert plan.plan_kind == plan_kind
    assert plan.row_subject_type == row_subject_type


def test_lease_reconciliation_plan_separates_terms_and_variances():
    from cyrenza.cre.tabular_planner import plan_tabular

    plan = plan_tabular(
        objective="Reconcile the rent roll against current leases and amendments",
    )
    keys = {column["key"] for column in plan.columns}
    assert plan.row_subject_type == "tenant"
    assert {
        "rent_roll_rent",
        "current_effective_lease_rent",
        "rent_variance",
    }.issubset(keys)


def test_deal_context_does_not_change_lease_reconciliation_structure():
    from cyrenza.cre.tabular_planner import plan_tabular

    independent = plan_tabular(objective="Reconcile this rent roll against the leases")
    deal_context = plan_tabular(
        objective="Reconcile this rent roll against the leases",
        deal_type="acquisition",
        asset_class="industrial",
    )
    assert independent.title == deal_context.title
    assert independent.row_subject_type == deal_context.row_subject_type
    assert independent.columns == deal_context.columns


def test_subject_source_identity_is_independent_of_subject_type():
    from types import SimpleNamespace

    from cyrenza.cre.tabular_structure import bound_work_evidence_ids

    row = SimpleNamespace(record_key="work_evidence:lender:evidence-123", id="row-1")
    tabular = SimpleNamespace(context_sources=[])
    assert bound_work_evidence_ids(row=row, review=tabular) == ["evidence-123"]
