"""Native delegated identity consent, separate from mail purpose; no real Office.

Provider exchanges/profile responses are controlled. These tests establish the
existing authenticated bridge, not Office SSO, installation or host attestation.
"""
from __future__ import annotations

import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from cyrenza.assistant.office_identity import resolve_office_actor
from cyrenza.auth.middleware import AuthContext
from cyrenza.models import ConnectorConfigRow, TenantRow, UserRow
from tests.conftest import auth_headers
from tests.test_email_instructions import install_mail_case

pytestmark = pytest.mark.asyncio


async def install_native_consent(case, monkeypatch):
    """Explicit native grant for cases that deliberately bypass real OAuth I/O."""
    async with case.factory() as db:
        row = await db.get(ConnectorConfigRow, "mail-connection")
        row.config = {**row.config, "native_office_enabled": True,
            "native_office_account_id": "mailbox-one", "native_office_address": case.state.mailbox}
        await db.commit()
    if "User.Read" not in case.state.scopes.split():
        case.state.scopes += " User.Read"
    tokens = {"access_token": "controlled-token", "refresh_token": "controlled-refresh",
        "scope": case.state.scopes, "expires_at": time.time() + 3600}

    async def credentials(*args, **kwargs):
        return dict(tokens)

    monkeypatch.setattr("cyrenza.connectors.runtime_credentials.get_decrypted_credentials", credentials)
    case.native_tokens = tokens
    return case


@pytest.fixture
async def native_consent(test_client, agent_registry, mock_redis, monkeypatch):
    from cyrenza.config import get_settings
    from cyrenza.routers import connectors

    case = await install_mail_case(factory=test_client._transport.app.state.session_factory_test,
        actor=AuthContext(user_id="test-user-123", tenant_id="test-tenant-456"), account_id="test-ws-001",
        agent_registry=agent_registry, mock_redis=mock_redis, monkeypatch=monkeypatch, provider="outlook")
    await install_native_consent(case, monkeypatch)
    saved, encrypted = {}, []
    redis = AsyncMock()

    async def store(key, value, **kwargs):
        saved[key] = value

    async def consume(key):
        return saved.pop(key, None)

    redis.set, redis.getdel = store, consume
    monkeypatch.setattr("cyrenza.db.get_redis", lambda: redis)
    tokens = {**case.native_tokens}
    exchange = AsyncMock(return_value=tokens)
    monkeypatch.setattr("cyrenza.connectors.oauth.exchange_code_for_tokens", exchange)

    def encrypt(value, _key):
        encrypted.append(dict(value))
        return "controlled-native-ciphertext", "controlled-wrapped", 1

    monkeypatch.setattr("cyrenza.connectors.crypto.encrypt_credentials", encrypt)

    async def start(**extra):
        response = await test_client.get("/v1/connectors/outlook/oauth/authorize", headers=auth_headers(),
            params={"purpose": "native_office", "response": "json", **extra})
        assert response.status_code == 200, response.text
        return parse_qs(urlsplit(response.json()["authorize_url"]).query)

    async def finish(params):
        async with case.factory() as db:
            return await connectors.oauth_callback("controlled-code", params["state"][0], db)

    return SimpleNamespace(case=case, client=test_client, start=start, finish=finish,
        saved=saved, encrypted=encrypted, exchange=exchange, tokens=tokens, settings=get_settings())


async def test_native_only_needs_no_mail_policy_grant_or_send(native_consent, monkeypatch):
    cc, case = native_consent, native_consent.case
    async with case.factory() as db:
        await db.delete(await db.get(ConnectorConfigRow, "mail-connection"))
        (await db.get(TenantRow, case.actor.tenant_id)).settings = {}
        await db.commit()
    monkeypatch.setattr(cc.settings, "email_channel_enabled", False)
    monkeypatch.setattr(cc.settings, "email_delivery_enabled", False)
    cc.tokens["scope"] = "User.Read"
    params = await cc.start()
    assert set(params["scope"][0].split()) == {"User.Read", "offline_access"}
    state = json.loads(next(iter(cc.saved.values())))
    assert state["native_office"] is True and "assistant_delivery" not in state
    assert params["code_challenge_method"] == ["S256"] and "code_verifier" not in params
    response = await cc.finish(params)
    assert response.status_code == 200
    assert cc.exchange.await_args.kwargs["code_verifier"] == state["code_verifier"]
    async with case.factory() as db:
        row = await db.scalar(select(ConnectorConfigRow))
        assert row.config["native_office_enabled"] is True
        assert row.config["native_office_account_id"] == "mailbox-one"
        assert row.config["native_office_address"] == "test@cyrenza.com"
        assert row.config["assistant_instructions_enabled"] is False
        assert row.config["assistant_requester_delivery_enabled"] is False
        assert json.loads(response.body) == {"connector_id": row.id, "provider": "outlook",
            "address": "test@cyrenza.com", "status": "authorized"}
        _, identity = await resolve_office_actor(auth=case.actor, session=db, connector_id=row.id)
        assert identity.account_id == "mailbox-one"
    assert not case.state.posts


@pytest.mark.parametrize("mail_delivery", [None, False, True])
async def test_expired_pinned_connection_can_reauthorize_without_old_graph_access(native_consent, monkeypatch, mail_delivery):
    cc, case = native_consent, native_consent.case
    async with case.factory() as db:
        row = await db.get(ConnectorConfigRow, "mail-connection")
        row.config = {**row.config, "assistant_instructions_enabled": mail_delivery is not None,
            "assistant_requester_delivery_enabled": mail_delivery is True}
        await db.commit()
    case.native_tokens["expires_at"] = time.time() - 60
    if mail_delivery is None:
        case.native_tokens["scope"] = "User.Read"
        cc.tokens["scope"] = "User.Read"
    elif not mail_delivery:
        case.native_tokens["scope"] = "User.Read Mail.Read"
        cc.tokens["scope"] = "User.Read Mail.Read"
    # Starting re-consent does not use the expired token or rotate credentials.
    profile = AsyncMock(side_effect=AssertionError("Old profile access cannot be required for re-consent"))
    monkeypatch.setattr("cyrenza.connectors.email.channel.mailbox_identity_for_consent", profile)
    params = await cc.start()
    profile.assert_not_awaited()
    assert not cc.encrypted
    assert ("Mail.Read" in params["scope"][0].split()) is (mail_delivery is not None)
    assert ("Mail.Send" in params["scope"][0].split()) is (mail_delivery is True)
    from cyrenza.connectors.email.channel import MailboxIdentity

    profile.side_effect = None
    profile.return_value = MailboxIdentity("mailbox-one", "test@cyrenza.com")
    response = await cc.finish(params)
    assert response.status_code == 200
    assert json.loads(response.body) == {"connector_id": "mail-connection", "provider": "outlook",
        "address": "test@cyrenza.com", "status": "authorized"}
    profile.assert_awaited_once_with("outlook", "controlled-token")
    assert len(cc.encrypted) == 1 and cc.encrypted[0]["expires_at"] > time.time()
    async with case.factory() as db:
        row = await db.get(ConnectorConfigRow, "mail-connection")
        assert row.config["native_office_enabled"] is True
        assert row.config["assistant_instructions_enabled"] is (mail_delivery is not None)
        assert row.config["assistant_requester_delivery_enabled"] is (mail_delivery is True)


async def test_expired_unpinned_legacy_mail_cannot_skip_existing_identity_proof(native_consent, monkeypatch):
    import httpx

    from tests.test_email_instructions import _HTTP_CLIENT

    cc, case = native_consent, native_consent.case
    async with case.factory() as db:
        row = await db.get(ConnectorConfigRow, "mail-connection")
        row.config = {key: value for key, value in row.config.items()
            if not key.startswith("native_office_")}
        await db.commit()
    case.native_tokens["expires_at"] = time.time() - 60
    monkeypatch.setattr("cyrenza.connectors.email.channel.httpx.AsyncClient",
        lambda **kwargs: _HTTP_CLIENT(transport=httpx.MockTransport(
            lambda _request: httpx.Response(401, json={"error": "expired"})), **kwargs))
    response = await cc.client.get("/v1/connectors/outlook/oauth/authorize", headers=auth_headers(),
        params={"purpose": "native_office", "response": "json"})
    assert response.status_code == 403
    assert not cc.saved and not cc.encrypted


@pytest.mark.parametrize("change", ["identity", "scope", "revocation"])
async def test_expired_native_pin_is_not_a_fresh_identity_or_permission_grant(native_consent, change):
    cc, case = native_consent, native_consent.case
    case.native_tokens["expires_at"] = time.time() - 60
    params = await cc.start()
    if change == "identity":
        case.state.mailbox = "different@cyrenza.com"
    elif change == "scope":
        cc.tokens["scope"] = "User.Read"
    else:
        async with case.factory() as db:
            row = await db.get(ConnectorConfigRow, "mail-connection")
            row.config = {**row.config, "native_office_enabled": False}
            await db.commit()
    with pytest.raises(HTTPException) as error:
        await cc.finish(params)
    assert error.value.status_code in {403, 409}
    assert not cc.encrypted


@pytest.mark.parametrize("delivery", [False, True])
async def test_native_preserves_existing_mail_purpose_without_widening_it(native_consent, delivery):
    cc, case = native_consent, native_consent.case
    async with case.factory() as db:
        row = await db.get(ConnectorConfigRow, "mail-connection")
        row.config = {**row.config, "assistant_requester_delivery_enabled": delivery}
        await db.commit()
    params = await cc.start()
    assert "Mail.Read" in params["scope"][0].split()
    assert ("Mail.Send" in params["scope"][0].split()) is delivery
    response = await cc.finish(params)
    assert response.status_code == 200
    assert json.loads(response.body) == {"connector_id": "mail-connection", "provider": "outlook",
        "address": "test@cyrenza.com", "status": "authorized"}
    async with case.factory() as db:
        row = await db.get(ConnectorConfigRow, "mail-connection")
        assert row.config["native_office_enabled"] and row.config["assistant_instructions_enabled"]
        assert row.config["assistant_requester_delivery_enabled"] is delivery
    assert not case.state.posts


@pytest.mark.parametrize("change", ["credentials", "pin", "purpose", "suspended", "unverified", "firm", "deletion"])
async def test_revoked_or_changed_consent_never_replaces_credentials(native_consent, change):
    cc, case = native_consent, native_consent.case
    params = await cc.start()

    async def exchange(**kwargs):
        async with case.factory() as db:
            row = await db.get(ConnectorConfigRow, "mail-connection")
            user = await db.get(UserRow, case.actor.user_id)
            if change == "credentials":
                row.credentials_encrypted = "concurrently-rotated"
            elif change == "pin":
                row.config = {**row.config, "native_office_account_id": "changed-id"}
            elif change == "purpose":
                row.config = {**row.config, "assistant_instructions_enabled": False}
            elif change == "suspended":
                user.status = "suspended"
            elif change == "unverified":
                user.email_verified = False
            elif change == "deletion":
                from datetime import UTC, datetime

                user.deletion_started_at = datetime.now(UTC)
            else:
                (await db.get(TenantRow, case.actor.tenant_id)).is_active = False
            await db.commit()
        return cc.tokens

    cc.exchange.side_effect = exchange
    with pytest.raises(HTTPException) as error:
        await cc.finish(params)
    assert error.value.status_code in {403, 409} and not cc.encrypted


@pytest.mark.parametrize("key,value", [
    ("native_office_enabled", True), ("native_office_account_id", "forged-id"),
    ("assistant_instructions_enabled", True), ("assistant_requester_delivery_enabled", True),
    ("assistant_mailbox_account_id", "forged-id"),
])
async def test_generic_patch_cannot_forge_oauth_consent(native_consent, key, value):
    cc, case = native_consent, native_consent.case
    async with case.factory() as db:
        row = await db.get(ConnectorConfigRow, "mail-connection")
        row.config = {}
        await db.commit()
    response = await cc.client.patch("/v1/connectors/mail-connection", headers=auth_headers(),
        json={"config": {key: value}})
    assert response.status_code == 422
    async with case.factory() as db:
        assert (await db.get(ConnectorConfigRow, "mail-connection")).config == {}


async def test_explicit_native_revocation_is_allowed_and_immediate(native_consent):
    cc, case = native_consent, native_consent.case
    response = await cc.client.patch("/v1/connectors/mail-connection", headers=auth_headers(),
        json={"config": {"native_office_enabled": False}})
    assert response.status_code == 200, response.text
    async with case.factory() as db:
        with pytest.raises(HTTPException) as error:
            await resolve_office_actor(auth=case.actor, session=db, connector_id="mail-connection")
        assert error.value.status_code == 403
        row = await db.get(ConnectorConfigRow, "mail-connection")
        assert row.config["assistant_instructions_enabled"] is True
        assert row.config["assistant_requester_delivery_enabled"] is True


@pytest.mark.parametrize("failure", ["scope", "refresh", "expiry", "identity", "mail_read", "mail_send"])
async def test_provider_must_confirm_native_and_preserved_purposes(native_consent, failure):
    cc, case = native_consent, native_consent.case
    params = await cc.start()
    if failure == "scope":
        cc.tokens["scope"] = "Mail.Read Mail.Send"
    elif failure == "refresh":
        cc.tokens.pop("refresh_token")
    elif failure == "expiry":
        cc.tokens["expires_at"] = True
    elif failure == "identity":
        case.state.mailbox = "different@cyrenza.com"
    elif failure == "mail_read":
        cc.tokens["scope"] = "User.Read Mail.Send"
    else:
        cc.tokens["scope"] = "User.Read Mail.Read"
    with pytest.raises(HTTPException) as error:
        await cc.finish(params)
    assert error.value.status_code == 403 and not cc.encrypted


async def test_mail_reconsent_preserves_existing_native_identity(native_consent):
    cc, case = native_consent, native_consent.case
    params = await cc.start(purpose="assistant", deliver_to_requester="false")
    assert "Mail.Send" not in params["scope"][0].split()
    assert (await cc.finish(params)).status_code == 302
    async with case.factory() as db:
        row = await db.get(ConnectorConfigRow, "mail-connection")
        assert row.config["native_office_enabled"] and row.config["assistant_instructions_enabled"]
        assert row.config["assistant_requester_delivery_enabled"] is False
        await resolve_office_actor(auth=case.actor, session=db, connector_id=row.id)


async def test_native_operation_is_independent_of_disabled_mail(native_consent, monkeypatch):
    cc, case = native_consent, native_consent.case
    monkeypatch.setattr(cc.settings, "email_channel_enabled", False)
    monkeypatch.setattr(cc.settings, "email_delivery_enabled", False)
    async with case.factory() as db:
        (await db.get(TenantRow, case.actor.tenant_id)).settings = {}
        row = await db.get(ConnectorConfigRow, "mail-connection")
        row.config = {**row.config, "assistant_instructions_enabled": False,
            "assistant_requester_delivery_enabled": False}
        await db.commit()
    case.native_tokens["scope"] = "User.Read"
    async with case.factory() as db:
        actor, identity = await resolve_office_actor(auth=case.actor, session=db, connector_id="mail-connection")
        assert actor.email == identity.address == "test@cyrenza.com"
    assert not case.state.posts


async def test_native_refresh_uses_same_credentials_and_preserves_existing_purposes(native_consent, monkeypatch):
    cc, case = native_consent, native_consent.case
    case.native_tokens["expires_at"] = time.time() - 30
    renewed = {**case.native_tokens, "access_token": "renewed-controlled-token", "expires_at": time.time() + 3600}
    refresh = AsyncMock(return_value=renewed)
    monkeypatch.setattr("cyrenza.connectors.oauth.refresh_access_token", refresh)

    def encrypt(tokens, _key):
        case.native_tokens.update(tokens)
        cc.encrypted.append(dict(tokens))
        return "renewed-native-ciphertext", "controlled-wrapped", 1

    monkeypatch.setattr("cyrenza.connectors.crypto.encrypt_credentials", encrypt)
    async with case.factory() as db:
        _, identity = await resolve_office_actor(auth=case.actor, session=db, connector_id="mail-connection")
        row = await db.get(ConnectorConfigRow, "mail-connection")
        assert identity.account_id == "mailbox-one" and row.credentials_encrypted == "renewed-native-ciphertext"
        assert row.config["native_office_enabled"] and row.config["assistant_instructions_enabled"]
    assert refresh.await_count == 1 and len(cc.encrypted) == 1 and not case.state.posts


@pytest.mark.parametrize("lost_scope", ["User.Read", "Mail.Read", "Mail.Send"])
async def test_native_refresh_does_not_launder_reduced_provider_grants(native_consent, monkeypatch, lost_scope):
    cc, case = native_consent, native_consent.case
    case.native_tokens["expires_at"] = time.time() - 30
    renewed = {**case.native_tokens, "access_token": "reduced-controlled-token", "expires_at": time.time() + 3600,
        "scope": " ".join(scope for scope in case.native_tokens["scope"].split() if scope != lost_scope)}
    monkeypatch.setattr("cyrenza.connectors.oauth.refresh_access_token", AsyncMock(return_value=renewed))
    async with case.factory() as db:
        with pytest.raises(HTTPException) as error:
            await resolve_office_actor(auth=case.actor, session=db, connector_id="mail-connection")
        assert error.value.status_code == 403
        assert (await db.get(ConnectorConfigRow, "mail-connection")).credentials_encrypted is None
    assert not cc.encrypted


async def test_ordinary_config_patch_cannot_drop_or_recreate_consent(native_consent):
    cc, case = native_consent, native_consent.case
    response = await cc.client.patch("/v1/connectors/mail-connection", headers=auth_headers(),
        json={"config": {"include_attachments": True}})
    assert response.status_code == 200, response.text
    async with case.factory() as db:
        row = await db.get(ConnectorConfigRow, "mail-connection")
        assert row.config["native_office_enabled"] and row.config["assistant_instructions_enabled"]
        assert row.config["native_office_account_id"] == "mailbox-one"


async def test_native_code_state_is_one_time(native_consent):
    from cyrenza.exceptions import ConnectorError

    cc = native_consent
    params = await cc.start()
    assert (await cc.finish(params)).status_code == 200
    with pytest.raises(ConnectorError, match="expired"):
        await cc.finish(params)
    assert cc.exchange.await_count == 1


async def test_native_consent_refuses_browser_selected_or_non_microsoft_accounts(native_consent):
    cc = native_consent
    for provider, extra, expected in (("outlook", {"workspace_id": "browser-selected"}, 404),
            ("gmail", {}, 422), ("outlook", {"deliver_to_requester": "true"}, 422)):
        response = await cc.client.get(f"/v1/connectors/{provider}/oauth/authorize", headers=auth_headers(),
            params={"purpose": "native_office", "response": "json", **extra})
        assert response.status_code == expected, response.text
    assert not cc.saved and not cc.encrypted


async def test_provider_id_not_matching_address_alone_authorizes_coexistence(native_consent, monkeypatch):
    from cyrenza.connectors.email.channel import MailboxIdentity

    cc = native_consent
    params = await cc.start()
    monkeypatch.setattr("cyrenza.connectors.email.channel.mailbox_identity_for_consent",
        AsyncMock(return_value=MailboxIdentity("another-account", "test@cyrenza.com")))
    with pytest.raises(HTTPException) as error:
        await cc.finish(params)
    assert error.value.status_code == 403 and not cc.encrypted


async def test_revocation_during_initial_graph_check_cannot_be_carried_forward(native_consent, monkeypatch):
    import httpx

    from tests.test_email_instructions import _HTTP_CLIENT

    cc, case = native_consent, native_consent.case
    original = case.handler

    async def revoke(call):
        response = await original(call)
        if call.url.path.endswith("/me"):
            async with case.factory() as db:
                row = await db.get(ConnectorConfigRow, "mail-connection")
                row.config = {**row.config, "assistant_instructions_enabled": False}
                await db.commit()
        return response

    monkeypatch.setattr("cyrenza.connectors.email.channel.httpx.AsyncClient",
        lambda **kwargs: _HTTP_CLIENT(transport=httpx.MockTransport(revoke), **kwargs))
    response = await cc.client.get("/v1/connectors/outlook/oauth/authorize", headers=auth_headers(),
        params={"purpose": "native_office", "response": "json"})
    assert response.status_code == 409, response.text
    assert not cc.saved and not cc.encrypted


async def test_credential_replacement_during_graph_check_stops_native_operation(native_consent, monkeypatch):
    import httpx

    from tests.test_email_instructions import _HTTP_CLIENT

    cc, case = native_consent, native_consent.case
    original = case.handler

    async def replace(call):
        response = await original(call)
        if call.url.path.endswith("/me"):
            async with case.factory() as db:
                row = await db.get(ConnectorConfigRow, "mail-connection")
                row.credentials_encrypted = "concurrently-replaced-authorization"
                await db.commit()
        return response

    monkeypatch.setattr("cyrenza.connectors.email.channel.httpx.AsyncClient",
        lambda **kwargs: _HTTP_CLIENT(transport=httpx.MockTransport(replace), **kwargs))
    async with case.factory() as db:
        with pytest.raises(HTTPException) as error:
            await resolve_office_actor(auth=case.actor, session=db, connector_id="mail-connection")
    assert error.value.status_code == 403 and not cc.encrypted


async def test_revocation_during_refresh_cannot_restore_native_consent(native_consent, monkeypatch):
    cc, case = native_consent, native_consent.case
    case.native_tokens["expires_at"] = time.time() - 30

    async def refresh(*args):
        async with case.factory() as db:
            row = await db.get(ConnectorConfigRow, "mail-connection")
            row.config = {**row.config, "native_office_enabled": False}
            await db.commit()
        return {**case.native_tokens, "access_token": "refreshed-token", "expires_at": time.time() + 3600}

    monkeypatch.setattr("cyrenza.connectors.oauth.refresh_access_token", refresh)
    async with case.factory() as db:
        with pytest.raises(HTTPException) as error:
            await resolve_office_actor(auth=case.actor, session=db, connector_id="mail-connection")
        assert error.value.status_code == 403
    assert not cc.encrypted
