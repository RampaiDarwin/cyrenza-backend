"""Folder fan-out for vault_fetch (Tranche 6).

Given a ``folder_id``, return a per-file overview (id + filename +
short content snippet) for every file in the folder subtree, subject
to the ``vault_folder_file_limit`` cap (1000 by default).

Used by ``vault_fetch(folder_id=...)`` to give an agent a quick
overview of a folder's contents without looping ``vault_fetch`` per
file. Also the hook point for the **Phase C routing redirect**: if
the folder is bigger than the ``FANOUT_SOFT_LIMIT`` (20), the helper
returns a partial overview with a ``suggested_next_action`` hint
pointing at ``batch_process``. If the folder exceeds the
``FANOUT_HARD_LIMIT`` (100), the caller is expected to refuse outright
and send the agent to ``batch_process`` via the error path.
"""

from __future__ import annotations

import asyncio
from typing import Any

import structlog
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.config import get_settings
from cyrenza.models import VaultFileRow, VaultFolderRow

logger = structlog.get_logger(__name__)


# Phase C thresholds. Documented in docs/operations/tool_routing_guardrails.md.
FANOUT_SOFT_LIMIT = 20    # overview + redirect hint above this
FANOUT_HARD_LIMIT = 100   # refuse above this (caller raises error)

# Per-file snippet budget + read concurrency.
SNIPPET_CHARS = 300
READ_CONCURRENCY = 16


async def fanout_fetch(
    *,
    folder_id: str,
    tenant_id: str,
    workspace_id: str,
    db: AsyncSession,
    auth: Any,
    query: str | None = None,
) -> dict[str, Any]:
    """Return a folder overview.

    Always returns a dict even on partial-result paths — the caller
    is expected to inspect ``routing_redirected`` / ``suggested_next_action``
    to decide the next move.

    * ``file_count`` — total files (may exceed ``FANOUT_HARD_LIMIT``).
    * ``files`` — per-file overview dicts (capped at
      ``FANOUT_SOFT_LIMIT`` entries once we're past the soft limit).
    * ``truncated_files`` — how many files we DIDN'T include.
    * ``suggested_next_action`` — populated when we think ``batch_process``
      is the right next step.
    * ``routing_redirected`` — True when the caller should refuse to
      proceed (caller will translate to ``ToolResult.error``).
    """
    folder = await _fetch_folder(folder_id, tenant_id, workspace_id, db)
    if folder is None:
        return {
            "folder_id": folder_id,
            "error": "folder_not_found",
            "file_count": 0,
            "files": [],
            "truncated_files": 0,
        }

    # Resolve descendants. Reuses the existing resolver which walks
    # the materialised ``vault_folders.path`` tree.
    from cyrenza.vault.resolver import resolve_folder_to_file_ids
    settings = get_settings()
    all_file_ids = await resolve_folder_to_file_ids(
        [folder_id], tenant_id, workspace_id, db,
        auth=auth,
        max_files=settings.vault_folder_file_limit,
    )
    total = len(all_file_ids)

    # Decide how many files to actually include in the overview.
    if total > FANOUT_HARD_LIMIT:
        return {
            "folder_id": folder.id,
            "folder_path": folder.path,
            "file_count": total,
            "files": [],
            "truncated_files": total,
            "routing_redirected": True,
            "suggested_next_action": {
                "tool": "batch_process",
                "reason": (
                    f"Folder contains {total} files (hard limit: "
                    f"{FANOUT_HARD_LIMIT}). vault_fetch fan-out is for "
                    "overview only and cannot serve folder-wide analysis. "
                    "Use batch_process (or vault_analyze_folder) instead."
                ),
                "recommended_input": {
                    "folder_id": folder.id,
                    "analysis_brief": query or "Analyse every document in the folder.",
                },
            },
        }

    include_count = min(total, FANOUT_SOFT_LIMIT if total > FANOUT_SOFT_LIMIT else total)
    included_ids = all_file_ids[:include_count]

    # Read snippets in parallel with a concurrency cap.
    file_rows = await _fetch_file_rows(included_ids, db)
    sem = asyncio.Semaphore(READ_CONCURRENCY)

    async def _one(row: VaultFileRow) -> dict[str, Any]:
        async with sem:
            snippet = await _extract_snippet(row, query, tenant_id)
        return {
            "file_id": row.id,
            "filename": row.filename,
            "document_type": row.document_type,
            "size_bytes": row.size_bytes,
            "is_indexed": bool(row.is_indexed),
            "content_preview": snippet,
        }

    files_out = await asyncio.gather(*(_one(r) for r in file_rows))

    response: dict[str, Any] = {
        "folder_id": folder.id,
        "folder_path": folder.path,
        "file_count": total,
        "files": files_out,
        "truncated_files": total - include_count,
        "routing_redirected": False,
    }

    # Soft-redirect: plant a hint but still return the overview.
    if total > FANOUT_SOFT_LIMIT:
        response["suggested_next_action"] = {
            "tool": "batch_process",
            "reason": (
                f"Folder contains {total} files. vault_fetch fan-out "
                f"returns overview only (top {FANOUT_SOFT_LIMIT}); use "
                "batch_process (or vault_analyze_folder) for actual "
                "folder-wide analysis."
            ),
            "recommended_input": {
                "folder_id": folder.id,
                "analysis_brief": query or "Analyse every document in the folder.",
            },
        }
    return response


async def _fetch_folder(
    folder_id: str, tenant_id: str, workspace_id: str, db: AsyncSession,
) -> VaultFolderRow | None:
    """Fetch + tenant-check the folder row. Returns None on miss /
    cross-tenant / soft-deleted."""
    folder = await db.get(VaultFolderRow, folder_id)
    if folder is None:
        return None
    if folder.tenant_id != tenant_id:
        return None
    if folder.workspace_id != workspace_id:
        return None
    if folder.deleted_at is not None:
        return None
    return folder


async def _fetch_file_rows(
    file_ids: list[str], db: AsyncSession,
) -> list[VaultFileRow]:
    if not file_ids:
        return []
    result = await db.execute(
        select(VaultFileRow).where(
            and_(
                VaultFileRow.id.in_(file_ids),
                VaultFileRow.deleted_at.is_(None),
                VaultFileRow.status == "ready",
                VaultFileRow.is_latest == True,  # noqa: E712
            )
        )
    )
    # Preserve the input order — so the first N files the resolver
    # returned stay first in the overview.
    by_id = {r.id: r for r in result.scalars().all()}
    return [by_id[fid] for fid in file_ids if fid in by_id]


async def _extract_snippet(
    row: VaultFileRow, query: str | None, tenant_id: str,
) -> str | None:
    """Best-effort snippet extractor.

    Priority:
      1. Query-scoped top chunk when ``query`` is set AND the file is
         indexed.
      2. First indexed chunk's content (file is indexed, no query).
      3. None — caller reads the blob if it needs more.
    """
    if row.is_indexed and query:
        try:
            from cyrenza.tools.vault.chunk_select import top_snippet_for_query
            snippet = await top_snippet_for_query(
                file_id=row.id, query=query,
                tenant_id=tenant_id, max_chars=SNIPPET_CHARS,
            )
            if snippet:
                return snippet
        # rationale: defensive guard; failure is logged at this site, user path unaffected
        except Exception as e:
            logger.debug(
                "fanout_snippet_scoped_failed",
                file_id=row.id, error=str(e)[:200],
            )

    if row.is_indexed:
        try:
            from cyrenza.rag.vector_store import (
                COLLECTION_NAME,
                get_vector_store,
            )
            store = await get_vector_store()
            import weaviate.classes.query as wq
            filters = (
                wq.Filter.by_property("tenant_id").equal(tenant_id)
                & wq.Filter.by_property("source_id").equal(row.id)
            )
            collection = store._tenant_collection(
                COLLECTION_NAME,
                tenant_id,
                create=False,
            )
            if collection is None:
                return None
            response = collection.query.fetch_objects(
                filters=filters,
                limit=1,
            )
            if response.objects:
                text = (
                    response.objects[0].properties.get("content") or ""
                ).strip().replace("\n", " ")
                if len(text) > SNIPPET_CHARS:
                    return text[:SNIPPET_CHARS - 1].rstrip() + "…"
                return text or None
        # rationale: defensive guard; failure is logged at this site, user path unaffected
        except Exception as e:
            logger.debug(
                "fanout_snippet_first_chunk_failed",
                file_id=row.id, error=str(e)[:200],
            )

    return None
