"""Phase B5 — replay corpus FULL set.

Runs nightly via ``.github/workflows/nightly-workload.yml`` with
``-m replay_full`` AND ``CYRENZA_REPLAY_REAL_LLM=1``. Unlike the
smoke tier (which uses deterministic stub embeddings and asserts
only that routing completes), full tier expects real LLM routing
and asserts the specific-industry + tool-category matches. Without
the env var set, each fixture is skipped — nothing runs uselessly
and PR-time collection stays fast.

See FIXTURES.md for the operator procedure to grow the corpus
toward 50 real anonymized requests.
"""

from __future__ import annotations

import os

import pytest

# Register every ORM table before any fixture runs.
import cyrenza.models  # noqa: F401

from .assertions import assert_replay_full
from .loader import load_all_fixtures, run_route_only

ALL_FIXTURES = load_all_fixtures()


# Skip every full-tier test unless the operator has opted in with
# the env var. Keeps the marker usable in CI without stub embeddings
# throwing false positives. The env-var pattern mirrors
# ``test_artifact_e2e_workload.py``'s CYRENZA_RUN_WORKLOAD_TESTS.
requires_real_llm = pytest.mark.skipif(
    os.environ.get("CYRENZA_REPLAY_REAL_LLM", "") not in ("1", "true", "yes"),
    reason=(
        "Full replay corpus requires real LLM routing — set "
        "CYRENZA_REPLAY_REAL_LLM=1 to enable. Nightly CI sets this "
        "via .github/workflows/nightly-workload.yml."
    ),
)


@pytest.mark.replay_full
@requires_real_llm
@pytest.mark.parametrize(
    "fixture", ALL_FIXTURES, ids=lambda f: f.id,
)
@pytest.mark.asyncio
async def test_replay_full_fixture(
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
    assert_replay_full(fixture, result)
