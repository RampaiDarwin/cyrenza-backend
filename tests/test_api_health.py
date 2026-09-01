"""Tests for GET /health endpoint."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest


@pytest.fixture(autouse=True)
def _hermetic_dependency_probes(monkeypatch):
    """Contract tests must not wait on developer-machine infrastructure."""

    from cyrenza.routers import health as health_module

    monkeypatch.setattr(
        health_module,
        "_probe_postgres",
        AsyncMock(return_value={"status": "up"}),
    )
    monkeypatch.setattr(
        health_module,
        "_probe_redis",
        AsyncMock(return_value={"status": "up"}),
    )
    monkeypatch.setattr(
        health_module,
        "_probe_weaviate",
        AsyncMock(return_value={"status": "up"}),
    )
    monkeypatch.setattr(
        health_module,
        "_probe_object_storage",
        AsyncMock(return_value={"status": "up"}),
    )
    monkeypatch.setattr(
        health_module,
        "_probe_clamav",
        AsyncMock(return_value={"status": "not_required"}),
    )


class TestHealthEndpoint:

    @pytest.mark.asyncio
    async def test_health_returns_200(self, test_client):
        resp = await test_client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert "status" in data
        assert "version" in data
        assert data["assistant"] == {
            "id": "cyrenza",
            "name": "Cyrenza",
            "specialization": "commercial_real_estate",
            "contract_version": "1.1.0",
        }
        assert data["cre_skills_loaded"] >= 1
        assert data["cre_skills_loaded"] >= 0
        assert "review_controls_loaded" not in data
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

    @pytest.mark.asyncio
    async def test_health_includes_live_brain_probe(self, test_client):
        """/health must surface a real embeddings probe + chat-provider state —
        not just 'is a key set'. This is the visibility fix for a dead brain."""
        data = (await test_client.get("/health")).json()
        checks = data["checks"]
        assert "embeddings" in checks and "status" in checks["embeddings"]
        assert "chat" in checks and "configured" in checks["chat"]
        # back-compat boolean must mirror the new chat.configured flag
        assert checks["llm_configured"] == checks["chat"]["configured"]


class TestReadinessEndpoint:

    @pytest.mark.asyncio
    async def test_readyz_shape_and_code_consistency(self, test_client):
        """/readyz returns 503 when the brain is down, 200 when serve-ready —
        and the HTTP code must always agree with the body's `ready` verdict."""
        resp = await test_client.get("/readyz")
        assert resp.status_code in (200, 503)
        data = resp.json()
        assert isinstance(data["ready"], bool)
        for key in ("postgres", "embeddings", "chat_configured"):
            assert key in data["checks"]
        for key in (
            "redis",
            "weaviate",
            "object_storage",
            "clamav",
            "runtime",
        ):
            assert key in data["checks"]
        # the code is the contract an orchestrator acts on — it must match
        assert resp.status_code == (200 if data["ready"] else 503)

    @pytest.mark.asyncio
    async def test_deployed_readiness_requires_preflight_and_workers(
        self,
        test_client,
        monkeypatch,
    ):
        from cyrenza.observability.runtime_readiness import RUNTIME_READINESS
        from cyrenza.observability.task_manager import TASK_MANAGER
        from cyrenza.routers import health as health_module

        monkeypatch.setattr(health_module.settings, "environment", "production")
        monkeypatch.setattr(
            health_module,
            "_probe_postgres",
            AsyncMock(return_value={"status": "up"}),
        )
        monkeypatch.setattr(
            health_module,
            "_probe_redis",
            AsyncMock(return_value={"status": "up"}),
        )
        monkeypatch.setattr(
            health_module,
            "_probe_weaviate",
            AsyncMock(return_value={"status": "up"}),
        )
        monkeypatch.setattr(
            health_module,
            "_probe_object_storage",
            AsyncMock(return_value={"status": "up"}),
        )
        monkeypatch.setattr(
            health_module,
            "_probe_clamav",
            AsyncMock(return_value={"status": "up"}),
        )
        monkeypatch.setattr(
            health_module,
            "_probe_embeddings",
            AsyncMock(return_value={"status": "up"}),
        )
        monkeypatch.setattr(health_module, "_chat_configured", lambda _settings: True)
        monkeypatch.setattr(
            TASK_MANAGER,
            "active_names",
            lambda: {"scheduler_loop", "connector_sync_engine"},
        )
        monkeypatch.setattr(
            RUNTIME_READINESS,
            "is_fresh_and_ready",
            lambda _name, *, max_age: max_age > 0,
        )
        test_client._transport.app.state.operational_preflight = {
            "clamav": "ready",
            "parser_isolation": "ready",
            "startup_recovery": "ready",
        }

        ready = await test_client.get("/readyz")
        assert ready.status_code == 200

        monkeypatch.setattr(
            TASK_MANAGER,
            "active_names",
            lambda: {"scheduler_loop"},
        )
        not_ready = await test_client.get("/readyz")
        assert not_ready.status_code == 503
        assert not_ready.json()["checks"]["runtime"]["workers"][
            "connector_sync_engine"
        ] == "down"
