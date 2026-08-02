"""
Workspace and user management tests.
"""

from __future__ import annotations

import uuid

import pytest
import pytest_asyncio
from sqlalchemy import select

from cyrenza.models import (
    TenantRow,
    UserRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)


@pytest_asyncio.fixture
async def tenant_with_user(db_session):
    """Create a tenant with a user for workspace tests."""
    tenant_id = str(uuid.uuid4())
    user_id = str(uuid.uuid4())

    tenant = TenantRow(id=tenant_id, name="Test Org", slug=f"org-{tenant_id[:8]}")
    db_session.add(tenant)

    user = UserRow(
        id=user_id,
        tenant_id=tenant_id,
        email="workspace-tester@test.com",
        username="tester",
        status="active",
        role="admin",
    )
    db_session.add(user)
    await db_session.commit()

    return tenant_id, user_id


class TestWorkspaceCreation:
    @pytest.mark.asyncio
    async def test_create_workspace(self, db_session, tenant_with_user):
        tenant_id, user_id = tenant_with_user

        workspace_id = str(uuid.uuid4())
        ws = WorkspaceRow(
            id=workspace_id,
            tenant_id=tenant_id,
            name="Acquisitions Team",
            slug="acquisitions-team",
            owner_id=user_id,
        )
        db_session.add(ws)
        await db_session.commit()

        found = await db_session.get(WorkspaceRow, workspace_id)
        assert found is not None
        assert found.name == "Acquisitions Team"
        assert found.owner_id == user_id

    @pytest.mark.asyncio
    async def test_list_workspaces_for_tenant(self, db_session, tenant_with_user):
        tenant_id, user_id = tenant_with_user

        for name in ["WS-A", "WS-B", "WS-C"]:
            db_session.add(WorkspaceRow(
                tenant_id=tenant_id,
                name=name,
                slug=name.lower(),
                owner_id=user_id,
            ))
        await db_session.commit()

        stmt = select(WorkspaceRow).where(WorkspaceRow.tenant_id == tenant_id)
        result = await db_session.execute(stmt)
        workspaces = result.scalars().all()
        assert len(workspaces) == 3

    @pytest.mark.asyncio
    async def test_workspace_isolation_by_tenant(self, db_session, tenant_with_user):
        tenant_id, user_id = tenant_with_user

        db_session.add(WorkspaceRow(
            tenant_id=tenant_id,
            name="My WS",
            slug="my-ws",
            owner_id=user_id,
        ))
        await db_session.commit()

        # Query with different tenant → should find nothing
        stmt = select(WorkspaceRow).where(WorkspaceRow.tenant_id == "other-tenant")
        result = await db_session.execute(stmt)
        assert result.scalars().all() == []


class TestWorkspaceMembers:
    @pytest.mark.asyncio
    async def test_add_member(self, db_session, tenant_with_user):
        tenant_id, user_id = tenant_with_user

        ws_id = str(uuid.uuid4())
        db_session.add(WorkspaceRow(
            id=ws_id, tenant_id=tenant_id, name="Team", slug="team", owner_id=user_id,
        ))

        # Add a second user
        user2_id = str(uuid.uuid4())
        db_session.add(UserRow(
            id=user2_id, tenant_id=tenant_id, email="user2@test.com", status="active",
        ))
        await db_session.commit()

        # Add as member
        member = WorkspaceMemberRow(
            tenant_id=tenant_id,
            workspace_id=ws_id,
            user_id=user2_id,
            role="editor",
        )
        db_session.add(member)
        await db_session.commit()

        stmt = select(WorkspaceMemberRow).where(
            WorkspaceMemberRow.workspace_id == ws_id,
            WorkspaceMemberRow.user_id == user2_id,
        )
        result = await db_session.execute(stmt)
        found = result.scalar_one_or_none()
        assert found is not None
        assert found.role == "editor"

    @pytest.mark.asyncio
    async def test_list_members(self, db_session, tenant_with_user):
        tenant_id, user_id = tenant_with_user

        ws_id = str(uuid.uuid4())
        db_session.add(WorkspaceRow(
            id=ws_id, tenant_id=tenant_id, name="Team", slug="team2", owner_id=user_id,
        ))

        # Owner as member
        db_session.add(WorkspaceMemberRow(
            tenant_id=tenant_id, workspace_id=ws_id, user_id=user_id, role="owner",
        ))

        # Add 2 more members
        for i, role in enumerate(["editor", "viewer"]):
            uid = str(uuid.uuid4())
            db_session.add(UserRow(
                id=uid, tenant_id=tenant_id, email=f"member{i}@test.com", status="active",
            ))
            db_session.add(WorkspaceMemberRow(
                tenant_id=tenant_id, workspace_id=ws_id, user_id=uid, role=role,
            ))

        await db_session.commit()

        stmt = select(WorkspaceMemberRow).where(WorkspaceMemberRow.workspace_id == ws_id)
        result = await db_session.execute(stmt)
        members = result.scalars().all()
        assert len(members) == 3
        roles = {m.role for m in members}
        assert "owner" in roles
        assert "editor" in roles
        assert "viewer" in roles


class TestUserProfile:
    @pytest.mark.asyncio
    async def test_user_profile_fields(self, db_session, tenant_with_user):
        tenant_id, user_id = tenant_with_user

        user = await db_session.get(UserRow, user_id)
        assert user.email == "workspace-tester@test.com"
        assert user.username == "tester"
        assert user.role == "admin"
        assert user.status == "active"

    @pytest.mark.asyncio
    async def test_update_user_preferences(self, db_session, tenant_with_user):
        tenant_id, user_id = tenant_with_user

        user = await db_session.get(UserRow, user_id)
        user.preferences = {"theme": "dark", "default_agent_id": "credit-risk"}
        await db_session.commit()

        refreshed = await db_session.get(UserRow, user_id)
        assert refreshed.preferences["theme"] == "dark"
        assert refreshed.preferences["default_agent_id"] == "credit-risk"
