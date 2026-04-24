# MCP Bridge Reference Server

Minimal FastAPI MCP server demonstrating the three methods
Cyrenza's MCP Bridge exercises: `initialize`, `tools/list`,
`tools/call`.

See [the developer guide](../../../docs/developers/mcp-bridge.md)
for the full protocol contract and registration instructions.

## Quickstart

```bash
cd examples/mcp-bridge/example-server
pip install -e .
python server.py
# Listens on http://127.0.0.1:8765/rpc
```

## Exposed tools

| Tool | Purpose | Arguments |
|---|---|---|
| `echo` | Returns whatever `message` you send, so you can prove the round-trip works. | `message: str` |
| `get_fake_customer` | Returns a canned customer-profile JSON fixture for exercising the Vault ingestion path. | `customer_id: str` |

## Authentication

The reference server accepts `Authorization: Bearer dev-shared-secret`.
Change it in `server.py` before deploying anywhere beyond local dev.

## Register with a Cyrenza tenant

```bash
curl -X POST http://localhost:8000/v1/connectors \
  -H "Authorization: Bearer <your-cyrenza-jwt>" \
  -H "Content-Type: application/json" \
  -d '{
    "connector_type": "mcp",
    "credentials": {
      "server_url": "http://127.0.0.1:8765/rpc",
      "api_key": "dev-shared-secret",
      "tool_names": ["echo", "get_fake_customer"],
      "tool_arguments": {
        "echo": {"message": "hello from cyrenza"},
        "get_fake_customer": {"customer_id": "cust_demo"}
      }
    },
    "sync_mode": "manual"
  }'
```

Then trigger a manual sync — two JSON files land in the tenant's
Vault (`mcp_echo_YYYY-MM-DD.json`,
`mcp_get_fake_customer_YYYY-MM-DD.json`).

## Production checklist

When you adapt this server to front your real internal API:

1. Replace the hard-coded Bearer token with proper auth (JWT
   validation, mTLS, or your IDP of choice).
2. Serve over HTTPS. Cyrenza rejects non-HTTPS external URLs.
3. Implement real tools that query your internal system; keep the
   `initialize` + `tools/list` shapes identical.
4. Add `429` responses on your own rate limits so Cyrenza retries
   gracefully.
5. Size-cap responses — the Bridge stores whatever you return, so
   paginate or aggregate rather than dumping 100 MB of raw rows.
