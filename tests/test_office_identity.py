"""Office identity binding uses existing Cyrenza auth and controlled Graph I/O.

These tests do not establish Office SSO, native add-in installation or provider
acceptance. No Microsoft access token is accepted as application authentication.
"""
from __future__ import annotations

from dataclasses import replace

import httpx
import pytest
from fastapi import HTTPException

from cyrenza.assistant.office_identity import resolve_office_actor
from cyrenza.models import ConnectorConfigRow, TenantRow, UserRow
from tests.test_email_instructions import install_mail_case
from tests.test_office_native_consent import install_native_consent

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def office_case(test_client, agent_registry, mock_redis, monkeypatch):
    from cyrenza.auth.middleware import AuthContext

    case = await install_mail_case(
        factory=test_client._transport.app.state.session_factory_test,
        actor=AuthContext(user_id="test-user-123", tenant_id="test-tenant-456",
            email="stale@outside.test", role="admin"),
        account_id="test-ws-001", agent_registry=agent_registry,
        mock_redis=mock_redis, monkeypatch=monkeypatch, provider="outlook",
    )
    return await install_native_consent(case, monkeypatch)


async def test_live_graph_profile_binds_only_existing_personal_actor(office_case):
    case = office_case
    async with case.factory() as db:
        actor, identity = await resolve_office_actor(auth=case.actor, session=db,
            connector_id="mail-connection")
    assert actor.user_id == case.actor.user_id and actor.tenant_id == case.actor.tenant_id
    assert actor.email == "test@cyrenza.com" and actor.role == "user"
    assert identity.account_id == "mailbox-one" and identity.address == actor.email
    assert len(case.state.gets) == 1 and case.state.gets[0].url.path.endswith("/me")
    assert not case.state.posts and case.model.count() == 0


@pytest.mark.parametrize("problem", [
    "gmail", "foreign_tenant", "foreign_owner", "wrong_account", "revoked", "purpose",
    "company", "unverified_member", "departed_member", "deleted_member", "inactive_firm", "native_pin",
    "account_pin", "address_pin",
])
async def test_connection_and_current_membership_fail_closed(office_case, problem):
    case = office_case
    async with case.factory() as db:
        row = await db.get(ConnectorConfigRow, "mail-connection")
        user = await db.get(UserRow, case.actor.user_id)
        firm = await db.get(TenantRow, case.actor.tenant_id)
        if problem == "gmail":
            row.connector_type = "gmail"
        elif problem == "foreign_tenant":
            # SQLite test DB permits this non-existent tenant; the scoped lookup
            # must still refuse it rather than using the matching ID alone.
            row.tenant_id = "another-firm"
        elif problem == "foreign_owner":
            row.created_by = "another-professional"
        elif problem == "wrong_account":
            row.workspace_id = "another-account"
        elif problem == "revoked":
            row.is_active = False
        elif problem == "purpose":
            row.config = {**row.config, "native_office_enabled": False}
        elif problem == "company":
            row.config = {**row.config, "assistant_service_mailbox": True}
        elif problem == "unverified_member":
            user.email_verified = False
        elif problem == "departed_member":
            user.status = "suspended"
        elif problem == "deleted_member":
            from datetime import UTC, datetime

            user.deletion_started_at = datetime.now(UTC)
        elif problem == "inactive_firm":
            firm.is_active = False
        elif problem == "native_pin":
            row.config = {**row.config, "native_office_account_id": None}
        elif problem == "account_pin":
            row.config = {**row.config, "native_office_account_id": "changed-provider-account"}
        else:
            row.config = {**row.config, "native_office_address": "changed@outside.test"}
        await db.commit()
    async with case.factory() as db:
        with pytest.raises(HTTPException) as error:
            await resolve_office_actor(auth=case.actor, session=db, connector_id="mail-connection")
    assert error.value.status_code in {403, 404}
    assert not case.state.posts and case.model.count() == 0


@pytest.mark.parametrize("principal", ["api_key", "service", "platform_operator"])
async def test_nonhuman_credentials_cannot_bind_office_actor(office_case, principal):
    case = office_case
    async with case.factory() as db:
        with pytest.raises(HTTPException) as error:
            await resolve_office_actor(auth=replace(case.actor, principal_type=principal), session=db,
                connector_id="mail-connection")
    assert error.value.status_code == 403 and not case.state.gets


async def test_matching_address_does_not_override_an_existing_provider_account_pin(office_case):
    case = office_case
    async with case.factory() as db:
        row = await db.get(ConnectorConfigRow, "mail-connection")
        row.config = {**row.config, "native_office_account_id": "mailbox-one",
            "native_office_address": "test@cyrenza.com"}
        await db.commit()
    async with case.factory() as db:
        _, identity = await resolve_office_actor(auth=case.actor, session=db,
            connector_id="mail-connection")
    assert identity.account_id == "mailbox-one"


async def test_provider_mailbox_mismatch_never_reassigns_identity(office_case):
    case = office_case
    case.state.mailbox = "somebody-else@cyrenza.com"
    async with case.factory() as db:
        with pytest.raises(HTTPException) as error:
            await resolve_office_actor(auth=case.actor, session=db, connector_id="mail-connection")
    assert error.value.status_code == 403
    async with case.factory() as db:
        assert (await db.get(UserRow, case.actor.user_id)).email == "test@cyrenza.com"


async def test_current_purpose_is_rechecked_after_provider_io(office_case, monkeypatch):
    case = office_case
    original = case.handler

    async def revoke_during_graph(call):
        response = await original(call)
        if call.url.path.endswith("/me"):
            async with case.factory() as db:
                row = await db.get(ConnectorConfigRow, "mail-connection")
                row.config = {**row.config, "native_office_enabled": False}
                await db.commit()
        return response

    client = httpx.AsyncClient
    # The helper patched the library symbol; its real client is retained there.
    from tests.test_email_instructions import _HTTP_CLIENT

    assert client is not _HTTP_CLIENT
    monkeypatch.setattr("cyrenza.connectors.email.channel.httpx.AsyncClient",
        lambda **kwargs: _HTTP_CLIENT(transport=httpx.MockTransport(revoke_during_graph), **kwargs))
    async with case.factory() as db:
        with pytest.raises(HTTPException) as error:
            await resolve_office_actor(auth=case.actor, session=db, connector_id="mail-connection")
    assert error.value.status_code == 403 and len(case.state.gets) == 1
