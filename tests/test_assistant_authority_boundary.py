"""The model can prepare professional work but cannot exercise firm authority."""

import pytest

from cyrenza.models import DealRow, PropertyRow
from cyrenza.tools.base import ToolContext
from cyrenza.tools.deal_analysis import DealAnalysisTool
from cyrenza.tools.deal_decision import DealDecisionTool
from cyrenza.tools.deal_intake import DealIntakeTool
from cyrenza.tools.deal_valuation import DealValuationTool
from cyrenza.tools.document_intelligence import DocumentIntelligenceTool
from cyrenza.tools.firm_intelligence import FirmIntelligenceTool
from cyrenza.tools.professional_work import ProfessionalWorkTool
from cyrenza.tools.property_surveillance import PropertySurveillanceTool
from cyrenza.tools.review_tools import EvidenceReviewTool, TabularReviewTool


def _actions(tool) -> set[str]:
    return set(tool.parameters["properties"]["action"]["enum"])


def test_reserved_authority_is_absent_from_every_model_schema() -> None:
    assert "confirm" not in _actions(DealIntakeTool())
    assert "cancel" not in _actions(DealIntakeTool())
    assert "review" not in _actions(DealAnalysisTool())
    assert "review" not in _actions(DealValuationTool())
    assert not {"decide_checkpoint", "finalize"} & _actions(DealDecisionTool())
    assert "decide_policy_exception" not in _actions(FirmIntelligenceTool())
    assert not {"approve_period", "add_covenant", "open_lifecycle_deal"} & _actions(
        PropertySurveillanceTool()
    )
    assert not {"complete", "cancel", "approve", "accept"} & _actions(
        ProfessionalWorkTool()
    )
    assert not {
        "approve_candidate", "confirm_classification", "decide_relationship",
        "resolve_exception",
    } & _actions(DocumentIntelligenceTool())
    assert not {
        "approve_row", "resolve_variance", "close_diligence", "accept_risk",
    } & _actions(EvidenceReviewTool())
    assert not {
        "review", "verify", "lock", "promote", "resolve_comment",
    } & _actions(TabularReviewTool())


@pytest.mark.asyncio
async def test_direct_reserved_calls_fail_even_if_model_invents_action(
    db_session, mock_redis,
) -> None:
    prop = PropertyRow(
        id="authority-property",
        tenant_id="authority-tenant",
        workspace_id="authority-workspace",
        name="Authority Property",
        asset_class="office",
        country_code="US",
        currency="USD",
        created_by_user_id="authority-user",
    )
    deal = DealRow(
        id="authority-deal",
        tenant_id=prop.tenant_id,
        workspace_id=prop.workspace_id,
        property_id=prop.id,
        name="Authority Deal",
        deal_type="acquisition",
        stage="underwriting",
        currency="USD",
        created_by_user_id="authority-user",
    )
    db_session.add_all([prop, deal])
    await db_session.commit()
    ctx = ToolContext(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        user_id="authority-user",
        db=db_session,
        redis=mock_redis,
        deal_id=deal.id,
        enforce_authorization=False,
    )

    calls = [
        (DealIntakeTool(), {"action": "confirm"}),
        (DealAnalysisTool(), {"action": "review"}),
        (DealValuationTool(), {"action": "review"}),
        (DealDecisionTool(), {"action": "finalize"}),
        (DocumentIntelligenceTool(), {"action": "approve_candidate"}),
        (EvidenceReviewTool(), {"action": "approve_row"}),
        (TabularReviewTool(), {"action": "promote"}),
        (PropertySurveillanceTool(), {"action": "approve_period"}),
    ]
    for tool, args in calls:
        result = await tool.safe_execute(args, ctx)
        assert result.is_error is True, tool.name
        assert result.error_code == "permission_denied", tool.name
