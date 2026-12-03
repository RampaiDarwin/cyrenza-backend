"""Explicit mail consent uses the existing OAuth state and connection identity.

Provider code exchange and profile HTTP are controlled; no real consent/grant.
"""
from __future__ import annotations

import base64
import hashlib
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from cyrenza.connectors.oauth import validate_oauth_state
from cyrenza.exceptions import ConnectorError
from cyrenza.models import ConnectorConfigRow, TenantRow, UserRow
from tests.conftest import auth_headers
from tests.test_email_instructions import mail_case  # noqa: F401

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("controlled_prose_review")]


@pytest.fixture
async def consent_case(mail_case, test_client, monkeypatch):  # noqa: F811
    from cyrenza.routers import connectors

    case = mail_case
    saved, encrypted = {}, []
    redis = AsyncMock()

    async def store(key, value, **kwargs):
        saved[key] = value

    async def consume(key):
        return saved.pop(key, None)

    redis.set, redis.getdel = store, consume
    monkeypatch.setattr("cyrenza.db.get_redis", lambda: redis)
    read_scope = "https://www.googleapis.com/auth/gmail.readonly" if case.state.provider == "gmail" else "Mail.Read"
    send_scope = "https://www.googleapis.com/auth/gmail.send" if case.state.provider == "gmail" else "Mail.Send"
    tokens = {"access_token": "controlled-token", "scope": f"{read_scope} {send_scope}",
        "refresh_token": "controlled-refresh", "expires_at": time.time() + 3600}
    exchange = AsyncMock(return_value=tokens)
    monkeypatch.setattr("cyrenza.connectors.oauth.exchange_code_for_tokens", exchange)

    def encrypt(value, key):
        encrypted.append(dict(value))
        return "controlled-ciphertext", "controlled-wrapped-key", 1

    monkeypatch.setattr("cyrenza.connectors.crypto.encrypt_credentials", encrypt)

    async def start(delivery=True, purpose="assistant", **extra):
        params = {"purpose": purpose, "deliver_to_requester": str(delivery).lower(), "response": "json", **extra}
        response = await test_client.get(f"/v1/connectors/{case.state.provider}/oauth/authorize",
            params=params, headers=auth_headers())
        assert response.status_code == 200, response.text
        return parse_qs(urlsplit(response.json()["authorize_url"]).query)

    async def finish(state):
        async with case.factory() as db:
            return await connectors.oauth_callback("controlled-code", state, db)

    return SimpleNamespace(case=case, start=start, finish=finish, tokens=tokens, exchange=exchange,
        redis=redis, saved=saved, encrypted=encrypted, read_scope=read_scope, send_scope=send_scope,
        client=test_client)


@pytest.mark.parametrize("delivery", [False, True])
async def test_consent_binds_purpose_and_verifies_mailbox_before_reusing_connection(consent_case, delivery):
    cc, case = consent_case, consent_case.case
    params = await cc.start(delivery=delivery)
    scopes = params["scope"][0].split()
    assert cc.read_scope in scopes and (cc.send_scope in scopes) is delivery
    state = params["state"][0]
    stored = json.loads(next(iter(cc.saved.values())))
    assert stored["assistant_delivery"] is delivery and stored["workspace_id"] == "test-ws-001"
    assert params["code_challenge_method"] == ["S256"]
    assert params["code_challenge"] == [base64.urlsafe_b64encode(hashlib.sha256(stored["code_verifier"].encode()).digest()).rstrip(b"=").decode()]
    assert "code_verifier" not in params
    if case.state.provider == "gmail":
        assert params["access_type"] == ["offline"] and params["prompt"] == ["consent"]
    response = await cc.finish(state)
    assert response.status_code == 302 and len(cc.encrypted) == 1
    assert cc.exchange.await_args.kwargs["code_verifier"] == stored["code_verifier"]
    async with case.factory() as db:
        assert await db.scalar(select(func.count()).select_from(ConnectorConfigRow)) == 1
        row = await db.get(ConnectorConfigRow, "mail-connection")
        assert row.config["assistant_instructions_enabled"] is True
        assert row.config["assistant_requester_delivery_enabled"] is delivery
        assert row.credentials_encrypted == "controlled-ciphertext"
    with pytest.raises(ConnectorError, match="expired"):
        await cc.finish(state)
    assert cc.exchange.await_count == 1


@pytest.mark.parametrize("failure", ["missing_scope", "missing_read", "missing_send", "missing_refresh", "invalid_expiry", "wrong_mailbox", "revoked_firm", "suspended_user", "unverified_user", "foreign_connection"])
async def test_failed_consent_does_not_enable_or_replace_credentials(consent_case, failure):
    cc, case = consent_case, consent_case.case
    params = await cc.start()
    if failure == "missing_scope":
        cc.tokens.pop("scope")
    elif failure == "missing_read":
        cc.tokens["scope"] = cc.send_scope
    elif failure == "missing_send":
        cc.tokens["scope"] = cc.read_scope
    elif failure == "missing_refresh":
        cc.tokens.pop("refresh_token")
    elif failure == "invalid_expiry":
        cc.tokens["expires_at"] = True
    elif failure == "wrong_mailbox":
        case.state.mailbox = "another-professional@cyrenza.com"
    else:
        async with case.factory() as db:
            if failure == "revoked_firm":
                (await db.get(TenantRow, case.actor.tenant_id)).settings = {}
            elif failure == "suspended_user":
                (await db.get(UserRow, case.actor.user_id)).status = "suspended"
            elif failure == "unverified_user":
                (await db.get(UserRow, case.actor.user_id)).email_verified = False
            else:
                other = UserRow(id="other-member", tenant_id=case.actor.tenant_id, email="other@cyrenza.com", status="active")
                db.add(other)
                await db.flush()
                (await db.get(ConnectorConfigRow, "mail-connection")).created_by = other.id
            await db.commit()
    with pytest.raises(HTTPException) as denied:
        await cc.finish(params["state"][0])
    assert denied.value.status_code in {403, 404} and not cc.encrypted
    async with case.factory() as db:
        assert (await db.get(ConnectorConfigRow, "mail-connection")).credentials_encrypted is None


async def test_readonly_evidence_reconnect_does_not_preserve_assistant_send_authority(consent_case):
    cc, case = consent_case, consent_case.case
    params = await cc.start(delivery=False, purpose="evidence", workspace_id="test-ws-001")
    assert cc.send_scope not in params["scope"][0].split()
    assert "assistant_delivery" not in json.loads(next(iter(cc.saved.values())))
    assert (await cc.finish(params["state"][0])).status_code == 302
    async with case.factory() as db:
        row = await db.get(ConnectorConfigRow, "mail-connection")
        assert row.config["assistant_instructions_enabled"] is False
        assert row.config["assistant_requester_delivery_enabled"] is False


async def test_firm_must_authorize_sending_before_consent_starts(consent_case):
    cc, case = consent_case, consent_case.case
    async with case.factory() as db:
        tenant = await db.get(TenantRow, case.actor.tenant_id)
        tenant.settings = {"assistant_email": {"enabled": True, "allow_requester_delivery": False}}
        await db.commit()
    response = await cc.client.get(f"/v1/connectors/{case.state.provider}/oauth/authorize",
        params={"purpose": "assistant", "deliver_to_requester": "true", "response": "json"}, headers=auth_headers())
    assert response.status_code == 403 and not cc.saved
    # A permitted instruction-only connection does not request Mail.Send.
    params = await cc.start(delivery=False)
    assert cc.send_scope not in params["scope"][0].split()


@pytest.mark.parametrize("missing", ["client_id", "client_secret"])
async def test_missing_provider_configuration_cannot_issue_consent_state(consent_case, monkeypatch, missing):
    from cyrenza.config import get_settings

    cc, case = consent_case, consent_case.case
    prefix = "google" if case.state.provider == "gmail" else "microsoft"
    monkeypatch.setattr(get_settings(), f"{prefix}_oauth_{missing}", "")
    result = await cc.client.get(f"/v1/connectors/{case.state.provider}/oauth/authorize",
        params={"purpose": "assistant", "response": "json"}, headers=auth_headers())
    assert result.status_code == 503 and not cc.saved
    cc.exchange.assert_not_awaited()


async def test_oauth_client_settings_are_real_environment_fields(monkeypatch):
    from cyrenza.config import Settings

    for name in ("GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET", "MICROSOFT_OAUTH_CLIENT_ID", "MICROSOFT_OAUTH_CLIENT_SECRET"):
        monkeypatch.setenv(name, f"controlled-{name}")
    configured = Settings(_env_file=None)
    assert configured.google_oauth_client_id == "controlled-GOOGLE_OAUTH_CLIENT_ID"
    assert configured.google_oauth_client_secret == "controlled-GOOGLE_OAUTH_CLIENT_SECRET"
    assert configured.microsoft_oauth_client_id == "controlled-MICROSOFT_OAUTH_CLIENT_ID"
    assert configured.microsoft_oauth_client_secret == "controlled-MICROSOFT_OAUTH_CLIENT_SECRET"


async def test_existing_broad_grant_does_not_override_instruction_only_consent(consent_case):
    from cyrenza.assistant.email import deliver_email_result

    cc, case = consent_case, consent_case.case
    params = await cc.start(delivery=False)
    await cc.finish(params["state"][0])
    # Provider may return a prior broader grant; purpose remains instruction-only.
    first = await case.receive()
    with pytest.raises(HTTPException) as denied:
        await deliver_email_result(instruction_id=first.instruction_id, auth=case.actor, session_factory=case.factory)
    assert denied.value.status_code == 403 and not case.state.posts


async def test_revocation_during_provider_exchange_prevents_storage(consent_case):
    cc, case = consent_case, consent_case.case
    params = await cc.start()

    async def exchange_then_revoke(**kwargs):
        async with case.factory() as db:
            (await db.get(TenantRow, case.actor.tenant_id)).settings = {}
            await db.commit()
        return cc.tokens

    cc.exchange.side_effect = exchange_then_revoke
    with pytest.raises(HTTPException) as denied:
        await cc.finish(params["state"][0])
    assert denied.value.status_code == 403 and not cc.encrypted


async def test_assistant_consent_refuses_a_browser_selected_account(consent_case):
    cc, case = consent_case, consent_case.case
    response = await cc.client.get(f"/v1/connectors/{case.state.provider}/oauth/authorize",
        params={"purpose": "assistant", "workspace_id": "foreign-or-browser-selected", "response": "json"},
        headers=auth_headers())
    assert response.status_code == 404 and not cc.saved


@pytest.mark.parametrize("value,provider", [("true", "gmail"), (1, "outlook"), (True, "google_drive")])
async def test_invalid_saved_mail_purpose_is_rejected(value, provider):
    context = {"tenant_id": "t", "user_id": "u", "workspace_id": "w", "connector_type": provider,
        "assistant_delivery": value, "code_verifier": "v" * 64}
    redis = AsyncMock()
    redis.getdel.return_value = json.dumps(context)
    with pytest.raises(ConnectorError, match="invalid"):
        await validate_oauth_state("controlled", redis)


@pytest.mark.parametrize("verifier", [None, "short", "v" * 129, "v" * 63 + "!"])
async def test_invalid_mail_pkce_state_is_consumed_and_rejected(verifier):
    context = {"tenant_id": "t", "user_id": "u", "workspace_id": "w", "connector_type": "gmail",
        "assistant_delivery": True, "code_verifier": verifier}
    redis = AsyncMock()
    redis.getdel.side_effect = [json.dumps(context), None]
    with pytest.raises(ConnectorError, match="invalid"):
        await validate_oauth_state("controlled", redis)
    with pytest.raises(ConnectorError, match="expired"):
        await validate_oauth_state("controlled", redis)


async def test_token_exchange_places_pkce_verifier_only_in_post_body(monkeypatch):
    import httpx

    from cyrenza.connectors.oauth import exchange_code_for_tokens

    original_client, calls = httpx.AsyncClient, []

    async def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"access_token": "controlled", "scope": "Mail.Read"})

    monkeypatch.setattr("cyrenza.connectors.oauth.httpx.AsyncClient",
        lambda **kwargs: original_client(transport=httpx.MockTransport(handler), **kwargs))
    await exchange_code_for_tokens("controlled-code", "https://oauth2.googleapis.com/token",
        "controlled-client", "controlled-secret", "https://example.test/callback", code_verifier="v" * 64)
    assert len(calls) == 1 and calls[0].method == "POST"
    assert parse_qs(calls[0].content.decode())["code_verifier"] == ["v" * 64]
    assert "code_verifier" not in calls[0].url.query.decode()


@pytest.mark.parametrize("failure", [None, "customer_admin", "operator_removed", "wrong_mailbox", "existing_personal"])
async def test_company_mailbox_consent_is_workforce_only_and_cannot_take_a_personal_connection(consent_case, monkeypatch, failure):
    from cyrenza.auth.middleware import AuthContext
    from cyrenza.config import get_settings
    from cyrenza.routers import connectors

    cc, case = consent_case, consent_case.case
    settings = get_settings()
    monkeypatch.setattr(settings, "assistant_mailbox_address", "assistant@cyrenza.example")
    monkeypatch.setattr(settings, "platform_operator_emails", "test@cyrenza.com")
    async with case.factory() as db:
        tenant = await db.get(TenantRow, case.actor.tenant_id)
        if failure != "customer_admin":
            tenant.settings = {**tenant.settings, "identity_boundary": "platform_workforce"}
        if failure != "existing_personal":
            await db.delete(await db.get(ConnectorConfigRow, "mail-connection"))
        await db.commit()
    actor = AuthContext(user_id=case.actor.user_id, tenant_id=case.actor.tenant_id,
        email="test@cyrenza.com", role="admin", principal_type="platform_operator")
    async with case.factory() as db:
        if failure == "customer_admin":
            with pytest.raises(HTTPException) as denied:
                await connectors.oauth_authorize(case.state.provider, workspace_id=None, response="json",
                    purpose="assistant_mailbox", deliver_to_requester=True, auth=actor, session=db)
            assert denied.value.status_code == 403 and not cc.saved
            return
        response = await connectors.oauth_authorize(case.state.provider, workspace_id=None, response="json",
            purpose="assistant_mailbox", deliver_to_requester=True, auth=actor, session=db)
    params = parse_qs(urlsplit(response["authorize_url"]).query)
    assert cc.send_scope in params["scope"][0].split()
    context = json.loads(next(iter(cc.saved.values())))
    assert context["service_mailbox"] == settings.assistant_mailbox_address
    if failure == "operator_removed":
        monkeypatch.setattr(settings, "platform_operator_emails", "")
    case.state.mailbox = "wrong@cyrenza.example" if failure == "wrong_mailbox" else settings.assistant_mailbox_address
    if failure:
        with pytest.raises(HTTPException) as denied:
            await cc.finish(params["state"][0])
        assert denied.value.status_code in {403, 409} and not cc.encrypted
    else:
        result = await cc.finish(params["state"][0])
        assert result.status_code == 200
        body = json.loads(result.body)
        assert body["status"] == "authorized_not_activated"
        assert not settings.assistant_mailbox_connector_id
        async with case.factory() as db:
            row = await db.get(ConnectorConfigRow, body["connector_id"])
            assert row.created_by == actor.user_id and row.config["assistant_service_mailbox"] is True
            assert row.config["assistant_mailbox_address"] == settings.assistant_mailbox_address
            assert row.config["assistant_mailbox_account_id"] == "mailbox-one"
            row.config = {**row.config, "assistant_notifications": {"status": "active", "subscription_id": "preserved-subscription"}}
            await db.commit()
        monkeypatch.setattr("cyrenza.connectors.crypto.decrypt_credentials", lambda *args, **kwargs:
            {"assistant_notification_secret": "preserved-encrypted-client-state"})
        async with case.factory() as db:
            response = await connectors.oauth_authorize(case.state.provider, workspace_id=None, response="json",
                purpose="assistant_mailbox", deliver_to_requester=True, auth=actor, session=db)
        repeated = parse_qs(urlsplit(response["authorize_url"]).query)
        assert (await cc.finish(repeated["state"][0])).status_code == 200
        assert cc.encrypted[-1]["assistant_notification_secret"] == "preserved-encrypted-client-state"
        async with case.factory() as db:
            row = await db.get(ConnectorConfigRow, body["connector_id"])
            assert row.config["assistant_notifications"]["status"] == "active"


async def test_professional_does_not_grant_send_when_company_sends(consent_case, monkeypatch):
    from cyrenza.config import get_settings

    cc = consent_case
    monkeypatch.setattr(get_settings(), "assistant_mailbox_connector_id", "approved-company-connection")
    params = await cc.start(delivery=True)
    assert cc.send_scope not in params["scope"][0].split()
    cc.tokens["scope"] = cc.read_scope
    assert (await cc.finish(params["state"][0])).status_code == 302
    async with cc.case.factory() as db:
        row = await db.get(ConnectorConfigRow, "mail-connection")
        assert row.config["assistant_requester_delivery_enabled"] is False
