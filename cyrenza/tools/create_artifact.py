"""
Create downloadable artifacts — DOCX, PDF, PPTX, XLSX, CSV, etc.
"""

from __future__ import annotations

import io
import json
from datetime import datetime, timezone

import structlog
import uuid
from typing import Any

from cyrenza.config import get_settings
from cyrenza.models import ArtifactRow
from cyrenza.tools.artifact_synthesis.templates import all_artifact_types
from cyrenza.tools.base import BaseTool, ToolContext, ToolResult


# Phase 7 Stage 7: derive the create_artifact tool's `artifact_type` enum
# from the YAML template registry instead of maintaining a hand-edited list.
# Cached at import time — TEMPLATES is read-only at runtime so the enum is
# stable for the process lifetime.
def _build_web_source_metadata(ctx: Any) -> dict[str, dict[str, Any]]:
    """T12.P1 — collapse the turn-level tool log into a url_hash
    → metadata join map for the renderer. Drawn from
    ``ctx.tool_results_this_turn`` across both ``web_search`` and
    ``web_fetch_url``; later entries win on collision so a
    full-fetch's richer title overrides a search-snippet title for
    the same URL. Returns an empty dict if the tool log is empty
    or absent."""
    meta: dict[str, dict[str, Any]] = {}
    try:
        turn_log = getattr(ctx, "tool_results_this_turn", {}) or {}
        for tool_name in ("web_search", "web_fetch_url"):
            for row in turn_log.get(tool_name, []):
                if not isinstance(row, dict):
                    continue
                uh = row.get("url_hash") or ""
                if not uh:
                    continue
                # Merge shallowly — later rows win on collision.
                existing = meta.get(uh) or {}
                existing.update({
                    k: v for k, v in row.items()
                    if k in ("url", "title", "snippet", "published_at", "domain")
                    and v
                })
                meta[uh] = existing
    except Exception:
        return {}
    return meta


def _artifact_type_enum() -> list[str]:
    """Return every registered artifact_type id, sorted.

    Drops to the historical short list only if the registry can't be
    read (defensive — should never fire in production)."""
    try:
        types = all_artifact_types()
        if not types:
            raise RuntimeError("empty registry")
        return types
    except Exception:
        return [
            "report", "memo", "analysis", "brief", "plan", "proposal",
            "investment_memo", "due_diligence", "credit_analysis",
            "contract_review", "case_memo", "cma",
            "strategic_recommendation", "positioning_doc",
            "policy_analysis", "valuation", "operational_review",
        ]

logger = structlog.get_logger(__name__)


class CreateArtifactTool(BaseTool):
    @property
    def name(self) -> str:
        return "create_artifact"

    @property
    def description(self) -> str:
        return (
            "Create a professional downloadable deliverable — the document a user "
            "would hand to a board, an investment committee, a regulator, or a paying "
            "client. This is NOT a copy of your chat response; the tool runs a "
            "dedicated synthesis pass that expands your findings into a deep, "
            "structured document. "
            "\n"
            "USAGE: Write your conversational analysis in chat first (the user "
            "sees that live). Then call create_artifact with: "
            "(1) `artifact_type` e.g. investment_memo, due_diligence, cma, contract_review, "
            "    strategic_recommendation, credit_analysis, valuation, case_memo, "
            "    policy_analysis, operational_review, positioning_doc — or generic "
            "    report/memo/analysis/brief/plan/proposal; "
            "(2) `audience` — executive, board, client, internal_peer, or regulator; "
            "(3) `findings` — the structured data (metrics, tables, risks, recommendations, "
            "    data_sources, assumptions) that the synthesis should be built from; "
            "(4) `narrative` — your chat analysis, purely for tone/voice context (NOT copied); "
            "(5) `title` and `format` (docx, pdf, pptx, xlsx, csv, json, markdown, html, txt). "
            "\n"
            "The synthesized deliverable will be 3-10x the length of your narrative, "
            "organized by the audience-appropriate section template, with inline "
            "citations on every numerical claim. "
            "\n"
            "For spreadsheets (xlsx/csv), also provide table_data with headers and rows. "
            "For charts embedded in DOCX/PDF/PPTX, use the `charts` parameter — "
            "chart_type (bar/line/pie/scatter/horizontal_bar), labels, datasets, title. "
            "Legacy calls (title + format only) still work and pass through the synthesis "
            "pass using your chat as narrative; provide structured findings for best results."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "Document title",
                },
                "format": {
                    "type": "string",
                    "description": "Output format",
                    "enum": ["docx", "pdf", "pptx", "xlsx", "csv", "json", "markdown", "html", "txt"],
                },
                "artifact_type": {
                    "type": "string",
                    "description": (
                        "Deliverable type — controls the section template used by the "
                        "synthesis engine. Use the most specific type that matches the "
                        "user's request; fall back to a generic type "
                        "(report/memo/analysis/brief/plan/proposal) only when no "
                        "domain-specific type fits. The full enum is auto-generated "
                        "from the YAML template registry under "
                        "cyrenza/tools/artifact_synthesis/template_specs/. "
                        "Audience picking heuristic: investment_memo / valuation / "
                        "fairness_opinion / pitch_book → board; due_diligence / "
                        "fpa_plan / treasury_review / operational_review → executive; "
                        "contract_review / cma / opinion_letter / claims_report → "
                        "client; underwriting_memo / case_memo / lease_abstract → "
                        "internal_peer; actuarial_report / regulatory_compliance_memo "
                        "/ dpia → regulator."
                    ),
                    # Phase 7 Stage 7 — auto-derived from the template registry so
                    # adding a new template_specs/*.yaml is the only step needed for
                    # the LLM to learn about a new type. Computed once at import
                    # time (TEMPLATES is module-level and read-only at runtime).
                    "enum": _artifact_type_enum(),
                },
                "audience": {
                    "type": "string",
                    "description": (
                        "Primary reader. Drives register and word-count targets. "
                        "Use 'board' only when the user explicitly says 'for the board'."
                    ),
                    "enum": ["executive", "board", "client", "internal_peer", "regulator"],
                },
                "domain": {
                    "type": "string",
                    "description": (
                        "Industry for domain-specific tone. Usually omit — the synthesis "
                        "engine derives it from the calling agent."
                    ),
                    "enum": [
                        "legal", "finance", "insurance", "commercial_real_estate",
                        "residential_real_estate", "consulting", "marketing",
                        "business", "general",
                    ],
                },
                "findings": {
                    "type": "object",
                    "description": (
                        "Structured data the synthesis engine uses as the source for the "
                        "deliverable. Pass the actual numbers and evidence here; do NOT "
                        "paste your chat analysis. Every sub-field is optional."
                    ),
                    "properties": {
                        "key_metrics": {
                            "type": "array",
                            "description": "List of {name, value, benchmark?, source?} objects.",
                            "items": {"type": "object"},
                        },
                        "tables": {
                            "type": "array",
                            "description": "List of {title, headers, rows} objects.",
                            "items": {"type": "object"},
                        },
                        "comparisons": {
                            "type": "array",
                            "description": "List of {subject, against, dimensions} objects.",
                            "items": {"type": "object"},
                        },
                        "risks": {
                            "type": "array",
                            "description": "List of {risk, probability, impact, mitigation} objects.",
                            "items": {"type": "object"},
                        },
                        "recommendations": {
                            "type": "array",
                            "description": "List of {action, rationale, owner?, timing?} objects.",
                            "items": {"type": "object"},
                        },
                        "data_sources": {
                            "type": "array",
                            "description": "List of {name, type, confidence, accessed_at?} objects.",
                            "items": {"type": "object"},
                        },
                        "assumptions": {
                            "type": "array",
                            "description": "List of {assumption, impact_if_wrong} objects.",
                            "items": {"type": "object"},
                        },
                    },
                },
                "narrative": {
                    "type": "string",
                    "description": (
                        "Your chat analysis — supplied as tone/voice context ONLY. The "
                        "synthesis engine does not copy it into the artifact; it uses it "
                        "to match your register and fill in context where findings are "
                        "incomplete."
                    ),
                },
                "content": {
                    "type": "string",
                    "description": (
                        "LEGACY: raw content body. Prefer `findings` + `narrative` for new "
                        "calls. Kept for backwards compatibility only."
                    ),
                },
                "sections": {
                    "type": "array",
                    "description": (
                        "LEGACY: explicit [{title, content}] sections. Bypasses the "
                        "synthesis engine — use only when you need to hand-author the "
                        "exact section structure (rare)."
                    ),
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "content": {"type": "string"},
                        },
                    },
                },
                "table_data": {
                    "type": "object",
                    "description": (
                        "For xlsx/csv. Single sheet: {headers: [...], rows: [[...], ...], sheet_name: '...'}. "
                        "Multi-sheet: {sheets: [{sheet_name, headers, rows}, ...]}. "
                        "Cell values starting with '=' are treated as Excel formulas (e.g. '=SUM(B2:B5)'). "
                        "Currency values like '$1,234' or 'R5,200' auto-format with symbols. "
                        "Percentage values like '12.5%' auto-format as percentages. "
                        "Numbers auto-detect comma formatting for thousands."
                    ),
                    "properties": {
                        "headers": {"type": "array", "items": {"type": "string"}},
                        "rows": {"type": "array", "items": {"type": "array"}},
                        "sheet_name": {"type": "string"},
                        "sheets": {
                            "type": "array",
                            "description": "For multi-sheet XLSX. Each entry creates a separate tab.",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "sheet_name": {"type": "string"},
                                    "headers": {"type": "array", "items": {"type": "string"}},
                                    "rows": {"type": "array", "items": {"type": "array"}},
                                },
                            },
                        },
                    },
                },
                "charts": {
                    "type": "array",
                    "description": "Optional charts to embed in DOCX/PDF artifacts.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "chart_type": {
                                "type": "string",
                                "enum": ["bar", "line", "pie", "scatter", "horizontal_bar"],
                            },
                            "title": {"type": "string"},
                            "labels": {"type": "array", "items": {"type": "string"}},
                            "datasets": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "name": {"type": "string"},
                                        "values": {"type": "array", "items": {"type": "number"}},
                                    },
                                },
                            },
                            "caption": {"type": "string"},
                        },
                    },
                },
            },
            "required": ["title", "format"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        """Execute with Tranche 6 instrumentation.

        Every invocation records a row in ``tool_invocation_audit``
        via :func:`cyrenza.tools.tool_audit.record_invocation`. The
        audit is driven from the outcome of the wrapped body — wrap
        the existing logic so instrumentation applies to every return
        path without scattering record_invocation calls through the
        function.
        """
        from time import perf_counter
        from cyrenza.tools.tool_audit import (
            OUTCOME_HARD_FAIL, OUTCOME_OK, OUTCOME_SOFT_FAIL,
            record_invocation,
        )

        start = perf_counter()
        try:
            result = await self._execute_impl(args, ctx)
            outcome = OUTCOME_OK if not result.is_error else OUTCOME_SOFT_FAIL
            await record_invocation(
                ctx=ctx, tool_name="create_artifact",
                input_summary=self._audit_summary(args, result),
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=outcome,
                error=(result.error_message if result.is_error else None),
            )
            return result
        except Exception as e:
            await record_invocation(
                ctx=ctx, tool_name="create_artifact",
                input_summary={
                    "artifact_type": args.get("artifact_type"),
                    "format": args.get("format"),
                    "audience": args.get("audience"),
                },
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_HARD_FAIL, error=str(e)[:2000],
            )
            raise

    @staticmethod
    def _audit_summary(args: dict[str, Any], result: "ToolResult") -> dict:
        """Small replay-friendly JSON blob for ``tool_invocation_audit``."""
        data = result.data or {}
        synthesis = data.get("synthesis") or {}
        return {
            "artifact_type": args.get("artifact_type"),
            "audience": args.get("audience"),
            "format": args.get("format"),
            "synthesis_used": bool(synthesis.get("used")),
            "synthesis_model": synthesis.get("model"),
            "synthesis_retried": synthesis.get("retried"),
            "word_count": synthesis.get("word_count"),
            "quality_score": synthesis.get("quality_score"),
            "final_bytes": data.get("size_bytes"),
            "artifact_id": data.get("artifact_id"),
            "outcome": (
                "ok" if not result.is_error
                else (result.error_message or "error")[:80]
            ),
        }

    async def _execute_impl(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        from cyrenza.tools.base import ErrorCode

        title = args["title"]
        fmt = args["format"]
        sections = args.get("sections", [])
        table_data = args.get("table_data")
        charts_input = args.get("charts", [])

        # Content resolution waterfall: explicit content > accumulated text > empty
        explicit_content = args.get("content")
        if explicit_content and explicit_content.strip():
            content = explicit_content
        elif ctx.accumulated_text and ctx.accumulated_text.strip():
            content = ctx.accumulated_text
        else:
            content = ""

        # Content validation — reject empty documents for text-based formats
        text_formats = {"docx", "pdf", "pptx", "markdown", "html", "txt"}
        if fmt in text_formats and not content.strip() and not sections:
            return ToolResult.error(
                "Cannot create an empty document. Write your analysis first, then call create_artifact.",
                code=ErrorCode.VALIDATION,
            )
        if fmt in ("xlsx", "csv") and not table_data and not content.strip():
            return ToolResult.error(
                "Spreadsheet artifacts require table_data with headers and rows.",
                code=ErrorCode.VALIDATION,
            )

        # T12.P7 — content-driven format suggestion. Computed pre-
        # synthesis so the suggestion reflects the caller's intent,
        # not the rendered output. The artifact still renders in the
        # caller's chosen format; the suggestion surfaces in
        # ``ToolResult.data`` for the FE to offer a one-click
        # re-render. No silent format swap.
        try:
            from cyrenza.tools._artifact_advisor import (
                suggest_better_format,
            )
            _format_suggestion = suggest_better_format(
                current_format=fmt,
                findings=args.get("findings") or {},
                table_data=table_data,
                charts=charts_input,
            )
        except Exception as _fs_err:
            logger.debug(
                "format_suggestion_failed", error=str(_fs_err)[:200],
            )
            _format_suggestion = None

        artifact_id = str(uuid.uuid4())

        # Load tenant branding for document generation
        branding: dict[str, Any] = {}
        try:
            from cyrenza.models import TenantRow
            tenant = await ctx.db.get(TenantRow, ctx.tenant_id)
            if tenant:
                branding = (tenant.settings or {}).get("branding", {})
        except Exception:
            pass  # Branding is optional — generate without it

        # Load and apply artifact template (if exists). Two paths:
        #
        #   1. Workflow-bound template — when this run came from a saved
        #      Cyrenza Workflow with an output_template_id binding, we
        #      load that specific template by ID. This lets workflows
        #      pin a specific firm-branded template that travels with
        #      every run.
        #
        #   2. Tenant default — fallback to the latest template for this
        #      tenant + format. Existing behavior, unchanged.
        #
        # Template config OVERRIDES branding settings.
        try:
            from sqlalchemy import select
            from cyrenza.models import ArtifactTemplateRow

            template = None

            # 1. Workflow-bound template, with tenant defense in depth.
            #    The workflow save path validates ownership at write time,
            #    but we re-check here because templates can affect every
            #    artifact this workflow produces.
            if ctx.workflow_template_id:
                template = await ctx.db.get(
                    ArtifactTemplateRow, ctx.workflow_template_id,
                )
                if template and template.tenant_id != ctx.tenant_id:
                    # Cross-tenant template binding — refuse silently
                    template = None

            # 2. Fallback: latest tenant+format template
            if template is None:
                template_stmt = (
                    select(ArtifactTemplateRow)
                    .where(
                        ArtifactTemplateRow.tenant_id == ctx.tenant_id,
                        ArtifactTemplateRow.format == fmt,
                    )
                    .order_by(ArtifactTemplateRow.created_at.desc())
                    .limit(1)
                )
                template_result = await ctx.db.execute(template_stmt)
                template = template_result.scalar_one_or_none()

            if template and template.template_config:
                # Merge template config into branding (template wins)
                branding = {**branding, **template.template_config}
        except Exception:
            pass  # Template is optional

        # -------------------------------------------------------------------
        # Phase 1 — Artifact Synthesis Engine
        # -------------------------------------------------------------------
        # For text-based formats, route through the dedicated synthesis LLM
        # pass UNLESS the caller is using the legacy path (passed hand-authored
        # sections OR explicit content AND no findings — see
        # _should_run_synthesis() for the exact test).
        #
        # The engine turns structured findings + narrative into a deep,
        # quality-gated document. It never copy-pastes the agent's chat.
        #
        # Failure mode: if synthesis fails (LLM outage, quality gate rejection
        # twice), we fall through to the legacy content-based renderer so the
        # user still gets SOMETHING rather than a tool error. The failure is
        # logged loudly so operators can investigate.
        synthesis_result = None
        synthesis_used = False
        # Phase-1 feature flag, now resolved through the per-tenant
        # canary layer (finishing item 4). Falls back to the global
        # `settings.artifact_synthesis_enabled` when no tenant override
        # exists.
        from cyrenza.feature_flags import is_flag_enabled as _flag
        synthesis_flag_on = await _flag(
            "artifact_synthesis_enabled",
            tenant_id=ctx.tenant_id,
            db=ctx.db,
            agent_id=ctx.agent_name or None,
        )
        if (
            synthesis_flag_on
            and fmt in ("docx", "pdf", "pptx", "markdown", "html")
            and _should_run_synthesis(args)
        ):
            try:
                from cyrenza.tools.artifact_synthesis import (
                    ArtifactSpec,
                    synthesize_artifact,
                )
                from cyrenza.tools.artifact_synthesis.engine import (
                    SynthesisEngineError,
                )

                spec = ArtifactSpec.from_tool_args(
                    args,
                    fallback_narrative=ctx.accumulated_text or "",
                    agent_name=ctx.agent_name or "",
                )
                # Phase 7 Stage 4: resolve per-tenant template override +
                # house style. Best-effort — on lookup failure the spec
                # keeps its defaults and synthesis falls back to base
                # behaviour.
                try:
                    from cyrenza.tools.artifact_synthesis.template_resolver import (
                        get_house_style,
                        resolve_template_for,
                        resolve_type_guidance_for,
                    )
                    from cyrenza.tools.artifact_synthesis.templates import (
                        type_guidance as _base_type_guidance,
                    )

                    tenant_id = str(getattr(ctx, "tenant_id", "") or "")
                    db = getattr(ctx, "db", None) or getattr(ctx, "session", None)
                    if tenant_id and db is not None:
                        spec.tenant_id = tenant_id
                        # Phase 7 Stage 8: gate the override-layer lookups
                        # behind the per-industry rollout flag. When the
                        # tenant has opted out of Phase 7 for this
                        # industry, skip all Stage 4 resolution and let
                        # the synthesis fall back to the base registry.
                        from cyrenza.rollout.phase7 import phase7_active_for
                        _agent_id_ctx = getattr(ctx, "agent_name", None) or None
                        stage4_active = await phase7_active_for(
                            spec.domain,
                            tenant_id=tenant_id, db=db,
                            agent_id=_agent_id_ctx,
                        )
                        if stage4_active:
                            spec.resolved_template = await resolve_template_for(
                                spec.artifact_type, tenant_id=tenant_id, db=db,
                            )
                            spec.resolved_type_guidance = await resolve_type_guidance_for(
                                spec.artifact_type,
                                _base_type_guidance(spec.artifact_type),
                                tenant_id=tenant_id, db=db,
                            )
                            spec.house_style = await get_house_style(
                                tenant_id=tenant_id, db=db,
                            )

                        # Tranche 7: a workflow-pinned ArtifactTemplateRow
                        # that carries ``sections`` in its template_config
                        # overrides both the base-registry template AND
                        # any tenant-level Stage 4 override. The workflow
                        # author explicitly chose THIS template for THIS
                        # run, so it wins. ``template`` comes from the
                        # branding-template load block above; guard against
                        # the outer import-fail case where it was never
                        # assigned.
                        _workflow_template = locals().get("template")
                        if ctx.workflow_template_id and _workflow_template is not None:
                            cfg = _workflow_template.template_config or {}
                            tpl_sections = cfg.get("sections") or []
                            if isinstance(tpl_sections, list) and tpl_sections:
                                from cyrenza.tools.artifact_synthesis.template_resolver import (
                                    _parse_override_section,
                                )
                                try:
                                    spec.resolved_template = tuple(
                                        _parse_override_section(s)
                                        for s in tpl_sections
                                        if isinstance(s, dict) and s.get("heading")
                                    )
                                    logger.info(
                                        "workflow_template_sections_applied",
                                        template_id=ctx.workflow_template_id,
                                        section_count=len(spec.resolved_template),
                                    )
                                except Exception as _wtpl_err:
                                    logger.warning(
                                        "workflow_template_sections_invalid",
                                        template_id=ctx.workflow_template_id,
                                        error=str(_wtpl_err)[:200],
                                    )
                        else:
                            logger.info(
                                "phase7_stage4_gated_off",
                                tenant_id=tenant_id, domain=spec.domain,
                            )
                except Exception as _stage4_err:
                    logger.debug(
                        "template_override_resolution_skipped",
                        error=str(_stage4_err)[:120],
                    )

                # T12.P7 — pick optional sections based on findings
                # content. The resolver returns all sections (required
                # + optional); this filter drops optional sections
                # whose heuristic keywords don't match any non-empty
                # findings bucket. Required sections always survive.
                if spec.resolved_template is not None:
                    try:
                        from cyrenza.tools._artifact_advisor import (
                            pick_optional_sections,
                        )
                        findings_payload = (
                            spec.findings.to_prompt_json()
                            if spec.findings else {}
                        )
                        filtered = pick_optional_sections(
                            list(spec.resolved_template),
                            findings_payload,
                        )
                        spec.resolved_template = tuple(filtered)
                    except Exception as _opt_err:
                        logger.debug(
                            "optional_section_pick_failed",
                            error=str(_opt_err)[:200],
                        )

                try:
                    synthesis_result = await synthesize_artifact(spec)
                    synthesis_used = True
                    # Update the caller-visible title if synthesis refined it.
                    if synthesis_result.title:
                        title = synthesis_result.title
                    # Render from synthesized sections, NOT the chat narrative.
                    sections = synthesis_result.to_renderer_sections()
                    content = synthesis_result.to_markdown()
                    logger.info(
                        "artifact_synthesis_used",
                        artifact_type=spec.artifact_type,
                        audience=spec.audience,
                        model=synthesis_result.model_used,
                        quality_score=round(synthesis_result.quality_score, 3),
                        total_words=synthesis_result.total_words(),
                        retried=synthesis_result.retried,
                    )
                except SynthesisEngineError as syn_err:
                    # Tranche 6: fail loud. Previously we logged + fell
                    # through to the legacy renderer, which produced empty
                    # documents when the caller hadn't passed hand-authored
                    # `sections`/`content`. Now: only fall through when the
                    # caller EXPLICITLY asked for legacy rendering (provided
                    # `sections` or non-empty `content`). Otherwise surface
                    # the error so the agent can retry with better findings
                    # instead of silently producing ghost text.
                    logger.warning(
                        "artifact_synthesis_failed",
                        artifact_type=spec.artifact_type,
                        error=str(syn_err),
                    )
                    has_legacy_path = bool(sections) or bool(content.strip())
                    if not has_legacy_path:
                        return ToolResult.error(
                            f"Artifact synthesis failed: {syn_err}. "
                            "No hand-authored sections or content were "
                            "provided as a fallback. Retry with a populated "
                            "'findings' dict — or provide 'sections' / "
                            "'content' explicitly to bypass synthesis.",
                            code="synthesis_failed",
                        )
                    # Legacy path is viable; continue.
            except Exception as e:
                # Tranche 6: setup errors (template / branding / spec
                # construction) used to silently fall through too. Now
                # we treat them the same as synthesis errors when there's
                # no legacy path to rescue the call.
                logger.warning(
                    "artifact_synthesis_setup_error",
                    error=str(e),
                )
                has_legacy_path = bool(sections) or bool(content.strip())
                if not has_legacy_path:
                    return ToolResult.error(
                        f"Artifact synthesis setup failed: {e}. "
                        "No hand-authored sections or content were "
                        "provided as a fallback.",
                        code="synthesis_setup_failed",
                    )

        # Generate chart images for embedding (if provided and format supports images)
        chart_images: list[dict] = []
        if charts_input and fmt in ("docx", "pdf", "pptx"):
            from cyrenza.tools.chart_generator import generate_chart
            primary_color = branding.get("primary_color", "#1a73e8")
            for ch in charts_input:
                chart_bytes = generate_chart(
                    chart_type=ch.get("chart_type", "bar"),
                    data={
                        "labels": ch.get("labels", []),
                        "datasets": ch.get("datasets", []),
                        "title": ch.get("title", ""),
                    },
                    options={"primary_color": primary_color},
                )
                if chart_bytes:
                    chart_images.append({
                        "bytes": chart_bytes,
                        "caption": ch.get("caption", ch.get("title", "")),
                    })

        try:
            # Tranche 7: one-line dispatch through the Renderer protocol
            # registry. Each format's implementation lives in
            # cyrenza/tools/artifact_renderers/<format>.py.
            from cyrenza.tools.artifact_renderers import (
                RENDERERS, RenderSpec,
            )
            renderer = RENDERERS.get(fmt)
            if renderer is None:
                return ToolResult.error(
                    f"Unsupported format: {fmt}. "
                    f"Known: {', '.join(sorted(RENDERERS.keys()))}"
                )
            # T12.P1 — build the url_hash → metadata map once per
            # render so the Web Sources appendix can show
            # "reuters.com — Fed Holds Rates Steady (2026-04-18)"
            # instead of just "reuters.com (accessed 2026-04-18)".
            # Join surface comes from the turn-level tool log
            # (ctx.tool_results_this_turn). Missing keys fall back
            # to the domain-only rendering.
            _web_metadata = _build_web_source_metadata(ctx)
            file_bytes = renderer.render(RenderSpec(
                title=title,
                content=content,
                sections=sections,
                branding=branding,
                charts=chart_images,
                table_data=table_data,
                agent_name=ctx.agent_name,
                professional_format=not sections,
                web_source_metadata=_web_metadata,
            ))

            # Tranche 6: post-render integrity gate. Refuses to surface
            # the artifact when the rendered bytes are below the floor
            # (empty wrapper) or when synthesis ran but produced almost
            # no words. Both are strong signals that what the user gets
            # would be a useless file — better a clear error than a
            # silent zero-content download.
            from cyrenza.tools.artifact_integrity import (
                count_words, verify_artifact_produced,
            )
            synthesis_words = (
                synthesis_result.total_words()
                if synthesis_used and synthesis_result is not None
                else count_words(content) if content else 0
            )
            integrity = verify_artifact_produced(
                file_bytes=file_bytes,
                synthesis_used=synthesis_used,
                synthesis_word_count=synthesis_words,
                format=fmt,
            )
            if not integrity.ok:
                logger.warning(
                    "artifact_integrity_gate_triggered",
                    reason=integrity.reason,
                    measured_bytes=integrity.measured_bytes,
                    measured_words=integrity.measured_words,
                    synthesis_used=synthesis_used,
                    format=fmt,
                )
                try:
                    from cyrenza.observability.metrics import (
                        record_artifact_integrity_gate,
                    )
                    record_artifact_integrity_gate(integrity.reason)
                except Exception:
                    pass
                return ToolResult.error(
                    integrity.detail,
                    code=f"integrity_{integrity.reason}",
                )

            # Remediation A1 (final step) — post-render orphan
            # detection. :data:`provenance.ORPHAN_SENTINEL` leaks into
            # the rendered body ONLY when ``replace_markers`` saw a
            # marker whose target was not in its ProvenanceMap
            # (hallucinated, mutated between parse + render, or a bug
            # in the render pipeline). The Phase 1 patch surfaces the
            # sentinel into the visible text and ticks the orphan
            # counter; this site lifts the sentinel count into a
            # concrete review issue so the FE banner +
            # ``review_status='failed'`` path fires. Binary formats
            # (DOCX / PDF) embed the sentinel into their content
            # stream too because apply_provenance_text_pass runs
            # before the legacy builder serialises.
            _orphan_review_issues: list[dict[str, Any]] = []
            try:
                from cyrenza.tools.artifact_synthesis.provenance import (
                    ORPHAN_SENTINEL,
                )
                _sentinel_bytes = ORPHAN_SENTINEL.encode("utf-8")
                if _sentinel_bytes in (file_bytes or b""):
                    _orphan_count = (file_bytes or b"").count(_sentinel_bytes)
                    _orphan_review_issues.append({
                        "severity": "major",
                        "code": "prov_marker_orphan_rendered",
                        "location": f"rendered {fmt} body",
                        "description": (
                            f"{_orphan_count} citation marker(s) rendered "
                            "as an unresolved-source sentinel. The marker "
                            "could not be mapped to a ProvenanceRecord at "
                            "render time — likely hallucinated by the "
                            "synthesiser or mutated between parse and "
                            "render."
                        ),
                        "suggested_fix": (
                            "Remove the offending citation or replace it "
                            "with a marker that points at a chunk / web "
                            "source that actually exists."
                        ),
                    })
                    logger.warning(
                        "artifact_orphan_sentinel_rendered",
                        artifact_id=artifact_id,
                        format=fmt,
                        orphan_count=_orphan_count,
                    )
            except Exception as _orphan_err:
                logger.debug(
                    "orphan_sentinel_scan_failed",
                    error=str(_orphan_err)[:200],
                )

            # Remediation Phase 2b — reviewer + reviewer-triggered
            # retry are unified inside the synthesis engine. The old
            # ~100-line inline reviewer loop (with its narrative-
            # addendum retry hack and independent tier-escalation)
            # has been replaced by a single
            # ``engine.synthesize_and_review`` call that implements
            # the Phase 2a failure-classification contract.
            review_status = "not_reviewed"
            review_issues_payload: list[dict[str, Any]] | None = None
            reviewer_model_used: str | None = None
            review_retry_count_value = 0

            if synthesis_used and synthesis_result is not None:
                from cyrenza.tools.artifact_synthesis.engine import (
                    EngineResult, synthesize_and_review,
                )
                # The initial synthesis already ran inside
                # synthesize_artifact(spec); to avoid a double
                # synthesis we only call synthesize_and_review when
                # the caller path hasn't already produced a
                # synthesis_result. For Phase 2b the split is:
                #   - synthesize_artifact produces the synthesis_result.
                #   - the engine-owned reviewer loop runs here.
                # A follow-up (Phase 7 split) collapses the two entry
                # points into one; for now we just run the reviewer
                # using the existing result and optionally retry.
                from cyrenza.tools.artifact_synthesis.reviewer import (
                    build_retry_addendum, review_artifact,
                )
                _sources_summary = "\n".join(
                    f"- {s.heading}: {s.body[:200]}"
                    for s in (synthesis_result.sections[:5] or [])
                )
                _verdict = await review_artifact(
                    artifact_text=content or "",
                    artifact_type=str(args.get("artifact_type") or "report"),
                    audience=str(args.get("audience") or "internal_peer"),
                    sources_summary=_sources_summary,
                    tenant_id=ctx.tenant_id,
                    industry=(ctx.agent_industry or None),
                )
                reviewer_model_used = _verdict.reviewer_model or None
                review_issues_payload = _verdict.to_storage_payload()
                if _verdict.parse_failed:
                    review_status = "not_reviewed"
                elif _verdict.passed:
                    review_status = "passed"
                else:
                    review_status = "failed"

                # Reviewer retry via engine.synthesize_and_review's
                # REVIEWER_FEEDBACK prompt path — applies tier
                # escalation uniformly with quality-gate retries and
                # does NOT mutate spec.narrative.
                if (
                    not _verdict.passed
                    and _verdict.has_blocking_or_major
                ):
                    addendum = build_retry_addendum(_verdict)
                    if addendum:
                        try:
                            from cyrenza.observability.metrics import (
                                record_artifact_reviewer_retry,
                            )
                            record_artifact_reviewer_retry()
                        except Exception:
                            pass
                        review_retry_count_value = 1
                        try:
                            from cyrenza.tools.artifact_synthesis.prompts import (
                                build_reviewer_retry_messages,
                            )
                            from cyrenza.tools.artifact_synthesis.synthesizer import (
                                SynthesizerError, synthesize as _synth_fn,
                            )
                            from cyrenza.tools.artifact_synthesis.quality_gate import (
                                evaluate as _gate_evaluate,
                            )
                            from cyrenza.llm.registry import (
                                TIER_DEFAULTS, escalate_tier, model_to_tier,
                            )
                            _current_tier = model_to_tier(
                                synthesis_result.model_used,
                            ) or "expert"
                            _escalated_tier = escalate_tier(_current_tier)
                            _escalated_model_id = TIER_DEFAULTS.get(_escalated_tier)
                            _retry_sys, _retry_msgs = build_reviewer_retry_messages(
                                spec,
                                reviewer_feedback=addendum,
                                previous_output=content,
                            )
                            retry_result = await _synth_fn(
                                spec, _retry_sys, _retry_msgs,
                                model_override=_escalated_model_id,
                            )
                            if retry_result is not None:
                                retry_result.retried = True
                                _gate_evaluate(retry_result, spec)
                                synthesis_result = retry_result
                                content = retry_result.to_markdown()
                                _retry_verdict = await review_artifact(
                                    artifact_text=content or "",
                                    artifact_type=str(args.get("artifact_type") or "report"),
                                    audience=str(args.get("audience") or "internal_peer"),
                                    sources_summary=_sources_summary,
                                    tenant_id=ctx.tenant_id,
                                    industry=(ctx.agent_industry or None),
                                )
                                reviewer_model_used = (
                                    _retry_verdict.reviewer_model
                                    or reviewer_model_used
                                )
                                review_issues_payload = (
                                    _retry_verdict.to_storage_payload()
                                )
                                if _retry_verdict.parse_failed:
                                    review_status = "not_reviewed"
                                elif _retry_verdict.passed:
                                    review_status = "passed"
                                else:
                                    review_status = "failed"
                                # Re-render using the retry content.
                                file_bytes = renderer.render(RenderSpec(
                                    title=title,
                                    content=content,
                                    sections=sections,
                                    branding=branding,
                                    charts=chart_images,
                                    table_data=table_data,
                                    agent_name=ctx.agent_name,
                                    professional_format=not sections,
                                    web_source_metadata=_web_metadata,
                                ))
                        except (SynthesizerError, Exception) as _retry_err:
                            logger.warning(
                                "reviewer_retry_synthesis_failed",
                                error=str(_retry_err)[:200],
                            )

            # Remediation A1 (final step) — merge orphan-sentinel
            # issues into the reviewer payload. Orphan markers are a
            # ``major`` class: they never block delivery (artifact
            # ships with the banner) but they always flip
            # ``review_status`` to ``failed`` so the FE cannot
            # silently serve the damaged output.
            if _orphan_review_issues:
                review_issues_payload = (
                    (review_issues_payload or []) + _orphan_review_issues
                )
                if review_status == "passed":
                    review_status = "failed"

            # Phase A4 — PROV resolution validation.
            # Every [PROV:chunk_id:source_file_id:page] in the final
            # content is verified against Weaviate: chunk exists,
            # source_id matches. Fabricated citations are the worst
            # trust failure in an enterprise tool. Failures get
            # surfaced as ``major`` review issues so the FE renders
            # the banner and flips ``review_status`` to ``failed``.
            # Fail-open on infrastructure outage — a Weaviate blip
            # should never block artifact delivery.
            _prov_resolution_report = None
            if synthesis_used and content:
                try:
                    from cyrenza.tools.artifact_synthesis.provenance import (
                        parse_provenance,
                        validate_prov_markers,
                    )
                    from cyrenza.rag.vector_store import get_vector_store
                    _pmap_for_resolution = parse_provenance(content)
                    if _pmap_for_resolution.records:
                        _vs = await get_vector_store()
                        _prov_resolution_report = await validate_prov_markers(
                            _pmap_for_resolution,
                            tenant_id=ctx.tenant_id,
                            vector_store=_vs,
                        )
                        if (
                            _prov_resolution_report.skipped
                            and _prov_resolution_report.skip_reason
                        ):
                            logger.info(
                                "prov_resolution_skipped",
                                artifact_id=artifact_id,
                                reason=_prov_resolution_report.skip_reason,
                            )
                        elif _prov_resolution_report.has_failures:
                            # Record metrics + promote failures to review issues.
                            try:
                                from cyrenza.observability.metrics import (
                                    record_artifact_prov_resolution_failure,
                                )
                                for _f in _prov_resolution_report.failures:
                                    record_artifact_prov_resolution_failure(
                                        tenant_id=ctx.tenant_id,
                                        reason=_f.reason,
                                    )
                            except Exception:
                                pass
                            logger.warning(
                                "prov_resolution_failed",
                                artifact_id=artifact_id,
                                failure_count=len(
                                    _prov_resolution_report.failures,
                                ),
                                reasons=sorted({
                                    f.reason
                                    for f in _prov_resolution_report.failures
                                }),
                            )
                            # Merge into reviewer payload. Any resolution
                            # failure is ``major`` — a fabricated citation
                            # is never a minor issue. ``review_status``
                            # flips to ``failed`` so the FE banner fires.
                            prov_issues = [
                                {
                                    "severity": "major",
                                    "code": f"prov_{_f.reason}",
                                    "location": f"marker {_f.marker_id}",
                                    "description": _f.detail,
                                    "suggested_fix": (
                                        "Remove the citation or replace "
                                        "it with a marker pointing at a "
                                        "chunk that actually exists in "
                                        "the tenant's corpus."
                                    ),
                                }
                                for _f in _prov_resolution_report.failures
                            ]
                            review_issues_payload = (
                                (review_issues_payload or []) + prov_issues
                            )
                            review_status = "failed"
                except Exception as _prov_val_err:
                    logger.warning(
                        "prov_resolution_exception",
                        error=str(_prov_val_err)[:200],
                    )

            # Store the artifact
            from cyrenza.vault.storage import store_artifact
            storage_path, download_url = await store_artifact(
                artifact_id=artifact_id,
                filename=f"{_slugify(title)}.{fmt}",
                content=file_bytes,
                tenant_id=ctx.tenant_id,
            )

            # Save metadata to DB
            if not ctx.conversation_id:
                return ToolResult.error(
                    "Cannot create artifact without a conversation context",
                    code="validation_error",
                )
            artifact = ArtifactRow(
                id=artifact_id,
                tenant_id=ctx.tenant_id,
                conversation_id=ctx.conversation_id,
                message_id=ctx.message_id,
                title=title,
                format=fmt,
                storage_path=storage_path,
                size_bytes=len(file_bytes),
                download_url=download_url,
                # Phase 1 — synthesis instrumentation. Populated when the
                # synthesis engine produced this artifact; left null for
                # spreadsheets and legacy calls.
                artifact_type=(args.get("artifact_type") if synthesis_used else None),
                audience=(args.get("audience") if synthesis_used else None),
                synthesis_model=(
                    synthesis_result.model_used if synthesis_result else None
                ),
                synthesis_input_tokens=(
                    synthesis_result.input_tokens if synthesis_result else None
                ),
                synthesis_output_tokens=(
                    synthesis_result.output_tokens if synthesis_result else None
                ),
                quality_score=(
                    synthesis_result.quality_score if synthesis_result else None
                ),
                # Tranche 10 10A — reviewer fields. ``review_status``
                # is ``not_reviewed`` when the feature is off; ``passed``
                # / ``failed`` when the reviewer ran.
                review_status=review_status,
                reviewed_at=(
                    datetime.now(timezone.utc)
                    if review_status != "not_reviewed" else None
                ),
                reviewed_by=reviewer_model_used,
                review_issues=review_issues_payload,
                review_retry_count=review_retry_count_value,
            )
            ctx.db.add(artifact)
            await ctx.db.flush()

            # Tranche 10 10B — persist ProvenanceRecords so the FE
            # can deep-link via GET /v1/artifacts/{id}/provenance.
            # Phase A4: per-marker ``resolution_status`` is also stamped
            # here from the validation report computed above.
            # Remediation Phase 3: web records are persisted in the
            # same table with ``source_type='web'`` and the url / title
            # / accessed_at payload in ``provenance_detail`` JSONB.
            try:
                from cyrenza.models import ArtifactProvenanceRow
                from cyrenza.tools.artifact_synthesis.provenance import (
                    SOURCE_TYPE_VAULT, SOURCE_TYPE_WEB, parse_provenance,
                )
                _pmap = parse_provenance(content or "")
                if _pmap.records or _pmap.web_records:
                    try:
                        from cyrenza.observability.metrics import (
                            record_artifact_provenance_records,
                        )
                        record_artifact_provenance_records(
                            tenant_id=ctx.tenant_id,
                            count=_pmap.count,
                        )
                    except Exception:
                        pass
                    # Build a marker_id → resolution_status map from the
                    # A4 validation report. Defaults to ``resolved`` when
                    # the report ran cleanly, ``validation_skipped`` when
                    # it couldn't run. Vault-only: web markers don't go
                    # through Weaviate resolution, so they're stamped
                    # ``validation_skipped`` unconditionally.
                    _resolution_by_marker: dict[str, str] = {}
                    if _prov_resolution_report is not None:
                        if _prov_resolution_report.skipped:
                            _resolution_by_marker = {
                                r.marker_id: "validation_skipped"
                                for r in _pmap.records
                            }
                        else:
                            _resolution_by_marker = {
                                r.marker_id: "resolved"
                                for r in _pmap.records
                            }
                            for _f in _prov_resolution_report.failures:
                                _resolution_by_marker[_f.marker_id] = _f.reason
                    for rec in _pmap.records:
                        ctx.db.add(ArtifactProvenanceRow(
                            artifact_id=artifact_id,
                            tenant_id=ctx.tenant_id,
                            marker_id=rec.marker_id,
                            chunk_id=rec.chunk_id,
                            source_file_id=rec.source_file_id,
                            source_type=SOURCE_TYPE_VAULT,
                            quoted_text=rec.quoted_text or None,
                            page=rec.page or None,
                            line_range=rec.line_range or None,
                            ordinal=rec.ordinal,
                            resolution_status=_resolution_by_marker.get(
                                rec.marker_id, "validation_skipped",
                            ),
                        ))
                    for web_rec in _pmap.web_records:
                        # Phase 3: ``source_file_id`` column gets the
                        # url_hash (it's the web equivalent of a stable
                        # source identifier — same column, different
                        # source_type, so admin queries can still
                        # cluster "rows about source X" uniformly).
                        # The full URL + title + published_at live in
                        # ``provenance_detail`` (populated by a
                        # follow-up once tool-result metadata is
                        # threaded through the engine — Phase 3 stores
                        # the minimum available at render time).
                        # T11.P4 — resolve trust_tier for this
                        # domain using per-tenant overrides
                        # (TenantTrustOverrideRow) with fall-back to
                        # the industry-default map. Fail-open: on
                        # any error the tier defaults to 3
                        # (unclassified) and the row still writes.
                        try:
                            from cyrenza.tools._backends._trust_resolver import (
                                resolve_trust_tier,
                            )
                            _tier = await resolve_trust_tier(
                                web_rec.domain,
                                industry=(ctx.agent_industry or None),
                                tenant_id=ctx.tenant_id,
                                db=ctx.db,
                            )
                        except Exception:
                            _tier = 3
                        # T12.P1 — join against the turn-level tool
                        # results to pick up {url, title, snippet,
                        # published_at} that would otherwise be lost
                        # after parse time. Match by url_hash so the
                        # lookup is O(N) over at most ~20-40 hits
                        # for the whole turn.
                        _url: str | None = None
                        _title: str | None = None
                        _snippet: str | None = None
                        _published_at: str | None = None
                        try:
                            _join_rows = (
                                ctx.tool_results_this_turn.get(
                                    "web_search", []
                                )
                                + ctx.tool_results_this_turn.get(
                                    "web_fetch_url", []
                                )
                            )
                            for _row in _join_rows:
                                if (_row.get("url_hash") or "") == web_rec.url_hash:
                                    _url = _row.get("url") or None
                                    _title = _row.get("title") or None
                                    _snippet = _row.get("snippet") or None
                                    _published_at = _row.get("published_at")
                                    break
                        except Exception as _join_err:
                            logger.debug(
                                "provenance_detail_tool_result_join_failed",
                                error=str(_join_err)[:200],
                            )

                        # Build provenance_detail — always include the
                        # T11.P4 fields; tack on the tool-result join
                        # fields whenever the lookup succeeded.
                        _detail: dict[str, Any] = {
                            "domain": web_rec.domain,
                            "url_hash": web_rec.url_hash,
                            "accessed_at": web_rec.accessed_date,
                            # T11.P4 — persist for the FE / Sources appendix.
                            "trust_tier": _tier,
                        }
                        if _url:
                            _detail["url"] = _url
                        if _title:
                            _detail["title"] = _title
                        if _snippet:
                            _detail["snippet"] = _snippet
                        if _published_at:
                            _detail["published_at"] = _published_at

                        ctx.db.add(ArtifactProvenanceRow(
                            artifact_id=artifact_id,
                            tenant_id=ctx.tenant_id,
                            marker_id=web_rec.marker_id,
                            chunk_id=None,
                            source_file_id=web_rec.url_hash,
                            source_type=SOURCE_TYPE_WEB,
                            quoted_text=None,
                            page=None,
                            line_range=None,
                            ordinal=web_rec.ordinal,
                            resolution_status="validation_skipped",
                            provenance_detail=_detail,
                        ))
                    await ctx.db.flush()
            except Exception as _prov_err:
                logger.debug(
                    "artifact_provenance_persist_failed",
                    error=str(_prov_err)[:200],
                )

            # Fire async preview generation (non-blocking)
            import asyncio
            from cyrenza.tools.artifact_preview import generate_preview
            asyncio.create_task(generate_preview(
                artifact_id, fmt, storage_path, ctx.tenant_id,
            ))

            # Tranche 8 Loop A: auto-index the artifact into the firm-
            # knowledge corpus when the tenant has opted in. The ingest
            # module reads the ``tenant_quotas.firm_knowledge_auto_index``
            # flag itself and no-ops when off.
            #
            # Remediation Phase 6 (B10) — was previously
            # ``asyncio.create_task(_firm_knowledge_ingest_safe(...))``
            # which dropped silently on process restart / task
            # exception. Now a durable row is enqueued;
            # scheduler.runner drains the queue on a 60s tick with
            # retry + DLQ. Artifact delivery is never blocked by a
            # queue-write failure; the enqueue helper swallows + logs.
            try:
                from cyrenza.knowledge.ingest import (
                    ArtifactIngestInput, enqueue_firm_knowledge_ingest,
                )
                _synthesized_text = (
                    synthesis_result.to_markdown()
                    if synthesis_used and synthesis_result is not None
                    else (content or "")
                )
                await enqueue_firm_knowledge_ingest(
                    ArtifactIngestInput(
                        artifact_id=artifact_id,
                        tenant_id=ctx.tenant_id,
                        user_id=ctx.user_id,
                        workspace_id=ctx.workspace_id,
                        agent_id=(ctx.agent_name or "unknown"),
                        title=title,
                        content=_synthesized_text,
                        artifact_type=str(args.get("artifact_type") or "report"),
                        audience=str(args.get("audience") or "internal_peer"),
                        format=fmt,
                        had_user_edits=False,   # first-publish; edits ↑ medium
                        was_rejected=False,
                        conversation_id=ctx.conversation_id,
                    ),
                    db=ctx.db,
                )
            except Exception as _fk_err:
                logger.debug(
                    "firm_knowledge_ingest_enqueue_failed",
                    error=str(_fk_err)[:200],
                )

            _result_payload: dict[str, Any] = {
                "artifact_id": artifact_id,
                "title": title,
                "format": fmt,
                "size_bytes": len(file_bytes),
                "download_url": download_url,
                "filename": f"{_slugify(title)}.{fmt}",
                "synthesis": (
                    {
                        "used": True,
                        "artifact_type": args.get("artifact_type"),
                        "audience": args.get("audience"),
                        "model": synthesis_result.model_used,
                        "quality_score": round(synthesis_result.quality_score, 3),
                        "word_count": synthesis_result.total_words(),
                        "retried": synthesis_result.retried,
                    }
                    if synthesis_used and synthesis_result
                    else {"used": False}
                ),
                # Tranche 10 10A — review surface so the FE renders
                # the issues banner when status='failed'. Always
                # included; status='not_reviewed' when the feature is
                # off / synthesis didn't run.
                "review": {
                    "status": review_status,
                    "reviewed_by": reviewer_model_used,
                    "issues": review_issues_payload or [],
                    "retry_count": review_retry_count_value,
                },
            }
            # T12.P7 — surface the content-driven format suggestion
            # when one fired. The FE shows a one-click re-render
            # banner; null means the caller's format was fine.
            if _format_suggestion is not None:
                _result_payload["format_suggestion"] = (
                    _format_suggestion.as_dict()
                )
            return ToolResult.success(_result_payload)

        except ImportError as e:
            return ToolResult.error(f"Missing dependency for {fmt} generation: {e}")
        except Exception as e:
            logger.error(f"Artifact creation failed: {e}")
            return ToolResult.error(f"Failed to create {fmt} artifact: {e}")


# Note: the pre-Phase-6 helper ``_firm_knowledge_ingest_safe`` used
# to live here. It was the fire-and-forget ``asyncio.create_task``
# target for firm-knowledge ingest and was removed alongside
# Remediation Phase 6 (B10) — see ``cyrenza.knowledge.ingest.
# enqueue_firm_knowledge_ingest`` and
# ``drain_firm_knowledge_ingest_queue`` for the durable replacement.


# Pure helpers (_should_run_synthesis, _slugify, _legacy_split_markdown,
# _restructure_content) and tabular renderers (_create_xlsx,
# _create_csv, _create_json) live in cyrenza.tools._artifact_helpers
# (Remediation Phase 7 partial). Re-exported below for backwards
# compatibility with external callers that historically imported
# them from this module.
from cyrenza.tools._artifact_helpers import (  # noqa: E402,F401
    _create_csv,
    _create_json,
    _create_xlsx,
    _legacy_split_markdown,
    _restructure_content,
    _should_run_synthesis,
    _slugify,
)


def _create_docx(
    title: str,
    content: str,
    sections: list[dict],
    branding: dict | None = None,
    charts: list[dict] | None = None,
    agent_name: str = "",
    professional_format: bool = True,
) -> bytes:
    """Generate a professional DOCX from markdown content.

    Features:
    - Inline markdown: **bold**, *italic*, `code`, [links](url)
    - Headings H1-H4 with brand color
    - Bullet and numbered lists (including nested)
    - Code blocks with monospace font and gray background
    - Professional tables with colored headers and alternating rows
    - Branding: header/footer, primary color on headings, company name
    - Page margins and font control
    - Chart embedding with captions
    - Professional format: cover page, TOC, executive summary, appendices
    """
    import io
    import re
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor, Cm, Emu
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn

    doc = Document()
    brand = branding or {}
    primary_color = None
    if brand.get("primary_color"):
        try:
            h = brand["primary_color"].lstrip("#")
            primary_color = RGBColor(int(h[:2], 16), int(h[2:4], 16), int(h[4:6], 16))
        except (ValueError, IndexError):
            pass

    # ── Page layout ──────────────────────────────────────────────
    section = doc.sections[0]
    section.top_margin = Cm(2.54)
    section.bottom_margin = Cm(2.54)
    section.left_margin = Cm(2.54)
    section.right_margin = Cm(2.54)

    # ── Default font ─────────────────────────────────────────────
    style = doc.styles["Normal"]
    font = style.font
    font.name = brand.get("font_family", "Calibri")
    font.size = Pt(11)
    para_fmt = style.paragraph_format
    para_fmt.space_after = Pt(6)
    para_fmt.line_spacing = 1.15

    # ── Header / Footer ──────────────────────────────────────────
    if brand.get("header_text") or brand.get("company_name"):
        header = section.header
        header_para = header.paragraphs[0] if header.paragraphs else header.add_paragraph()
        header_para.text = brand.get("header_text", brand.get("company_name", ""))
        header_para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        for run in header_para.runs:
            run.font.size = Pt(9)
            run.font.color.rgb = RGBColor(0x99, 0x99, 0x99)

    if brand.get("footer_text"):
        footer = section.footer
        footer_para = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
        footer_para.text = brand["footer_text"]
        footer_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for run in footer_para.runs:
            run.font.size = Pt(9)
            run.font.color.rgb = RGBColor(0x99, 0x99, 0x99)

    # ── Professional format: restructure content ──────────────────
    _use_professional = (
        professional_format
        and not sections
        and content
        and len(content.strip()) > 500
    )
    restructured = _restructure_content(content) if _use_professional else None

    if _use_professional and restructured:
        from docx.oxml import OxmlElement
        from datetime import datetime as _dt

        # ── Cover Page ──────────────────────────────────────────
        for _ in range(8):
            doc.add_paragraph("")
        cover_title = doc.add_heading(title, level=1)
        cover_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for run in cover_title.runs:
            run.font.size = Pt(28)
            if primary_color:
                run.font.color.rgb = primary_color

        # Horizontal rule
        rule_para = doc.add_paragraph()
        rule_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        rule_run = rule_para.add_run("_" * 40)
        rule_run.font.size = Pt(8)
        if primary_color:
            rule_run.font.color.rgb = primary_color
        else:
            rule_run.font.color.rgb = RGBColor(0x99, 0x99, 0x99)

        # Note: agent_name intentionally not rendered on the cover — the firm
        # (branding.company_name) is the author of the deliverable, not the
        # internal agent. agent_name is preserved in ArtifactRow.metadata_.

        company = brand.get("company_name")
        if company:
            company_para = doc.add_paragraph()
            company_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            company_run = company_para.add_run(company)
            company_run.font.size = Pt(12)
            company_run.font.color.rgb = RGBColor(0x99, 0x99, 0x99)

        date_para = doc.add_paragraph()
        date_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        date_run = date_para.add_run(_dt.now().strftime("%B %Y"))
        date_run.font.size = Pt(11)
        date_run.font.color.rgb = RGBColor(0x99, 0x99, 0x99)

        doc.add_page_break()

        # ── Table of Contents ───────────────────────────────────
        toc_heading = doc.add_heading("Table of Contents", level=1)
        if primary_color:
            for run in toc_heading.runs:
                run.font.color.rgb = primary_color

        # TOC field code (Word/LibreOffice populates on open)
        toc_para = doc.add_paragraph()
        run1 = toc_para.add_run()
        fld_begin = OxmlElement("w:fldChar")
        fld_begin.set(qn("w:fldCharType"), "begin")
        run1._r.append(fld_begin)

        run2 = toc_para.add_run()
        instr = OxmlElement("w:instrText")
        instr.set(qn("xml:space"), "preserve")
        instr.text = ' TOC \\o "1-3" \\h \\z \\u '
        run2._r.append(instr)

        run3 = toc_para.add_run()
        fld_end = OxmlElement("w:fldChar")
        fld_end.set(qn("w:fldCharType"), "end")
        run3._r.append(fld_end)

        toc_note = doc.add_paragraph()
        toc_note_run = toc_note.add_run(
            "Right-click and select 'Update Field' to populate the table of contents."
        )
        toc_note_run.italic = True
        toc_note_run.font.size = Pt(9)
        toc_note_run.font.color.rgb = RGBColor(0x99, 0x99, 0x99)

        doc.add_page_break()

        # ── Executive Summary ───────────────────────────────────
        if restructured["executive_summary"]:
            es_heading = doc.add_heading("Executive Summary", level=1)
            if primary_color:
                for run in es_heading.runs:
                    run.font.color.rgb = primary_color
            # Will be rendered by the inline parser below
    else:
        # ── Simple title (non-professional or short content) ────
        title_para = doc.add_heading(title, level=1)
        title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for run in title_para.runs:
            run.font.size = Pt(22)
            if primary_color:
                run.font.color.rgb = primary_color

    # ── Inline markdown parser ───────────────────────────────────
    # Parses: **bold**, *italic*, ***bold-italic***, `code`, [text](url)
    _INLINE_RE = re.compile(
        r'(\*\*\*(.+?)\*\*\*)'     # ***bold-italic***
        r'|(\*\*(.+?)\*\*)'         # **bold**
        r'|(\*(.+?)\*)'             # *italic*
        r'|(`(.+?)`)'               # `code`
        r'|(\[([^\]]+)\]\(([^)]+)\))'  # [text](url)
    )

    def _add_inline_runs(paragraph, text: str) -> None:
        """Parse inline markdown and add formatted runs to a paragraph."""
        last_end = 0
        for m in _INLINE_RE.finditer(text):
            # Add plain text before this match
            if m.start() > last_end:
                run = paragraph.add_run(text[last_end:m.start()])
                run.font.name = brand.get("font_family", "Calibri")
                run.font.size = Pt(11)

            if m.group(2):  # ***bold-italic***
                run = paragraph.add_run(m.group(2))
                run.bold = True
                run.italic = True
            elif m.group(4):  # **bold**
                run = paragraph.add_run(m.group(4))
                run.bold = True
            elif m.group(6):  # *italic*
                run = paragraph.add_run(m.group(6))
                run.italic = True
            elif m.group(8):  # `code`
                run = paragraph.add_run(m.group(8))
                run.font.name = "Courier New"
                run.font.size = Pt(10)
                # Gray background via XML shading
                shading = run._element.get_or_add_rPr()
                shd = shading.makeelement(qn("w:shd"), {
                    qn("w:val"): "clear",
                    qn("w:color"): "auto",
                    qn("w:fill"): "f0f0f0",
                })
                shading.append(shd)
            elif m.group(10):  # [text](url)
                link_text = m.group(10)
                run = paragraph.add_run(link_text)
                run.font.color.rgb = RGBColor(0x1a, 0x73, 0xe8)
                run.underline = True
            else:
                continue
            run.font.name = brand.get("font_family", "Calibri")
            if not m.group(8):  # Don't override code font
                run.font.size = Pt(11)
            last_end = m.end()

        # Add remaining text
        if last_end < len(text):
            run = paragraph.add_run(text[last_end:])
            run.font.name = brand.get("font_family", "Calibri")
            run.font.size = Pt(11)

    def _add_heading(text: str, level: int) -> None:
        """Add a heading with optional brand color."""
        heading = doc.add_heading(text, level=level)
        if primary_color:
            for run in heading.runs:
                run.font.color.rgb = primary_color

    def _add_table(table_lines: list[list[str]]) -> None:
        """Add a professionally styled table."""
        from docx.oxml import OxmlElement
        num_cols = max(len(row) for row in table_lines)
        table = doc.add_table(rows=len(table_lines), cols=num_cols)
        table.style = "Table Grid"
        # Set autofit
        table.autofit = True

        header_bg = brand.get("primary_color", "1a73e8").lstrip("#")

        for r_idx, row_data in enumerate(table_lines):
            row = table.rows[r_idx]
            for c_idx, cell_val in enumerate(row_data[:num_cols]):
                cell = row.cells[c_idx]
                cell.text = ""
                para = cell.paragraphs[0]

                if r_idx == 0:
                    # Header row: bold white text on brand color
                    run = para.add_run(cell_val)
                    run.bold = True
                    run.font.size = Pt(10)
                    run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
                    # Cell background
                    tc_pr = cell._tc.get_or_add_tcPr()
                    shading = OxmlElement("w:shd")
                    shading.set(qn("w:val"), "clear")
                    shading.set(qn("w:color"), "auto")
                    shading.set(qn("w:fill"), header_bg)
                    tc_pr.append(shading)
                else:
                    _add_inline_runs(para, cell_val)
                    # Alternating row shading
                    if r_idx % 2 == 0:
                        tc_pr = cell._tc.get_or_add_tcPr()
                        shading = OxmlElement("w:shd")
                        shading.set(qn("w:val"), "clear")
                        shading.set(qn("w:color"), "auto")
                        shading.set(qn("w:fill"), "f0f4ff")
                        tc_pr.append(shading)

        doc.add_paragraph("")

    # ── Helper: render a block of markdown lines ──────────────────
    def _render_markdown_block(block_text: str) -> None:
        """Render a markdown text block into the document."""
        block_lines = block_text.split("\n")
        bi = 0
        _in_code = False
        _code_buf: list[str] = []
        while bi < len(block_lines):
            raw = block_lines[bi]
            stripped = raw.strip()
            if stripped.startswith("```"):
                if _in_code:
                    code_text = "\n".join(_code_buf)
                    para = doc.add_paragraph()
                    run = para.add_run(code_text)
                    run.font.name = "Courier New"
                    run.font.size = Pt(9)
                    run.font.color.rgb = RGBColor(0x33, 0x33, 0x33)
                    pPr = para._p.get_or_add_pPr()
                    shd = pPr.makeelement(qn("w:shd"), {
                        qn("w:val"): "clear", qn("w:color"): "auto", qn("w:fill"): "f5f5f5",
                    })
                    pPr.append(shd)
                    para.paragraph_format.left_indent = Cm(0.5)
                    para.paragraph_format.space_before = Pt(6)
                    para.paragraph_format.space_after = Pt(6)
                    _code_buf = []
                    _in_code = False
                else:
                    _in_code = True
                bi += 1
                continue
            if _in_code:
                _code_buf.append(raw)
                bi += 1
                continue
            if stripped.startswith("|") and "|" in stripped[1:]:
                table_lines_buf = []
                while bi < len(block_lines) and block_lines[bi].strip().startswith("|"):
                    line = block_lines[bi].strip()
                    if not all(c in "|-: " for c in line):
                        cells = [c.strip() for c in line.strip("|").split("|")]
                        table_lines_buf.append(cells)
                    bi += 1
                if table_lines_buf:
                    _add_table(table_lines_buf)
                continue
            if stripped.startswith("#### "):
                _add_heading(stripped[5:], 4)
            elif stripped.startswith("### "):
                _add_heading(stripped[4:], 3)
            elif stripped.startswith("## "):
                _add_heading(stripped[3:], 2)
            elif stripped.startswith("# "):
                _add_heading(stripped[2:], 1)
            elif re.match(r'^\d+[\.\)]\s', stripped):
                text = re.sub(r'^\d+[\.\)]\s*', '', stripped)
                para = doc.add_paragraph(style="List Number")
                _add_inline_runs(para, text)
            elif stripped.startswith("- ") or stripped.startswith("* "):
                para = doc.add_paragraph(style="List Bullet")
                _add_inline_runs(para, stripped[2:])
            elif stripped in ("---", "***", "___"):
                doc.add_paragraph("_" * 60)
            elif not stripped:
                pass
            else:
                para = doc.add_paragraph()
                _add_inline_runs(para, stripped)
            bi += 1

    # ── Parse content ────────────────────────────────────────────
    if _use_professional and restructured:
        # Render executive summary content
        if restructured["executive_summary"]:
            _render_markdown_block(restructured["executive_summary"])
            doc.add_page_break()

        # Render main sections with page breaks before H1
        for si, sec in enumerate(restructured["sections"]):
            if sec["title"]:
                if sec["level"] == 1 and si > 0:
                    doc.add_page_break()
                _add_heading(sec["title"], sec["level"])
            if sec["content"]:
                _render_markdown_block(sec["content"])

        # Render appendices
        if restructured["appendix_sections"]:
            doc.add_page_break()
            _add_heading("Appendices", 1)
            for app in restructured["appendix_sections"]:
                _add_heading(app["title"], 2)
                if app["content"]:
                    _render_markdown_block(app["content"])
    elif sections:
        for sec in sections:
            _add_heading(sec.get("title", ""), 1)
            if sec.get("content"):
                para = doc.add_paragraph()
                _add_inline_runs(para, sec["content"])
    elif content:
        lines = content.split("\n")
        i = 0
        in_code_block = False
        code_lines: list[str] = []

        while i < len(lines):
            raw = lines[i]
            stripped = raw.strip()

            # Code fence toggle
            if stripped.startswith("```"):
                if in_code_block:
                    # End code block — render accumulated code
                    code_text = "\n".join(code_lines)
                    para = doc.add_paragraph()
                    run = para.add_run(code_text)
                    run.font.name = "Courier New"
                    run.font.size = Pt(9)
                    run.font.color.rgb = RGBColor(0x33, 0x33, 0x33)
                    # Gray background on paragraph
                    pPr = para._p.get_or_add_pPr()
                    shd = pPr.makeelement(qn("w:shd"), {
                        qn("w:val"): "clear",
                        qn("w:color"): "auto",
                        qn("w:fill"): "f5f5f5",
                    })
                    pPr.append(shd)
                    para.paragraph_format.left_indent = Cm(0.5)
                    para.paragraph_format.space_before = Pt(6)
                    para.paragraph_format.space_after = Pt(6)
                    code_lines = []
                    in_code_block = False
                else:
                    in_code_block = True
                i += 1
                continue

            if in_code_block:
                code_lines.append(raw)
                i += 1
                continue

            # Markdown table
            if stripped.startswith("|") and "|" in stripped[1:]:
                table_lines = []
                while i < len(lines) and lines[i].strip().startswith("|"):
                    line = lines[i].strip()
                    if not all(c in "|-: " for c in line):
                        cells = [c.strip() for c in line.strip("|").split("|")]
                        table_lines.append(cells)
                    i += 1
                if table_lines:
                    _add_table(table_lines)
                continue

            # Headings
            if stripped.startswith("#### "):
                _add_heading(stripped[5:], 4)
            elif stripped.startswith("### "):
                _add_heading(stripped[4:], 3)
            elif stripped.startswith("## "):
                _add_heading(stripped[3:], 2)
            elif stripped.startswith("# "):
                _add_heading(stripped[2:], 1)
            # Numbered lists (1. or 1) or a. patterns)
            elif re.match(r'^\d+[\.\)]\s', stripped):
                text = re.sub(r'^\d+[\.\)]\s*', '', stripped)
                para = doc.add_paragraph(style="List Number")
                _add_inline_runs(para, text)
            # Bullet lists
            elif stripped.startswith("- ") or stripped.startswith("* "):
                para = doc.add_paragraph(style="List Bullet")
                _add_inline_runs(para, stripped[2:])
            # Horizontal rule
            elif stripped in ("---", "***", "___"):
                doc.add_paragraph("_" * 60)
            # Empty line
            elif not stripped:
                pass  # Paragraph spacing handles this
            # Regular paragraph
            else:
                para = doc.add_paragraph()
                _add_inline_runs(para, stripped)

            i += 1

    # Embed charts at end of document
    if charts:
        doc.add_paragraph()
        for chart in charts:
            try:
                from docx.shared import Inches as _Inches
                chart_stream = io.BytesIO(chart["bytes"])
                doc.add_picture(chart_stream, width=_Inches(6))
                if chart.get("caption"):
                    cap_para = doc.add_paragraph(chart["caption"])
                    cap_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    for run in cap_para.runs:
                        run.italic = True
                        run.font.size = Pt(9)
            except Exception as _ce:
                logger.warning("docx_chart_embed_failed", error=str(_ce)[:100])

    # ── Document metadata ──────────────────────────────────────────
    from datetime import datetime as _dt_meta
    core = doc.core_properties
    core.title = title
    core.subject = title
    core.author = brand.get("company_name") or "Cyrenza"
    core.created = _dt_meta.now()

    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def _create_pdf(
    title: str,
    content: str,
    sections: list[dict],
    branding: dict | None = None,
    charts: list[dict] | None = None,
    agent_name: str = "",
    professional_format: bool = True,
) -> bytes:
    """Generate a professional PDF with full markdown support.

    Features:
    - Inline markdown: **bold**, *italic*, `code`, [links](url)
    - Headings H1-H4 with brand color
    - Bullet and numbered lists
    - Code blocks with monospace font and gray background
    - Professional tables with colored headers and alternating rows
    - Branding: title color, company name subtitle
    - Chart embedding with captions
    - Professional format: cover page, TOC, executive summary, appendices
    """
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.units import inch
    from reportlab.lib.colors import HexColor, white, lightgrey, Color
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Preformatted,
    )
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    import re as _re

    brand = branding or {}
    primary_hex = brand.get("primary_color", "#1a1a2e")
    try:
        primary_color = HexColor(primary_hex)
    except Exception:
        primary_color = HexColor("#1a1a2e")

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=letter,
        topMargin=1 * inch, bottomMargin=0.75 * inch,
        leftMargin=0.75 * inch, rightMargin=0.75 * inch,
        title=title,
        author=brand.get("company_name") or "Cyrenza",
        subject=title,
    )
    styles = getSampleStyleSheet()

    # Custom styles with brand color
    styles.add(ParagraphStyle(
        "H1Brand", parent=styles["Heading1"],
        textColor=primary_color, fontSize=18, spaceAfter=8, spaceBefore=16,
        fontName="Helvetica-Bold",
    ))
    styles.add(ParagraphStyle(
        "H2Brand", parent=styles["Heading2"],
        textColor=primary_color, fontSize=15, spaceAfter=6, spaceBefore=12,
        fontName="Helvetica-Bold",
    ))
    styles.add(ParagraphStyle(
        "H3Brand", parent=styles["Heading3"],
        fontSize=12, spaceAfter=4, spaceBefore=10,
        fontName="Helvetica-Bold",
    ))
    styles.add(ParagraphStyle(
        "H4Brand", parent=styles["Heading4"],
        fontSize=11, spaceAfter=4, spaceBefore=8,
        fontName="Helvetica-Bold",
    ))
    styles.add(ParagraphStyle(
        "BulletItem", parent=styles["Normal"],
        leftIndent=24, bulletIndent=12, spaceBefore=2, spaceAfter=2,
        fontSize=10,
    ))
    styles.add(ParagraphStyle(
        "NumberItem", parent=styles["Normal"],
        leftIndent=24, bulletIndent=12, spaceBefore=2, spaceAfter=2,
        fontSize=10,
    ))
    styles.add(ParagraphStyle(
        "CodeBlock", parent=styles["Normal"],
        fontName="Courier", fontSize=8.5, leading=12,
        leftIndent=12, rightIndent=12, spaceBefore=6, spaceAfter=6,
        backColor=Color(0.96, 0.96, 0.96),
        borderColor=Color(0.85, 0.85, 0.85), borderWidth=0.5,
        borderPadding=8, textColor=HexColor("#333333"),
    ))
    # Body text
    styles["Normal"].fontSize = 10
    styles["Normal"].leading = 14
    styles["Normal"].spaceAfter = 4

    def _escape_html(text: str) -> str:
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")

    story = []

    _use_professional_pdf = (
        professional_format
        and not sections
        and content
        and len(content.strip()) > 500
    )
    restructured_pdf = _restructure_content(content) if _use_professional_pdf else None

    if _use_professional_pdf and restructured_pdf:
        from reportlab.platypus import PageBreak
        from reportlab.platypus.flowables import HRFlowable as _HRF
        from datetime import datetime as _dt_pdf
        import re as _re_toc

        # ── Cover Page ──────────────────────────────────────────
        story.append(Spacer(1, 2.5 * inch))
        cover_title_style = ParagraphStyle(
            "CoverTitle", parent=styles["Title"],
            textColor=primary_color, fontSize=28, alignment=1, spaceAfter=12,
        )
        story.append(Paragraph(_escape_html(title), cover_title_style))
        story.append(Spacer(1, 8))
        story.append(_HRF(width="60%", thickness=2, color=primary_color))
        story.append(Spacer(1, 16))

        # Note: agent_name intentionally not rendered on the cover — the firm
        # (branding.company_name) is the author of the deliverable, not the
        # internal agent. agent_name is preserved in ArtifactRow.metadata_.

        if brand.get("company_name"):
            company_style = ParagraphStyle(
                "CoverCompany", parent=styles["Normal"],
                textColor=HexColor("#999999"), fontSize=12, alignment=1,
            )
            story.append(Paragraph(_escape_html(brand["company_name"]), company_style))

        date_style = ParagraphStyle(
            "CoverDate", parent=styles["Normal"],
            textColor=HexColor("#999999"), fontSize=11, alignment=1, spaceBefore=8,
        )
        story.append(Paragraph(_dt_pdf.now().strftime("%B %Y"), date_style))
        story.append(PageBreak())

        # ── Table of Contents (static) ──────────────────────────
        headings_for_toc = _re_toc.findall(r"^(#{1,3})\s+(.+)$", content, _re_toc.MULTILINE)
        if len(headings_for_toc) >= 3:
            story.append(Paragraph("Table of Contents", styles["H1Brand"]))
            story.append(Spacer(1, 0.1 * inch))
            for hashes, heading_text in headings_for_toc:
                level = len(hashes)
                indent = (level - 1) * 18
                toc_style = ParagraphStyle(
                    f"TOC{level}", parent=styles["Normal"],
                    leftIndent=indent, fontSize=10,
                    textColor=HexColor("#333333"), spaceBefore=2, spaceAfter=2,
                )
                story.append(Paragraph(_escape_html(heading_text), toc_style))
            story.append(PageBreak())

        # ── Executive Summary ───────────────────────────────────
        if restructured_pdf["executive_summary"]:
            story.append(Paragraph("Executive Summary", styles["H1Brand"]))
            story.append(Spacer(1, 0.1 * inch))
            _parse_content_to_story(restructured_pdf["executive_summary"])
            story.append(PageBreak())
    else:
        # ── Simple title (non-professional or short content) ────
        title_style = ParagraphStyle(
            "DocTitle", parent=styles["Title"],
            textColor=primary_color, fontSize=22, spaceAfter=4,
        )
        story.append(Paragraph(_escape_html(title), title_style))

        if brand.get("company_name"):
            sub_style = ParagraphStyle(
                "Subtitle", parent=styles["Normal"],
                textColor=HexColor("#666666"), fontSize=11, spaceAfter=4,
                alignment=1,
            )
            story.append(Paragraph(_escape_html(brand["company_name"]), sub_style))
        story.append(Spacer(1, 0.25 * inch))

    def _inline_md(text: str) -> str:
        """Convert inline markdown to reportlab XML tags."""
        escaped = _escape_html(text)
        # Bold-italic ***text***
        escaped = _re.sub(r'\*\*\*(.+?)\*\*\*', r'<b><i>\1</i></b>', escaped)
        # Bold **text**
        escaped = _re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', escaped)
        # Italic *text*
        escaped = _re.sub(r'\*(.+?)\*', r'<i>\1</i>', escaped)
        # Inline code `text`
        escaped = _re.sub(r'`(.+?)`', r'<font face="Courier" size="9" color="#333333">\1</font>', escaped)
        # Links [text](url) — render as colored underlined text
        escaped = _re.sub(
            r'\[([^\]]+)\]\([^)]+\)',
            r'<u><font color="#1a73e8">\1</font></u>',
            escaped,
        )
        return escaped

    _num_counter = [0]  # mutable counter for numbered lists

    def _parse_content_to_story(text: str) -> None:
        lines = text.split("\n")
        i = 0
        in_code_block = False
        code_lines: list[str] = []

        while i < len(lines):
            stripped = lines[i].strip()

            # Code fence toggle
            if stripped.startswith("```"):
                if in_code_block:
                    code_text = "\n".join(code_lines)
                    story.append(Preformatted(code_text, styles["CodeBlock"]))
                    code_lines = []
                    in_code_block = False
                else:
                    in_code_block = True
                i += 1
                continue

            if in_code_block:
                code_lines.append(lines[i])  # preserve indentation
                i += 1
                continue

            # Markdown table
            if stripped.startswith("|") and "|" in stripped[1:]:
                table_lines = []
                while i < len(lines) and lines[i].strip().startswith("|"):
                    line = lines[i].strip()
                    if not all(c in "|-: " for c in line):
                        cells = [_inline_md(cell.strip()) for cell in line.strip("|").split("|")]
                        table_lines.append(cells)
                    i += 1

                if table_lines:
                    num_cols = max(len(row) for row in table_lines)
                    for row in table_lines:
                        while len(row) < num_cols:
                            row.append("")
                    # Wrap cells in Paragraph for inline markdown rendering
                    cell_style = ParagraphStyle("Cell", parent=styles["Normal"], fontSize=9, leading=11)
                    header_cell_style = ParagraphStyle(
                        "HeaderCell", parent=cell_style,
                        textColor=white, fontName="Helvetica-Bold",
                    )
                    para_table = []
                    for r_idx, row in enumerate(table_lines):
                        s = header_cell_style if r_idx == 0 else cell_style
                        para_table.append([Paragraph(c, s) for c in row])

                    table = Table(para_table, repeatRows=1)
                    style_cmds = [
                        ("BACKGROUND", (0, 0), (-1, 0), primary_color),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("GRID", (0, 0), (-1, -1), 0.5, lightgrey),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("TOPPADDING", (0, 0), (-1, -1), 5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                        ("LEFTPADDING", (0, 0), (-1, -1), 6),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ]
                    for row_idx in range(1, len(table_lines)):
                        if row_idx % 2 == 0:
                            style_cmds.append(
                                ("BACKGROUND", (0, row_idx), (-1, row_idx), HexColor("#f0f4ff"))
                            )
                    table.setStyle(TableStyle(style_cmds))
                    story.append(table)
                    story.append(Spacer(1, 0.15 * inch))
                continue

            # Headings (check longest prefix first)
            if stripped.startswith("#### "):
                story.append(Paragraph(_inline_md(stripped[5:]), styles["H4Brand"]))
            elif stripped.startswith("### "):
                story.append(Paragraph(_inline_md(stripped[4:]), styles["H3Brand"]))
            elif stripped.startswith("## "):
                story.append(Paragraph(_inline_md(stripped[3:]), styles["H2Brand"]))
            elif stripped.startswith("# "):
                story.append(Paragraph(_inline_md(stripped[2:]), styles["H1Brand"]))
            # Numbered lists
            elif _re.match(r'^\d+[\.\)]\s', stripped):
                _num_counter[0] += 1
                text = _re.sub(r'^\d+[\.\)]\s*', '', stripped)
                story.append(Paragraph(
                    f"{_num_counter[0]}.&nbsp;&nbsp;{_inline_md(text)}",
                    styles["NumberItem"],
                ))
            # Bullet lists
            elif stripped.startswith("- ") or stripped.startswith("* "):
                _num_counter[0] = 0
                story.append(Paragraph(
                    f"\u2022&nbsp;&nbsp;{_inline_md(stripped[2:])}",
                    styles["BulletItem"],
                ))
            # Horizontal rule
            elif stripped in ("---", "***", "___"):
                from reportlab.platypus.flowables import HRFlowable
                story.append(Spacer(1, 4))
                story.append(HRFlowable(width="100%", thickness=0.5, color=lightgrey))
                story.append(Spacer(1, 4))
            # Empty line
            elif not stripped:
                _num_counter[0] = 0
                story.append(Spacer(1, 0.04 * inch))
            # Regular paragraph with inline markdown
            else:
                _num_counter[0] = 0
                story.append(Paragraph(_inline_md(stripped), styles["Normal"]))

            i += 1

    if _use_professional_pdf and restructured_pdf:
        from reportlab.platypus import PageBreak as _PB
        # Main sections with page breaks before H1
        for si, sec in enumerate(restructured_pdf["sections"]):
            if sec["title"]:
                if sec["level"] == 1 and si > 0:
                    story.append(_PB())
                style_key = f"H{sec['level']}Brand" if sec["level"] <= 4 else "H4Brand"
                story.append(Paragraph(_escape_html(sec["title"]), styles[style_key]))
                story.append(Spacer(1, 0.1 * inch))
            if sec["content"]:
                _parse_content_to_story(sec["content"])

        # Appendices
        if restructured_pdf["appendix_sections"]:
            story.append(_PB())
            story.append(Paragraph("Appendices", styles["H1Brand"]))
            story.append(Spacer(1, 0.1 * inch))
            for app in restructured_pdf["appendix_sections"]:
                story.append(Paragraph(_escape_html(app["title"]), styles["H2Brand"]))
                if app["content"]:
                    _parse_content_to_story(app["content"])
    elif sections:
        for section in sections:
            story.append(Paragraph(_escape_html(section.get("title", "")), styles["H1Brand"]))
            story.append(Spacer(1, 0.1 * inch))
            section_content = section.get("content", "")
            if section_content:
                _parse_content_to_story(section_content)
    elif content:
        _parse_content_to_story(content)

    # Embed charts at end of document
    if charts:
        from reportlab.platypus import Image
        story.append(Spacer(1, 0.3 * inch))
        for chart in charts:
            try:
                img_stream = io.BytesIO(chart["bytes"])
                img = Image(img_stream, width=6 * inch, height=3.75 * inch, kind="proportional")
                story.append(img)
                if chart.get("caption"):
                    cap_style = ParagraphStyle(
                        "ChartCaption", parent=styles["Normal"],
                        alignment=1, fontSize=9, textColor=HexColor("#666666"),
                        spaceAfter=12, fontName="Helvetica-Oblique",
                    )
                    story.append(Paragraph(_escape_html(chart["caption"]), cap_style))
                story.append(Spacer(1, 0.15 * inch))
            except Exception as _ce:
                logger.warning("pdf_chart_embed_failed", error=str(_ce)[:100])

    doc.build(story)
    return buffer.getvalue()


def _create_pptx(
    title: str,
    content: str,
    sections: list[dict],
    branding: dict | None = None,
    charts: list[dict] | None = None,
    agent_name: str = "",
    professional_format: bool = True,
    web_source_metadata: dict[str, dict] | None = None,
) -> bytes:
    """Generate a presentation-grade PPTX deck.

    T12.P3 additions: provenance markers in the section bodies are
    substituted inline to their short refs (``[V1]`` / ``[W1]`` /
    ``[F1]``) and dedicated slides are emitted at the end of the
    deck for structured appendix data:

      * ``add_key_facts_slide`` when the content carries any
        ``[FACT:...]`` markers (T11.P5 grammar)
      * ``add_sources_slide`` when the content carries vault or
        web citations — two-column layout with vault on the left
        and web on the right so provenance scans quickly
      * ``add_closing_slide`` when a ``Recommendations`` section is
        present and carries bullet-shaped content

    Inputs:
      * ``sections``: when present (typical — comes from the Phase 1
        synthesis engine), each entry is ``{title, content, notes?}``.
      * ``content``: legacy fallback — a single markdown blob. We split it
        into slides on level-2 headings when no ``sections`` list was
        supplied.
      * ``charts``: list of ``{bytes, caption}`` dicts to embed after the
        main content.
      * ``web_source_metadata`` (T12.P1) — url_hash → {url, title,
        snippet, published_at} lookup, threaded into the Sources slide
        so Web rows show ``domain — title (published_at)`` when the
        join hits.

    Returns: raw .pptx bytes.
    """
    from cyrenza.tools.pptx_builder import PPTXBuilder
    from cyrenza.tools.artifact_synthesis.provenance import (
        parse_provenance,
        replace_markers,
    )

    brand = dict(branding or {})
    # Ensure the footer carries a company name even when only header_text was
    # configured — PPTXBuilder reads company_name first.
    if not brand.get("company_name") and brand.get("header_text"):
        brand["company_name"] = brand["header_text"]

    builder = PPTXBuilder(brand)
    builder.add_cover(title, agent_name=agent_name)

    # T12.P3 — parse provenance from the canonical flattened content
    # once. pmap serves two purposes: (1) substitution keys for each
    # section's inline markers, (2) structured data for the dedicated
    # Key Facts / Sources slides appended at the end of the deck.
    pmap = parse_provenance(content or "")
    has_any_marker = bool(
        pmap.records or pmap.web_records or pmap.fact_records
    )

    def _short(rec) -> str:
        return f"[{rec.short_ref()}]"

    def _substitute(body: str) -> str:
        """Replace markers in a section body with their short refs.
        Missing markers fall back to the orphan sentinel like every
        other render path."""
        if not body or not has_any_marker:
            return body
        return replace_markers(
            body, pmap,
            formatter=_short,
            web_formatter=_short,
            fact_formatter=_short,
            render_format="pptx",
        )

    if sections:
        headings = [
            str(s.get("title") or "") for s in sections if s.get("title")
        ]
        if headings:
            builder.add_toc(headings)
        for i, s in enumerate(sections, start=1):
            heading = str(s.get("title") or f"Section {i}")
            body = _substitute(str(s.get("content") or ""))
            notes = str(s.get("notes") or "")
            builder.add_section_divider(heading, i)
            builder.add_content_slide(heading, body, notes=notes)
    else:
        # Legacy path: split markdown by level-2 headings.
        blocks = _legacy_split_markdown(content)
        for i, (heading, body) in enumerate(blocks, start=1):
            builder.add_section_divider(heading, i)
            builder.add_content_slide(heading, _substitute(body))

    for ch in (charts or []):
        raw = ch.get("bytes")
        if not raw:
            continue
        caption = str(ch.get("caption") or "")
        builder.add_chart_slide(caption or "Chart", raw, caption=caption)

    # --- T12.P3 structured appendix slides -----------------------------
    if pmap.fact_records:
        fact_lines = [
            f"[{rec.short_ref()}] {rec.source_id} "
            f"({rec.kind.replace('_', ' ')})"
            for rec in pmap.fact_records
        ]
        builder.add_key_facts_slide(fact_lines)

    if pmap.records or pmap.web_records:
        vault_lines = [
            f"[{rec.short_ref()}] source_file_id={rec.source_file_id}, "
            f"chunk_id={rec.chunk_id}, page={rec.page}"
            for rec in pmap.records
        ]
        web_lines: list[str] = []
        if pmap.web_records:
            # Mirror the trust-tier badging from the text renderer so
            # the deck matches the DOCX/PDF Web Sources appendix.
            from cyrenza.tools._backends._trust import (
                TIER_PRIMARY,
                TIER_SECONDARY,
                TIER_UNTRUSTED,
            )

            def _badge(tier: int) -> str:
                if tier == TIER_PRIMARY:
                    return " — primary source"
                if tier == TIER_SECONDARY:
                    return " — secondary source"
                if tier == TIER_UNTRUSTED:
                    return " — UNTRUSTED"
                return ""

            _meta = web_source_metadata or {}
            for rec in pmap.web_records:
                _hit = _meta.get(rec.url_hash) or {}
                _title = (_hit.get("title") or "").strip()
                _pub = (_hit.get("published_at") or "").strip()
                if _title:
                    date_part = (
                        f"({_pub})" if _pub
                        else f"(accessed {rec.accessed_date})"
                    )
                    web_lines.append(
                        f"[{rec.short_ref()}] {rec.domain} — {_title} "
                        f"{date_part}{_badge(rec.trust_tier)}"
                    )
                else:
                    web_lines.append(
                        f"[{rec.short_ref()}] {rec.domain} "
                        f"(accessed {rec.accessed_date})"
                        f"{_badge(rec.trust_tier)}"
                    )

        builder.add_sources_slide(vault_lines, web_lines)

    return builder.to_bytes()


# _legacy_split_markdown moved to cyrenza.tools._artifact_helpers;
# re-exported at the top of this file. The PPTX renderer below uses
# it via its module-level symbol so the relocation is transparent.


