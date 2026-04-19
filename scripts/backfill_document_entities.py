"""Tier F3 — per-tenant entity-graph backfill.

One-off operational script. The ingest-time entity extraction hook
(Tier C1) only fires on files uploaded AFTER C1 shipped. This script
retrofits the entity graph for a tenant's pre-existing ``VaultFileRow``s
so they start showing up in ``vault_entity_search`` and in
``top_entities_across_documents`` on corpus runs.

Idempotent by design: ``extract_and_store_entities`` already
deletes-then-inserts per document. Safe to re-run on the same tenant
multiple times. The ``--skip-existing`` gate (default on) avoids
burning Haiku tokens on files that already have entity mentions.

Usage
-----

::

    # Dry-run first — no DB writes, just confirms discoverability.
    python scripts/backfill_document_entities.py \\
        --tenant-id <uuid> --dry-run --limit 50

    # Real run — commit-in-batches, rate-limited via the existing
    # (anthropic, standard) capacity limiter.
    python scripts/backfill_document_entities.py \\
        --tenant-id <uuid> --limit 1000

See ``docs/operations/entity_backfill.md`` for the full runbook.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Any

# Make sure the repo root is on sys.path so we can `import cyrenza.*`
# when the script is invoked directly.
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Backfill DocumentEntityMentionRow for a tenant's "
            "pre-existing vault files."
        ),
    )
    parser.add_argument(
        "--tenant-id", required=True,
        help="Tenant UUID to backfill.",
    )
    parser.add_argument(
        "--workspace-id", default=None,
        help="Optional workspace filter; all workspaces when omitted.",
    )
    parser.add_argument(
        "--limit", type=int, default=1000,
        help="Max files to process this run (default 1000).",
    )
    parser.add_argument(
        "--batch-size", type=int, default=25,
        help="Commit every N files (default 25).",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Log what would happen, no DB writes.",
    )
    parser.add_argument(
        "--no-skip-existing", action="store_true",
        help=(
            "By default the script skips files that already have "
            "entity-mention rows. Pass this flag to force re-run."
        ),
    )
    return parser.parse_args(argv)


async def _select_candidate_files(
    *, tenant_id: str, workspace_id: str | None,
    limit: int, skip_existing: bool, db: Any,
) -> list[Any]:
    """Return the list of VaultFileRows eligible for backfill, capped
    at ``limit``. When ``skip_existing`` is True, rows whose
    ``DocumentEntityMentionRow`` table already has at least one entry
    for them are excluded."""
    from sqlalchemy import select

    from cyrenza.models import DocumentEntityMentionRow, VaultFileRow

    stmt = select(VaultFileRow).where(
        VaultFileRow.tenant_id == tenant_id,
        VaultFileRow.deleted_at.is_(None),
        VaultFileRow.status == "ready",
    )
    if workspace_id:
        stmt = stmt.where(VaultFileRow.workspace_id == workspace_id)
    stmt = stmt.order_by(VaultFileRow.created_at.asc()).limit(limit * 4)

    rows = (await db.execute(stmt)).scalars().all()

    if not skip_existing or not rows:
        return rows[:limit]

    # Drop rows that already have entity mentions.
    file_ids = [r.id for r in rows]
    existing_stmt = select(
        DocumentEntityMentionRow.document_id,
    ).where(
        DocumentEntityMentionRow.tenant_id == tenant_id,
        DocumentEntityMentionRow.document_id.in_(file_ids),
    ).distinct()
    existing = {
        r[0] for r in (await db.execute(existing_stmt)).all()
    }
    filtered = [r for r in rows if r.id not in existing]
    return filtered[:limit]


async def _backfill_one(
    *, row: Any, db: Any, dry_run: bool,
) -> tuple[str, int]:
    """Process one VaultFileRow. Returns ``(outcome, entity_count)`` —
    outcome is one of ``"ok"``, ``"skipped_empty"``, ``"error"``,
    ``"dry_run"``."""
    from cyrenza.knowledge.document_graph import extract_and_store_entities
    from cyrenza.llm.capacity import get_capacity_limiter
    from cyrenza.vault.reader import read_file_content

    try:
        content = await read_file_content(
            storage_path=row.storage_path,
            document_type=row.document_type,
        )
    # rationale: backfill best-effort per file; missing / broken reads
    # log + skip without killing the batch.
    except Exception as exc:
        print(f"  [skip] {row.id} read_failed: {exc!s}"[:200])
        return ("error", 0)

    if not content or not content.strip():
        return ("skipped_empty", 0)

    if dry_run:
        return ("dry_run", 0)

    # Rate-limit against the (anthropic, standard) limiter — same
    # Haiku pool the ingest-time extraction uses. Prevents a 10K-file
    # backfill from starving live traffic.
    limiter = get_capacity_limiter("anthropic", "standard")
    async with limiter:
        extracted = await extract_and_store_entities(
            file_row=row, content=content, db=db,
        )
    return ("ok", len(extracted))


async def _run(args: argparse.Namespace) -> int:
    from cyrenza.db import _session_factory, init_db

    await init_db()
    if _session_factory is None:
        print("ERROR: session factory not initialised", file=sys.stderr)
        return 2

    skip_existing = not args.no_skip_existing
    processed_ok = 0
    processed_error = 0
    processed_empty = 0
    total_entities = 0
    since_last_commit = 0

    async with _session_factory() as db:
        candidates = await _select_candidate_files(
            tenant_id=args.tenant_id,
            workspace_id=args.workspace_id,
            limit=args.limit,
            skip_existing=skip_existing, db=db,
        )
        print(
            f"tenant={args.tenant_id} candidates={len(candidates)} "
            f"limit={args.limit} dry_run={args.dry_run} "
            f"skip_existing={skip_existing}",
        )
        if not candidates:
            print("No files to process — exiting.")
            return 0

        for i, row in enumerate(candidates, start=1):
            outcome, entity_count = await _backfill_one(
                row=row, db=db, dry_run=args.dry_run,
            )
            if outcome == "ok":
                processed_ok += 1
                total_entities += entity_count
                since_last_commit += 1
            elif outcome == "skipped_empty":
                processed_empty += 1
            elif outcome == "dry_run":
                processed_ok += 1
            else:
                processed_error += 1

            if not args.dry_run and since_last_commit >= args.batch_size:
                await db.commit()
                print(
                    f"  [commit] progress={i}/{len(candidates)} "
                    f"ok={processed_ok} entities={total_entities}",
                )
                since_last_commit = 0

        if not args.dry_run and since_last_commit:
            await db.commit()

    print(
        f"done ok={processed_ok} empty={processed_empty} "
        f"errors={processed_error} entities={total_entities}",
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    return asyncio.run(_run(args))


if __name__ == "__main__":
    sys.exit(main())
