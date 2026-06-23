"""Cyrenza-as-MCP-server (Phase I — 2026-05-16).

Exposes every Cyrenza specialist + the four high-value platform
tools to any MCP-compatible client (Claude Desktop, Claude Code,
Anthropic apps, plus the broader MCP ecosystem). External clients
register Cyrenza via their MCP-client UI, authenticate with a
per-tenant API key, and invoke specialists / firm-knowledge checks
/ vault searches / artifact generation from inside their own
agentic loop.

This is the strategic counter to Anthropic shipping M365 +
Moody's integrations: rather than fight to be the destination
platform, Cyrenza meets the user where they already work.

Architecture:

  * ``protocol.py`` — JSON-RPC 2.0 request / response shapes plus
    the canonical MCP method names (``initialize``, ``tools/list``,
    ``tools/call``).
  * ``tools.py`` — registered MCP tool definitions + execute paths.
    Each tool wraps an existing Cyrenza primitive
    (``firm_knowledge_check`` tool, ``vault_search`` tool, etc.)
    so MCP callers get the same semantics chat-pipeline callers do.
  * ``server.py`` — the dispatcher; takes a parsed JSON-RPC
    message + an authenticated tenant context, returns the
    response message.

The HTTP transport (``cyrenza/routers/mcp.py``) is mounted at
``/v1/mcp/messages`` (POST request/response) +
``/v1/mcp/manifest`` (GET — returns the tool surface for
external service-discovery / health-check tools).
"""

from cyrenza.mcp_server.protocol import (
    MCPError,
    MCPErrorCode,
    MCPRequest,
    MCPResponse,
    parse_request,
    response_error,
    response_result,
)
from cyrenza.mcp_server.server import MCPServer, dispatch_request
from cyrenza.mcp_server.tools import (
    MCP_TOOLS,
    MCPToolDefinition,
)

__all__ = [
    "MCPError",
    "MCPErrorCode",
    "MCPRequest",
    "MCPResponse",
    "MCPServer",
    "MCPToolDefinition",
    "MCP_TOOLS",
    "dispatch_request",
    "parse_request",
    "response_error",
    "response_result",
]
