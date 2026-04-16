"""Tests for GET /health endpoint."""

from __future__ import annotations

import pytest


class TestHealthEndpoint:

    @pytest.mark.asyncio
    async def test_health_returns_200(self, test_client):
        resp = await test_client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert "status" in data
        assert "version" in data
        assert "agents_loaded" in data
        assert data["agents_loaded"] >= 1  # agent_registry has 3 test agents
        assert data["version"] == "4.0.0"

    @pytest.mark.asyncio
    async def test_health_includes_checks(self, test_client):
        resp = await test_client.get("/health")
        data = resp.json()
        assert "checks" in data
        checks = data["checks"]
        assert "postgres" in checks
        assert "redis" in checks
        assert "llm_configured" in checks
