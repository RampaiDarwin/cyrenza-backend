"""Tests for the three split vault-fetch tools (Tranche 7).

Covers ``vault_fetch_file`` (single-file / indexed-chunks / tabular),
``vault_fetch_chunks`` (query-scoped), and ``vault_fetch_folder``
(fan-out + soft/hard redirect behaviour).

The Weaviate + storage-backend dependencies are mocked — these tests
exercise dispatch logic, response shape, and the routing-redirect
behaviour. Reading real CSV / XLSX bytes is covered separately in
the tabular unit tests.
"""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock

import pytest

from cyrenza.models import VaultFileRow, VaultFolderRow
from cyrenza.tools.base import ToolContext
from cyrenza.tools.vault_fetch_chunks import VaultFetchChunksTool
from cyrenza.tools.vault_fetch_file import VaultFetchFileTool
from cyrenza.tools.vault_fetch_folder import VaultFetchFolderTool

TENANT = "t-fetch"
WORKSPACE = "ws-fetch"
USER = "u-fetch"


async def _seed_file(
    db_session, *, fid, doc_type="pdf", folder_id=None,
    indexed=True, filename=None,
):
    f = VaultFileRow(
        id=fid, tenant_id=TENANT, workspace_id=WORKSPACE,
        filename=filename or f"{fid}.{doc_type}",
        document_type=doc_type, size_bytes=500,
        storage_path=f"s/{fid}.{doc_type}",
        owner_id=USER, folder_id=folder_id,
        is_indexed=indexed,
    )
    db_session.add(f)
    await db_session.flush()
    return f


async def _seed_folder(db_session, *, name="Target", fid=None):
    folder = VaultFolderRow(
        id=fid or str(uuid.uuid4()),
        tenant_id=TENANT, workspace_id=WORKSPACE, parent_id=None,
        name=name, path=name, owner_id=USER,
    )
    db_session.add(folder)
    await db_session.flush()
    return folder


def _ctx(db_session):
    return ToolContext(
        tenant_id=TENANT, user_id=USER, workspace_id=WORKSPACE,
        db=db_session, redis=None,
    )


# ---------------------------------------------------------------
# vault_fetch_file
# ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_file_missing_file_id_400(db_session, monkeypatch):
    tool = VaultFetchFileTool()
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    result = await tool.execute({}, _ctx(db_session))
    assert result.is_error
    assert "file_id is required" in (result.error_message or "")


@pytest.mark.asyncio
async def test_file_single_file_mode(db_session, monkeypatch):
    await _seed_file(db_session, fid="f-solo", doc_type="txt")
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    monkeypatch.setattr("cyrenza.vault.reader.read_file_content",
                        AsyncMock(return_value="Hello world from the file."))
    monkeypatch.setattr("cyrenza.vault.storage.get_download_url",
                        AsyncMock(return_value="/download/f-solo"))

    tool = VaultFetchFileTool()
    result = await tool.execute({"file_id": "f-solo"}, _ctx(db_session))
    assert not result.is_error
    assert result.data["mode"] == "single_file"
    assert "Hello world" in result.data["content"]


@pytest.mark.asyncio
async def test_file_tabular_mode_for_csv(db_session, monkeypatch):
    await _seed_file(db_session, fid="f-csv", doc_type="csv")
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    async def chunks(*args, **kwargs):
        yield b"Name,Revenue\nAcme,100M\nCorp,200M\n"

    monkeypatch.setattr("cyrenza.vault.storage.file_chunk_iterator", chunks)
    monkeypatch.setattr("cyrenza.vault.storage.get_download_url",
                        AsyncMock(return_value="/download/f-csv"))

    tool = VaultFetchFileTool()
    result = await tool.execute({"file_id": "f-csv"}, _ctx(db_session))
    assert not result.is_error
    assert result.data["mode"] == "tabular"
    assert result.data["headers"] == ["Name", "Revenue"]
    assert len(result.data["rows"]) == 2
    assert result.data["rows"][0] == ["Acme", "100M"]


@pytest.mark.asyncio
async def test_file_unknown_file_404(db_session, monkeypatch):
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    tool = VaultFetchFileTool()
    result = await tool.execute({"file_id": "nope"}, _ctx(db_session))
    assert result.is_error
    assert "not found" in (result.error_message or "").lower()


@pytest.mark.asyncio
async def test_file_cross_tenant_denied(db_session, monkeypatch):
    other = VaultFileRow(
        id="f-other", tenant_id="other-tenant", workspace_id=WORKSPACE,
        filename="x.txt", document_type="txt", size_bytes=10,
        storage_path="s/other.txt", owner_id="u-other",
    )
    db_session.add(other)
    await db_session.flush()
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    tool = VaultFetchFileTool()
    result = await tool.execute({"file_id": "f-other"}, _ctx(db_session))
    assert result.is_error


@pytest.mark.asyncio
async def test_file_truncates_at_max_chars(db_session, monkeypatch):
    await _seed_file(db_session, fid="f-big", doc_type="txt")
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    monkeypatch.setattr("cyrenza.vault.reader.read_file_content",
                        AsyncMock(return_value="A" * 100_000))
    monkeypatch.setattr("cyrenza.vault.storage.get_download_url",
                        AsyncMock(return_value="/download/f-big"))
    tool = VaultFetchFileTool()
    result = await tool.execute(
        {"file_id": "f-big", "max_chars": 50_000},
        _ctx(db_session),
    )
    assert not result.is_error
    assert result.data["truncated"] is True
    # 2026-05-19 — content is now prefixed with a
    # ``[SRC:file_id:file_id:0]\nfilename: <name>\n\n`` citation
    # seed so the agent can copy it verbatim into a [PROV:...]
    # marker. max_chars governs the BODY only; total length =
    # prefix + max_chars.
    assert "[SRC:" in result.data["content"]
    body = result.data["content"].split("\n\n", 1)[1]
    assert len(body) == 50_000


# ---------------------------------------------------------------
# vault_fetch_chunks
# ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_chunks_missing_file_id_400(db_session, monkeypatch):
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    tool = VaultFetchChunksTool()
    result = await tool.execute({"query": "anything"}, _ctx(db_session))
    assert result.is_error
    assert "file_id is required" in (result.error_message or "")


@pytest.mark.asyncio
async def test_chunks_missing_query_400(db_session, monkeypatch):
    await _seed_file(db_session, fid="c-miss", doc_type="pdf", indexed=True)
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    tool = VaultFetchChunksTool()
    result = await tool.execute({"file_id": "c-miss"}, _ctx(db_session))
    assert result.is_error
    assert "query is required" in (result.error_message or "")


@pytest.mark.asyncio
async def test_chunks_returns_top_k(db_session, monkeypatch):
    await _seed_file(db_session, fid="f-pdf", doc_type="pdf", indexed=True)
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    monkeypatch.setattr(
        "cyrenza.tools.vault.chunk_select.top_chunks_for_query",
        AsyncMock(return_value=[
            {"text": "Relevant chunk A", "score": 0.92, "chunk_index": 3,
             "chunk_id": "c1", "chunk_type": "standard"},
            {"text": "Relevant chunk B", "score": 0.88, "chunk_index": 5,
             "chunk_id": "c2", "chunk_type": "standard"},
        ]),
    )
    monkeypatch.setattr("cyrenza.vault.storage.get_download_url",
                        AsyncMock(return_value="/download/f-pdf"))

    tool = VaultFetchChunksTool()
    result = await tool.execute(
        {"file_id": "f-pdf", "query": "What does it say about X?"},
        _ctx(db_session),
    )
    assert not result.is_error
    assert result.data["mode"] == "query_scoped"
    assert len(result.data["chunks"]) == 2
    assert result.data["chunks"][0]["score"] >= result.data["chunks"][1]["score"]


@pytest.mark.asyncio
async def test_chunks_rejects_unindexed_file(db_session, monkeypatch):
    await _seed_file(db_session, fid="u-pdf", doc_type="pdf", indexed=False)
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    tool = VaultFetchChunksTool()
    result = await tool.execute(
        {"file_id": "u-pdf", "query": "anything"},
        _ctx(db_session),
    )
    assert result.is_error
    assert "not indexed" in (result.error_message or "").lower()
    assert "vault_fetch_file" in (result.error_message or "")


# ---------------------------------------------------------------
# vault_fetch_folder
# ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_folder_missing_folder_id_400(db_session, monkeypatch):
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    tool = VaultFetchFolderTool()
    result = await tool.execute({}, _ctx(db_session))
    assert result.is_error
    assert "folder_id is required" in (result.error_message or "")


@pytest.mark.asyncio
async def test_folder_small_folder(db_session, monkeypatch):
    folder = await _seed_folder(db_session, name="Small", fid="fld-small")
    for i in range(5):
        await _seed_file(db_session, fid=f"sm-{i}", folder_id=folder.id,
                         doc_type="pdf", indexed=False)
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    tool = VaultFetchFolderTool()
    result = await tool.execute({"folder_id": folder.id}, _ctx(db_session))
    assert not result.is_error
    assert result.data["mode"] == "folder_fanout"
    assert result.data["file_count"] == 5
    assert result.data.get("routing_redirected") is False


@pytest.mark.asyncio
async def test_folder_mid_folder_soft_redirect(db_session, monkeypatch):
    """21-100 files → fan-out + suggested_next_action hint."""
    folder = await _seed_folder(db_session, name="Mid", fid="fld-mid")
    for i in range(30):
        await _seed_file(db_session, fid=f"md-{i}", folder_id=folder.id,
                         doc_type="pdf", indexed=False)
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    tool = VaultFetchFolderTool()
    result = await tool.execute({"folder_id": folder.id}, _ctx(db_session))
    assert not result.is_error
    assert result.data["file_count"] == 30
    assert result.data.get("suggested_next_action")
    assert result.data["suggested_next_action"]["tool"] == "batch_process"
    assert len(result.data["files"]) == 20
    assert result.data["truncated_files"] == 10


@pytest.mark.asyncio
async def test_folder_big_folder_hard_refuse(db_session, monkeypatch):
    """>100 files → ToolResult.error with routing redirect."""
    folder = await _seed_folder(db_session, name="Big", fid="fld-big")
    for i in range(120):
        await _seed_file(db_session, fid=f"bg-{i}", folder_id=folder.id,
                         doc_type="pdf", indexed=False)
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    tool = VaultFetchFolderTool()
    result = await tool.execute({"folder_id": folder.id}, _ctx(db_session))
    assert result.is_error
    assert "batch_process" in (result.error_message or "").lower()


@pytest.mark.asyncio
async def test_folder_not_found(db_session, monkeypatch):
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    tool = VaultFetchFolderTool()
    result = await tool.execute({"folder_id": "no-such-folder"}, _ctx(db_session))
    assert result.is_error
    assert "not found" in (result.error_message or "").lower()


@pytest.mark.asyncio
async def test_folder_routing_response_shape_is_structured(db_session, monkeypatch):
    """Soft-redirect hint contains ``tool`` + ``reason`` +
    ``recommended_input`` keys so the agent can act mechanically."""
    folder = await _seed_folder(db_session, name="Hint", fid="fld-hint")
    for i in range(25):
        await _seed_file(db_session, fid=f"h-{i}", folder_id=folder.id,
                         doc_type="pdf", indexed=False)
    monkeypatch.setattr("cyrenza.tools.tool_audit.record_invocation",
                        AsyncMock(return_value=None))
    tool = VaultFetchFolderTool()
    result = await tool.execute({"folder_id": folder.id}, _ctx(db_session))
    sna = result.data["suggested_next_action"]
    assert set(sna.keys()) >= {"tool", "reason", "recommended_input"}
    assert sna["tool"] == "batch_process"


# ---------------------------------------------------------------
# Tabular parser unit tests (reused, shared across the three tools).
# ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_tabular_parser_handles_csv():
    from cyrenza.tools.vault.tabular import _parse_csv

    result = _parse_csv(b"h1,h2\nv1,v2\nv3,v4\n", max_rows=10)
    assert result["headers"] == ["h1", "h2"]
    assert result["rows"] == [["v1", "v2"], ["v3", "v4"]]
    assert result["row_count"] == 2
    assert result["truncated_rows"] == 0


@pytest.mark.asyncio
async def test_tabular_respects_max_rows():
    from cyrenza.tools.vault.tabular import _parse_csv

    data = b"a,b\n" + b"\n".join(f"{i},x".encode() for i in range(50)) + b"\n"
    result = _parse_csv(data, max_rows=10)
    assert result["row_count"] == 50
    assert len(result["rows"]) == 10
    assert result["truncated_rows"] == 40
