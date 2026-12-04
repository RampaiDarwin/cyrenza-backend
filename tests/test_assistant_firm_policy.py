"""Assistant Firm Intelligence executes, but cannot author, Firm Policy."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from cyrenza.models import (
    DealDocumentRow,
    DealRow,
    DealUnderwritingRunRow,
    FirmPolicyRuleRow,
    FirmPolicySetRow,
    FirmPolicyVersionRow,
    PropertyRow,
    VaultFileRow,
)
from cyrenza.tools.base import ToolContext
from cyrenza.tools.firm_intelligence import (
    FirmIntelligenceOperations,
    FirmIntelligenceTool,
)


@pytest.mark.asyncio
async def test_assistant_applies_policy_but_cannot_decide_exception(
    db_session, mock_redis, seed_storage_identity,
) -> None:
    tenant_id = "assistant-policy-tenant"
    workspace_id = "assistant-policy-workspace"
    user_id = "assistant-policy-admin"
    await seed_storage_identity(db_session,tenant_id=tenant_id,user_id=user_id,workspace_id=workspace_id)
    prop = PropertyRow(
        id="assistant-policy-property",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        name="Canal Logistics Park",
        asset_class="industrial",
        country_code="ZA",
        currency="ZAR",
        created_by_user_id=user_id,
    )
    deal = DealRow(
        id="assistant-policy-deal",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        property_id=prop.id,
        name="Canal Logistics Acquisition",
        deal_type="acquisition",
        stage="underwriting",
        currency="ZAR",
        created_by_user_id=user_id,
    )
    vault_file = VaultFileRow(
        id="assistant-policy-file",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        filename="Rent Roll.xlsx",
        document_type="xlsx",
        size_bytes=100,
        storage_path="vault/assistant-policy.xlsx",
        owner_id=user_id,
        status="ready",
        security_status="clean",
        indexing_status="indexed",
    )
    document = DealDocumentRow(
        id="assistant-policy-document",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        deal_id=deal.id,
        vault_file_id=vault_file.id,
        document_kind="rent_roll",
        extraction_status="completed",
        review_status="approved",
        is_primary=True,
    )
    run = DealUnderwritingRunRow(
        id="assistant-policy-run",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        deal_id=deal.id,
        status="completed",
        review_status="approved",
        assumptions={},
        readiness={"ready": True},
        source_snapshot={},
        metrics={"dscr": 1.20},
        warnings=[],
        completed_at=datetime.now(UTC),
        created_by_user_id=user_id,
    )
    policy_set = FirmPolicySetRow(
        id="assistant-policy-set",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        name="Acquisition Credit Policy",
        status="active",
        created_by_user_id=user_id,
    )
    version = FirmPolicyVersionRow(
        id="assistant-policy-version",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        policy_set_id=policy_set.id,
        version=1,
        status="active",
        scope={"deal_types": ["acquisition"], "asset_classes": ["industrial"]},
        effective_from=datetime.now(UTC),
        change_summary="Initial controlled standard",
        created_by_user_id=user_id,
        activated_by_user_id=user_id,
        activated_at=datetime.now(UTC),
    )
    rule = FirmPolicyRuleRow(
        id="assistant-policy-rule",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        policy_version_id=version.id,
        rule_code="ACQ-DSCR-001",
        category="credit",
        rule_type="threshold",
        severity="blocking",
        title="Minimum base DSCR",
        description="Base-case DSCR must be at least 1.30x.",
        definition={
            "path": "analysis.metrics.dscr", "operator": "gte", "value": 1.30,
        },
        failure_message="Base DSCR is below the firm's 1.30x minimum.",
        exception_permitted=True,
        required_approval_role="Head of Investments",
        position=1,
    )
    from tests.production_ownership import own_production

    own_production(db_session, run)
    db_session.add_all([
        prop, deal, vault_file, document, run, policy_set, version, rule,
    ])
    await db_session.commit()

    ctx = ToolContext(
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        user_id=user_id,
        db=db_session,
        redis=mock_redis,
        deal_id=deal.id,
        tenant_role="admin",
        enforce_authorization=True,
    )
    tool = FirmIntelligenceOperations()

    listed = await tool.safe_execute({"action": "list_policy_sets"}, ctx)
    assert listed.is_error is False, listed.error_message
    assert listed.data["policy_sets"][0]["versions"][0]["status"] == "active"

    evaluated = await tool.safe_execute({
        "action": "evaluate_policy",
        "underwriting_run_id": run.id,
    }, ctx)
    assert evaluated.is_error is False, evaluated.error_message
    evaluation = evaluated.data["evaluations"][0]
    assert evaluation["status"] == "failed"
    assert evaluation["results"][0]["rule_code"] == "ACQ-DSCR-001"

    requested = await tool.safe_execute({
        "action": "request_policy_exception",
        "policy_evaluation_id": evaluation["policy_evaluation_id"],
        "policy_rule_id": rule.id,
        "rationale": "The acquisition will close all-equity before refinancing.",
    }, ctx)
    assert requested.is_error is False, requested.error_message
    exception = requested.data["exception"]
    assert exception["status"] == "pending"

    decided = await tool.safe_execute({
        "action": "decide_policy_exception",
        "policy_evaluation_id": evaluation["policy_evaluation_id"],
        "policy_exception_id": exception["policy_exception_id"],
        "exception_decision": "approved",
        "note": "Approved only for the documented all-equity close.",
    }, ctx)
    assert decided.is_error is True
    assert decided.error_code == "validation_error"
    assert exception["status"] == "pending"


def test_assistant_policy_contract_cannot_author_or_activate_policy() -> None:
    properties = FirmIntelligenceTool().parameters["properties"]
    assert "action" not in properties
    assert "create_policy_set" not in properties
    assert "activate_policy_version" not in properties
    assert "decide_policy_exception" not in properties
