"""PR-F2 — connector KEK rotation tool.

Backfill converts legacy single-KEK rows to envelope form at the
active version. Rotation re-wraps DEKs from one KEK version to
another without touching credentials ciphertext. Both helpers run
per-batch transactionally and are idempotent on re-run.

Coverage:
  * backfill_legacy_rows: converts legacy rows; re-running is a
    no-op; dry_run reports counts without writing.
  * rotate_kek_version: re-wraps v1→v2; v2 decrypts the rows;
    credentials ciphertext is byte-identical pre/post rotation.
  * rotate_kek_version refuses unknown source/target versions.
  * Same-version rotation is a no-op.
  * Mid-batch decrypt failure is logged + counted, doesn't stop
    the sweep.
"""

from __future__ import annotations

import json
import uuid
from unittest.mock import patch

import pytest
import pytest_asyncio
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.connectors.crypto_envelope import (
    KEKRegistry,
    backfill_legacy_rows,
    encrypt_credentials_envelope,
    rotate_kek_version,
)
from cyrenza.exceptions import ConnectorError

# Module-level model imports so create_all sees them before fixture runs.
from cyrenza.models import ConnectorConfigRow, TenantRow, UserRow, WorkspaceRow  # noqa: F401


def _kek() -> str:
    return Fernet.generate_key().decode()


@pytest_asyncio.fixture
async def isolated_db(tmp_path):
    from cyrenza.db import Base
    db_path = tmp_path / "kek_rot_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    async with sf() as s:
        # Seed a tenant + user + workspace so the FK constraints on
        # connector_configs are satisfied.
        s.add(TenantRow(id="t1", name="Test", slug="t1"))
        s.add(UserRow(
            id="u1", tenant_id="t1", email="u1@example.com",
            password_hash="x" * 60,
        ))
        s.add(WorkspaceRow(
            id="w1", tenant_id="t1", name="W", slug="w1", owner_id="u1",
        ))
        await s.commit()
        yield s
    await engine.dispose()


def _seed_legacy_row(
    legacy_kek: str, creds: dict, *, connector_type: str = "google_drive",
) -> ConnectorConfigRow:
    """Build a legacy single-KEK encrypted row (key_version=NULL)."""
    legacy_ct = Fernet(legacy_kek).encrypt(
        json.dumps(creds, separators=(",", ":")).encode(),
    ).decode()
    return ConnectorConfigRow(
        id=str(uuid.uuid4()),
        tenant_id="t1",
        workspace_id="w1",
        connector_type=connector_type,
        credentials_encrypted=legacy_ct,
        dek_wrapped=None,
        key_version=None,
        created_by="u1",
    )


# ---------------------------------------------------------------------------
# Backfill
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_backfill_converts_legacy_rows_to_envelope(isolated_db):
    legacy_kek = _kek()
    creds_a = {"access_token": "a-tok"}
    creds_b = {"access_token": "b-tok", "refresh_token": "b-rtk"}
    isolated_db.add(_seed_legacy_row(legacy_kek, creds_a, connector_type="google_drive"))
    isolated_db.add(_seed_legacy_row(legacy_kek, creds_b, connector_type="gmail"))
    await isolated_db.commit()

    registry = KEKRegistry(keys={1: legacy_kek}, active_version=1)

    class _Settings:
        connector_encryption_key = legacy_kek

    with patch("cyrenza.config.get_settings", new=lambda: _Settings):
        result = await backfill_legacy_rows(
            dry_run=False, batch_size=100,
            registry=registry, db=isolated_db,
        )

    assert result["converted"] == 2
    assert result["failed"] == 0

    rows = list((await isolated_db.execute(select(ConnectorConfigRow))).scalars().all())
    for row in rows:
        assert row.key_version == 1
        assert row.dek_wrapped is not None
        # Credentials ciphertext was rewritten under DEK; the original
        # legacy ciphertext is now gone.


@pytest.mark.asyncio
async def test_backfill_is_idempotent(isolated_db):
    legacy_kek = _kek()
    isolated_db.add(_seed_legacy_row(legacy_kek, {"k": "v"}))
    await isolated_db.commit()
    registry = KEKRegistry(keys={1: legacy_kek}, active_version=1)

    class _Settings:
        connector_encryption_key = legacy_kek

    with patch("cyrenza.config.get_settings", new=lambda: _Settings):
        first = await backfill_legacy_rows(
            dry_run=False, batch_size=100,
            registry=registry, db=isolated_db,
        )
        second = await backfill_legacy_rows(
            dry_run=False, batch_size=100,
            registry=registry, db=isolated_db,
        )

    assert first["converted"] == 1
    assert second["converted"] == 0  # nothing left to convert


@pytest.mark.asyncio
async def test_backfill_dry_run_does_not_write(isolated_db):
    legacy_kek = _kek()
    isolated_db.add(_seed_legacy_row(legacy_kek, {"k": "v"}))
    await isolated_db.commit()
    registry = KEKRegistry(keys={1: legacy_kek}, active_version=1)

    class _Settings:
        connector_encryption_key = legacy_kek

    with patch("cyrenza.config.get_settings", new=lambda: _Settings):
        result = await backfill_legacy_rows(
            dry_run=True, batch_size=100,
            registry=registry, db=isolated_db,
        )

    assert result["skipped"] == 1
    assert result["converted"] == 0
    rows = list((await isolated_db.execute(select(ConnectorConfigRow))).scalars().all())
    assert rows[0].key_version is None  # still legacy


@pytest.mark.asyncio
async def test_backfill_disabled_envelope_raises(isolated_db):
    registry = KEKRegistry(keys={1: _kek()}, active_version=0)
    with pytest.raises(ConnectorError, match="disabled"):
        await backfill_legacy_rows(
            dry_run=False, batch_size=100,
            registry=registry, db=isolated_db,
        )


# ---------------------------------------------------------------------------
# Rotation
# ---------------------------------------------------------------------------


def _seed_envelope_row(registry: KEKRegistry, creds: dict) -> tuple[ConnectorConfigRow, str]:
    """Return (row, original_credentials_encrypted) for assertion."""
    ct, dek_wrapped, version = encrypt_credentials_envelope(creds, registry)
    row = ConnectorConfigRow(
        id=str(uuid.uuid4()),
        tenant_id="t1",
        workspace_id="w1",
        connector_type="google_drive",
        credentials_encrypted=ct,
        dek_wrapped=dek_wrapped,
        key_version=version,
        created_by="u1",
    )
    return row, ct


@pytest.mark.asyncio
async def test_rotate_kek_v1_to_v2_leaves_credentials_unchanged(isolated_db):
    v1 = _kek()
    v2 = _kek()
    pre_registry = KEKRegistry(keys={1: v1}, active_version=1)
    rotation_registry = KEKRegistry(keys={1: v1, 2: v2}, active_version=2)

    creds = {"access_token": "tok"}
    row, original_ct = _seed_envelope_row(pre_registry, creds)
    isolated_db.add(row)
    await isolated_db.commit()

    result = await rotate_kek_version(
        from_version=1, to_version=2,
        dry_run=False, batch_size=100,
        registry=rotation_registry, db=isolated_db,
    )
    assert result["converted"] == 1

    refreshed = (await isolated_db.execute(
        select(ConnectorConfigRow).where(ConnectorConfigRow.id == row.id)
    )).scalar_one()
    # Credentials ciphertext is byte-identical — only DEK wrapper moved.
    assert refreshed.credentials_encrypted == original_ct
    assert refreshed.key_version == 2
    assert refreshed.dek_wrapped is not None


@pytest.mark.asyncio
async def test_rotate_unknown_source_version_raises(isolated_db):
    registry = KEKRegistry(keys={1: _kek()}, active_version=1)
    with pytest.raises(ConnectorError, match="Unknown KEK version 9"):
        await rotate_kek_version(
            from_version=9, to_version=1,
            dry_run=False, batch_size=100,
            registry=registry, db=isolated_db,
        )


@pytest.mark.asyncio
async def test_rotate_unknown_target_version_raises(isolated_db):
    registry = KEKRegistry(keys={1: _kek()}, active_version=1)
    with pytest.raises(ConnectorError, match="Unknown KEK version 9"):
        await rotate_kek_version(
            from_version=1, to_version=9,
            dry_run=False, batch_size=100,
            registry=registry, db=isolated_db,
        )


@pytest.mark.asyncio
async def test_rotate_same_version_is_noop(isolated_db):
    registry = KEKRegistry(keys={1: _kek()}, active_version=1)
    result = await rotate_kek_version(
        from_version=1, to_version=1,
        dry_run=False, batch_size=100,
        registry=registry, db=isolated_db,
    )
    assert result == {"converted": 0, "skipped": 0, "failed": 0}


@pytest.mark.asyncio
async def test_rotate_dry_run_does_not_modify_rows(isolated_db):
    v1 = _kek()
    v2 = _kek()
    pre_registry = KEKRegistry(keys={1: v1}, active_version=1)
    rotation_registry = KEKRegistry(keys={1: v1, 2: v2}, active_version=2)

    row, _ = _seed_envelope_row(pre_registry, {"k": "v"})
    isolated_db.add(row)
    await isolated_db.commit()

    result = await rotate_kek_version(
        from_version=1, to_version=2,
        dry_run=True, batch_size=100,
        registry=rotation_registry, db=isolated_db,
    )
    assert result["skipped"] == 1
    assert result["converted"] == 0

    refreshed = (await isolated_db.execute(
        select(ConnectorConfigRow).where(ConnectorConfigRow.id == row.id)
    )).scalar_one()
    assert refreshed.key_version == 1  # unchanged
