#!/usr/bin/env python
"""Tool-use block in a streamed turn — verification log row 8.

Streams a turn that REQUIRES vault retrieval (specific document detail
the agent doesn't have in context) and captures the SSE content blocks.
PASS = at least one `content_block_start` with type `tool_use` appears
mid-stream (a vault tool), proving the 9-event protocol carries tool
calls, not just text — the gap left when earlier calculator baits were
answered inline.

    .venv/bin/python -m scripts.verify_tooluse_stream --email <e> --password <p>
"""
from __future__ import annotations

import argparse
import json

import httpx

BASE = "http://localhost:8000"
PROMPT = (
    "Look in this workspace's vault and quote the exact escalation-clause "
    "wording from the Atlantic Quarter anchor lease, then give the "
    "lease expiry date. Use the vault tools — do not answer from memory."
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True)
    ap.add_argument("--password", required=True)
    args = ap.parse_args()

    c = httpx.Client(base_url=BASE, timeout=httpx.Timeout(1800.0, connect=10.0))
    r = c.post("/v1/auth/login", json={"email": args.email, "password": args.password})
    if r.status_code != 200:
        print(f"[FAIL] login {r.status_code}")
        return 1
    auth = {"Authorization": f"Bearer {r.json()['access_token']}"}
    ws = c.get("/v1/workspaces", headers=auth).json()
    items = ws if isinstance(ws, list) else (ws.get("workspaces") or ws.get("items") or [])
    workspace_id = items[0].get("workspace_id") or items[0].get("id")

    tool_blocks: list[str] = []
    block_types: list[str] = []
    event = None
    with c.stream(
        "POST", "/v1/chat/completions", headers=auth,
        json={
            "message": PROMPT, "workspace_id": workspace_id,
            # Cyrenza is the only public Assistant identity. Capability
            # selection remains internal and must not be forced by scripts.
            "stream": True,
        },
    ) as resp:
        for line in resp.iter_lines():
            if not line:
                continue
            if line.startswith("event: "):
                event = line[7:].strip()
            elif line.startswith("data: ") and event == "content_block_start":
                try:
                    data = json.loads(line[6:])
                except Exception:
                    continue
                cb = data.get("content_block", data)
                btype = cb.get("type", "")
                block_types.append(btype)
                if btype == "tool_use":
                    tool_blocks.append(cb.get("name", "?"))

    print(f"content_block types seen: {block_types}")
    print(f"tool_use blocks: {tool_blocks}")
    ok = bool(tool_blocks)
    print(f"\n[{'PASS' if ok else 'FAIL'}] tool_use content block streamed "
          f"({len(tool_blocks)} tool call(s): {tool_blocks})")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
