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
from sqlalchemy.exc import SQLAlchemyError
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
    scope_source_ids: list[str] | None = None,
    document_type: str | None = None,
    limit: int = 20,
    semantic: bool = False,
    semantic_min_score: float = 0.3,
    filename_only: bool = False,
    auth: Any | None = None,
    entity_type: str | None = None,
    entity_id: str | None = None,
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
    entity_type, entity_id:
        Ethical-wall and entity scope. Authorized source IDs are resolved
        before semantic retrieval and rechecked after retrieval.
    """
    # Resolve scope_folder_id → list of allowed source_ids (if any).
    # Both paths need this same scoping.
    # When the caller passes ``scope_source_ids`` directly (deal-
    # preferential retrieval), the explicit list wins; if a folder
    # scope is also provided, intersect.
    explicit_source_ids: list[str] | None = (
        list(scope_source_ids) if scope_source_ids is not None else None
    )
    folder_source_ids: list[str] | None = None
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
        folder_source_ids = await resolve_folder_to_file_ids(
            [scope_folder_id], tenant_id, workspace_id, db,
            auth=_scope_caller,
        )
        if not folder_source_ids:
            return []

    if explicit_source_ids is not None and folder_source_ids is not None:
        scope_source_ids = list(
            set(explicit_source_ids) & set(folder_source_ids)
        )
        if not scope_source_ids:
            return []
    elif explicit_source_ids is not None:
        scope_source_ids = explicit_source_ids
    elif folder_source_ids is not None:
        scope_source_ids = folder_source_ids
    else:
        scope_source_ids = None

    # Decide which path(s) to run.
    run_semantic = (not filename_only) and (not _semantic_should_skip())
    run_filename = (not semantic) or (not run_semantic)

    semantic_source_ids = scope_source_ids
    if run_semantic:
        semantic_source_ids = await _resolve_authorized_semantic_source_ids(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            db=db,
            auth=auth,
            entity_type=entity_type,
            entity_id=entity_id,
            document_type=document_type,
            scope_source_ids=scope_source_ids,
        )
        if not semantic_source_ids:
            run_semantic = False
            run_filename = not semantic

    tasks = []
    if run_filename:
        tasks.append(_filename_search(
            query=query, tenant_id=tenant_id, workspace_id=workspace_id,
            db=db, scope_source_ids=scope_source_ids,
            document_type=document_type, limit=limit * 2,
            auth=auth,
            entity_type=entity_type, entity_id=entity_id,
        ))
    if run_semantic:
        tasks.append(_semantic_search_with_latency(
            query=query, tenant_id=tenant_id,
            source_ids=semantic_source_ids, min_score=semantic_min_score,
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

    # Phase F (2026-05-15) — semantic-leg ACL + walls post-filter.
    # Weaviate has no wall integration, so every file_id returned by
    # the semantic path must be re-checked against
    # apply_vault_acl_with_walls before reaching the agent. We bulk
    # the check in one SQL pass per request and intersect.
    if semantic_hits:
        semantic_hits = await _filter_semantic_by_acl_and_walls(
            hits=semantic_hits,
            tenant_id=tenant_id, workspace_id=workspace_id,
            db=db, auth=auth,
            entity_type=entity_type, entity_id=entity_id,
        )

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
    entity_type: str | None = None,
    entity_id: str | None = None,
) -> list[dict[str, Any]]:
    """ILIKE search on filename + folder path. Scores by match quality.

    Phase 7 B3: ACL filters come from the shared
    :func:`cyrenza.vault.acl.apply_vault_acl` helper so confidential /
    restricted files never leak into search results. When ``auth`` is
    not provided (e.g. background callers without a user identity),
    we fall back to the same baseline filters but skip the
    confidential/restricted check — that path is intentionally
    privileged.

    Phase F (2026-05-15): when ``entity_type`` is provided AND
    ``auth`` carries a real user identity, walls are resolved via
    :func:`apply_vault_acl_with_walls` so any file scoped to an
    entity the caller is walled off from never reaches the agent.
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

    from cyrenza.vault.acl import apply_vault_acl, apply_vault_acl_with_walls
    base = select(VaultFileRow, VaultFolderRow.path).outerjoin(
        VaultFolderRow, VaultFileRow.folder_id == VaultFolderRow.id,
    )
    # Phase F — prefer the wall-aware async path when we have a real
    # caller and an entity_type. The sync path is preserved for the
    # programmatic admin fallback (auth is None) and for callers that
    # don't pass entity scope.
    if entity_type is not None and auth is not None:
        stmt, py_acl_filter = await apply_vault_acl_with_walls(
            base, caller, db,
            entity_type=entity_type, entity_id=entity_id,
        )
    else:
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
    )
    if document_type:
        stmt = stmt.where(VaultFileRow.document_type == document_type)
    if scope_source_ids is not None:
        stmt = stmt.where(VaultFileRow.id.in_(scope_source_ids))

    # Scan by keyset until ``limit`` authorized filename hits are found.
    # Applying SQL ``LIMIT`` before the JSON-backed restricted ACL check can
    # let inaccessible files consume the whole result window.
    q_lower = query.lower()
    hits: list[dict[str, Any]] = []
    scan_stmt = stmt
    scan_limit = min(max((limit * 2) + 1, 50), 500)
    while len(hits) < limit:
        raw_rows = (await db.execute(
            scan_stmt.order_by(
                VaultFileRow.created_at.desc(), VaultFileRow.id.desc(),
            ).limit(scan_limit)
        )).all()
        if not raw_rows:
            break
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
            if len(hits) >= limit:
                break
        if len(hits) >= limit or len(raw_rows) < scan_limit:
            break
        last_scanned = raw_rows[-1][0]
        scan_stmt = scan_stmt.where(
            (VaultFileRow.created_at < last_scanned.created_at)
            | (
                (VaultFileRow.created_at == last_scanned.created_at)
                & (VaultFileRow.id < last_scanned.id)
            )
        )
    return hits


async def _resolve_authorized_semantic_source_ids(
    *,
    tenant_id: str,
    workspace_id: str,
    db: AsyncSession,
    auth: Any | None,
    entity_type: str | None,
    entity_id: str | None,
    document_type: str | None,
    scope_source_ids: list[str] | None,
) -> list[str]:
    """Resolve the complete authorized semantic corpus before retrieval."""
    from cyrenza.vault.acl import (
        _AclCaller,
        apply_vault_acl,
        apply_vault_acl_with_walls,
    )

    caller = auth or _AclCaller(
        user_id="",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        role="admin",
    )
    base = select(VaultFileRow)
    if entity_type is not None and auth is not None:
        stmt, py_filter = await apply_vault_acl_with_walls(
            base,
            caller,
            db,
            entity_type=entity_type,
            entity_id=entity_id,
        )
    else:
        stmt, py_filter = apply_vault_acl(base, caller)

    stmt = stmt.where(
        VaultFileRow.is_latest == True,  # noqa: E712
        VaultFileRow.is_indexed == True,  # noqa: E712
    )
    if document_type:
        stmt = stmt.where(VaultFileRow.document_type == document_type)
    if scope_source_ids is not None:
        stmt = stmt.where(VaultFileRow.id.in_(scope_source_ids))

    try:
        rows = (await db.execute(stmt)).scalars().all()
    except SQLAlchemyError as exc:
        logger.warning(
            "vault_semantic_authorization_resolution_failed",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            error=str(exc)[:200],
        )
        return []
    return [str(row.id) for row in rows if py_filter(row)]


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
    # 2026-05-19 — snippet length bumped from 300 → 1200 chars so a
    # single search hit carries enough content to ground a citation
    # without a separate vault_fetch_chunks round-trip for high-
    # relevance hits. The 300-char cap was the load-bearing reason
    # agents would search then quote unsourced — the snippet was too
    # thin to cite, and the follow-up fetch often didn't happen.
    snippet_chars = 1200
    best_by_file: dict[str, dict[str, Any]] = {}
    for r in results:
        fid = r.get("source_id")
        if not fid:
            continue
        score = float(r.get("score", 0.0) or 0.0)
        prev = best_by_file.get(fid)
        if prev is None or score > prev["semantic_score"]:
            content = (r.get("content") or "").strip().replace("\n", " ")
            snippet = (
                content[: snippet_chars - 1] + "…"
                if len(content) > snippet_chars
                else content
            )
            # 2026-05-19 — prepend the [SRC:chunk_id:file_id:page]
            # citation seed so the agent can cite directly off the
            # search snippet (the system prompt's INLINE CITATIONS
            # rule says "copy from the SRC tag verbatim"). Without
            # this the chat path produced unsourced quotes.
            chunk_id = r.get("chunk_id") or ""
            page = int(r.get("page") or 0)
            tagged_snippet = (
                f"[SRC:{chunk_id}:{fid}:{page}] {snippet}"
                if snippet and chunk_id
                else snippet
            )
            best_by_file[fid] = {
                "file_id": fid,
                "filename": r.get("source_name") or "",
                "semantic_score": score,
                "snippet": tagged_snippet or None,
                "chunk_id": chunk_id,
                "page": page,
                "section_path": r.get("section_path") or "",
                "context_header": r.get("context_header") or "",
                # 2026-06-11 — web-tool parity: the EXACT copyable token.
                # The [SRC:...] snippet prefix grounds reading; this field
                # is the marker the model copies verbatim into synthesis
                # findings (no SRC→PROV transformation roulette).
                "citation_marker": (
                    f"[PROV:{chunk_id}:{fid}:{page}]" if chunk_id else ""
                ),
                # Filled in by the filename path if it also hits;
                # filename_score left as 0 otherwise.
            }

    return list(best_by_file.values())[:top_k]


async def _filter_semantic_by_acl_and_walls(
    *,
    hits: list[dict[str, Any]],
    tenant_id: str,
    workspace_id: str,
    db: AsyncSession,
    auth: Any | None,
    entity_type: str | None,
    entity_id: str | None,
) -> list[dict[str, Any]]:
    """Phase F (2026-05-15) — re-check every semantic hit against
    :func:`apply_vault_acl_with_walls`.

    Weaviate has no integration with the SQL-side ACL or with walls.
    A chunk's ``source_id`` (the ``file_id``) is the only handle we
    have to verify the caller is actually entitled to see the file
    the chunk came from. We do one SQL round-trip per request:

      1. Build an ACL+walls-aware select over VaultFileRow filtered
         to the file_ids the semantic leg returned.
      2. The same py_filter the filename leg uses drops the
         restricted-with-allowed_users edge case.
      3. Drop any semantic hit whose file_id didn't survive both
         filters.

    When ``auth`` is None (programmatic admin callers), we fall back
    to the sync ACL helper with the same shape — no wall check, no
    user-restricted check (admin contract).
    """
    if not hits:
        return hits

    file_ids = {
        h.get("file_id") for h in hits if h.get("file_id")
    }
    file_ids.discard(None)
    if not file_ids:
        return []

    from cyrenza.vault.acl import (
        _AclCaller,
        apply_vault_acl,
        apply_vault_acl_with_walls,
    )
    if auth is None:
        caller = _AclCaller(
            user_id="", tenant_id=tenant_id,
            workspace_id=workspace_id, role="admin",
        )
    else:
        caller = auth

    base = select(VaultFileRow).where(VaultFileRow.id.in_(file_ids))
    if entity_type is not None and auth is not None:
        stmt, py_filter = await apply_vault_acl_with_walls(
            base, caller, db,
            entity_type=entity_type, entity_id=entity_id,
        )
    else:
        stmt, py_filter = apply_vault_acl(base, caller)

    try:
        rows = (await db.execute(stmt)).scalars().all()
    # rationale: ACL+walls re-check best-effort; on DB blip we drop
    # all semantic results rather than leak files that may be walled.
    except Exception as e:
        logger.warning(
            "vault_hybrid_semantic_acl_recheck_failed",
            error=str(e),
            file_count=len(file_ids),
        )
        return []

    allowed_ids = {row.id for row in rows if py_filter(row)}
    return [h for h in hits if h.get("file_id") in allowed_ids]
