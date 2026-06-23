"""Vault Analyze Folder — agent-facing routing shortcut (Tranche 6 Phase C).

An easier-to-discover wrapper over ``batch_process``. Agents say
"analyse every CV in this folder" and reach for the tool whose name
matches the verb — we give them that tool, resolve the folder to
file IDs, and dispatch to the real batch pipeline.

This is a routing shortcut, **not** a replacement for ``batch_process``.
``batch_process`` stays for phase-by-phase control (e.g. customising
the extraction schema, running intelligence without the XLSX step,
tight loops from workflows). ``vault_analyze_folder`` is what an
agent calls when it just wants "take this folder and give me the
analysed deliverable."

Behaviour:

1. Resolve ``folder_id`` → file IDs via the existing
   ``resolve_folder_to_file_ids`` (Tranche 4 helper). Respects the
   ``vault_folder_file_limit`` hard cap.
2. Dispatch ``batch_process`` with those IDs + the caller's
   ``analysis_brief`` as the instruction.
3. Return the batch result verbatim. Audit the invocation with
   ``redirected_to_batch`` outcome so the routing decision is
   visible in ``tool_invocation_audit``.
"""

from __future__ import annotations

from time import perf_counter
from typing import Any

from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


class VaultAnalyzeFolderTool(BaseTool):
    @property
    def name(self) -> str:
        return "vault_analyze_folder"

    @property
    def description(self) -> str:
        return (
            "Analyse every document in a folder and produce a single "
            "cross-document deliverable. Use for 'summarise every "
            "contract in the deal room', 'shortlist the top CVs', "
            "'build a risk matrix from these policies'. Internally "
            "runs the batch pipeline (plan → extract → synthesise → "
            "intelligence) and ships an XLSX or DOCX artifact. "
            "\n"
            "When you have a folder_id and the task spans its contents, "
            "this is the right tool. For single-file reads use "
            "vault_fetch_file (or vault_fetch_chunks for query-scoped "
            "reads); for pinpoint content questions use vault_search; "
            "for granular phase-by-phase batch control use batch_process."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "folder_id": {
                    "type": "string",
                    "description": "UUID of the folder to analyse.",
                },
                "analysis_brief": {
                    "type": "string",
                    "description": (
                        "Natural-language description of what to extract "
                        "or analyse. Becomes the instruction passed to "
                        "batch_process. Example: 'Identify candidates "
                        "with Python + AWS + 5+ years experience and "
                        "rank by seniority.'"
                    ),
                },
                "target_artifact_type": {
                    "type": "string",
                    "description": (
                        "Optional — the deliverable archetype. E.g. "
                        "cv_shortlist, contract_risk_matrix, diligence_summary."
                    ),
                },
                "output_format": {
                    "type": "string",
                    "enum": ["docx", "xlsx", "pdf"],
                    "description": "Desired output format (default xlsx).",
                    "default": "xlsx",
                },
            },
            "required": ["folder_id", "analysis_brief"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        from cyrenza.tools.tool_audit import (
            OUTCOME_HARD_FAIL,
            OUTCOME_OK,
            OUTCOME_REDIRECTED,
            record_invocation,
        )

        folder_id = args.get("folder_id")
        analysis_brief = (args.get("analysis_brief") or "").strip()

        if not folder_id:
            return ToolResult.error(
                "folder_id is required", code=ErrorCode.VALIDATION,
            )
        if not analysis_brief:
            return ToolResult.error(
                "analysis_brief is required — describe what to extract / analyse",
                code=ErrorCode.VALIDATION,
            )

        start = perf_counter()
        try:
            # Resolve folder → file IDs.
            from cyrenza.vault.resolver import resolve_folder_to_file_ids
            file_ids = await resolve_folder_to_file_ids(
                [folder_id], ctx.tenant_id, ctx.workspace_id, ctx.db,
                auth=ctx,
            )
            if not file_ids:
                await record_invocation(
                    ctx=ctx, tool_name="vault_analyze_folder",
                    input_summary={
                        "folder_id": folder_id, "file_count": 0,
                        "analysis_brief": analysis_brief[:120],
                    },
                    duration_ms=int((perf_counter() - start) * 1000),
                    outcome="soft_fail",
                    error="folder_empty_or_missing",
                )
                return ToolResult.error(
                    f"Folder {folder_id} contains no files to analyse "
                    "(folder missing, empty, or all files deleted).",
                    code=ErrorCode.NOT_FOUND,
                )

            await ctx.emit_progress(
                phase="resolving", percent=5.0,
                message=f"Analysing {len(file_ids)} files in folder",
            )
            # Dispatch to the real batch_process tool — via the
            # registry so any cross-cutting middleware (rate limiting,
            # further audit, etc.) still applies.
            from cyrenza.tools.registry import get_tool
            batch = get_tool("batch_process")
            if batch is None:
                return ToolResult.error(
                    "batch_process tool is not registered",
                    code=ErrorCode.INTERNAL,
                )

            generate_xlsx = args.get("output_format", "xlsx") == "xlsx"
            batch_result = await batch.execute(
                {
                    "file_ids": file_ids,
                    "instruction": analysis_brief,
                    "generate_spreadsheet": generate_xlsx,
                },
                ctx,
            )

            # Wrap the batch result so the agent can distinguish
            # analyze_folder results from raw batch results if needed.
            if batch_result.is_error:
                outcome = "hard_fail" if batch_result.is_error else OUTCOME_OK
            else:
                outcome = OUTCOME_REDIRECTED  # audit: "took the routing shortcut"

            await record_invocation(
                ctx=ctx, tool_name="vault_analyze_folder",
                input_summary={
                    "folder_id": folder_id,
                    "file_count": len(file_ids),
                    "analysis_brief": analysis_brief[:120],
                    "target_artifact_type": args.get("target_artifact_type"),
                    "output_format": args.get("output_format", "xlsx"),
                    "redirected_to": "batch_process",
                },
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=outcome,
                error=(batch_result.error_message if batch_result.is_error else None),
            )

            if batch_result.is_error:
                return batch_result

            # Decorate the response so the FE / agent can tell the
            # difference between a direct batch call and one that came
            # through the analyze_folder shortcut.
            enriched = dict(batch_result.data or {})
            enriched["via"] = "vault_analyze_folder"
            enriched["source_folder_id"] = folder_id
            enriched["source_file_count"] = len(file_ids)
            try:
                from cyrenza.observability.metrics import (
                    record_batch_routing_redirected,
                )
                record_batch_routing_redirected(
                    from_tool="vault_analyze_folder",
                    to_tool="batch_process",
                    agent_id=(ctx.agent_name or None),
                )
            # rationale: batch wrapper best-effort; partial results ship with an explicit failure list
            except Exception:
                pass
            return ToolResult.success(enriched)

        # rationale: batch wrapper best-effort; partial results ship with an explicit failure list
        except Exception as e:
            await record_invocation(
                ctx=ctx, tool_name="vault_analyze_folder",
                input_summary={
                    "folder_id": folder_id,
                    "analysis_brief": analysis_brief[:120],
                },
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_HARD_FAIL, error=str(e)[:2000],
            )
            return ToolResult.error(
                f"Folder analysis failed: {e}", code=ErrorCode.INTERNAL,
            )
