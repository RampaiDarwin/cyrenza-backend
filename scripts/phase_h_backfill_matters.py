"""Phase H Week 1 — backfill script.

Scans existing rows that carry an ``entity_type`` + ``entity_id`` pair
(memories, vault folders, vault files, artifacts) and ensures every
distinct (tenant_id, entity_type, entity_id) tuple has a corresponding
``MatterRow``. Idempotent — safe to re-run.

Run after migration 074 + 075 have applied. Defaults to dry-run; pass
``--apply`` to actually create matter rows.

Usage:

    # Dry run — report distinct entities and how many matter rows would be created
    .venv/bin/python -m scripts.phase_h_backfill_matters

    # Apply — create matter rows for every distinct entity tuple
    .venv/bin/python -m scripts.phase_h_backfill_matters --apply

    # Single tenant
    .venv/bin/python -m scripts.phase_h_backfill_matters --apply --tenant-id <id>

After running with ``--apply``, the CI gate
``tests/test_matter_workplan_consistency.py`` (a Phase H follow-on)
will assert no entity reference is missing a matter row.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from collections import defaultdict
from collections.abc import Iterable

import structlog
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.db import get_session_factory, init_db
from cyrenza.matters import resolve_matter

logger = structlog.get_logger(__name__)


# Tables and column pairs to scan. Each entry is
# (table_name, tenant_col, entity_type_col, entity_id_col, name_col_or_none).
# Sourced from the entity-scoping migration (066) plus the vault folder
# convention (folders carry matter_id-shaped names today; the backfill
# treats the folder name as a candidate entity).
_SCAN_SOURCES: list[tuple[str, str, str, str, str | None]] = [
    # MemoryRow rows scoped to an entity
    ("memories", "tenant_id", "entity_type", "entity_id", None),
    # VaultFile rows that already carry entity_type / entity_id
    ("vault_files", "tenant_id", "entity_type", "entity_id", "filename"),
    # ArtifactRow rows scoped to a matter / deal / property
    ("artifacts", "tenant_id", "entity_type", "entity_id", "title"),
    # AgentConsultation rows
    ("agent_consultations", "tenant_id", "entity_type", "entity_id", None),
]


_VALID_ENTITY_TYPES = {
    "matter", "deal", "property", "engagement", "client", "project",
}


async def scan_distinct_entities(
    db: AsyncSession,
    tenant_id_filter: str | None = None,
) -> dict[tuple[str, str, str], dict]:
    """Walk every entity-scoped table and collect distinct
    (tenant_id, entity_type, entity_id) tuples. Returns a dict keyed by
    the tuple with metadata: row_count per table, suggested name."""
    distinct: dict[tuple[str, str, str], dict] = defaultdict(
        lambda: {"sources": defaultdict(int), "names": []},
    )

    for table_name, tenant_col, type_col, id_col, name_col in _SCAN_SOURCES:
        # Build a SELECT over distinct (tenant, type, id) tuples on the
        # table, optionally filtered by tenant_id.
        sql = (
            f"SELECT {tenant_col}, {type_col}, {id_col}"
        )
        if name_col:
            sql += f", MAX({name_col}) AS suggested_name"
        sql += (
            f", COUNT(*) AS row_count "
            f"FROM {table_name} "
            f"WHERE {type_col} IS NOT NULL AND {id_col} IS NOT NULL "
        )
        params: dict = {}
        if tenant_id_filter:
            sql += f"AND {tenant_col} = :tenant_id "
            params["tenant_id"] = tenant_id_filter
        sql += f"GROUP BY {tenant_col}, {type_col}, {id_col}"

        try:
            result = await db.execute(text(sql), params)
            rows = result.fetchall()
        except Exception as exc:
            logger.warning(
                "phase_h_backfill_table_skipped",
                table=table_name, error=str(exc)[:200],
            )
            continue

        for row in rows:
            tenant_id, entity_type, entity_id = row[0], row[1], row[2]
            if not tenant_id or not entity_type or not entity_id:
                continue
            entity_id_norm = (entity_id or "").strip().lower()
            if not entity_id_norm:
                continue
            if entity_type not in _VALID_ENTITY_TYPES:
                # Unknown entity_type values appear in some legacy data.
                # Skip — the backfill only creates matters for the
                # documented entity types.
                logger.debug(
                    "phase_h_backfill_skip_unknown_entity_type",
                    table=table_name, entity_type=entity_type,
                    entity_id=entity_id,
                )
                continue

            key = (tenant_id, entity_type, entity_id_norm)
            distinct[key]["sources"][table_name] += int(row[-1])
            if name_col and len(row) > 3 and row[3]:
                distinct[key]["names"].append(str(row[3]))

    return distinct


async def upsert_matters_from_scan(
    distinct: dict[tuple[str, str, str], dict],
    db: AsyncSession,
    apply: bool,
) -> tuple[int, int]:
    """Run :func:`resolve_matter` for every distinct entity tuple. Returns
    ``(created_count, already_existed_count)``."""
    created = 0
    existed = 0

    for (tenant_id, entity_type, entity_id), meta in distinct.items():
        # Pick a sensible name candidate. Prefer the most common name we
        # saw across the source tables; fall back to entity_id.
        names: list[str] = meta.get("names") or []
        name_choice: str | None = None
        if names:
            # Most common — take the last name as a simple proxy.
            name_choice = names[-1][:200]

        if not apply:
            logger.info(
                "phase_h_backfill_dry_run",
                tenant_id=tenant_id,
                entity_type=entity_type,
                entity_id=entity_id,
                name=name_choice or entity_id,
                source_tables=dict(meta["sources"]),
            )
            existed += 1  # treated as no-op in dry mode
            continue

        # Apply path — resolve_matter is idempotent so this is safe.
        before = await db.execute(
            text(
                "SELECT 1 FROM matters WHERE tenant_id = :t "
                "AND entity_type = :et AND entity_id = :ei"
            ),
            {"t": tenant_id, "et": entity_type, "ei": entity_id},
        )
        already = before.scalar_one_or_none() is not None

        await resolve_matter(
            tenant_id=tenant_id,
            entity_type=entity_type,
            entity_id=entity_id,
            db=db,
            name=name_choice,
        )
        if already:
            existed += 1
        else:
            created += 1
            logger.info(
                "phase_h_backfill_matter_created",
                tenant_id=tenant_id,
                entity_type=entity_type,
                entity_id=entity_id,
                name=name_choice or entity_id,
            )

    if apply:
        await db.commit()
    return created, existed


async def main(args: Iterable[str]) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Phase H Week 1 backfill — ensure every entity referenced "
            "in memory / vault / artifacts has a matters row."
        ),
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually create rows. Default is dry-run.",
    )
    parser.add_argument(
        "--tenant-id",
        type=str,
        default=None,
        help="Restrict to a single tenant (default: all tenants).",
    )
    parsed = parser.parse_args(list(args))

    await init_db()
    factory = get_session_factory()

    async with factory() as db:
        logger.info(
            "phase_h_backfill_start",
            apply=parsed.apply,
            tenant_id=parsed.tenant_id or "(all)",
        )
        distinct = await scan_distinct_entities(
            db, tenant_id_filter=parsed.tenant_id,
        )
        logger.info(
            "phase_h_backfill_scan_complete",
            distinct_entity_count=len(distinct),
        )

        created, existed = await upsert_matters_from_scan(
            distinct, db, apply=parsed.apply,
        )
        logger.info(
            "phase_h_backfill_complete",
            apply=parsed.apply,
            created=created,
            already_existed=existed,
            total=created + existed,
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main(sys.argv[1:])))
