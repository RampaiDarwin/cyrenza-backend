#!/usr/bin/env python
"""Memory write + recall, live — verification log row 15.

Deterministic proof of the memory MECHANISM against real Postgres +
Ollama embeddings: store a durable CRE preference, then recall it with a
semantically-related (not lexically identical) query and assert it
surfaces. Proves write -> embed -> store -> recall end to end.

(The agent's DECISION to call `remember` is LLM-gated and separate; this
verifies the substrate the agent writes to actually works.)

    .venv/bin/python -m scripts.verify_memory_live
"""
from __future__ import annotations

import asyncio


async def main() -> int:
    from cyrenza.db import _current_tenant_id, get_session_factory, init_db
    from cyrenza.memory.recall import recall_memories
    from cyrenza.memory.store import store_memory

    await init_db()
    factory = get_session_factory()

    tenant = "b4b6bb52-85cc-4e63-9c67-02db22263e4a"
    user = "33b67c2e-b079-4db6-b5f8-a1987512dd05"
    ws = "42b20ea8-01e3-4a8e-a71d-7000f470d46a"
    _current_tenant_id.set(tenant)

    needle = (
        "This firm underwrites Cape Town office acquisitions at a 9.0% "
        "exit cap rate."
    )

    print("=== 1. write (store_memory -> embed -> Postgres) ===", flush=True)
    async with factory() as db:
        mid = await store_memory(
            tenant_id=tenant, user_id=user, workspace_id=ws,
            content=needle, memory_type="preference", importance=0.85,
            db=db, scope="workspace",
        )
        await db.commit()
    ok_write = bool(mid)
    print(f"  [{'PASS' if ok_write else 'FAIL'}] stored memory id={mid}")
    if not ok_write:
        return 1

    print("\n=== 2. recall with a semantically-related query ===", flush=True)
    # Deliberately different wording — exercises the embedding path, not
    # a substring match.
    query = "what cap rate do we assume on exit for offices in Cape Town?"
    async with factory() as db:
        hits = await recall_memories(
            tenant_id=tenant, user_id=user, query=query, db=db,
        )
    contents = [(getattr(h, "content", "") or "") for h in hits]
    found = any("9.0% exit cap" in c or "9.0%" in c and "Cape Town" in c for c in contents)
    print(f"  recalled {len(hits)} memory(ies)")
    for c in contents[:5]:
        print(f"    - {c[:90]}")
    print(f"  [{'PASS' if found else 'FAIL'}] target preference surfaced via recall")

    print("\n" + "=" * 56)
    if ok_write and found:
        print("MEMORY LIVE — write + recall verified end to end.")
        return 0
    print("MEMORY probe FAILED.")
    return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
