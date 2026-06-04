"""Operator break-glass for the circuit breaker.

The standard breaker recovers on a timeout. These tests cover the
manual overrides an operator uses when that isn't fast enough or the
breaker tripped incorrectly.

Covers both the helper methods on ``AsyncCircuitBreaker`` and the
admin endpoints that wire them to HTTP.
"""

from __future__ import annotations

import pytest

from cyrenza.observability.circuit_breaker import (
    AsyncCircuitBreaker,
    CircuitOpenError,
    CircuitState,
    _breakers,
    list_breakers,
    reset_all_breakers,
)


@pytest.fixture(autouse=True)
def _clean_registry():
    """Every test gets a fresh breaker registry — singletons leak."""
    reset_all_breakers()
    yield
    reset_all_breakers()


class TestForceState:
    def test_force_open_stops_admitting_calls(self):
        breaker = AsyncCircuitBreaker("test-provider")
        assert breaker.is_closed
        breaker.force_state(CircuitState.OPEN)
        assert breaker.is_open

    def test_force_close_clears_failure_count(self):
        breaker = AsyncCircuitBreaker("test-provider", failure_threshold=3)
        breaker._failure_count = 10
        breaker.force_state(CircuitState.CLOSED)
        assert breaker.is_closed
        assert breaker._failure_count == 0

    def test_force_half_open_allows_probe(self):
        breaker = AsyncCircuitBreaker("test-provider")
        breaker.force_state(CircuitState.HALF_OPEN)
        assert breaker.state == CircuitState.HALF_OPEN


class TestForceOpenBlocksCalls:
    @pytest.mark.asyncio
    async def test_forced_open_rejects_with_circuit_open_error(self):
        breaker = AsyncCircuitBreaker("test-provider", reset_timeout_seconds=999)
        breaker.force_state(CircuitState.OPEN)

        async def _ok():
            return "should-not-execute"

        with pytest.raises(CircuitOpenError):
            await breaker.call(_ok)


class TestSnapshotShape:
    def test_snapshot_has_required_keys(self):
        breaker = AsyncCircuitBreaker("snap", failure_threshold=7, reset_timeout_seconds=45)
        snap = breaker.snapshot()
        assert snap["name"] == "snap"
        assert snap["state"] == "CLOSED"
        assert snap["failure_count"] == 0
        assert snap["failure_threshold"] == 7
        assert snap["reset_timeout_seconds"] == 45
        assert "half_open_calls" in snap
        assert "seconds_since_last_failure" in snap


class TestListBreakers:
    def test_list_returns_all_registered_snapshots(self):
        from cyrenza.observability.circuit_breaker import get_breaker
        get_breaker("llm:anthropic")
        get_breaker("llm:openai")
        snaps = list_breakers()
        names = sorted(s["name"] for s in snaps)
        assert names == ["llm:anthropic", "llm:openai"]

    def test_list_is_sorted(self):
        from cyrenza.observability.circuit_breaker import get_breaker
        get_breaker("zeta")
        get_breaker("alpha")
        get_breaker("mu")
        names = [s["name"] for s in list_breakers()]
        assert names == sorted(names)


class TestAdminEndpoints:
    @pytest.mark.asyncio
    async def test_list_endpoint_returns_breaker_snapshots(self):
        from unittest.mock import MagicMock

        from cyrenza.auth.middleware import AuthContext
        from cyrenza.observability.circuit_breaker import get_breaker
        from cyrenza.routers.admin.debug import admin_list_circuit_breakers

        get_breaker("llm:anthropic")
        get_breaker("llm:openai")

        auth = AuthContext(
            user_id="u", tenant_id="t-x",
            email="a@b.example", role="admin",
        )
        result = await admin_list_circuit_breakers(auth=auth)
        assert "breakers" in result
        names = {b["name"] for b in result["breakers"]}
        assert names == {"llm:anthropic", "llm:openai"}

    @pytest.mark.asyncio
    async def test_force_open_endpoint_changes_state(self):
        from cyrenza.auth.middleware import AuthContext
        from cyrenza.observability.circuit_breaker import get_breaker
        from cyrenza.routers.admin.debug import admin_force_circuit_breaker

        breaker = get_breaker("llm:target")

        auth = AuthContext(
            user_id="u", tenant_id="t-x",
            email="a@b.example", role="admin",
        )
        result = await admin_force_circuit_breaker(
            name="llm:target", action="open", auth=auth,
        )
        assert result["new_state"] == "OPEN"
        assert breaker.is_open

    @pytest.mark.asyncio
    async def test_reset_endpoint_transitions_to_closed(self):
        from cyrenza.auth.middleware import AuthContext
        from cyrenza.observability.circuit_breaker import get_breaker
        from cyrenza.routers.admin.debug import admin_force_circuit_breaker

        breaker = get_breaker("llm:reset-me")
        breaker.force_state(CircuitState.OPEN)

        auth = AuthContext(
            user_id="u", tenant_id="t-x",
            email="a@b.example", role="admin",
        )
        result = await admin_force_circuit_breaker(
            name="llm:reset-me", action="reset", auth=auth,
        )
        assert result["new_state"] == "CLOSED"
        assert breaker.is_closed

    @pytest.mark.asyncio
    async def test_unknown_name_returns_404(self):
        from fastapi import HTTPException

        from cyrenza.auth.middleware import AuthContext
        from cyrenza.routers.admin.debug import admin_force_circuit_breaker

        auth = AuthContext(
            user_id="u", tenant_id="t-x",
            email="a@b.example", role="admin",
        )
        with pytest.raises(HTTPException) as exc:
            await admin_force_circuit_breaker(
                name="nonexistent", action="open", auth=auth,
            )
        assert exc.value.status_code == 404

    @pytest.mark.asyncio
    async def test_unknown_action_returns_422(self):
        from fastapi import HTTPException

        from cyrenza.auth.middleware import AuthContext
        from cyrenza.observability.circuit_breaker import get_breaker
        from cyrenza.routers.admin.debug import admin_force_circuit_breaker

        get_breaker("llm:bad-action-test")
        auth = AuthContext(
            user_id="u", tenant_id="t-x",
            email="a@b.example", role="admin",
        )
        with pytest.raises(HTTPException) as exc:
            await admin_force_circuit_breaker(
                name="llm:bad-action-test", action="detonate", auth=auth,
            )
        assert exc.value.status_code == 422

    @pytest.mark.asyncio
    async def test_non_admin_forbidden(self):
        from fastapi import HTTPException

        from cyrenza.auth.middleware import AuthContext
        from cyrenza.observability.circuit_breaker import get_breaker
        from cyrenza.routers.admin.debug import (
            admin_force_circuit_breaker,
            admin_list_circuit_breakers,
        )

        get_breaker("llm:auth-check")
        auth = AuthContext(
            user_id="u", tenant_id="t-x",
            email="a@b.example", role="user",
        )
        with pytest.raises(HTTPException) as exc:
            await admin_list_circuit_breakers(auth=auth)
        assert exc.value.status_code == 403

        with pytest.raises(HTTPException) as exc:
            await admin_force_circuit_breaker(
                name="llm:auth-check", action="open", auth=auth,
            )
        assert exc.value.status_code == 403
