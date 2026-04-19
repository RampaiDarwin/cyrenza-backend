"""RAG query tool — semantic search across the knowledge base.

Tranche 6 additions:
* ``folder_id`` param restricts results to files under a folder
  subtree (leveraging the same path walk used by ``vault_fetch``'s
  fan-out). Closes the "search inside this deal room" gap.
* Audit instrumentation via ``cyrenza.tools.tool_audit``.
"""

from __future__ import annotations

from time import perf_counter
from typing import Any

from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class RAGQueryTool(BaseTool):
    @property
    def name(self) -> str:
        return "rag_query"

    @property
    def description(self) -> str:
        return (
            "Semantic search across the workspace knowledge base. Use for "
            "finding firm-specific information from ingested documents — "
            "policies, prior engagements, methodologies, benchmarks, "
            "reference materials. Returns ranked passages with source "
            "attribution. "
            "\n"
            "DO NOT use for general industry knowledge (use web_search) or "
            "for reading a specific document (use vault_fetch). "
            "\n"
            "For folder-scoped discovery, pass folder_id to restrict the "
            "search to a folder + every descendant."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The semantic search query",
                },
                "top_k": {
                    "type": "integer",
                    "description": "Number of results (default 10, max 30)",
                    "default": 10,
                },
                "domain": {
                    "type": "string",
                    "description": "Filter by domain/industry (e.g., 'finance', 'legal')",
                },
                "min_score": {
                    "type": "number",
                    "description": "Minimum relevance score (0.0-1.0, default 0.3)",
                    "default": 0.3,
                },
                "source_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional list of vault file IDs to search within.",
                },
                "folder_id": {
                    "type": "string",
                    "description": (
                        "Optional folder UUID. Restricts the search to "
                        "files in that folder and every descendant. "
                        "Mutually beneficial with source_ids — if both "
                        "are set, the source_ids list is intersected "
                        "with the folder's file set."
                    ),
                },
            },
            "required": ["query"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        from cyrenza.tools.tool_audit import (
            OUTCOME_HARD_FAIL, OUTCOME_OK, record_invocation,
        )

        query = args["query"]
        top_k = min(args.get("top_k", 10), 30)
        domain = args.get("domain")
        min_score = args.get("min_score", 0.3)
        source_ids = args.get("source_ids")
        folder_id = args.get("folder_id")

        start = perf_counter()
        try:
            from cyrenza.rag.query import semantic_search

            # Resolve folder_id → source_ids. When both are provided,
            # intersect so the semantic path still respects the
            # caller's explicit file list.
            if folder_id:
                from cyrenza.vault.resolver import resolve_folder_to_file_ids
                folder_file_ids = await resolve_folder_to_file_ids(
                    [folder_id], ctx.tenant_id, ctx.workspace_id, ctx.db,
                    auth=ctx,
                )
                if not folder_file_ids:
                    await record_invocation(
                        ctx=ctx, tool_name="rag_query",
                        input_summary={
                            "query": query[:120], "top_k": top_k,
                            "folder_id": folder_id, "hits": 0,
                            "empty_folder": True,
                        },
                        duration_ms=int((perf_counter() - start) * 1000),
                        outcome=OUTCOME_OK,
                    )
                    return ToolResult.success({
                        "query": query, "results": [], "total_found": 0,
                    })
                if source_ids:
                    source_ids = list(set(source_ids) & set(folder_file_ids))
                else:
                    source_ids = folder_file_ids

            await ctx.emit_progress(
                phase="searching",
                message=f"Semantic search for top {top_k}",
            )
            results = await semantic_search(
                query=query,
                tenant_id=ctx.tenant_id,
                top_k=top_k,
                domain=domain,
                min_score=min_score,
                source_ids=source_ids,
            )
            await ctx.emit_progress(
                phase="done",
                percent=100.0,
                message=f"{len(results)} passages",
            )

            passages = [
                {
                    "content": r["content"],
                    "score": round(r["score"], 4),
                    "source_id": r.get("source_id"),
                    "source_name": r.get("source_name"),
                    "chunk_id": r.get("chunk_id"),
                    "chunk_type": r.get("chunk_type", "standard"),
                }
                for r in results
            ]
            await record_invocation(
                ctx=ctx, tool_name="rag_query",
                input_summary={
                    "query": query[:120],
                    "top_k": top_k,
                    "domain": domain,
                    "folder_id": folder_id,
                    "source_id_count": len(source_ids) if source_ids else 0,
                    "hits": len(passages),
                },
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_OK,
            )
            return ToolResult.success({
                "query": query,
                "results": passages,
                "total_found": len(passages),
            })

        # rationale: RAG query best-effort; degraded retrieval is acceptable when an alternative path exists
        except Exception as e:
            await record_invocation(
                ctx=ctx, tool_name="rag_query",
                input_summary={"query": query[:120]},
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_HARD_FAIL, error=str(e)[:2000],
            )
            return ToolResult.error(f"RAG search failed: {e}")
