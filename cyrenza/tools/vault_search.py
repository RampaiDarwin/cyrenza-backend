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
            "FOLLOW UP WITH: a query-scoped vault_evidence read when the "
            "snippet is shorter than you need (top hit's combined_score > "
            "0.6 and the answer requires more context), or "
            "canonical Vault file is needed in full. "
            "\n"
            "DO NOT USE FOR: structured Deal review; use evidence_review or "
            "tabular_review."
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
                "scope_source_ids": {
                    "type": "array", "items": {"type": "string"},
                    "description": "Internal authorized Collection source scope; never model selected.",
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

        # Search the current authorized corpus on every instruction. A TTL-only
        # negative cache can hide newly added evidence or a changed scope.
        try:
            from cyrenza.tools.vault.hybrid_search import hybrid_search
            deal_id = getattr(ctx, "deal_id", None)
            ent_type = "deal" if deal_id else None
            results = await hybrid_search(
                query=query,
                tenant_id=ctx.tenant_id,
                workspace_id=ctx.workspace_id,
                db=ctx.db,
                scope_folder_id=scope_folder_id,
                scope_source_ids=args.get("scope_source_ids"),
                document_type=doc_type,
                limit=limit,
                semantic=semantic,
                semantic_min_score=semantic_min_score,
                auth=ctx,
                entity_type=ent_type,
                entity_id=deal_id,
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
                "retrieval_state":getattr(results,"retrieval_state","found" if results else "empty"),
                "attention":getattr(results,"detail",None),
            }
            # Phase D — preview-text builder. Zero hits surface as a
            # silent-failure signal the user can SEE; multi-hit results
            # carry a count + a hint of where the matches live so the
            # working log carries information beyond the bullet alone.
            _preview = _build_vault_search_preview(
                results=results,
                deal_scoped=False,
            )
            if payload["retrieval_state"]=="degraded":
                _preview="Document-content search unavailable; filename results only"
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
    deal_scoped: bool,
) -> str | None:
    """Phase D (2026-05-15) — vault_search preview-text generator.

    Surfaces a one-line summary on the tool_result chip:
      * 0 hits → ``"0 files found"`` (forces the empty-result signal
        to the working log; the audit's "zero-hit vault search reads
        as a successful search" gap)
      * N hits → ``"N files · top: foo.pdf, bar.docx, baz.csv"``
      * deal scope adds ``" (deal-scoped)"`` suffix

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
    suffix = " (deal-scoped)" if deal_scoped else ""
    if titles:
        return (
            f"{count} file" + ("s" if count != 1 else "")
            + f" · top: {', '.join(titles)}{suffix}"
        )
    return f"{count} file" + ("s" if count != 1 else "") + suffix
