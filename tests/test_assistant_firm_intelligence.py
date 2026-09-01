"""The Assistant uses only deliberately governed Firm Intelligence."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from cyrenza.models import (
    DealDecisionPackageRow,
    DealInvestmentDecisionRow,
    DealRow,
)
from cyrenza.tools.base import ToolContext
from cyrenza.tools.firm_intelligence import FirmIntelligenceTool


@pytest.mark.asyncio
async def test_unpublished_decision_and_artifact_are_not_firm_intelligence(
    test_client, monkeypatch,
) -> None:
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        deal = DealRow(
            id="fi-combined-search-deal",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Atlantic Quarter acquisition decision",
            deal_type="acquisition",
            stage="closed",
            status="completed",
            currency="USD",
            created_by_user_id="test-user-123",
        )
        decision_package = DealDecisionPackageRow(
            id="fi-combined-search-package",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            status="approved",
            recommendation="approve",
            executive_summary="Anchor lease confirmation remains a condition.",
            submitted_by_user_id="test-user-123",
            finalized_at=datetime.now(UTC),
        )
        decision = DealInvestmentDecisionRow(
            id="fi-combined-search-decision",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            decision_package_id=decision_package.id,
            decision="approved",
            rationale="Approved subject to anchor lease confirmation.",
            conditions=["Confirm the anchor lease."],
            decided_by_user_id="test-user-123",
            recorded_by_user_id="test-user-123",
            decided_at=datetime.now(UTC),
        )
        session.add_all([deal, decision_package, decision])
        await session.commit()

        monkeypatch.setattr(
            "cyrenza.knowledge.retrieval.firm_knowledge_search",
            AsyncMock(side_effect=AssertionError("legacy corpus must not be queried")),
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
    assert result.data["count"] == 0
    assert result.data["records"] == []
    assert "prior_artifacts" not in result.data


@pytest.mark.asyncio
async def test_legacy_embedding_failure_cannot_break_governed_search(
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

    assert result.is_error is False
    assert result.data["records"] == []
