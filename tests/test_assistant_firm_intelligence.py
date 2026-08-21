"""The Assistant searches typed Firm Intelligence and prior deliverables together."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from cyrenza.models import FirmIntelligenceRecordRow
from cyrenza.tools.base import ToolContext
from cyrenza.tools.firm_intelligence import FirmIntelligenceTool


@pytest.mark.asyncio
async def test_combined_firm_intelligence_search_is_citable_and_complete(
    test_client, monkeypatch,
) -> None:
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        session.add(FirmIntelligenceRecordRow(
            id="fi-combined-search-record",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=None,
            record_type="decision",
            title="Atlantic Quarter acquisition decision",
            summary="Approved subject to anchor lease confirmation.",
            content={"decision": "approved"},
            source_links={"memo_artifact_id": "artifact-atlantic-quarter"},
            tags=["acquisition"],
            asset_class="retail",
            deal_type="acquisition",
            created_by_user_id="test-user-123",
        ))
        await session.commit()

        monkeypatch.setattr(
            "cyrenza.rag.embeddings.embed_text",
            lambda _query: [0.1, 0.2],
        )
        monkeypatch.setattr(
            "cyrenza.knowledge.retrieval.firm_knowledge_search",
            AsyncMock(return_value=[{
                "artifact_id": "artifact-prior-lease-review",
                "deal_id": "deal-prior-retail",
                "title": "Prior anchor lease review",
                "content": "Committee required current-effective break-right analysis.",
                "score": 0.91,
            }]),
        )
        ctx = ToolContext(
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            user_id="test-user-123",
            db=session,
            redis=AsyncMock(),
            tenant_role="admin",
            enforce_authorization=True,
        )
        result = await FirmIntelligenceTool().safe_execute({
            "action": "search",
            "query": "Atlantic Quarter",
            "limit": 10,
        }, ctx)

    assert result.is_error is False, result.error_message
    assert result.data["verification_complete"] is True
    assert result.data["verification_query"] == "Atlantic Quarter"
    assert result.data["count"] == 1
    assert result.data["prior_artifact_count"] == 1
    assert result.data["records"][0]["citation_marker"].startswith("[FIRM:")
    assert result.data["prior_artifacts"][0]["citation_marker"].startswith("[FIRM:")


@pytest.mark.asyncio
async def test_prior_deliverable_failure_makes_verification_inconclusive(
    test_client, monkeypatch,
) -> None:
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        monkeypatch.setattr(
            "cyrenza.rag.embeddings.embed_text",
            lambda _query: (_ for _ in ()).throw(RuntimeError("embedding unavailable")),
        )
        ctx = ToolContext(
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            user_id="test-user-123",
            db=session,
            redis=AsyncMock(),
            tenant_role="admin",
            enforce_authorization=True,
        )
        result = await FirmIntelligenceTool().safe_execute({
            "action": "search", "query": "cold storage precedents",
        }, ctx)

    assert result.is_error is True
    assert "inconclusive" in result.error_message
