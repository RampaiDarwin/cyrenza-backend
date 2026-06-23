"""Vault fetch: folder fan-out (Tranche 7 split).

Replaces one mode of the old four-mode ``vault_fetch`` tool. This
tool has exactly one job — given a ``folder_id``, return a per-file
overview (id + filename + short snippet) for every file in the
folder subtree.

It is NOT an analysis tool. It exists to orient an agent inside an
unfamiliar folder: *"what's in here?"*. For actual folder-wide
analysis (read every file, extract fields, cross-compare), use
``batch_process`` or ``vault_analyze_folder``.

All Tranche 6 routing guardrails stay in place:

* Soft limit (``FANOUT_SOFT_LIMIT`` = 20) — overview returned with a
  ``suggested_next_action`` hint pointing at ``batch_process``.
* Hard limit (``FANOUT_HARD_LIMIT`` = 100) — this tool refuses outright
  and returns a ``routing_redirect`` error so the agent switches.
"""

from __future__ import annotations

from time import perf_counter
from typing import Any

from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class VaultFetchFolderTool(BaseTool):
    @property
    def name(self) -> str:
        return "vault_fetch_folder"

    @property
    def description(self) -> str:
        return (
            "Return a per-file overview (id, filename, short snippet) "
            "for every file inside a vault folder. Quick orientation "
            "tool — 'what's in this folder?'. "
            "\n"
            "USE FOR: 'list files in the acquisitions folder', 'give me "
            "a one-liner on each contract in this folder'. "
            "\n"
            "DO NOT USE FOR: reading full files → use vault_fetch_file "
            "per file_id; folder-wide analysis (read every file, "
            "extract, compare) → use batch_process or "
            "vault_analyze_folder. Fan-out is NOT analysis. "
            "\n"
            "Soft limit: 20 files (above this the tool returns an "
            "overview plus a hint to switch to batch_process). "
            "Hard limit: 100 files (above this the tool refuses and "
            "routes you to batch_process). "
            "\n"
            "When an optional ``query`` is provided, each file's "
            "snippet is scoped to that query so the overview is "
            "relevance-aware."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "folder_id": {
                    "type": "string",
                    "description": "Folder UUID (from vault_search or list).",
                },
                "query": {
                    "type": "string",
                    "description": (
                        "Optional question. When set, each file's "
                        "snippet is scoped to this query."
                    ),
                },
            },
            "required": ["folder_id"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        from cyrenza.tools.tool_audit import (
            OUTCOME_HARD_FAIL,
            OUTCOME_OK,
            OUTCOME_REDIRECTED,
            record_invocation,
        )
        from cyrenza.tools.vault.fanout import FANOUT_HARD_LIMIT, fanout_fetch

        folder_id = args.get("folder_id")
        if not folder_id:
            return ToolResult.error(
                "folder_id is required", code=ErrorCode.VALIDATION,
            )
        query = args.get("query")
        start = perf_counter()
        try:
            overview = await fanout_fetch(
                folder_id=folder_id,
                tenant_id=ctx.tenant_id,
                workspace_id=ctx.workspace_id,
                db=ctx.db,
                auth=ctx,
                query=query,
            )

            if overview.get("error") == "folder_not_found":
                result = ToolResult.error(
                    f"Folder not found: {folder_id}",
                    code=ErrorCode.NOT_FOUND,
                )
                await record_invocation(
                    ctx=ctx, tool_name="vault_fetch_folder",
                    input_summary={"folder_id": folder_id},
                    duration_ms=int((perf_counter() - start) * 1000),
                    outcome=OUTCOME_HARD_FAIL,
                    error="folder_not_found",
                )
                return result

            if overview.get("routing_redirected"):
                suggested = overview.get("suggested_next_action") or {}
                message = (
                    f"Folder contains {overview.get('file_count')} files, "
                    f"which exceeds the fan-out limit of "
                    f"{FANOUT_HARD_LIMIT}. {suggested.get('reason', '')}"
                )
                try:
                    from cyrenza.observability.metrics import (
                        record_batch_routing_redirected,
                    )
                    record_batch_routing_redirected(
                        from_tool="vault_fetch_folder",
                        to_tool="batch_process",
                        agent_id=None,
                    )
                # rationale: vault folder read best-effort; wrapped by ToolResult.error at the outer boundary
                except Exception:
                    pass
                result = ToolResult.error(message, code="routing_redirect")
                await record_invocation(
                    ctx=ctx, tool_name="vault_fetch_folder",
                    input_summary={
                        "folder_id": folder_id,
                        "file_count": overview.get("file_count"),
                        "routing_redirected": True,
                    },
                    duration_ms=int((perf_counter() - start) * 1000),
                    outcome=OUTCOME_REDIRECTED,
                    error="routing_redirect",
                )
                return result

            overview["mode"] = "folder_fanout"
            result = ToolResult.success(overview)
            await record_invocation(
                ctx=ctx, tool_name="vault_fetch_folder",
                input_summary={
                    "folder_id": folder_id,
                    "file_count": overview.get("file_count"),
                    "has_query": bool(query),
                    "routing_redirected": False,
                },
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_OK,
            )
            return result
        # rationale: vault folder read best-effort; wrapped by ToolResult.error at the outer boundary
        except Exception as e:
            await record_invocation(
                ctx=ctx, tool_name="vault_fetch_folder",
                input_summary={"folder_id": folder_id},
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_HARD_FAIL, error=str(e)[:2000],
            )
            raise
