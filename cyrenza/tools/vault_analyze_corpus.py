"""Tier B1 — agent-facing corpus analysis tool.

Thin wrapper around :func:`cyrenza.tools.batch.hierarchical.run_hierarchical_batch`.
Use when the agent has 100–10 000 documents to analyse — too many
for ``batch_process`` (100-doc ceiling) but still a single analytical
question.

Returns a structured :class:`CorpusResult` serialised into the
``ToolResult.data``. The agent narrates over it in its next round;
cluster-level XLSX / artifact renders are NOT produced in v1 (too
much data for the agent's context window — the aggregate is the
deliverable, individual clusters are inspectable via the returned
``batch_run_ids``).
"""

from __future__ import annotations

from typing import Any

import structlog

from cyrenza.config import get_settings
from cyrenza.tools.base import BaseTool, ToolContext, ToolResult
from cyrenza.tools.batch.admission import (
    check_batch_admission,
    release_batch_slot,
)

logger = structlog.get_logger(__name__)


class VaultAnalyzeCorpusTool(BaseTool):
    @property
    def name(self) -> str:
        return "vault_analyze_corpus"

    @property
    def description(self) -> str:
        return (
            "Analyse a large document corpus (100–10 000 files) via "
            "semantic clustering + batched extraction. Use when "
            "batch_process would exceed its 100-file ceiling. Returns "
            "per-cluster findings plus a corpus-level aggregate "
            "(themes, flags, numeric-field presence) the agent "
            "narrates over. Individual documents are NOT returned "
            "inline — inspect a cluster via its batch_run_id."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "file_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "Vault file IDs (up to 10 000). Mutually "
                        "exclusive with folder_id."
                    ),
                },
                "folder_id": {
                    "type": "string",
                    "description": (
                        "Alternative to file_ids: analyse every file "
                        "in this folder (recursively). Mutually "
                        "exclusive with file_ids."
                    ),
                },
                "instruction": {
                    "type": "string",
                    "description": (
                        "Specific analysis goal — drives per-cluster "
                        "extraction schema generation."
                    ),
                },
                "clustering_mode": {
                    "type": "string",
                    "enum": ["semantic", "temporal"],
                    "description": (
                        "How documents are grouped into clusters. "
                        "``semantic`` (default) — embedding-based "
                        "k-means; topic-coherent clusters. "
                        "``temporal`` — chronological windows by "
                        "``created_at``; right for discovery sets "
                        "spanning multiple years where document age "
                        "is the dominant organising signal."
                    ),
                    "default": "semantic",
                },
            },
            "required": ["instruction"],
        }

    async def execute(
        self, args: dict[str, Any], ctx: ToolContext,
    ) -> ToolResult:
        from cyrenza.tools.batch.hierarchical import run_hierarchical_batch
        from cyrenza.tools.batch.orchestrator import OrchestratorContext

        settings = get_settings()
        instruction = args.get("instruction") or ""
        file_ids: list[str] = list(args.get("file_ids") or [])
        folder_id = args.get("folder_id")
        clustering_mode = (args.get("clustering_mode") or "semantic").lower()
        if clustering_mode not in ("semantic", "temporal"):
            return ToolResult.error(
                "clustering_mode must be one of: semantic, temporal.",
            )

        if not instruction:
            return ToolResult.error("instruction is required.")
        if file_ids and folder_id:
            return ToolResult.error(
                "Pass file_ids OR folder_id — not both.",
            )
        if not file_ids and not folder_id:
            return ToolResult.error(
                "Pass file_ids or folder_id.",
            )

        # Resolve folder_id → file_ids if needed.
        if folder_id:
            try:
                from cyrenza.vault.resolver import resolve_folder_to_file_ids
                file_ids = await resolve_folder_to_file_ids(
                    folder_ids=[folder_id], tenant_id=ctx.tenant_id,
                    workspace_id=ctx.workspace_id, db=ctx.db,
                    auth=ctx,
                    max_files=settings.corpus_max_file_ids,
                )
            # rationale: corpus analysis best-effort; degraded result better than crash on a single corpus failure
            except Exception as exc:
                return ToolResult.error(
                    f"Failed to resolve folder {folder_id}: {exc}",
                )

        if not file_ids:
            return ToolResult.error("No files resolved for corpus analysis.")
        if len(file_ids) > settings.corpus_max_file_ids:
            return ToolResult.error(
                f"Too many files ({len(file_ids)}). Corpus ceiling is "
                f"{settings.corpus_max_file_ids}.",
            )

        # Tier E1 — create the parent CorpusRunRow BEFORE admission so
        # the gate can look up run-specific budget approvals and so a
        # rejected run still leaves an audit row behind. The row owns
        # the stream_id; E4's SSE meta initialisation piggybacks on it.
        import uuid as _uuid

        from cyrenza.models import CorpusRunRow
        from cyrenza.pipeline.sse_accumulator import (
            finalise_meta,
            initialise_meta,
        )

        corpus_run = CorpusRunRow(
            # Explicit id so the value is available pre-flush for the
            # admission gate + SSE meta initialisation. The model's
            # ``default=lambda: str(uuid.uuid4())`` only fires at flush
            # time; we need the id populated before we cross those calls.
            id=str(_uuid.uuid4()),
            tenant_id=ctx.tenant_id,
            workspace_id=ctx.workspace_id,
            user_id=ctx.user_id,
            conversation_id=ctx.conversation_id,
            stream_id=str(_uuid.uuid4()),
            status="pending",
            attempts=1,
            payload={
                "file_ids": list(file_ids),
                "instruction": instruction,
                "folder_id": folder_id,
                "clustering_mode": clustering_mode,
            },
            agent_context={
                "agent_name": ctx.agent_name,
                "agent_industry": ctx.agent_industry,
                "agent_prompt": ctx.agent_prompt,
            },
            cluster_batch_run_ids=[],
        )
        ctx.db.add(corpus_run)
        await ctx.db.flush()

        # Admission gate — passes corpus_run.id so run-specific
        # approvals (vs tenant-wide NULL) can be picked up cleanly.
        admission = await check_batch_admission(
            tenant_id=ctx.tenant_id, file_count=len(file_ids),
            db=ctx.db, redis=ctx.redis, corpus_run_id=corpus_run.id,
        )
        if not admission.ok:
            corpus_run.status = "rejected"
            corpus_run.last_error = (
                admission.message or "admission rejected"
            )[:500]
            await ctx.db.flush()
            return ToolResult.error(
                admission.message or "Corpus admission rejected.",
                code=f"admission_{admission.reason or 'unknown'}",
            )

        # Stash the approved budget (if any) for billing-attribution.
        if admission.corpus_budget_approval_id is not None:
            corpus_run.budget_usd_approved = admission.projected_spend_usd

        corpus_stream_id = corpus_run.stream_id
        await initialise_meta(
            ctx.redis, stream_id=corpus_stream_id,
            tenant_id=ctx.tenant_id, user_id=ctx.user_id,
            conversation_id=ctx.conversation_id,
            status="in_progress",
        )

        corpus_run.status = "clustering"
        await ctx.db.flush()

        try:
            orch_ctx = OrchestratorContext(
                tenant_id=ctx.tenant_id, workspace_id=ctx.workspace_id,
                user_id=ctx.user_id, conversation_id=ctx.conversation_id,
                message_id=ctx.message_id, db=ctx.db, redis=ctx.redis,
                agent_prompt=ctx.agent_prompt, agent_name=ctx.agent_name,
                agent_industry=ctx.agent_industry,
                tool_results_this_turn=ctx.tool_results_this_turn or {},
                emit_progress=ctx.emit_progress,
            )
            corpus = await run_hierarchical_batch(
                file_ids=file_ids, instruction=instruction, ctx=orch_ctx,
                corpus_stream_id=corpus_stream_id,
                corpus_run_id=corpus_run.id,
                clustering_mode=clustering_mode,
            )

            # Roll cluster metadata up onto the parent row.
            from cyrenza.tools._vault_analyze_corpus_helpers import (
                build_corpus_run_completion_state,
                build_corpus_success_payload,
            )
            corpus_run.cluster_count = corpus.cluster_count
            corpus_run.cluster_batch_run_ids = [
                bid for cr in corpus.clusters for bid in cr.batch_run_ids
            ]
            corpus_run.status = "completed"
            corpus_run.result_data = build_corpus_run_completion_state(corpus)
            await ctx.db.flush()
            await finalise_meta(
                ctx.redis, stream_id=corpus_stream_id,
                status="completed",
            )
            return ToolResult.success(build_corpus_success_payload(
                corpus=corpus,
                corpus_run_id=corpus_run.id,
                corpus_stream_id=corpus_stream_id,
            ))
        # rationale: corpus run guard — per-cluster failures are captured
        # inside ClusterResult.error; only an orchestrator-level blow-up
        # reaches this except path.
        except Exception as exc:
            corpus_run.status = "failed"
            corpus_run.last_error = str(exc)[:500]
            try:
                await ctx.db.flush()
            # rationale: row-update best-effort during failure path
            except Exception:
                pass
            logger.error(
                "corpus_run_failed",
                corpus_run_id=corpus_run.id,
                error=str(exc)[:500],
                file_count=len(file_ids),
            )
            # Terminal event + meta flip so a subscribed FE stops
            # XREAD-blocking rather than waiting for TTL.
            try:
                from cyrenza.pipeline.sse_accumulator import (
                    finalise_meta,
                    xadd_external_event,
                )
                await xadd_external_event(
                    ctx.redis, stream_id=corpus_stream_id,
                    event_type="corpus_failed",
                    data={"error": str(exc)[:300]},
                )
                await finalise_meta(
                    ctx.redis, stream_id=corpus_stream_id, status="failed",
                )
            # rationale: terminal-event emission best-effort
            except Exception:
                pass
            return ToolResult.error(
                f"Corpus analysis failed: {exc}",
            )
        finally:
            await release_batch_slot(
                tenant_id=ctx.tenant_id, redis=ctx.redis,
            )
