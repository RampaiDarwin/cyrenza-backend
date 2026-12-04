"""Negative authorization tests for the canonical Deal wall boundary."""

from __future__ import annotations

import io
from unittest.mock import AsyncMock

import pytest

from cyrenza.models import (
    ConversationRow,
    DealRow,
    UserRow,
    WallRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)
from cyrenza.tools.base import ErrorCode, ToolContext
from cyrenza.tools.deal_workspace import DealStateTool
from tests.conftest import auth_headers

TENANT_ID = "test-tenant-456"
OWNER_ID = "test-user-123"
WALLED_USER_ID = "deal-wall-user"
WORKSPACE_ID = "deal-wall-workspace"
VISIBLE_DEAL_ID = "deal-wall-visible"
RESTRICTED_DEAL_ID = "deal-wall-restricted"
RESTRICTED_CONVERSATION_ID = "deal-wall-restricted-conversation"


async def _seed_walled_deals(test_client) -> None:
    session_factory = test_client._transport.app.state.session_factory_test
    async with session_factory() as session:
        session.add_all([
            UserRow(
                id=WALLED_USER_ID,
                tenant_id=TENANT_ID,
                email="deal-wall-user@example.test",
                username=WALLED_USER_ID,
                role="user",
                status="active",
                email_verified=True,
            ),
            WorkspaceRow(
                id=WORKSPACE_ID,
                tenant_id=TENANT_ID,
                name="Deal wall workspace",
                slug=WORKSPACE_ID,
                owner_id=OWNER_ID,
                is_personal=False,
            ),
        ])
        await session.flush()
        session.add_all([
            WorkspaceMemberRow(
                tenant_id=TENANT_ID,
                workspace_id=WORKSPACE_ID,
                user_id=OWNER_ID,
                role="owner",
            ),
            WorkspaceMemberRow(
                tenant_id=TENANT_ID,
                workspace_id=WORKSPACE_ID,
                user_id=WALLED_USER_ID,
                role="editor",
            ),
            DealRow(
                id=VISIBLE_DEAL_ID,
                tenant_id=TENANT_ID,
                workspace_id=WORKSPACE_ID,
                name="Visible acquisition",
                deal_type="acquisition",
                stage="screening",
                status="active",
                currency="USD",
                created_by_user_id=OWNER_ID,
            ),
            DealRow(
                id=RESTRICTED_DEAL_ID,
                tenant_id=TENANT_ID,
                workspace_id=WORKSPACE_ID,
                name="Restricted acquisition",
                deal_type="acquisition",
                stage="screening",
                status="active",
                currency="USD",
                created_by_user_id=OWNER_ID,
            ),
            WallRow(
                tenant_id=TENANT_ID,
                name="Acquisition conflict wall",
                entity_type="deal",
                side_a_user_ids=[WALLED_USER_ID],
                side_a_entity_ids=[VISIBLE_DEAL_ID],
                side_b_user_ids=["restricted-deal-team"],
                side_b_entity_ids=[RESTRICTED_DEAL_ID],
                active=True,
                created_by=OWNER_ID,
            ),
            ConversationRow(
                id=RESTRICTED_CONVERSATION_ID,
                tenant_id=TENANT_ID,
                workspace_id=WORKSPACE_ID,
                user_id=WALLED_USER_ID,
                deal_id=RESTRICTED_DEAL_ID,
                title="Previously accessible Deal",
                status="active",
            ),
        ])
        await session.commit()


@pytest.mark.asyncio
async def test_walled_member_cannot_list_or_read_restricted_deal(test_client) -> None:
    await _seed_walled_deals(test_client)
    headers = auth_headers(user_id=WALLED_USER_ID)

    listed = await test_client.get(
        "/v1/deals",
        params={"workspace_id": WORKSPACE_ID},
        headers=headers,
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 1
    assert [row["deal_id"] for row in listed.json()["deals"]] == [VISIBLE_DEAL_ID]

    visible = await test_client.get(
        f"/v1/deals/{VISIBLE_DEAL_ID}",
        headers=headers,
    )
    assert visible.status_code == 200, visible.text

    restricted = await test_client.get(
        f"/v1/deals/{RESTRICTED_DEAL_ID}",
        headers=headers,
    )
    assert restricted.status_code == 404


@pytest.mark.asyncio
async def test_walled_member_cannot_read_deal_derived_compatibility_path(test_client) -> None:
    await _seed_walled_deals(test_client)
    response = await test_client.get(
        f"/v1/deals/{RESTRICTED_DEAL_ID}/review-schema",
        headers=auth_headers(user_id=WALLED_USER_ID),
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_every_deal_production_family_uses_the_wall_boundary(test_client) -> None:
    await _seed_walled_deals(test_client)
    headers = auth_headers(user_id=WALLED_USER_ID)
    paths = [
        f"/v1/deals/{RESTRICTED_DEAL_ID}/documents",
        f"/v1/deals/{RESTRICTED_DEAL_ID}/deal-room",
        f"/v1/deals/{RESTRICTED_DEAL_ID}/tabular-reviews",
        f"/v1/deals/{RESTRICTED_DEAL_ID}/production-deliverables",
        f"/v1/deals/{RESTRICTED_DEAL_ID}/decision-packages",
        f"/v1/deals/{RESTRICTED_DEAL_ID}/activity",
        f"/v1/deals/{RESTRICTED_DEAL_ID}/brief",
    ]
    for path in paths:
        response = await test_client.get(path, headers=headers)
        assert response.status_code == 404, (path, response.text)


@pytest.mark.asyncio
async def test_resuming_conversation_rechecks_current_deal_wall(test_client) -> None:
    await _seed_walled_deals(test_client)
    response = await test_client.post(
        "/v1/chat/completions",
        headers=auth_headers(user_id=WALLED_USER_ID),
        json={
            "message": "Continue this Deal.",
            "stream": False,
            "workspace_id": WORKSPACE_ID,
            "conversation_id": RESTRICTED_CONVERSATION_ID,
        },
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_assistant_deal_tools_filter_and_recheck_walls(test_client) -> None:
    await _seed_walled_deals(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        tool = DealStateTool()
        base = dict(
            tenant_id=TENANT_ID,
            user_id=WALLED_USER_ID,
            workspace_id=WORKSPACE_ID,
            db=session,
            redis=AsyncMock(),
            workspace_role="editor",
            enforce_authorization=True,
        )
        active_result = await tool.safe_execute(
            {"action": "status"},
            ToolContext(**base, deal_id=RESTRICTED_DEAL_ID),
        )
        assert active_result.is_error
        assert active_result.error_code == ErrorCode.PERMISSION

        list_result = await tool.safe_execute(
            {"action": "list"},
            ToolContext(**base),
        )
        assert not list_result.is_error
        assert [row["deal_id"] for row in list_result.data["deals"]] == [
            VISIBLE_DEAL_ID,
        ]


@pytest.mark.asyncio
async def test_walled_deal_cannot_be_targeted_during_vault_upload(test_client) -> None:
    await _seed_walled_deals(test_client)
    response = await test_client.post(
        "/v1/vault/upload",
        params={
            "workspace_id": WORKSPACE_ID,
            "deal_id": RESTRICTED_DEAL_ID,
            "document_kind": "other",
        },
        headers=auth_headers(user_id=WALLED_USER_ID),
        files={
            "file": (
                "restricted-target.pdf",
                io.BytesIO(b"%PDF-1.4\nrestricted"),
                "application/pdf",
            ),
        },
    )
    assert response.status_code == 404
