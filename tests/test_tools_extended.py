"""Low-level document machinery remains internal to domain tools and is tested directly."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.tools.base import ToolContext


def _ctx(db) -> ToolContext:
    return ToolContext(
        tenant_id="tenant", workspace_id="workspace", user_id="user",
        db=db, redis=AsyncMock(), conversation_id="conversation",
    )


def _file(**changes):
    values = {
        "id": "file", "filename": "rent-roll.xlsx", "tenant_id": "tenant",
        "workspace_id": "workspace", "storage_path": "vault/rent-roll.xlsx",
        "document_type": "pdf", "is_indexed": True, "size_bytes": 100,
        "page_count": 1, "status": "ready", "deleted_at": None,
    }
    values.update(changes)
    return MagicMock(**values)


@pytest.mark.asyncio
async def test_internal_vault_reader_preserves_source_marker() -> None:
    from cyrenza.tools.vault_fetch_file import VaultFetchFileTool

    db = AsyncMock()
    db.get.return_value = _file()
    with (
        patch("cyrenza.vault.reader.read_file_content", new=AsyncMock(return_value="Tenant A | 2030-01-01")),
        patch("cyrenza.vault.storage.get_download_url", new=AsyncMock(return_value="signed")),
    ):
        result = await VaultFetchFileTool().execute({"file_id": "file"}, _ctx(db))
    assert not result.is_error
    assert result.data["content"].startswith("[SRC:file:file:0]")


@pytest.mark.asyncio
async def test_internal_readers_enforce_tenant_isolation() -> None:
    from cyrenza.tools.vault_fetch_file import VaultFetchFileTool

    db = AsyncMock()
    db.get.return_value = _file(tenant_id="another-tenant")
    result = await VaultFetchFileTool().execute({"file_id": "file"}, _ctx(db))
    assert result.is_error
    assert "denied" in result.error_message.lower()


def test_low_level_machinery_is_not_in_the_assistant_registry() -> None:
    from cyrenza.tools.registry import init_tool_registry

    names = {tool.name for tool in init_tool_registry().list_all()}
    assert not {
        "vault_fetch_file", "document_extract", "batch_process",
        "create_artifact", "delegate_to_agent", "remember",
    }.intersection(names)
