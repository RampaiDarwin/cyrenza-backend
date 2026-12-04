"""Phase H.5 (2026-05-16) — Outlook / Microsoft 365 mail connector.

Pulls messages from the authenticated user's mailbox via the
Microsoft Graph API ``/me/messages`` endpoint. Same lifecycle as
the Gmail connector: OAuth2 → list → fetch → classify by direction
→ stage with Phase H firm_knowledge_class.

Covers both:
  * Personal Outlook.com accounts (Microsoft personal tenant).
  * Microsoft 365 business mailboxes (M365 / Azure AD).

Graph's response shape differs from Gmail (richer JSON, no
base64url-encoded body), so the message normaliser is provider-
specific. The classification + staging logic is shared via the
base class.
"""

from __future__ import annotations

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
from cyrenza.connectors.http import graph_continuation_url

logger = logging.getLogger(__name__)


# Microsoft Graph endpoint + scopes.
_GRAPH_BASE = "https://graph.microsoft.com/v1.0"
_GRAPH_ME = f"{_GRAPH_BASE}/me"
_GRAPH_PAGE_SIZE = 50  # Graph caps at 999; 50 keeps latency tight
_GRAPH_MAX_PAGES = 60


class OutlookConnector(EmailConnectorBase):
    """Outlook.com / Microsoft 365 mail connector."""

    @property
    def connector_type(self) -> str:
        return "outlook"

    @property
    def display_name(self) -> str:
        return "Outlook / Microsoft 365 Mail"

    @property
    def auth_method(self) -> str:
        return "oauth2"

    @property
    def required_scopes(self) -> list[str]:
        return [
            "Mail.Read",
            "User.Read",
            "offline_access",
        ]

    def get_oauth_config(self) -> dict | None:
        return {
            "authorize_url": (
                "https://login.microsoftonline.com/common/oauth2/v2.0/authorize"
            ),
            "token_url": (
                "https://login.microsoftonline.com/common/oauth2/v2.0/token"
            ),
            "client_id_setting": "microsoft_oauth_client_id",
            "client_secret_setting": "microsoft_oauth_client_secret",
            "scopes": self.required_scopes,
        }

    # ------------------------------------------------------------------
    # Auth + health.
    # ------------------------------------------------------------------

    async def authenticate(
        self, credentials: dict, ctx: ConnectorContext,
    ) -> bool:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    _GRAPH_ME, headers=self._auth_headers(credentials),
                )
                return resp.status_code == 200
        # rationale: auth probe is best-effort.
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
                    _GRAPH_ME, headers=self._auth_headers(creds),
                )
                if resp.status_code == 200:
                    payload = resp.json() or {}
                    return ConnectionStatus(
                        connected=True,
                        message="Microsoft Graph reachable",
                        details={
                            "user_principal_name": payload.get(
                                "userPrincipalName", "",
                            ),
                            "display_name": payload.get("displayName", ""),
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
        """Surface the user's mailbox as one syncable resource.
        Mail folders (Inbox / Sent Items / Custom) are sync
        subsets but we model the full mailbox as one for now."""
        return [
            ConnectorResource(
                resource_id="messages",
                name="All Mail",
                resource_type="email_mailbox",
                description=(
                    "Every accessible message in the user's mailbox"
                ),
                metadata={"include_folders": ["Inbox", "SentItems"]},
            ),
        ]

    # ------------------------------------------------------------------
    # Email-specific overrides.
    # ------------------------------------------------------------------

    async def _authenticated_user_email(
        self, ctx: ConnectorContext,
    ) -> str | None:
        """Graph's /me endpoint returns mail / userPrincipalName."""
        from cyrenza.connectors.runtime_credentials import (
            get_decrypted_credentials,
        )
        try:
            creds = await get_decrypted_credentials(
                ctx, self.connector_type,
            )
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    _GRAPH_ME, headers=self._auth_headers(creds),
                )
                if resp.status_code == 200:
                    payload = resp.json() or {}
                    # ``mail`` is the primary smtp; userPrincipalName
                    # is the UPN which for most tenants IS the email.
                    return (
                        payload.get("mail")
                        or payload.get("userPrincipalName")
                    )
        # rationale: connector best-effort; per-call failure logged + the sync engine retries on the next tick
        except Exception as e:
            logger.warning(
                "outlook_userinfo_failed",
                extra={"error": str(e)[:200]},
            )
        return None

    async def _fetch_messages(
        self, ctx: ConnectorContext,
        *,
        since: datetime | None = None,
        resource_ids: list[str] | None = None,
    ) -> AsyncIterator[NormalisedMessage]:
        """Page through /me/messages.

        Graph supports ``$filter=receivedDateTime ge 2026-05-01T00:00:00Z``
        for incremental syncs and ``$top`` for page size. We use
        ``$select`` to limit the payload to the fields the
        normaliser reads.
        """
        from cyrenza.connectors.runtime_credentials import (
            connector_request_authorization,
            get_decrypted_credentials,
        )
        creds = await get_decrypted_credentials(ctx, self.connector_type)
        headers = self._auth_headers(creds)
        select_fields = (
            "id,conversationId,subject,from,toRecipients,ccRecipients,"
            "receivedDateTime,sentDateTime,body,bodyPreview"
        )
        if resource_ids:
            async with httpx.AsyncClient(timeout=30,
                event_hooks={"request": [connector_request_authorization(ctx, self.connector_type)]}) as client:
                for resource_id in resource_ids:
                    if resource_id.startswith("conversation:"):
                        conversation_id = resource_id.removeprefix("conversation:")
                        escaped_id = conversation_id.replace("'", "''")
                        url = f"{_GRAPH_ME}/messages"
                        selected_params: dict[str, Any] = {
                            "$top": _GRAPH_PAGE_SIZE,
                            "$select": select_fields,
                            "$filter": f"conversationId eq '{escaped_id}'",
                            "$orderby": "receivedDateTime asc",
                        }
                        for _ in range(_GRAPH_MAX_PAGES):
                            response = await client.get(
                                url, headers=headers, params=selected_params,
                            )
                            if response.status_code != 200:
                                raise ValueError(f"Outlook conversation could not be read ({response.status_code})")
                            payload = response.json() or {}
                            for raw in payload.get("value") or []:
                                yield _normalise_graph_message(raw)
                            next_link = payload.get("@odata.nextLink")
                            if not next_link:
                                break
                            url = graph_continuation_url(next_link)
                            selected_params = {}
                        else:
                            raise ValueError("Outlook conversation import is incomplete: page limit reached")
                    else:
                        message_id = resource_id.removeprefix("message:")
                        response = await client.get(
                            f"{_GRAPH_ME}/messages/{message_id}",
                            headers=headers,
                            params={"$select": select_fields},
                        )
                        if response.status_code != 200:
                            raise ValueError(f"Outlook selected message could not be read ({response.status_code})")
                        yield _normalise_graph_message(response.json())
            return

        params: dict = {
            "$top": _GRAPH_PAGE_SIZE,
            "$select": select_fields,
            "$orderby": "receivedDateTime desc",
        }
        if since:
            params["$filter"] = (
                f"receivedDateTime ge "
                f"{since.strftime('%Y-%m-%dT%H:%M:%SZ')}"
            )

        url = f"{_GRAPH_ME}/messages"
        async with httpx.AsyncClient(timeout=30,
                event_hooks={"request": [connector_request_authorization(ctx, self.connector_type)]}) as client:
            for _ in range(_GRAPH_MAX_PAGES):
                resp = await client.get(
                    url, headers=headers, params=params,
                )
                resp.raise_for_status()
                payload = resp.json() or {}
                values = payload.get("value") or []
                for raw in values:
                    yield _normalise_graph_message(raw)
                next_link = payload.get("@odata.nextLink")
                if not next_link:
                    break
                # Subsequent pages use the absolute nextLink directly
                # (Graph encodes the page cursor into the URL).
                url = graph_continuation_url(next_link)
                params = {}
            else:
                raise ValueError("Outlook import is incomplete: page limit reached")

    # ------------------------------------------------------------------
    # Helpers.
    # ------------------------------------------------------------------

    def _auth_headers(self, credentials: Mapping[str, Any]) -> dict[str, str]:
        access_token = (
            credentials.get("access_token")
            or credentials.get("token")
            or ""
        )
        return {
            "Authorization": f"Bearer {access_token}",
            "Prefer": 'outlook.body-content-type="text"',
        }


# ---------------------------------------------------------------------------
# Graph message → NormalisedMessage.
# ---------------------------------------------------------------------------


def _normalise_graph_message(payload: dict[str, Any]) -> NormalisedMessage:
    """Convert a Graph v1 ``message`` resource to a NormalisedMessage.

    Graph's address fields are nested objects:
    ``from.emailAddress.address``. We collapse to the same string
    shape the base classifier expects.
    """
    sender = (
        ((payload.get("from") or {}).get("emailAddress") or {}).get(
            "address", ""
        )
    )
    sender_name = (
        ((payload.get("from") or {}).get("emailAddress") or {}).get(
            "name", ""
        )
    )
    from_addr = (
        f'"{sender_name}" <{sender}>' if sender_name and sender
        else sender
    )

    def _addrs(field: str) -> list[str]:
        out: list[str] = []
        for entry in (payload.get(field) or []):
            ea = entry.get("emailAddress") or {}
            addr = ea.get("address", "")
            name = ea.get("name", "")
            if addr:
                out.append(
                    f'"{name}" <{addr}>' if name else addr
                )
        return out

    body_obj = payload.get("body") or {}
    body_content = body_obj.get("content") or ""
    # We requested text body via the Prefer header but Graph may
    # still return HTML for some message kinds — strip on best-effort.
    if (body_obj.get("contentType") or "").lower() == "html":
        from cyrenza.connectors.email.gmail import _strip_html
        body_content = _strip_html(body_content)

    sent_at = (
        payload.get("sentDateTime")
        or payload.get("receivedDateTime")
        or ""
    )

    return NormalisedMessage(
        message_id=str(payload.get("id") or ""),
        thread_id=str(payload.get("conversationId") or "") or None,
        subject=str(payload.get("subject") or ""),
        from_addr=from_addr,
        to_addrs=_addrs("toRecipients"),
        cc_addrs=_addrs("ccRecipients"),
        sent_at_iso=str(sent_at),
        body_text=body_content,
    )


__all__ = ["OutlookConnector"]
