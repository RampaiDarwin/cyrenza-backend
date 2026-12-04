"""Frontend contract for the contracted Cyrenza product surface."""

from __future__ import annotations

from cyrenza.app import create_app


def _response_schema(spec: dict, path: str, method: str) -> dict:
    responses = spec["paths"][path][method]["responses"]
    response = responses.get("200") or responses.get("201") or responses.get("202")
    return response["content"]["application/json"]["schema"]


def test_primary_product_endpoints_publish_explicit_response_contracts() -> None:
    spec = create_app().openapi()
    assert not any("/underwriting/" in getattr(route,"path","") for route in create_app().routes)
    expected_refs = {
        ("/v1/deals/context", "post"): "DealContextEstablishResponse",
        ("/v1/deals", "get"): "DealListResponse",
        ("/v1/deals/{deal_id}", "get"): "DealDetailResponse",
        ("/v1/deals/{deal_id}/documents", "get"): "DealDocumentListResponse",
        ("/v1/tabular", "get"): "TabularListResponse",
        ("/v1/tabular/{tabular_id}", "get"): "TabularSummary",
        ("/v1/tabular/{tabular_id}/grid", "get"): "TabularGridResponse",
        ("/v1/tabular/{tabular_id}/grid/query", "post"): "TabularGridResponse",
        ("/v1/vault/files", "get"): "VaultFileListResponse",
        ("/v1/vault/files/{file_id}", "get"): "VaultFileDetailResponse",
        ("/v1/vault/search", "get"): "VaultSearchResponse",
        ("/v1/vault/upload", "post"): "VaultUploadResponse",
        ("/v1/firm-intelligence/standards", "get"): "FirmStandardListResponse",
        ("/v1/firm-intelligence/precedent", "get"): "DealPrecedentListResponse",
        (
            "/v1/firm-intelligence/precedent/{precedent_id}",
            "get",
        ): "DealPrecedentDetailResponse",
        (
            "/v1/firm-intelligence/performance",
            "get",
        ): "PerformanceLearningListResponse",
        (
            "/v1/firm-intelligence/performance/{performance_id}",
            "get",
        ): "PerformanceLearningDetailResponse",
        ("/v1/users/me", "get"): "UserProfileResponse",
        ("/v1/users/me", "put"): "UserProfileResponse",
        ("/v1/artifacts/{artifact_id}", "get"): "ArtifactMetadataResponse",
        (
            "/v1/artifacts/{artifact_id}/preview",
            "get",
        ): "ArtifactPreviewResponse",
        (
            "/v1/workspaces/{workspace_id}/artifacts",
            "get",
        ): "WorkspaceArtifactListResponse",
    }
    for (path, method), model_name in expected_refs.items():
        assert _response_schema(spec, path, method) == {
            "$ref": f"#/components/schemas/{model_name}",
        }


def test_deal_taxonomy_and_public_vault_boundary_are_openapi_enforced() -> None:
    schemas = create_app().openapi()["components"]["schemas"]
    assert schemas["DealResponse"]["properties"]["deal_type"]["enum"] == [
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
    assert "storage_path" not in upload_fields
    assert "storage_path" not in file_fields
    assert "deal_links" in file_fields


def test_frontend_contract_excludes_internal_production_ownership() -> None:
    spec = create_app().openapi()
    paths = spec["paths"]
    schemas = spec["components"]["schemas"]

    assert not any("professional-work" in path for path in paths)
    assert not any("deal-room" in path for path in paths)
    assert not any("/analysis/" in path for path in paths)
    assert not any("/diligence/" in path for path in paths)
    assert not any("decision-packages" in path for path in paths)
    assert not any("policy-evaluations" in path for path in paths)
    assert not any("underwriting-precedents" in path for path in paths)
    assert not any("outcome-comparisons" in path for path in paths)
    assert not any("professional_work" in str(schema).lower() for schema in schemas.values())


def test_tabular_has_one_global_frontend_identity() -> None:
    paths = create_app().openapi()["paths"]
    assert {
        path: set(operations)
        for path, operations in paths.items()
        if path.startswith("/v1/tabular")
    } == {
        "/v1/tabular": {"get"},
        "/v1/tabular/{tabular_id}": {"get"},
        "/v1/tabular/{tabular_id}/grid": {"get"},
        "/v1/tabular/{tabular_id}/grid/query": {"post"},
        "/v1/tabular/{tabular_id}/updates": {"get"},
        "/v1/tabular/{tabular_id}/export": {"get"},
    }
    assert not any("/deals/" in path and "tabular" in path for path in paths)
    assert not any("review_id" in path for path in paths if "tabular" in path)


def test_ungoverned_firm_intelligence_apis_are_not_published() -> None:
    paths = create_app().openapi()["paths"]
    assert "/v1/firm-intelligence/records" not in paths
    assert not any("firm-policy-sets" in path for path in paths)
    assert not any("underwriting-precedents" in path for path in paths)
    assert not any("outcome-comparisons" in path for path in paths)
