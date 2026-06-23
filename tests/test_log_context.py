"""Tenant log context propagation.

``cyrenza.observability.log_context.bind_tenant_context`` puts
``tenant_id`` and ``user_id`` on every subsequent structlog emission in
the current task scope. The auth middleware calls it as soon as auth
resolves so every downstream log line is automatically tagged.

These tests confirm the binding is visible in captured logs and clears
correctly between tasks.
"""

from __future__ import annotations

import asyncio

import pytest
import structlog

from cyrenza.observability.log_context import (
    bind_tenant_context,
    clear_tenant_context,
)


def _ctx() -> dict:
    return dict(structlog.contextvars.get_contextvars())


@pytest.fixture(autouse=True)
def _clear_between_tests():
    clear_tenant_context()
    yield
    clear_tenant_context()


class TestBindingVisibleInContextvars:
    def test_tenant_and_user_are_bound(self):
        bind_tenant_context("tenant-42", "user-99")
        ctx = _ctx()
        assert ctx["tenant_id"] == "tenant-42"
        assert ctx["user_id"] == "user-99"

    def test_rebind_replaces_previous_values(self):
        bind_tenant_context("tenant-a", "user-a")
        bind_tenant_context("tenant-b", "user-b")
        ctx = _ctx()
        assert ctx["tenant_id"] == "tenant-b"
        assert ctx["user_id"] == "user-b"

    def test_clear_removes_bindings(self):
        bind_tenant_context("tenant-x", "user-x")
        clear_tenant_context()
        ctx = _ctx()
        assert "tenant_id" not in ctx
        assert "user_id" not in ctx


class TestContextIsolation:
    @pytest.mark.asyncio
    async def test_binding_in_one_task_does_not_leak_to_another(self):
        """structlog.contextvars uses contextvars so sibling tasks see
        independent binding state — proves no cross-request leak."""
        results: dict[str, str | None] = {}

        async def task_a():
            bind_tenant_context("tenant-A", "user-A")
            await asyncio.sleep(0)
            results["a"] = structlog.contextvars.get_contextvars().get("tenant_id")

        async def task_b():
            # No bind here. If the binding leaked, we'd see tenant-A.
            await asyncio.sleep(0)
            results["b"] = structlog.contextvars.get_contextvars().get("tenant_id")

        await asyncio.gather(task_a(), task_b())

        assert results["a"] == "tenant-A"
        assert results["b"] is None


class TestMiddlewareWiring:
    """Spot-check that the auth middleware actually calls
    bind_tenant_context after resolving identity."""

    def test_dev_user_path_binds_context(self):
        from unittest.mock import MagicMock

        from cyrenza.auth.middleware import _dev_user

        # Fresh context for the test
        clear_tenant_context()

        request = MagicMock()
        request.headers = {"X-Tenant-ID": "dev-tenant", "X-User-ID": "dev-user"}

        auth = _dev_user(request)
        ctx = structlog.contextvars.get_contextvars()
        assert ctx.get("tenant_id") == "dev-tenant"
        assert ctx.get("user_id") == "dev-user"
        assert auth.tenant_id == "dev-tenant"
