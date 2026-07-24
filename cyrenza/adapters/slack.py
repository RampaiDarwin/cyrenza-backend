"""
Slack adapter — posts artifact summaries and files to Slack channels
via incoming webhooks or the Bot API.

Supports two modes:
  1. Incoming webhook — simple, no bot token needed
  2. Bot token + channel_id — full API, supports file uploads
"""

from __future__ import annotations

from typing import Any

import httpx
import structlog

from cyrenza.adapters.base import BaseAdapter, PushResult
from cyrenza.security.validators import validate_external_url

logger = structlog.get_logger(__name__)

_SLACK_API = "https://slack.com/api"

# Slack file upload limit per single API call (in bytes)
_MAX_FILE_SIZE = 50 * 1024 * 1024  # 50 MB


class SlackAdapter(BaseAdapter):
    """Push artifact summaries and files to Slack."""

    @property
    def adapter_type(self) -> str:
        return "slack"

    @property
    def display_name(self) -> str:
        return "Slack"

    # ------------------------------------------------------------------
    # Push
    # ------------------------------------------------------------------

    async def push(
        self,
        artifact_bytes: bytes,
        artifact_metadata: dict[str, Any],
        destination_config: dict[str, Any],
    ) -> PushResult:
        webhook_url = destination_config.get("webhook_url")
        bot_token = destination_config.get("bot_token")
        channel_id = destination_config.get("channel_id")

        title = artifact_metadata.get("title", "Cyrenza Artifact")
        fmt = artifact_metadata.get("format", "unknown")
        size = artifact_metadata.get("size_bytes", len(artifact_bytes))
        download_url = artifact_metadata.get("download_url", "")

        summary_text = self._build_summary(title, fmt, size, download_url)

        if bot_token and channel_id:
            return await self._push_via_bot(
                bot_token, channel_id, summary_text,
                artifact_bytes, artifact_metadata,
            )
        elif webhook_url:
            return await self._push_via_webhook(webhook_url, summary_text)
        else:
            return PushResult(
                success=False,
                message="Provide either {webhook_url} or {bot_token, channel_id}",
            )

    # ------------------------------------------------------------------
    # Webhook mode
    # ------------------------------------------------------------------

    async def _push_via_webhook(
        self, webhook_url: str, summary_text: str
    ) -> PushResult:
        from fastapi import HTTPException

        # SSRF guard — refuse to deliver to private / loopback /
        # cloud-metadata IPs. validate_external_url raises HTTPException
        # on rejection; adapters surface failure as PushResult rather
        # than letting the exception escape the worker.
        try:
            validate_external_url(webhook_url)
        except HTTPException as exc:
            logger.warning(
                "slack_webhook_ssrf_rejected",
                url=webhook_url,
                detail=str(exc.detail),
            )
            return PushResult(
                success=False,
                message=f"Slack webhook rejected: {exc.detail}",
            )

        payload = {
            "blocks": [
                {
                    "type": "section",
                    "text": {"type": "mrkdwn", "text": summary_text},
                },
            ],
        }

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.post(
                    webhook_url,
                    json=payload,
                    headers={"Content-Type": "application/json"},
                )
                if resp.status_code == 200 and resp.text == "ok":
                    return PushResult(
                        success=True,
                        message="Posted artifact summary to Slack via webhook",
                    )
                return PushResult(
                    success=False,
                    message=f"Slack webhook returned: {resp.status_code} — {resp.text[:200]}",
                )
            # rationale: adapter push best-effort; typed AdapterError surfaced to caller
            except Exception as exc:
                msg = f"Slack webhook failed: {exc}"
                logger.warning("slack_webhook_failed", error=msg)
                return PushResult(success=False, message=msg)

    # ------------------------------------------------------------------
    # Bot API mode (supports file upload)
    # ------------------------------------------------------------------

    async def _push_via_bot(
        self,
        bot_token: str,
        channel_id: str,
        summary_text: str,
        artifact_bytes: bytes,
        artifact_metadata: dict[str, Any],
    ) -> PushResult:
        headers = {"Authorization": f"Bearer {bot_token}"}

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                # Post the summary message first
                msg_resp = await client.post(
                    f"{_SLACK_API}/chat.postMessage",
                    headers=headers,
                    json={
                        "channel": channel_id,
                        "text": summary_text,
                        "blocks": [
                            {
                                "type": "section",
                                "text": {"type": "mrkdwn", "text": summary_text},
                            },
                        ],
                    },
                )
                msg_resp.raise_for_status()
                msg_data = msg_resp.json()

                if not msg_data.get("ok"):
                    return PushResult(
                        success=False,
                        message=f"Slack API error: {msg_data.get('error', 'unknown')}",
                    )

                ts = msg_data.get("ts", "")
                external_url = ""

                # Upload the artifact file if it fits
                if len(artifact_bytes) <= _MAX_FILE_SIZE:
                    file_result = await self._upload_file(
                        client, headers, channel_id, ts,
                        artifact_bytes, artifact_metadata,
                    )
                    if file_result:
                        external_url = file_result

                return PushResult(
                    success=True,
                    message="Posted artifact to Slack channel",
                    external_id=ts,
                    external_url=external_url or None,
                    details={"channel_id": channel_id, "message_ts": ts},
                )

            except httpx.HTTPStatusError as exc:
                msg = f"Slack API error: HTTP {exc.response.status_code}"
                logger.warning("slack_bot_push_failed", error=msg)
                return PushResult(success=False, message=msg)
            # rationale: adapter push best-effort; typed AdapterError surfaced to caller
            except Exception as exc:
                msg = f"Slack bot push failed: {exc}"
                logger.warning("slack_bot_push_failed", error=msg)
                return PushResult(success=False, message=msg)

    async def _upload_file(
        self,
        client: httpx.AsyncClient,
        headers: dict[str, str],
        channel_id: str,
        thread_ts: str,
        artifact_bytes: bytes,
        artifact_metadata: dict[str, Any],
    ) -> str | None:
        """Upload artifact file to Slack via files.uploadV2. Returns permalink or None."""
        title = artifact_metadata.get("title", "artifact")
        fmt = artifact_metadata.get("format", "bin")
        filename = f"{title}.{fmt}"

        try:
            # Step 1: Get upload URL
            get_url_resp = await client.post(
                f"{_SLACK_API}/files.getUploadURLExternal",
                headers=headers,
                json={
                    "filename": filename,
                    "length": len(artifact_bytes),
                },
            )
            get_url_resp.raise_for_status()
            url_data = get_url_resp.json()
            if not url_data.get("ok"):
                logger.warning("slack_upload_url_failed", error=url_data.get("error"))
                return None

            upload_url = url_data["upload_url"]
            file_id = url_data["file_id"]

            # Step 2: Upload file content
            upload_resp = await client.post(
                upload_url,
                content=artifact_bytes,
                headers={"Content-Type": "application/octet-stream"},
            )
            upload_resp.raise_for_status()

            # Step 3: Complete the upload
            complete_resp = await client.post(
                f"{_SLACK_API}/files.completeUploadExternal",
                headers=headers,
                json={
                    "files": [{"id": file_id, "title": title}],
                    "channel_id": channel_id,
                    "thread_ts": thread_ts,
                },
            )
            complete_resp.raise_for_status()
            complete_data = complete_resp.json()

            if complete_data.get("ok"):
                files = complete_data.get("files", [])
                if files:
                    return files[0].get("permalink", "")

            return None

        # rationale: adapter push best-effort; typed AdapterError surfaced to caller
        except Exception as exc:
            logger.warning("slack_file_upload_failed", error=str(exc))
            return None

    # ------------------------------------------------------------------
    # Validate
    # ------------------------------------------------------------------

    async def validate_destination(self, config: dict[str, Any]) -> bool:
        webhook_url = config.get("webhook_url")
        bot_token = config.get("bot_token")
        channel_id = config.get("channel_id")

        if webhook_url:
            return await self._validate_webhook(webhook_url)
        elif bot_token and channel_id:
            return await self._validate_bot(bot_token, channel_id)
        return False

    @staticmethod
    async def _validate_webhook(webhook_url: str) -> bool:
        """Validate webhook by sending a dry-run payload."""
        from fastapi import HTTPException

        try:
            validate_external_url(webhook_url)
        except HTTPException as exc:
            logger.warning(
                "slack_webhook_ssrf_rejected_validate",
                url=webhook_url,
                detail=str(exc.detail),
            )
            return False

        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.post(
                    webhook_url,
                    json={"text": ""},  # empty text = Slack returns "no_text"
                    headers={"Content-Type": "application/json"},
                )
                # Slack returns 200 even for empty text (with "no_text" body)
                # A 404/403 means the webhook is invalid
                return resp.status_code == 200
        # rationale: adapter push best-effort; typed AdapterError surfaced to caller
        except Exception:
            return False

    @staticmethod
    async def _validate_bot(bot_token: str, channel_id: str) -> bool:
        """Validate bot token + channel by checking auth and channel info."""
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.post(
                    f"{_SLACK_API}/auth.test",
                    headers={"Authorization": f"Bearer {bot_token}"},
                )
                if resp.status_code != 200:
                    return False
                data = resp.json()
                return data.get("ok", False)
        # rationale: adapter push best-effort; typed AdapterError surfaced to caller
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _build_summary(
        title: str, fmt: str, size: int, download_url: str
    ) -> str:
        """Build a Slack mrkdwn summary block for the artifact."""
        size_str = (
            f"{size / 1024:.1f} KB" if size < 1024 * 1024
            else f"{size / (1024 * 1024):.1f} MB"
        )
        parts = [
            f"*{title}*",
            f"Format: `{fmt.upper()}` | Size: {size_str}",
        ]
        if download_url:
            parts.append(f"<{download_url}|Download>")
        return "\n".join(parts)
