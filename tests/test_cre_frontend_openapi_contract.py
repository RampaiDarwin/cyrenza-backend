"""Frontend-facing OpenAPI contract for Cyrenza's CRE product surfaces."""
from __future__ import annotations

from cyrenza.app import create_app


def _response_schema(spec: dict, path: str, method: str) -> dict:
    responses = spec["paths"][path][method]["responses"]
    response = responses.get("200") or responses.get("201") or responses.get("202")
    return response["content"]["application/json"]["schema"]


def test_primary_cre_product_endpoints_publish_explicit_response_contracts() -> None:
    spec = create_app().openapi()
    expected_refs = {
        ("/v1/deal-intakes", "post"): "DealIntakeDetailResponse",
        ("/v1/users/me", "get"): "UserProfileResponse",
        ("/v1/users/me", "put"): "UserProfileResponse",
        ("/v1/workspaces", "get"): None,
        ("/v1/artifacts/{artifact_id}", "get"): "ArtifactMetadataResponse",
        (
            "/v1/artifacts/{artifact_id}/preview", "get",
        ): "ArtifactPreviewResponse",
        (
            "/v1/artifacts/{artifact_id}/revisions-diff", "get",
        ): "ArtifactRevisionDiffResponse",
        (
            "/v1/workspaces/{workspace_id}/artifacts", "get",
        ): "WorkspaceArtifactListResponse",
        ("/v1/deals", "get"): "DealListResponse",
        ("/v1/deals/{deal_id}", "get"): "DealDetailResponse",
        ("/v1/deals/{deal_id}/activity", "get"): "DealActivityResponse",
        ("/v1/deals/{deal_id}/brief", "get"): "DealBriefEnvelope",
        (
            "/v1/deals/{deal_id}/commercial-context", "get",
        ): "DealCommercialContextEnvelope",
        ("/v1/deals/{deal_id}/deal-room", "get"): "DealRoomResponse",
        ("/v1/deals/{deal_id}/review-schema", "get"): "ReviewSchemaResponse",
        ("/v1/deals/{deal_id}/tables/rent-roll", "get"): "TableRowsResponse",
        (
            "/v1/deals/{deal_id}/review-tables/{table_name}",
            "get",
        ): "NativeReviewTableResponse",
        (
            "/v1/deals/{deal_id}/analysis/input-schema",
            "get",
        ): "AnalysisInputSchemaResponse",
        ("/v1/deals/{deal_id}/analysis/runs", "get"): "AnalysisRunListResponse",
        (
            "/v1/deals/{deal_id}/decision-packages/{package_id}",
            "get",
        ): "DecisionPackageDetailResponse",
        (
            "/v1/deals/{deal_id}/decision-packages/{package_id}/activity",
            "get",
        ): "DecisionActivityResponse",
        (
            "/v1/deals/{deal_id}/tabular-reviews/{review_id}/position",
            "get",
        ): "TabularSchedulePosition",
        (
            "/v1/deals/{deal_id}/tabular-reviews/{review_id}/acceptance",
            "post",
        ): "TabularSchedulePosition",
        (
            "/v1/deals/{deal_id}/documents/{document_id}/interpretations",
            "get",
        ): "DocumentInterpretationRunListResponse",
        (
            "/v1/deals/{deal_id}/documents/{document_id}/candidate-facts",
            "get",
        ): "CandidateFactListResponse",
        (
            "/v1/deals/{deal_id}/document-relationships",
            "get",
        ): "DocumentRelationshipListResponse",
        (
            "/v1/deals/{deal_id}/documents/{document_id}/reextract",
            "post",
        ): "DocumentReextractionQueuedResponse",
        ("/v1/vault/files", "get"): "VaultFileListResponse",
        ("/v1/vault/files/{file_id}", "get"): "VaultFileDetailResponse",
        (
            "/v1/vault/files/{file_id}/evidence", "get",
        ): "VaultEvidenceInspectionResponse",
        ("/v1/vault/search", "get"): "VaultSearchResponse",
        ("/v1/vault/upload", "post"): "VaultUploadResponse",
        (
            "/v1/firm-intelligence/records",
            "get",
        ): "FirmIntelligenceRecordListResponse",
        (
            "/v1/firm-intelligence/underwriting-precedents",
            "get",
        ): "UnderwritingPrecedentListResponse",
        (
            "/v1/firm-intelligence/outcome-comparisons",
            "get",
        ): "OutcomeComparisonListResponse",
        (
            "/v1/firm-intelligence/outcome-comparisons/{record_id}",
            "get",
        ): "OutcomeComparisonResponse",
        (
            "/v1/firm-intelligence/precedent", "get",
        ): "DealPrecedentListResponse",
        (
            "/v1/firm-intelligence/precedent/{precedent_id}", "get",
        ): "DealPrecedentDetailResponse",
        (
            "/v1/firm-intelligence/performance", "get",
        ): "PerformanceLearningListResponse",
        (
            "/v1/firm-intelligence/performance/{performance_id}", "get",
        ): "PerformanceLearningDetailResponse",
    }
    for (path, method), model_name in expected_refs.items():
        if path == "/v1/workspaces":
            assert _response_schema(spec, path, method)["items"] == {
                "$ref": "#/components/schemas/WorkspaceResponse",
            }
            continue
        assert _response_schema(spec, path, method) == {
            "$ref": f"#/components/schemas/{model_name}",
        }


def test_deal_taxonomy_and_public_vault_boundary_are_openapi_enforced() -> None:
    schemas = create_app().openapi()["components"]["schemas"]
    deal_types = schemas["DealResponse"]["properties"]["deal_type"]["enum"]
    assert deal_types == [
        "acquisition",
        "refinance",
        "debt_placement",
        "development",
        "lease_transaction",
        "disposition",
        "workout",
        "asset_review",
    ]

    upload_fields = schemas["VaultUploadResponse"]["properties"]
    file_fields = schemas["VaultFileDetailResponse"]["properties"]
    core_review_fields = schemas["CoreReviewRowResponse"]["properties"]
    assert "storage_path" not in upload_fields
    assert "storage_path" not in file_fields
    assert "tenant_id" not in core_review_fields
    assert "deal_links" in file_fields


def test_frontend_uses_canonical_analysis_routes_only() -> None:
    paths = create_app().openapi()["paths"]
    assert "/v1/deals/{deal_id}/analysis/runs" in paths
    assert "/v1/deals/{deal_id}/analysis/input-schema" in paths
    assert "/v1/deals/{deal_id}/underwriting/runs" not in paths
    assert "/v1/deals/{deal_id}/underwriting/input-schema" not in paths


def test_firm_intelligence_family_and_multi_type_filters_are_typed() -> None:
    operation = create_app().openapi()["paths"][
        "/v1/firm-intelligence/records"
    ]["get"]
    parameters = {
        parameter["name"]: parameter for parameter in operation["parameters"]
    }
    family_schema = parameters["family"]["schema"]["anyOf"][0]
    assert family_schema["enum"] == [
        "firm_playbook", "precedents", "outcomes",
    ]
    record_types_schema = parameters["record_types"]["schema"]["anyOf"][0]
    assert record_types_schema["type"] == "array"
    assert record_types_schema["items"]["enum"] == [
        "decision",
        "assumption",
        "benchmark",
        "risk",
        "criteria",
        "relationship",
        "outcome",
    ]
