"""The Assistant requests an output; production-record mechanics stay private."""

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.tools.base import ToolContext, ToolResult
from cyrenza.tools.professional_production import ProfessionalProductionTool


def _context(*, deal_id: str | None = None, work_id: str | None = None) -> ToolContext:
    return ToolContext(
        tenant_id="tenant",
        workspace_id="workspace",
        user_id="user",
        db=AsyncMock(),
        redis=AsyncMock(),
        conversation_id="conversation",
        deal_id=deal_id,
        professional_work_id=work_id,
        accumulated_text="The established conclusion and source-backed basis.",
        enforce_authorization=False,
    )


def test_model_contract_has_no_production_record_actions() -> None:
    properties = ProfessionalProductionTool().parameters["properties"]
    assert "action" not in properties
    assert "deliverable_id" not in properties
    assert "professional_work_id" not in properties
    assert set(properties) == {
        "instruction",
        "document_id",
        "title",
        "format",
        "document_type",
        "findings",
        "table_data",
        "tabular_ids",
        "ranking",
    }


def test_returning_a_saved_document_is_read_only_and_still_validates_production() -> None:
    tool = ProfessionalProductionTool()
    assert not {"oneOf", "allOf", "anyOf"} & tool.parameters.keys()
    read = {"instruction": "Open the earlier memorandum.", "document_id": "saved"}
    assert tool._validate_inputs(read) is None
    assert tool.authorization_requirement(read).capability == "read"
    assert tool.authorization_requirement(read).minimum_workspace_role == "viewer"
    assert tool.authorization_requirement({"instruction": "Draft the memorandum."}).capability == "produce_deliverable"
    assert tool._validate_inputs({"instruction": "Draft the memorandum."})
    assert tool._validate_inputs({**read, "title": "Changed"})
    assert tool._validate_inputs({**read, "document_id": ""})


@pytest.mark.asyncio
async def test_document_cannot_silently_discard_unrecognized_findings() -> None:
    tool = ProfessionalProductionTool()
    with patch.object(tool._operations, 'safe_execute', AsyncMock()) as execute:
        result = await tool.safe_execute({'instruction': 'Produce the comparison.', 'title': 'Comparison',
            'format': 'docx', 'findings': {'comparison_table': {'Alpha': 140000}}}, _context())
    assert result.is_error
    assert 'comparison_table' in result.error_message
    execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_missing_table_input_outweighs_a_repairable_ranking_argument() -> None:
    from cyrenza.tools.professional_production import IncompleteTabularBasisError

    with patch("cyrenza.tools.professional_production._prepare_tabular_draft",
               AsyncMock(side_effect=IncompleteTabularBasisError(
                   "The comparison is not ready for a document: Beta Bank — Origination Fee is required"))) as prepare:
        result = await ProfessionalProductionTool().safe_execute({
            "instruction": "Compare the proposals and recommend the lower cost lender.",
            "title": "Lender recommendation", "format": "pdf", "tabular_ids": ["table"],
            "findings": {"recommendations": [{"summary": "Select lower cost"}]},
        }, _context())
    assert result.is_error and result.error_code == "incomplete_basis"
    assert not result.effect_not_started  # Missing evidence is not a repairable argument receipt.
    assert "Beta Bank — Origination Fee is required" in result.error_message
    prepare.assert_awaited_once()


@pytest.mark.asyncio
async def test_repairable_recommendation_arguments_do_not_start_document_production():
    tool = ProfessionalProductionTool()
    with patch("cyrenza.tools.professional_production._prepare_tabular_draft", AsyncMock(return_value=({"contexts": []}, _context()))) as prepare, \
         patch.object(tool._operations, "safe_execute", AsyncMock()) as produce:
        result = await tool.safe_execute({"instruction": "Recommend the lower full-term cost.",
            "title": "Recommendation", "format": "docx", "tabular_ids": ["table"],
            "findings": {"recommendations": [{"action": "Select lower cost"}]}}, _context())
    assert result.is_error and result.error_code == "validation_error" and result.effect_not_started
    prepare.assert_awaited_once()
    produce.assert_not_awaited()


@pytest.mark.asyncio
async def test_recommendation_uses_one_already_established_objective_not_model_findings():
    tool = ProfessionalProductionTool()
    prepared = {"contexts": [{"tabular_id": "table", "rankings": {"total_cost": []}}]}
    with patch("cyrenza.tools.professional_production._prepare_tabular_draft", AsyncMock(return_value=(prepared, _context()))), \
         patch.object(tool._operations, "safe_execute", AsyncMock(return_value=ToolResult.success({"artifact_id": "revised"}))) as produce:
        result = await tool.safe_execute({"instruction": "Recommend the lower full-term cost.",
            "title": "Recommendation", "format": "docx", "tabular_ids": ["table"],
            "findings": {"recommendations": [{"action": "Wrong model-selected winner"}]}}, _context())
    assert not result.is_error
    assert produce.await_args.args[0]["artifact"]["tabular_ranking"] == {"tabular_id": "table", "column_key": "total_cost"}


@pytest.mark.asyncio
async def test_recommendation_does_not_choose_between_multiple_objectives():
    tool = ProfessionalProductionTool()
    prepared = {"contexts": [{"tabular_id": "table", "rankings": {"total_cost": [], "leverage": []}}]}
    with patch("cyrenza.tools.professional_production._prepare_tabular_draft", AsyncMock(return_value=(prepared, _context()))), \
         patch.object(tool._operations, "safe_execute", AsyncMock()) as produce:
        result = await tool.safe_execute({"instruction": "Prepare the recommendation.",
            "title": "Recommendation", "format": "docx", "tabular_ids": ["table"],
            "findings": {"recommendations": [{"action": "Choose a lender"}]}}, _context())
    assert result.is_error and result.effect_not_started
    produce.assert_not_awaited()


def test_document_findings_contract_matches_the_synthesis_reader() -> None:
    from cyrenza.tools.artifact_synthesis.spec import Findings

    fields = ProfessionalProductionTool().parameters['properties']['findings']['properties']
    for field in fields:
        findings = Findings.from_dict({field: [{'controlled': 'content'}]})
        assert getattr(findings, field) == [{'controlled': 'content'}]


@pytest.mark.asyncio
async def test_independent_instruction_produces_working_material() -> None:
    tool = ProfessionalProductionTool()
    with patch.object(
        tool._operations,
        "safe_execute",
        AsyncMock(return_value=ToolResult.success({"artifact_id": "artifact"})),
    ) as execute:
        result = await tool.safe_execute(
            {
                "instruction": "Draft the screening note.",
                "title": "Screening note",
                "format": "docx",
            },
            _context(),
        )
    assert result.is_error is False
    request = execute.await_args.args[0]
    assert request["action"] == "produce_working_material"
    assert request["artifact"]["narrative"].startswith("The established conclusion")


@pytest.mark.asyncio
async def test_governed_instruction_uses_existing_internal_authority() -> None:
    tool = ProfessionalProductionTool()
    with patch.object(
        tool._operations,
        "safe_execute",
        AsyncMock(return_value=ToolResult.success({"artifact_id": "artifact"})),
    ) as execute:
        result = await tool.safe_execute(
            {
                "instruction": "Produce the accepted quarterly report.",
                "title": "Quarterly report",
                "format": "pdf",
            },
            _context(work_id="work"),
        )
    assert result.is_error is False
    assert execute.await_args.args[0]["action"] == "produce_work_output"
    assert execute.await_args.args[0]["submit_for_review"] is False


@pytest.mark.asyncio
async def test_deal_context_does_not_create_another_owner_for_a_table_draft():
    tool = ProfessionalProductionTool()
    with patch.object(tool._operations, "safe_execute", AsyncMock(return_value=ToolResult.success({"artifact_id": "draft"}))) as execute:
        result = await tool.safe_execute({"instruction": "Produce the comparison for review.", "title": "Comparison",
            "format": "docx", "tabular_ids": ["table"]}, _context(deal_id="deal"))
    assert not result.is_error
    assert execute.await_count == 1
    assert execute.await_args.args[0]["action"] == "produce_working_material"


@pytest.mark.asyncio
async def test_ordinary_deal_document_does_not_create_an_acceptance_lifecycle():
    tool = ProfessionalProductionTool()
    with patch.object(tool._operations, "safe_execute", AsyncMock(return_value=ToolResult.success({"artifact_id": "draft"}))) as execute:
        result = await tool.safe_execute({"instruction": "Produce the memorandum.", "title": "Memorandum", "format": "docx"}, _context(deal_id="deal"))
    assert not result.is_error
    assert execute.await_count == 1
    assert execute.await_args.args[0]["action"] == "produce_working_material"
    assert "acceptance_requirements" not in execute.await_args.args[0]
