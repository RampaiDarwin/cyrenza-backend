"""Workspace membership + role enforcement tests.

Verifies that the ``require_workspace_member`` helper (and every router
endpoint that calls it) correctly:

  * Rejects callers who are NOT members of the workspace they reference,
    even when both the caller and the workspace live in the same tenant.
  * Enforces the per-endpoint ``min_role`` — VIEWER read-only callers
    cannot create/edit, EDITOR callers cannot manage members, etc.
  * Bypasses for tenant admins (UserRole.ADMIN / SUPER_ADMIN).
  * Returns 404 (not 403) for cross-tenant workspace_id values so the
    response cannot be used to enumerate workspace ids.
  * Honours the workspace owner_id field (principal owner outranks
    role check).

These are unit tests against the helper directly; integration coverage
of the helper through the router surface lives alongside the existing
``tests/test_api_workspace_artifacts.py`` membership_required test
(now ``role="user"`` so the bypass doesn't fire).
"""

from __future__ import annotations

import uuid

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.app_utils import require_workspace_member
from cyrenza.auth.middleware import AuthContext
from cyrenza.db import Base
from cyrenza.models import (
    TenantRow,
    UserRole,
    UserRow,
    WorkspaceMemberRow,
    WorkspaceRole,
    WorkspaceRow,
)


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as s:
        yield s
    await engine.dispose()


def _auth(user_id: str, tenant_id: str = "tenant-1", role: str = "user") -> AuthContext:
    return AuthContext(user_id=user_id, tenant_id=tenant_id, email=f"{user_id}@x.com", role=role)


async def _make_workspace(
    session,
    workspace_id: str = "ws-1",
    tenant_id: str = "tenant-1",
    owner_id: str = "owner-user",
    is_personal: bool = False,
) -> WorkspaceRow:
    if await session.get(TenantRow, tenant_id) is None:
        session.add(TenantRow(id=tenant_id, name=tenant_id, slug=tenant_id))
        await session.flush()
    for user_id, role in ((owner_id,"user"),("admin-user","admin"),("super","super_admin")):
        if await session.get(UserRow,user_id) is None:
            session.add(UserRow(id=user_id,tenant_id=tenant_id,email=f"{user_id}@example.test",role=role,status="active"))
    await session.flush()
    ws = WorkspaceRow(
        id=workspace_id,
        tenant_id=tenant_id,
        name="Test workspace",
        slug=workspace_id,
        owner_id=owner_id,
        is_personal=is_personal,
    )
    session.add(ws)
    await session.commit()
    return ws


async def _add_member(
    session,
    workspace_id: str,
    user_id: str,
    role: str = WorkspaceRole.VIEWER.value,
    tenant_id: str = "tenant-1",
) -> WorkspaceMemberRow:
    if await session.get(UserRow,user_id) is None:
        session.add(UserRow(id=user_id,tenant_id=tenant_id,email=f"{user_id}@example.test",role="user",status="active"))
        await session.flush()
    member = WorkspaceMemberRow(
        id=str(uuid.uuid4()),
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        user_id=user_id,
        role=role,
    )
    session.add(member)
    await session.commit()
    return member


# --- Falsy + cross-tenant edge cases ---------------------------------


@pytest.mark.asyncio
async def test_falsy_workspace_id_returns_none(session):
    """No workspace_id → no gate to apply, return None."""
    result = await require_workspace_member(
        None, _auth("u1"), session, min_role="viewer",
    )
    assert result is None

    result = await require_workspace_member(
        "", _auth("u1"), session, min_role="viewer",
    )
    assert result is None


@pytest.mark.asyncio
async def test_cross_tenant_workspace_returns_404_not_403(session):
    """Workspace exists in another tenant → 404 (do not leak existence)."""
    await _make_workspace(session, tenant_id="tenant-other")

    with pytest.raises(HTTPException) as exc:
        await require_workspace_member(
            "ws-1", _auth("u1", tenant_id="tenant-1"), session,
        )
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_nonexistent_workspace_returns_404(session):
    with pytest.raises(HTTPException) as exc:
        await require_workspace_member(
            "ws-does-not-exist", _auth("u1"), session,
        )
    assert exc.value.status_code == 404


# --- Tenant-admin bypass --------------------------------------------


@pytest.mark.asyncio
async def test_tenant_admin_bypasses_membership_check(session):
    """Tenant ADMIN doesn't need to be a workspace member."""
    await _make_workspace(session, owner_id="some-other-user")

    # tenant admin — no member row
    result = await require_workspace_member(
        "ws-1",
        _auth("admin-user", role=UserRole.ADMIN.value),
        session,
        min_role="admin",  # even at admin level, bypass applies
    )
    assert result is None  # bypass returns None


@pytest.mark.asyncio
async def test_super_admin_bypasses_membership(session):
    await _make_workspace(session, owner_id="some-other-user")

    result = await require_workspace_member(
        "ws-1",
        _auth("super", role=UserRole.SUPER_ADMIN.value),
        session,
        min_role="owner",
    )
    assert result is None


@pytest.mark.asyncio
async def test_tenant_admin_bypass_disabled_when_flag_off(session):
    """``bypass_tenant_admin=False`` forces explicit membership even for
    tenant admins (used by data-export endpoints)."""
    await _make_workspace(session, owner_id="some-other-user")

    with pytest.raises(HTTPException) as exc:
        await require_workspace_member(
            "ws-1",
            _auth("admin-user", role=UserRole.ADMIN.value),
            session,
            min_role="viewer",
            bypass_tenant_admin=False,
        )
    assert exc.value.status_code == 403


# --- Owner / membership / role hierarchy ----------------------------


@pytest.mark.asyncio
async def test_workspace_owner_passes_with_no_member_row(session):
    """The principal owner_id outranks any member-row role check."""
    await _make_workspace(session, owner_id="owner-user")

    result = await require_workspace_member(
        "ws-1",
        _auth("owner-user"),  # role=user but is the owner
        session,
        min_role="owner",
    )
    assert result is None  # owner bypass returns None


@pytest.mark.asyncio
async def test_personal_workspace_rejects_non_owner(session):
    """Personal workspaces have no member rows; only the owner can access."""
    await _make_workspace(
        session, owner_id="owner-user", is_personal=True,
    )

    with pytest.raises(HTTPException) as exc:
        await require_workspace_member(
            "ws-1", _auth("intruder"), session,
        )
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_member_with_sufficient_role_passes(session):
    await _make_workspace(session, owner_id="owner-user")
    await _add_member(session, "ws-1", "viewer-user", WorkspaceRole.VIEWER.value)

    result = await require_workspace_member(
        "ws-1", _auth("viewer-user"), session, min_role="viewer",
    )
    assert result is not None
    assert result.role == WorkspaceRole.VIEWER.value


@pytest.mark.asyncio
async def test_member_with_insufficient_role_rejected(session):
    """VIEWER tries to perform an EDITOR-level action — 403."""
    await _make_workspace(session, owner_id="owner-user")
    await _add_member(session, "ws-1", "viewer-user", WorkspaceRole.VIEWER.value)

    with pytest.raises(HTTPException) as exc:
        await require_workspace_member(
            "ws-1", _auth("viewer-user"), session, min_role="editor",
        )
    assert exc.value.status_code == 403
    # Error message echoes the role gap so FE can show it.
    assert "viewer" in exc.value.detail.lower()
    assert "editor" in exc.value.detail.lower()


@pytest.mark.asyncio
async def test_non_member_in_same_tenant_rejected(session):
    """Same tenant, but caller has no member row — 403 (not 404)."""
    await _make_workspace(session, owner_id="owner-user")
    # No member row for "intruder"

    with pytest.raises(HTTPException) as exc:
        await require_workspace_member(
            "ws-1", _auth("intruder"), session,
        )
    assert exc.value.status_code == 403
    assert "member" in exc.value.detail.lower()


# --- Role hierarchy ranking ------------------------------------------


@pytest.mark.parametrize(
    "member_role,min_role,should_pass",
    [
        # OWNER outranks everything
        ("owner", "viewer", True),
        ("owner", "editor", True),
        ("owner", "admin", True),
        ("owner", "owner", True),
        # ADMIN outranks viewer + editor
        ("admin", "viewer", True),
        ("admin", "editor", True),
        ("admin", "admin", True),
        ("admin", "owner", False),  # cannot promote past
        # EDITOR
        ("editor", "viewer", True),
        ("editor", "editor", True),
        ("editor", "admin", False),
        ("editor", "owner", False),
        # VIEWER
        ("viewer", "viewer", True),
        ("viewer", "editor", False),
        ("viewer", "admin", False),
        ("viewer", "owner", False),
    ],
)
@pytest.mark.asyncio
async def test_role_hierarchy_matrix(session, member_role, min_role, should_pass):
    await _make_workspace(session, owner_id="owner-user")
    await _add_member(session, "ws-1", "test-user", member_role)

    if should_pass:
        result = await require_workspace_member(
            "ws-1", _auth("test-user"), session, min_role=min_role,
        )
        assert result is not None
    else:
        with pytest.raises(HTTPException) as exc:
            await require_workspace_member(
                "ws-1", _auth("test-user"), session, min_role=min_role,
            )
        assert exc.value.status_code == 403
