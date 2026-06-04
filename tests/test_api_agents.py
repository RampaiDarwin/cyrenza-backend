"""Tests for GET /v1/agents and GET /v1/models endpoints."""

from __future__ import annotations

import pytest

from tests.conftest import auth_headers


class TestListAgents:

    @pytest.mark.asyncio
    async def test_list_agents_requires_auth(self, test_client):
        resp = await test_client.get("/v1/agents")
        # In test env (not development), no credentials → 401 or dev bypass
        # Since ENVIRONMENT=test (not development), should fail without auth
        assert resp.status_code in (401, 403)

    @pytest.mark.asyncio
    async def test_list_agents_with_auth(self, test_client):
        resp = await test_client.get("/v1/agents", headers=auth_headers())
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, list)
        assert len(data) >= 1

    @pytest.mark.asyncio
    async def test_list_agents_filter_by_industry(self, test_client):
        resp = await test_client.get(
            "/v1/agents?industry=finance", headers=auth_headers(),
        )
        assert resp.status_code == 200
        data = resp.json()
        for agent in data:
            assert agent["industry"] == "finance"

    @pytest.mark.asyncio
    async def test_list_agents_response_shape(self, test_client):
        resp = await test_client.get("/v1/agents", headers=auth_headers())
        data = resp.json()
        if data:
            agent = data[0]
            assert "agent_id" in agent
            assert "name" in agent
            assert "industry" in agent
            assert "archetype" in agent
            assert "tools" in agent


class TestGetAgent:

    @pytest.mark.asyncio
    async def test_get_agent_found(self, test_client):
        resp = await test_client.get(
            "/v1/agents/test-analyst", headers=auth_headers(),
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["agent_id"] == "test-analyst"
        assert data["name"] == "Test Financial Analyst"

    @pytest.mark.asyncio
    async def test_get_agent_not_found(self, test_client):
        resp = await test_client.get(
            "/v1/agents/nonexistent-agent", headers=auth_headers(),
        )
        assert resp.status_code == 404


class TestListModels:

    @pytest.mark.asyncio
    async def test_list_models_with_auth(self, test_client):
        resp = await test_client.get("/v1/models", headers=auth_headers())
        assert resp.status_code == 200
        data = resp.json()
        assert "models" in data
        assert "tiers" in data
        assert len(data["models"]) > 0

    @pytest.mark.asyncio
    async def test_model_response_shape(self, test_client):
        resp = await test_client.get("/v1/models", headers=auth_headers())
        data = resp.json()
        model = data["models"][0]
        assert "model_id" in model
        assert "provider" in model
        assert "context_window" in model
        assert "supports_tools" in model
