"""The Assistant asks Vault an evidence question, not retrieval CRUD."""

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.tools.base import ToolContext, ToolResult
from cyrenza.tools.vault_evidence import VaultEvidenceTool


def _context(*, attached: tuple[str, ...] = ()) -> ToolContext:
    return ToolContext(
        tenant_id="tenant",
        workspace_id="workspace",
        user_id="user",
        db=AsyncMock(),
        redis=AsyncMock(),
        vault_file_ids=attached,
        enforce_authorization=False,
    )


def test_model_contract_contains_no_retrieval_actions() -> None:
    properties = VaultEvidenceTool().parameters["properties"]
    assert "action" not in properties
    assert "semantic" not in properties
    assert "offset" not in properties
    assert "top_k" not in properties


@pytest.mark.asyncio
async def test_attached_file_is_read_from_the_instruction_context() -> None:
    tool = VaultEvidenceTool()
    with patch.object(
        tool._operations,
        "safe_execute",
        AsyncMock(return_value=ToolResult.success({"content": "Lease evidence"})),
    ) as execute:
        result = await tool.safe_execute(
            {
                "instruction": "What is the contractual expiry?",
                "query": "contractual expiry",
            },
            _context(attached=("file",)),
        )
    assert result.is_error is False
    assert execute.await_args.args[0] == {
        "action": "read_file",
        "file_id": "file",
        "query": "contractual expiry",
    }


@pytest.mark.asyncio
async def test_unresolved_evidence_question_searches_vault() -> None:
    tool = VaultEvidenceTool()
    with patch.object(
        tool._operations,
        "safe_execute",
        AsyncMock(return_value=ToolResult.success({"results": []})),
    ) as execute:
        result = await tool.safe_execute(
            {
                "instruction": "Find the anchor lease.",
                "query": "anchor lease",
            },
            _context(),
        )
    assert result.is_error is False
    assert execute.await_args.args[0] == {
        "action": "search",
        "query": "anchor lease",
        "limit": 20,
    }


@pytest.mark.asyncio
async def test_explicit_file_read_does_not_repeat_every_attachment() -> None:
    tool = VaultEvidenceTool()
    with patch.object(tool._operations, 'safe_execute', AsyncMock(return_value=ToolResult.success({'content': 'Beta terms'}))) as execute:
        result = await tool.safe_execute({'instruction': 'Read Beta only.', 'file_ids': ['beta']},
                                        _context(attached=('alpha', 'beta')))
    assert not result.is_error
    assert execute.await_count == 1
    assert execute.await_args.args[0]['file_id'] == 'beta'


@pytest.mark.asyncio
@pytest.mark.parametrize("explicit", [False, True])
async def test_collection_search_does_not_silently_read_only_the_new_attachment(explicit):
    from types import SimpleNamespace

    context = _context(attached=("revised-alpha",))
    context.collection_id = "collection"
    files = [SimpleNamespace(id=identifier, status="ready", is_latest=True)
             for identifier in ("revised-alpha", "unchanged-beta")]
    tool = VaultEvidenceTool()
    with patch("cyrenza.collections.require_collection", AsyncMock(return_value=SimpleNamespace(id="collection"))), \
         patch("cyrenza.collections.collection_files", AsyncMock(return_value=(files, False))), \
         patch("cyrenza.collections.unresolved_collection_versions", AsyncMock(return_value=[])), \
         patch.object(tool._operations, "safe_execute", AsyncMock(return_value=ToolResult.success({"results": []}))) as execute:
        result = await tool.safe_execute({"instruction": "Find Beta's unchanged terms.", "query": "Beta Bank proposal",
            **({"file_ids": ["unchanged-beta"]} if explicit else {})}, context)
    assert not result.is_error
    if explicit:
        assert execute.await_args.args[0]["action"] == "read_file"
        assert execute.await_args.args[0]["file_id"] == "unchanged-beta"
    else:
        assert execute.await_args.args[0] == {"action": "search", "query": "Beta Bank proposal", "limit": 20}


@pytest.mark.asyncio
async def test_processing_search_uses_direct_reader_without_a_second_model_instruction():
    from unittest.mock import AsyncMock, patch

    from cyrenza.tools.base import ErrorCode, ToolContext, ToolResult
    from cyrenza.tools.vault_evidence import VaultEvidenceOperations

    ctx = ToolContext(tenant_id='tenant', workspace_id='workspace', user_id='user', db=AsyncMock(), redis=AsyncMock(), enforce_authorization=False)
    with patch('cyrenza.tools.vault_evidence.VaultFetchChunksTool.safe_execute', AsyncMock(return_value=ToolResult(
        is_error=True, error_code=ErrorCode.VALIDATION, data={'retrieval_state':'processing'}))), \
         patch('cyrenza.tools.vault_evidence.VaultFetchFileTool.safe_execute', AsyncMock(return_value=ToolResult.success({'content':'Exact source text','truncated':False}))) as direct:
        result = await VaultEvidenceOperations().safe_execute({'action':'read_file','file_id':'file','query':'Loan fees'},ctx)
    assert not result.is_error and result.data['content']=='Exact source text'
    assert result.data['retrieval_state']=='degraded'
    direct.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize('state', ['denied', 'failed'])
async def test_search_denial_or_outage_is_not_hidden_by_direct_read(state):
    from unittest.mock import AsyncMock, patch

    from cyrenza.tools.base import ToolContext, ToolResult
    from cyrenza.tools.vault_evidence import VaultEvidenceOperations

    ctx = ToolContext(tenant_id='tenant', workspace_id='workspace', user_id='user', db=AsyncMock(), redis=AsyncMock(), enforce_authorization=False)
    with patch('cyrenza.tools.vault_evidence.VaultFetchChunksTool.safe_execute', AsyncMock(return_value=ToolResult(is_error=True,data={'retrieval_state':state}))), \
         patch('cyrenza.tools.vault_evidence.VaultFetchFileTool.safe_execute', AsyncMock()) as direct:
        result = await VaultEvidenceOperations().safe_execute({'action':'read_file','file_id':'file','query':'Loan fees'},ctx)
    assert result.is_error
    direct.assert_not_awaited()
