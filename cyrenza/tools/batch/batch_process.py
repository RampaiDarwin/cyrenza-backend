"""Batch document processing — thin wrapper around the orchestrator.

The heavy lifting (plan → extract → xlsx → cross-intel) moved to
``cyrenza.tools.batch.orchestrator`` in Tier A2 so both the tool
(happy path) and the scheduler (recovery path) can drive the same
pipeline.

Tool responsibilities here:

* Validate inputs + per-turn cap + admission gate (Tier A1).
* Create a :class:`BatchRunRow` with ``status='processing'`` so a
  mid-pipeline crash leaves a recoverable row behind.
* Invoke the orchestrator and await its return.
* Finalise the row (``status='completed'`` or ``'failed'``) + return
  the full :class:`ToolResult` the agent expects.

The scheduler picks up rows whose producer crashed — status stays
``processing`` + stale ``updated_at`` — and resumes via the same
orchestrator with the already-written
:class:`BatchExtractionRow` checkpoints.
"""

from __future__ import annotations

from typing import Any

import structlog

from cyrenza.models import BatchRunRow
from cyrenza.tools.base import BaseTool, ToolContext, ToolResult
from cyrenza.tools.batch.admission import (
    check_batch_admission,
    release_batch_slot,
)
from cyrenza.tools.batch.orchestrator import (
    IntegrityGateFailure,
    OrchestratorContext,
    run_batch_pipeline,
)

logger = structlog.get_logger(__name__)


class BatchProcessTool(BaseTool):
    @property
    def name(self) -> str:
        return "batch_process"

    @property
    def description(self) -> str:
        return (
            "Process multiple documents in bulk. Classifies into 4 roles "
            "(target, reference, context, linking), extracts structured data with "
            "domain-specific analysis, runs cross-document intelligence (statistical "
            "patterns, comparative matrix, insight synthesis), and generates an XLSX "
            "spreadsheet. Use when the user has 3+ files to analyze."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "file_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of vault file IDs to process",
                },
                "instruction": {
                    "type": "string",
                    "description": (
                        "Specific extraction or analysis goal for the batch "
                        "(e.g., 'extract key contract terms and flag "
                        "unfavorable clauses'). Drives schema design in "
                        "the planning phase — must be concrete, not empty."
                    ),
                },
                "generate_spreadsheet": {
                    "type": "boolean",
                    "description": "Whether to generate an XLSX spreadsheet of results (default true)",
                    "default": True,
                },
            },
            "required": ["file_ids", "instruction"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        file_ids = args["file_ids"]
        instruction = args["instruction"]
        generate_spreadsheet = args.get("generate_spreadsheet", True)

        if not file_ids:
            return ToolResult.error("No file IDs provided")
        if len(file_ids) > 100:
            return ToolResult.error(
                f"Too many files ({len(file_ids)}). Maximum is 100 files per batch. "
                f"Split into smaller batches for best results."
            )

        # Tier A1 #5 — per-turn cap. batch_process does the work of up
        # to 100 tool calls; a second invocation in one turn is always
        # a design smell.
        from cyrenza.pipeline.tool_routing import per_turn_cap_exceeded
        prior_calls_this_turn: list[dict] = (
            (ctx.tool_results_this_turn or {}).get("batch_process", [])
        )
        synthetic_history = [{"name": "batch_process"}] * len(prior_calls_this_turn)
        if per_turn_cap_exceeded(synthetic_history, "batch_process"):
            return ToolResult.error(
                "batch_process already ran once in this turn. Combine the "
                "file_ids into a single call instead of issuing a second "
                "batch.",
                code="per_turn_cap_exceeded",
            )

        # Tier A1 — pre-flight admission gate.
        admission = await check_batch_admission(
            tenant_id=ctx.tenant_id, file_count=len(file_ids),
            db=ctx.db, redis=ctx.redis,
        )
        if not admission.ok:
            return ToolResult.error(
                admission.message or "Batch admission rejected.",
                code=f"admission_{admission.reason or 'unknown'}",
            )

        # Tier A2 — create a durable BatchRunRow. Marks status
        # 'processing' so a pod crash between here and the orchestrator
        # return leaves a row the scheduler can recover.
        batch_run = BatchRunRow(
            tenant_id=ctx.tenant_id,
            workspace_id=ctx.workspace_id,
            user_id=ctx.user_id,
            conversation_id=ctx.conversation_id,
            status="processing",
            attempts=1,
            payload={
                "file_ids": list(file_ids),
                "instruction": instruction,
                "generate_spreadsheet": generate_spreadsheet,
            },
            agent_context={
                "agent_name": ctx.agent_name,
                "agent_industry": ctx.agent_industry,
                "agent_prompt": ctx.agent_prompt,
            },
        )
        ctx.db.add(batch_run)
        await ctx.db.flush()

        orchestrator_ctx = OrchestratorContext(
            tenant_id=ctx.tenant_id,
            workspace_id=ctx.workspace_id,
            user_id=ctx.user_id,
            conversation_id=ctx.conversation_id,
            message_id=ctx.message_id,
            db=ctx.db,
            redis=ctx.redis,
            agent_prompt=ctx.agent_prompt,
            agent_name=ctx.agent_name,
            agent_industry=ctx.agent_industry,
            tool_results_this_turn=ctx.tool_results_this_turn or {},
            emit_progress=ctx.emit_progress,
        )

        try:
            result_data = await run_batch_pipeline(
                batch_run_id=batch_run.id,
                ctx=orchestrator_ctx,
                file_ids=list(file_ids),
                instruction=instruction,
                generate_spreadsheet=generate_spreadsheet,
            )
            batch_run.status = "completed"
            batch_run.result_data = result_data
            await ctx.db.flush()
            return ToolResult.success(result_data)
        except IntegrityGateFailure as exc:
            batch_run.status = "failed"
            batch_run.last_error = str(exc)[:500]
            await ctx.db.flush()
            logger.error(
                "batch_integrity_gate_failed",
                batch_run_id=batch_run.id, detail=str(exc)[:300],
            )
            return ToolResult.error(
                f"Batch XLSX failed integrity check: {exc}",
            )
        # rationale: batch orchestrator guard — a pipeline exception leaves
        # the row in 'processing' for the scheduler's drain tick to recover.
        # We still return a typed error so the agent knows this turn failed.
        except Exception as exc:
            batch_run.last_error = str(exc)[:500]
            # Leave status='processing' + attempts=1 so the drainer
            # picks it up (bump attempts + set retrying). Deterministic
            # unrecoverable errors still land via last_error.
            await ctx.db.flush()
            logger.error(
                "batch_extract_failed",
                batch_run_id=batch_run.id, error=str(exc)[:300],
            )
            return ToolResult.error(
                f"Batch extraction failed: {exc}. "
                f"Recovery queued under batch_run_id={batch_run.id}.",
            )
        finally:
            # Tier A1 — release the per-tenant admission slot.
            await release_batch_slot(tenant_id=ctx.tenant_id, redis=ctx.redis)
