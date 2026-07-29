from __future__ import annotations

import os
import uuid
from urllib.parse import urlparse

import pytest

pytestmark = pytest.mark.real_weaviate


def test_native_tenants_are_physically_isolated() -> None:
    weaviate = pytest.importorskip("weaviate")
    config = pytest.importorskip("weaviate.classes.config")
    query = pytest.importorskip("weaviate.classes.query")

    raw_url = os.getenv("CYRENZA_TEST_WEAVIATE_URL")
    if not raw_url:
        pytest.skip("CYRENZA_TEST_WEAVIATE_URL is not configured")
    parsed = urlparse(raw_url)
    name = f"CyrenzaTenantProbe{uuid.uuid4().hex[:12]}"
    api_key = os.getenv("CYRENZA_TEST_WEAVIATE_API_KEY", "")
    auth = (
        weaviate.auth.Auth.api_key(api_key)
        if api_key
        else None
    )
    client = weaviate.connect_to_local(
        host=parsed.hostname or "localhost",
        port=parsed.port or 8080,
        grpc_port=int(os.getenv("CYRENZA_TEST_WEAVIATE_GRPC_PORT", "50051")),
        auth_credentials=auth,
    )

    try:
        client.collections.create(
            name=name,
            properties=[
                config.Property(name="content", data_type=config.DataType.TEXT),
                config.Property(name="source_id", data_type=config.DataType.TEXT),
            ],
            vector_config=config.Configure.Vectors.self_provided(),
            multi_tenancy_config=config.Configure.multi_tenancy(
                enabled=True,
                auto_tenant_creation=False,
                auto_tenant_activation=False,
            ),
        )
        root = client.collections.get(name)
        root.tenants.create(["firm-a", "firm-b"])
        root.with_tenant("firm-a").data.insert(
            properties={"content": "Alpha rent roll", "source_id": "source-a"},
            vector=[1.0, 0.0],
        )
        root.with_tenant("firm-b").data.insert(
            properties={"content": "Beta rent roll", "source_id": "source-b"},
            vector=[1.0, 0.0],
        )

        def _sources(tenant: str) -> set[str]:
            response = root.with_tenant(tenant).query.near_vector(
                near_vector=[1.0, 0.0],
                limit=10,
                return_metadata=query.MetadataQuery(distance=True),
            )
            return {
                str(obj.properties.get("source_id"))
                for obj in response.objects
            }

        assert _sources("firm-a") == {"source-a"}
        assert _sources("firm-b") == {"source-b"}

        root.tenants.remove("firm-a")
        assert root.tenants.exists("firm-a") is False
        assert root.tenants.exists("firm-b") is True
        assert _sources("firm-b") == {"source-b"}
    finally:
        if client.collections.exists(name):
            client.collections.delete(name)
        client.close()
