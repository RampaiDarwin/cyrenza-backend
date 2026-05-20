"""Tests for the vault_analyze_folder meta-tool (Tranche 6 Phase C)."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.models import VaultFileRow, VaultFolderRow
from cyrenza.tools.base import ToolContext, ToolResult
from cyrenza.tools.vault_analyze_folder import VaultAnalyzeFolderTool

TENANT = "t-vaf"
WORKSPACE = "ws-vaf"
USER = "u-vaf"


async def _seed_folder_with_files(db_session, n_files: int = 3):
    folder = VaultFolderRow(
        id=str(uuid.uuid4()), tenant_id=TENANT, workspace_id=WORKSPACE,
        parent_id=None, name="Pipeline", path="Pipeline", owner_id=USER,
    )
    db_session.add(folder)
    for i in range(n_files):
        db_session.add(VaultFileRow(
            id=f"vaf-{i}", tenant_id=TENANT, workspace_id=WORKSPACE,
            filename=f"cv_{i}.pdf", document_type="pdf",
            size_bytes=100, storage_path=f"s/vaf-{i}.pdf",
            owner_id=USER, folder_id=folder.id,
        ))
    await db_session.flush()
    return folder


def _ctx(db_session):
    return ToolContext(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        db=db_session, redis=None, agent_name="hr-talent",
    )


@pytest.mark.asyncio
async def test_requires_folder_id(db_session, monkeypatch):
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    tool = VaultAnalyzeFolderTool()
    result = await tool.execute({"analysis_brief": "Shortlist CVs."}, _ctx(db_session))
    assert result.is_error
    assert "folder_id" in (result.error_message or "").lower()


@pytest.mark.asyncio
async def test_requires_analysis_brief(db_session, monkeypatch):
    folder = await _seed_folder_with_files(db_session, 2)
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    tool = VaultAnalyzeFolderTool()
    result = await tool.execute({"folder_id": folder.id}, _ctx(db_session))
    assert result.is_error
    assert "analysis_brief" in (result.error_message or "").lower()


@pytest.mark.asyncio
async def test_empty_folder_404(db_session, monkeypatch):
    # Folder exists but no files.
    empty = VaultFolderRow(
        id="fld-empty", tenant_id=TENANT, workspace_id=WORKSPACE,
        parent_id=None, name="Empty", path="Empty", owner_id=USER,
    )
    db_session.add(empty)
    await db_session.flush()
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    tool = VaultAnalyzeFolderTool()
    result = await tool.execute(
        {"folder_id": empty.id, "analysis_brief": "X"},
        _ctx(db_session),
    )
    assert result.is_error


@pytest.mark.asyncio
async def test_dispatches_to_batch_process(db_session, monkeypatch):
    folder = await _seed_folder_with_files(db_session, 3)
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))

    class FakeBatch:
        async def execute(self, args, ctx):
            assert sorted(args["file_ids"]) == sorted(["vaf-0", "vaf-1", "vaf-2"])
            assert args["instruction"].startswith("Shortlist")
            assert args["generate_spreadsheet"] is True
            return ToolResult.success({
                "artifact_id": "a-1", "title": "CV Shortlist", "format": "xlsx",
            })

    monkeypatch.setattr("cyrenza.tools.registry.get_tool",
                        lambda name: FakeBatch() if name == "batch_process" else None)

    tool = VaultAnalyzeFolderTool()
    result = await tool.execute(
        {
            "folder_id": folder.id,
            "analysis_brief": "Shortlist the top candidates by seniority.",
            "output_format": "xlsx",
        },
        _ctx(db_session),
    )
    assert not result.is_error
    assert result.data.get("via") == "vault_analyze_folder"
    assert result.data.get("source_folder_id") == folder.id
    assert result.data.get("source_file_count") == 3


@pytest.mark.asyncio
async def test_surfaces_batch_error(db_session, monkeypatch):
    folder = await _seed_folder_with_files(db_session, 2)
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))

    class FakeBatch:
        async def execute(self, args, ctx):
            return ToolResult.error("planner blew up", code="batch_plan_failed")

    monkeypatch.setattr("cyrenza.tools.registry.get_tool",
                        lambda name: FakeBatch() if name == "batch_process" else None)

    tool = VaultAnalyzeFolderTool()
    result = await tool.execute(
        {"folder_id": folder.id, "analysis_brief": "do the thing"},
        _ctx(db_session),
    )
    assert result.is_error
    assert "planner" in (result.error_message or "").lower()


@pytest.mark.asyncio
async def test_output_format_switches_xlsx_flag(db_session, monkeypatch):
    folder = await _seed_folder_with_files(db_session, 2)
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))

    captured = {}
    class FakeBatch:
        async def execute(self, args, ctx):
            captured.update(args)
            return ToolResult.success({"artifact_id": "a1"})
    monkeypatch.setattr("cyrenza.tools.registry.get_tool",
                        lambda name: FakeBatch() if name == "batch_process" else None)

    tool = VaultAnalyzeFolderTool()
    await tool.execute(
        {"folder_id": folder.id, "analysis_brief": "Z", "output_format": "docx"},
        _ctx(db_session),
    )
    assert captured["generate_spreadsheet"] is False


@pytest.mark.asyncio
async def test_registered_in_tool_registry():
    from cyrenza.tools.registry import init_tool_registry
    r = init_tool_registry()
    t = r.get("vault_analyze_folder")
    assert t is not None
    assert t.name == "vault_analyze_folder"


@pytest.mark.asyncio
async def test_parameters_schema_is_well_formed():
    tool = VaultAnalyzeFolderTool()
    schema = tool.parameters
    assert schema["type"] == "object"
    required = set(schema["required"])
    assert required == {"folder_id", "analysis_brief"}
    # output_format enum for FE codegen safety.
    output_format = schema["properties"]["output_format"]
    assert set(output_format.get("enum", [])) >= {"docx", "xlsx", "pdf"}


@pytest.mark.asyncio
async def test_description_points_agent_at_large_n_cases():
    """The description must tell the agent when this tool is right —
    agents read descriptions to decide between tools."""
    tool = VaultAnalyzeFolderTool()
    d = tool.description.lower()
    assert "folder" in d
    assert "batch" in d or "cross-document" in d
    # Must clearly position it against the alternatives.
    assert "vault_fetch_file" in d
    assert "vault_search" in d


@pytest.mark.asyncio
async def test_missing_batch_tool_returns_internal(db_session, monkeypatch):
    folder = await _seed_folder_with_files(db_session, 2)
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    monkeypatch.setattr("cyrenza.tools.registry.get_tool",
                        lambda name: None)

    tool = VaultAnalyzeFolderTool()
    result = await tool.execute(
        {"folder_id": folder.id, "analysis_brief": "x"},
        _ctx(db_session),
    )
    assert result.is_error
    assert "batch_process" in (result.error_message or "").lower()
