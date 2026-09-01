#!/usr/bin/env python
"""Private correction storage and recall against real PostgreSQL.

Cyrenza deliberately does not build an inferred cross-workspace memory from
conversation text. This probe verifies the current authority contract instead:
an explicit user correction persists, is recalled in the same conversation,
and is not recalled in another conversation. User preferences live on the user,
Deal facts live in Deals, and institutional knowledge lives in Firm
Intelligence.

    .venv/bin/python -m scripts.verify_memory_live
"""
from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import delete


async def main() -> int:
    from cyrenza.db import _current_tenant_id, get_session_factory, init_db
    from cyrenza.memory.correction_detector import CorrectionDetection
    from cyrenza.memory.recall import recall_for_system_prompt
    from cyrenza.memory.store import store_correction
    from cyrenza.models import MemoryRow

    await init_db()
    factory = get_session_factory()

    tenant = "b4b6bb52-85cc-4e63-9c67-02db22263e4a"
    user = "33b67c2e-b079-4db6-b5f8-a1987512dd05"
    ws = "42b20ea8-01e3-4a8e-a71d-7000f470d46a"
    _current_tenant_id.set(tenant)

    conversation_id = str(uuid.uuid4())
    other_conversation_id = str(uuid.uuid4())
    needle = "The corrected lease expiry is 30 June 2031."

    print("=== 1. persist an explicit conversation correction ===", flush=True)
    async with factory() as db:
        mid = await store_correction(
            detection=CorrectionDetection(
                is_correction=True,
                wrong_statement="The lease expires 30 June 2030.",
                correct_fact=needle,
                confidence=0.99,
            ),
            tenant_id=tenant,
            user_id=user,
            workspace_id=ws,
            conversation_id=conversation_id,
            agent_id="cyrenza",
            db=db,
        )
        await db.commit()
    ok_write = bool(mid)
    print(f"  [{'PASS' if ok_write else 'FAIL'}] stored memory id={mid}")
    if not ok_write:
        return 1

    print("\n=== 2. recall only inside the originating conversation ===", flush=True)
    async with factory() as db:
        same_conversation = await recall_for_system_prompt(
            tenant_id=tenant,
            user_id=user,
            workspace_id=ws,
            conversation_id=conversation_id,
            query="When does the lease expire?",
            db=db,
        )
        other_conversation = await recall_for_system_prompt(
            tenant_id=tenant,
            user_id=user,
            workspace_id=ws,
            conversation_id=other_conversation_id,
            query="When does the lease expire?",
            db=db,
        )
        if mid:
            await db.execute(delete(MemoryRow).where(MemoryRow.id == mid))
            await db.commit()
    same_found = needle in same_conversation
    other_hidden = needle not in other_conversation
    print(f"  [{'PASS' if same_found else 'FAIL'}] correction recalled in its conversation")
    print(f"  [{'PASS' if other_hidden else 'FAIL'}] correction excluded from another conversation")

    print("\n" + "=" * 56)
    if ok_write and same_found and other_hidden:
        print("MEMORY LIVE — correction scope verified end to end.")
        return 0
    print("MEMORY probe FAILED.")
    return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
