"""Provider mail delivery, not another Assistant, workflow or customer store.

Only operational cursors and provider IDs enter the workforce connector/log.
Notifications are authenticated and committed before acknowledgement. Customer
admission independently proves the member's own Sent message. Restart replays
transport IDs into that same idempotent admission, never a new production job.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import json
import re
import secrets
import time
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import quote, unquote, urlsplit

import httpx
import jwt
from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from cyrenza.assistant.mailbox import company_mailbox, load_company_mailbox, receive_company_message
from cyrenza.config import get_settings
from cyrenza.models import ConnectorSyncLogRow
from cyrenza.pipeline.stream_execution import StreamOwnershipLostError, owned_stream_session

GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
GRAPH = "https://graph.microsoft.com/v1.0"
_google_keys: tuple[float, dict] = (0, {})
_key_lock = asyncio.Lock()
_drain_task: asyncio.Task | None = None


async def verify_google_push(authorization: str):
    """A separate, fixed Google trust root; never a Cyrenza user JWT."""
    global _google_keys
    settings = get_settings()
    if not settings.assistant_mail_google_push_audience or not settings.assistant_mail_google_push_service_account:
        raise HTTPException(404, "Google mail notifications are not configured")
    if not authorization.startswith("Bearer ") or len(authorization) > 12000:
        raise HTTPException(401, "Google notification authentication required")
    token = authorization[7:]
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
            raise jwt.InvalidTokenError("Unsupported signature")
        async with _key_lock:
            if _google_keys[0] <= time.monotonic():
                try:
                    async with httpx.AsyncClient(timeout=5, follow_redirects=False) as client:
                        async with client.stream("GET", "https://www.googleapis.com/oauth2/v3/certs") as response:
                            response.raise_for_status()
                            payload = bytearray()
                            async for chunk in response.aiter_bytes():
                                if len(payload) + len(chunk) > 65536:
                                    raise ValueError("Oversize signing keys")
                                payload.extend(chunk)
                    keys = json.loads(payload)
                    if not isinstance(keys, dict) or not isinstance(keys.get("keys"), list):
                        raise ValueError("Unavailable signing keys")
                    _google_keys = (time.monotonic() + 300, keys)
                except (httpx.HTTPError, ValueError) as exc:
                    raise HTTPException(503, "Google notification verification is unavailable") from exc
            key = next((item for item in _google_keys[1]["keys"] if item.get("kid") == header["kid"]), None)
        if not key:
            raise jwt.InvalidTokenError("Unknown signing key")
        claims = jwt.decode(token, jwt.PyJWK.from_dict(key).key, algorithms=["RS256"],
            audience=settings.assistant_mail_google_push_audience,
            issuer=["https://accounts.google.com", "accounts.google.com"],
            options={"require": ["exp", "iat", "sub", "email", "email_verified"]})
        if (claims["email"] != settings.assistant_mail_google_push_service_account
                or claims["email_verified"] is not True or not claims["sub"]
                or claims["iat"] < time.time() - 3660):
            raise jwt.InvalidTokenError("Wrong push identity")
    except (jwt.PyJWTError, ValueError, TypeError, KeyError) as exc:
        raise HTTPException(401, "Invalid Google notification identity") from exc


def _state(row):
    state = (row.config or {}).get("assistant_notifications")
    return state if isinstance(state, dict) else {}


def _save_state(row, state):
    row.config = {**(row.config or {}), "assistant_notifications": state}


async def _enqueue(session, row, kind, value):
    identifier = str(uuid.uuid5(uuid.NAMESPACE_URL, f"cyrenza-mail:{row.id}:{kind}:{value}"))
    if await session.get(ConnectorSyncLogRow, identifier) is None:
        try:
            async with session.begin_nested():
                session.add(ConnectorSyncLogRow(id=identifier, connector_id=row.id, tenant_id=row.tenant_id,
                    status="mail_pending", started_at=datetime.now(UTC),
                    metadata_={"trigger": "assistant_mail", "kind": kind, "reference": value}))
                await session.flush()
        except IntegrityError:
            pass  # The other callback committed this exact provider receipt.
    return identifier


async def accept_google_notification(body, *, session_factory=None):
    settings = get_settings()
    if not isinstance(body, dict) or body.get("subscription") != settings.assistant_mail_google_subscription or not settings.assistant_mail_google_subscription:
        raise HTTPException(403, "Unexpected Google subscription")
    try:
        message = body["message"]
        encoded = message["data"]
        if not isinstance(encoded, str) or len(encoded) > 8000:
            raise ValueError("Invalid notification")
        payload = json.loads(base64.b64decode(encoded, validate=True))
        history = payload["historyId"]
        if type(history) is int:
            history = str(history)
        if not isinstance(history, str) or not re.fullmatch(r"[0-9]{1,30}", history):
            raise ValueError("Invalid history")
        if payload["emailAddress"].casefold() != settings.assistant_mailbox_address.casefold():
            raise HTTPException(403, "Unexpected notification mailbox")
    except (KeyError, TypeError, ValueError, binascii.Error, AttributeError) as exc:
        raise HTTPException(422, "Invalid Google mail notification") from exc
    async with company_mailbox(session_factory=session_factory, provider="gmail", verify=False) as (mail, _, row):
        if _state(row).get("status") not in {"registering", "active"}:
            raise HTTPException(409, "Google mail notifications are not active")
        await _enqueue(mail.ctx.db, row, "history", history)
        await mail.ctx.db.commit()


async def accept_outlook_notification(body, *, session_factory=None):
    items = body.get("value") if isinstance(body, dict) else None
    if not isinstance(items, list) or not 1 <= len(items) <= 100:
        raise HTTPException(422, "Invalid Outlook mail notification")
    async with company_mailbox(session_factory=session_factory, provider="outlook", verify=False) as (mail, _, row):
        state = _state(row)
        if state.get("status") not in {"registering", "active"}:
            raise HTTPException(409, "Outlook mail notifications are not active")
        from cyrenza.connectors.runtime_credentials import get_decrypted_credentials

        credentials = await get_decrypted_credentials(mail.ctx, "outlook")
        secret = credentials.get("assistant_notification_secret")
        if not isinstance(secret, str) or len(secret) < 32:
            raise HTTPException(403, "Outlook notification authority is unavailable")
        references = []
        for item in items:
            if (not isinstance(item, dict) or not isinstance(item.get("clientState"), str)
                    or not secrets.compare_digest(item["clientState"], secret)
                    or item.get("subscriptionId") != state.get("subscription_id")
                    or not state.get("subscription_id")):
                raise HTTPException(403, "Invalid Outlook notification authority")
            if item.get("lifecycleEvent") in {"missed", "subscriptionRemoved", "reauthorizationRequired"}:
                expiry = item.get("subscriptionExpirationDateTime")
                if not isinstance(expiry, str) or len(expiry) > 80:
                    raise HTTPException(422, "Invalid Outlook lifecycle reference")
                references.append(("lifecycle", json.dumps({"event": item["lifecycleEvent"], "expiry": expiry}, sort_keys=True)))
                continue
            resource = item.get("resourceData")
            if item.get("changeType") != "created" or not isinstance(resource, dict) or resource.get("@odata.type") != "#Microsoft.Graph.Message":
                raise HTTPException(422, "Unexpected Outlook notification resource")
            reference = resource.get("id")
            if not isinstance(reference, str) or not reference or len(reference) > 1500 or any(ord(c) < 32 for c in reference):
                raise HTTPException(422, "Invalid Outlook message reference")
            references.append(("message", reference))
        for kind, value in references:
            await _enqueue(mail.ctx.db, row, kind, value)
        await mail.ctx.db.commit()


async def outlook_validation(token, *, session_factory=None):
    if not token or len(token) > 2048 or any(ord(char) < 32 for char in token):
        raise HTTPException(422, "Invalid subscription validation token")
    async with company_mailbox(session_factory=session_factory, provider="outlook", verify=False) as (_, _, row):
        if _state(row).get("status") not in {"registering", "active"}:
            raise HTTPException(409, "No pending Outlook subscription")
    return token


async def _provider(mail, method, url, *, body=None, params=None):
    """Fixed provider operations; timeout/unknown mutation is never success."""
    token = await mail._credentials()
    headers = {"Authorization": f"Bearer {token}", "Prefer": 'IdType="ImmutableId"'}
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
            async with client.stream(method, url, json=body, params=params, headers=headers) as response:
                if response.status_code not in {200, 201, 202, 204}:
                    raise HTTPException(403 if response.status_code in {401, 403} else 410 if response.status_code in {404, 410} else 503,
                        "The mail provider could not confirm the operation")
                payload = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(payload) + len(chunk) > 2_000_000:
                        raise HTTPException(413, "Mail change page exceeds the processing limit")
                    payload.extend(chunk)
        result = json.loads(payload) if payload else {}
        if not isinstance(result, dict):
            raise ValueError("Invalid response")
        return result
    except (httpx.HTTPError, ValueError, RecursionError) as exc:
        raise HTTPException(503, "Mail provider outcome could not be confirmed") from exc


def _base_url():
    base = get_settings().assistant_mail_notification_base_url.rstrip("/")
    url = urlsplit(base)
    if url.scheme != "https" or not url.hostname or url.username or url.password or url.query or url.fragment or url.path not in {"", "/"}:
        raise HTTPException(422, "An approved HTTPS notification origin is required")
    return base


def _expiry(raw):
    try:
        expiry = datetime.fromtimestamp(int(raw) / 1000, UTC) if str(raw).isdigit() else datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if expiry.tzinfo is None or not datetime.now(UTC) < expiry < datetime.now(UTC) + timedelta(days=8):
            raise ValueError("Invalid lifetime")
        return expiry.isoformat()
    except (ValueError, TypeError, OverflowError) as exc:
        raise HTTPException(503, "The provider did not confirm a valid notification lifetime") from exc


async def configure_notifications(*, session_factory=None, renew=False, reconcile=False, deactivate=False):
    """Called explicitly by an operator to activate; maintenance only renews.

    Intent is committed before Graph's validation callback. Unknown create
    outcomes require reconciliation, not automatic duplicate subscriptions.
    """
    async with company_mailbox(session_factory=session_factory, verify=False) as (_, _, row):
        tenant_id, connector_id = row.tenant_id, row.id
        factory = session_factory
    if factory is None:
        from cyrenza.db import get_platform_session_factory

        factory = get_platform_session_factory()
    async with owned_stream_session(factory=factory, tenant_id=tenant_id, stream_id=f"mail-transport:{connector_id}") as session:
        mail, identity, row = await load_company_mailbox(session)
        state = _state(row)
        if renew and state.get("status") != "active":
            raise HTTPException(409, "Only a confirmed active subscription can be renewed")
        if deactivate:
            _save_state(row, {**state, "status": "disabled"})
            await session.commit()  # Local intake stops even if provider stop fails.
            if mail.provider == "gmail":
                await _provider(mail, "POST", GMAIL + "/stop")
            elif state.get("subscription_id"):
                try:
                    await _provider(mail, "DELETE", GRAPH + "/subscriptions/" + quote(state["subscription_id"], safe=""))
                except HTTPException as exc:
                    if exc.status_code != 410:
                        raise
            elif state:
                raise HTTPException(409, "An unknown Outlook registration must be reconciled before stopping or replacing it")
            _save_state(row, {**_state(row), "provider_stopped": True})
            await session.commit()
            return {"provider": mail.provider, "address": identity.address, "status": "disabled"}
        if not renew and not reconcile and state and (state.get("status") != "disabled" or state.get("provider_stopped") is not True):
            raise HTTPException(409, "A recorded subscription already exists; reconcile it before registration")
        base = _base_url()
        if reconcile and mail.provider == "outlook":
            from cyrenza.connectors.runtime_credentials import get_decrypted_credentials

            credentials = await get_decrypted_credentials(mail.ctx, "outlook")
            secret = credentials.get("assistant_notification_secret")
            registration = state.get("registration_id")
            if not isinstance(registration, str) or not re.fullmatch(r"[0-9a-f]{32}", registration) or not isinstance(secret, str):
                raise HTTPException(409, "The original registration reference is unavailable; no subscription was guessed")
            result = await _provider(mail, "GET", GRAPH + "/subscriptions")
            if result.get("@odata.nextLink"):
                raise HTTPException(409, "Subscription inventory is incomplete; operator reconciliation is required")
            # Graph intentionally redacts clientState in list responses. A
            # private random registration reference persisted BEFORE creation
            # identifies the intent; it is not notification authentication.
            # The provider confirms app, creator, resource and exact endpoints.
            expected_url = base + "/v1/email/notifications/outlook?registration=" + registration
            matches = [item for item in result.get("value", []) if isinstance(item, dict)
                and item.get("applicationId") == get_settings().microsoft_oauth_client_id
                and item.get("creatorId") == identity.account_id
                and item.get("notificationUrl") == expected_url and item.get("lifecycleNotificationUrl") == expected_url
                and str(item.get("resource", "")).lstrip("/").lower() == "me/mailfolders('inbox')/messages"]
            if len(matches) != 1:
                raise HTTPException(409, "A single matching provider subscription could not be confirmed; no new one was created")
            confirmed = matches[0]
            if not isinstance(confirmed.get("id"), str) or not confirmed["id"]:
                raise HTTPException(503, "The provider subscription identity is unavailable")
            state = {**state, "status": "active", "subscription_id": confirmed["id"],
                "expires_at": _expiry(confirmed.get("expirationDateTime")), "reason": None,
                "started_at": state.get("started_at") or datetime.now(UTC).isoformat(),
                "renew_at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat()}
            if _state(row).get("reason") == "mail_authority_or_history_gap":
                state["delta_url"] = None  # Explicit reconciliation replays the saved activation interval, not a silent skip.
            _save_state(row, state)
            await session.commit()
            return {"provider": mail.provider, "address": identity.address, "status": "active", "expires_at": state["expires_at"]}
        if mail.provider == "gmail":
            settings = get_settings()
            if (not re.fullmatch(r"projects/[^/]+/topics/[^/]+", settings.assistant_mail_google_topic)
                    or not re.fullmatch(r"projects/[^/]+/subscriptions/[^/]+", settings.assistant_mail_google_subscription)
                    or not settings.assistant_mail_google_push_service_account
                    or settings.assistant_mail_google_push_audience != base + "/v1/email/notifications/gmail"):
                raise HTTPException(422, "The approved Gmail topic, subscription and push identity must be configured")
            data = {"topicName": settings.assistant_mail_google_topic, "labelIds": ["INBOX"], "labelFilterBehavior": "INCLUDE"}
            url, method = GMAIL + "/watch", "POST"
        else:
            if renew:
                url, method = GRAPH + "/subscriptions/" + quote(state["subscription_id"], safe=""), "PATCH"
                data = {"expirationDateTime": (datetime.now(UTC) + timedelta(days=2)).isoformat()}
            else:
                from cyrenza.connectors.crypto import encrypt_credentials
                from cyrenza.connectors.runtime_credentials import get_decrypted_credentials

                credentials = await get_decrypted_credentials(mail.ctx, "outlook")
                secret = secrets.token_urlsafe(48)
                registration = uuid.uuid4().hex
                state = {**state, "registration_id": registration}
                credentials = {**credentials, "assistant_notification_secret": secret}
                row.credentials_encrypted, row.dek_wrapped, row.key_version = encrypt_credentials(credentials, mail.ctx.encryption_key)
                notification_url = base + "/v1/email/notifications/outlook?registration=" + registration
                data = {"changeType": "created", "notificationUrl": notification_url,
                    "lifecycleNotificationUrl": notification_url, "resource": "me/mailFolders('inbox')/messages",
                    "expirationDateTime": (datetime.now(UTC) + timedelta(days=2)).isoformat(), "clientState": secret}
                url, method = GRAPH + "/subscriptions", "POST"
        state = {**state, "status": "active" if renew else "registering", "last_attempt": datetime.now(UTC).isoformat(),
            "started_at": state.get("started_at") or datetime.now(UTC).isoformat()}
        _save_state(row, state)
        await session.commit()
        try:
            result = await _provider(mail, method, url, body=data)
            expiry = _expiry(result.get("expiration") if mail.provider == "gmail" else result.get("expirationDateTime"))
            if mail.provider == "gmail":
                cursor = str(result.get("historyId") or "")
                if not re.fullmatch(r"[0-9]{1,30}", cursor):
                    raise HTTPException(503, "Gmail did not confirm a history cursor")
                state = {**state, "cursor": state.get("cursor") or cursor}
            else:
                identifier = result.get("id")
                if not isinstance(identifier, str) or not identifier or (renew and identifier != state.get("subscription_id")):
                    raise HTTPException(503, "Outlook did not confirm the subscription identity")
                state = {**state, "subscription_id": identifier}
            if reconcile and mail.provider == "gmail":
                # Re-watch is idempotent, but its new baseline cannot erase
                # mail received since the saved activation intent. Capture
                # that interval before consuming changes after this baseline.
                state = {**state, "cursor": cursor, "page_token": None, "scan_pending": True, "scan_page": None}
            state = {**state, "status": "active", "reason": None, "expires_at": expiry, "renew_at": (datetime.now(UTC) + timedelta(hours=20)).isoformat()}
        except HTTPException as exc:
            # Preserve the cursor, secret and intent for operator reconciliation.
            _save_state(row, {**state, "status": "active" if renew and exc.status_code == 503 else "attention",
                "renew_at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(), "reason": "registration_outcome_unconfirmed"})
            await session.commit()
            raise
        _save_state(row, state)
        await session.commit()
        return {"provider": mail.provider, "address": identity.address, "status": "active", "expires_at": expiry}


def _graph_delta_url(url, identity):
    parsed = urlsplit(url)
    path = unquote(parsed.path)
    if (parsed.scheme != "https" or parsed.netloc != "graph.microsoft.com" or parsed.fragment
            or any(char in url for char in ("\\", "\r", "\n", "\t"))
            or any(part in {".", ".."} for part in path.split("/"))
            or not path.endswith("/messages/delta") or not path.startswith(("/v1.0/me/mailFolders", f"/v1.0/users/{identity.account_id}/mailFolders"))):
        raise HTTPException(422, "Invalid provider continuation reference")
    return url


async def _drain_changes(mail, identity, row):
    """Commit each page's message IDs and cursor together, never skip a gap."""
    state = _state(row)
    params: dict | None
    if mail.provider == "gmail":
        if state.get("scan_pending"):
            scan_params = {"q": "in:inbox after:" + str(int(datetime.fromisoformat(state["started_at"]).timestamp())), "maxResults": 100}
            if state.get("scan_page"):
                scan_params["pageToken"] = state["scan_page"]
            listing = await _provider(mail, "GET", GMAIL + "/messages", params=scan_params)
            messages = listing.get("messages", [])
            if not isinstance(messages, list) or len(messages) > 100:
                raise HTTPException(503, "Invalid Gmail reconciliation page")
            for item in messages:
                if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not 0 < len(item["id"]) <= 1500:
                    raise HTTPException(503, "Invalid Gmail reconciliation reference")
                await _enqueue(mail.ctx.db, row, "message", item["id"])
            _save_state(row, {**state, "scan_pending": bool(listing.get("nextPageToken")), "scan_page": listing.get("nextPageToken")})
            await mail.ctx.db.commit()
            return True
        if not state.get("cursor"):
            raise HTTPException(410, "Gmail history baseline is unavailable")
        params = {"startHistoryId": state["cursor"], "historyTypes": "messageAdded", "maxResults": 100}
        if state.get("page_token"):
            params["pageToken"] = state["page_token"]
        page = await _provider(mail, "GET", GMAIL + "/history", params=params)
        history = page.get("history", [])
        if not isinstance(history, list):
            raise HTTPException(503, "Invalid Gmail history page")
        references = [item["message"]["id"] for record in history for item in record.get("messagesAdded", [])]
        next_page = page.get("nextPageToken")
        cursor = str(page.get("historyId") or "")
        if not re.fullmatch(r"[0-9]{1,30}", cursor):
            raise HTTPException(503, "Invalid Gmail continuation cursor")
        state = {**state, "page_token": next_page}
        if not next_page:
            state["cursor"] = cursor
    else:
        url = state.get("delta_url") or GRAPH + "/me/mailFolders/inbox/messages/delta"
        params = None if state.get("delta_url") else {"$select": "id,receivedDateTime", "$filter": "receivedDateTime ge " + state["started_at"], "$top": 100}
        page = await _provider(mail, "GET", _graph_delta_url(url, identity), params=params)
        values = page.get("value")
        if not isinstance(values, list):
            raise HTTPException(503, "Invalid Outlook change page")
        references = [item["id"] for item in values if "@removed" not in item]
        next_page = page.get("@odata.nextLink")
        continuation = next_page or page.get("@odata.deltaLink")
        if not isinstance(continuation, str):
            raise HTTPException(503, "Outlook change cursor is unavailable")
        state = {**state, "delta_url": _graph_delta_url(continuation, identity)}
    if len(references) > 2000 or any(not isinstance(item, str) or not item or len(item) > 1500 for item in references):
        raise HTTPException(503, "Invalid provider message page")
    for reference in set(references):
        await _enqueue(mail.ctx.db, row, "message", reference)
    _save_state(row, state)
    await mail.ctx.db.commit()
    return bool(next_page)


async def drain_mail_notifications(*, registry=None, platform_factory=None, customer_factory=None,
        identity_factory=None, redis_factory=None, batch_limit=20):
    """Startup/maintenance recovery of this explicitly installed mail transport."""
    if not get_settings().email_channel_enabled or not get_settings().assistant_mailbox_connector_id:
        return 0
    from cyrenza.agents.registry import get_registry
    from cyrenza.db import (
        get_identity_session_factory,
        get_platform_session_factory,
        get_redis,
        get_worker_session_factory,
    )

    factory = platform_factory or get_platform_session_factory()
    registry = registry or get_registry()
    async with company_mailbox(session_factory=factory, verify=False) as (_, _, row):
        tenant_id, connector_id, state = row.tenant_id, row.id, _state(row)
    if state.get("status") != "active":
        return 0
    if state.get("renew_at", "") <= datetime.now(UTC).isoformat():
        await configure_notifications(session_factory=factory, renew=True)
    try:
        async with owned_stream_session(factory=factory, tenant_id=tenant_id, stream_id=f"mail-transport:{connector_id}") as session:
            mail, identity, row = await load_company_mailbox(session)
            if _state(row).get("status") != "active":
                return 0
            lifecycle = (await session.scalars(select(ConnectorSyncLogRow).where(
                ConnectorSyncLogRow.connector_id == connector_id, ConnectorSyncLogRow.status == "mail_pending",
                ConnectorSyncLogRow.metadata_["kind"].as_string() == "lifecycle",
            ).order_by(ConnectorSyncLogRow.started_at).limit(100))).all()
            events = {json.loads(item.metadata_["reference"])["event"] for item in lifecycle}
            if "subscriptionRemoved" in events:
                _save_state(row, {**_state(row), "status": "attention", "reason": "provider_subscription_removed"})
                for item in lifecycle:
                    item.status, item.completed_at = "mail_attention", datetime.now(UTC)
                await session.commit()
                return 0
            if "reauthorizationRequired" in events:
                # PATCH renews and reauthorizes in one provider operation. Do
                # not combine it with a second /reauthorize request.
                state = _state(row)
                renewed = await _provider(mail, "PATCH", GRAPH + "/subscriptions/" + quote(state["subscription_id"], safe=""),
                    body={"expirationDateTime": (datetime.now(UTC) + timedelta(days=2)).isoformat()})
                if renewed.get("id") != state["subscription_id"]:
                    raise HTTPException(503, "Outlook renewal identity could not be confirmed")
                _save_state(row, {**state, "expires_at": _expiry(renewed.get("expirationDateTime")),
                    "renew_at": (datetime.now(UTC) + timedelta(hours=20)).isoformat()})
            for item in lifecycle:
                item.status, item.completed_at = "mail_completed", datetime.now(UTC)
            await session.commit()
            try:
                # Notification-independent replay closes missed-delivery gaps;
                # only the explicitly activated mailbox/provider cursor is read.
                for _ in range(10):
                    if not await _drain_changes(mail, identity, row):
                        break
            except HTTPException as exc:
                if exc.status_code in {403, 410, 422}:
                    _save_state(row, {**_state(row), "status": "attention", "reason": "mail_authority_or_history_gap"})
                    await session.commit()
                raise
            pending = (await session.scalars(select(ConnectorSyncLogRow).where(
                ConnectorSyncLogRow.connector_id == connector_id, ConnectorSyncLogRow.status == "mail_pending",
                or_(ConnectorSyncLogRow.metadata_["retry_at"].as_string().is_(None),
                    ConnectorSyncLogRow.metadata_["retry_at"].as_string() <= datetime.now(UTC).isoformat()),
            ).order_by(ConnectorSyncLogRow.started_at).limit(batch_limit))).all()
            message_ids = []
            for receipt in pending:
                metadata = receipt.metadata_ or {}
                if metadata.get("trigger") != "assistant_mail":
                    continue
                if metadata.get("kind") != "message":
                    receipt.status, receipt.completed_at = "mail_completed", datetime.now(UTC)
                else:
                    message_ids.append((receipt.id, metadata["reference"]))
            await session.commit()
        # No long-held workforce connection while the customer's work runs.
        # Per-message admission owns its existing production/delivery lock.
        count = 0
        for identifier, reference in message_ids:
            try:
                outcome = await receive_company_message(message_id=reference, registry=registry,
                    customer_factory=customer_factory or get_worker_session_factory(),
                    identity_factory=identity_factory or get_identity_session_factory(), platform_factory=factory,
                    redis_factory=redis_factory or get_redis)
            except HTTPException as exc:
                if exc.status_code in {429, 503}:
                    async with factory() as writer:
                        receipt = await writer.get(ConnectorSyncLogRow, identifier, populate_existing=True)
                        if receipt is not None:
                            started = receipt.started_at.replace(tzinfo=UTC) if receipt.started_at.tzinfo is None else receipt.started_at
                            if started < datetime.now(UTC) - timedelta(hours=24):
                                receipt.status, receipt.completed_at = "mail_attention", datetime.now(UTC)
                            receipt.metadata_ = {**receipt.metadata_, "reason": "provider_verification_unavailable",
                                "retry_at": (datetime.now(UTC) + timedelta(minutes=1)).isoformat()}
                            await writer.commit()
                    continue
                outcome = {"state": "attention", "reason": "message_not_authorized_or_usable"}
            async with factory() as writer:
                receipt = await writer.get(ConnectorSyncLogRow, identifier, populate_existing=True)
                if receipt is not None:
                    if outcome["state"] == "retry":
                        started = receipt.started_at.replace(tzinfo=UTC) if receipt.started_at.tzinfo is None else receipt.started_at
                        if started > datetime.now(UTC) - timedelta(minutes=15):
                            receipt.metadata_ = {**receipt.metadata_, "reason": outcome.get("reason"),
                                "retry_at": (datetime.now(UTC) + timedelta(minutes=1)).isoformat()}
                            await writer.commit()
                            continue  # Provider search can lag arrival; receipt age, not a sender header, bounds retry.
                    receipt.status = "mail_attention" if outcome["state"] in {"attention", "retry"} else "mail_completed"
                    receipt.completed_at = datetime.now(UTC)
                    receipt.metadata_ = {**receipt.metadata_, "outcome": outcome["state"], "reason": outcome.get("reason")}
                    await writer.commit()
                    count += 1
        return count
    except StreamOwnershipLostError:
        return 0


async def recover_mail_notifications():
    """Use the existing supervisor; maintenance never waits for production."""
    global _drain_task
    if not get_settings().email_channel_enabled or not get_settings().assistant_mailbox_connector_id:
        return 0
    if _drain_task is None or _drain_task.done():
        from cyrenza.observability.task_manager import spawn

        _drain_task = spawn("assistant_mail_transport", drain_mail_notifications())
        return 1
    return 0


async def operate_notifications(*, auth, action, confirmed_address, session_factory=None):
    """Company controls, not customer membership or an unauthenticated switch."""
    from cyrenza.assistant.mailbox import require_company_mail_operator
    from cyrenza.models import TenantRow, UserRow

    async with company_mailbox(session_factory=session_factory, verify=False) as (mail, identity, row):
        tenant = await mail.ctx.db.get(TenantRow, auth.tenant_id, populate_existing=True)
        require_company_mail_operator(auth, tenant)
        user = await mail.ctx.db.get(UserRow, auth.user_id, populate_existing=True)
        if (not user or user.tenant_id != auth.tenant_id or user.status != "active" or not user.email_verified
                or user.email.casefold() != auth.email.casefold() or row.tenant_id != auth.tenant_id):
            raise HTTPException(403, "Current company mailbox authority is required")
        if action == "status":
            state = _state(row)
            return {"provider": mail.provider, "address": identity.address,
                "status": state.get("status", "not_registered"), "expires_at": state.get("expires_at"),
                "reason": state.get("reason")}
        if confirmed_address != identity.address:
            raise HTTPException(422, "Confirm the exact company mailbox address")
    return await configure_notifications(session_factory=session_factory, renew=action == "renew",
        reconcile=action == "reconcile", deactivate=action == "deactivate")
