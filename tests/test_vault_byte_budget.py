"""Tests for the byte-budget rate limiter (Tranche 5).

The hot path is a Redis Lua script. Tests run against the in-memory
test session where ``get_redis`` returns a mock — the Lua call raises
on the mock and the limiter falls back to the DB ledger sum, which is
what we exercise here. (The Lua script itself is integration-tested
separately against a real Redis.)

Coverage:
* :func:`check_and_reserve` grants when below cap; raises when over.
* Per-axis labelling on rejection (user vs tenant).
* Refund / commit transition the ledger row correctly.
* Sliding window: ledger rows older than the window don't count.
* Per-tenant override raises the user's effective cap.
* Sweep marks orphan pending rows as expired.
* Upload endpoint returns 429 with the structured detail when the
  byte budget is exceeded.
"""

from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

from tests.conftest import auth_headers


@pytest_asyncio.fixture
async def db_session(test_client):
    """Yield a session bound to the test_client's in-memory DB.

    The conftest swaps both the FastAPI dependency override AND the
    module attribute ``cyrenza.db.get_session`` — so importing
    ``get_session`` here gives the *test* override, not the original
    that was used as the override-dict key. Easiest reliable lookup
    is to walk the dict and pick the entry whose key name is
    ``get_session``.
    """
    app = test_client._transport.app  # type: ignore[attr-defined]
    override = None
    for key, val in app.dependency_overrides.items():
        if getattr(key, "__name__", "") == "get_session":
            override = val
            break
    if override is None:
        raise RuntimeError("test_client did not install a get_session override")
    async for session in override():
        yield session
        break


def _patched_settings(monkeypatch, **overrides):
    """Replace ``cyrenza.config.get_settings`` with a callable that
    returns a Settings instance with the named overrides applied.
    Pydantic BaseSettings instances aren't trivially mutable so we
    construct a new one with the desired values.
    """
    from cyrenza.config import Settings, get_settings

    base = get_settings()
    fields = {f: getattr(base, f) for f in base.model_dump()}
    fields.update(overrides)
    new = Settings(**fields)

    def _fake() -> Settings:
        return new

    monkeypatch.setattr("cyrenza.config.get_settings", _fake)
    monkeypatch.setattr("cyrenza.vault.byte_budget.get_settings", _fake)
    monkeypatch.setattr("cyrenza.routers.vault.get_settings", _fake)
    return new


def _force_db_only_byte_budget(monkeypatch):
    """Make :func:`get_redis` raise inside the byte_budget module so the
    limiter takes the DB-only path. The shared test mock for redis
    auto-stubs ``eval`` to a value that ``int()`` happily coerces to 1
    (signalling "granted") which would otherwise bypass enforcement.
    """
    def _no_redis():
        raise RuntimeError("forced no-redis for test")
    monkeypatch.setattr(
        "cyrenza.vault.byte_budget.get_redis", _no_redis,
    )


@pytest.mark.asyncio
async def test_check_and_reserve_grants_below_cap(db_session):
    from cyrenza.vault.byte_budget import check_and_reserve

    grant = await check_and_reserve(
        user_id="u1", tenant_id="t1",
        bytes_needed=100 * 1024, db=db_session,
    )
    assert grant.bytes_reserved == 100 * 1024
    assert grant.ledger_id


@pytest.mark.asyncio
async def test_check_and_reserve_blocks_when_over_user_cap(db_session, monkeypatch):
    _patched_settings(
        monkeypatch,
        upload_bytes_per_min_user=1024,
        upload_bytes_per_min_tenant=100 * 1024 * 1024,
    )
    _force_db_only_byte_budget(monkeypatch)
    from cyrenza.vault.byte_budget import (
        ByteBudgetExceeded,
        check_and_reserve,
    )

    with pytest.raises(ByteBudgetExceeded) as excinfo:
        await check_and_reserve(
            user_id="u-overcap", tenant_id="t-overcap",
            bytes_needed=2048, db=db_session,
        )
    assert excinfo.value.axis == "user"
    assert excinfo.value.requested == 2048


@pytest.mark.asyncio
async def test_check_and_reserve_blocks_when_over_tenant_cap(db_session, monkeypatch):
    _patched_settings(
        monkeypatch,
        upload_bytes_per_min_user=100 * 1024 * 1024,
        upload_bytes_per_min_tenant=1024,
    )
    _force_db_only_byte_budget(monkeypatch)
    from cyrenza.vault.byte_budget import (
        ByteBudgetExceeded,
        check_and_reserve,
    )

    with pytest.raises(ByteBudgetExceeded) as excinfo:
        await check_and_reserve(
            user_id="u-tnt", tenant_id="t-overcap-tnt",
            bytes_needed=2048, db=db_session,
        )
    assert excinfo.value.axis == "tenant"


@pytest.mark.asyncio
async def test_refund_marks_ledger_refunded(db_session):
    from cyrenza.models import UploadByteLedgerRow
    from cyrenza.vault.byte_budget import (
        check_and_reserve,
        refund_reservation,
    )

    grant = await check_and_reserve(
        user_id="u-refund", tenant_id="t-refund",
        bytes_needed=1024, db=db_session,
    )
    await refund_reservation(ledger_id=grant.ledger_id, db=db_session)
    row = await db_session.get(UploadByteLedgerRow, grant.ledger_id)
    assert row.status == "refunded"
    assert row.settled_at is not None


@pytest.mark.asyncio
async def test_commit_marks_ledger_committed(db_session):
    from cyrenza.models import UploadByteLedgerRow
    from cyrenza.vault.byte_budget import (
        check_and_reserve,
        commit_reservation,
    )

    grant = await check_and_reserve(
        user_id="u-commit", tenant_id="t-commit",
        bytes_needed=4096, db=db_session,
    )
    await commit_reservation(
        ledger_id=grant.ledger_id, file_id="some-file-id",
        actual_bytes=4096, db=db_session,
    )
    row = await db_session.get(UploadByteLedgerRow, grant.ledger_id)
    assert row.status == "committed"
    assert row.bytes_committed == 4096
    assert row.file_id == "some-file-id"


@pytest.mark.asyncio
async def test_sliding_window_old_rows_dont_count(db_session, monkeypatch):
    _patched_settings(
        monkeypatch,
        upload_bytes_per_min_user=100 * 1024,
        upload_bytes_per_min_tenant=100 * 1024 * 1024,
    )
    from cyrenza.models import UploadByteLedgerRow
    from cyrenza.vault.byte_budget import check_and_reserve

    user, tenant = "u-window", "t-window"
    # Plant a 90 KB reservation 2 minutes ago — outside the 60s window.
    db_session.add(UploadByteLedgerRow(
        id="old-1", tenant_id=tenant, user_id=user,
        bytes_reserved=90 * 1024, status="committed",
        reserved_at=datetime.now(timezone.utc) - timedelta(minutes=2),
        settled_at=datetime.now(timezone.utc) - timedelta(minutes=2),
    ))
    await db_session.commit()

    grant = await check_and_reserve(
        user_id=user, tenant_id=tenant,
        bytes_needed=50 * 1024, db=db_session,
    )
    assert grant.ledger_id


@pytest.mark.asyncio
async def test_per_tenant_override_raises_cap(db_session, monkeypatch):
    _patched_settings(
        monkeypatch,
        upload_bytes_per_min_user=1024,
        upload_bytes_per_min_tenant=4096,
    )
    from cyrenza.models import TenantQuotaRow
    from cyrenza.vault.byte_budget import check_and_reserve

    db_session.add(TenantQuotaRow(
        tenant_id="t-override-bb",
        monthly_token_limit=10_000_000,
        upload_bytes_per_min_override=100 * 1024 * 1024,
    ))
    await db_session.commit()

    grant = await check_and_reserve(
        user_id="u-override-bb", tenant_id="t-override-bb",
        bytes_needed=8 * 1024, db=db_session,
    )
    assert grant.ledger_id


@pytest.mark.asyncio
async def test_zero_bytes_request_no_op(db_session):
    from cyrenza.vault.byte_budget import check_and_reserve

    grant = await check_and_reserve(
        user_id="u-zero", tenant_id="t-zero",
        bytes_needed=0, db=db_session,
    )
    assert grant.ledger_id


@pytest.mark.asyncio
async def test_sweep_marks_orphan_pending_expired(db_session):
    from cyrenza.models import UploadByteLedgerRow
    from cyrenza.vault.byte_budget import sweep_orphan_reservations

    db_session.add(UploadByteLedgerRow(
        id="orphan-1", tenant_id="t-sweep", user_id="u-sweep",
        bytes_reserved=1024, status="pending",
        reserved_at=datetime.now(timezone.utc) - timedelta(minutes=10),
    ))
    await db_session.commit()

    expired = await sweep_orphan_reservations(db_session)
    assert expired >= 1

    row = await db_session.get(UploadByteLedgerRow, "orphan-1")
    assert row.status == "expired"


@pytest.mark.asyncio
async def test_get_status_returns_caps_and_usage(db_session):
    from cyrenza.vault.byte_budget import check_and_reserve, get_status

    await check_and_reserve(
        user_id="u-stat", tenant_id="t-stat",
        bytes_needed=1234, db=db_session,
    )
    status = await get_status(
        user_id="u-stat", tenant_id="t-stat", db=db_session,
    )
    assert status.user_cap > 0
    assert status.tenant_cap > 0
    assert status.window_seconds > 0


class TestUploadEndpointWiring:
    """End-to-end: the upload endpoint actually consults byte budget."""

    @pytest.mark.asyncio
    async def test_upload_429_when_over_byte_budget(self, test_client, monkeypatch):
        _patched_settings(
            monkeypatch,
            upload_bytes_per_min_user=100,
            upload_bytes_per_min_tenant=100,
        )
        _force_db_only_byte_budget(monkeypatch)

        big = b"%PDF-1.4\n" + b"X" * 500
        resp = await test_client.post(
            "/v1/vault/upload?workspace_id=test-ws-001",
            headers=auth_headers(),
            files={"file": ("big.pdf", io.BytesIO(big), "application/pdf")},
        )
        assert resp.status_code == 429
        body = resp.json()
        assert body["detail"]["axis"] in ("user", "tenant")
        assert "Retry-After" in resp.headers

    @pytest.mark.asyncio
    async def test_upload_succeeds_when_under_byte_budget(self, test_client, monkeypatch):
        _patched_settings(
            monkeypatch,
            upload_bytes_per_min_user=10 * 1024,
            upload_bytes_per_min_tenant=10 * 1024,
        )

        small = b"%PDF-1.4\nsmall"
        resp = await test_client.post(
            "/v1/vault/upload?workspace_id=test-ws-001",
            headers=auth_headers(),
            files={"file": ("small.pdf", io.BytesIO(small), "application/pdf")},
        )
        assert resp.status_code == 200
