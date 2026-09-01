"""Fail closed when implementation drifts from Cyrenza's product truth."""

from __future__ import annotations

import inspect
from pathlib import Path

from cyrenza.models import AssistantPresentationReferenceOut, ChatRequest
from cyrenza.pipeline import presentation
from cyrenza.pipeline._tool_execution import _model_tool_result_content
from cyrenza.scheduler import runner
from cyrenza.tools import create_artifact
from cyrenza.tools.base import ToolResult
from cyrenza.tools.firm_intelligence import FirmIntelligenceTool

ROOT = Path(__file__).resolve().parents[1]


def test_canonical_product_constitution_is_the_repository_authority() -> None:
    constitution = (ROOT / "docs/product/cyrenza_product_constitution.md").read_text()
    agents = (ROOT / "AGENTS.md").read_text()

    for required in (
        "Cyrenza is the business and the complete product",
        "The **Assistant** is the continuous way",
        "Tabular is a global structured form",
        "a Deal does not\nautomatically become Tabular",
        "do\nnot silently become Firm Intelligence",
    ):
        assert required in constitution

    assert "cyrenza_product_constitution.md" in agents
    assert "two working surfaces" not in agents.lower()


def test_tabular_result_never_exposes_internal_work_ownership() -> None:
    assert "professional_work_id" not in AssistantPresentationReferenceOut.model_fields
    assert "professional_context" not in ChatRequest.model_fields
    assert "tabular_context" in ChatRequest.model_fields
    assert "professional_work_id" not in inspect.getsource(presentation._reference)


def test_tabular_has_one_public_identity_and_no_deal_or_work_owned_api() -> None:
    from cyrenza.app import create_app

    schema = create_app().openapi()
    paths = schema["paths"]
    assert "/v1/tabular" in paths
    assert "/v1/tabular/{tabular_id}/grid" in paths
    assert not any("professional-work" in path and "tabular" in path for path in paths)
    assert not any("/deals/" in path and "tabular" in path for path in paths)
    for machinery in ("/runs", "/review", "/activity", "/output-context"):
        assert not any(path.startswith("/v1/tabular/") and machinery in path for path in paths)
    assert "/v1/tabular-templates" not in paths

    summary = schema["components"]["schemas"]["TabularSummary"]["properties"]
    assert "professional_work_id" not in summary
    assert "table_kind" not in summary
    assert "native_structure_name" not in summary
    assert "source_strategy" not in summary


def test_deals_api_does_not_publish_dashboard_composition() -> None:
    from cyrenza.app import create_app

    schema = create_app().openapi()
    paths = schema["paths"]
    assert "/v1/deals/{deal_id}/brief" not in paths
    assert "/v1/deals/{deal_id}/composition" not in paths
    assert "/v1/deals/{deal_id}/deal-room" not in paths

    deal_schema = schema["components"]["schemas"]["DealDetailResponse"]
    assert set(deal_schema["properties"]) == {
        "deal",
        "property",
        "properties",
        "capabilities",
    }
    assert "professional_work" not in schema["components"]["schemas"]["DealCreate"]["properties"]
    assert "professional_work_id" not in schema["components"]["schemas"]["DealMutationResponse"]["properties"]
    assert "initial_assignment_type_by_deal_type" not in schema["components"]["schemas"]["DealContractResponse"]["properties"]


def test_vault_public_contract_is_files_and_folders_not_evidence_machinery() -> None:
    from cyrenza.app import create_app

    paths = create_app().openapi()["paths"]
    assert "/v1/vault/files/{file_id}" in paths
    assert "/v1/vault/files/{file_id}/versions" in paths
    assert "/v1/vault/files/{file_id}/evidence" not in paths


def test_firm_intelligence_public_contract_is_governed_publications() -> None:
    from cyrenza.app import create_app

    paths = create_app().openapi()["paths"]
    for canonical in (
        "/v1/firm-intelligence/standards",
        "/v1/firm-intelligence/precedent",
        "/v1/firm-intelligence/performance",
    ):
        assert canonical in paths
    assert not any("firm-policy-sets" in path for path in paths)
    assert not any("policy-evaluations" in path for path in paths)
    assert not any("outcome-comparisons" in path for path in paths)
    assert not any("underwriting-precedents" in path for path in paths)
    assert not any("comparable-precedents" in path for path in paths)


def test_internal_assignment_authority_is_not_a_frontend_product_contract() -> None:
    from cyrenza.app import create_app

    paths = create_app().openapi()["paths"]
    assert not any("professional-work" in path for path in paths)
    assert "/v1/artifacts/{artifact_id}/connect-to-deal" in paths
    assert "/v1/artifacts/{artifact_id}/continue-as-professional-work" not in paths

    from cyrenza.tools.registry import init_tool_registry

    registry = init_tool_registry()
    assert registry.get("professional_work") is None
    for tool in registry._tools.values():
        properties = tool.parameters.get("properties", {})
        assert "professional_work_id" not in properties
        assert "work_evidence_id" not in properties
        assert "work_evidence_ids" not in properties


def test_removed_ownership_forks_are_physically_absent() -> None:
    from cyrenza.app import create_app
    from cyrenza.db import Base

    removed_tables = {
        "deal_professional_work",
        "deal_professional_work_components",
        "deal_professional_work_revisions",
        "deal_professional_work_subjects",
        "professional_work_briefs",
        "professional_work_brief_versions",
    }
    assert removed_tables.isdisjoint(Base.metadata.tables)
    runtime_paths = {route.path for route in create_app().routes if hasattr(route, "path")}
    assert not any(
        path.startswith("/v1/deals/{deal_id}/professional-work")
        for path in runtime_paths
    )
    for removed_file in (
        "cyrenza/cre/professional_brief.py",
        "cyrenza/cre/professional_brief_contract.py",
        "cyrenza/cre/professional_workpaper.py",
        "cyrenza/tools/professional_work.py",
    ):
        assert not (ROOT / removed_file).exists()


def test_internal_authority_ids_never_return_to_the_assistant_model() -> None:
    content = _model_tool_result_content(
        ToolResult.success(
            {
                "table_id": "table-1",
                "professional_work_id": "private-work",
                "nested": {
                    "authority_work_id": "private-authority",
                    "value": 42,
                },
                "rows": [
                    {
                        "work_evidence_id": "private-evidence",
                        "label": "Lease A",
                    }
                ],
            }
        )
    )
    assert "private-work" not in content
    assert "private-authority" not in content
    assert "private-evidence" not in content
    assert '"table_id": "table-1"' in content
    assert '"value": 42' in content
    assert '"label": "Lease A"' in content


def test_conversation_has_one_durable_result_channel() -> None:
    from cyrenza.models import ConversationDetail, MessageOut

    assert "artifacts" not in ConversationDetail.model_fields
    assert "results" in MessageOut.model_fields


def test_completed_work_cannot_silently_publish_firm_intelligence() -> None:
    artifact_source = inspect.getsource(create_artifact)
    scheduler_source = inspect.getsource(runner)
    tool_source = inspect.getsource(FirmIntelligenceTool)

    assert "enqueue_firm_knowledge_ingest" not in artifact_source
    assert "_run_firm_knowledge_ingest_drainer" not in scheduler_source
    assert "firm_knowledge_search" not in tool_source
    assert "prior_artifacts" not in tool_source
