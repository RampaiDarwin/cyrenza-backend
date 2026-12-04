"""Encrypted mail-token rotation; provider exchange/profile are controlled."""
from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException

from cyrenza.config import get_settings
from cyrenza.connectors.base import ConnectorContext
from cyrenza.connectors.crypto import decrypt_credentials, encrypt_credentials
from cyrenza.connectors.email.channel import MailChannel
from cyrenza.connectors.oauth import _token_response
from cyrenza.connectors.runtime_credentials import get_decrypted_credentials
from cyrenza.exceptions import ConnectorError
from cyrenza.models import ConnectorConfigRow, TenantRow
from tests.test_email_instructions import mail_case  # noqa: F401
from tests.test_email_instructions_postgres import postgres_mail_case  # noqa: F401
from tests.test_instruction_native_work import native_instruction_store  # noqa: F401
from tests.test_stream_execution_postgres import isolated_stream_database  # noqa: F401


async def _configure(case, monkeypatch):
    key = Fernet.generate_key().decode()
    monkeypatch.setattr(get_settings(), "connector_encryption_key", key)
    monkeypatch.setattr("cyrenza.connectors.email.channel.get_decrypted_credentials", get_decrypted_credentials)
    scopes = ("https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/gmail.send"
        if case.state.provider == "gmail" else "Mail.Read Mail.Send")
    credentials = {"access_token": "expired-controlled-access", "refresh_token": "original-controlled-refresh",
        "scope": scopes, "expires_at": time.time() - 30}
    refresh = AsyncMock(return_value={"access_token": "renewed-controlled-access",
        "refresh_token": "renewed-controlled-refresh", "scope": scopes, "expires_at": time.time() + 3600})
    monkeypatch.setattr("cyrenza.connectors.oauth.refresh_access_token", refresh)
    async with case.factory() as db:
        row = await db.get(ConnectorConfigRow, "mail-connection")
        row.credentials_encrypted, row.dek_wrapped, row.key_version = encrypt_credentials(credentials, key)
        workspace = row.workspace_id
        await db.commit()

    def channel(db):
        return MailChannel(case.state.provider, ConnectorContext(tenant_id=case.actor.tenant_id,
            user_id=case.actor.user_id, workspace_id=workspace, db=db, redis=None, connector_id="mail-connection", encryption_key=key))

    return SimpleNamespace(case=case, key=key, credentials=credentials, refresh=refresh, channel=channel)


@pytest.fixture
async def token_case(mail_case, monkeypatch):  # noqa: F811
    return await _configure(mail_case, monkeypatch)


@pytest.mark.asyncio
async def test_expiry_refreshes_and_encrypts_rotated_token_once(token_case):
    tc = token_case
    async with tc.case.factory() as db:
        assert await tc.channel(db)._credentials() == "renewed-controlled-access"
        assert await tc.channel(db)._credentials(sending=True) == "renewed-controlled-access"
        row = await db.get(ConnectorConfigRow, "mail-connection")
        assert "renewed-controlled" not in row.credentials_encrypted
        saved = decrypt_credentials(row.credentials_encrypted, tc.key, dek_wrapped=row.dek_wrapped, key_version=row.key_version)
        assert saved["refresh_token"] == "renewed-controlled-refresh" and saved["expires_at"] > time.time()
    tc.refresh.assert_awaited_once()
    assert not tc.case.state.posts  # Rotation itself is not a send.


@pytest.mark.asyncio
async def test_refresh_without_new_scope_or_refresh_token_preserves_original_grant(token_case):
    tc = token_case
    tc.refresh.return_value = {"access_token": "renewed-controlled-access", "expires_at": time.time() + 3600}
    async with tc.case.factory() as db:
        await tc.channel(db)._credentials()
        row = await db.get(ConnectorConfigRow, "mail-connection")
        saved = decrypt_credentials(row.credentials_encrypted, tc.key, dek_wrapped=row.dek_wrapped, key_version=row.key_version)
        assert saved["scope"] == tc.credentials["scope"] and saved["refresh_token"] == tc.credentials["refresh_token"]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["revoked", "rejected", "outage", "wrong_mailbox", "missing_lifetime", "short_lifetime", "missing_read"])
async def test_unverifiable_refresh_neither_sends_nor_replaces_saved_credentials(token_case, failure):
    tc = token_case
    if failure == "revoked":
        async with tc.case.factory() as db:
            (await db.get(TenantRow, tc.case.actor.tenant_id)).settings = {}
            await db.commit()
    elif failure in {"rejected", "outage"}:
        tc.refresh.side_effect = ConnectorError("Controlled failure", code="oauth_reauthorize" if failure == "rejected" else "oauth_temporarily_unavailable")
    elif failure == "wrong_mailbox":
        tc.case.state.mailbox = "wrong@outside.test"
    elif failure == "missing_lifetime":
        tc.refresh.return_value.pop("expires_at")
    elif failure == "short_lifetime":
        tc.refresh.return_value["expires_at"] = time.time() + 1
    else:
        tc.refresh.return_value["scope"] = "unrelated"
    async with tc.case.factory() as db:
        previous = (await db.get(ConnectorConfigRow, "mail-connection")).credentials_encrypted
        with pytest.raises(HTTPException) as error:
            await tc.channel(db)._credentials()
        assert error.value.status_code in {403, 503}
        assert (await db.get(ConnectorConfigRow, "mail-connection", populate_existing=True)).credentials_encrypted == previous
    assert not tc.case.state.posts
    if failure == "revoked":
        tc.refresh.assert_not_awaited()


@pytest.mark.asyncio
async def test_reduced_send_grant_is_persisted_and_prevents_send(token_case):
    tc = token_case
    tc.refresh.return_value["scope"] = "https://www.googleapis.com/auth/gmail.readonly" if tc.case.state.provider == "gmail" else "Mail.Read"
    async with tc.case.factory() as db:
        with pytest.raises(HTTPException) as denied:
            await tc.channel(db)._credentials(sending=True)
        assert denied.value.status_code == 403
        row = await db.get(ConnectorConfigRow, "mail-connection")
        saved = decrypt_credentials(row.credentials_encrypted, tc.key, dek_wrapped=row.dek_wrapped, key_version=row.key_version)
        assert saved["scope"] == tc.refresh.return_value["scope"]
    assert not tc.case.state.posts


@pytest.mark.parametrize("duration", [None, 0, -1, True, "3600", 604801])
def test_invalid_provider_lifetime_is_not_invented(duration):
    with pytest.raises(ConnectorError):
        _token_response({"access_token": "controlled", "expires_in": duration})


def test_provider_relative_lifetime_is_stamped_at_receipt():
    before = time.time()
    value = _token_response({"access_token": "controlled", "expires_in": 3600, "expires_at": 0})
    assert before + 3600 <= value["expires_at"] <= time.time() + 3600


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [200, 400, 500])
async def test_real_refresh_transport_stamps_expiry_and_does_not_log_response_secrets(monkeypatch, capsys, status):
    from urllib.parse import parse_qs

    import httpx

    from cyrenza.connectors.oauth import refresh_access_token

    original_client, calls = httpx.AsyncClient, []

    async def handler(request):
        calls.append(request)
        return httpx.Response(status, json={"access_token": "new-controlled-access", "refresh_token": "controlled-sensitive-refresh",
            "expires_in": 3600} if status == 200 else {"error": "controlled-sensitive-refresh"})

    monkeypatch.setattr("cyrenza.connectors.oauth.httpx.AsyncClient",
        lambda **kwargs: original_client(transport=httpx.MockTransport(handler), **kwargs))
    if status == 200:
        result = await refresh_access_token("old-controlled-refresh", "https://oauth2.googleapis.com/token", "controlled-client", "controlled-secret")
        assert result["expires_at"] > time.time() + 3500
    else:
        with pytest.raises(ConnectorError) as error:
            await refresh_access_token("old-controlled-refresh", "https://oauth2.googleapis.com/token", "controlled-client", "controlled-secret")
        assert error.value.code == ("oauth_reauthorize" if status == 400 else "oauth_temporarily_unavailable")
    assert parse_qs(calls[0].content.decode())["grant_type"] == ["refresh_token"]
    captured = capsys.readouterr()
    assert "controlled-sensitive-refresh" not in captured.out + captured.err


@pytest.mark.asyncio
@pytest.mark.real_db
async def test_concurrent_token_rotation_is_serialized_by_the_existing_connection_row(postgres_mail_case, monkeypatch):  # noqa: F811
    tc = await _configure(postgres_mail_case, monkeypatch)
    entered, release = asyncio.Event(), asyncio.Event()
    updated = dict(tc.refresh.return_value)

    async def held(*args):
        entered.set()
        await release.wait()
        return updated

    tc.refresh.side_effect = held

    async def read():
        async with tc.case.factory() as db:
            result = await tc.channel(db)._credentials()
            await db.commit()
            return result

    first = asyncio.create_task(read())
    second = None
    try:
        await asyncio.wait_for(entered.wait(), 10)
        second = asyncio.create_task(read())
        await asyncio.sleep(0)
    finally:
        release.set()
    results = await asyncio.wait_for(asyncio.gather(first, second), 10)
    assert results == ["renewed-controlled-access"] * 2
    tc.refresh.assert_awaited_once()
