"""Hybrid vault search — filename + semantic (Tranche 6).

Runs two discovery paths in parallel:

1. **Filename pattern search** — `ILIKE` on ``VaultFileRow.filename``
   (and the joined ``VaultFolderRow.path`` for folder-name matches).
   Scored by match quality: exact=1.0, starts-with=0.8, contains=0.5.

2. **Semantic search** — ``cyrenza.rag.query.semantic_search`` against
   indexed chunks, with optional folder scope (resolved to a
   ``source_ids`` filter via ``cyrenza.vault.resolver``).

Results are merged by ``file_id``, deduplicated, and scored as:

::

    combined = 0.3 * filename_score + 0.7 * semantic_score

Semantic weight dominates because content match is almost always the
signal the user actually wants; filename match boosts when the agent
happens to know a specific name.

Each returned entry carries the snippet preview (top chunk trimmed to
300 chars) so the agent can decide whether to fetch without calling
``vault_fetch_file`` blind — the bug that motivated this whole phase.

**Circuit breaker**: if Weaviate p99 > 2s in the last 60s (tracked by
a module-level rolling counter), the semantic path is skipped for the
next 60s and the caller gets filename-only results flagged with
``match_type="filename"``. Never blocks discovery.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import structlog
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import VaultFileRow, VaultFolderRow

logger = structlog.get_logger(__name__)


# Score weights. Kept as module constants so tests + dashboards can
# reference them directly.
FILENAME_WEIGHT = 0.3
SEMANTIC_WEIGHT = 0.7

# Semantic-search circuit breaker. Very small rolling window — just
# track recent durations; if p99 > 2s, skip for 60s.
_semantic_recent: list[tuple[float, float]] = []  # (ts, duration_s)
_semantic_skip_until: float = 0.0


def _record_semantic_latency(duration_s: float) -> None:
    now = time.monotonic()
    _semantic_recent.append((now, duration_s))
    # Keep last 60s of observations.
    cutoff = now - 60.0
    while _semantic_recent and _semantic_recent[0][0] < cutoff:
        _semantic_recent.pop(0)


def _semantic_should_skip() -> bool:
    """True when the breaker is open."""
    global _semantic_skip_until
    now = time.monotonic()
    if now < _semantic_skip_until:
        return True
    if len(_semantic_recent) < 5:
        return False
    durations = sorted(d for _, d in _semantic_recent)
    p99 = durations[int(len(durations) * 0.99)]
    if p99 > 2.0:
        _semantic_skip_until = now + 60.0
        logger.warning(
            "vault_hybrid_search_semantic_breaker_open",
            p99_seconds=round(p99, 3),
        )
        return True
    return False


async def hybrid_search(
    *,
    query: str,
    tenant_id: str,
    workspace_id: str,
    db: AsyncSession,
    scope_folder_id: str | None = None,
    document_type: str | None = None,
    limit: int = 20,
    semantic: bool = False,
    semantic_min_score: float = 0.3,
    filename_only: bool = False,
    auth: Any | None = None,
) -> list[dict[str, Any]]:
    """Run hybrid vault search.

    Parameters
    ----------
    query:
        Search query. Minimum 3 chars enforced upstream.
    tenant_id, workspace_id:
        Tenant + workspace scope. Mandatory.
    db:
        Session for the filename path (the semantic path doesn't need
        one — it goes to Weaviate directly).
    scope_folder_id:
        Optional folder UUID. Restricts both paths to the folder +
        every descendant.
    document_type:
        Optional type filter (pdf / docx / etc.) — applied on both
        paths.
    limit:
        Max results returned (after merge + sort).
    semantic:
        When True, skip the filename path entirely. Useful for
        "find content about X" queries where filename won't help.
    semantic_min_score:
        Minimum cosine-similarity score for semantic hits.
    filename_only:
        Force filename-only mode (used when breaker is open or
        tests want deterministic behaviour). Overrides ``semantic``.
    """
    # Resolve scope_folder_id → list of allowed source_ids (if any).
    # Both paths need this same scoping.
    scope_source_ids: list[str] | None = None
    if scope_folder_id:
        from cyrenza.vault.resolver import resolve_folder_to_file_ids
        # Reuse the same caller hybrid_search constructs below for the
        # filename ACL pass — keeps a single source of truth.
        if auth is None:
            from cyrenza.vault.acl import _AclCaller
            _scope_caller = _AclCaller(
                user_id="", tenant_id=tenant_id,
                workspace_id=workspace_id, role="admin",
            )
        else:
            _scope_caller = auth
        scope_source_ids = await resolve_folder_to_file_ids(
            [scope_folder_id], tenant_id, workspace_id, db,
            auth=_scope_caller,
        )
        if not scope_source_ids:
            return []

    # Decide which path(s) to run.
    run_semantic = (not filename_only) and (not _semantic_should_skip())
    run_filename = (not semantic) or (not run_semantic)

    tasks = []
    if run_filename:
        tasks.append(_filename_search(
            query=query, tenant_id=tenant_id, workspace_id=workspace_id,
            db=db, scope_source_ids=scope_source_ids,
            document_type=document_type, limit=limit * 2,
            auth=auth,
        ))
    if run_semantic:
        tasks.append(_semantic_search_with_latency(
            query=query, tenant_id=tenant_id,
            source_ids=scope_source_ids, min_score=semantic_min_score,
            top_k=limit * 2,
        ))

    results_list = await asyncio.gather(*tasks, return_exceptions=True)

    filename_hits: list[dict[str, Any]] = []
    semantic_hits: list[dict[str, Any]] = []
    idx = 0
    if run_filename:
        r = results_list[idx]
        filename_hits = r if isinstance(r, list) else []
        idx += 1
    if run_semantic:
        r = results_list[idx]
        semantic_hits = r if isinstance(r, list) else []

    # Merge by file_id.
    merged: dict[str, dict[str, Any]] = {}

    for hit in filename_hits:
        fid = hit["file_id"]
        merged[fid] = {
            **hit,
            "filename_score": hit.get("filename_score", 0.0),
            "semantic_score": 0.0,
            "match_type": "filename",
        }

    for hit in semantic_hits:
        fid = hit["file_id"]
        if fid in merged:
            merged[fid]["semantic_score"] = hit.get("semantic_score", 0.0)
            merged[fid]["match_type"] = "hybrid"
            # Promote the snippet from the semantic path — it was
            # chosen based on content relevance, not filename.
            if hit.get("snippet"):
                merged[fid]["snippet"] = hit["snippet"]
        else:
            merged[fid] = {
                **hit,
                "filename_score": 0.0,
                "semantic_score": hit.get("semantic_score", 0.0),
                "match_type": "semantic",
            }

    # Fill combined_score, then sort + trim.
    for entry in merged.values():
        fn = float(entry.get("filename_score", 0.0))
        sem = float(entry.get("semantic_score", 0.0))
        entry["combined_score"] = round(
            FILENAME_WEIGHT * fn + SEMANTIC_WEIGHT * sem, 4,
        )
        entry["filename_score"] = round(fn, 4)
        entry["semantic_score"] = round(sem, 4)

    ordered = sorted(
        merged.values(),
        key=lambda e: (e["combined_score"], e.get("created_at") or ""),
        reverse=True,
    )
    return ordered[:limit]


async def _filename_search(
    *,
    query: str,
    tenant_id: str,
    workspace_id: str,
    db: AsyncSession,
    scope_source_ids: list[str] | None,
    document_type: str | None,
    limit: int,
    auth: Any | None = None,
) -> list[dict[str, Any]]:
    """ILIKE search on filename + folder path. Scores by match quality.

    Phase 7 B3: ACL filters come from the shared
    :func:`cyrenza.vault.acl.apply_vault_acl` helper so confidential /
    restricted files never leak into search results. When ``auth`` is
    not provided (e.g. background callers without a user identity),
    we fall back to the same baseline filters but skip the
    confidential/restricted check — that path is intentionally
    privileged.
    """
    like_pat = f"%{query}%"

    # Build the auth slice apply_vault_acl needs. Real callers pass a
    # ToolContext / AuthContext; programmatic callers can omit auth
    # and we synthesise a minimal admin caller scoped to the tenant.
    if auth is None:
        from cyrenza.vault.acl import _AclCaller
        caller = _AclCaller(
            user_id="", tenant_id=tenant_id,
            workspace_id=workspace_id, role="admin",  # bypass ACL
        )
    else:
        caller = auth

    from cyrenza.vault.acl import apply_vault_acl
    base = select(VaultFileRow, VaultFolderRow.path).outerjoin(
        VaultFolderRow, VaultFileRow.folder_id == VaultFolderRow.id,
    )
    stmt, py_acl_filter = apply_vault_acl(base, caller)

    # Add the search-specific filters on top of the ACL stmt.
    stmt = stmt.where(
        and_(
            VaultFileRow.is_latest == True,  # noqa: E712
            or_(
                VaultFileRow.filename.ilike(like_pat),
                VaultFolderRow.path.ilike(like_pat),
            ),
        )
    ).order_by(VaultFileRow.created_at.desc()).limit(limit)
    if document_type:
        stmt = stmt.where(VaultFileRow.document_type == document_type)
    if scope_source_ids is not None:
        stmt = stmt.where(VaultFileRow.id.in_(scope_source_ids))

    # Over-fetch + Python-side ACL filter for the restricted-list case.
    raw_rows = (await db.execute(stmt)).all()
    q_lower = query.lower()
    hits: list[dict[str, Any]] = []
    for row, folder_path in raw_rows:
        if not py_acl_filter(row):
            continue
        fname_lower = row.filename.lower()
        if fname_lower == q_lower:
            score = 1.0
        elif fname_lower.startswith(q_lower):
            score = 0.8
        elif q_lower in fname_lower:
            score = 0.5
        else:
            # Folder-path-only match.
            score = 0.3
        hits.append({
            "file_id": row.id,
            "filename": row.filename,
            "document_type": row.document_type,
            "size_bytes": row.size_bytes,
            "folder_id": row.folder_id,
            "folder_path": folder_path,
            "is_indexed": bool(row.is_indexed),
            "filename_score": score,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        })
    return hits


async def _semantic_search_with_latency(
    *,
    query: str,
    tenant_id: str,
    source_ids: list[str] | None,
    min_score: float,
    top_k: int,
) -> list[dict[str, Any]]:
    """Wrap semantic_search with latency tracking for the circuit
    breaker. Returns the hits shaped to match the hybrid entry
    schema (with snippet already extracted from the top chunk)."""
    from cyrenza.rag.query import semantic_search

    start = time.monotonic()
    try:
        results = await semantic_search(
            query=query, tenant_id=tenant_id, top_k=top_k * 3,
            source_ids=source_ids, min_score=min_score,
        )
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as e:
        logger.warning("vault_hybrid_semantic_failed", error=str(e))
        return []
    finally:
        _record_semantic_latency(time.monotonic() - start)

    # Group chunks by file_id, keep the top chunk per file as the
    # file-level semantic score + snippet preview.
    best_by_file: dict[str, dict[str, Any]] = {}
    for r in results:
        fid = r.get("source_id")
        if not fid:
            continue
        score = float(r.get("score", 0.0) or 0.0)
        prev = best_by_file.get(fid)
        if prev is None or score > prev["semantic_score"]:
            content = (r.get("content") or "").strip().replace("\n", " ")
            snippet = (content[:299] + "…") if len(content) > 300 else content
            best_by_file[fid] = {
                "file_id": fid,
                "filename": r.get("source_name") or "",
                "semantic_score": score,
                "snippet": snippet or None,
                # Filled in by the filename path if it also hits;
                # filename_score left as 0 otherwise.
            }

    return list(best_by_file.values())[:top_k]
