"""Phase I (2026-05-16) — MCP server HTTP transport.

Mounts the Cyrenza-as-MCP-server endpoints:

  * ``POST /v1/mcp/messages`` — JSON-RPC request endpoint. Body is
    one MCP request; response is the matching JSON-RPC response.
    Authentication via per-tenant API key (Authorization: Bearer
    <api-key>). External MCP clients (Claude Desktop, Claude Code,
    Anthropic apps) POST every MCP message here.
  * ``GET /v1/mcp/manifest`` — unauthenticated discovery endpoint.
    Returns server identity + capabilities. Useful for
    service-discovery tools + health checks.

The actual dispatch logic lives in ``cyrenza/mcp_server/server.py``;
this module is a thin transport wrapper.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.mcp_server.protocol import (
    PROTOCOL_VERSION,
    SERVER_NAME,
    SERVER_VERSION,
    MCPError,
    MCPErrorCode,
    parse_request,
    response_error,
)
from cyrenza.mcp_server.server import (
    dispatch_request,
    dispatch_streaming_invoke_specialist,
)
from cyrenza.mcp_server.tools import MCP_TOOLS, MCPToolContext

logger = logging.getLogger(__name__)


router = APIRouter(tags=["mcp"])


@router.get("/v1/mcp/manifest")
async def mcp_manifest() -> dict:
    """Unauthenticated discovery — returns server identity +
    capabilities + the tool catalog (without execute references).

    Useful for:
      * MCP-client setup flows that want to preview the tool surface
        before registering Cyrenza.
      * Marketplace listings that need a static description of the
        server.
      * Health-check tools that ping every reachable MCP server.
    """
    return {
        "protocolVersion": PROTOCOL_VERSION,
        "serverInfo": {
            "name": SERVER_NAME,
            "version": SERVER_VERSION,
        },
        "capabilities": {
            "tools": {"listChanged": False},
            "resources": {"listChanged": False, "subscribe": False},
            "prompts": {"listChanged": False},
        },
        "tools": [td.manifest() for td in MCP_TOOLS.values()],
        "endpoints": {
            "messages": "/v1/mcp/messages",
        },
        "auth": {
            "type": "bearer",
            "description": (
                "Per-tenant API key. Send as "
                "Authorization: Bearer <api-key>."
            ),
        },
    }


@router.post("/v1/mcp/messages")
async def mcp_messages(
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict:
    """Single JSON-RPC request endpoint.

    Authentication: the standard FastAPI ``get_current_user``
    dependency validates the Bearer token (covers BOTH JWT user
    auth and per-tenant API keys via the existing middleware).
    External MCP clients use API keys; the same endpoint accepts
    JWT for internal testing.

    Returns the JSON-RPC response dict directly. For notifications
    (no id), returns an empty 204-equivalent dict per JSON-RPC.
    """
    # Parse the raw body as JSON. FastAPI's automatic body parsing
    # is keyed off the response model; for arbitrary JSON-RPC we
    # read + parse by hand so we can return JSON-RPC errors for
    # parse failures instead of FastAPI's default 422.
    try:
        raw_body = await request.json()
    # rationale: MCP path returns structured JSON-RPC error rather than propagating; external client surfaces to user
    except Exception:
        resp = response_error(
            request_id=None,
            code=MCPErrorCode.PARSE_ERROR,
            message="Request body is not valid JSON",
        )
        return resp.to_dict()

    try:
        parsed = parse_request(raw_body)
    except MCPError as e:
        resp = response_error(
            request_id=raw_body.get("id") if isinstance(raw_body, dict) else None,
            code=e.code, message=e.message, data=e.data,
        )
        return resp.to_dict()

    # Build the per-request tool context from the authenticated
    # session. workspace_id may be on the auth context (from the
    # default workspace claim) — fall back to empty when absent.
    workspace_id = getattr(auth, "workspace_id", "") or ""
    ctx = MCPToolContext(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        workspace_id=workspace_id,
        db=session,
    )

    response = await dispatch_request(request=parsed, ctx=ctx)
    if response is None:
        # JSON-RPC notification — no body returned. We send an
        # empty dict (HTTP 200 with {}); the spec is silent on
        # HTTP-mode notifications but {} is the convention several
        # MCP transports adopted.
        return {}
    return response.to_dict()


@router.post("/v1/mcp/stream")
async def mcp_stream_invoke_specialist(
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> StreamingResponse:
    """Phase I verification batch 2 (2026-05-17) — streaming MCP
    invocation for ``cyrenza.invoke_specialist``.

    Why a separate endpoint? JSON-RPC over HTTP is request/response;
    progress notifications need a long-lived response. We use NDJSON
    (newline-delimited JSON) — each line is one JSON-RPC message,
    either a ``notifications/progress`` or the final ``response``.
    MCP clients that prefer SSE / WebSocket can adapt this stream.

    Request body shape (same as POST /v1/mcp/messages tools/call):
        {
          "jsonrpc": "2.0", "id": <id>, "method": "tools/call",
          "params": {
            "name": "cyrenza.invoke_specialist",
            "arguments": {specialist_id, prompt, attachments?},
            "_meta": {"progressToken": <client-token>}
          }
        }
    """
    try:
        raw_body = await request.json()
    # rationale: MCP path returns structured error rather than propagating; external client surfaces to user
    except Exception:
        raise HTTPException(
            status_code=400, detail="Request body is not valid JSON",
        )

    try:
        parsed = parse_request(raw_body)
    except MCPError as e:
        raise HTTPException(status_code=400, detail=e.message)

    if parsed.method != "tools/call":
        raise HTTPException(
            status_code=400,
            detail="Streaming endpoint only supports tools/call",
        )
    params = parsed.params or {}
    if params.get("name") != "cyrenza.invoke_specialist":
        raise HTTPException(
            status_code=400,
            detail=(
                "Streaming endpoint only supports "
                "cyrenza.invoke_specialist for now; other tools use "
                "POST /v1/mcp/messages."
            ),
        )

    progress_token = (
        (params.get("_meta") or {}).get("progressToken")
    )
    workspace_id = getattr(auth, "workspace_id", "") or ""
    ctx = MCPToolContext(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        workspace_id=workspace_id,
        db=session,
    )

    async def _ndjson_stream():
        """Yield NDJSON-encoded MCP messages — one per line."""
        import json as _json
        async for msg in dispatch_streaming_invoke_specialist(
            params=params, ctx=ctx,
            progress_token=progress_token,
        ):
            if msg.get("type") == "notification":
                line = {
                    "jsonrpc": "2.0",
                    "method": msg["method"],
                    "params": msg.get("params") or {},
                }
            else:
                # type == "final" → wrap the result in a JSON-RPC
                # response keyed off the original request id.
                line = {
                    "jsonrpc": "2.0",
                    "id": parsed.id,
                    "result": msg.get("result") or {},
                }
            yield (
                _json.dumps(line, ensure_ascii=False, default=str)
                + "\n"
            ).encode("utf-8")

    return StreamingResponse(
        _ndjson_stream(),
        media_type="application/x-ndjson",
    )
