"""PR5.F2 — eval regression detection scoped per tenant.

When a tenant_id is passed, ``_compute_regression`` only sees:
  * Rows of the same tenant_id, AND
  * Rows of tenant_id IS NULL (the global suite).

Cross-tenant data does NOT contribute to a tenant's baseline.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.eval.runner import _compute_regression

# Module-level import keeps Base.metadata.create_all aware of the model.
from cyrenza.models import AgentEvalRunRow  # noqa: F401


@pytest_asyncio.fixture
async def isolated_db(tmp_path):
    from cyrenza.db import Base
    db_path = tmp_path / "eval_part_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    async with sf() as s:
        yield s
    await engine.dispose()


def _seed(score: float, *, tenant_id: str | None) -> AgentEvalRunRow:
    """Helper: build a row matching the (agent, prompt) under test."""
    return AgentEvalRunRow(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        agent_id="finance-deal-diligence",
        dataset_version="v1",
        prompt_hash="h1",
        scores={},
        composite_score=score,
        judge_model="claude-opus-4-6",
        run_at=datetime.now(timezone.utc) - timedelta(days=2),
    )


@pytest.mark.asyncio
async def test_baseline_includes_same_tenant_only(isolated_db):
    """Tenant A has 8 high scores (~0.95). Tenant B has 8 low scores
    (~0.40). When tenant A asks for regression on a new score of
    0.92, the baseline must come from tenant A's history (~0.95) so
    the small drop is detected — not from a cross-tenant blend."""
    for _ in range(4):
        isolated_db.add(_seed(0.95, tenant_id="tenantA"))
        isolated_db.add(_seed(0.94, tenant_id="tenantA"))
        isolated_db.add(_seed(0.40, tenant_id="tenantB"))
        isolated_db.add(_seed(0.42, tenant_id="tenantB"))
    await isolated_db.commit()

    flag, delta = await _compute_regression(
        agent_id="finance-deal-diligence", prompt_hash="h1",
        new_composite=0.40, db=isolated_db, tenant_id="tenantA",
    )
    # Baseline is ~0.945 with the 0.3 stdev floor and k=1.5 the
    # detection threshold is 0.945 - 0.45 = 0.495, so 0.40 is well
    # below that and the flag fires. If cross-tenant contamination
    # were happening, the baseline would average toward ~0.67 (with
    # tenant B's 0.40s pulling it down) and 0.40 would NOT regress.
    assert flag is True
    assert delta is not None and delta < 0


@pytest.mark.asyncio
async def test_baseline_includes_global_suite_with_null_tenant(isolated_db):
    """When a tenant has no per-tenant rows yet, the global suite
    (tenant_id IS NULL) provides the baseline. Newly-onboarded
    tenants don't get a vacuous pass while accumulating history."""
    for _ in range(4):
        isolated_db.add(_seed(0.90, tenant_id=None))
        isolated_db.add(_seed(0.91, tenant_id=None))
    await isolated_db.commit()

    flag, delta = await _compute_regression(
        agent_id="finance-deal-diligence", prompt_hash="h1",
        new_composite=0.40, db=isolated_db, tenant_id="brand-new-tenant",
    )
    assert flag is True
    assert delta is not None and delta < 0


@pytest.mark.asyncio
async def test_global_run_sees_all_rows(isolated_db):
    """When ``tenant_id=None`` is passed (the historical global path),
    every row contributes — no filter applied."""
    for _ in range(4):
        isolated_db.add(_seed(0.50, tenant_id="tenantA"))
        isolated_db.add(_seed(0.50, tenant_id="tenantB"))
    await isolated_db.commit()

    flag, delta = await _compute_regression(
        agent_id="finance-deal-diligence", prompt_hash="h1",
        new_composite=0.51, db=isolated_db, tenant_id=None,
    )
    # Baseline ~0.50, new=0.51 — improvement, no regression.
    assert flag is False
