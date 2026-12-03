"""Fail closed when implementation drifts from Cyrenza's product truth."""

from __future__ import annotations

import inspect
import json
from pathlib import Path

from cyrenza.models import AssistantPresentationReferenceOut, ChatRequest
from cyrenza.pipeline import presentation
from cyrenza.pipeline._tool_execution import _model_tool_result_content
from cyrenza.scheduler import runner
from cyrenza.tools import create_artifact
from cyrenza.tools.base import ToolResult
from cyrenza.tools.firm_intelligence import FirmIntelligenceTool

ROOT = Path(__file__).resolve().parents[1]


def test_tabular_execution_state_and_every_small_table_subject_survive_model_projection():
    data = {
        "tabular_id": "table", "title": "Lender comparison", "status": "running",
        "columns": [{"column_id": "amount", "label": "Loan amount", "instruction": "x" * 20_000}],
        "rows": [{"row_id": str(i), "label": f"Lender {i}"} for i in range(3)],
        "cells": [{
            "row_id": str(i), "column_id": "amount", "display_value": f"USD {i}",
            "execution_status": "failed", "is_stale": True,
            "error": "Prior quotation could not be verified",
            "provenance_sources": [{"source_id": f"source-{i}", "quoted_text": "x" * 20_000}],
        } for i in range(3)],
        "execution": {"status": "completed", "durable": True},
    }
    content = _model_tool_result_content(ToolResult.success(data), "tabular")
    assert len(content) < 16_000
    assert content.index('"execution"') < content.index('"preview_rows"')
    projected = json.loads(content[content.index('{'):content.rindex('}') + 1])
    assert projected["execution"]["status"] == "completed"
    assert projected["preview_complete"] is True
    assert [row["subject"] for row in projected["preview_rows"]] == ["Lender 0", "Lender 1", "Lender 2"]
    assert projected["preview_rows"][2]["answers"][0]["sources"] == [{"source_id": "source-2"}]
    # Audit storage is untouched; only the model's projection is compact.
    assert len(data["cells"][0]["provenance_sources"][0]["quoted_text"]) == 20_000
    data["total_rows"] = 500
    limited = _model_tool_result_content(ToolResult.success(data), "tabular")
    assert '"preview_complete": false' in limited
    data["execution"]["status"] = "queued"
    data["execution"]["completion_mode"] = "automatic"
    data["execution"]["user_action_required_to_finish"] = False
    pending = _model_tool_result_content(ToolResult.success(data), "tabular")
    assert '"current_result_available": false' in pending
    assert '"user_action_required_to_finish": false' in pending
    assert '"execution": {"status": "queued"' in pending
    assert "Prior quotation" not in pending
    assert "USD" not in pending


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


def test_existing_product_modules_are_not_mandatory_service_entrances() -> None:
    constitution = (ROOT / "docs/product/cyrenza_product_constitution.md").read_text()
    assert "no separate Cyrenza workspace" in constitution
    assert "Collections, Vault, Firm Intelligence, Tabular and the web app are not presumed\nproduct requirements" in constitution
    assert "The browser's last-selection\npreference does not govern a new external instruction" in constitution
    assert "Delivery retries must not repeat production" in constitution
    assert "Do not delete or unlink historical records" in constitution


def test_active_cre_instructions_follow_the_product_constitution() -> None:
    active_instructions = "\n".join(
        path.read_text()
        for path in sorted(
            (ROOT / "cyrenza/agents/definitions/commercial_real_estate").glob("*.yaml")
        )
    ).lower()
    normalized_instructions = " ".join(active_instructions.split())
    for stale in (
        "deal creation has only two user modes",
        "assistant-led creation through home",
        "direct manual creation",
        "confirm_deal_creation",
        "tabular may begin from home",
        "two working surfaces",
    ):
        assert stale not in active_instructions
    assert "the commercial deal already exists outside cyrenza" in normalized_instructions
    assert "capability: confirm_deal_context" in active_instructions
    assert "tabular is a structured result inside the same assistant interaction" in normalized_instructions


def test_assistant_runtime_has_no_expert_routing_control_plane() -> None:
    removed = (
        ROOT / "cyrenza/agents/router.py",
        ROOT / "cyrenza/agents/routing_audit.py",
        ROOT / "cyrenza/agents/routing_confidence.py",
        ROOT / "cyrenza/agents/routing_pre_and_post.py",
        ROOT / "cyrenza/assistant/capability_composition.py",
        ROOT / "cyrenza/pipeline/intent_classifier.py",
    )
    assert not any(path.exists() for path in removed)

    from cyrenza.agents.registry import AgentRegistry
    from cyrenza.tools.registry import init_tool_registry

    registry = AgentRegistry(str(ROOT / "cyrenza/agents/definitions"))
    registry.load()
    assert [item.agent_id for item in registry.list_all()] == ["assistant"]
    tabular = init_tool_registry().get("tabular")
    assert tabular is not None
    assert "action" not in tabular.parameters["properties"]
    assert len(tabular.parameters["properties"]) <= 8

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
    assert "DealCreate" not in schema["components"]["schemas"]
    context_fields = schema["components"]["schemas"]["DealContextEstablish"]["properties"]
    for forbidden in (
        "stage",
        "status",
        "assigned_user_id",
        "headline_amount",
        "participants",
        "critical_dates",
        "professional_work",
    ):
        assert forbidden not in context_fields
    assert "DealMutationResponse" not in schema["components"]["schemas"]
    assert "professional_work_id" not in schema["components"]["schemas"]["DealContextEstablishResponse"]["properties"]
    assert "DealContractResponse" not in schema["components"]["schemas"]
    assert "/v1/deals/contract" not in paths
    assert set(paths["/v1/deals/{deal_id}"]) == {"get"}
    assert "/v1/deals/{deal_id}/documents/{document_id}" not in paths
    assert set(schema["components"]["schemas"]["DealCapabilitiesResponse"]["properties"]) == {
        "workspace_role",
        "can_bring_deal",
        "can_attach_files",
        "can_share",
    }
    assert {
        path: set(operations)
        for path, operations in paths.items()
        if path.startswith("/v1/deal-intakes")
    } == {
        "/v1/deal-intakes/{intake_id}": {"get"},
        "/v1/deal-intakes/{intake_id}/confirm": {"post"},
        "/v1/deal-intakes/{intake_id}/cancel": {"post"},
    }


def test_public_tabular_contract_is_result_focused() -> None:
    from cyrenza.app import create_app

    paths = create_app().openapi()["paths"]
    public_tabular = {
        path: set(operations)
        for path, operations in paths.items()
        if path.startswith("/v1/tabular")
    }
    assert public_tabular == {
        "/v1/tabular": {"get"},
        "/v1/tabular/{tabular_id}": {"get"},
        "/v1/tabular/{tabular_id}/grid": {"get"},
        "/v1/tabular/{tabular_id}/grid/query": {"post"},
        "/v1/tabular/{tabular_id}/updates": {"get"},
        "/v1/tabular/{tabular_id}/export": {"get"},
    }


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
    # Removal means absent from runtime routing, not hidden from OpenAPI.
    from cyrenza.app import create_app
    mounted = [getattr(route,"path","") for route in create_app().routes]
    assert not any("outcome-comparisons" in path for path in mounted)
    assert not any("underwriting-precedents" in path or "comparable-precedents" in path for path in mounted)
    assert "/v1/deals/contract" not in mounted
    assert "/v1/deals/{deal_id}/outcomes" not in mounted
    assert not any("underwriting-precedents" in path for path in paths)
    assert not any("comparable-precedents" in path for path in paths)


def test_internal_assignment_authority_is_not_a_frontend_product_contract() -> None:
    from cyrenza.app import create_app

    paths = create_app().openapi()["paths"]
    assert not any("professional-work" in path for path in paths)
    assert "/v1/artifacts/{artifact_id}/connect-to-deal" in paths
    assert "/v1/artifacts/{artifact_id}/continue-as-professional-work" not in paths

    # Removing an obsolete product contract means unmounting it, not merely
    # hiding it from OpenAPI. No frontend or Assistant caller uses this route.
    assert not any(route.path == "/v1/professional-work/contract" for route in create_app().routes)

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


def test_document_result_to_model_contains_saved_file_not_backend_identifiers() -> None:
    content = _model_tool_result_content(ToolResult.success({
        "artifact_id": "4d8e8f51-0f6b-48a5-a64f-47552d004316",
        "deal_id": None,
        "material_state": "conversation_working_material",
        "title": "Lender comparison",
        "filename": "comparison.docx",
        "format": "docx",
        "size_bytes": 38443,
        "download_url": "/v1/artifacts/4d8e8f51-0f6b-48a5-a64f-47552d004316/download",
    }), "professional_production")
    assert '"saved": true' in content
    assert '"filename": "comparison.docx"' in content
    assert "artifact_id" not in content
    assert "deal_id" not in content
    assert "4d8e8f51" not in content


def test_conversation_has_one_durable_result_channel() -> None:
    from cyrenza.models import ConversationDetail, MessageOut

    assert "artifacts" not in ConversationDetail.model_fields
    assert "results" in MessageOut.model_fields


def test_completed_work_cannot_silently_publish_firm_intelligence() -> None:
    from cyrenza.db import Base

    artifact_source = inspect.getsource(create_artifact)
    scheduler_source = inspect.getsource(runner)
    tool_source = inspect.getsource(FirmIntelligenceTool)

    assert "enqueue_firm_knowledge_ingest" not in artifact_source
    assert "_run_firm_knowledge_ingest_drainer" not in scheduler_source
    assert "firm_knowledge_search" not in tool_source
    assert "prior_artifacts" not in tool_source
    assert not (ROOT / "cyrenza/knowledge/ingest.py").exists()
    assert not (ROOT / "cyrenza/knowledge/retrieval.py").exists()
    assert "get_tenant_settings" not in (ROOT / "cyrenza/pipeline/stream.py").read_text()
    assert "firm_knowledge_ingest_queue" not in Base.metadata.tables
