"""Vault search — hybrid filename + semantic (Tranche 6 rewrite).

Delegates to :mod:`cyrenza.tools.vault.hybrid_search`. The old
filename-only ILIKE path is preserved inside the hybrid helper and
still produces the ``filename_score`` leg of the combined score.

Response shape upgrade:

* every hit carries ``match_type`` (``"filename"`` / ``"semantic"`` /
  ``"hybrid"``) so the agent knows which signal won,
* indexed hits carry a 300-char ``snippet`` so the agent can decide
  whether to fetch,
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
            "Find files in the vault by name or content. Runs a hybrid "
            "search: filename/folder-path pattern match PLUS semantic "
            "content search against indexed chunks. Each hit includes a "
            "snippet preview so you can decide which file to fetch "
            "without calling vault_fetch_file blindly. "
            "\n"
            "USE FOR: 'find the Smith contract', 'locate the SETA policy', "
            "'which files mention ESG risk'. "
            "\n"
            "DO NOT USE FOR: reading a specific file's content (use "
            "vault_fetch_file), query-scoped reads of one large PDF (use "
            "vault_fetch_chunks), analysing 10+ files at once (use "
            "batch_process or vault_analyze_folder), or broad knowledge "
            "questions (use rag_query)."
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
            OUTCOME_HARD_FAIL, OUTCOME_OK, record_invocation,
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
        try:
            from cyrenza.tools.vault.hybrid_search import hybrid_search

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
                # Phase 7 B3 (preserved through Tranche 6): the shared
                # ACL helper needs the caller identity so confidential
                # / restricted files don't leak.
                auth=ctx,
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
            return ToolResult.success({
                "query": query,
                "results": results,
                "total_found": len(results),
            })
        # rationale: vault search best-effort; wrapped by ToolResult.error at the outer boundary
        except Exception as e:
            await record_invocation(
                ctx=ctx, tool_name="vault_search",
                input_summary={"query": query[:120]},
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_HARD_FAIL, error=str(e)[:2000],
            )
            raise
