"""Phase 5 — per-tenant memory consolidation driver.

Covers the nightly job that finds (user, entity) buckets with ≥ 10 live
memories and invokes `consolidate_entity_memories`. Idempotence is
guaranteed by the importance-floor filter: once consolidation drops
originals to 0.3, they no longer count toward a second run.
"""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

from cyrenza import models as _models  # noqa: F401


async def _seed_entity_memories(
    db_session, *, count=12, entity="Acme Corp",
    tenant="t1", user="u1", importance=0.7,
):
    from cyrenza.models import MemoryRow

    ids = []
    for i in range(count):
        mem_id = str(uuid.uuid4())
        row = MemoryRow(
            id=mem_id,
            tenant_id=tenant,
            user_id=user,
            workspace_id="w1",
            agent_id="finance-agent",
            content=f"Fact {i} about {entity}",
            memory_type="entity",
            importance=importance,
            entities=[entity],
        )
        db_session.add(row)
        ids.append(mem_id)
    await db_session.commit()
    return ids


class TestRunTenantConsolidation:
    @pytest.mark.asyncio
    async def test_consolidation_runs_at_threshold(self, db_session):
        from cyrenza.memory.consolidation import run_tenant_consolidation

        await _seed_entity_memories(db_session, count=12, entity="Acme Corp")

        # Stub the inner LLM-powered consolidation.
        with patch(
            "cyrenza.memory.store.consolidate_entity_memories",
            new=AsyncMock(return_value="consolidated-id-1"),
        ):
            summary = await run_tenant_consolidation("t1", db_session)

        assert summary["consolidated"] == 1
        assert summary["entities_scanned"] >= 1

    @pytest.mark.asyncio
    async def test_skipped_below_threshold(self, db_session):
        from cyrenza.memory.consolidation import run_tenant_consolidation

        await _seed_entity_memories(db_session, count=5, entity="Below Threshold")

        with patch(
            "cyrenza.memory.store.consolidate_entity_memories",
            new=AsyncMock(return_value=None),
        ) as mock_inner:
            summary = await run_tenant_consolidation("t1", db_session)

        assert summary["consolidated"] == 0
        assert mock_inner.await_count == 0

    @pytest.mark.asyncio
    async def test_importance_floor_avoids_reconsolidation(self, db_session):
        """Once originals are downgraded to 0.3, the next run must NOT
        re-invoke consolidation for that same entity."""
        from cyrenza.memory.consolidation import run_tenant_consolidation

        # Seed 12 memories already at importance=0.3 (simulating post-consolidation state).
        await _seed_entity_memories(
            db_session, count=12, entity="Consolidated Inc", importance=0.3,
        )

        with patch(
            "cyrenza.memory.store.consolidate_entity_memories",
            new=AsyncMock(return_value="should-not-be-called"),
        ) as mock_inner:
            summary = await run_tenant_consolidation("t1", db_session)

        assert summary["consolidated"] == 0
        assert mock_inner.await_count == 0

    @pytest.mark.asyncio
    async def test_failure_recorded_in_summary(self, db_session):
        from cyrenza.memory.consolidation import run_tenant_consolidation

        await _seed_entity_memories(db_session, count=12, entity="Boom Co")

        with patch(
            "cyrenza.memory.store.consolidate_entity_memories",
            new=AsyncMock(side_effect=RuntimeError("llm down")),
        ):
            summary = await run_tenant_consolidation("t1", db_session)

        assert summary["failed"] >= 1
        assert summary["consolidated"] == 0


class TestGlobalConsolidation:
    @pytest.mark.asyncio
    async def test_feature_flag_disabled_returns_early(self, db_session):
        from cyrenza.config import Settings
        from cyrenza.memory.consolidation import run_global_consolidation

        class _Off(Settings):
            memory_consolidation_enabled: bool = False

        with patch("cyrenza.config.get_settings", return_value=_Off()):
            class _Factory:
                def __call__(self, *a, **kw):
                    return self

                async def __aenter__(self):
                    return db_session

                async def __aexit__(self, *exc):
                    return False

            result = await run_global_consolidation(_Factory())
        assert result == {"status": "disabled"}

    @pytest.mark.asyncio
    async def test_metrics_increment_on_success(self, db_session):
        from cyrenza.memory.consolidation import run_tenant_consolidation
        from cyrenza.observability.metrics import MEMORY_CONSOLIDATIONS_TOTAL

        await _seed_entity_memories(db_session, count=12, entity="Metric Corp")

        before = MEMORY_CONSOLIDATIONS_TOTAL.labels(tenant_id="t1")._value.get()

        with patch(
            "cyrenza.memory.store.consolidate_entity_memories",
            new=AsyncMock(return_value="mid"),
        ):
            await run_tenant_consolidation("t1", db_session)

        after = MEMORY_CONSOLIDATIONS_TOTAL.labels(tenant_id="t1")._value.get()
        assert after == before + 1

    @pytest.mark.asyncio
    async def test_failure_metric_increments(self, db_session):
        from cyrenza.memory.consolidation import run_tenant_consolidation
        from cyrenza.observability.metrics import MEMORY_CONSOLIDATION_FAILURES_TOTAL

        await _seed_entity_memories(db_session, count=12, entity="Fail Corp")

        before = MEMORY_CONSOLIDATION_FAILURES_TOTAL.labels(tenant_id="t1")._value.get()

        with patch(
            "cyrenza.memory.store.consolidate_entity_memories",
            new=AsyncMock(side_effect=RuntimeError("nope")),
        ):
            await run_tenant_consolidation("t1", db_session)

        after = MEMORY_CONSOLIDATION_FAILURES_TOTAL.labels(tenant_id="t1")._value.get()
        assert after == before + 1
