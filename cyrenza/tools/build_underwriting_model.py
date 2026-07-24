"""Agent-facing tool: build the LIVE underwriting-model workbook.

The deal desk ships the memo AND the model. This tool turns the deterministic
model engine (:mod:`cyrenza.tools.artifact_renderers._xlsx_model`) into a
persisted, downloadable artifact: named assumption cells, live formulas
(EGI/NOI build, PMT mortgage constant, =MIN of the three lender tests with the
binding constraint named, returns), and a live cap-x-NOI sensitivity grid.
Change an assumption in Excel and the deal re-prices.

Self-contained; mirrors create_artifact's store + persist sequence for the
render-only case (no synthesis, no markers -> no provenance rows).
"""

from __future__ import annotations

import uuid
from typing import Any

import structlog

from cyrenza.tools.artifact_renderers._xlsx_model import _ASSUMPTIONS
from cyrenza.tools.base import BaseTool, ToolContext, ToolResult

logger = structlog.get_logger(__name__)


def _slugify(text: str) -> str:
    return "".join(
        ch if ch.isalnum() or ch in "-_" else "-" for ch in text.lower().strip()
    ).strip("-")[:80] or "underwriting-model"


class BuildUnderwritingModelTool(BaseTool):
    @property
    def name(self) -> str:
        return "build_underwriting_model"

    @property
    def description(self) -> str:
        return (
            "Build the LIVE underwriting-model workbook (XLSX) for a CRE deal "
            "— the model, not a static table: an Assumptions sheet of named, "
            "editable input cells; a Model sheet of live formulas (EGI/NOI "
            "build, PMT mortgage constant, the three lender tests with "
            "=MIN(...) sizing and the binding constraint named, DSCR/debt-"
            "yield at the sized loan, equity, cash-on-cash); and a live "
            "cap-rate x NOI sensitivity grid. Pass the SAME normalized inputs "
            "you used for cre_noi / cre_loan_sizing (post-sale taxes, market "
            "vacancy, market management fee). All inputs optional — defaults "
            "fill the rest. The workbook persists as a downloadable artifact."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        props: dict[str, Any] = {
            "title": {
                "type": "string",
                "description": "Workbook title, e.g. 'Lund Pointe — Underwriting Model'",
            },
        }
        for label, _name, key, default, _fmt in _ASSUMPTIONS:
            props[key] = {
                "type": "number",
                "description": f"{label} (default {default})",
            }
        return {"type": "object", "properties": props, "required": []}

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        title = str(args.get("title") or "Underwriting Model")
        inputs = {
            key: args[key]
            for _, _, key, _, _ in _ASSUMPTIONS
            if args.get(key) is not None
        }
        deal_id = getattr(ctx, "deal_id", None) if ctx is not None else None
        if deal_id:
            from cyrenza.cre.underwriting import (
                UnderwritingReadinessError,
                execute_acquisition_underwriting,
            )
            from cyrenza.models import DealRow

            deal = await ctx.db.get(DealRow, deal_id)
            if (
                deal is None
                or deal.tenant_id != ctx.tenant_id
                or deal.workspace_id != ctx.workspace_id
            ):
                return ToolResult.error(
                    "Active deal not found.", code="not_found",
                )
            requested = dict(inputs)
            requested.setdefault("cap_rate", 0.05)
            requested.setdefault("annual_rate", 0.065)
            try:
                result = await execute_acquisition_underwriting(
                    ctx.db,
                    deal=deal,
                    user_id=ctx.user_id,
                    requested=requested,
                )
            except UnderwritingReadinessError as exc:
                return ToolResult.error(
                    f"Deal is not ready for underwriting: {exc.readiness}",
                    code="validation_error",
                )
            return ToolResult.success(
                {
                    "deal_id": deal.id,
                    "run_id": result.run.id,
                    "status": result.run.status,
                    "readiness": result.run.readiness,
                    "metrics": result.run.metrics,
                    "warnings": result.run.warnings,
                    "artifact_id": result.artifact.id,
                    "download_url": result.artifact.download_url,
                    "scenarios": [
                        {
                            "name": row.scenario_name,
                            "metrics": row.metrics,
                        }
                        for row in result.scenarios
                    ],
                },
                preview_text=f"Underwriting completed: {deal.name}",
            )
        try:
            from cyrenza.tools.artifact_renderers._xlsx_model import (
                build_underwriting_model,
            )

            file_bytes = build_underwriting_model(inputs, title=title)
        except ValueError as e:
            return ToolResult.error(f"Model build failed: {e}")

        if ctx is None or not getattr(ctx, "conversation_id", None):
            return ToolResult.error(
                "Cannot persist the model without a conversation context",
                code="validation_error",
            )

        artifact_id = str(uuid.uuid4())
        fmt = "xlsx"
        from cyrenza.vault.storage import store_artifact

        storage_path, download_url = await store_artifact(
            artifact_id=artifact_id,
            filename=f"{_slugify(title)}.{fmt}",
            content=file_bytes,
            tenant_id=ctx.tenant_id,
        )

        from cyrenza.tools._artifact_persistence import persist_artifact

        await persist_artifact(
            ctx=ctx,
            artifact_id=artifact_id,
            title=title,
            fmt=fmt,
            storage_path=storage_path,
            download_url=download_url,
            file_bytes=file_bytes,
            content="",                 # no narrative -> no provenance markers
            args=args,
            synthesis_used=False,
            synthesis_result=None,
            review_status="not_reviewed",
            reviewer_model_used=None,
            review_issues_payload=None,
            review_retry_count_value=0,
            prov_resolution_report=None,
            metadata={"artifact_type": "underwriting_model", "live_formulas": True},
        )

        overridden = sorted(inputs)
        return ToolResult.success(
            {
                "artifact_id": artifact_id,
                "title": title,
                "format": fmt,
                "size_bytes": len(file_bytes),
                "download_url": download_url,
                "sheets": ["Assumptions", "Model", "Sensitivity"],
                "inputs_overridden": overridden,
                "inputs_defaulted": sorted(
                    {k for _, _, k, _, _ in _ASSUMPTIONS} - set(overridden)
                ),
                "note": (
                    "Live workbook — every Model figure is a formula over the "
                    "named Assumptions cells; edit an amber input and the deal "
                    "re-prices. State clearly in your reply which inputs were "
                    "defaulted."
                ),
            },
            preview_text=f"Live underwriting model: {title} ({len(file_bytes):,} bytes)",
        )


__all__ = ["BuildUnderwritingModelTool"]
