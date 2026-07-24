"""PR1.A3 — output adapter SSRF rejection.

The Slack adapter's webhook mode receives an arbitrary ``webhook_url``
from the user's destination config and POSTs to it. Without a SSRF
guard, an attacker can target loopback, private subnets, or cloud
metadata endpoints (e.g. ``http://169.254.169.254/latest/meta-data``)
to exfiltrate internal data or pivot.

This file covers the Slack adapter; the CI gate
``test_adapters_validate_external_urls.py`` extends the same invariant
to every other adapter that accepts a URL from user config.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.adapters.slack import SlackAdapter


@pytest.mark.asyncio
async def test_slack_webhook_blocks_loopback():
    adapter = SlackAdapter()
    result = await adapter.push(
        artifact_bytes=b"x",
        artifact_metadata={"title": "T", "format": "docx", "size_bytes": 1},
        destination_config={"webhook_url": "http://127.0.0.1/hooks/foo"},
    )
    assert result.success is False
    assert "rejected" in result.message.lower() or "private" in result.message.lower() \
        or "localhost" in result.message.lower()


@pytest.mark.asyncio
async def test_slack_webhook_blocks_cloud_metadata():
    adapter = SlackAdapter()
    result = await adapter.push(
        artifact_bytes=b"x",
        artifact_metadata={"title": "T", "format": "docx", "size_bytes": 1},
        destination_config={
            "webhook_url": "http://169.254.169.254/latest/meta-data/iam/security-credentials/",
        },
    )
    assert result.success is False
    assert "rejected" in result.message.lower() or "private" in result.message.lower() \
        or "internal" in result.message.lower()


@pytest.mark.asyncio
async def test_slack_webhook_blocks_private_subnet():
    adapter = SlackAdapter()
    result = await adapter.push(
        artifact_bytes=b"x",
        artifact_metadata={"title": "T", "format": "docx", "size_bytes": 1},
        destination_config={"webhook_url": "https://10.0.0.1/services/T0/B1/abc"},
    )
    assert result.success is False


@pytest.mark.asyncio
async def test_slack_webhook_allows_public_host():
    """A normal public Slack webhook URL should pass the guard. We mock
    the actual POST so the test runs without network."""
    adapter = SlackAdapter()

    async def _mock_post(*args, **kwargs):
        class _Resp:
            status_code = 200
            text = "ok"
        return _Resp()

    # Note: validate_external_url performs a real DNS lookup on hooks.slack.com,
    # so this test requires network. Skip if unresolvable.
    import socket
    try:
        socket.gethostbyname("hooks.slack.com")
    except socket.gaierror:
        pytest.skip("DNS unavailable in this environment")

    with patch("httpx.AsyncClient.post", new=AsyncMock(side_effect=_mock_post)):
        result = await adapter.push(
            artifact_bytes=b"x",
            artifact_metadata={"title": "T", "format": "docx", "size_bytes": 1},
            destination_config={
                "webhook_url": "https://hooks.slack.com/services/T0/B1/abc",
            },
        )
    assert result.success is True, result.message
