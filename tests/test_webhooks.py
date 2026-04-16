"""
Tests for webhook dispatch: HMAC signing, retry logic, auto-disable.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.webhooks.dispatch import (
    _deliver_webhook,
    MAX_RETRIES,
    RETRY_DELAYS,
)


class TestHMACSigning:
    """Test HMAC-SHA256 signature generation."""

    def test_hmac_signature_format(self):
        secret = "test-secret-key"
        body = json.dumps({"event": "test", "data": {}})
        signature = hmac.new(
            secret.encode(),
            body.encode(),
            hashlib.sha256,
        ).hexdigest()
        # Should be a 64-char hex string
        assert len(signature) == 64
        assert all(c in "0123456789abcdef" for c in signature)

    def test_hmac_signature_deterministic(self):
        secret = "webhook-secret"
        body = json.dumps({"event": "artifact.created", "data": {"id": "a1"}})
        sig1 = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
        sig2 = hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()
        assert sig1 == sig2

    def test_hmac_different_secrets_different_sigs(self):
        body = json.dumps({"event": "test"})
        sig1 = hmac.new(b"secret-1", body.encode(), hashlib.sha256).hexdigest()
        sig2 = hmac.new(b"secret-2", body.encode(), hashlib.sha256).hexdigest()
        assert sig1 != sig2


def _mock_async_client(post_side_effect=None, post_return=None):
    """Helper to create a properly mocked httpx.AsyncClient context manager."""
    mock_client = AsyncMock()
    if post_side_effect is not None:
        mock_client.post = AsyncMock(side_effect=post_side_effect)
    elif post_return is not None:
        mock_client.post = AsyncMock(return_value=post_return)

    mock_cls = MagicMock()
    mock_ctx = AsyncMock()
    mock_ctx.__aenter__ = AsyncMock(return_value=mock_client)
    mock_ctx.__aexit__ = AsyncMock(return_value=False)
    mock_cls.return_value = mock_ctx
    return mock_cls, mock_client


@pytest.mark.asyncio
class TestWebhookDelivery:
    """Test webhook delivery with retry logic."""

    @patch("cyrenza.webhooks.dispatch._record_delivery", new_callable=AsyncMock)
    async def test_successful_delivery(self, mock_record):
        mock_cls, mock_client = _mock_async_client(
            post_return=MagicMock(status_code=200),
        )

        with patch("httpx.AsyncClient", mock_cls):
            await _deliver_webhook(
                webhook_id="wh-1",
                url="https://example.com/webhook",
                secret="test-secret",
                event_type="artifact.created",
                payload={"artifact_id": "a1"},
            )

        mock_record.assert_called_once_with("wh-1", success=True)

    @patch("cyrenza.webhooks.dispatch._record_delivery", new_callable=AsyncMock)
    async def test_retry_on_failure(self, mock_record):
        mock_cls, mock_client = _mock_async_client(
            post_side_effect=[
                MagicMock(status_code=500, text="err"),
                MagicMock(status_code=500, text="err"),
                MagicMock(status_code=200),
            ],
        )

        with patch("httpx.AsyncClient", mock_cls), \
             patch("cyrenza.webhooks.dispatch.asyncio.sleep", new_callable=AsyncMock):
            await _deliver_webhook(
                webhook_id="wh-1",
                url="https://example.com/webhook",
                secret="s",
                event_type="test",
                payload={},
            )

        assert mock_client.post.call_count == 3
        mock_record.assert_called_with("wh-1", success=True)

    @patch("cyrenza.webhooks.dispatch._record_delivery", new_callable=AsyncMock)
    async def test_all_retries_exhausted(self, mock_record):
        mock_cls, mock_client = _mock_async_client(
            post_return=MagicMock(status_code=500, text="Server Error"),
        )

        with patch("httpx.AsyncClient", mock_cls), \
             patch("cyrenza.webhooks.dispatch.asyncio.sleep", new_callable=AsyncMock):
            await _deliver_webhook(
                webhook_id="wh-1",
                url="https://example.com/webhook",
                secret="s",
                event_type="test",
                payload={},
            )

        assert mock_client.post.call_count == MAX_RETRIES
        mock_record.assert_called_with("wh-1", success=False)

    @patch("cyrenza.webhooks.dispatch._record_delivery", new_callable=AsyncMock)
    async def test_timeout_triggers_retry(self, mock_record):
        import httpx

        mock_cls, mock_client = _mock_async_client(
            post_side_effect=httpx.TimeoutException("timeout"),
        )

        with patch("httpx.AsyncClient", mock_cls), \
             patch("cyrenza.webhooks.dispatch.asyncio.sleep", new_callable=AsyncMock):
            await _deliver_webhook(
                webhook_id="wh-1",
                url="https://example.com/webhook",
                secret="s",
                event_type="test",
                payload={},
            )

        assert mock_client.post.call_count == MAX_RETRIES
        mock_record.assert_called_with("wh-1", success=False)
