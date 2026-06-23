"""Phase I verification (2026-05-17) — full MCP wiring.

Closes the post-Phase-I checklist item from the plan:

  "External Claude Desktop user invokes a Cyrenza specialist via
  MCP and receives a fully-cited streamed response."

Phase I batch 1 shipped the dispatcher + 5 tools but the
``invoke_specialist`` execution was a queue-ack stub returning
metadata + a prompt echo. This verification batch:

  1. ``cyrenza.invoke_specialist`` runs the full pipeline (covered
     in test_phase_i_mcp_server.py via the updated wiring test).
  2. ``cyrenza.create_artifact`` accepts ``findings`` for the
     full synthesis path (this module).
  3. End-to-end MCP smoke — JSON-RPC client invokes the full
     surface (initialize → list_specialists → invoke_specialist →
     create_artifact) and gets coherent results back.

Streaming via MCP progress notifications is still future work; the
sync paths here cover the "external client → cited result" loop.
"""
from __future__ import annotations

import base64
import json
from unittest.mock import patch

import pytest

from cyrenza.mcp_server.protocol import (
    METHOD_INITIALIZE,
    METHOD_TOOLS_CALL,
    METHOD_TOOLS_LIST,
    MCPRequest,
)
from cyrenza.mcp_server.server import dispatch_request
from cyrenza.mcp_server.tools import MCPToolContext


@pytest.fixture(autouse=True)
def _init_agent_registry(real_agent_registry):
    """Bind the session-scoped real_agent_registry fixture into the
    module-level singleton so list_specialists + invoke_specialist
    resolve real specialists. Same pattern as test_phase_i_mcp_server.py."""
    from cyrenza.agents import registry as _registry_module
    _registry_module._registry = real_agent_registry
    yield


def _ctx():
    return MCPToolContext(
        tenant_id="t", user_id="u", workspace_id="w", db=None,
    )


# ---------------------------------------------------------------------------
# create_artifact — full synthesis path.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_artifact_full_synthesis_routes_through_create_artifact_tool():
    """When the MCP caller passes ``findings``, the server delegates
    to ``CreateArtifactTool.execute`` so the same reviewer loop +
    quality gate + persistence run as in-app users get."""

    captured: dict = {}

    class _FakeResult:
        is_error = False
        error_message = ""
        data = {
            "artifact_id": "art-mcp-1",
            "size_bytes": 1234,
            "bytes": b"%PDF-1.4 fake content",
            "review_status": "passed",
            "synthesis": {
                "used": True, "model": "claude-opus-4-6",
                "quality_score": 0.94, "word_count": 1100,
                "retried": False,
            },
        }

    async def _fake_execute(self, args, ctx):
        captured["args"] = args
        captured["ctx_tenant"] = ctx.tenant_id
        return _FakeResult()

    req = MCPRequest(
        jsonrpc="2.0", method=METHOD_TOOLS_CALL,
        params={
            "name": "cyrenza.create_artifact",
            "arguments": {
                "title": "Sea Point CMA",
                "format": "pdf",
                "findings": {
                    "subject_property": "Unit 8A",
                    "comparables_count": 6,
                    "suggested_listing_price_rand": 4_750_000,
                },
                "audience": "executive",
                "artifact_type": "cma",
                "branding": {"primary_color": "#1a73e8"},
            },
        },
        id=10,
    )
    with patch(
        "cyrenza.tools.create_artifact.CreateArtifactTool.execute",
        _fake_execute,
    ):
        resp = await dispatch_request(request=req, ctx=_ctx())

    payload = resp.to_dict()
    result = payload["result"]
    assert result["isError"] is False
    inner = json.loads(result["content"][0]["text"])
    assert inner["artifact_id"] == "art-mcp-1"
    assert inner["synthesis_used"] is True
    assert inner["synthesis_model"] == "claude-opus-4-6"
    assert inner["quality_score"] == 0.94
    assert inner["word_count"] == 1100
    assert inner["review_status"] == "passed"
    assert inner["size_bytes"] == 1234
    # The bytes round-trip through base64 → original.
    decoded = base64.b64decode(inner["content_base64"])
    assert decoded.startswith(b"%PDF-")

    # The synthesis tool received the MCP-supplied findings verbatim.
    assert captured["args"]["findings"]["subject_property"] == "Unit 8A"
    assert captured["args"]["artifact_type"] == "cma"
    assert captured["args"]["audience"] == "executive"
    assert captured["ctx_tenant"] == "t"


@pytest.mark.asyncio
async def test_create_artifact_render_only_path_unchanged_back_compat():
    """Pre-Phase-I-verification callers that pass ``content`` (not
    findings) still get the render-only path. Back-compat ensured."""
    req = MCPRequest(
        jsonrpc="2.0", method=METHOD_TOOLS_CALL,
        params={
            "name": "cyrenza.create_artifact",
            "arguments": {
                "title": "Quick Memo",
                "content": "# Hello world\n\nSome body text.",
                "format": "markdown",
            },
        },
        id=11,
    )
    resp = await dispatch_request(request=req, ctx=_ctx())
    payload = resp.to_dict()
    result = payload["result"]
    assert result["isError"] is False
    inner = json.loads(result["content"][0]["text"])
    assert inner["synthesis_used"] is False
    # Markdown render preserves the body verbatim.
    decoded = base64.b64decode(inner["content_base64"]).decode("utf-8")
    assert "Hello world" in decoded


@pytest.mark.asyncio
async def test_create_artifact_synthesis_failure_returns_structured_error():
    async def _failing_execute(self, args, ctx):
        raise RuntimeError("simulated reviewer outage")

    req = MCPRequest(
        jsonrpc="2.0", method=METHOD_TOOLS_CALL,
        params={
            "name": "cyrenza.create_artifact",
            "arguments": {
                "title": "x", "format": "pdf",
                "findings": {"k": "v"},
            },
        },
        id=12,
    )
    with patch(
        "cyrenza.tools.create_artifact.CreateArtifactTool.execute",
        _failing_execute,
    ):
        resp = await dispatch_request(request=req, ctx=_ctx())
    payload = resp.to_dict()
    result = payload["result"]
    assert result["isError"] is True
    inner = json.loads(result["content"][0]["text"])
    assert "synthesis_failed" in inner["error"]


@pytest.mark.asyncio
async def test_create_artifact_rejects_neither_content_nor_findings():
    """A caller that supplies neither content nor findings gets a
    structured error explaining the two paths."""
    req = MCPRequest(
        jsonrpc="2.0", method=METHOD_TOOLS_CALL,
        params={
            "name": "cyrenza.create_artifact",
            "arguments": {"title": "x", "format": "pdf"},
        },
        id=13,
    )
    resp = await dispatch_request(request=req, ctx=_ctx())
    payload = resp.to_dict()
    result = payload["result"]
    assert result["isError"] is True
    inner = json.loads(result["content"][0]["text"])
    assert "content is required" in inner["error"]
    assert "findings" in inner["error"]


# ---------------------------------------------------------------------------
# End-to-end MCP smoke — initialize → list → invoke → create_artifact.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_end_to_end_mcp_session_initialize_list_invoke_render():
    """The post-Phase-I checklist item: an external MCP client can
    walk the full conversation — initialize, list specialists, invoke
    one, render a final artifact. Mocks the heavy infra (pipeline +
    synthesis tool) so this runs without DB / Weaviate / LLM."""

    from cyrenza.models import ChatResponse, UsageInfo

    async def _fake_run_pipeline_sync(
        *, request, auth, registry, db, redis,
    ):
        return ChatResponse(
            conversation_id="mcp-c-1", message_id="m-1",
            agent_id=request.agent_id or "",
            content=(
                "Reviewed the NDA. Three findings: (1) IP "
                "assignment is one-sided. (2) Term is 5 years — "
                "longer than market. (3) No mutual non-solicit."
            ),
            usage=UsageInfo(input_tokens=200, output_tokens=600, total_tokens=800),
        )

    ctx = _ctx()

    # Step 1: initialize handshake.
    init_resp = await dispatch_request(
        request=MCPRequest(
            jsonrpc="2.0", method=METHOD_INITIALIZE,
            params={"clientInfo": {"name": "claude-desktop", "version": "1.0"}},
            id=1,
        ),
        ctx=ctx,
    )
    init_payload = init_resp.to_dict()
    assert "result" in init_payload
    assert init_payload["result"]["serverInfo"]["name"] == "cyrenza"

    # Step 2: list tools.
    list_resp = await dispatch_request(
        request=MCPRequest(
            jsonrpc="2.0", method=METHOD_TOOLS_LIST, params={}, id=2,
        ),
        ctx=ctx,
    )
    tools = list_resp.to_dict()["result"]["tools"]
    tool_names = {t["name"] for t in tools}
    assert "cyrenza.invoke_specialist" in tool_names
    assert "cyrenza.create_artifact" in tool_names

    # Step 3: list specialists (discovery).
    specialists_resp = await dispatch_request(
        request=MCPRequest(
            jsonrpc="2.0", method=METHOD_TOOLS_CALL,
            params={
                "name": "cyrenza.list_specialists",
                "arguments": {"limit": 5},
            }, id=3,
        ),
        ctx=ctx,
    )
    specs = json.loads(
        specialists_resp.to_dict()["result"]["content"][0]["text"]
    )
    assert specs["specialist_count"] > 0
    a_specialist = specs["specialists"][0]["specialist_id"]

    # Step 4: invoke specialist (this is the Phase-I-verification
    # path the plan called for).
    with patch(
        "cyrenza.pipeline.stream.run_pipeline_sync",
        _fake_run_pipeline_sync,
    ):
        invoke_resp = await dispatch_request(
            request=MCPRequest(
                jsonrpc="2.0", method=METHOD_TOOLS_CALL,
                params={
                    "name": "cyrenza.invoke_specialist",
                    "arguments": {
                        "specialist_id": a_specialist,
                        "prompt": "Review this NDA",
                    },
                }, id=4,
            ),
            ctx=ctx,
        )
    invoke_inner = json.loads(
        invoke_resp.to_dict()["result"]["content"][0]["text"]
    )
    assert invoke_inner["status"] == "completed"
    assert "Reviewed the NDA" in invoke_inner["content"]
    assert invoke_inner["usage"]["total_tokens"] == 800

    # Step 5: render the agent's output as a PDF artifact.
    artifact_resp = await dispatch_request(
        request=MCPRequest(
            jsonrpc="2.0", method=METHOD_TOOLS_CALL,
            params={
                "name": "cyrenza.create_artifact",
                "arguments": {
                    "title": "NDA Review",
                    "content": "# NDA Review\n\n" + invoke_inner["content"],
                    "format": "pdf",
                },
            }, id=5,
        ),
        ctx=ctx,
    )
    art_inner = json.loads(
        artifact_resp.to_dict()["result"]["content"][0]["text"]
    )
    assert art_inner["format"] == "pdf"
    assert art_inner["size_bytes"] > 100
    # Verify the bytes are a real PDF.
    decoded = base64.b64decode(art_inner["content_base64"])
    assert decoded.startswith(b"%PDF-")
