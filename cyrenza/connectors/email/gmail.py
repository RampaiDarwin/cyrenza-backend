"""Phase H.5 (2026-05-16) — Gmail connector.

Pulls messages from the authenticated user's Gmail account via the
Gmail API v1. Each message stages as one vault file with Phase H
firm_knowledge_class derived from sender direction relative to the
firm's domain set.

Scopes used: ``gmail.readonly`` (we read; we never modify the
mailbox). The OAuth flow goes through the shared
``cyrenza.connectors.oauth`` module.

Pagination strategy: list message IDs in batches (page_size=100),
then fetch each message's full payload. For incremental syncs we
pass ``since`` as a ``q="after:YYYY/MM/DD"`` filter on the list
call so we don't fetch + discard older messages.
"""

from __future__ import annotations

import base64
import logging
from collections.abc import AsyncIterator, Mapping
from datetime import datetime
from typing import Any

import httpx

from cyrenza.connectors.base import (
    ConnectionStatus,
    ConnectorContext,
    ConnectorResource,
)
from cyrenza.connectors.email._email_base import (
    EmailConnectorBase,
    NormalisedMessage,
)

logger = logging.getLogger(__name__)


# Gmail API endpoint + scopes.
_GMAIL_API = "https://gmail.googleapis.com/gmail/v1/users/me"
_GMAIL_USERINFO = "https://www.googleapis.com/oauth2/v1/userinfo"
_GMAIL_LIST_PAGE_SIZE = 100
_GMAIL_MAX_PAGES = 50  # safety cap — admins can re-fire for more


class GmailConnector(EmailConnectorBase):
    """Gmail / Google Workspace mail connector."""

    @property
    def connector_type(self) -> str:
        return "gmail"

    @property
    def display_name(self) -> str:
        return "Gmail / Google Workspace Mail"

    @property
    def auth_method(self) -> str:
        return "oauth2"

    @property
    def required_scopes(self) -> list[str]:
        return [
            "https://www.googleapis.com/auth/gmail.readonly",
            "https://www.googleapis.com/auth/userinfo.email",
        ]

    def get_oauth_config(self) -> dict | None:
        return {
            "authorize_url": "https://accounts.google.com/o/oauth2/v2/auth",
            "token_url": "https://oauth2.googleapis.com/token",
            "client_id_setting": "google_oauth_client_id",
            "client_secret_setting": "google_oauth_client_secret",
            "scopes": self.required_scopes,
        }

    # ------------------------------------------------------------------
    # Auth + health.
    # ------------------------------------------------------------------

    async def authenticate(
        self, credentials: dict, ctx: ConnectorContext,
    ) -> bool:
        """Verify the access_token can hit Gmail's profile endpoint."""
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    f"{_GMAIL_API}/profile",
                    headers=self._auth_headers(credentials),
                )
                return resp.status_code == 200
        # rationale: auth probe is best-effort; failures show in
        # ConnectionStatus rather than as exceptions.
        except Exception:
            return False

    async def test_connection(
        self, ctx: ConnectorContext,
    ) -> ConnectionStatus:
        from cyrenza.connectors.runtime_credentials import (
            get_decrypted_credentials,
        )
        try:
            creds = await get_decrypted_credentials(
                ctx, self.connector_type,
            )
        # rationale: connector best-effort; per-call failure logged + the sync engine retries on the next tick
        except Exception as e:
            return ConnectionStatus(
                connected=False, message=f"No credentials: {e}",
            )
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    f"{_GMAIL_API}/profile",
                    headers=self._auth_headers(creds),
                )
                if resp.status_code == 200:
                    return ConnectionStatus(
                        connected=True,
                        message="Gmail API reachable",
                        details={
                            "email_address": resp.json().get(
                                "emailAddress", "",
                            ),
                            "messages_total": resp.json().get(
                                "messagesTotal", 0,
                            ),
                        },
                    )
                return ConnectionStatus(
                    connected=False,
                    message=f"HTTP {resp.status_code}",
                )
        # rationale: connector best-effort; per-call failure logged + the sync engine retries on the next tick
        except Exception as e:
            return ConnectionStatus(
                connected=False, message=str(e),
            )

    async def list_resources(
        self, ctx: ConnectorContext,
    ) -> list[ConnectorResource]:
        """For Gmail we expose one resource: the user's inbox.
        Labels (Inbox / Sent / [custom-labels]) are syncable subsets
        but we model the full mailbox as one resource for now."""
        return [
            ConnectorResource(
                resource_id="messages",
                name="All Mail",
                resource_type="email_mailbox",
                description="Every accessible message in the user's mailbox",
                metadata={"include_labels": ["INBOX", "SENT"]},
            ),
        ]

    # ------------------------------------------------------------------
    # Email-specific overrides.
    # ------------------------------------------------------------------

    async def _authenticated_user_email(
        self, ctx: ConnectorContext,
    ) -> str | None:
        """Hit the OAuth userinfo endpoint to get the connected
        user's email address. Used to derive the firm domain set."""
        from cyrenza.connectors.runtime_credentials import (
            get_decrypted_credentials,
        )
        try:
            creds = await get_decrypted_credentials(
                ctx, self.connector_type,
            )
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    _GMAIL_USERINFO,
                    headers=self._auth_headers(creds),
                )
                if resp.status_code == 200:
                    return (resp.json() or {}).get("email")
        # rationale: domain detection is best-effort; fall back to
        # external_only classification for every message if we can't
        # determine the firm's domain.
        except Exception as e:
            logger.warning(
                "gmail_userinfo_failed", extra={"error": str(e)[:200]},
            )
        return None

    async def _fetch_messages(
        self, ctx: ConnectorContext,
        *,
        since: datetime | None = None,
        resource_ids: list[str] | None = None,
    ) -> AsyncIterator[NormalisedMessage]:
        """Page through messages.list + fetch each message's payload.

        ``since`` is rendered as the Gmail ``q="after:YYYY/MM/DD"``
        filter — the API expects this format, not an ISO datetime.
        """
        from cyrenza.connectors.runtime_credentials import (
            connector_request_authorization,
            get_decrypted_credentials,
        )
        creds = await get_decrypted_credentials(ctx, self.connector_type)
        headers = self._auth_headers(creds)

        q_parts = []
        if since:
            # Gmail's after: filter expects YYYY/MM/DD.
            q_parts.append(f"after:{since.strftime('%Y/%m/%d')}")
        q_string = " ".join(q_parts) or None

        async with httpx.AsyncClient(timeout=30,
                event_hooks={"request": [connector_request_authorization(ctx, self.connector_type)]}) as client:
            if resource_ids:
                for resource_id in resource_ids:
                    if resource_id.startswith("thread:"):
                        thread_id = resource_id.removeprefix("thread:")
                        thread_response = await client.get(
                            f"{_GMAIL_API}/threads/{thread_id}",
                            headers=headers,
                            params={"format": "full"},
                        )
                        if thread_response.status_code != 200:
                            raise ValueError(f"Gmail selected thread could not be read ({thread_response.status_code})")
                        for raw in (thread_response.json() or {}).get("messages") or []:
                            yield _normalise_gmail_message(raw)
                    else:
                        message_id = resource_id.removeprefix("message:")
                        message_response = await client.get(
                            f"{_GMAIL_API}/messages/{message_id}",
                            headers=headers,
                            params={"format": "full"},
                        )
                        if message_response.status_code != 200:
                            raise ValueError(f"Gmail selected message could not be read ({message_response.status_code})")
                        yield _normalise_gmail_message(message_response.json())
                return

            page_token: str | None = None
            for _ in range(_GMAIL_MAX_PAGES):
                params: dict = {"maxResults": _GMAIL_LIST_PAGE_SIZE}
                if q_string:
                    params["q"] = q_string
                if page_token:
                    params["pageToken"] = page_token

                list_resp = await client.get(
                    f"{_GMAIL_API}/messages",
                    headers=headers, params=params,
                )
                list_resp.raise_for_status()
                listed = list_resp.json() or {}
                msg_refs = listed.get("messages") or []
                for ref in msg_refs:
                    msg_id = ref.get("id")
                    if not msg_id:
                        raise ValueError("Gmail returned a message without its identity")
                    msg_resp = await client.get(
                        f"{_GMAIL_API}/messages/{msg_id}",
                        headers=headers,
                        params={"format": "full"},
                    )
                    if msg_resp.status_code != 200:
                        raise ValueError(f"Gmail message could not be read ({msg_resp.status_code})")
                    yield _normalise_gmail_message(msg_resp.json())

                page_token = listed.get("nextPageToken")
                if not page_token:
                    break
            else:
                raise ValueError("Gmail import is incomplete: page limit reached")

    # ------------------------------------------------------------------
    # Helpers.
    # ------------------------------------------------------------------

    def _auth_headers(self, credentials: Mapping[str, Any]) -> dict[str, str]:
        access_token = (
            credentials.get("access_token")
            or credentials.get("token")
            or ""
        )
        return {"Authorization": f"Bearer {access_token}"}


# ---------------------------------------------------------------------------
# Gmail message → NormalisedMessage.
# ---------------------------------------------------------------------------


def _normalise_gmail_message(payload: dict[str, Any]) -> NormalisedMessage:
    """Convert a Gmail v1 message resource to a NormalisedMessage.

    Gmail returns headers as a list of ``{name, value}`` pairs and the
    body as base64url-encoded bytes nested inside ``payload.parts`` (for
    multipart messages) or ``payload.body.data`` (for single-part).
    """
    headers_list = (
        (payload.get("payload") or {}).get("headers") or []
    )
    headers: dict[str, str] = {}
    for h in headers_list:
        name = (h.get("name") or "").strip().lower()
        if name and "value" in h:
            headers[name] = str(h.get("value") or "")

    body_text = _extract_gmail_body_text(payload.get("payload") or {})

    return NormalisedMessage(
        message_id=str(payload.get("id") or ""),
        thread_id=str(payload.get("threadId") or "") or None,
        subject=headers.get("subject", ""),
        from_addr=headers.get("from", ""),
        to_addrs=_split_addrs(headers.get("to", "")),
        cc_addrs=_split_addrs(headers.get("cc", "")),
        sent_at_iso=headers.get("date", ""),
        body_text=body_text,
    )


def _extract_gmail_body_text(payload_part: dict[str, Any]) -> str:
    """Walk the multipart tree pulling out text/plain body parts.

    Gmail returns body bytes base64url-encoded; we decode + concat
    every text/plain part. If only text/html is present we strip
    tags to a best-effort plain text rendering.
    """
    mime = (payload_part.get("mimeType") or "").lower()
    parts = payload_part.get("parts") or []

    out_text: list[str] = []
    if mime == "text/plain":
        data = (payload_part.get("body") or {}).get("data") or ""
        if data:
            out_text.append(_decode_b64url(data))
    elif mime == "text/html" and not parts:
        data = (payload_part.get("body") or {}).get("data") or ""
        if data:
            out_text.append(_strip_html(_decode_b64url(data)))
    # Recurse into multipart subtrees.
    for sub in parts:
        nested = _extract_gmail_body_text(sub)
        if nested:
            out_text.append(nested)
    return "\n\n".join(t for t in out_text if t.strip())


def _decode_b64url(data: str) -> str:
    try:
        return base64.urlsafe_b64decode(
            data + "=" * (-len(data) % 4)
        ).decode("utf-8", errors="replace")
    # rationale: decode best-effort; corrupt body shouldn't kill
    # the per-message ingest.
    except Exception:
        return ""


def _strip_html(html: str) -> str:
    """Crude HTML → text fallback for messages that only carry HTML."""
    import re
    no_tags = re.sub(r"<[^>]+>", "", html)
    return re.sub(r"\s+", " ", no_tags).strip()


def _split_addrs(raw: str) -> list[str]:
    """RFC-2822 comma-separated address list → list of strings.
    Doesn't try to parse the display name out — the
    ``_extract_domains`` helper in _email_base already handles
    ``"Foo Bar" <foo@x.com>`` forms via regex."""
    if not raw:
        return []
    return [p.strip() for p in raw.split(",") if p.strip()]


__all__ = ["GmailConnector"]
