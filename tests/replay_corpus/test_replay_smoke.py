"""Phase B5 — replay corpus SMOKE subset.

Runs in the PR CI job ``replay-smoke`` (~10-20s). Only fixtures
tagged ``smoke`` in their YAML are executed. See FIXTURES.md for
the selection criteria.

The smoke runner exercises the REAL routing pipeline with stubbed
embeddings (see conftest.py :: stub_embeddings). An LLM call is
never made — this catches regressions in routing, agent selection,
and tool-registry wiring.
"""

from __future__ import annotations

import pytest

# Ensure every ORM table is registered before any fixture runs.
import cyrenza.models  # noqa: F401

from .assertions import assert_replay_smoke
from .loader import load_smoke_fixtures, run_route_only

SMOKE_FIXTURES = load_smoke_fixtures()


@pytest.mark.replay_smoke
@pytest.mark.parametrize(
    "fixture", SMOKE_FIXTURES, ids=lambda f: f.id,
)
@pytest.mark.asyncio
async def test_replay_smoke_fixture(
    fixture,
    replay_registry,
    replay_tenant_context,
    stub_embeddings,
):
    result = await run_route_only(
        fixture,
        registry=replay_registry,
        tenant_ctx=replay_tenant_context,
    )
    assert_replay_smoke(fixture, result)
