"""Tier E3 #E3.3 — cluster drill-down tool.

After ``vault_analyze_corpus`` returns its aggregate + per-cluster
narratives, the agent can see 50–500 cluster summaries but not the
full per-document extraction payload for any one cluster. This tool
is the navigation hop: pass a ``batch_run_id`` (surfaced on every
cluster's entry in the corpus result), get back that cluster's full
``BatchRunRow.result_data`` — the same shape ``batch_process``
produces on a standalone invocation.

Tenant-scoped via ``BatchRunRow.tenant_id`` — a batch_run_id that
belongs to a different tenant returns a 404-equivalent
``ToolResult.error``, not 403, so we don't leak existence.

The ``include_results`` flag gates whether the per-document
``results`` + ``errors`` lists are included (large payloads for
100-file clusters) or stripped to just stats + cross-intel
(compact, safer for the agent's context window).
"""

from __future__ import annotations

from typing import Any

import structlog

from cyrenza.tools.base import BaseTool, ToolContext, ToolResult

logger = structlog.get_logger(__name__)


# Cap per-result listing so a 100-file cluster's full payload doesn't
# blow past the agent's context budget when include_results=True.
_MAX_RESULTS_INCLUDED = 50
_MAX_ERRORS_INCLUDED = 50


class VaultCorpusClusterDetailsTool(BaseTool):
    @property
    def name(self) -> str:
        return "vault_corpus_cluster_details"

    @property
    def description(self) -> str:
        return (
            "Fetch the full findings for one cluster inside a larger "
            "corpus analysis. Takes the ``batch_run_id`` surfaced by "
            "``vault_analyze_corpus`` on each cluster and returns the "
            "same shape ``batch_process`` produces — stats, "
            "cross-document intelligence, consistency flags, and "
            "optionally per-document results. Use after "
            "``vault_analyze_corpus`` when the corpus-level narrative "
            "flags a cluster worth investigating in detail."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "batch_run_id": {
                    "type": "string",
                    "description": (
                        "The cluster's batch_run_id, as returned by "
                        "``vault_analyze_corpus`` on each cluster entry."
                    ),
                },
                "include_results": {
                    "type": "boolean",
                    "description": (
                        "When true, include per-document results + "
                        "errors (up to 50 each). Default false — returns "
                        "stats + cross-intel only, which is usually "
                        "enough for narration and cheap on the agent's "
                        "context."
                    ),
                    "default": False,
                },
            },
            "required": ["batch_run_id"],
        }

    async def execute(
        self, args: dict[str, Any], ctx: ToolContext,
    ) -> ToolResult:
        from cyrenza.models import BatchRunRow

        batch_run_id = (args.get("batch_run_id") or "").strip()
        include_results = bool(args.get("include_results", False))

        if not batch_run_id:
            return ToolResult.error("batch_run_id is required.")

        row = await ctx.db.get(BatchRunRow, batch_run_id)
        # Tenant-gate returns the same generic "not found" whether the
        # row is absent or owned by another tenant — don't leak
        # cross-tenant existence via the error message.
        if row is None or row.tenant_id != ctx.tenant_id:
            return ToolResult.error(
                f"Cluster run {batch_run_id} not found.",
                code="not_found",
            )

        try:
            from cyrenza.observability.metrics import (
                record_corpus_cluster_drill_down,
            )
            record_corpus_cluster_drill_down()
        # rationale: metric best-effort
        except Exception:
            pass

        body: dict[str, Any] = {
            "batch_run_id": row.id,
            "status": row.status,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
            "attempts": row.attempts,
            "last_error": row.last_error,
        }

        result_data = row.result_data or {}
        if result_data:
            # Always surface stats + cross-intel regardless of
            # include_results — they're the navigation signal.
            body["plan_summary"] = result_data.get("plan_summary")
            body["categories"] = result_data.get("categories")
            body["total_processed"] = result_data.get("total_processed", 0)
            body["total_failed"] = result_data.get("total_failed", 0)
            body["cross_document_intelligence"] = result_data.get(
                "cross_document_intelligence", {},
            )
            body["consistency_flags"] = (
                result_data.get("consistency_flags") or []
            )[:_MAX_ERRORS_INCLUDED]

            if include_results:
                body["results"] = (
                    result_data.get("results") or []
                )[:_MAX_RESULTS_INCLUDED]
                body["errors"] = (
                    result_data.get("errors") or []
                )[:_MAX_ERRORS_INCLUDED]

        return ToolResult.success(body)


__all__ = ["VaultCorpusClusterDetailsTool"]
