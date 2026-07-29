"""Test helper for simulating a successful asynchronous Vault scan."""

from __future__ import annotations

from datetime import UTC, datetime


async def mark_vault_file_clean(test_client, file_id: str) -> None:
    from cyrenza.models import VaultFileRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        row = await session.get(VaultFileRow, file_id)
        assert row is not None
        row.status = "ready"
        row.security_status = "clean"
        row.security_scan_engine = "test-scanner"
        row.security_scanned_at = datetime.now(UTC)
        await session.commit()
