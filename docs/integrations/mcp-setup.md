# Connecting Cyrenza to Claude Desktop via MCP

Phase I (2026-05-16) shipped Cyrenza as a Model Context Protocol
server. Any MCP-compatible client — Claude Desktop, Claude Code,
the Anthropic apps — can register Cyrenza and invoke its 160
specialists.

This guide walks through the canonical Claude Desktop setup. The
same wire protocol works for any other MCP client.

## Prerequisites

- A deployed Cyrenza backend (production or dev). You need its
  public URL (e.g. `https://cyrenza.acme-firm.com`).
- A per-tenant API key. Generate one from the Cyrenza admin
  console (`POST /v1/api-keys`) or ask your tenant admin.
- Claude Desktop 1.0+ on macOS / Windows (MCP support landed in
  Claude Desktop's late-2024 build).

## Step 1 — verify the Cyrenza MCP server is reachable

The unauthenticated manifest endpoint is a good first ping. From
any machine:

```bash
curl https://cyrenza.acme-firm.com/v1/mcp/manifest | jq .
```

Expected response (truncated):

```json
{
  "protocolVersion": "2024-11-05",
  "serverInfo": {"name": "cyrenza", "version": "1.0.0"},
  "capabilities": {
    "tools": {"listChanged": false},
    "resources": {"listChanged": false, "subscribe": false},
    "prompts": {"listChanged": false}
  },
  "tools": [
    {"name": "cyrenza.firm_knowledge_check", ...},
    {"name": "cyrenza.vault_search", ...},
    {"name": "cyrenza.invoke_specialist", ...},
    {"name": "cyrenza.list_specialists", ...},
    {"name": "cyrenza.create_artifact", ...}
  ],
  "endpoints": {"messages": "/v1/mcp/messages"},
  "auth": {"type": "bearer", "description": "..."}
}
```

If the request returns 404 or a connection error, double-check the
hostname + that the backend is up. The manifest endpoint requires
no auth, so a successful response means the network path is open.

## Step 2 — add Cyrenza to your Claude Desktop config

Edit Claude Desktop's MCP config file:

- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`

Add a new entry under `mcpServers`:

```json
{
  "mcpServers": {
    "cyrenza": {
      "url": "https://cyrenza.acme-firm.com/v1/mcp/messages",
      "headers": {
        "Authorization": "Bearer cyrenza_sk_YOUR_KEY_HERE"
      }
    }
  }
}
```

Replace:

- The URL with your tenant's deployed host.
- The API key with the one generated in step 0.

Restart Claude Desktop. The Cyrenza tools should now appear in the
tool list when you type `@` in a conversation.

## Step 3 — try the bellwether call

In a fresh Claude Desktop conversation:

> @cyrenza.list_specialists Show me the legal specialists.

Claude routes the request through MCP, Cyrenza returns the legal
specialist roster, and Claude renders it inline.

Then:

> @cyrenza.firm_knowledge_check Have we worked on 338(h)(10) elections before?

Cyrenza runs the Verification-Before-Denial check against the
tenant's firm-knowledge corpus and returns matching prior artifacts.

For end-to-end specialist execution:

> @cyrenza.invoke_specialist
> {"specialist_id": "legal-contract-review", "prompt": "Review this NDA: <paste>"}

Cyrenza runs the full pipeline (specialist agent → tools → reviewer
loop) and returns the cited response.

## Streaming

For long-running specialist invocations, the streaming endpoint at
`POST /v1/mcp/stream` returns NDJSON (newline-delimited JSON) with
each line being either a `notifications/progress` message (one per
text delta) or the final JSON-RPC response. Claude Desktop renders
the progress incrementally; other MCP clients may need an adapter.

Streaming body shape:

```json
{
  "jsonrpc": "2.0", "id": 42, "method": "tools/call",
  "params": {
    "name": "cyrenza.invoke_specialist",
    "arguments": {
      "specialist_id": "legal-contract-review",
      "prompt": "Review this NDA"
    },
    "_meta": {"progressToken": "client-correlation-token"}
  }
}
```

The server streams:

```
{"jsonrpc":"2.0","method":"notifications/progress","params":{"progressToken":"...","progress":1,"message":"Reviewing "}}
{"jsonrpc":"2.0","method":"notifications/progress","params":{"progressToken":"...","progress":2,"message":"the NDA. "}}
...
{"jsonrpc":"2.0","id":42,"result":{"specialist_id":"legal-contract-review","content":"<full text>","usage":{...},"status":"completed_streamed"}}
```

## Troubleshooting

- **401 Unauthorized** — API key is invalid or expired. Generate a
  fresh one via the admin console.
- **404 on /v1/mcp/messages** — the backend doesn't have the MCP
  router mounted. Check deploy logs for Phase I router
  registration.
- **Cyrenza tools missing in Claude Desktop's @ menu** — restart
  Claude Desktop after editing the config; macOS sometimes caches
  the config across launches.
- **Specialist returns "unknown specialist_id"** — call
  `cyrenza.list_specialists` first to discover valid ids (every
  tenant's specialist list is industry-gated).
