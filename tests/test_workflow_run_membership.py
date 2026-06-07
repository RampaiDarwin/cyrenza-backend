"""Runtime gate: the workflow-run endpoints enforce workspace membership.

``get_workflow_run_status`` (GET /v1/workflows/runs/{run_id}) and
``cancel_workflow_run`` (POST .../cancel) load by run_id with only a tenant
check. Without membership enforcement a same-tenant non-member could read any
run's metadata and CANCEL any run cross-workspace (a mutation). These tests seed
a non-catalog workflow + run in a shared workspace and assert a same-tenant
non-member gets 403 (not 200/500) — the runtime proof that
require_workspace_member is wired into both handlers. (Cancel's 403 fires before
the Redis logic, so no Redis is needed.)
"""

from __future__ import annotations

import uuid

import bcrypt
import pytest

from tests.conftest import auth_headers

_TENANT = "test-tenant-456"
_OWNER = "test-user-123"  # workspace owner + tenant admin the fixture seeds


async def _session_factory(test_client):
    app = test_client._transport.app
    for dep, override in app.dependency_overrides.items():
        if dep.__name__ == "get_session":
            return override
    raise AssertionError("test_client did not wire a get_session override")


async def _seed_run(test_client) -> str:
    """Seed a shared workspace + non-catalog workflow + run owned by _OWNER."""
    from cyrenza.models import WorkflowRow, WorkflowRunRow, WorkspaceRow

    suffix = uuid.uuid4().hex[:8]
    ws_id, wf_id = f"ws-{suffix}", f"wf-{suffix}"
    factory = await _session_factory(test_client)
    async for session in factory():
        session.add(WorkspaceRow(
            id=ws_id, tenant_id=_TENANT, name=ws_id, slug=ws_id,
            owner_id=_OWNER, is_personal=False,
        ))
        session.add(WorkflowRow(
            id=wf_id, tenant_id=_TENANT, workspace_id=ws_id, created_by=_OWNER,
            name="Run membership WF", status="active", is_catalog_entry=False,
        ))
        run = WorkflowRunRow(
            tenant_id=_TENANT, workflow_id=wf_id, revision_id="rev-test",
            triggered_by=_OWNER, trigger_type="manual", status="running",
            conversation_id=f"conv-{suffix}",
        )
        session.add(run)
        await session.commit()
        run_id = run.id
        break
    return run_id


async def _make_outsider(test_client) -> str:
    """Same-tenant user who is NOT a member of the workspace and NOT admin."""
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


@pytest.mark.asyncio
async def test_run_status_enforces_membership(test_client):
    run_id = await _seed_run(test_client)
    outsider = await _make_outsider(test_client)
    resp = await test_client.get(
        f"/v1/workflows/runs/{run_id}",
        headers=auth_headers(user_id=outsider, tenant_id=_TENANT, role="user"),
    )
    assert resp.status_code == 403, (
        f"GET run status: expected 403 for non-member, got "
        f"{resp.status_code} — {resp.text[:200]}"
    )


@pytest.mark.asyncio
async def test_run_cancel_enforces_membership(test_client):
    run_id = await _seed_run(test_client)
    outsider = await _make_outsider(test_client)
    resp = await test_client.post(
        f"/v1/workflows/runs/{run_id}/cancel",
        headers=auth_headers(user_id=outsider, tenant_id=_TENANT, role="user"),
    )
    assert resp.status_code == 403, (
        f"POST run cancel: expected 403 for non-member, got "
        f"{resp.status_code} — {resp.text[:200]}"
    )


@pytest.mark.asyncio
async def test_run_status_owner_gets_200(test_client):
    run_id = await _seed_run(test_client)
    resp = await test_client.get(
        f"/v1/workflows/runs/{run_id}", headers=auth_headers(),
    )
    assert resp.status_code == 200, (
        f"GET run status: expected 200 for owner, got "
        f"{resp.status_code} — {resp.text[:200]}"
    )
