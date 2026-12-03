"""Bounded provider I/O for authenticated mail-client instructions.

These adapters do not authenticate arbitrary inbound From headers, scan a
mailbox, run an Assistant or choose recipients. The shared admission service
owns identity and durable receipts. Existing evidence-connector grants stay
read-only; sending requires its own recorded grant and explicit authorization.
"""
from __future__ import annotations

import base64
import binascii
import json
import math
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import getaddresses
from html.parser import HTMLParser
from typing import Literal
from urllib.parse import quote

import httpx
from fastapi import HTTPException

from cyrenza.connectors.base import ConnectorContext
from cyrenza.connectors.email.gmail import _normalise_gmail_message
from cyrenza.connectors.email.outlook import _normalise_graph_message
from cyrenza.connectors.runtime_credentials import get_decrypted_credentials

MAX_SOURCE_ATTACHMENTS = 20
MAX_SOURCE_FILE_BYTES = 4_000_000
MAX_SOURCE_TOTAL_BYTES = 8_000_000


class _InstructionHTML(HTMLParser):
    """Preserve reply boundaries; never flatten quoted HTML into instruction."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.output: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag in {"script", "style"}:
            self.hidden += 1
        if tag in {"div", "p", "br", "tr", "li", "blockquote"}:
            self.output.append("\n")
        if tag == "blockquote" or any(value in str(attributes.get(key, "")).lower()
                for key, value in (("class", "gmail_quote"), ("id", "divrplyfwdmsg"), ("class", "yahoo_quoted"))):
            self.output.append("> Quoted correspondence\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden = max(0, self.hidden - 1)
        if tag in {"div", "p", "tr", "li", "blockquote"}:
            self.output.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.output.append(data)


def _instruction_html(content):
    parser = _InstructionHTML()
    parser.feed(content)
    parser.close()
    return "".join(parser.output).strip()


def _instruction_gmail_body(part):
    """Prefer plain alternative, exclude attached text/message bodies."""
    if part.get("filename") or (part.get("body") or {}).get("attachmentId"):
        return ""
    mime = str(part.get("mimeType") or "").lower()
    if mime in {"text/plain", "text/html"}:
        try:
            encoded = (part.get("body") or {}).get("data") or ""
            content = base64.b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True).decode("utf-8")
        except (ValueError, TypeError, UnicodeError, binascii.Error) as exc:
            raise HTTPException(422, "The email instruction body could not be read") from exc
        return _instruction_html(content) if mime == "text/html" else content
    children = part.get("parts") or []
    if mime == "multipart/alternative":
        for child in sorted(children, key=lambda item: item.get("mimeType") != "text/plain"):
            value = _instruction_gmail_body(child)
            if value:
                return value
        return ""
    if mime.startswith("multipart/"):
        return "\n".join(value for child in children if (value := _instruction_gmail_body(child)))
    return ""


@dataclass(frozen=True)
class MailAttachmentReference:
    identifier: str
    filename: str
    size: int
    inline_data: str | None = None


@dataclass(frozen=True)
class MailAttachment:
    identifier: str
    filename: str
    content: bytes


@dataclass(frozen=True)
class MailboxIdentity:
    account_id: str
    address: str


@dataclass(frozen=True)
class InstructionEmail:
    message_id: str
    thread_id: str
    sender: str
    subject: str
    internet_message_id: str
    body: str
    has_attachments: bool
    sent_by_owner: bool
    reply_references: tuple[str, ...] = ()
    attachment_references: tuple[MailAttachmentReference, ...] = ()
    to_addresses: tuple[str, ...] = ()
    received_in_inbox: bool = False
    sent_at: datetime | None = None
    automatic: bool = False


@dataclass(frozen=True)
class MailAcknowledgement:
    state: Literal["accepted", "failed", "uncertain"]  # never recipient delivery proof
    provider_message_id: str | None = None
    error: str | None = None


def mailbox_address(value: str) -> str:
    """Accept exactly one bare address, never headers or recipient expansion."""
    if not isinstance(value, str) or not value or len(value) > 254 or any(c.isspace() for c in value):
        raise HTTPException(422, "A single mailbox address is required")
    parsed = getaddresses([value])
    if len(parsed) != 1 or parsed[0][0] or parsed[0][1] != value or value.count("@") != 1:
        raise HTTPException(422, "A single mailbox address is required")
    local, domain = value.rsplit("@", 1)
    if not local or not domain or any(char in value for char in '<>,;\\\r\n'):
        raise HTTPException(422, "A single mailbox address is required")
    return value.casefold()


def mail_send_scopes(provider: str) -> set[str]:
    return ({"https://www.googleapis.com/auth/gmail.send"} if provider == "gmail"
        else {"Mail.Send", "https://graph.microsoft.com/Mail.Send"})


async def _provider_json(provider, token, url, *, params=None, max_bytes=2_000_000):
    headers = {"Authorization": f"Bearer {token}"}
    if provider == "outlook":
        headers["Prefer"] = 'IdType="ImmutableId", outlook.body-content-type="text"'
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            async with client.stream("GET", url, headers=headers, params=params) as response:
                if response.status_code != 200:
                    if response.status_code in {404, 410}:
                        raise HTTPException(404, "The mailbox resource is no longer available")
                    if response.status_code in {401, 403}:
                        raise HTTPException(403, "Mail authorization is no longer valid; please reconnect")
                    raise HTTPException(503, "The connected mailbox could not be verified or read")
                payload = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(payload) + len(chunk) > max_bytes:
                        raise HTTPException(413, "The selected mail payload exceeds the handoff limit")
                    payload.extend(chunk)
        data = json.loads(payload)
        if not isinstance(data, dict):
            raise ValueError("Invalid provider response")
        return data
    except (httpx.HTTPError, ValueError, RecursionError) as exc:
        raise HTTPException(503, "The connected mailbox could not be verified or read") from exc


async def _mailbox_identity(provider, read) -> MailboxIdentity:
    if provider == "gmail":
        profile = await read("https://www.googleapis.com/oauth2/v1/userinfo")
        if profile.get("verified_email") is not True:
            raise HTTPException(403, "The connected mailbox identity is not verified")
        identifier, address = profile.get("id"), profile.get("email")
    else:
        profile = await read("https://graph.microsoft.com/v1.0/me", params={"$select": "id,mail,userPrincipalName"})
        identifier, address = profile.get("id"), profile.get("mail") or profile.get("userPrincipalName")
    if not isinstance(identifier, str) or not identifier or not isinstance(address, str):
        raise HTTPException(403, "The connected mailbox identity is unavailable")
    return MailboxIdentity(identifier, mailbox_address(address))


async def mailbox_identity_for_consent(provider: str, token: str) -> MailboxIdentity:
    """Verify an exchanged token before storing or enabling a connection."""
    async def read(url, **kwargs):
        return await _provider_json(provider, token, url, **kwargs)
    return await _mailbox_identity(provider, read)


class MailChannel:
    def __init__(self, provider: str, ctx: ConnectorContext, *, expected_mailbox: MailboxIdentity | None = None):
        if provider not in {"gmail", "outlook"}:
            raise HTTPException(422, "Unsupported mail provider")
        self.provider, self.ctx = provider, ctx
        self.expected_mailbox = expected_mailbox

    async def _credentials(self, *, sending: bool = False):
        from sqlalchemy import select

        from cyrenza.models import ConnectorConfigRow, TenantRow
        from cyrenza.security.purge_lock import require_account_write_access

        try:
            await require_account_write_access(self.ctx.db, self.ctx.user_id, tenant_id=self.ctx.tenant_id)
        except PermissionError as exc:
            raise HTTPException(403, "Mail authority is no longer available") from exc
        tenant = await self.ctx.db.scalar(select(TenantRow).where(TenantRow.id == self.ctx.tenant_id)
            .with_for_update(read=True).execution_options(populate_existing=True))
        policy = (tenant.settings or {}).get("assistant_email") if tenant else None
        policy = policy if isinstance(policy, dict) else {}
        from cyrenza.auth.platform import is_platform_workforce
        from cyrenza.config import get_settings

        service = self.expected_mailbox is not None
        if service and (not tenant or not is_platform_workforce(tenant)
                or get_settings().assistant_mailbox_connector_id != self.ctx.connector_id):
            raise HTTPException(403, "The company mailbox is not authorized")
        if tenant is None or not tenant.is_active or (not service and policy.get("enabled") is not True):
            raise HTTPException(403, "The firm has not enabled mail instructions")
        if sending and not service and policy.get("allow_requester_delivery") is not True:
            raise HTTPException(403, "The firm has not authorized requester mail delivery")
        row = await self.ctx.db.scalar(select(ConnectorConfigRow).where(
            ConnectorConfigRow.id == self.ctx.connector_id,
            ConnectorConfigRow.tenant_id == self.ctx.tenant_id,
            ConnectorConfigRow.workspace_id == self.ctx.workspace_id,
            ConnectorConfigRow.created_by == self.ctx.user_id,
            ConnectorConfigRow.connector_type == self.provider,
            ConnectorConfigRow.is_active.is_(True),
        ).with_for_update().execution_options(populate_existing=True))
        if row is None or (row.config or {}).get("assistant_instructions_enabled") is not True:
            raise HTTPException(403, "Mail instructions are not authorized on this connection")
        if self.expected_mailbox is not None and ((row.config or {}).get("assistant_service_mailbox") is not True
                or (row.config or {}).get("assistant_mailbox_address") != self.expected_mailbox.address
                or (row.config or {}).get("assistant_mailbox_account_id") != self.expected_mailbox.account_id):
            raise HTTPException(403, "The company mailbox identity changed")
        credentials = await get_decrypted_credentials(self.ctx, self.provider)
        if sending:
            if (row.config or {}).get("assistant_requester_delivery_enabled") is not True:
                raise HTTPException(403, "Requester delivery has not been authorized on this connection")
            granted = credentials.get("scope") or ""
            scopes = set(granted.split()) if isinstance(granted, str) else set()
            if scopes.isdisjoint(mail_send_scopes(self.provider)):
                raise HTTPException(403, "This connection has no explicit mail-send grant")
        token = credentials.get("access_token")
        if not isinstance(token, str) or not token:
            raise HTTPException(403, "Mail connection needs authorization")
        expiry = credentials.get("expires_at")
        if expiry is not None:
            if type(expiry) not in {int, float} or not math.isfinite(expiry):
                raise HTTPException(403, "Mail authorization has an invalid expiry; please reconnect")
            if expiry <= time.time() + 30:
                from cyrenza.config import get_settings
                from cyrenza.connectors.crypto import encrypt_credentials
                from cyrenza.connectors.oauth import refresh_access_token
                from cyrenza.connectors.registry import get_connector_registry
                from cyrenza.exceptions import ConnectorError
                from cyrenza.models import UserRow

                refresh = credentials.get("refresh_token")
                if not isinstance(refresh, str) or not refresh:
                    raise HTTPException(403, "Mail authorization expired; please reconnect")
                settings = get_settings()
                connector = get_connector_registry().instantiate(self.provider)
                oauth = connector.get_oauth_config() if connector else None
                if not oauth:
                    raise HTTPException(503, "The mail provider authorization configuration is unavailable")
                identifier = getattr(settings, oauth["client_id_setting"], "")
                secret = getattr(settings, oauth["client_secret_setting"], "")
                if not identifier or not secret:
                    raise HTTPException(503, "The provider OAuth application has not been configured")
                try:
                    updated = await refresh_access_token(refresh, oauth["token_url"], identifier, secret)
                    new_expiry = updated.get("expires_at")
                    if not isinstance(new_expiry, (int, float)) or isinstance(new_expiry, bool) or not math.isfinite(new_expiry) or new_expiry <= time.time() + 30:
                        raise HTTPException(503, "The provider did not confirm a usable token lifetime")
                    if not isinstance(updated.get("access_token"), str) or not updated["access_token"]:
                        raise HTTPException(503, "The provider did not return a usable access token")
                    merged = {**credentials, **updated}
                    if not isinstance(merged.get("refresh_token"), str) or not merged["refresh_token"]:
                        raise HTTPException(503, "The refreshed offline authorization could not be verified")
                    if not isinstance(merged.get("scope"), str):
                        raise HTTPException(503, "The refreshed mail grant could not be verified")
                    read_scopes = {"https://www.googleapis.com/auth/gmail.readonly"} if self.provider == "gmail" else {"Mail.Read", "https://graph.microsoft.com/Mail.Read"}
                    if set(merged["scope"].split()).isdisjoint(read_scopes):
                        raise HTTPException(403, "The refreshed grant no longer authorizes mail instructions")
                    identity = await mailbox_identity_for_consent(self.provider, merged["access_token"])
                    owner = await self.ctx.db.get(UserRow, self.ctx.user_id, populate_existing=True)
                    if (owner is None or not owner.email_verified or (identity != self.expected_mailbox if service
                            else identity.address != mailbox_address(owner.email))):
                        raise HTTPException(403, "The refreshed mailbox identity changed")
                    encrypted, wrapped, version = encrypt_credentials(merged, self.ctx.encryption_key)
                except ConnectorError as exc:
                    raise HTTPException(403 if exc.code == "oauth_reauthorize" else 503,
                        "Mail authorization needs to be renewed" if exc.code == "oauth_reauthorize" else "Mail authorization could not be refreshed") from exc
                except (httpx.HTTPError, ValueError) as exc:
                    raise HTTPException(503, "Mail authorization could not be refreshed") from exc
                row.credentials_encrypted, row.dek_wrapped, row.key_version = encrypted, wrapped, version
                await self.ctx.db.commit()
                # Recheck current firm, actor, connection purpose and possibly
                # reduced grants after the credential-rotation commit.
                return await self._credentials(sending=sending)
        return token

    async def _get(self, url: str, *, params=None, max_bytes: int = 2_000_000):
        token = await self._credentials()
        return await _provider_json(self.provider, token, url, params=params, max_bytes=max_bytes)

    async def identity(self) -> MailboxIdentity:
        identity = await _mailbox_identity(self.provider, self._get)
        if self.expected_mailbox and identity != self.expected_mailbox:
            raise HTTPException(403, "The company mailbox identity changed")
        return identity

    async def read_instruction(self, message_id: str) -> InstructionEmail:
        if (not message_id or len(message_id) > 1500 or message_id in {".", ".."}
                or any(ord(char) < 32 for char in message_id)):
            raise HTTPException(422, "Invalid provider message reference")
        encoded = quote(message_id, safe="")
        if self.provider == "gmail":
            raw = await self._get(f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{encoded}",
                params={"format": "full"})
            headers = (raw.get("payload") or {}).get("headers") or []
            internet = next((str(header.get("value") or "") for header in headers
                if str(header.get("name") or "").lower() == "message-id"), "")

            parts, references, visited = [(raw.get("payload") or {}, 0)], [], 0
            while parts:
                part, depth = parts.pop()
                visited += 1
                if visited > 100 or depth > 10 or not isinstance(part, dict):
                    raise HTTPException(413, "The mail structure exceeds the handoff limit")
                body = part.get("body") or {}
                if part.get("filename") or body.get("attachmentId"):
                    references.append(MailAttachmentReference(
                        body.get("attachmentId") or f"part:{part.get('partId', visited)}",
                        part.get("filename", ""), body.get("size", 0), body.get("data")))
                parts.extend((child, depth + 1) for child in part.get("parts") or [])
            attachments = bool(references)
            normalized = _normalise_gmail_message(raw)
            body_text = _instruction_gmail_body(raw.get("payload") or {})
            sent = "SENT" in (raw.get("labelIds") or [])
            inbox = "INBOX" in (raw.get("labelIds") or [])
            timestamp = raw.get("internalDate")
            try:
                sent_at = datetime.fromtimestamp(int(timestamp) / 1000, UTC) if timestamp else None
            except (ValueError, TypeError, OverflowError) as exc:
                raise HTTPException(422, "Invalid provider message timestamp") from exc
        else:
            raw = await self._get(f"https://graph.microsoft.com/v1.0/me/messages/{encoded}", params={
                "$select": "id,conversationId,subject,from,toRecipients,ccRecipients,sentDateTime,body,internetMessageId,internetMessageHeaders,parentFolderId,isDraft,hasAttachments"})
            normalized = _normalise_graph_message(raw)
            body = raw.get("body") or {}
            body_text = _instruction_html(body.get("content") or "") if str(body.get("contentType") or "").lower() == "html" else normalized.body_text
            folder = await self._get("https://graph.microsoft.com/v1.0/me/mailFolders/sentitems",
                params={"$select": "id"})
            internet = str(raw.get("internetMessageId") or "")
            headers = raw.get("internetMessageHeaders") or []
            attachments = bool(raw.get("hasAttachments"))
            sent = bool(folder.get("id") and raw.get("parentFolderId") == folder["id"] and raw.get("isDraft") is False)
            incoming = await self._get("https://graph.microsoft.com/v1.0/me/mailFolders/inbox", params={"$select": "id"}) if self.expected_mailbox else {}
            inbox = bool(incoming.get("id") and raw.get("parentFolderId") == incoming["id"] and raw.get("isDraft") is False)
            try:
                sent_at = datetime.fromisoformat(raw["sentDateTime"].replace("Z", "+00:00")) if raw.get("sentDateTime") else None
            except (ValueError, TypeError, AttributeError) as exc:
                raise HTTPException(422, "Invalid provider message timestamp") from exc
            references = []  # Graph inline attachments require an explicit list, even when hasAttachments is false.
        parsed = getaddresses([normalized.from_addr])
        if len(parsed) != 1 or normalized.message_id != message_id or not normalized.thread_id:
            raise HTTPException(422, "The provider message has no unambiguous identity")
        automatic = any(str(header.get("name") or "").lower() in {"auto-submitted", "list-id"}
            and str(header.get("value") or "").strip().lower() not in {"", "no"} for header in headers)
        to_addresses = tuple(mailbox_address(address) for _, address in getaddresses(normalized.to_addrs))
        return InstructionEmail(normalized.message_id, normalized.thread_id,
            mailbox_address(parsed[0][1]), normalized.subject, internet,
            body_text, attachments, sent, tuple(re.findall(r"<[^<>\r\n]{1,300}>", " ".join(
                str(header.get("value") or "") for header in headers
                if str(header.get("name") or "").lower() in {"in-reply-to", "references"}))[-40:]), tuple(references),
            to_addresses, inbox, sent_at, automatic)

    async def find_sent_instruction(self, internet_message_id: str) -> InstructionEmail | None:
        """Prove the candidate exists in the connected professional's Sent items.

        An inbound From/Message-ID is only a lookup hint. Work uses the provider-
        retrieved own sent message, never the untrusted inbound body.
        """
        if not re.fullmatch(r"<[^<>\s]{1,300}>", internet_message_id):
            raise HTTPException(422, "The message has no usable Internet Message-ID")
        if self.provider == "gmail":
            listing = await self._get("https://gmail.googleapis.com/gmail/v1/users/me/messages", params={
                "q": f"rfc822msgid:{internet_message_id}", "labelIds": "SENT", "maxResults": 2})
            items = listing.get("messages") or []
        else:
            listing = await self._get("https://graph.microsoft.com/v1.0/me/mailFolders/sentitems/messages", params={
                "$filter": "internetMessageId eq '" + internet_message_id.replace("'", "''") + "'", "$select": "id", "$top": 2})
            items = listing.get("value") or []
        if not isinstance(items, list) or len(items) > 1 or listing.get("nextPageToken") or listing.get("@odata.nextLink"):
            raise HTTPException(409, "The sent instruction could not be uniquely established")
        if not items:
            return None
        identifier = items[0].get("id") if isinstance(items[0], dict) else None
        if not isinstance(identifier, str):
            raise HTTPException(503, "The provider returned an invalid sent-message reference")
        message = await self.read_instruction(identifier)
        if not message.sent_by_owner or message.internet_message_id != internet_message_id:
            raise HTTPException(403, "The message is not the professional's verified sent instruction")
        return message

    async def read_attachments(self, source: InstructionEmail) -> tuple[MailAttachment, ...]:
        """Fetch only the selected message's bounded file bytes, never URLs/items.

        Call only after verifying the source is the connected professional's
        own sent instruction. These bytes are not screened evidence yet.
        """
        encoded = quote(source.message_id, safe="")
        references = list(source.attachment_references)
        if self.provider == "outlook":
            listing = await self._get(f"https://graph.microsoft.com/v1.0/me/messages/{encoded}/attachments",
                params={"$select": "id,name,size", "$top": MAX_SOURCE_ATTACHMENTS + 1})
            values = listing.get("value")
            if not isinstance(values, list):
                raise HTTPException(503, "The message attachment list could not be verified")
            if listing.get("@odata.nextLink"):
                raise HTTPException(413, "The message has more attachments than this handoff supports")
            for item in values:
                if not isinstance(item, dict) or item.get("@odata.type") != "#microsoft.graph.fileAttachment":
                    raise HTTPException(422, "Linked files and attached Outlook items are not supported; supply the original file")
                references.append(MailAttachmentReference(item.get("id", ""), item.get("name", ""), item.get("size", 0)))
            if source.has_attachments and not references:
                raise HTTPException(409, "The message attachments changed or could not be read")
        if len(references) > MAX_SOURCE_ATTACHMENTS:
            raise HTTPException(413, "The message has more attachments than this handoff supports")
        seen, total = set(), 0
        for ref in references:
            if (not isinstance(ref.identifier, str) or not ref.identifier or len(ref.identifier) > 1500
                    or ref.identifier in {".", ".."} or any(ord(c) < 32 for c in ref.identifier)
                    or ref.identifier in seen or not isinstance(ref.filename, str) or not ref.filename
                    or type(ref.size) is not int or ref.size <= 0):
                raise HTTPException(422, "A message attachment has incomplete or conflicting metadata")
            seen.add(ref.identifier)
            total += ref.size
            if ref.size > MAX_SOURCE_FILE_BYTES or total > MAX_SOURCE_TOTAL_BYTES:
                raise HTTPException(413, "The message attachments exceed the handoff size limit")
        captured = []
        for ref in references:
            if self.provider == "gmail":
                data = ref.inline_data
                if data is None:
                    item = await self._get(f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{encoded}/attachments/{quote(ref.identifier, safe='')}",
                        max_bytes=MAX_SOURCE_FILE_BYTES * 4 // 3 + 4096)
                    if item.get("size") != ref.size:
                        raise HTTPException(409, "A message attachment changed during capture")
                    data = item.get("data")
            else:
                item = await self._get(f"https://graph.microsoft.com/v1.0/me/messages/{encoded}/attachments/{quote(ref.identifier, safe='')}",
                    max_bytes=MAX_SOURCE_FILE_BYTES * 4 // 3 + 4096)
                if (item.get("@odata.type") != "#microsoft.graph.fileAttachment" or item.get("id") != ref.identifier
                        or item.get("name") != ref.filename or item.get("size") != ref.size):
                    raise HTTPException(409, "A message attachment changed during capture")
                data = item.get("contentBytes")
            try:
                if not isinstance(data, str) or len(data) > MAX_SOURCE_FILE_BYTES * 4 // 3 + 4:
                    raise ValueError("Missing or oversized encoded bytes")
                content = base64.b64decode(data + "=" * (-len(data) % 4),
                    altchars=b"-_" if self.provider == "gmail" else None, validate=True)
                if len(content) != ref.size:
                    raise ValueError("Attachment length mismatch")
            except (ValueError, binascii.Error) as exc:
                raise HTTPException(422, "A message attachment is corrupt or incomplete") from exc
            captured.append(MailAttachment(ref.identifier, ref.filename, content))
        return tuple(captured)

    async def send(self, raw_mime: bytes, *, expected_identity: MailboxIdentity) -> MailAcknowledgement:
        """Submit once. Ambiguous failures are not safe retries."""
        from cyrenza.config import get_settings

        if not get_settings().email_delivery_enabled:
            raise HTTPException(404, "Mail delivery is not enabled")
        token = await self._credentials(sending=True)
        if await self.identity() != expected_identity:
            raise HTTPException(409, "The mailbox changed before mail submission")
        encoded = base64.urlsafe_b64encode(raw_mime).decode() if self.provider == "gmail" else base64.b64encode(raw_mime).decode()
        headers = {"Authorization": f"Bearer {token}"}
        try:
            async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
                if self.provider == "gmail":
                    response = await client.post("https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                        headers=headers, json={"raw": encoded})
                else:
                    response = await client.post("https://graph.microsoft.com/v1.0/me/sendMail",
                        headers={**headers, "Content-Type": "text/plain"}, content=encoded)
        except httpx.HTTPError:
            return MailAcknowledgement("uncertain", error="Provider submission could not be confirmed")
        if response.status_code in {400, 401, 403, 404, 405, 410, 413, 415, 422, 429}:
            return MailAcknowledgement("failed", error=f"Provider rejected submission ({response.status_code})")
        if self.provider == "outlook" and response.status_code == 202:
            return MailAcknowledgement("accepted")
        if self.provider == "gmail" and response.status_code == 200:
            try:
                identifier = response.json().get("id")
                if isinstance(identifier, str) and identifier:
                    return MailAcknowledgement("accepted", provider_message_id=identifier)
            except (ValueError, AttributeError):
                pass  # an accepted but malformed response cannot prove no send
        return MailAcknowledgement("uncertain", error="Provider submission outcome is uncertain")
