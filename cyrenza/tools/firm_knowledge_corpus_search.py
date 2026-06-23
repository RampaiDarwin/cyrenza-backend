"""Phase H.4 (2026-05-16) — cross-source unified-retrieval tool.

Agent-facing wrapper around
:func:`cyrenza.knowledge.corpus_aggregator.firm_knowledge_corpus_search`.
Where ``firm_knowledge_check`` is narrow (Verification-Before-Denial
against firm-generated artifacts only) and ``vault_search`` is broad
(every chunk in vault, unboosted), this tool is the middle ground:
ranks across EVERY chunk source the tenant has — vault uploads,
Cyrenza artifacts, connector syncs, MCP-cached content, plus
entity-graph mentions — and tags every hit with a source-type badge.

Use cases the existing tools don't cover well:

  * "Find every mention of Project Atlas across our entire corpus
    (memos, emails, contracts, the deal-room folder, plus entity
    mentions in long-form artifacts)."
  * "Pull everything we have on 338(h)(10) elections, regardless of
    whether it came from a Cyrenza memo, a Clio matter doc, or a
    Westlaw opinion someone uploaded."
  * "What does our connector-synced content say about RFP responses
    from Vendor X in the last 90 days?"

Returns:

  * ``hits`` — ranked list of ``{source_id, source_name, content,
    score, source_badge, firm_knowledge_class, chunk_id}``.
  * ``counts_by_badge`` — ``{cyrenza_artifact: 4, connector_sync: 3,
    vault_user_upload: 3, entity_graph: 2, ...}``.
  * ``total_hits`` — top-K cap after merging vector + entity sources.
"""

from __future__ import annotations

from time import perf_counter
from typing import Any

from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class FirmKnowledgeCorpusSearchTool(BaseTool):
    """Cross-source unified search across vault + artifacts +
    connectors + MCP cache + entity-graph mentions."""

    @property
    def name(self) -> str:
        return "firm_knowledge_corpus_search"

    @property
    def description(self) -> str:
        return (
            "Search the ENTIRE firm corpus — vault uploads, Cyrenza "
            "artifacts, connector-synced content (Clio, QBO, etc.), "
            "MCP-cached content, and entity-graph mentions — in one "
            "ranked call. Each hit carries a 'source_badge' tag so "
            "you can tell where it came from "
            "(cyrenza_artifact / connector_sync / connector_realtime "
            "/ mcp_sync / vault_user_upload / entity_graph).\n\n"
            "USE FOR: 'find every mention of Project Atlas across "
            "all our sources', 'pull anything we have on 338(h)(10) "
            "elections regardless of source', 'show me what we know "
            "about Vendor X across connectors + vault'.\n\n"
            "DO NOT USE FOR: verifying prior firm work for "
            "Verification-Before-Denial (use firm_knowledge_check — "
            "narrower + boosted), searching one folder of the vault "
            "(use vault_search — has folder scope), reading a specific "
            "file (use vault_fetch_file).\n\n"
            "Optional source_type_filter restricts to specific badges. "
            "Default returns every badge."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": (
                        "Free-text query. Examples: 'cap-table for "
                        "Project Atlas', 'fairness opinion methodology', "
                        "'338(h)(10) election guidance'. Be specific — "
                        "narrow queries produce sharper hits across "
                        "mixed sources."
                    ),
                },
                "top_k": {
                    "type": "integer",
                    "description": (
                        "Max hits returned after merging + dedup. "
                        "Default 10, max 30."
                    ),
                    "default": 10,
                },
                "include_entity_graph": {
                    "type": "boolean",
                    "description": (
                        "When true, also queries the document-graph "
                        "for entity-text mentions. Adds entity_graph-"
                        "badged hits to the result. Requires the "
                        "query to be (or contain) an entity name."
                    ),
                    "default": False,
                },
                "source_type_filter": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Optional whitelist of source badges. Hits "
                        "outside this set are dropped. Valid badges: "
                        "cyrenza_artifact, connector_sync, "
                        "connector_realtime, mcp_sync, "
                        "vault_user_upload, entity_graph."
                    ),
                },
            },
            "required": ["query"],
        }

    async def execute(
        self, args: dict[str, Any], ctx: ToolContext,
    ) -> ToolResult:
        from cyrenza.knowledge.corpus_aggregator import (
            firm_knowledge_corpus_search,
        )
        from cyrenza.rag.embeddings import embed_text
        from cyrenza.tools.tool_audit import (
            OUTCOME_HARD_FAIL,
            OUTCOME_OK,
            record_invocation,
        )

        query = (args.get("query") or "").strip()
        if not query:
            return ToolResult.error(
                message="query is required",
                code=ErrorCode.VALIDATION,
            )
        top_k = min(int(args.get("top_k", 10) or 10), 30)
        include_entity_graph = bool(args.get("include_entity_graph", False))
        source_filter = args.get("source_type_filter") or None
        if source_filter is not None:
            try:
                source_filter = [str(s).strip().lower() for s in source_filter]
            except (TypeError, ValueError):
                return ToolResult.error(
                    message="source_type_filter must be a list of strings",
                    code=ErrorCode.VALIDATION,
                )

        started = perf_counter()
        try:
            query_vector = embed_text(query)
            result = await firm_knowledge_corpus_search(
                query_vector=query_vector,
                query_text=query,
                tenant_id=ctx.tenant_id,
                user_id=ctx.user_id,
                workspace_id=ctx.workspace_id,
                top_k=top_k,
                db=ctx.db,
                include_entity_graph=include_entity_graph,
                # Use the raw query as entity text when entity-graph
                # is requested. Power-callers can pre-extract entities
                # via classify_entities first; for normal use the query
                # IS the entity ("Project Atlas").
                entity_text=query if include_entity_graph else None,
                source_type_filter=source_filter,
            )
            elapsed_ms = int((perf_counter() - started) * 1000)

            payload = {
                "query": query,
                "hits": [
                    {
                        "source_id": h.source_id,
                        "source_name": h.source_name,
                        "content": h.content[:500],
                        "score": round(h.score, 4),
                        "source_badge": h.source_badge,
                        "firm_knowledge_class": h.firm_knowledge_class,
                        "chunk_id": h.chunk_id,
                    }
                    for h in result.hits
                ],
                "counts_by_badge": result.counts_by_badge,
                "total_hits": result.total_hits,
            }

            await record_invocation(
                ctx=ctx, tool_name="firm_knowledge_corpus_search",
                input_summary={
                    "query": query[:120],
                    "top_k": top_k,
                    "include_entity_graph": include_entity_graph,
                    "source_type_filter": (
                        sorted(source_filter) if source_filter else None
                    ),
                    "total_hits": result.total_hits,
                    "counts_by_badge": result.counts_by_badge,
                },
                duration_ms=elapsed_ms,
                outcome=OUTCOME_OK,
            )

            preview = _build_preview(result)
            return ToolResult.success(payload, preview_text=preview)

        except ValueError as e:
            return ToolResult.error(
                message=str(e), code=ErrorCode.VALIDATION,
            )
        # rationale: corpus search best-effort; wrapped by
        # ToolResult.error at the outer boundary.
        except Exception as e:
            elapsed_ms = int((perf_counter() - started) * 1000)
            await record_invocation(
                ctx=ctx, tool_name="firm_knowledge_corpus_search",
                input_summary={"query": query[:120]},
                duration_ms=elapsed_ms,
                outcome=OUTCOME_HARD_FAIL, error=str(e)[:2000],
            )
            raise


def _build_preview(result: Any) -> str:
    """Compose a one-line preview for the working-log chip.

    Format: ``"12 hits · 4 artifacts · 3 connector · 5 vault"``
    when mixed sources; ``"0 hits"`` when empty.
    """
    total = result.total_hits
    if total == 0:
        return "0 hits"
    parts: list[str] = [
        f"{total} hit" + ("s" if total != 1 else ""),
    ]
    badge_names = {
        "cyrenza_artifact": "artifact",
        "connector_sync": "connector",
        "connector_realtime": "realtime",
        "mcp_sync": "mcp",
        "vault_user_upload": "vault",
        "entity_graph": "entity",
    }
    for badge, count in sorted(
        result.counts_by_badge.items(),
        key=lambda kv: -kv[1],
    )[:3]:
        parts.append(f"{count} {badge_names.get(badge, badge)}")
    return " · ".join(parts)
