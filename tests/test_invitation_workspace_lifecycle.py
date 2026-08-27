"""A firm invitation creates one identity and one private workspace only."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select


@pytest.mark.asyncio
async def test_local_firm_invite_creates_personal_workspace_without_shared_access(
    test_client,
    monkeypatch,
):
    from cyrenza.models import (
        InvitationRow,
        UserRow,
        WorkspaceMemberRow,
        WorkspaceRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        shared = WorkspaceRow(
            id="invitation-shared-workspace",
            tenant_id="test-tenant-456",
            name="Transactions",
            slug="invitation-transactions",
            owner_id="test-user-123",
            is_personal=False,
        )
        invitation = InvitationRow(
            id="member-invitation",
            tenant_id="test-tenant-456",
            email="invited.member@example.com",
            role="member",
            invited_by="test-user-123",
            token="member-invitation-token",
            status="pending",
            expires_at=datetime.now(UTC) + timedelta(days=1),
        )
        session.add_all([shared, invitation])
        await session.commit()

    redis = AsyncMock()
    redis.setex.return_value = True
    monkeypatch.setattr("cyrenza.routers.auth.get_redis", lambda: redis)

    response = await test_client.post(
        "/v1/auth/accept-invite",
        json={
            "token": "member-invitation-token",
            "password": "A-strong-password-123",
            "first_name": "Invited",
            "last_name": "Member",
        },
    )
    assert response.status_code == 201, response.text

    async with factory() as session:
        user = await session.scalar(select(UserRow).where(
            UserRow.email == "invited.member@example.com",
        ))
        assert user is not None
        assert user.role == "user"
        personal = await session.scalar(select(WorkspaceRow).where(
            WorkspaceRow.owner_id == user.id,
            WorkspaceRow.is_personal.is_(True),
        ))
        assert personal is not None
        assert personal.is_active is True
        shared_membership = await session.scalar(select(WorkspaceMemberRow).where(
            WorkspaceMemberRow.workspace_id == "invitation-shared-workspace",
            WorkspaceMemberRow.user_id == user.id,
        ))
        assert shared_membership is None

        accepted = await session.get(InvitationRow, "member-invitation")
        assert accepted is not None
        assert accepted.status == "accepted"


@pytest.mark.asyncio
async def test_local_firm_invite_applies_only_explicit_shared_workspace_access(
    test_client,
    monkeypatch,
):
    from cyrenza.models import (
        InvitationRow,
        UserRow,
        WorkspaceMemberRow,
        WorkspaceRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        session.add_all([
            WorkspaceRow(
                id="assigned-shared-workspace",
                tenant_id="test-tenant-456",
                name="Acquisitions",
                slug="assigned-acquisitions",
                owner_id="test-user-123",
                is_personal=False,
            ),
            WorkspaceRow(
                id="unassigned-shared-workspace",
                tenant_id="test-tenant-456",
                name="Asset Management",
                slug="unassigned-asset-management",
                owner_id="test-user-123",
                is_personal=False,
            ),
            InvitationRow(
                id="assigned-member-invitation",
                tenant_id="test-tenant-456",
                email="assigned.member@example.com",
                role="member",
                invited_by="test-user-123",
                token="assigned-member-invitation-token",
                status="pending",
                workspace_assignments=[{
                    "workspace_id": "assigned-shared-workspace",
                    "role": "editor",
                }],
                expires_at=datetime.now(UTC) + timedelta(days=1),
            ),
        ])
        await session.commit()

    redis = AsyncMock()
    redis.setex.return_value = True
    monkeypatch.setattr("cyrenza.routers.auth.get_redis", lambda: redis)
    response = await test_client.post(
        "/v1/auth/accept-invite",
        json={
            "token": "assigned-member-invitation-token",
            "password": "A-strong-password-123",
            "first_name": "Assigned",
            "last_name": "Member",
        },
    )
    assert response.status_code == 201, response.text

    async with factory() as session:
        user = await session.scalar(select(UserRow).where(
            UserRow.email == "assigned.member@example.com",
        ))
        assert user is not None
        personal = await session.scalar(select(WorkspaceRow).where(
            WorkspaceRow.owner_id == user.id,
            WorkspaceRow.is_personal.is_(True),
        ))
        assert personal is not None
        assigned = await session.scalar(select(WorkspaceMemberRow).where(
            WorkspaceMemberRow.workspace_id == "assigned-shared-workspace",
            WorkspaceMemberRow.user_id == user.id,
        ))
        assert assigned is not None
        assert assigned.role == "editor"
        unassigned = await session.scalar(select(WorkspaceMemberRow).where(
            WorkspaceMemberRow.workspace_id == "unassigned-shared-workspace",
            WorkspaceMemberRow.user_id == user.id,
        ))
        assert unassigned is None
