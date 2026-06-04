"""Phase I (2026-05-16) — MCP server request dispatcher.

Takes one parsed JSON-RPC request + an authenticated tenant context
and returns the corresponding JSON-RPC response. This is the
provider-agnostic core; the HTTP / SSE transport layer
(``cyrenza/routers/mcp.py``) wraps this with the request/response
shape the protocol needs.

The dispatch table covers the four canonical MCP methods Cyrenza
implements in batch 1:

  * ``initialize`` — handshake + capability advertisement.
  * ``tools/list`` — returns the MCP_TOOLS manifest.
  * ``tools/call`` — invokes one tool with caller-supplied args.
  * ``resources/list`` + ``prompts/list`` — return empty lists
    (we don't expose resources or prompts in batch 1).

Everything else gets ``METHOD_NOT_FOUND``. Notifications (no id)
short-circuit with no response per the JSON-RPC spec.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from cyrenza.mcp_server.protocol import (
    METHOD_INITIALIZE,
    METHOD_PROMPTS_LIST,
    METHOD_RESOURCES_LIST,
    METHOD_TOOLS_CALL,
    METHOD_TOOLS_LIST,
    PROTOCOL_VERSION,
    SERVER_NAME,
    SERVER_VERSION,
    MCPError,
    MCPErrorCode,
    MCPRequest,
    MCPResponse,
    response_error,
    response_result,
)
from cyrenza.mcp_server.tools import MCP_TOOLS, MCPToolContext

logger = logging.getLogger(__name__)


@dataclass
class MCPServer:
    """Thin façade for the dispatcher. Holds no state — every method
    is async + takes the request + context. Exists so the HTTP
    transport can pass a single object around instead of three
    free functions."""

    async def handle(
        self,
        request: MCPRequest,
        ctx: MCPToolContext,
    ) -> MCPResponse | None:
        """Handle one request. Returns the response, or None for
        notifications (per JSON-RPC spec)."""
        return await dispatch_request(request=request, ctx=ctx)


async def dispatch_request(
    *,
    request: MCPRequest,
    ctx: MCPToolContext,
) -> MCPResponse | None:
    """Dispatch one parsed request to the matching handler.

    Returns ``None`` for notifications (id is null). For requests,
    always returns an :class:`MCPResponse` — either a result or an
    error response. NEVER raises; internal errors get wrapped in
    JSON-RPC INTERNAL_ERROR responses.
    """
    if request.is_notification:
        # JSON-RPC notifications: no response per spec. Caller
        # transport drops the response (or returns 204).
        return None

    try:
        if request.method == METHOD_INITIALIZE:
            result = _handle_initialize(request.params)
        elif request.method == METHOD_TOOLS_LIST:
            result = _handle_tools_list()
        elif request.method == METHOD_TOOLS_CALL:
            result = await _handle_tools_call(
                request.params, ctx=ctx,
            )
        elif request.method == METHOD_RESOURCES_LIST:
            # Batch 1 — no resources exposed.
            result = {"resources": []}
        elif request.method == METHOD_PROMPTS_LIST:
            # Batch 1 — no prompts exposed.
            result = {"prompts": []}
        else:
            return response_error(
                request_id=request.id,
                code=MCPErrorCode.METHOD_NOT_FOUND,
                message=f"Unknown method: {request.method!r}",
            )
        return response_result(request_id=request.id, result=result)

    except MCPError as e:
        return response_error(
            request_id=request.id,
            code=e.code, message=e.message, data=e.data,
        )
    # rationale: dispatcher must never raise — every error becomes
    # a JSON-RPC response so the transport layer stays simple.
    except Exception as e:
        logger.exception(
            "mcp_dispatch_internal_error",
            extra={"method": request.method},
        )
        return response_error(
            request_id=request.id,
            code=MCPErrorCode.INTERNAL_ERROR,
            message=f"Internal error: {type(e).__name__}: {e!s}"[:500],
        )


# ---------------------------------------------------------------------------
# Method handlers.
# ---------------------------------------------------------------------------


def _handle_initialize(params: dict) -> dict:
    """Handshake. Echoes the protocol version + advertises Cyrenza's
    capabilities (tools, resources, prompts).

    MCP spec: client sends ``protocolVersion`` + ``clientInfo`` +
    ``capabilities``; server responds with the same shape + its own
    ``serverInfo``.
    """
    client_proto = params.get("protocolVersion") or ""
    # We accept anything; report our own version so the client can
    # check compatibility.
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
        # Diagnostic — echo the client's protocol so the user can
        # check compatibility in the transport log.
        "_client_protocol_version": client_proto,
    }


def _handle_tools_list() -> dict:
    """Return every registered MCP tool's manifest."""
    return {
        "tools": [td.manifest() for td in MCP_TOOLS.values()],
    }


async def _handle_tools_call(
    params: dict, *, ctx: MCPToolContext,
) -> dict:
    """Invoke one tool by name with caller-supplied arguments.

    MCP spec: ``params`` shape is ``{name, arguments}``. Returns
    ``{content: [{type: "text", text: ...}], isError: bool}``.
    Cyrenza tools return structured dicts; we serialise them as
    JSON inside the text content block so the calling LLM has the
    full payload to reason over.
    """
    name = params.get("name")
    if not isinstance(name, str) or not name:
        raise MCPError(
            code=MCPErrorCode.INVALID_PARAMS,
            message="tools/call requires a 'name' string param",
        )
    args = params.get("arguments") or {}
    if not isinstance(args, dict):
        raise MCPError(
            code=MCPErrorCode.INVALID_PARAMS,
            message="tools/call 'arguments' must be an object",
        )
    tool = MCP_TOOLS.get(name)
    if tool is None:
        raise MCPError(
            code=MCPErrorCode.TOOL_NOT_FOUND,
            message=f"Unknown tool: {name!r}. "
            f"Call tools/list to discover available tools.",
        )
    try:
        payload = await tool.execute(args, ctx)
    except MCPError:
        raise
    # rationale: MCP path returns structured JSON-RPC error rather than propagating; external client surfaces to user
    except Exception as e:
        raise MCPError(
            code=MCPErrorCode.TOOL_EXECUTION_ERROR,
            message=f"{name} failed: {type(e).__name__}: {e!s}"[:500],
        )

    # MCP content-block shape — JSON-stringify the structured payload
    # so the LLM sees the full dict. ``isError`` flips when the tool
    # returned an ``error`` field (our convention for fail-open
    # tool-level errors that should be visible to the client).
    import json
    is_error = isinstance(payload, dict) and bool(payload.get("error"))
    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(
                    payload, ensure_ascii=False, default=str,
                ),
            },
        ],
        "isError": is_error,
    }


async def dispatch_streaming_invoke_specialist(
    *, params: dict, ctx: MCPToolContext,
    progress_token: str | int | None = None,
):
    """Phase I verification batch 2 (2026-05-17) — streaming MCP
    invocation of ``cyrenza.invoke_specialist``.

    Async generator that yields three kinds of dicts in order:

      1. Zero or more ``MCPNotification`` dicts for
         ``notifications/progress`` — one per text-delta the
         pipeline produces, carrying the partial content + the
         caller-supplied ``progressToken`` so the client correlates
         to the originating tools/call.
      2. Exactly one final ``MCPResponse``-shaped dict carrying
         the final assistant message + usage + status (same shape
         the sync ``invoke_specialist`` returns).

    The HTTP transport in ``routers/mcp.py`` adapts these dicts to
    its preferred transport (NDJSON streaming, SSE, WebSocket — the
    MCP spec leaves the wire format to the transport).

    Parameters
    ----------
    params:
        The ``tools/call`` params dict: ``{name, arguments}``. We
        only support ``name == 'cyrenza.invoke_specialist'`` for
        streaming; other tools use the synchronous dispatch.
    ctx:
        The MCP tool context (tenant/user/workspace + db session).
    progress_token:
        Caller-supplied token echoed back on every notification so
        the client correlates progress to its request. MCP spec
        recommends including ``_meta.progressToken`` in the
        ``tools/call`` params; we lift it via the params here.
    """
    import json

    from cyrenza.auth.middleware import AuthContext
    from cyrenza.mcp_server.protocol import METHOD_NOTIFY_PROGRESS
    from cyrenza.mcp_server.tools import _MCPRedisShim
    from cyrenza.models import ChatRequest

    args = params.get("arguments") or {}
    specialist_id = (args.get("specialist_id") or "").strip()
    prompt = (args.get("prompt") or "").strip()
    if not specialist_id or not prompt:
        yield {
            "type": "final",
            "result": {
                "error": "specialist_id and prompt are required",
            },
        }
        return

    from cyrenza.agents.registry import get_registry as get_agent_registry

    registry = get_agent_registry()
    agent = registry.get(specialist_id)
    if agent is None:
        yield {
            "type": "final",
            "result": {
                "error": (
                    f"unknown specialist_id: {specialist_id!r}. "
                    f"Call cyrenza.list_specialists to discover valid ids."
                ),
            },
        }
        return

    auth = AuthContext(
        user_id=ctx.user_id, tenant_id=ctx.tenant_id,
        email="", role="user",
    )
    attachments = args.get("attachments") or []
    if not isinstance(attachments, list):
        attachments = []
    request = ChatRequest(
        message=prompt, conversation_id=None,
        agent_id=specialist_id, workspace_id=ctx.workspace_id,
        override_routing=False,
        vault_file_ids=[
            str(a) for a in attachments if isinstance(a, str)
        ],
        # Crucial: stream=True so the pipeline emits text deltas we
        # can map to MCP progress notifications.
        stream=True,
        show_thinking=False,
    )

    redis = _MCPRedisShim()
    accumulated_text_parts: list[str] = []
    final_usage: dict[str, int] = {
        "input_tokens": 0, "output_tokens": 0, "total_tokens": 0,
    }
    delta_index = 0

    from cyrenza.pipeline.stream import run_pipeline

    try:
        async for sse in run_pipeline(
            request, auth, registry, ctx.db, redis,
        ):
            # SSE frames are bytes shaped like:
            #   data: {"type": ..., "delta": ...}\n\n
            # Parse each frame; the run_pipeline_sync collector
            # function does the same.
            sse_str = (
                sse.decode("utf-8") if isinstance(sse, bytes) else sse
            )
            for line in sse_str.strip().split("\n"):
                if not line.startswith("data: "):
                    continue
                try:
                    event = json.loads(line[6:])
                # rationale: malformed SSE frame skipped; the stream
                # is best-effort + the next frame retries.
                except json.JSONDecodeError:
                    continue
                delta = event.get("delta") or {}
                if delta.get("type") == "text_delta":
                    text = delta.get("text", "")
                    if text:
                        accumulated_text_parts.append(text)
                        delta_index += 1
                        yield {
                            "type": "notification",
                            "method": METHOD_NOTIFY_PROGRESS,
                            "params": {
                                "progressToken": progress_token,
                                "progress": delta_index,
                                "message": text,
                            },
                        }
                if "usage" in event:
                    u = event["usage"]
                    final_usage["input_tokens"] = u.get(
                        "input_tokens", 0,
                    )
                    final_usage["output_tokens"] = u.get(
                        "output_tokens", 0,
                    )
                    final_usage["total_tokens"] = (
                        final_usage["input_tokens"]
                        + final_usage["output_tokens"]
                    )
    # rationale: streaming pipeline failure surfaces as a structured
    # final result rather than an unhandled exception.
    except Exception as e:
        yield {
            "type": "final",
            "result": {
                "error": f"specialist_streaming_failed: {type(e).__name__}",
                "detail": str(e)[:500],
                "partial_content": "".join(accumulated_text_parts),
            },
        }
        return

    yield {
        "type": "final",
        "result": {
            "specialist_id": agent.agent_id,
            "specialist_name": agent.name,
            "industry": agent.industry,
            "content": "".join(accumulated_text_parts),
            "usage": final_usage,
            "delta_count": delta_index,
            "status": "completed_streamed",
        },
    }


__all__ = [
    "MCPServer",
    "dispatch_request",
    "dispatch_streaming_invoke_specialist",
]
