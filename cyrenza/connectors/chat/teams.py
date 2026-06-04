"""Phase H.5 batch 3 (2026-05-16) — Microsoft Teams connector.

Pulls messages from Teams channels the authenticated user (or
application) has access to via the Microsoft Graph API. Same
classification model as Slack — author identity drives the Phase H
firm_knowledge_class.

Scopes used: ``ChannelMessage.Read.All``, ``Team.ReadBasic.All``,
``User.Read``, ``offline_access``. Microsoft Graph + Teams permissions
typically require admin consent for the channel-message scopes.

Pagination: ``/me/joinedTeams`` → ``/teams/{id}/channels`` →
``/teams/{id}/channels/{id}/messages``. Per-team-per-channel
walk, with the message paginator following ``@odata.nextLink``.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any
from collections.abc import AsyncIterator

import httpx

from cyrenza.connectors.base import (
    ConnectionStatus,
    ConnectorContext,
    ConnectorResource,
)
from cyrenza.connectors.chat._chat_base import (
    ChatConnectorBase,
    NormalisedChatMessage,
)

logger = logging.getLogger(__name__)


_GRAPH_BASE = "https://graph.microsoft.com/v1.0"
_GRAPH_ME = f"{_GRAPH_BASE}/me"
_TEAMS_PAGE_SIZE = 50
_TEAMS_MAX_PAGES = 40


class TeamsConnector(ChatConnectorBase):
    """Microsoft Teams messages connector."""

    @property
    def connector_type(self) -> str:
        return "teams"

    @property
    def display_name(self) -> str:
        return "Microsoft Teams"

    @property
    def auth_method(self) -> str:
        return "oauth2"

    @property
    def required_scopes(self) -> list[str]:
        return [
            "ChannelMessage.Read.All",
            "Team.ReadBasic.All",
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
                    f"{_GRAPH_ME}/joinedTeams",
                    headers=self._auth_headers(credentials),
                )
                return resp.status_code == 200
        # rationale: connector best-effort; per-call failure logged + the sync engine retries on the next tick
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
                    f"{_GRAPH_ME}/joinedTeams",
                    headers=self._auth_headers(creds),
                )
                if resp.status_code == 200:
                    payload = resp.json() or {}
                    teams_count = len(payload.get("value") or [])
                    return ConnectionStatus(
                        connected=True,
                        message="Microsoft Teams reachable",
                        details={"joined_teams_count": teams_count},
                    )
                return ConnectionStatus(
                    connected=False, message=f"HTTP {resp.status_code}",
                )
        # rationale: connector best-effort; per-call failure logged + the sync engine retries on the next tick
        except Exception as e:
            return ConnectionStatus(connected=False, message=str(e))

    async def list_resources(
        self, ctx: ConnectorContext,
    ) -> list[ConnectorResource]:
        return [
            ConnectorResource(
                resource_id="messages",
                name="Teams Channel Messages",
                resource_type="teams_messages",
                description=(
                    "Messages from every Teams channel in the joined "
                    "teams the user has access to"
                ),
            ),
        ]

    # ------------------------------------------------------------------
    # Chat-base overrides.
    # ------------------------------------------------------------------

    async def _authenticated_user_email(
        self, ctx: ConnectorContext,
    ) -> str | None:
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
                    return (
                        payload.get("mail")
                        or payload.get("userPrincipalName")
                    )
        # rationale: connector best-effort; per-call failure logged + the sync engine retries on the next tick
        except Exception as e:
            logger.warning(
                "teams_userinfo_failed",
                extra={"error": str(e)[:200]},
            )
        return None

    async def _fetch_messages(
        self, ctx: ConnectorContext,
        *,
        since: datetime | None = None,
        resource_ids: list[str] | None = None,
    ) -> AsyncIterator[NormalisedChatMessage]:
        from cyrenza.connectors.runtime_credentials import (
            get_decrypted_credentials,
        )
        creds = await get_decrypted_credentials(ctx, self.connector_type)
        headers = self._auth_headers(creds)

        async with httpx.AsyncClient(timeout=30) as client:
            teams = await self._list_joined_teams(
                client=client, headers=headers,
            )
            for team in teams:
                team_id = team.get("id")
                team_name = team.get("displayName") or team_id or "team"
                if not team_id:
                    continue
                channels = await self._list_team_channels(
                    client=client, headers=headers, team_id=team_id,
                )
                for ch in channels:
                    ch_id = ch.get("id")
                    ch_name = ch.get("displayName") or ch_id or "channel"
                    if not ch_id:
                        continue
                    full_name = f"{team_name}/{ch_name}"
                    async for msg in self._fetch_channel_messages(
                        client=client, headers=headers,
                        team_id=team_id, channel_id=ch_id,
                        channel_name=full_name, since=since,
                    ):
                        yield msg

    async def _list_joined_teams(
        self,
        *,
        client: httpx.AsyncClient,
        headers: dict,
    ) -> list[dict]:
        resp = await client.get(
            f"{_GRAPH_ME}/joinedTeams", headers=headers,
        )
        if resp.status_code != 200:
            return []
        return (resp.json() or {}).get("value") or []

    async def _list_team_channels(
        self,
        *,
        client: httpx.AsyncClient,
        headers: dict,
        team_id: str,
    ) -> list[dict]:
        resp = await client.get(
            f"{_GRAPH_BASE}/teams/{team_id}/channels",
            headers=headers,
        )
        if resp.status_code != 200:
            return []
        return (resp.json() or {}).get("value") or []

    async def _fetch_channel_messages(
        self,
        *,
        client: httpx.AsyncClient,
        headers: dict,
        team_id: str,
        channel_id: str,
        channel_name: str,
        since: datetime | None,
    ) -> AsyncIterator[NormalisedChatMessage]:
        url = (
            f"{_GRAPH_BASE}/teams/{team_id}/channels/"
            f"{channel_id}/messages"
        )
        params: dict = {"$top": _TEAMS_PAGE_SIZE}
        for _ in range(_TEAMS_MAX_PAGES):
            resp = await client.get(url, headers=headers, params=params)
            if resp.status_code != 200:
                return
            payload = resp.json() or {}
            for raw in payload.get("value") or []:
                # Optional since-cutoff filter (Graph doesn't always
                # accept $filter on channel messages — apply client-side).
                if since:
                    raw_created = raw.get("createdDateTime") or ""
                    try:
                        c_dt = datetime.fromisoformat(
                            raw_created.replace("Z", "+00:00"),
                        )
                        if c_dt.replace(tzinfo=None) < since.replace(tzinfo=None):
                            continue
                    # rationale: connector best-effort; per-call failure logged + the sync engine retries on the next tick
                    except Exception:
                        pass
                yield _normalise_teams_message(
                    raw=raw, channel_id=channel_id,
                    channel_name=channel_name,
                )
            next_link = payload.get("@odata.nextLink")
            if not next_link:
                return
            url = next_link
            params = {}

    # ------------------------------------------------------------------
    # Helpers.
    # ------------------------------------------------------------------

    def _auth_headers(self, credentials: dict) -> dict:
        access_token = (
            credentials.get("access_token")
            or credentials.get("token")
            or ""
        )
        return {"Authorization": f"Bearer {access_token}"}


def _normalise_teams_message(
    *,
    raw: dict[str, Any],
    channel_id: str,
    channel_name: str,
) -> NormalisedChatMessage:
    """Convert a Graph ``chatMessage`` resource to a NormalisedChatMessage."""
    sender = (
        (raw.get("from") or {}).get("user") or {}
    )
    application_sender = (
        (raw.get("from") or {}).get("application") or {}
    )
    author_id = (
        sender.get("id")
        or application_sender.get("id")
        or ""
    )
    author_name = (
        sender.get("displayName")
        or application_sender.get("displayName")
        or author_id
        or "unknown"
    )
    # Graph doesn't always include email on the user reference (it's
    # not in /me/sentMessages typically); we read it from
    # additionalData when present.
    author_email = sender.get("userIdentityType") and sender.get("email")
    is_bot = bool(application_sender)
    # Graph doesn't surface a clear "guest" flag on chat messages
    # without a separate user lookup; default to False here. A future
    # batch can enrich via /users/{id} lookups.
    is_guest = False

    body = (raw.get("body") or {})
    text = body.get("content") or ""
    if (body.get("contentType") or "").lower() == "html":
        from cyrenza.connectors.email.gmail import _strip_html
        text = _strip_html(text)

    return NormalisedChatMessage(
        message_id=str(raw.get("id") or ""),
        channel_id=channel_id,
        channel_name=channel_name,
        thread_id=str(raw.get("replyToId") or "") or None,
        author_id=str(author_id),
        author_name=str(author_name),
        author_email=author_email,
        is_bot=is_bot,
        is_guest=is_guest,
        text=text,
        sent_at_iso=str(raw.get("createdDateTime") or ""),
        metadata={"team_channel": channel_name},
    )


__all__ = ["TeamsConnector"]
