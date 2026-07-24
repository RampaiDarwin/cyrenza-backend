"""Per-workspace agent allowlist tests.

The agent listing + chat completions endpoints honour two tiers of
agent disabling:

  * Tenant tier — ``tenant.settings.disabled_agents`` (existing).
  * Workspace tier — ``workspace.settings.disabled_agents`` (new).

A workspace admin can disable agents within their workspace beyond the
tenant-level rules. The union of both lists is what the agent registry
filters against.
"""

from __future__ import annotations

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.auth.middleware import AuthContext
from cyrenza.db import Base
from cyrenza.models import (
    TenantRow,
    WorkspaceRow,
)
from cyrenza.routers.agents import _resolve_agent_allowlist


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        # Seed a tenant with one disabled agent at tenant tier.
        s.add(
            TenantRow(
                id="tenant-1",
                name="Test tenant",
                slug="test-tenant",
                settings={"disabled_agents": ["cre-valuation"]},
            )
        )
        await s.commit()
        yield s
    await engine.dispose()


def _auth(user_id: str = "u1") -> AuthContext:
    return AuthContext(user_id=user_id, tenant_id="tenant-1", email="u@x.com", role="user")


async def _make_workspace(
    session,
    workspace_id: str,
    disabled_agents: list[str] | None = None,
    owner_id: str = "u1",
) -> WorkspaceRow:
    settings = {}
    if disabled_agents:
        settings["disabled_agents"] = disabled_agents
    ws = WorkspaceRow(
        id=workspace_id,
        tenant_id="tenant-1",
        name="Test ws",
        slug=workspace_id,
        owner_id=owner_id,
        settings=settings,
    )
    session.add(ws)
    await session.commit()
    return ws


@pytest.mark.asyncio
async def test_no_workspace_uses_tenant_disabled_only(session):
    """workspace_id=None → only tenant-tier disabled list applies."""
    disabled = await _resolve_agent_allowlist(_auth(), session, None)
    assert disabled == ["cre-valuation"]


@pytest.mark.asyncio
async def test_workspace_with_no_extra_disables(session):
    """Workspace with no settings.disabled_agents → tenant list only."""
    await _make_workspace(session, "ws-no-extra")
    disabled = await _resolve_agent_allowlist(
        _auth(), session, "ws-no-extra",
    )
    assert disabled == ["cre-valuation"]


@pytest.mark.asyncio
async def test_workspace_unions_extra_disables(session):
    """Workspace's disabled_agents is unioned with tenant's."""
    await _make_workspace(
        session,
        "ws-strict",
        disabled_agents=["cre-underwriting", "cre-rent-roll"],
    )
    disabled = await _resolve_agent_allowlist(
        _auth(), session, "ws-strict",
    )
    # Sorted union of tenant + workspace lists.
    assert disabled == [
        "cre-rent-roll",
        "cre-underwriting",
        "cre-valuation",
    ]


@pytest.mark.asyncio
async def test_workspace_overlapping_disable_dedups(session):
    """Same agent disabled at both tiers → appears once in the union."""
    await _make_workspace(
        session,
        "ws-overlap",
        disabled_agents=["cre-valuation", "cre-underwriting"],
    )
    disabled = await _resolve_agent_allowlist(
        _auth(), session, "ws-overlap",
    )
    assert disabled == ["cre-underwriting", "cre-valuation"]


@pytest.mark.asyncio
async def test_cross_tenant_workspace_id_ignored(session):
    """If the workspace belongs to another tenant, the workspace tier
    is silently dropped — only the tenant-tier disable list applies.
    (The per-route membership check rejects with 404 separately.)"""
    other_ws = WorkspaceRow(
        id="ws-other-tenant",
        tenant_id="tenant-OTHER",
        name="Other tenant ws",
        slug="ws-other-tenant",
        owner_id="someone-else",
        settings={"disabled_agents": ["cre-underwriting"]},
    )
    session.add(other_ws)
    await session.commit()

    disabled = await _resolve_agent_allowlist(
        _auth(), session, "ws-other-tenant",
    )
    assert disabled == ["cre-valuation"]
