"""
MCP Bridge connector — connects to any MCP (Model Context Protocol)
server, lists its tools, invokes specified tools, and stores the
responses as JSON files in the Vault.

Supports arbitrary MCP servers so tenants can plug in custom data
sources without writing a dedicated connector.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import httpx
import structlog

from cyrenza.connectors.base import (
    BaseConnector,
    ConnectionStatus,
    ConnectorContext,
    ConnectorResource,
    SyncOptions,
    SyncResult,
)
from cyrenza.connectors.crypto import decrypt_credentials
from cyrenza.exceptions import ConnectorError
from cyrenza.security.validators import validate_webhook_url

logger = structlog.get_logger(__name__)

_JSONRPC_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json",
}


class MCPBridgeConnector(BaseConnector):
    """Bridge to an external MCP server."""

    @property
    def connector_type(self) -> str:
        return "mcp"

    @property
    def display_name(self) -> str:
        return "MCP Server (Custom)"

    @property
    def auth_method(self) -> str:
        return "api_key"

    @property
    def industries(self) -> list[str]:
        return []  # available to all industries

    # ------------------------------------------------------------------
    # Auth & health
    # ------------------------------------------------------------------

    async def authenticate(
        self, credentials: dict, ctx: ConnectorContext
    ) -> bool:
        status = await self.test_connection(ctx)
        return status.connected

    async def test_connection(self, ctx: ConnectorContext) -> ConnectionStatus:
        try:
            creds = self._get_creds(ctx)
            server_url = creds["server_url"]
            self._validate_url(server_url)

            async with httpx.AsyncClient(timeout=30) as client:
                # Initialize the MCP session
                init_resp = await client.post(
                    server_url,
                    headers=self._build_headers(creds),
                    json=self._jsonrpc("initialize", {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {"name": "cyrenza", "version": "4.0"},
                    }),
                )
                init_resp.raise_for_status()
                init_data = init_resp.json()

                if "error" in init_data:
                    return ConnectionStatus(
                        connected=False,
                        message=f"MCP init error: {init_data['error'].get('message', '')}",
                    )

                # List tools to verify the server is functional
                tools_resp = await client.post(
                    server_url,
                    headers=self._build_headers(creds),
                    json=self._jsonrpc("tools/list", {}),
                )
                tools_resp.raise_for_status()
                tools_data = tools_resp.json()

                tools = tools_data.get("result", {}).get("tools", [])
                server_info = init_data.get("result", {}).get("serverInfo", {})

                return ConnectionStatus(
                    connected=True,
                    message=(
                        f"Connected to {server_info.get('name', 'MCP server')} "
                        f"— {len(tools)} tools available"
                    ),
                    details={
                        "server_name": server_info.get("name", ""),
                        "server_version": server_info.get("version", ""),
                        "tool_count": len(tools),
                        "tools": [t.get("name", "") for t in tools],
                    },
                )

        except ConnectorError:
            raise
        # rationale: MCP sync best-effort; typed ConnectorError surfaced + retried on next tick
        except Exception as exc:
            logger.warning("mcp_connection_test_failed", error=str(exc))
            return ConnectionStatus(connected=False, message=str(exc))

    # ------------------------------------------------------------------
    # Resources — list available MCP tools
    # ------------------------------------------------------------------

    async def list_resources(
        self, ctx: ConnectorContext
    ) -> list[ConnectorResource]:
        creds = self._get_creds(ctx)
        server_url = creds["server_url"]
        self._validate_url(server_url)

        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                server_url,
                headers=self._build_headers(creds),
                json=self._jsonrpc("tools/list", {}),
            )
            resp.raise_for_status()
            data = resp.json()

        tools = data.get("result", {}).get("tools", [])
        return [
            ConnectorResource(
                resource_id=tool.get("name", ""),
                name=tool.get("name", ""),
                resource_type="mcp_tool",
                description=tool.get("description", ""),
                metadata={
                    "input_schema": tool.get("inputSchema", {}),
                },
            )
            for tool in tools
        ]

    # ------------------------------------------------------------------
    # Sync — invoke specified tools, store results as JSON
    # ------------------------------------------------------------------

    async def sync(
        self, ctx: ConnectorContext, options: SyncOptions
    ) -> SyncResult:
        creds = self._get_creds(ctx)
        server_url = creds["server_url"]
        self._validate_url(server_url)

        tool_names = options.resource_ids or creds.get("tool_names", [])
        if not tool_names:
            raise ConnectorError(
                "No tool_names specified. Provide resource_ids in sync options "
                "or tool_names in connector credentials.",
                connector_type=self.connector_type,
            )

        result = SyncResult()
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        async with httpx.AsyncClient(timeout=30) as client:
            # Initialize session
            init_resp = await client.post(
                server_url,
                headers=self._build_headers(creds),
                json=self._jsonrpc("initialize", {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "cyrenza", "version": "4.0"},
                }),
            )
            init_resp.raise_for_status()

            for tool_name in tool_names:
                try:
                    # Call the tool with optional arguments from credentials
                    tool_args = creds.get("tool_arguments", {}).get(tool_name, {})
                    call_resp = await client.post(
                        server_url,
                        headers=self._build_headers(creds),
                        json=self._jsonrpc("tools/call", {
                            "name": tool_name,
                            "arguments": tool_args,
                        }),
                    )
                    call_resp.raise_for_status()
                    call_data = call_resp.json()

                    if "error" in call_data:
                        err_msg = call_data["error"].get("message", "Unknown error")
                        result.errors.append(f"{tool_name}: {err_msg}")
                        result.files_failed += 1
                        continue

                    tool_result = call_data.get("result", {})
                    json_bytes = json.dumps(
                        {"tool": tool_name, "result": tool_result, "synced_at": today},
                        indent=2,
                    ).encode("utf-8")

                    filename = f"mcp_{tool_name}_{today}.json"
                    file_id = await self._store_synced_file(
                        filename=filename,
                        content_bytes=json_bytes,
                        document_type="mcp_tool_result",
                        ctx=ctx,
                    )
                    result.files_synced += 1
                    result.total_bytes += len(json_bytes)
                    result.file_ids.append(file_id)

                except httpx.HTTPStatusError as exc:
                    msg = f"{tool_name}: HTTP {exc.response.status_code}"
                    logger.warning("mcp_tool_call_failed", tool=tool_name, error=msg)
                    result.errors.append(msg)
                    result.files_failed += 1
                # rationale: MCP sync best-effort; typed ConnectorError surfaced + retried on next tick
                except Exception as exc:
                    msg = f"{tool_name}: {exc}"
                    logger.warning("mcp_tool_call_failed", tool=tool_name, error=msg)
                    result.errors.append(msg)
                    result.files_failed += 1

        result.source_metadata = {"server_url": server_url, "date": today}
        return result

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _get_creds(self, ctx: ConnectorContext) -> dict:
        from cyrenza.connectors.sync_engine import get_stored_credentials

        encrypted = get_stored_credentials(ctx, self.connector_type)
        return decrypt_credentials(encrypted, ctx.encryption_key)

    @staticmethod
    def _validate_url(url: str) -> None:
        """SSRF protection — delegate to the security validators module."""
        try:
            validate_webhook_url(url)
        # rationale: MCP sync best-effort; typed ConnectorError surfaced + retried on next tick
        except Exception as exc:
            raise ConnectorError(
                f"MCP server URL blocked by SSRF validation: {exc}",
                connector_type="mcp",
            )

    @staticmethod
    def _build_headers(creds: dict) -> dict[str, str]:
        headers = dict(_JSONRPC_HEADERS)
        auth_header = creds.get("auth_header")
        if auth_header:
            headers["Authorization"] = auth_header
        return headers

    @staticmethod
    def _jsonrpc(method: str, params: dict) -> dict:
        """Build a JSON-RPC 2.0 request envelope."""
        return {
            "jsonrpc": "2.0",
            "id": 1,
            "method": method,
            "params": params,
        }
