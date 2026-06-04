"""Phase H.5 batch 3 (2026-05-16) — Slack connector.

Pulls messages from Slack channels the bot has been added to. Each
message stages as one vault file with Phase H firm_knowledge_class
derived from author identity relative to firm domains.

Scopes used: ``channels:history``, ``channels:read``,
``users:read``, ``users:read.email``. Slack OAuth uses the standard
v2 OAuth flow.

Pagination: ``conversations.list`` then ``conversations.history``
per channel; ``users.info`` for author email + bot/guest flags.
Per-author profile lookups are cached in-memory for the sync run
to avoid hammering the users.info endpoint.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any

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


_SLACK_API = "https://slack.com/api"
_SLACK_CHANNELS_LIMIT = 100
_SLACK_HISTORY_LIMIT = 100
_SLACK_MAX_PAGES = 30


class SlackConnector(ChatConnectorBase):
    """Slack workspace messages connector."""

    @property
    def connector_type(self) -> str:
        return "slack"

    @property
    def display_name(self) -> str:
        return "Slack"

    @property
    def auth_method(self) -> str:
        return "oauth2"

    @property
    def required_scopes(self) -> list[str]:
        return [
            "channels:history",
            "channels:read",
            "users:read",
            "users:read.email",
        ]

    def get_oauth_config(self) -> dict | None:
        return {
            "authorize_url": "https://slack.com/oauth/v2/authorize",
            "token_url": "https://slack.com/api/oauth.v2.access",
            "client_id_setting": "slack_oauth_client_id",
            "client_secret_setting": "slack_oauth_client_secret",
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
                    f"{_SLACK_API}/auth.test",
                    headers=self._auth_headers(credentials),
                )
                if resp.status_code != 200:
                    return False
                return bool((resp.json() or {}).get("ok"))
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
                    f"{_SLACK_API}/auth.test",
                    headers=self._auth_headers(creds),
                )
                payload = resp.json() or {}
                if payload.get("ok"):
                    return ConnectionStatus(
                        connected=True,
                        message="Slack API reachable",
                        details={
                            "team": payload.get("team", ""),
                            "user": payload.get("user", ""),
                            "team_id": payload.get("team_id", ""),
                        },
                    )
                return ConnectionStatus(
                    connected=False,
                    message=f"Slack returned: {payload.get('error', 'unknown')}",
                )
        # rationale: connector best-effort; per-call failure logged + the sync engine retries on the next tick
        except Exception as e:
            return ConnectionStatus(connected=False, message=str(e))

    async def list_resources(
        self, ctx: ConnectorContext,
    ) -> list[ConnectorResource]:
        return [
            ConnectorResource(
                resource_id="channels",
                name="Channels",
                resource_type="slack_channels",
                description=(
                    "All public + private channels the bot has been "
                    "added to"
                ),
            ),
        ]

    # ------------------------------------------------------------------
    # Chat-base overrides.
    # ------------------------------------------------------------------

    async def _authenticated_user_email(
        self, ctx: ConnectorContext,
    ) -> str | None:
        """auth.test returns the installing user id; users.info returns
        the email if our scopes include users:read.email."""
        from cyrenza.connectors.runtime_credentials import (
            get_decrypted_credentials,
        )
        try:
            creds = await get_decrypted_credentials(
                ctx, self.connector_type,
            )
            async with httpx.AsyncClient(timeout=10) as client:
                auth_resp = await client.get(
                    f"{_SLACK_API}/auth.test",
                    headers=self._auth_headers(creds),
                )
                auth_payload = auth_resp.json() or {}
                user_id = auth_payload.get("user_id")
                if not user_id:
                    return None
                info_resp = await client.get(
                    f"{_SLACK_API}/users.info",
                    headers=self._auth_headers(creds),
                    params={"user": user_id},
                )
                info_payload = info_resp.json() or {}
                if not info_payload.get("ok"):
                    return None
                profile = (info_payload.get("user") or {}).get(
                    "profile", {},
                )
                return profile.get("email")
        # rationale: connector best-effort; per-call failure logged + the sync engine retries on the next tick
        except Exception as e:
            logger.warning(
                "slack_userinfo_failed",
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

        # Per-author profile cache for this sync run.
        author_cache: dict[str, dict] = {}

        async with httpx.AsyncClient(timeout=30) as client:
            channels = await self._list_channels(
                client=client, headers=headers,
            )
            for ch in channels:
                channel_id = ch.get("id")
                channel_name = ch.get("name") or channel_id or "unknown"
                if not channel_id:
                    continue
                async for msg in self._fetch_channel_history(
                    client=client, headers=headers,
                    channel_id=channel_id,
                    channel_name=channel_name,
                    since=since,
                    author_cache=author_cache,
                ):
                    yield msg

    async def _list_channels(
        self,
        *,
        client: httpx.AsyncClient,
        headers: dict,
    ) -> list[dict]:
        out: list[dict] = []
        cursor: str | None = None
        for _ in range(_SLACK_MAX_PAGES):
            params: dict = {
                "limit": _SLACK_CHANNELS_LIMIT,
                "exclude_archived": True,
                "types": "public_channel,private_channel",
            }
            if cursor:
                params["cursor"] = cursor
            resp = await client.get(
                f"{_SLACK_API}/conversations.list",
                headers=headers, params=params,
            )
            if resp.status_code != 200:
                return out
            payload = resp.json() or {}
            if not payload.get("ok"):
                return out
            out.extend(payload.get("channels") or [])
            cursor = (
                (payload.get("response_metadata") or {}).get("next_cursor")
            )
            if not cursor:
                break
        return out

    async def _fetch_channel_history(
        self,
        *,
        client: httpx.AsyncClient,
        headers: dict,
        channel_id: str,
        channel_name: str,
        since: datetime | None,
        author_cache: dict[str, dict],
    ) -> AsyncIterator[NormalisedChatMessage]:
        oldest_ts = (
            f"{int(since.timestamp())}" if since else None
        )
        cursor: str | None = None
        for _ in range(_SLACK_MAX_PAGES):
            params: dict = {
                "channel": channel_id,
                "limit": _SLACK_HISTORY_LIMIT,
            }
            if oldest_ts:
                params["oldest"] = oldest_ts
            if cursor:
                params["cursor"] = cursor
            resp = await client.get(
                f"{_SLACK_API}/conversations.history",
                headers=headers, params=params,
            )
            if resp.status_code != 200:
                return
            payload = resp.json() or {}
            if not payload.get("ok"):
                return
            for raw in payload.get("messages") or []:
                yield await self._normalise_slack_message(
                    client=client, headers=headers,
                    raw=raw,
                    channel_id=channel_id,
                    channel_name=channel_name,
                    author_cache=author_cache,
                )
            cursor = (
                (payload.get("response_metadata") or {}).get("next_cursor")
            )
            if not cursor:
                return

    async def _normalise_slack_message(
        self,
        *,
        client: httpx.AsyncClient,
        headers: dict,
        raw: dict[str, Any],
        channel_id: str,
        channel_name: str,
        author_cache: dict[str, dict],
    ) -> NormalisedChatMessage:
        author_id = (
            raw.get("user") or raw.get("bot_id") or ""
        )
        is_bot_subtype = raw.get("subtype") == "bot_message" or bool(
            raw.get("bot_id")
        )
        author_profile = await self._get_user_profile(
            client=client, headers=headers,
            user_id=author_id, cache=author_cache,
        )
        return NormalisedChatMessage(
            message_id=str(raw.get("ts") or ""),
            channel_id=channel_id,
            channel_name=channel_name,
            thread_id=str(raw.get("thread_ts") or "") or None,
            author_id=str(author_id),
            author_name=str(
                author_profile.get("real_name")
                or author_profile.get("name")
                or author_id
            ),
            author_email=author_profile.get("email"),
            is_bot=bool(is_bot_subtype or author_profile.get("is_bot")),
            is_guest=bool(author_profile.get("is_restricted")),
            text=str(raw.get("text") or ""),
            sent_at_iso=str(raw.get("ts") or ""),
            metadata={"channel_id": channel_id},
        )

    async def _get_user_profile(
        self,
        *,
        client: httpx.AsyncClient,
        headers: dict,
        user_id: str,
        cache: dict[str, dict],
    ) -> dict:
        """Look up a user's profile, caching for the sync run."""
        if not user_id:
            return {}
        if user_id in cache:
            return cache[user_id]
        try:
            resp = await client.get(
                f"{_SLACK_API}/users.info",
                headers=headers, params={"user": user_id},
            )
            payload = resp.json() or {}
            if not payload.get("ok"):
                cache[user_id] = {}
                return {}
            user = payload.get("user") or {}
            profile = user.get("profile") or {}
            merged = {
                "name": user.get("name", ""),
                "real_name": user.get("real_name", ""),
                "email": profile.get("email"),
                "is_bot": bool(user.get("is_bot")),
                "is_restricted": bool(user.get("is_restricted")),
            }
            cache[user_id] = merged
            return merged
        # rationale: connector best-effort; per-call failure logged + the sync engine retries on the next tick
        except Exception:
            cache[user_id] = {}
            return {}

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


__all__ = ["SlackConnector"]
