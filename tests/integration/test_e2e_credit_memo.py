"""End-to-end Slice-1 proof against a RUNNING app on real infra (Phase 2.3).

This is the CI-able form of ``scripts/slice1_walk.py``:

    signup -> login -> credit memo -> persists -> log out -> log back in -> still there

It delegates to the walk script (the single source of truth) so the two can
never drift. Requires a running Cyrenza app reachable at ``CYRENZA_E2E_BASE_URL``
backed by real Postgres + Redis + a real model (Gemini free-tier is fine), e.g.:

    make stack-up
    make slice1-app                       # in another terminal
    CYRENZA_E2E_BASE_URL=http://localhost:8000 pytest -m e2e

Skips cleanly when that env isn't set or the app isn't reachable — so it never
breaks the unit job. The first live run is expected to surface real integration
bugs (Phase 2.2); fix them, then this test guards the slice on every run.
"""
from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.e2e


def _base_url() -> str:
    url = os.environ.get("CYRENZA_E2E_BASE_URL", "").strip()
    if not url:
        pytest.skip(
            "e2e: set CYRENZA_E2E_BASE_URL to a running app "
            "(see docs/runbooks/slice1_credit_memo.md)"
        )
    return url.rstrip("/")


def test_slice1_credit_memo_end_to_end():
    """The whole slice must pass — the walk returns 0 only when every step PASSes."""
    base = _base_url()

    import httpx

    # Reachability preflight: a missing server is a skip, not a confusing failure.
    try:
        httpx.get(base + "/health", timeout=5.0)
    except httpx.HTTPError as e:
        pytest.skip(f"e2e: app not reachable at {base} ({type(e).__name__}: {e})")

    # Point the walk at this app and run it. walk_main() prints PASS/FAIL per
    # step (captured by pytest) and returns: 0 = core slice passed, 2 = LLM
    # unavailable (quota/429 — inconclusive, skip), other = real core failure.
    os.environ["CYRENZA_BASE_URL"] = base
    from scripts.slice1_walk import main as walk_main

    code = walk_main()
    if code == 2:
        pytest.skip(
            "LLM unavailable (quota/429) — the credit memo was not exercised this run; "
            "this is infra, not a slice-logic failure. See captured stdout."
        )
    assert code == 0, "Slice-1 walk reported core failures — see captured stdout for the failing steps"
