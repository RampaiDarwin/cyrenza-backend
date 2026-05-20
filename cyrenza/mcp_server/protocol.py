"""Phase I (2026-05-16) — MCP JSON-RPC 2.0 protocol primitives.

The Model Context Protocol uses JSON-RPC 2.0 as its wire format.
This module defines the minimum primitives Cyrenza needs to act as
an MCP server: request / response shapes, the canonical method
names, a small set of error codes mapped to JSON-RPC's standard
error vocabulary.

We intentionally do NOT bring in a JSON-RPC library — the protocol
is simple enough that the marginal cost of three pydantic models
+ a parser is lower than the dependency, and keeps the surface
inspectable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


# ---------------------------------------------------------------------------
# Canonical MCP method names.
# ---------------------------------------------------------------------------

# Handshake — the client's first call. Returns the server's
# capabilities + protocol version.
METHOD_INITIALIZE = "initialize"

# Tool discovery + invocation.
METHOD_TOOLS_LIST = "tools/list"
METHOD_TOOLS_CALL = "tools/call"

# Optional: resource discovery + read. Not implemented in batch 1 —
# returns method_not_found until we ship resource support.
METHOD_RESOURCES_LIST = "resources/list"
METHOD_RESOURCES_READ = "resources/read"

# Optional: prompt discovery + get. Not implemented in batch 1.
METHOD_PROMPTS_LIST = "prompts/list"
METHOD_PROMPTS_GET = "prompts/get"

# Phase I verification batch 2 (2026-05-17) — streaming.
# Server-pushed progress notification for long-running tool calls.
# Carries the partial-result delta + a progressToken so the client
# can correlate to the originating tools/call request.
METHOD_NOTIFY_PROGRESS = "notifications/progress"

# Cyrenza protocol version we advertise on initialize.
PROTOCOL_VERSION = "2024-11-05"

# Server identity we advertise on initialize.
SERVER_NAME = "cyrenza"
SERVER_VERSION = "1.0.0"


# ---------------------------------------------------------------------------
# JSON-RPC error codes — standard set plus MCP-specific extensions.
# ---------------------------------------------------------------------------


class MCPErrorCode:
    """Stable JSON-RPC + MCP error codes.

    The first four (-32700, -32600, -32601, -32602, -32603) are
    the JSON-RPC spec's standard error codes; everything
    -32000 and below is application-defined per the spec.
    """
    PARSE_ERROR = -32700
    INVALID_REQUEST = -32600
    METHOD_NOT_FOUND = -32601
    INVALID_PARAMS = -32602
    INTERNAL_ERROR = -32603
    # Cyrenza-specific.
    UNAUTHENTICATED = -32001       # bad / missing API key
    QUOTA_EXCEEDED = -32002        # tenant quota / rate-limit
    TOOL_NOT_FOUND = -32003        # tool name unknown
    TOOL_EXECUTION_ERROR = -32004  # tool ran but failed


# ---------------------------------------------------------------------------
# Request + response shapes.
# ---------------------------------------------------------------------------


@dataclass
class MCPRequest:
    """One parsed JSON-RPC 2.0 request.

    ``id`` is the request id the client supplied; None when the
    client sent a notification (which we treat as a fire-and-forget
    no-op for safety — most MCP servers don't accept notifications).
    """
    jsonrpc: str  # always "2.0"
    method: str
    params: dict[str, Any] = field(default_factory=dict)
    id: str | int | None = None

    @property
    def is_notification(self) -> bool:
        return self.id is None


@dataclass
class MCPResponse:
    """One JSON-RPC 2.0 response.

    Exactly ONE of ``result`` or ``error`` is set; both populated
    is a protocol violation per the spec.
    """
    jsonrpc: str = "2.0"
    id: str | int | None = None
    result: Any = None
    error: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialise to the spec-compliant dict shape.

        We omit the field that isn't set so a successful response
        carries only ``result`` and an error response carries only
        ``error``.
        """
        out: dict[str, Any] = {"jsonrpc": "2.0", "id": self.id}
        if self.error is not None:
            out["error"] = self.error
        else:
            out["result"] = self.result
        return out


@dataclass
class MCPError(Exception):
    """Raised inside dispatch to short-circuit a request with a
    JSON-RPC error response."""
    code: int
    message: str
    data: Any = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.data is not None:
            out["data"] = self.data
        return out


# ---------------------------------------------------------------------------
# Parser + response factories.
# ---------------------------------------------------------------------------


def parse_request(raw: Any) -> MCPRequest:
    """Parse + validate one JSON-RPC request.

    Raises :class:`MCPError` with :data:`MCPErrorCode.INVALID_REQUEST`
    on any structural violation. The caller turns the raised
    error into the appropriate response shape.
    """
    if not isinstance(raw, dict):
        raise MCPError(
            code=MCPErrorCode.INVALID_REQUEST,
            message="Request must be a JSON object",
        )
    jsonrpc = raw.get("jsonrpc")
    if jsonrpc != "2.0":
        raise MCPError(
            code=MCPErrorCode.INVALID_REQUEST,
            message=f"jsonrpc must be '2.0', got {jsonrpc!r}",
        )
    method = raw.get("method")
    if not isinstance(method, str) or not method:
        raise MCPError(
            code=MCPErrorCode.INVALID_REQUEST,
            message="method must be a non-empty string",
        )
    params = raw.get("params", {})
    if params is not None and not isinstance(params, dict):
        raise MCPError(
            code=MCPErrorCode.INVALID_REQUEST,
            message="params must be a JSON object or omitted",
        )
    req_id = raw.get("id")
    if req_id is not None and not isinstance(req_id, (str, int)):
        raise MCPError(
            code=MCPErrorCode.INVALID_REQUEST,
            message="id must be a string, integer, or omitted",
        )
    return MCPRequest(
        jsonrpc=jsonrpc, method=method,
        params=params or {}, id=req_id,
    )


def response_result(*, request_id: str | int | None, result: Any) -> MCPResponse:
    """Build a successful JSON-RPC response."""
    return MCPResponse(id=request_id, result=result)


def response_error(
    *,
    request_id: str | int | None,
    code: int,
    message: str,
    data: Any = None,
) -> MCPResponse:
    """Build an error JSON-RPC response."""
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return MCPResponse(id=request_id, error=err)


__all__ = [
    "METHOD_INITIALIZE",
    "METHOD_PROMPTS_GET",
    "METHOD_PROMPTS_LIST",
    "METHOD_RESOURCES_LIST",
    "METHOD_RESOURCES_READ",
    "METHOD_TOOLS_CALL",
    "METHOD_TOOLS_LIST",
    "MCPError",
    "MCPErrorCode",
    "MCPRequest",
    "MCPResponse",
    "PROTOCOL_VERSION",
    "SERVER_NAME",
    "SERVER_VERSION",
    "parse_request",
    "response_error",
    "response_result",
]
