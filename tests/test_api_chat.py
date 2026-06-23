"""Tests for POST /v1/chat/completions endpoint."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from tests.conftest import auth_headers


class TestChatCompletions:

    @pytest.mark.asyncio
    async def test_requires_auth(self, test_client):
        resp = await test_client.post(
            "/v1/chat/completions",
            json={"message": "hello", "stream": False},
        )
        assert resp.status_code in (401, 403)

    @pytest.mark.asyncio
    async def test_requires_message(self, test_client):
        resp = await test_client.post(
            "/v1/chat/completions",
            headers=auth_headers(),
            json={"stream": False},
        )
        assert resp.status_code == 422  # Missing required field

    @pytest.mark.asyncio
    async def test_valid_request_accepted(self, test_client):
        """Valid chat request with auth and workspace reaches the pipeline."""
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)
        mock_redis.incr = AsyncMock(return_value=1)
        mock_redis.expire = AsyncMock(return_value=True)

        with patch("cyrenza.routers.chat.get_redis", return_value=mock_redis), \
             patch("cyrenza.db.get_redis", return_value=mock_redis):
            resp = await test_client.post(
                "/v1/chat/completions",
                headers=auth_headers(),
                json={
                    "message": "What is the debt-to-equity ratio?",
                    "stream": False,
                    "workspace_id": "test-ws-001",
                },
            )
            # Reaches pipeline (may fail internally without real LLM)
            assert resp.status_code != 401
            assert resp.status_code != 422

    @pytest.mark.asyncio
    async def test_workspace_access_validated(self, test_client):
        """Request with invalid workspace_id is rejected."""
        resp = await test_client.post(
            "/v1/chat/completions",
            headers=auth_headers(),
            json={
                "message": "hello",
                "stream": False,
                "workspace_id": "nonexistent-workspace",
            },
        )
        assert resp.status_code in (404, 403)
