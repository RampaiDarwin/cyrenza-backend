"""Print a read-only provider-statement comparison; never changes billing."""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime
from pathlib import Path

from cyrenza.db import bind_tenant_to_session, clear_current_tenant, close_db, get_session_factory, init_db
from cyrenza.llm.reconciliation import reconcile_provider_statement


async def _run(args: argparse.Namespace) -> dict:
    statement = json.loads(args.statement.read_text(encoding="utf-8"))
    await init_db()
    try:
        async with get_session_factory()() as db:
            await bind_tenant_to_session(db, args.tenant_id)
            return await reconcile_provider_statement(
                db, tenant_id=args.tenant_id, statement=statement,
                start=datetime.fromisoformat(args.start), end=datetime.fromisoformat(args.end),
            )
    finally:
        clear_current_tenant()
        await close_db()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("statement", type=Path)
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--start", required=True, help="Inclusive ISO timestamp with timezone")
    parser.add_argument("--end", required=True, help="Exclusive ISO timestamp with timezone")
    args = parser.parse_args()
    result = asyncio.run(_run(args))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["fully_matched"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
