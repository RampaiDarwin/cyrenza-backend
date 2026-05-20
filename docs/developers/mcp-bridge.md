# MCP Bridge — Developer Guide

**Status:** shipping (T-AE Phase 1 P1.7).
**Audience:** enterprise developers, solutions engineers, partner
integrations who need Cyrenza agents to pull data from an internal
system we don't have a dedicated connector for.

---

## What this is

Cyrenza speaks **Model Context Protocol (MCP)** as a connector
type. That means any MCP-compatible server — whether open-source,
built in-house, or from a vendor — can be plugged into a tenant as
a first-class data source. Cyrenza calls its tools on a schedule,
stores the JSON responses in the tenant's Vault, indexes them into
RAG, and agents consume the results the same way they consume any
other Vault file.

There is no custom connector code to write per integration. Stand up
an MCP server that speaks your internal API, register it in
Cyrenza's admin UI, and agents can query it within minutes.

## When to use it

Use the MCP Bridge when one of the following is true:

- **Cyrenza doesn't ship a dedicated connector** for the system you
  need (internal CRM, homegrown ERP, proprietary research database,
  regulator-specific filing system, etc.).
- **You cannot open the source system to a direct integration** —
  for example, an internal audit system that only allows a specific
  on-prem gateway to hit it. An MCP server inside your VPC can
  front it.
- **You need more control over the exact transformation** —
  aggregations, redactions, or per-field access policies applied
  before data reaches Cyrenza.

If a dedicated connector exists (QuickBooks, Clio, Google Analytics,
HubSpot, BambooHR, CoStar, Capital IQ, Westlaw, CourtListener),
prefer that — it carries hand-written domain logic the Bridge's
generic tool-call path doesn't replicate.

---

## Architecture at a glance

```
┌───────────────────────────┐    JSON-RPC 2.0    ┌──────────────────────┐
│    Cyrenza sync engine    │ ───────────────>   │   Your MCP server    │
│  (cyrenza/connectors/     │                    │  (any language, any  │
│   mcp_bridge.py)          │ <───────────────   │   host, your VPC)    │
└──────────────┬────────────┘     results        └──────────────────────┘
               │
               ▼
┌──────────────────────────────────────────────────────────────────────┐
│                    Tenant Vault (cyrenza/vault/)                      │
│    mcp_{tool_name}_{YYYY-MM-DD}.json  →  agent RAG + direct reads     │
└──────────────────────────────────────────────────────────────────────┘
```

- **Protocol:** MCP 2024-11-05 over JSON-RPC 2.0 (HTTP POST).
- **Credentials:** stored Fernet-encrypted at rest via the standard
  `ConnectorContext.encryption_key` path. Cyrenza passes the API key
  your MCP server expects as a Bearer token in the `Authorization`
  header.
- **Scheduling:** the same sync-engine loop that drives every other
  connector. Sync mode is configurable per-tenant (manual / cron /
  webhook).
- **Storage:** each tool call's JSON output lands as one Vault file
  named `mcp_{tool_name}_{YYYY-MM-DD}.json`, with `document_type =
  "mcp_tool_result"` so agents can retrieve, chunk, and cite it.
- **Agent access:** agents use `vault_search` / `vault_fetch_chunks`
  / `vault_search` against the Vault — they never address the MCP
  server directly. The Bridge is a data source, not a tool surface.

## Protocol contract

Cyrenza's Bridge implements the **client** half of MCP. Your server
must handle these three methods on the single JSON-RPC endpoint:

### `initialize`

Called at the start of every sync to negotiate protocol version.

**Request:**
```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "initialize",
  "params": {
    "protocolVersion": "2024-11-05",
    "capabilities": {},
    "clientInfo": {"name": "cyrenza", "version": "4.0"}
  }
}
```

**Expected response:**
```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "result": {
    "protocolVersion": "2024-11-05",
    "capabilities": {"tools": {}},
    "serverInfo": {"name": "your-mcp-server", "version": "1.0.0"}
  }
}
```

### `tools/list`

Called by `test_connection` during the admin setup flow. Must
return every tool the server exposes.

**Request:**
```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "method": "tools/list",
  "params": {}
}
```

**Expected response:**
```json
{
  "jsonrpc": "2.0",
  "id": 2,
  "result": {
    "tools": [
      {
        "name": "get_customer_summary",
        "description": "Fetch a single customer's profile, including outstanding contracts and support cases.",
        "inputSchema": {
          "type": "object",
          "properties": {
            "customer_id": {"type": "string"}
          },
          "required": ["customer_id"]
        }
      }
    ]
  }
}
```

The `description` field is critical — Cyrenza admins see it when
deciding which tools to enable per tenant. Describe what the tool
returns, not just what it does.

### `tools/call`

Called on every sync tick for each enabled tool. Arguments come
from the tenant's connector credentials (`tool_arguments[tool_name]`).

**Request:**
```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "method": "tools/call",
  "params": {
    "name": "get_customer_summary",
    "arguments": {"customer_id": "cust_12345"}
  }
}
```

**Expected response:**
```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "result": {
    "content": [
      {
        "type": "text",
        "text": "{\"customer_id\": \"cust_12345\", \"name\": \"Acme Inc.\", ...}"
      }
    ],
    "isError": false
  }
}
```

The `result` object lands verbatim in the Vault file under the
`result` key (alongside `tool` and `synced_at`). Most teams return
structured JSON inside `content[0].text` so downstream agents can
parse it; free-form text also works.

### Error shape

If a tool call can't succeed, return a proper JSON-RPC error
object. Cyrenza logs the message and increments `files_failed` —
the sync continues for other tools.

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "error": {
    "code": -32603,
    "message": "Customer not found",
    "data": {"customer_id": "cust_12345"}
  }
}
```

## Authentication

The Bridge authenticates via Bearer token. The tenant's admin
stores the token in the connector credentials; Cyrenza sends it on
every request:

```
Authorization: Bearer {tenant-provided-api-key}
```

Your server validates the token however you like (shared secret,
JWT issued by your auth service, etc.). Cyrenza never inspects the
token beyond passing it through.

## Registering a server in a tenant

Admin UI or API path:

```http
POST /v1/connectors
Content-Type: application/json

{
  "connector_type": "mcp",
  "credentials": {
    "server_url": "https://mcp.internal.your-company.com/rpc",
    "api_key": "your-shared-secret",
    "tool_names": ["get_customer_summary", "list_open_contracts"],
    "tool_arguments": {
      "get_customer_summary": {"customer_id": "cust_12345"},
      "list_open_contracts": {}
    }
  },
  "sync_mode": "cron",
  "cron": "0 */6 * * *"
}
```

Credential fields:

| Field | Required | Description |
|---|---|---|
| `server_url` | yes | Full URL to the MCP JSON-RPC endpoint. Must be HTTPS in production; HTTP is accepted only when the host is on an internal-network allowlist. |
| `api_key` | yes | Bearer token sent with every request. |
| `tool_names` | yes (either here or as `resource_ids` per sync) | Which tools to call on each sync tick. |
| `tool_arguments` | optional | Per-tool argument map. Keys are tool names; values are dicts passed as `params.arguments` to `tools/call`. |

## Security posture

- **Credentials at rest:** Fernet-encrypted, separate key per
  tenant. Never logged.
- **URL allowlist:** `cyrenza.security.validators.validate_webhook_url`
  runs on the server URL at sync time. External servers must be
  HTTPS. The production sidecar blocks SSRF against
  link-local / private / metadata ranges unless explicitly
  whitelisted.
- **Size limits:** tool responses are stored as-is; no size cap
  beyond the tenant's Vault quota. Design your MCP server to
  avoid 100MB+ responses (paginate, filter, aggregate).
- **Rate limits:** Cyrenza applies the same tenant-scoped sync
  rate limits as any other connector. Your MCP server should
  return `429` on its own rate limits; Cyrenza logs + retries on
  the next tick.

## Observability

Every MCP sync emits:

- `cyrenza_connector_sync_duration_seconds` with labels
  `connector_type="mcp"`, `tenant_id`, `outcome`.
- `cyrenza_connector_files_synced_total` / `_files_failed_total`.
- Per-tool-call failure log lines:
  `mcp_tool_call_failed tool=<name> error=<msg>`.

Check the admin UI's connector sync log for per-run summaries, or
query `ConnectorSyncLogRow` directly.

## Reference implementation

A minimal Python FastAPI MCP server is included in the repo:

```
examples/mcp-bridge/example-server/
├── README.md
├── pyproject.toml
└── server.py
```

Run it locally:

```bash
cd examples/mcp-bridge/example-server
pip install -e .
python server.py
# Listens on http://127.0.0.1:8765/rpc
```

Then register it in a dev tenant with
`server_url=http://127.0.0.1:8765/rpc` and
`api_key=dev-shared-secret`.

The reference server exposes two tools — `echo` (trivial
round-trip) and `get_fake_customer` (canned JSON fixture) — so you
can exercise every code path in the Bridge without hooking up a
real backend.

## FAQ

**Q: Can my MCP server call back into Cyrenza?**
Yes — use a Cyrenza webhook registration (`/v1/webhooks`) with the
standard HMAC contract (see `cyrenza.webhooks.dispatch`). Do NOT
push events into Cyrenza via MCP; MCP is poll-only in this Bridge.

**Q: Can I expose a tool that takes per-request user input?**
Not via the Bridge — the Bridge is a scheduled data pull, not a
per-chat-turn tool surface. If you need an agent to call a tool
with dynamic arguments at chat time, author a native Cyrenza tool
under `cyrenza/tools/` instead.

**Q: Does the Bridge support MCP resources or prompts?**
Not today. Only `tools/list` and `tools/call` are exercised. MCP's
resources / prompts surfaces are a planned extension; open a
request if you need them before we get there.

**Q: How often does the Bridge sync?**
Driven by the tenant's `sync_mode`. `cron` follows the tenant's
cron; `manual` runs only on admin-triggered sync; `webhook` runs
on inbound webhook. Typical production cadence is 4-6x / day.

**Q: What happens if two tools have the same `name`?**
Last-write wins on the Vault file (overwrites the earlier file for
the same day). Distinct tool names per server.

---

## Changelog

- **2026-04 (T-AE P1.7):** Initial public documentation + reference
  server. Bridge itself has been live since the Tranche 6
  connector-framework refactor.
