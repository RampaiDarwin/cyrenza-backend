"""Phase I (2026-05-16) — Cyrenza-as-MCP-server tests.

Covers:

  1. JSON-RPC 2.0 protocol primitives — parse_request validation,
    response_result + response_error builders, notification
    handling.
  2. Dispatcher — initialize handshake, tools/list manifest,
    tools/call invocation + error path, unknown-method response,
    notification short-circuit.
  3. Tool surface — every registered MCP tool has the expected
    manifest shape; tool execute paths fail open with structured
    errors.
  4. HTTP transport — manifest endpoint returns server identity +
    capabilities; messages endpoint parses + dispatches; auth
    failures return 401 (not JSON-RPC error).
"""
from __future__ import annotations

import json

import pytest

from cyrenza.mcp_server.protocol import (
    METHOD_INITIALIZE,
    METHOD_TOOLS_CALL,
    METHOD_TOOLS_LIST,
    PROTOCOL_VERSION,
    SERVER_NAME,
    SERVER_VERSION,
    MCPError,
    MCPErrorCode,
    MCPRequest,
    parse_request,
    response_error,
    response_result,
)
from cyrenza.mcp_server.server import dispatch_request
from cyrenza.mcp_server.tools import MCP_TOOLS, MCPToolContext


@pytest.fixture(autouse=True)
def _init_agent_registry(real_agent_registry):
    """Bind the session-scoped real_agent_registry fixture into the
    module-level singleton ``cyrenza.agents.registry._registry`` so
    the MCP tool surface's ``list_specialists`` + ``invoke_specialist``
    paths can resolve specialists. The fixture is session-scoped so
    we only parse the 195 YAML files once across the suite."""
    from cyrenza.agents import registry as _registry_module
    _registry_module._registry = real_agent_registry
    yield
    # Don't tear down — other test files in the suite may rely on
    # the module-level singleton being populated.


# ---------------------------------------------------------------------------
# Protocol primitives.
# ---------------------------------------------------------------------------


def test_parse_request_accepts_valid_payload():
    raw = {
        "jsonrpc": "2.0", "method": "initialize",
        "params": {"protocolVersion": "2024-11-05"}, "id": 1,
    }
    req = parse_request(raw)
    assert req.jsonrpc == "2.0"
    assert req.method == "initialize"
    assert req.params == {"protocolVersion": "2024-11-05"}
    assert req.id == 1
    assert req.is_notification is False


def test_parse_request_treats_missing_id_as_notification():
    raw = {"jsonrpc": "2.0", "method": "tools/list"}
    req = parse_request(raw)
    assert req.is_notification is True


@pytest.mark.parametrize("bad", [
    None, [], "not a dict", 42,
])
def test_parse_request_rejects_non_object(bad):
    with pytest.raises(MCPError) as exc_info:
        parse_request(bad)
    assert exc_info.value.code == MCPErrorCode.INVALID_REQUEST


@pytest.mark.parametrize("missing_method", [
    {"jsonrpc": "2.0"},
    {"jsonrpc": "2.0", "method": ""},
    {"jsonrpc": "2.0", "method": 42},
])
def test_parse_request_rejects_bad_method(missing_method):
    with pytest.raises(MCPError) as exc_info:
        parse_request(missing_method)
    assert exc_info.value.code == MCPErrorCode.INVALID_REQUEST


def test_parse_request_rejects_wrong_jsonrpc_version():
    with pytest.raises(MCPError) as exc_info:
        parse_request({"jsonrpc": "1.0", "method": "x", "id": 1})
    assert exc_info.value.code == MCPErrorCode.INVALID_REQUEST


def test_response_result_serialises_with_only_result_key():
    resp = response_result(request_id=42, result={"ok": True})
    payload = resp.to_dict()
    assert payload == {"jsonrpc": "2.0", "id": 42, "result": {"ok": True}}
    assert "error" not in payload


def test_response_error_serialises_with_only_error_key():
    resp = response_error(
        request_id="abc", code=-32000, message="oops", data={"why": "x"},
    )
    payload = resp.to_dict()
    assert payload["jsonrpc"] == "2.0"
    assert payload["id"] == "abc"
    assert payload["error"] == {
        "code": -32000, "message": "oops", "data": {"why": "x"},
    }
    assert "result" not in payload


# ---------------------------------------------------------------------------
# Dispatcher.
# ---------------------------------------------------------------------------


def _ctx() -> MCPToolContext:
    return MCPToolContext(
        tenant_id="t", user_id="u", workspace_id="w", db=None,
    )


@pytest.mark.asyncio
async def test_dispatch_initialize_returns_server_info_and_capabilities():
    req = MCPRequest(
        jsonrpc="2.0", method=METHOD_INITIALIZE,
        params={"protocolVersion": "2024-11-05"}, id=1,
    )
    resp = await dispatch_request(request=req, ctx=_ctx())
    assert resp is not None
    payload = resp.to_dict()
    assert payload["id"] == 1
    result = payload["result"]
    assert result["protocolVersion"] == PROTOCOL_VERSION
    assert result["serverInfo"] == {
        "name": SERVER_NAME, "version": SERVER_VERSION,
    }
    assert "tools" in result["capabilities"]
    assert result["_client_protocol_version"] == "2024-11-05"


@pytest.mark.asyncio
async def test_dispatch_tools_list_returns_every_registered_tool():
    req = MCPRequest(
        jsonrpc="2.0", method=METHOD_TOOLS_LIST, id=2,
    )
    resp = await dispatch_request(request=req, ctx=_ctx())
    payload = resp.to_dict()
    tools = payload["result"]["tools"]
    names = {t["name"] for t in tools}
    # Every Cyrenza MCP tool the plan calls for is exposed.
    assert {
        "cyrenza.firm_knowledge_check",
        "cyrenza.vault_search",
        "cyrenza.invoke_specialist",
        "cyrenza.list_specialists",
        "cyrenza.create_artifact",
    } == names
    # Every tool has a JSON Schema input_schema.
    for t in tools:
        assert "inputSchema" in t
        assert t["inputSchema"]["type"] == "object"


@pytest.mark.asyncio
async def test_dispatch_tools_call_invokes_tool_and_wraps_in_content_block():
    """list_specialists doesn't touch the DB or external services so it's
    a good integration smoke."""
    req = MCPRequest(
        jsonrpc="2.0", method=METHOD_TOOLS_CALL,
        params={
            "name": "cyrenza.list_specialists",
            "arguments": {"industry": "legal", "limit": 5},
        },
        id=3,
    )
    resp = await dispatch_request(request=req, ctx=_ctx())
    payload = resp.to_dict()
    result = payload["result"]
    assert "content" in result
    assert result["isError"] is False
    blocks = result["content"]
    assert blocks[0]["type"] == "text"
    # The text block is JSON-stringified payload.
    inner = json.loads(blocks[0]["text"])
    assert inner["industry_filter"] == "legal"
    assert "specialists" in inner


@pytest.mark.asyncio
async def test_dispatch_tools_call_unknown_tool_returns_tool_not_found():
    req = MCPRequest(
        jsonrpc="2.0", method=METHOD_TOOLS_CALL,
        params={"name": "cyrenza.not_a_real_tool", "arguments": {}},
        id=4,
    )
    resp = await dispatch_request(request=req, ctx=_ctx())
    payload = resp.to_dict()
    assert payload["error"]["code"] == MCPErrorCode.TOOL_NOT_FOUND


@pytest.mark.asyncio
async def test_dispatch_tools_call_missing_name_returns_invalid_params():
    req = MCPRequest(
        jsonrpc="2.0", method=METHOD_TOOLS_CALL,
        params={"arguments": {}}, id=5,
    )
    resp = await dispatch_request(request=req, ctx=_ctx())
    payload = resp.to_dict()
    assert payload["error"]["code"] == MCPErrorCode.INVALID_PARAMS


@pytest.mark.asyncio
async def test_dispatch_unknown_method_returns_method_not_found():
    req = MCPRequest(
        jsonrpc="2.0", method="totally/not/a/real/method", id=6,
    )
    resp = await dispatch_request(request=req, ctx=_ctx())
    payload = resp.to_dict()
    assert payload["error"]["code"] == MCPErrorCode.METHOD_NOT_FOUND


@pytest.mark.asyncio
async def test_dispatch_notification_returns_none():
    req = MCPRequest(
        jsonrpc="2.0", method=METHOD_TOOLS_LIST, id=None,
    )
    resp = await dispatch_request(request=req, ctx=_ctx())
    assert resp is None


@pytest.mark.asyncio
async def test_dispatch_resources_list_empty_in_batch_1():
    req = MCPRequest(
        jsonrpc="2.0", method="resources/list", id=7,
    )
    resp = await dispatch_request(request=req, ctx=_ctx())
    payload = resp.to_dict()
    assert payload["result"]["resources"] == []


# ---------------------------------------------------------------------------
# Tool surface.
# ---------------------------------------------------------------------------


def test_all_mcp_tools_have_valid_manifest_shape():
    """Every registered tool must produce a manifest with name,
    description, and an inputSchema that's a valid JSON Schema."""
    for name, td in MCP_TOOLS.items():
        manifest = td.manifest()
        assert manifest["name"] == name
        assert isinstance(manifest["description"], str)
        assert len(manifest["description"]) > 20
        schema = manifest["inputSchema"]
        assert schema["type"] == "object"
        assert "properties" in schema


@pytest.mark.asyncio
async def test_create_artifact_tool_validates_format():
    req = MCPRequest(
        jsonrpc="2.0", method=METHOD_TOOLS_CALL,
        params={
            "name": "cyrenza.create_artifact",
            "arguments": {
                "title": "Memo",
                "content": "Body",
                "format": "not_a_real_format",
            },
        },
        id=8,
    )
    resp = await dispatch_request(request=req, ctx=_ctx())
    payload = resp.to_dict()
    result = payload["result"]
    assert result["isError"] is True
    inner = json.loads(result["content"][0]["text"])
    assert "unsupported format" in inner["error"]


@pytest.mark.asyncio
async def test_create_artifact_tool_renders_markdown_to_html():
    """Round-trip: pass content + format=html, get back base64 bytes."""
    import base64

    req = MCPRequest(
        jsonrpc="2.0", method=METHOD_TOOLS_CALL,
        params={
            "name": "cyrenza.create_artifact",
            "arguments": {
                "title": "Test Memo",
                "content": "<p>Hello from MCP</p>",
                "format": "html",
                "professional_format": False,
            },
        },
        id=9,
    )
    resp = await dispatch_request(request=req, ctx=_ctx())
    payload = resp.to_dict()
    inner = json.loads(payload["result"]["content"][0]["text"])
    assert inner["title"] == "Test Memo"
    assert inner["format"] == "html"
    assert inner["size_bytes"] > 0
    decoded = base64.b64decode(inner["content_base64"]).decode("utf-8")
    assert "<!doctype html>" in decoded.lower()
    assert "Hello from MCP" in decoded


@pytest.mark.asyncio
async def test_invoke_specialist_tool_runs_full_pipeline_and_returns_content():
    """Phase I verification — invoke_specialist now runs the full
    pipeline (not the queue-ack stub). The test mocks
    ``run_pipeline_sync`` so we don't need a real DB / Weaviate /
    LLM, but verifies the wiring: registry lookup succeeds, a
    ChatRequest is constructed with the right specialist_id +
    prompt, and the response shape carries content + usage."""
    from unittest.mock import patch

    from cyrenza.models import ChatResponse, UsageInfo

    captured: dict = {}

    async def _fake_run_pipeline_sync(
        *, request, auth, registry, db, redis,
    ):
        captured["agent_id"] = request.agent_id
        captured["workspace_id"] = request.workspace_id
        captured["message"] = request.message
        captured["tenant_id"] = auth.tenant_id
        captured["user_id"] = auth.user_id
        captured["stream"] = request.stream
        return ChatResponse(
            conversation_id="mcp-conv-1",
            message_id="m-mcp-1",
            agent_id=request.agent_id or "",
            content="Reviewed the NDA. Findings: see attached memo.",
            usage=UsageInfo(
                input_tokens=120, output_tokens=350, total_tokens=470,
            ),
        )

    # STALE (fixed): specialist_id "contract-review" (legal) was archived
    # in the CRE refocus — the registry is now CRE-only. Use a live CRE
    # specialist so the registry lookup succeeds and dispatch runs the
    # pipeline instead of short-circuiting on "unknown specialist_id".
    req = MCPRequest(
        jsonrpc="2.0", method=METHOD_TOOLS_CALL,
        params={
            "name": "cyrenza.invoke_specialist",
            "arguments": {
                "specialist_id": "cre-underwriting",
                "prompt": "Review this NDA",
            },
        },
        id=10,
    )
    with patch(
        "cyrenza.pipeline.stream.run_pipeline_sync",
        _fake_run_pipeline_sync,
    ):
        resp = await dispatch_request(request=req, ctx=_ctx())

    payload = resp.to_dict()
    result = payload["result"]
    assert result["isError"] is False
    inner = json.loads(result["content"][0]["text"])
    assert inner["specialist_id"] == "cre-underwriting"
    assert inner["status"] == "completed"
    assert "Reviewed the NDA" in inner["content"]
    assert inner["message_id"] == "m-mcp-1"
    assert inner["usage"]["total_tokens"] == 470
    # And the wiring: pipeline got the right specialist + prompt.
    assert captured["agent_id"] == "cre-underwriting"
    assert captured["message"] == "Review this NDA"
    assert captured["tenant_id"] == "t"
    assert captured["stream"] is False, (
        "MCP single-shot invocations should request stream=False; "
        "streaming via progress notifications ships in a follow-on"
    )


@pytest.mark.asyncio
async def test_invoke_specialist_tool_rejects_unknown_id():
    req = MCPRequest(
        jsonrpc="2.0", method=METHOD_TOOLS_CALL,
        params={
            "name": "cyrenza.invoke_specialist",
            "arguments": {
                "specialist_id": "totally-made-up-specialist",
                "prompt": "x",
            },
        },
        id=11,
    )
    resp = await dispatch_request(request=req, ctx=_ctx())
    payload = resp.to_dict()
    result = payload["result"]
    assert result["isError"] is True
    inner = json.loads(result["content"][0]["text"])
    assert "unknown specialist_id" in inner["error"]


# ---------------------------------------------------------------------------
# Integration smoke — full MCP-client conversation.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_full_mcp_client_conversation():
    """Simulate a complete MCP client interaction:

      1. initialize → handshake
      2. tools/list → discover available tools
      3. tools/call cyrenza.list_specialists → pick a specialist
      4. tools/call cyrenza.create_artifact → produce a memo

    The dispatcher must produce coherent JSON-RPC at every step.
    """
    ctx = _ctx()
    # Step 1: initialize.
    init_resp = await dispatch_request(
        request=MCPRequest(
            jsonrpc="2.0", method=METHOD_INITIALIZE,
            params={
                "protocolVersion": "2024-11-05",
                "clientInfo": {"name": "test-client", "version": "0.1.0"},
            },
            id="init",
        ),
        ctx=ctx,
    )
    assert init_resp.to_dict()["result"]["serverInfo"]["name"] == "cyrenza"

    # Step 2: tools/list.
    list_resp = await dispatch_request(
        request=MCPRequest(
            jsonrpc="2.0", method=METHOD_TOOLS_LIST, id="list",
        ),
        ctx=ctx,
    )
    tool_names = {
        t["name"] for t in list_resp.to_dict()["result"]["tools"]
    }
    assert "cyrenza.list_specialists" in tool_names

    # Step 3: tools/call list_specialists.
    specs_resp = await dispatch_request(
        request=MCPRequest(
            jsonrpc="2.0", method=METHOD_TOOLS_CALL,
            params={
                "name": "cyrenza.list_specialists",
                "arguments": {"limit": 3},
            },
            id="specs",
        ),
        ctx=ctx,
    )
    specs_inner = json.loads(
        specs_resp.to_dict()["result"]["content"][0]["text"]
    )
    assert specs_inner["specialist_count"] > 0

    # Step 4: tools/call create_artifact (use the markdown renderer
    # which is the cheapest synchronous path).
    artifact_resp = await dispatch_request(
        request=MCPRequest(
            jsonrpc="2.0", method=METHOD_TOOLS_CALL,
            params={
                "name": "cyrenza.create_artifact",
                "arguments": {
                    "title": "MCP Test Memo",
                    "content": "# Hello\n\nProduced via MCP.",
                    "format": "markdown",
                    "professional_format": False,
                },
            },
            id="art",
        ),
        ctx=ctx,
    )
    artifact_inner = json.loads(
        artifact_resp.to_dict()["result"]["content"][0]["text"]
    )
    assert artifact_inner["format"] == "markdown"
    assert artifact_inner["size_bytes"] > 0
