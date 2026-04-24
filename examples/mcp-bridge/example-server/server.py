"""Reference MCP server for the Cyrenza MCP Bridge (T-AE Phase 1 P1.7).

Minimal FastAPI implementation of the three JSON-RPC methods the
Bridge exercises:

  * ``initialize``  — protocol handshake.
  * ``tools/list``  — advertise available tools.
  * ``tools/call``  — invoke a tool and return a result.

Exposes two demo tools — ``echo`` and ``get_fake_customer`` — so
operators can exercise every code path in
``cyrenza.connectors.mcp_bridge`` without hooking up a real
backend.

Run locally:

    python server.py

Listens on http://127.0.0.1:8765/rpc.

Production note: this server is for demonstration only. Replace
the hard-coded Bearer token, implement real tools, and serve over
HTTPS before adapting to any production system.
"""
from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel


# ---------------------------------------------------------------------------
# Auth — hard-coded shared secret. Replace with a real auth layer in prod.
# ---------------------------------------------------------------------------
SHARED_SECRET = "dev-shared-secret"


# ---------------------------------------------------------------------------
# Canned fixture data for ``get_fake_customer``. Replace with a real lookup.
# ---------------------------------------------------------------------------
_FAKE_CUSTOMERS: dict[str, dict[str, Any]] = {
    "cust_demo": {
        "customer_id": "cust_demo",
        "name": "Acme Corporation",
        "industry": "manufacturing",
        "annual_revenue_usd": 180_000_000,
        "primary_contact": {
            "name": "Jordan Lee",
            "email": "jordan.lee@acme.example",
            "role": "Director of Operations",
        },
        "open_contracts": [
            {
                "contract_id": "ctr_mp_2025_014",
                "title": "Master Purchase Agreement — Q3 2025 refresh",
                "value_usd": 4_250_000,
                "renewal_due": "2026-09-30",
            },
        ],
        "support_cases_open": 3,
        "last_interaction": "2026-04-18",
    },
    "cust_12345": {
        "customer_id": "cust_12345",
        "name": "Contoso Ltd.",
        "industry": "financial_services",
        "annual_revenue_usd": 62_000_000,
        "primary_contact": {
            "name": "Priya Ramanathan",
            "email": "priya@contoso.example",
            "role": "Chief Technology Officer",
        },
        "open_contracts": [],
        "support_cases_open": 0,
        "last_interaction": "2026-03-02",
    },
}


# ---------------------------------------------------------------------------
# Tool registry. Each entry is:
#   - name, description (surfaced to Cyrenza admins via tools/list)
#   - input_schema (advisory — Cyrenza passes arguments through as-is)
#   - handler (callable that receives the arguments dict)
# ---------------------------------------------------------------------------


class ToolDef(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]


def _tool_echo(arguments: dict[str, Any]) -> dict[str, Any]:
    message = arguments.get("message", "")
    return {"echoed": message, "length": len(message)}


def _tool_get_fake_customer(arguments: dict[str, Any]) -> dict[str, Any]:
    customer_id = arguments.get("customer_id")
    if not customer_id:
        raise ValueError("customer_id is required")
    record = _FAKE_CUSTOMERS.get(customer_id)
    if record is None:
        raise LookupError(f"Customer {customer_id!r} not found")
    return record


_TOOLS: dict[str, dict[str, Any]] = {
    "echo": {
        "tool": ToolDef(
            name="echo",
            description=(
                "Returns whatever message you send, unchanged. "
                "Useful for verifying round-trip connectivity from "
                "Cyrenza to your MCP server."
            ),
            input_schema={
                "type": "object",
                "properties": {"message": {"type": "string"}},
                "required": ["message"],
            },
        ),
        "handler": _tool_echo,
    },
    "get_fake_customer": {
        "tool": ToolDef(
            name="get_fake_customer",
            description=(
                "Returns a canned customer profile fixture. "
                "Demonstrates the shape a real customer-lookup tool "
                "should return — fully-structured JSON so downstream "
                "Cyrenza agents can parse, cite, and reason over it."
            ),
            input_schema={
                "type": "object",
                "properties": {"customer_id": {"type": "string"}},
                "required": ["customer_id"],
            },
        ),
        "handler": _tool_get_fake_customer,
    },
}


# ---------------------------------------------------------------------------
# FastAPI app — single endpoint, JSON-RPC dispatch inline.
# ---------------------------------------------------------------------------


app = FastAPI(title="Cyrenza MCP Bridge reference server")


def _auth_or_401(authorization: str | None) -> None:
    """Validate the Bearer token. Real servers should use a proper
    auth layer — this is a shared-secret demo."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    if token != SHARED_SECRET:
        raise HTTPException(401, "Invalid bearer token")


def _jsonrpc_ok(request_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _jsonrpc_error(
    request_id: Any, code: int, message: str,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": request_id, "error": err}


@app.post("/rpc")
async def rpc_endpoint(
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    """Single JSON-RPC endpoint. Method-dispatches inline."""
    _auth_or_401(authorization)

    body = await request.json()
    request_id = body.get("id")
    method = body.get("method")
    params = body.get("params") or {}

    if method == "initialize":
        return _jsonrpc_ok(request_id, {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {
                "name": "cyrenza-mcp-example-server",
                "version": "0.1.0",
            },
        })

    if method == "tools/list":
        return _jsonrpc_ok(request_id, {
            "tools": [
                {
                    "name": entry["tool"].name,
                    "description": entry["tool"].description,
                    "inputSchema": entry["tool"].input_schema,
                }
                for entry in _TOOLS.values()
            ],
        })

    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments") or {}
        entry = _TOOLS.get(tool_name)
        if entry is None:
            return _jsonrpc_error(
                request_id,
                code=-32601,
                message=f"Unknown tool: {tool_name}",
            )
        try:
            payload = entry["handler"](arguments)
        except (ValueError, LookupError) as e:
            return _jsonrpc_error(
                request_id, code=-32602, message=str(e),
            )
        except Exception as e:  # noqa: BLE001 — demo server, broad catch
            return _jsonrpc_error(
                request_id, code=-32603,
                message=f"Internal error: {e}",
            )
        return _jsonrpc_ok(request_id, {
            "content": [
                {"type": "text", "text": json.dumps(payload, indent=2)},
            ],
            "isError": False,
        })

    return _jsonrpc_error(
        request_id,
        code=-32601,
        message=f"Method not found: {method}",
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "server:app",
        host="127.0.0.1",
        port=8765,
        log_level="info",
    )
