"""Tests for upload throughput lift (Tranche 4 PR-C).

* Bulk cap raised from 20 → 100 (default; configurable + per-tenant override).
* Per-user concurrent semaphore (default 8) returns 429 with Retry-After=5.
* Per-tenant override via TenantQuotaRow.bulk_max_override.
"""

from __future__ import annotations

import io
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from tests.conftest import auth_headers


def _pdf(tag: str = "x") -> bytes:
    return f"%PDF-1.4\n{tag}".encode()


class TestBulkUploadCap:

    @pytest.mark.asyncio
    async def test_bulk_100_files_succeeds(self, test_client):
        files = [
            ("files", (f"f{i}.pdf", io.BytesIO(_pdf(str(i))), "application/pdf"))
            for i in range(100)
        ]
        resp = await test_client.post(
            "/v1/vault/upload/bulk?workspace_id=test-ws-001",
            headers=auth_headers(),
            files=files,
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["uploaded"] == 100
        assert body["failed"] == 0

    @pytest.mark.asyncio
    async def test_bulk_101_files_rejected(self, test_client):
        files = [
            ("files", (f"f{i}.pdf", io.BytesIO(_pdf(str(i))), "application/pdf"))
            for i in range(101)
        ]
        resp = await test_client.post(
            "/v1/vault/upload/bulk?workspace_id=test-ws-001",
            headers=auth_headers(),
            files=files,
        )
        assert resp.status_code == 400
        assert "Too many files" in resp.json()["detail"]

    @pytest.mark.asyncio
    async def test_per_tenant_override_raises_cap(self, test_client):
        from cyrenza.models import TenantQuotaRow

        # Get the test session via the same dict-walk trick.
        app = test_client._transport.app  # type: ignore[attr-defined]
        override = None
        for key, val in app.dependency_overrides.items():
            if getattr(key, "__name__", "") == "get_session":
                override = val
                break
        assert override is not None

        async for sess in override():
            sess.add(TenantQuotaRow(
                tenant_id="test-tenant-456",
                monthly_token_limit=10_000_000,
                bulk_max_override=200,  # raise cap
            ))
            await sess.commit()
            break

        # 150 files (over the default 100) should now succeed.
        files = [
            ("files", (f"o{i}.pdf", io.BytesIO(_pdf(str(i))), "application/pdf"))
            for i in range(150)
        ]
        resp = await test_client.post(
            "/v1/vault/upload/bulk?workspace_id=test-ws-001",
            headers=auth_headers(),
            files=files,
        )
        assert resp.status_code == 200
        assert resp.json()["uploaded"] == 150


class TestSeparateUploadRateBucket:
    """The upload-bucket request-count limit (120 req/min/user default)
    is independent from the chat-bucket limit (20 req/min/user). We
    can't easily exercise the Redis-backed counter in tests since it's
    auto-mocked, but we can confirm the prefix-routing logic kicks in
    on the right paths.
    """

    @pytest.mark.asyncio
    async def test_upload_path_uses_upload_bucket(self, test_client, monkeypatch):
        # Spy on which rate-limit helper the middleware invokes.
        called: list[str] = []

        async def _spy_upload(user_id, tenant_id):
            called.append("upload")

        async def _spy_user(user_id, tenant_id):
            called.append("user")

        async def _spy_tenant(tenant_id):
            called.append("tenant")

        monkeypatch.setattr(
            "cyrenza.auth.middleware._check_upload_rate_limit", _spy_upload,
        )
        monkeypatch.setattr(
            "cyrenza.auth.middleware._check_user_rate_limit", _spy_user,
        )
        monkeypatch.setattr(
            "cyrenza.auth.middleware._check_tenant_rate_limit", _spy_tenant,
        )

        await test_client.post(
            "/v1/vault/upload?workspace_id=test-ws-001",
            headers=auth_headers(),
            files={"file": ("a.pdf", io.BytesIO(_pdf()), "application/pdf")},
        )

        assert "upload" in called
        # Default (chat/auth) bucket should NOT have been hit.
        assert "user" not in called
        assert "tenant" not in called


class TestConcurrencySemaphoreSettings:
    """The per-user concurrent-upload semaphore shape. We don't actually
    fire concurrent requests against the same TestClient — that's
    unreliable on the in-memory transport — but we can pin the
    config + GC behaviour."""

    @pytest.mark.asyncio
    async def test_semaphore_initialises_with_settings_cap(self, test_client):
        from cyrenza.config import get_settings
        from cyrenza.routers.vault import (
            _get_upload_semaphore,
            _upload_semaphore_caps,
        )

        _get_upload_semaphore("t-sem", "u-sem")
        assert _upload_semaphore_caps[("t-sem", "u-sem")] == (
            get_settings().vault_concurrent_uploads_per_user
        )

    @pytest.mark.asyncio
    async def test_idle_semaphore_gc_removes_unheld(self, test_client):
        from cyrenza.routers.vault import (
            _get_upload_semaphore,
            _upload_semaphores,
            gc_idle_upload_semaphores,
        )
        _get_upload_semaphore("t-gc", "u-gc")
        assert ("t-gc", "u-gc") in _upload_semaphores

        # Force-age the idle marker.
        from cyrenza.routers.vault import _upload_semaphore_last_use
        _upload_semaphore_last_use[("t-gc", "u-gc")] = 0
        await gc_idle_upload_semaphores(idle_after_seconds=60)
        assert ("t-gc", "u-gc") not in _upload_semaphores

    @pytest.mark.asyncio
    async def test_single_upload_releases_slot_and_retains_recovery_row_when_budget_commit_fails(
        self, test_client, monkeypatch,
    ):
        """Every failure after object storage remains recoverable and unlocks."""
        from sqlalchemy import select

        from cyrenza.models import PendingIngestionRow, VaultFileRow
        from cyrenza.routers.vault import (
            _get_upload_semaphore,
            _upload_semaphore_caps,
        )

        grant = SimpleNamespace(ledger_id="post-store-failure-grant")
        monkeypatch.setattr(
            "cyrenza.vault.byte_budget.check_and_reserve",
            AsyncMock(return_value=grant),
        )
        monkeypatch.setattr(
            "cyrenza.vault.byte_budget.commit_reservation",
            AsyncMock(side_effect=RuntimeError("ledger unavailable")),
        )

        with pytest.raises(RuntimeError, match="ledger unavailable"):
            await test_client.post(
                "/v1/vault/upload?workspace_id=test-ws-001",
                headers=auth_headers(),
                files={"file": (
                    "recoverable.pdf",
                    io.BytesIO(_pdf("recoverable")),
                    "application/pdf",
                )},
            )

        semaphore = _get_upload_semaphore(
            "test-tenant-456", "test-user-123",
        )
        assert semaphore._value == _upload_semaphore_caps[
            ("test-tenant-456", "test-user-123")
        ]

        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            file_row = await session.scalar(select(VaultFileRow).where(
                VaultFileRow.filename == "recoverable.pdf",
            ))
            assert file_row is not None
            pending = await session.scalar(select(PendingIngestionRow).where(
                PendingIngestionRow.file_id == file_row.id,
            ))
            assert pending is not None
            assert pending.status == "pending"


class TestEffectiveBulkMax:

    @pytest.mark.asyncio
    async def test_default_bulk_max_returned(self, test_client):
        from cyrenza.config import get_settings
        from cyrenza.routers.vault import _effective_bulk_max

        app = test_client._transport.app  # type: ignore[attr-defined]
        override = None
        for key, val in app.dependency_overrides.items():
            if getattr(key, "__name__", "") == "get_session":
                override = val
                break

        async for sess in override():
            cap = await _effective_bulk_max("test-tenant-456", sess)
            assert cap == get_settings().vault_bulk_upload_max
            break

    @pytest.mark.asyncio
    async def test_override_bulk_max_returned(self, test_client):
        from cyrenza.models import TenantQuotaRow
        from cyrenza.routers.vault import _effective_bulk_max

        app = test_client._transport.app  # type: ignore[attr-defined]
        override = None
        for key, val in app.dependency_overrides.items():
            if getattr(key, "__name__", "") == "get_session":
                override = val
                break

        async for sess in override():
            sess.add(TenantQuotaRow(
                tenant_id="test-tenant-456",
                monthly_token_limit=10_000_000,
                bulk_max_override=42,
            ))
            await sess.commit()
            cap = await _effective_bulk_max("test-tenant-456", sess)
            assert cap == 42
            break
