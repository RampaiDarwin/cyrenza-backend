"""Integration gate: every artifact-id endpoint enforces workspace membership.

These endpoints all call ``require_workspace_member`` — which shipped UNIMPORTED
(``NameError`` on every request) until 2026-06-04. The artifact HTTP surface had
no integration test, so it went unnoticed in production. This hits each endpoint
as a same-tenant NON-member and asserts **403, not 500**: a 403 proves the
handler reached ``require_workspace_member`` and enforced it; the import bug
would surface as a 500 and fail this test. A happy-path owner check confirms the
non-storage endpoints still return 200.
"""

from __future__ import annotations

import uuid

import bcrypt
import pytest

from tests.conftest import auth_headers

_TENANT = "test-tenant-456"
_OWNER = "test-user-123"  # the admin user the test_client fixture seeds


async def _session_factory(test_client):
    app = test_client._transport.app
    for dep, override in app.dependency_overrides.items():
        if dep.__name__ == "get_session":
            return override
    raise AssertionError("test_client did not wire a get_session override")


async def _seed_artifact(test_client) -> str:
    """Seed a shared workspace + conversation + artifact owned by _OWNER.
    Returns the artifact id."""
    from cyrenza.models import ArtifactRow, ConversationRow, WorkspaceRow

    suffix = uuid.uuid4().hex[:8]
    ws_id, conv_id, art_id = f"ws-{suffix}", f"conv-{suffix}", f"art-{suffix}"
    factory = await _session_factory(test_client)
    async for session in factory():
        session.add(WorkspaceRow(
            id=ws_id, tenant_id=_TENANT, name=ws_id, slug=ws_id,
            owner_id=_OWNER, is_personal=False,
        ))
        session.add(ConversationRow(
            id=conv_id, tenant_id=_TENANT, workspace_id=ws_id,
            user_id=_OWNER, title="Test conversation",
        ))
        session.add(ArtifactRow(
            id=art_id, tenant_id=_TENANT, conversation_id=conv_id,
            title="Test artifact", format="docx",
            storage_path=f"artifacts/{art_id}.docx",
            download_url=f"/v1/artifacts/{art_id}/download",
            metadata_={"material_state": "conversation_working_material"},
            size_bytes=1024, version=1, is_latest=True,
        ))
        await session.commit()
        break
    return art_id


async def _make_outsider(test_client) -> str:
    """A same-tenant user who is NOT a member of the workspace and NOT admin."""
    from cyrenza.models import UserRow

    uid = f"outsider-{uuid.uuid4().hex[:8]}"
    factory = await _session_factory(test_client)
    async for session in factory():
        pw = bcrypt.hashpw(b"OutsiderPass!23", bcrypt.gensalt()).decode()
        session.add(UserRow(
            id=uid, tenant_id=_TENANT, email=f"{uid}@example.com",
            username=uid, password_hash=pw, role="user",
            status="active", email_verified=True,
        ))
        await session.commit()
        break
    return uid


# Every artifact-id endpoint that derives its workspace from the artifact's
# conversation and must enforce membership. (method, url-template)
_MEMBER_ENDPOINTS = [
    ("get", "/v1/artifacts/{aid}"),
    ("get", "/v1/artifacts/{aid}/download"),
    ("get", "/v1/artifacts/{aid}/view"),
    ("get", "/v1/artifacts/{aid}/preview"),
    ("get", "/v1/artifacts/{aid}/versions"),
    ("get", "/v1/artifacts/{aid}/revisions-diff"),
    ("get", "/v1/artifacts/{aid}/provenance"),
    ("delete", "/v1/artifacts/{aid}"),
]

_MEMBER_MUTATION_ENDPOINTS = [
    ("/v1/artifacts/{aid}/save-to-vault", {}),
    (
        "/v1/artifacts/{aid}/continue-as-professional-work",
        {"deal_id": "not-visible", "instruction": "Continue this work."},
    ),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("method,template", _MEMBER_ENDPOINTS)
async def test_artifact_endpoint_enforces_membership(test_client, method, template):
    """Same-tenant non-member must get 403 — proves the handler reached
    require_workspace_member (a NameError would be a 500 here)."""
    art_id = await _seed_artifact(test_client)
    outsider = await _make_outsider(test_client)
    url = template.format(aid=art_id)
    call = getattr(test_client, method)
    resp = await call(
        url,
        headers=auth_headers(user_id=outsider, tenant_id=_TENANT, role="user"),
    )
    assert resp.status_code == 403, (
        f"{method.upper()} {template}: expected 403 for a non-member, got "
        f"{resp.status_code} — {resp.text[:200]}"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("template,payload", _MEMBER_MUTATION_ENDPOINTS)
async def test_artifact_mutation_enforces_editor_membership(
    test_client, template, payload,
):
    art_id = await _seed_artifact(test_client)
    outsider = await _make_outsider(test_client)
    response = await test_client.post(
        template.format(aid=art_id),
        json=payload,
        headers=auth_headers(user_id=outsider, tenant_id=_TENANT, role="user"),
    )
    assert response.status_code == 403, response.text


# Non-storage endpoints that should return 200 for the owner (download/view
# read bytes from storage and are exercised elsewhere).
_OWNER_OK_ENDPOINTS = [
    "/v1/artifacts/{aid}",
    "/v1/artifacts/{aid}/preview",
    "/v1/artifacts/{aid}/versions",
    "/v1/artifacts/{aid}/revisions-diff",
    "/v1/artifacts/{aid}/provenance",
]


@pytest.mark.asyncio
@pytest.mark.parametrize("template", _OWNER_OK_ENDPOINTS)
async def test_artifact_endpoint_owner_gets_200(test_client, template):
    """The workspace owner (also tenant admin) gets 200 — happy path, and a
    second proof the endpoint executes end-to-end without a NameError."""
    art_id = await _seed_artifact(test_client)
    resp = await test_client.get(template.format(aid=art_id), headers=auth_headers())
    assert resp.status_code == 200, (
        f"GET {template}: expected 200 for owner, got "
        f"{resp.status_code} — {resp.text[:200]}"
    )
