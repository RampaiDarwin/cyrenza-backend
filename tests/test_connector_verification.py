"""A configured connector is not verified until provider and Vault proof exist."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from cyrenza.connectors.base import ConnectionStatus
from cyrenza.connectors.selection import ConnectedSourceItem, ConnectedSourcePage


async def _seed_connector(db_session, *, suffix: str, with_ingestion: bool):
    from cyrenza.models import (
        ConnectorConfigRow,
        ConnectorSyncLogRow,
        TenantRow,
        UserRow,
        VaultFileRow,
        WorkspaceRow,
    )

    tenant_id = f"tenant-verify-{suffix}"
    workspace_id = f"workspace-verify-{suffix}"
    user_id = f"user-verify-{suffix}"
    connector_id = f"connector-verify-{suffix}"
    db_session.add_all([
        TenantRow(id=tenant_id, name="Verify", slug=f"verify-{suffix}"),
        UserRow(
            id=user_id,
            tenant_id=tenant_id,
            email=f"{suffix}@example.com",
            username=f"verify-{suffix}",
            password_hash="test",
            role="admin",
            status="active",
        ),
        WorkspaceRow(
            id=workspace_id,
            tenant_id=tenant_id,
            name="Verification",
            slug=f"verification-{suffix}",
            owner_id=user_id,
        ),
    ])
    await db_session.flush()
    config = ConnectorConfigRow(
        id=connector_id,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        connector_type="google_drive",
        display_name="Google Drive",
        credentials_encrypted="encrypted",
        created_by=user_id,
    )
    db_session.add(config)
    await db_session.flush()
    if with_ingestion:
        db_session.add_all([
            ConnectorSyncLogRow(
                id=f"sync-verify-{suffix}",
                connector_id=connector_id,
                tenant_id=tenant_id,
                status="success",
                files_synced=1,
                files_failed=0,
                total_bytes=100,
                started_at=config.created_at,
                completed_at=config.created_at,
            ),
            VaultFileRow(
                id=f"file-verify-{suffix}",
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                filename="rent-roll.xlsx",
                document_type="xlsx",
                size_bytes=100,
                storage_path=f"test/{suffix}/rent-roll.xlsx",
                status="ready",
                security_status="clean",
                indexing_status="indexed",
                owner_id=user_id,
                metadata_={
                    "source_connector": "google_drive",
                    "source_connector_id": connector_id,
                    "provenance_source": "connector_sync",
                },
            ),
        ])
    await db_session.flush()
    return config, user_id


def _provider(monkeypatch):
    connector = SimpleNamespace(
        test_connection=AsyncMock(return_value=ConnectionStatus(
            connected=True,
            message="Google Drive reachable",
            details={"email": "connected@example.com", "access_token": "secret"},
        )),
    )
    registry = SimpleNamespace(instantiate=lambda _connector_type: connector)
    monkeypatch.setattr(
        "cyrenza.connectors.registry.get_connector_registry",
        lambda: registry,
    )
    pages = [
        ConnectedSourcePage(
            items=[ConnectedSourceItem(
                resource_id="file-1",
                name="Rent Roll",
                item_type="file",
                is_container=False,
            )],
            next_cursor="page-2",
        ),
        ConnectedSourcePage(
            items=[ConnectedSourceItem(
                resource_id="file-2",
                name="Operating Statement",
                item_type="file",
                is_container=False,
            )],
        ),
    ]
    browse = AsyncMock(side_effect=pages)
    monkeypatch.setattr(
        "cyrenza.connectors.selection.browse_connected_source", browse,
    )
    return connector, browse


@pytest.mark.asyncio
async def test_connector_requires_end_to_end_observed_ingestion(
    db_session, monkeypatch,
) -> None:
    from cyrenza.connectors.verification import verify_configured_connector

    config, user_id = await _seed_connector(
        db_session, suffix="complete", with_ingestion=True,
    )
    connector, browse = _provider(monkeypatch)

    report = await verify_configured_connector(
        db_session,
        config=config,
        user_id=user_id,
        redis=AsyncMock(),
        encryption_key="key",
    )

    assert report["status"] == "verified"
    assert report["proof_level"] == "end_to_end_observed"
    assert {check["status"] for check in report["checks"]} <= {
        "passed", "not_applicable",
    }
    health = next(
        check for check in report["checks"]
        if check["check"] == "credential_health"
    )
    assert health["details"] == {"email": "connected@example.com"}
    assert config.verification_status == "verified"
    connector.test_connection.assert_awaited_once()
    assert browse.await_count == 2


@pytest.mark.asyncio
async def test_connector_health_does_not_replace_sync_and_provenance_proof(
    db_session, monkeypatch,
) -> None:
    from cyrenza.connectors.verification import verify_configured_connector

    config, user_id = await _seed_connector(
        db_session, suffix="health-only", with_ingestion=False,
    )
    _provider(monkeypatch)

    report = await verify_configured_connector(
        db_session,
        config=config,
        user_id=user_id,
        redis=AsyncMock(),
        encryption_key="key",
    )

    assert report["status"] == "partial"
    assert report["proof_level"] == "credential_and_read_validated"
    states = {check["check"]: check["status"] for check in report["checks"]}
    assert states["credential_health"] == "passed"
    assert states["read_scope"] == "passed"
    assert states["sync_execution"] == "not_observed"
    assert states["provenance_persistence"] == "not_observed"
    assert config.verification_status == "partial"
