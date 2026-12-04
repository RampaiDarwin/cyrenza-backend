"""Tests for ``GET /v1/workspaces/{workspace_id}/artifacts``.

Phase 12 anchor-customer demo prep — the workspace-level artifact
list endpoint. Anchor customers think in workspace terms ("show me
all valuations we did this quarter"), so this surfaces every artifact
across every conversation in a workspace, with optional filters.

The existing ``test_client`` fixture seeds:

* tenant ``test-tenant-456``
* user ``test-user-123`` (admin role)
* workspace ``test-ws-001`` (personal, owner=test-user-123)

Each test seeds the artifacts (and supporting conversations /
workspaces) it needs into the same in-memory DB by reusing the
``get_session`` dependency override that ``test_client`` installs.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from tests.conftest import auth_headers


async def _session_from(test_client):
    """Yield an ``AsyncSession`` bound to the same in-memory DB the
    ``test_client`` fixture wired into the app's dependency overrides.

    Returns a tuple of (session, ``cleanup_coro``). Caller is expected
    to ``await session.commit()`` and ``break`` out of the loop.
    """
    app = test_client._transport.app
    get_session_override = None
    for dep, override in app.dependency_overrides.items():
        if dep.__name__ == "get_session":
            get_session_override = override
            break
    assert get_session_override is not None, "test_client did not wire get_session override"
    return get_session_override


async def _seed_workspace(
    test_client,
    *,
    workspace_id: str,
    tenant_id: str = "test-tenant-456",
    owner_id: str = "test-user-123",
    is_personal: bool = False,
    add_member_user_id: str | None = None,
) -> None:
    """Create a WorkspaceRow + optional WorkspaceMemberRow."""
    from cyrenza.models import WorkspaceMemberRow, WorkspaceRow

    factory = await _session_from(test_client)
    async for session in factory():
        ws = WorkspaceRow(
            id=workspace_id,
            tenant_id=tenant_id,
            name=f"Workspace {workspace_id}",
            slug=workspace_id,
            owner_id=owner_id,
            is_personal=is_personal,
        )
        session.add(ws)
        if add_member_user_id is not None:
            session.add(
                WorkspaceMemberRow(
                    tenant_id=tenant_id,
                    workspace_id=workspace_id,
                    user_id=add_member_user_id,
                    role="member",
                )
            )
        await session.commit()
        break


async def _seed_conversation(
    test_client,
    *,
    conversation_id: str,
    workspace_id: str,
    tenant_id: str = "test-tenant-456",
    user_id: str = "test-user-123",
) -> None:
    from cyrenza.models import ConversationRow

    factory = await _session_from(test_client)
    async for session in factory():
        session.add(
            ConversationRow(
                id=conversation_id,
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                user_id=user_id,
                title="Test conversation",
            )
        )
        await session.commit()
        break


async def _seed_artifact(
    test_client,
    *,
    artifact_id: str,
    conversation_id: str,
    tenant_id: str = "test-tenant-456",
    title: str = "Test artifact",
    format: str = "docx",
    artifact_type: str | None = None,
    audience: str | None = None,
    deleted_at: datetime | None = None,
    is_latest: bool = True,
    version: int = 1,
    parent_artifact_id: str | None = None,
    created_at: datetime | None = None,
) -> None:
    from cyrenza.models import ArtifactRow

    factory = await _session_from(test_client)
    async for session in factory():
        row = ArtifactRow(
            id=artifact_id,
            tenant_id=tenant_id,
            conversation_id=conversation_id,
            title=title,
            format=format,
            storage_path=f"artifacts/{artifact_id}.{format}",
            download_url=f"/v1/artifacts/{artifact_id}/download",
            size_bytes=1024,
            artifact_type=artifact_type,
            audience=audience,
            deleted_at=deleted_at,
            is_latest=is_latest,
            version=version,
            parent_artifact_id=parent_artifact_id,
        )
        if created_at is not None:
            row.created_at = created_at
        session.add(row)
        await session.commit()
        break


# ---------------------------------------------------------------------------
# 1. Scope — only the requested workspace's artifacts come back
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_list_workspace_artifacts_returns_only_workspace_scope(test_client):
    ws_a = "ws-scope-a"
    ws_b = "ws-scope-b"
    await _seed_workspace(test_client, workspace_id=ws_a)
    await _seed_workspace(test_client, workspace_id=ws_b)

    await _seed_conversation(test_client, conversation_id="conv-a-1", workspace_id=ws_a)
    await _seed_conversation(test_client, conversation_id="conv-b-1", workspace_id=ws_b)

    await _seed_artifact(test_client, artifact_id="art-a-1", conversation_id="conv-a-1", title="In A")
    await _seed_artifact(test_client, artifact_id="art-b-1", conversation_id="conv-b-1", title="In B")
    await _seed_artifact(test_client, artifact_id="art-b-2", conversation_id="conv-b-1", title="Also in B")

    resp = await test_client.get(
        f"/v1/workspaces/{ws_a}/artifacts",
        headers=auth_headers(),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total"] == 1
    ids = {row["artifact_id"] for row in body["items"]}
    assert ids == {"art-a-1"}


# ---------------------------------------------------------------------------
# 2. Tenant isolation — another tenant's call returns 404
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_list_workspace_artifacts_tenant_isolation(test_client):
    """A workspace owned by tenant A is not visible to tenant B —
    404 (Workspace not found) hides cross-tenant existence."""
    import bcrypt

    from cyrenza.models import TenantRow, UserRow

    other_tenant = f"other-tenant-{uuid.uuid4().hex[:8]}"
    other_user = f"other-user-{uuid.uuid4().hex[:8]}"
    factory = await _session_from(test_client)
    async for session in factory():
        session.add(
            TenantRow(
                id=other_tenant,
                name="Other Tenant",
                slug=other_tenant,
                plan="enterprise",
            )
        )
        pw = bcrypt.hashpw(b"OtherPass123!", bcrypt.gensalt()).decode()
        session.add(
            UserRow(
                id=other_user,
                tenant_id=other_tenant,
                email="other@example.com",
                username="otheruser",
                password_hash=pw,
                role="admin",
                status="active",
                email_verified=True,
            )
        )
        await session.commit()
        break

    ws_id = "ws-tenant-iso"
    await _seed_workspace(test_client, workspace_id=ws_id)
    await _seed_conversation(test_client, conversation_id="conv-iso-1", workspace_id=ws_id)
    await _seed_artifact(test_client, artifact_id="art-iso-1", conversation_id="conv-iso-1")

    resp = await test_client.get(
        f"/v1/workspaces/{ws_id}/artifacts",
        headers=auth_headers(user_id=other_user, tenant_id=other_tenant),
    )
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# 3. Membership required — non-member of a shared workspace gets 403
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_list_workspace_artifacts_membership_required(test_client):
    """Same tenant, but the caller is not a member of the workspace
    and is not the owner — must be rejected with 403."""
    import bcrypt

    from cyrenza.models import UserRow

    # New user inside the same tenant, with no workspace membership.
    outsider_id = f"outsider-{uuid.uuid4().hex[:8]}"
    factory = await _session_from(test_client)
    async for session in factory():
        pw = bcrypt.hashpw(b"OutsiderPass!23", bcrypt.gensalt()).decode()
        session.add(
            UserRow(
                id=outsider_id,
                tenant_id="test-tenant-456",
                email=f"{outsider_id}@example.com",
                username=outsider_id,
                password_hash=pw,
                role="user",
                status="active",
                email_verified=True,
            )
        )
        await session.commit()
        break

    ws_id = "ws-membership-required"
    # Shared workspace owned by the seeded test user — outsider is NOT a member.
    await _seed_workspace(
        test_client,
        workspace_id=ws_id,
        owner_id="test-user-123",
        is_personal=False,
    )

    resp = await test_client.get(
        f"/v1/workspaces/{ws_id}/artifacts",
        # role="user" so the tenant-admin bypass on require_workspace_member
        # does not fire — this test specifically checks the membership gate
        # for non-admin users in the same tenant.
        headers=auth_headers(
            user_id=outsider_id, tenant_id="test-tenant-456", role="user",
        ),
    )
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# 4. Filter by artifact_type
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_list_workspace_artifacts_filters_by_artifact_type(test_client):
    ws_id = "ws-filter-type"
    await _seed_workspace(test_client, workspace_id=ws_id)
    await _seed_conversation(test_client, conversation_id="conv-filter", workspace_id=ws_id)

    await _seed_artifact(
        test_client, artifact_id="art-val-1", conversation_id="conv-filter",
        artifact_type="cre_valuation", title="Valuation #1",
    )
    await _seed_artifact(
        test_client, artifact_id="art-val-2", conversation_id="conv-filter",
        artifact_type="cre_valuation", title="Valuation #2",
    )
    await _seed_artifact(
        test_client, artifact_id="art-credit-1", conversation_id="conv-filter",
        artifact_type="credit_memo", title="Credit memo",
    )

    resp = await test_client.get(
        f"/v1/workspaces/{ws_id}/artifacts?artifact_type=cre_valuation",
        headers=auth_headers(),
    )
    assert resp.status_code == 200, resp.text
    rows = resp.json()["items"]
    assert {r["artifact_id"] for r in rows} == {"art-val-1", "art-val-2"}
    assert all(r["artifact_type"] == "cre_valuation" for r in rows)


# ---------------------------------------------------------------------------
# 5. Pagination — limit + offset
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_list_workspace_artifacts_pagination(test_client):
    ws_id = "ws-pagination"
    await _seed_workspace(test_client, workspace_id=ws_id)
    await _seed_conversation(test_client, conversation_id="conv-pag", workspace_id=ws_id)

    base = datetime(2026, 1, 1, tzinfo=UTC)
    for i in range(5):
        await _seed_artifact(
            test_client,
            artifact_id=f"art-pag-{i}",
            conversation_id="conv-pag",
            title=f"Artifact #{i}",
            # Order by created_at desc means later i = appears first.
            created_at=base + timedelta(hours=i),
        )

    # Page 1: first 2 (highest created_at first → i=4, i=3).
    resp = await test_client.get(
        f"/v1/workspaces/{ws_id}/artifacts?limit=2&offset=0",
        headers=auth_headers(),
    )
    assert resp.status_code == 200, resp.text
    page1 = resp.json()
    assert page1["total"] == 5
    assert page1["limit"] == 2
    assert page1["offset"] == 0
    assert [r["artifact_id"] for r in page1["items"]] == [
        "art-pag-4", "art-pag-3",
    ]

    # Page 2: next 2 (i=2, i=1).
    resp = await test_client.get(
        f"/v1/workspaces/{ws_id}/artifacts?limit=2&offset=2",
        headers=auth_headers(),
    )
    assert resp.status_code == 200, resp.text
    page2 = resp.json()
    assert page2["total"] == 5
    assert page2["offset"] == 2
    assert [r["artifact_id"] for r in page2["items"]] == [
        "art-pag-2", "art-pag-1",
    ]


# ---------------------------------------------------------------------------
# 6. Soft-deleted artifacts are excluded
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_list_workspace_artifacts_excludes_soft_deleted(test_client):
    ws_id = "ws-soft-delete"
    await _seed_workspace(test_client, workspace_id=ws_id)
    await _seed_conversation(test_client, conversation_id="conv-sd", workspace_id=ws_id)

    await _seed_artifact(test_client, artifact_id="art-live", conversation_id="conv-sd")
    await _seed_artifact(
        test_client,
        artifact_id="art-deleted",
        conversation_id="conv-sd",
        deleted_at=datetime(2026, 4, 1, tzinfo=UTC),
    )

    resp = await test_client.get(
        f"/v1/workspaces/{ws_id}/artifacts",
        headers=auth_headers(),
    )
    assert resp.status_code == 200, resp.text
    ids = {r["artifact_id"] for r in resp.json()["items"]}
    assert ids == {"art-live"}


# ---------------------------------------------------------------------------
# 7. Only the latest version is returned
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_list_workspace_artifacts_returns_only_latest_version(test_client):
    ws_id = "ws-latest-only"
    await _seed_workspace(test_client, workspace_id=ws_id)
    await _seed_conversation(test_client, conversation_id="conv-ver", workspace_id=ws_id)

    # Older version (superseded).
    await _seed_artifact(
        test_client,
        artifact_id="art-v1",
        conversation_id="conv-ver",
        title="My report",
        version=1,
        is_latest=False,
    )
    # Latest version (chained off v1).
    await _seed_artifact(
        test_client,
        artifact_id="art-v2",
        conversation_id="conv-ver",
        title="My report",
        version=2,
        is_latest=True,
        parent_artifact_id="art-v1",
    )

    resp = await test_client.get(
        f"/v1/workspaces/{ws_id}/artifacts",
        headers=auth_headers(),
    )
    assert resp.status_code == 200, resp.text
    rows = resp.json()["items"]
    assert {r["artifact_id"] for r in rows} == {"art-v2"}
    assert rows[0]["version"] == 2
