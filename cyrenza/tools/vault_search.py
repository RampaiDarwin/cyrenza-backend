"""Vault search — hybrid filename + semantic (Tranche 6 rewrite).

Delegates to :mod:`cyrenza.tools.vault.hybrid_search`. The old
filename-only ILIKE path is preserved inside the hybrid helper and
still produces the ``filename_score`` leg of the combined score.

Response shape upgrade:

* every hit carries ``match_type`` (``"filename"`` / ``"semantic"`` /
  ``"hybrid"``) so the agent knows which signal won,
* indexed hits carry a 1200-char ``snippet`` plus the top-chunk
  ``chunk_id`` / ``page`` / ``section_path`` so the agent can ground
  a citation off the search hit alone (without a separate
  ``vault_fetch_chunks`` round-trip for high-relevance matches),
* ``folder_path`` is populated for display,
* three scores — ``filename_score``, ``semantic_score``,
  ``combined_score`` (0.3·fn + 0.7·sem) — so callers can re-sort if
  they want.

The hybrid helper runs filename + semantic in parallel and has a
circuit breaker for Weaviate latency, so the latency floor remains
dominated by the filename query.
"""

from __future__ import annotations

from time import perf_counter
from typing import Any

from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class VaultSearchTool(BaseTool):
    @property
    def name(self) -> str:
        return "vault_search"

    @property
    def description(self) -> str:
        return (
            "Find files in the vault by NAME or CONTENT. Runs a hybrid "
            "search: filename/folder-path pattern match PLUS semantic "
            "content search against indexed chunks. Each hit includes "
            "the top matching chunk as a ~1200-char snippet, the chunk's "
            "chunk_id, page, and section_path — enough to ground a "
            "[PROV:chunk_id:file_id:page] citation directly off the "
            "search result without a separate vault_fetch_chunks call. "
            "\n"
            "USE FOR: 'find the Smith contract', 'locate the SETA policy', "
            "'which files mention ESG risk', 'what does our archive say "
            "about X' — and for citation-grounded quoting of any matched "
            "passage. "
            "\n"
            "FOLLOW UP WITH: vault_fetch_chunks(file_id, query) when the "
            "snippet is shorter than you need (top hit's combined_score > "
            "0.6 and the answer requires more context), or "
            "vault_fetch_file when you need the WHOLE document. "
            "\n"
            "DO NOT USE FOR: analysing 10+ files at once (use "
            "batch_process or vault_analyze_folder)."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search query (minimum 3 chars)",
                },
                "document_type": {
                    "type": "string",
                    "description": "Filter by type: pdf, docx, xlsx, csv, txt, markdown, html, json, image",
                },
                "scope_folder_id": {
                    "type": "string",
                    "description": (
                        "Optional folder UUID. When set, restricts the search "
                        "to that folder AND every descendant folder — useful "
                        "for 'find X inside this deal room'."
                    ),
                },
                "semantic": {
                    "type": "boolean",
                    "description": (
                        "When true, skip the filename match and run semantic "
                        "search only. Useful when the agent knows the query "
                        "is about content, not a filename."
                    ),
                    "default": False,
                },
                "semantic_min_score": {
                    "type": "number",
                    "description": "Minimum cosine score for semantic hits (default 0.3)",
                    "default": 0.3,
                },
                "limit": {
                    "type": "integer",
                    "description": "Max results (default 20, max 50)",
                    "default": 20,
                },
            },
            "required": ["query"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        from cyrenza.tools.tool_audit import (
            OUTCOME_HARD_FAIL,
            OUTCOME_OK,
            record_invocation,
        )

        query = (args.get("query") or "").strip()
        if len(query) < 3:
            return ToolResult.error(
                "Search query must be at least 3 characters",
                code=ErrorCode.VALIDATION,
            )

        doc_type = args.get("document_type")
        scope_folder_id = args.get("scope_folder_id")
        semantic = bool(args.get("semantic", False))
        semantic_min_score = float(args.get("semantic_min_score", 0.3))
        limit = min(int(args.get("limit", 20)), 50)

        start = perf_counter()

        # Conversation-scoped negative cache — same as
        # firm_knowledge_check. If a prior turn of this conversation
        # already vault_searched this exact query and got zero hits,
        # short-circuit. Vault updates between turns invalidate via TTL.
        cache_args = {
            "query": query.lower(),
            "document_type": doc_type,
            "scope_folder_id": scope_folder_id,
            "semantic": semantic,
        }
        try:
            from cyrenza.tools._conversation_negative_cache import (
                is_cached_empty as _is_cached_empty,
            )
            _cached_empty = await _is_cached_empty(
                redis=ctx.redis,
                tenant_id=ctx.tenant_id,
                conversation_id=ctx.conversation_id,
                tool_name="vault_search",
                args=cache_args,
            )
        # rationale: cache lookup best-effort; fall through to fresh execution
        except Exception:
            _cached_empty = False

        if _cached_empty:
            elapsed_ms = (perf_counter() - start) * 1000
            from cyrenza.tools.tool_audit import (
                OUTCOME_OK as _OK,
            )
            from cyrenza.tools.tool_audit import (
                record_invocation as _record,
            )
            await _record(
                ctx=ctx, tool_name="vault_search",
                input_summary={
                    "query": query[:120],
                    "served_from_negative_cache": True,
                    "hits": 0,
                },
                duration_ms=int(elapsed_ms),
                outcome=_OK,
            )
            return ToolResult.success(
                {
                    "query": query,
                    "results": [],
                    "total_found": 0,
                    "cached_from_prior_turn": True,
                },
                # Phase D — visible negative-cache indicator so the
                # user sees "checked previously — no results" rather
                # than the chip pretending a fresh search ran.
                preview_text="checked previously · no results",
            )

        try:
            # Phase H/I follow-on — matter-preferential retrieval.
            # When the chat is matter-anchored and no folder scope is
            # given, a two-pass search runs: matter-scoped first, then
            # tenant-wide to fill. Same hybrid_search; explicit
            # source-id constraint on pass 1.
            from cyrenza.matters.retrieval_scoping import (
                matter_context_from_tool_context,
                matter_preferential_retrieve,
                resolve_matter_source_ids,
            )
            from cyrenza.tools.vault.hybrid_search import hybrid_search
            ent_type, ent_id = matter_context_from_tool_context(ctx)
            scope_stats: dict[str, int] | None = None

            if ent_type and ent_id and not scope_folder_id:
                matter_files = await resolve_matter_source_ids(
                    tenant_id=ctx.tenant_id,
                    entity_type=ent_type,
                    entity_id=ent_id,
                    db=ctx.db,
                )

                async def _matter_scoped(file_ids, k):
                    return await hybrid_search(
                        query=query,
                        tenant_id=ctx.tenant_id,
                        workspace_id=ctx.workspace_id,
                        db=ctx.db,
                        scope_source_ids=file_ids,
                        document_type=doc_type,
                        limit=k,
                        semantic=semantic,
                        semantic_min_score=semantic_min_score,
                        auth=ctx,
                        # Phase F — pass matter entity scope so walls
                        # + ACL filter on both filename + semantic legs.
                        entity_type=ent_type, entity_id=ent_id,
                    )

                async def _tenant_wide(k):
                    return await hybrid_search(
                        query=query,
                        tenant_id=ctx.tenant_id,
                        workspace_id=ctx.workspace_id,
                        db=ctx.db,
                        document_type=doc_type,
                        limit=k,
                        semantic=semantic,
                        semantic_min_score=semantic_min_score,
                        auth=ctx,
                        # Phase F — even on the tenant-wide pass we
                        # still resolve walls for the active entity
                        # context so the user can't bypass a wall by
                        # reading a tenant-wide neighbor file.
                        entity_type=ent_type, entity_id=ent_id,
                    )

                results, scope_stats = await matter_preferential_retrieve(
                    matter_source_ids=matter_files,
                    top_k=limit,
                    matter_scoped_fetch=_matter_scoped,
                    tenant_wide_fetch=_tenant_wide,
                    dedup_key=lambda r: (
                        r.get("source_id") or r.get("file_id")
                        or r.get("filename", "")
                    ),
                )
            else:
                results = await hybrid_search(
                    query=query,
                    tenant_id=ctx.tenant_id,
                    workspace_id=ctx.workspace_id,
                    db=ctx.db,
                    scope_folder_id=scope_folder_id,
                    document_type=doc_type,
                    limit=limit,
                    semantic=semantic,
                    semantic_min_score=semantic_min_score,
                    # Phase 7 B3: ACL helper needs caller identity.
                    auth=ctx,
                    # Phase F — entity_type/entity_id flow through even
                    # when no matter scope is requested so walls bound
                    # to the caller's active matter still apply.
                    entity_type=ent_type, entity_id=ent_id,
                )

            await record_invocation(
                ctx=ctx, tool_name="vault_search",
                input_summary={
                    "query": query[:120],
                    "document_type": doc_type,
                    "scope_folder_id": scope_folder_id,
                    "semantic": semantic,
                    "limit": limit,
                    "hits": len(results),
                    "match_types": sorted({r.get("match_type", "unknown") for r in results}),
                },
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_OK,
            )
            # Per-result match-type metric fires once per hit so the
            # dashboard can show "what's actually winning" over time.
            try:
                from cyrenza.observability.metrics import (
                    record_vault_search_match_type,
                )
                for r in results:
                    record_vault_search_match_type(
                        r.get("match_type", "unknown"),
                    )
            # rationale: vault search best-effort; wrapped by ToolResult.error at the outer boundary
            except Exception:
                pass
            payload = {
                "query": query,
                "results": results,
                "total_found": len(results),
            }
            if scope_stats is not None:
                payload["scope"] = {
                    "matter_preferential": True,
                    **scope_stats,
                }
            # Empty result → mark cache so subsequent same-conversation
            # calls short-circuit.
            if len(results) == 0:
                try:
                    from cyrenza.tools._conversation_negative_cache import (
                        mark_empty as _mark_empty,
                    )
                    await _mark_empty(
                        redis=ctx.redis,
                        tenant_id=ctx.tenant_id,
                        conversation_id=ctx.conversation_id,
                        tool_name="vault_search",
                        args=cache_args,
                    )
                # rationale: tool path best-effort — wrapped by ToolResult.error at the outer boundary
                except Exception:
                    pass
            # Phase D — preview-text builder. Zero hits surface as a
            # silent-failure signal the user can SEE; multi-hit results
            # carry a count + a hint of where the matches live so the
            # working log carries information beyond the bullet alone.
            _preview = _build_vault_search_preview(
                results=results,
                matter_preferential=scope_stats is not None,
            )
            return ToolResult.success(payload, preview_text=_preview)
        # rationale: vault search best-effort; wrapped by ToolResult.error at the outer boundary
        except Exception as e:
            await record_invocation(
                ctx=ctx, tool_name="vault_search",
                input_summary={"query": query[:120]},
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_HARD_FAIL, error=str(e)[:2000],
            )
            raise


def _build_vault_search_preview(
    *, results: list[dict[str, Any]],
    matter_preferential: bool,
) -> str | None:
    """Phase D (2026-05-15) — vault_search preview-text generator.

    Surfaces a one-line summary on the tool_result chip:
      * 0 hits → ``"0 files found"`` (forces the empty-result signal
        to the working log; the audit's "zero-hit vault search reads
        as a successful search" gap)
      * N hits → ``"N files · top: foo.pdf, bar.docx, baz.csv"``
      * matter-preferential scope adds ``" (matter-scoped)"`` suffix

    Returns ``None`` for any unexpected shape — the chip falls back
    to display_label only.
    """
    if not isinstance(results, list):
        return None
    count = len(results)
    if count == 0:
        return "0 files found"
    # Top filename hints — three is enough to give the working log
    # texture without spilling beyond the 120-char ceiling.
    titles: list[str] = []
    for r in results[:3]:
        if not isinstance(r, dict):
            continue
        name = (
            r.get("filename")
            or r.get("title")
            or r.get("folder_path")
            or ""
        )
        if name:
            titles.append(str(name)[:32])
    suffix = " (matter-scoped)" if matter_preferential else ""
    if titles:
        return (
            f"{count} file" + ("s" if count != 1 else "")
            + f" · top: {', '.join(titles)}{suffix}"
        )
    return f"{count} file" + ("s" if count != 1 else "") + suffix
