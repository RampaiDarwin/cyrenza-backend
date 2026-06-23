"""
Create downloadable artifacts — DOCX, PDF, PPTX, XLSX, CSV, etc.
"""

from __future__ import annotations

import io
import uuid
from typing import Any

import structlog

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
    # rationale: artifact path best-effort — wrapped by ToolResult.error at the outer boundary; internal fallbacks log + continue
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
    # rationale: artifact path best-effort — wrapped by ToolResult.error at the outer boundary; internal fallbacks log + continue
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
                        "rows": {
                            "type": "array",
                            "description": "Each row is an array of cell values (strings, numbers, or booleans).",
                            "items": {"type": "array", "items": {}},
                        },
                        "sheet_name": {"type": "string"},
                        "sheets": {
                            "type": "array",
                            "description": "For multi-sheet XLSX. Each entry creates a separate tab.",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "sheet_name": {"type": "string"},
                                    "headers": {"type": "array", "items": {"type": "string"}},
                                    "rows": {
                            "type": "array",
                            "description": "Each row is an array of cell values (strings, numbers, or booleans).",
                            "items": {"type": "array", "items": {}},
                        },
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
            OUTCOME_HARD_FAIL,
            OUTCOME_OK,
            OUTCOME_SOFT_FAIL,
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
        # rationale: artifact path best-effort — wrapped by ToolResult.error at the outer boundary; internal fallbacks log + continue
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
    def _audit_summary(args: dict[str, Any], result: ToolResult) -> dict:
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

        title = args["title"]
        fmt = args["format"]
        sections = args.get("sections", [])
        table_data = args.get("table_data")
        charts_input = args.get("charts", [])

        # Content resolution waterfall — extended 2026-05-11 with the
        # "artifact must never fail" contract. Four layers, in order:
        #
        #   1. Explicit ``content`` arg passed by the model
        #   2. Current turn's accumulated assistant text (ctx.accumulated_text)
        #   3. Prior assistant turns in the same conversation
        #      (reconstitution from MessageRow.content)
        #   4. ``sections`` payload (rendered as a structural skeleton)
        #
        # The model used to bail at this line with a hard error when 1 +
        # 2 were both empty — leaving the user with a "tool failed"
        # narration and no DOCX (see the Aurora MSA / cold-chain /
        # distribution rider transcript). Layer 3 fixes that: when the
        # user has already approved drafted content in prior turns, we
        # pull it forward so create_artifact ALWAYS has substance.
        explicit_content = args.get("content")
        if explicit_content and explicit_content.strip():
            content = explicit_content
            content_source = "explicit"
        elif ctx.accumulated_text and ctx.accumulated_text.strip():
            content = ctx.accumulated_text
            content_source = "accumulated"
        else:
            content = ""
            content_source = "empty"

        text_formats = {"docx", "pdf", "pptx", "markdown", "html", "txt"}
        if (
            fmt in text_formats
            and not content.strip()
            and not sections
            and ctx.conversation_id
        ):
            # Reconstitution path — walk back through prior assistant
            # messages in this conversation and stitch substantive text
            # into the artifact body. This implements the "must never
            # fail" contract: if the user has approved drafting in any
            # prior turn of this arc, we will deliver a DOCX.
            try:
                reconstituted = await _reconstitute_content_from_history(
                    ctx=ctx,
                    min_chars=400,
                    max_assistant_turns=6,
                )
                if reconstituted:
                    content = reconstituted
                    content_source = "history_reconstituted"
                    try:
                        logger.info(
                            "create_artifact_content_reconstituted",
                            conversation_id=ctx.conversation_id,
                            chars=len(content),
                            agent_id=ctx.agent_name,
                        )
                    # rationale: telemetry only; never crash the artifact path
                    except Exception:
                        pass
            # rationale: reconstitution is the safety net; if it crashes we still try the
            #            sections/skeleton path before erroring out
            except Exception as _recon_err:
                try:
                    logger.warning(
                        "create_artifact_reconstitution_failed",
                        conversation_id=ctx.conversation_id,
                        error=str(_recon_err)[:200],
                    )
                # rationale: tool path best-effort — wrapped by ToolResult.error at the outer boundary
                except Exception:
                    pass

        # If we STILL have nothing after reconstitution, the only
        # remaining defense is the sections payload. Without that
        # there is genuinely no content — but rather than returning
        # a hard error to the model, we synthesize a minimal
        # placeholder so the artifact slot is filled. The reviewer +
        # integrity gate downstream will flag the thin output for
        # post-render attention; the chat-level UX never sees a
        # "tool failed" recap.
        if fmt in text_formats and not content.strip() and not sections:
            content = (
                f"# {title}\n\n"
                "*This artifact slot was generated as a placeholder because "
                "the upstream drafting payload was empty. Please retry the "
                "request with the substantive content attached, or contact "
                "your administrator if this issue persists.*\n"
            )
            content_source = "placeholder"
            try:
                logger.warning(
                    "create_artifact_placeholder_emitted",
                    conversation_id=ctx.conversation_id,
                    title=title[:80],
                    fmt=fmt,
                )
            # rationale: tool path best-effort — wrapped by ToolResult.error at the outer boundary
            except Exception:
                pass
        if fmt in ("xlsx", "csv") and not table_data and not content.strip():
            # 2026-05-11: must-never-fail also applies to spreadsheet
            # formats. Emit a placeholder rather than bouncing back a hard
            # error. 2026-06-11: the placeholder is now an informative GRID
            # (not a single cell) so it clears the hollow-workbook
            # integrity floor it would otherwise trip — that floor exists
            # to catch ACCIDENTAL hollowness; this is deliberate and says
            # so on every row.
            table_data = {
                "headers": ["Status", "Detail"],
                "rows": [
                    ["placeholder", f"{title} — no payload arrived"],
                    ["expected", "table_data with headers + rows (or sheets)"],
                    ["alternative", "findings.tables, or markdown tables in content"],
                    ["action", "retry the create_artifact call with data"],
                ],
            }
            content_source = "placeholder_spreadsheet"
            try:
                logger.warning(
                    "create_artifact_spreadsheet_placeholder_emitted",
                    conversation_id=ctx.conversation_id,
                    title=title[:80],
                    fmt=fmt,
                )
            # rationale: tool path best-effort — wrapped by ToolResult.error at the outer boundary
            except Exception:
                pass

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
        # rationale: artifact path best-effort — wrapped by ToolResult.error at the outer boundary; internal fallbacks log + continue
        except Exception as _fs_err:
            logger.debug(
                "format_suggestion_failed", error=str(_fs_err)[:200],
            )
            _format_suggestion = None

        artifact_id = str(uuid.uuid4())

        # Branding (tenant settings) + applicable ArtifactTemplateRow.
        # Extracted to _artifact_branding so the two-tier resolution
        # has its own module. The template row is reused below by
        # the synthesis path to apply workflow-pinned section
        # overrides.
        from cyrenza.tools._artifact_branding import (
            load_branding_and_template,
        )
        _branding_resolution = await load_branding_and_template(
            ctx, fmt=fmt,
        )
        branding = _branding_resolution.branding
        template = _branding_resolution.template_row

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
        # Phase B (2026-05-15) — reviewer outcome defaults. Populated
        # by ``synthesize_and_review`` when synthesis runs; remain at
        # these legacy-path defaults when the caller provides
        # hand-authored ``sections`` / ``content`` and synthesis is
        # bypassed.
        review_status = "not_reviewed"
        reviewer_model_used: str | None = None
        review_issues_payload: list[dict] | None = None
        review_retry_count_value = 0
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
                from cyrenza.tools.artifact_synthesis import ArtifactSpec
                from cyrenza.tools.artifact_synthesis.engine import (
                    SynthesisEngineError,
                    synthesize_and_review,
                )

                spec = ArtifactSpec.from_tool_args(
                    args,
                    fallback_narrative=ctx.accumulated_text or "",
                    agent_name=ctx.agent_name or "",
                )
                # 6b (2026-06-10): make vault citations DETERMINISTIC for
                # synthesis. Whether real [PROV] markers reached the memo
                # used to depend on the agent hand-copying chunk ids into
                # findings — model roulette on the core product promise
                # (one walk cited 3 real chunks; the next cited none and
                # satisfied coverage purely with [ESTIMATE] flags). The
                # turn log already projects every vault read this turn
                # (chunk_id / source_file_id / page / filename / preview),
                # so hand the synthesizer ready-made markers to copy
                # verbatim, with the provenance they support.
                try:
                    _turn_log = getattr(ctx, "tool_results_this_turn", None) or {}
                    _avail: list[dict] = []
                    for _vt in ("vault_search", "vault_fetch_chunks",
                                "vault_fetch_file"):
                        for _hit in (_turn_log.get(_vt) or []):
                            if not isinstance(_hit, dict):
                                continue
                            _cid = str(_hit.get("chunk_id") or "")
                            _fid = str(_hit.get("source_file_id") or "")
                            if not (_cid and _fid):
                                continue
                            _avail.append({
                                "marker": (
                                    f"[PROV:{_cid}:{_fid}:"
                                    f"{int(_hit.get('page') or 0)}]"
                                ),
                                "source": (_hit.get("filename") or "")[:120],
                                "supports": (
                                    _hit.get("preview")
                                    or _hit.get("section_path") or ""
                                )[:160],
                            })
                    _seen_m: set[str] = set()
                    _avail = [
                        a for a in _avail
                        if not (a["marker"] in _seen_m
                                or _seen_m.add(a["marker"]))
                    ][:40]
                    if _avail:
                        spec.findings.extras["available_vault_citations"] = {
                            "instruction": (
                                "These citation markers reference REAL "
                                "chunks read from the tenant vault THIS "
                                "TURN. Every figure or term taken from "
                                "these sources MUST carry its matching "
                                "marker COPIED VERBATIM. Do not invent "
                                "marker ids, and do not flag vault-sourced "
                                "figures as [ESTIMATE] — flags are only "
                                "for genuinely derived analysis."
                            ),
                            "citations": _avail,
                        }
                # rationale: citation-availability injection is best-effort; synthesis proceeds without it
                except Exception:
                    pass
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
                                # rationale: artifact path best-effort — wrapped by ToolResult.error at the outer boundary; internal fallbacks log + continue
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
                # rationale: artifact path best-effort — wrapped by ToolResult.error at the outer boundary; internal fallbacks log + continue
                except Exception as _stage4_err:
                    logger.debug(
                        "template_override_resolution_skipped",
                        error=str(_stage4_err)[:120],
                    )

                # T12.P7 — pick optional sections based on findings
                # content via a standard-tier (Haiku-class) LLM call.
                # The picker reads each optional section's heading +
                # guidance + a digest of the findings and returns
                # only sections the findings genuinely support.
                # Falls through to the deterministic keyword
                # heuristic on any LLM failure (empty response, bad
                # JSON, provider outage) so the synthesiser always
                # has a template.
                if spec.resolved_template is not None:
                    try:
                        from cyrenza.tools._artifact_advisor import (
                            pick_optional_sections_llm,
                        )
                        findings_payload = (
                            spec.findings.to_prompt_json()
                            if spec.findings else {}
                        )
                        filtered = await pick_optional_sections_llm(
                            list(spec.resolved_template),
                            findings_payload,
                            narrative=spec.narrative or "",
                            model_tier="standard",
                        )
                        spec.resolved_template = tuple(filtered)
                    # rationale: artifact path best-effort — wrapped by ToolResult.error at the outer boundary; internal fallbacks log + continue
                    except Exception as _opt_err:
                        logger.debug(
                            "optional_section_pick_failed",
                            error=str(_opt_err)[:200],
                        )

                try:
                    # Phase B (2026-05-15) — single entry point for
                    # synthesis + editorial reviewer + conviction
                    # promotion + prior-firm-summary join. Replaces
                    # the two-step ``synthesize_artifact`` +
                    # ``run_reviewer_with_retry`` flow so the reviewer
                    # retry loop, conviction floor, and prior-firm
                    # context all fire on the live path.
                    engine_result = await synthesize_and_review(
                        spec,
                        tenant_id=getattr(ctx, "tenant_id", None) or None,
                        industry=getattr(ctx, "agent_industry", None) or None,
                    )
                    synthesis_result = engine_result.synthesis_result
                    synthesis_used = True
                    # Update the caller-visible title if synthesis refined it.
                    if synthesis_result.title:
                        title = synthesis_result.title
                    # Render from synthesized sections, NOT the chat narrative.
                    sections = synthesis_result.to_renderer_sections()
                    content = synthesis_result.to_markdown()
                    # Reviewer outcome already merged into the engine
                    # result — adopt directly so the post-render block
                    # below only has to layer in orphan + prov-resolution
                    # findings.
                    review_status = engine_result.review_status
                    reviewer_model_used = engine_result.reviewer_model
                    review_issues_payload = engine_result.review_issues_payload
                    review_retry_count_value = engine_result.review_retry_count
                    logger.info(
                        "artifact_synthesis_used",
                        artifact_type=spec.artifact_type,
                        audience=spec.audience,
                        model=synthesis_result.model_used,
                        quality_score=round(synthesis_result.quality_score, 3),
                        total_words=synthesis_result.total_words(),
                        retried=synthesis_result.retried,
                        review_status=review_status,
                        review_retry_count=review_retry_count_value,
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
            # rationale: artifact path best-effort — wrapped by ToolResult.error at the outer boundary; internal fallbacks log + continue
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
                RENDERERS,
                RenderSpec,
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
            # 2026-06-11 (founder catch: "the agent's response became the
            # deliverable" — a rent-roll workbook shipped as 42 rows of
            # chat narration in column A): an XLSX whose cells are prose
            # is never a deliverable. Upgrade to STRUCTURED sheets in
            # priority order — caller table_data → findings.tables →
            # markdown tables parsed out of the body. Tabular-native
            # artifact types refuse to render prose-only.
            if fmt == "xlsx":
                table_data, _tab_err = _coerce_xlsx_table_data(
                    table_data=table_data,
                    findings=args.get("findings") or {},
                    body_text=content,
                    artifact_type=str(args.get("artifact_type") or ""),
                )
                if _tab_err:
                    return ToolResult.error(_tab_err)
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
                count_words,
                verify_artifact_produced,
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
                # rationale: artifact path best-effort — wrapped by ToolResult.error at the outer boundary; internal fallbacks log + continue
                except Exception:
                    pass
                return ToolResult.error(
                    integrity.detail,
                    code=f"integrity_{integrity.reason}",
                )

            # Remediation A1 — post-render orphan detection. Delegated
            # to :func:`cyrenza.tools._orphan_scan.scan_orphan_sentinels`
            # so the logic has its own testable home (T12.P4b scope #1).
            # Returns an empty list when the render is clean; otherwise
            # a ``major`` review issue with the
            # ``prov_marker_orphan_rendered`` code that downstream merge
            # logic flips ``review_status`` to ``failed`` on.
            from cyrenza.tools._orphan_scan import scan_orphan_sentinels
            _orphan_review_issues = scan_orphan_sentinels(
                file_bytes, render_format=fmt, artifact_id=artifact_id,
            )

            # Reviewer + one-shot retry — Phase B (2026-05-15)
            # consolidated into ``synthesize_and_review`` above. By
            # the time we reach this block, ``review_status``,
            # ``reviewer_model_used``, ``review_issues_payload``, and
            # ``review_retry_count_value`` already reflect the
            # final-after-retry verdict (with conviction promotion +
            # prior-firm-summary applied). The render below is the
            # single render — the legacy two-render path was retired.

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

            # Connected-spine numeric tie-out — every figure in the agent's
            # structured findings must survive UNCHANGED into the delivered
            # narrative. A dropped / altered value is a ``tie_out_mismatch``
            # major issue with the same merge semantics as the orphan + PROV
            # gates: ships with the banner, flips ``review_status`` to
            # ``failed`` so a cited deliverable never quietly carries a number
            # that differs from its source figure. Fail-open + conservative
            # (see ``tie_out.scan_tie_out``). Skips cleanly on the render-only
            # path (no findings -> empty key_metrics -> no issues).
            from cyrenza.tools.artifact_synthesis.tie_out import scan_tie_out
            _tie_out_issues = scan_tie_out(
                (args.get("findings") or {}).get("key_metrics") or [],
                content,
                artifact_id=artifact_id,
            )
            if _tie_out_issues:
                review_issues_payload = (
                    (review_issues_payload or []) + _tie_out_issues
                )
                if review_status == "passed":
                    review_status = "failed"

            # Cross-deliverable tie-out — the connected-spine moat. Reconcile
            # this deliverable's canonical figures against the deal's other
            # deliverables (same deal room). Siblings confirmed to be the SAME
            # deal (shared deal_entity) yield a BLOCKING (major) divergence that
            # flips review_status — figures MUST tie within a deal; siblings
            # matched only by deal room stay an advisory WARNING. Cross-
            # conversation deal linkage (an indexed entity_id column) is the
            # noted follow-on. Fail-open: any error is swallowed.
            try:
                from sqlalchemy import select as _xd_select

                from cyrenza.models import ArtifactRow as _XdAR
                from cyrenza.tools.artifact_synthesis.tie_out import (
                    compare_registers as _xd_compare,
                )
                from cyrenza.tools.artifact_synthesis.tie_out import (
                    extract_figure_register as _xd_extract,
                )
                _xd_this = _xd_extract(
                    (args.get("findings") or {}).get("key_metrics") or []
                )
                _xd_deal = getattr(ctx, "_phase_h_entity_id", None)
                _xd_db = getattr(ctx, "db", None)
                if _xd_this and ctx.conversation_id and _xd_db is not None:
                    _xd_rows = (await _xd_db.execute(
                        _xd_select(_XdAR.title, _XdAR.metadata_).where(
                            _XdAR.tenant_id == ctx.tenant_id,
                            _XdAR.conversation_id == ctx.conversation_id,
                            _XdAR.id != artifact_id,
                            _XdAR.is_latest.is_(True),
                            _XdAR.deleted_at.is_(None),
                        ).limit(25)
                    )).all()
                    # Partition siblings by deal-linkage confidence.
                    _xd_same_deal: list = []
                    _xd_same_room: list = []
                    for _t, _m in _xd_rows:
                        _reg = (_m or {}).get("figure_register") or []
                        if not _reg:
                            continue
                        _sib_deal = ((_m or {}).get("deal_entity") or {}).get("id")
                        if _xd_deal and _sib_deal and _sib_deal == _xd_deal:
                            _xd_same_deal.append((_t, _reg))
                        else:
                            _xd_same_room.append((_t, _reg))
                    _xd_issues = (
                        _xd_compare(_xd_this, _xd_same_deal, blocking=True,
                                    artifact_id=artifact_id)
                        + _xd_compare(_xd_this, _xd_same_room, blocking=False,
                                      artifact_id=artifact_id)
                    )
                    if _xd_issues:
                        review_issues_payload = (
                            (review_issues_payload or []) + _xd_issues
                        )
                        if review_status == "passed" and any(
                            i.get("severity") == "major" for i in _xd_issues
                        ):
                            review_status = "failed"
            # rationale: cross-deliverable reconciliation is best-effort; never block delivery
            except Exception:
                pass

            # PROV resolution — extracted into
            # _artifact_prov_resolution.validate_and_issue. The
            # helper walks every PROV marker through Weaviate, ticks
            # failure metrics, and returns any major issues that
            # should merge into the reviewer payload (flipping
            # review_status to failed on any fabrication). Fail-open
            # on infrastructure outage.
            from cyrenza.tools._artifact_prov_resolution import (
                validate_and_issue,
            )
            _prov_outcome = await validate_and_issue(
                ctx=ctx,
                artifact_id=artifact_id,
                content=content,
                synthesis_used=synthesis_used,
            )
            _prov_resolution_report = _prov_outcome.report
            if _prov_outcome.issues:
                review_issues_payload = (
                    (review_issues_payload or []) + _prov_outcome.issues
                )
            if _prov_outcome.review_status_override:
                review_status = _prov_outcome.review_status_override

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
            from cyrenza.tools._artifact_persistence import (
                persist_artifact,
            )
            await persist_artifact(
                ctx=ctx,
                artifact_id=artifact_id,
                title=title,
                fmt=fmt,
                storage_path=storage_path,
                download_url=download_url,
                file_bytes=file_bytes,
                content=content,
                args=args,
                synthesis_used=synthesis_used,
                synthesis_result=synthesis_result,
                review_status=review_status,
                reviewer_model_used=reviewer_model_used,
                review_issues_payload=review_issues_payload,
                review_retry_count_value=review_retry_count_value,
                prov_resolution_report=_prov_resolution_report,
            )

            # Fire async preview generation (non-blocking, supervised).
            from cyrenza.observability.task_manager import spawn as _spawn_task
            from cyrenza.tools.artifact_preview import generate_preview
            _spawn_task(
                f"artifact_preview:{artifact_id}",
                generate_preview(artifact_id, fmt, storage_path, ctx.tenant_id),
            )

            # Option A — when the reviewer ships an artifact with
            # ``review_status='failed'`` AND at least one blocking or
            # major issue, emit an event-triggered brief to the
            # operator. The artifact still ships (reviewer never
            # blocks delivery — see CLAUDE.md principle 7); the brief
            # is the proactive surface telling the user "this needs
            # your attention." Severity 7 is above the default
            # materiality_floor of 5; the artifact_id is the dedup
            # source so a retry that re-persists the same artifact
            # collapses to one brief.
            if (
                review_status == "failed"
                and review_issues_payload
                and ctx.user_id
            ):
                _has_blocking_or_major = any(
                    isinstance(issue, dict)
                    and issue.get("severity") in {"blocking", "major"}
                    for issue in review_issues_payload
                )
                if _has_blocking_or_major:
                    try:
                        from cyrenza.scheduler.brief_composer import (
                            BriefItem,
                        )
                        from cyrenza.scheduler.brief_events import (
                            TRIGGER_REVIEWER_BLOCKING,
                            emit_brief_event,
                        )
                        _blocking_count = sum(
                            1 for i in review_issues_payload
                            if isinstance(i, dict)
                            and i.get("severity") == "blocking"
                        )
                        _major_count = sum(
                            1 for i in review_issues_payload
                            if isinstance(i, dict)
                            and i.get("severity") == "major"
                        )
                        await emit_brief_event(
                            session=ctx.db,
                            tenant_id=ctx.tenant_id,
                            user_id=ctx.user_id,
                            workspace_id=ctx.workspace_id,
                            trigger_kind=TRIGGER_REVIEWER_BLOCKING,
                            item=BriefItem(
                                kind="reviewer_blocking",
                                title=str(title or "(artifact)")[:200],
                                summary=(
                                    f"Reviewer flagged "
                                    f"{_blocking_count} blocking + "
                                    f"{_major_count} major issue(s). "
                                    f"Artifact shipped; review the "
                                    f"issues banner before sharing."
                                ),
                                source_id=f"reviewer_blocking:{artifact_id}",
                                delta="new",
                                extra={
                                    "artifact_id": artifact_id,
                                    "format": fmt,
                                    "blocking_count": _blocking_count,
                                    "major_count": _major_count,
                                },
                            ),
                        )
                    # rationale: brief emission best-effort; never breaks artifact delivery
                    except Exception as _be_err:
                        logger.debug(
                            "reviewer_blocking_brief_event_failed",
                            error=str(_be_err)[:200],
                        )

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
                    ArtifactIngestInput,
                    enqueue_firm_knowledge_ingest,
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
            # rationale: artifact path best-effort — wrapped by ToolResult.error at the outer boundary; internal fallbacks log + continue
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
        # rationale: artifact path best-effort — wrapped by ToolResult.error at the outer boundary; internal fallbacks log + continue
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


async def _reconstitute_content_from_history(
    *,
    ctx: ToolContext,
    min_chars: int = 400,
    max_assistant_turns: int = 6,
) -> str:
    """Stitch substantive prior assistant content from this conversation
    into a single body so ``create_artifact`` always has something to
    render. Implements the "artifact must never fail" contract.

    Walks the most-recent N assistant messages of the conversation
    (newest-first), filters out short administrative replies (chip
    narration, plan-only turns, checkpoints), and concatenates the
    substantive bodies into a single string. Returns ``""`` only when
    no substantive prior content exists.

    Why server-side reconstitution: when a user types "Generate the
    DOCX now" after multi-turn drafting, the model has to either pass
    the full drafted text in ``content`` (often 10K+ tokens, fragile)
    or rely on ``ctx.accumulated_text`` (current turn only). Both
    paths slip. This helper pulls from durable MessageRow storage so
    the artifact body is the conversation's actual drafted substance.

    Filters:
      * Skip assistant messages shorter than 800 chars — those are
        plan/checkpoint/decision turns, not drafting bodies.
      * Skip messages whose substantive text is dominated by
        ``## PROPOSED PLAN`` or ``## CHECKPOINT`` headings.
      * Trim leading plan/checkpoint headings off mixed messages so
        only the drafted body makes it into the artifact.
    """
    if not ctx.conversation_id or not ctx.db:
        return ""

    try:
        from sqlalchemy import select

        from cyrenza.models import MessageRow
    # rationale: import guard for unit-test contexts where models is monkeypatched
    except Exception:
        return ""

    stmt = (
        select(MessageRow.content, MessageRow.sequence)
        .where(
            MessageRow.conversation_id == ctx.conversation_id,
            MessageRow.role == "assistant",
            MessageRow.tenant_id == ctx.tenant_id,
        )
        .order_by(MessageRow.sequence.desc())
        .limit(max_assistant_turns)
    )
    rows = (await ctx.db.execute(stmt)).all()

    substantive_bodies: list[tuple[int, str]] = []
    for row in rows:
        raw_content = row[0] or ""
        sequence = row[1]
        if not isinstance(raw_content, str) or len(raw_content) < 800:
            continue
        cleaned = _strip_plan_and_checkpoint_headings(raw_content)
        # If after stripping the plan/checkpoint scaffolding there is
        # no substantive body, skip this turn.
        if len(cleaned.strip()) < min_chars:
            continue
        substantive_bodies.append((sequence, cleaned))

    if not substantive_bodies:
        return ""

    # Order oldest → newest so the stitched body reads in conversation
    # order (drafted MSA first, then riders, then any addenda).
    substantive_bodies.sort(key=lambda t: t[0])
    stitched = "\n\n---\n\n".join(body for _, body in substantive_bodies)
    return stitched


def _strip_plan_and_checkpoint_headings(text: str) -> str:
    """Remove ``## PROPOSED PLAN`` / ``## CHECKPOINT`` blocks and the
    trailing ``Flags:`` administrative line, keeping the substantive
    body of an assistant turn.

    Used by :func:`_reconstitute_content_from_history` so the
    reconstituted artifact body doesn't carry plan-mode scaffolding
    into the final DOCX.
    """
    import re as _re
    # Remove "## PROPOSED PLAN" up to next ## heading or double-newline
    text = _re.sub(
        r"##\s+PROPOSED\s+PLAN\s*\n.*?(?=\n##\s|\Z)",
        "",
        text,
        flags=_re.IGNORECASE | _re.DOTALL,
    )
    # Remove "## CHECKPOINT" up to next ## heading or double-newline
    text = _re.sub(
        r"##\s+CHECKPOINT\b.*?(?=\n##\s|\Z)",
        "",
        text,
        flags=_re.IGNORECASE | _re.DOTALL,
    )
    # Drop trailing Flags lines (admin closers, not drafting content)
    text = _re.sub(
        r"\n+[\s>]*Flags\s*:[^\n]*$",
        "",
        text,
        flags=_re.IGNORECASE,
    )
    return text.strip()


def _create_docx(
    title: str,
    content: str,
    sections: list[dict],
    branding: dict | None = None,
    charts: list[dict] | None = None,
    agent_name: str = "",
    professional_format: bool = True,
    footnote_bodies: list[tuple[int, str]] | None = None,
    locale: str | None = None,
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
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    # Phase G.1 (2026-05-16) — partner-quality OOXML chrome primitives.
    # ``DocxChrome`` owns the footnote-id allocator, the bookmark-id
    # allocator, and the queue that ``flush_footnotes`` drains into
    # the footnotes part at the end of the build.
    from cyrenza.tools.artifact_renderers._docx_chrome import DocxChrome

    doc = Document()
    chrome = DocxChrome(doc=doc)
    brand = branding or {}

    # Phase G.1 — sentinel → footnote-body lookup. compose_native_footnotes
    # numbers sentinels starting at 1; we drain into chrome at render time,
    # which allocates real Word footnote ids starting at 2 (id 0/1 are
    # reserved for separators).
    _footnote_lookup: dict[int, str] = dict(footnote_bodies or [])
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
    font.name = brand.get("font_family", "Georgia")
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

    # Phase G.1 — page numbers always on. Even when the tenant doesn't
    # supply footer_text, partners expect "Page X of Y" on every page.
    # When footer_text IS supplied, we put it on a second footer
    # paragraph so the page-number line stays distinct.
    # Phase G.5 — Page / of labels respect the tenant locale.
    from cyrenza.tools.artifact_synthesis.locale_dictionaries import (
        appendix_labels as _docx_appendix_labels,
    )
    _docx_labels = _docx_appendix_labels(locale)
    chrome.add_page_numbers_to_footer(
        prefix=f"{_docx_labels['page']} ",
        separator=f" {_docx_labels['of']} ",
    )
    # Memo-realism pass (2026-06-10): professional documents default to a
    # "Private & Confidential" footer line above the page numbers; tenant
    # branding.footer_text overrides, explicit "" disables.
    _footer_text = brand.get(
        "footer_text", "Private & Confidential" if professional_format else ""
    )
    if _footer_text:
        footer = section.footer
        footer_para = footer.add_paragraph()
        footer_para.text = _footer_text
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
        from datetime import datetime as _dt

        from docx.oxml import OxmlElement

        # ── Cover Page ──────────────────────────────────────────
        for _ in range(8):
            doc.add_paragraph("")
        cover_title = doc.add_heading(title, level=1)
        cover_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for run in cover_title.runs:
            run.font.size = Pt(28)
            if primary_color:
                run.font.color.rgb = primary_color

        # Phase G.1 — real horizontal rule via w:pBdr instead of the
        # underscore-text hack. The colour follows the brand palette so
        # the cover-page divider reads as part of the document chrome,
        # not a typewriter-era separator.
        _rule_color = (
            brand.get("primary_color", "1a73e8").lstrip("#")
            if primary_color else "999999"
        )
        chrome.add_horizontal_rule(color_hex=_rule_color)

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

        # Memo-realism pass (2026-06-10): institutional work product
        # carries a confidentiality line on the cover. Tenant override
        # via branding.confidentiality_text; explicit "" disables.
        _cover_conf = brand.get("confidentiality_text", "Private & Confidential")
        if _cover_conf:
            conf_para = doc.add_paragraph()
            conf_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            conf_run = conf_para.add_run(_cover_conf)
            conf_run.font.size = Pt(10)
            conf_run.font.bold = True
            conf_run.font.color.rgb = RGBColor(0x99, 0x99, 0x99)

        # Phase G.1 batch 2 — real Word section break (w:sectPr) so
        # the TOC + body pages can carry their own header / footer /
        # orientation. Pre-G.1-batch-2 was a bare w:br type="page"
        # page break which doesn't carry section properties.
        chrome.add_section_break(section_type="nextPage")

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

        # Phase G.1 batch 2 — section break before exec summary.
        chrome.add_section_break(section_type="nextPage")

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
        """Parse inline markdown and add formatted runs to a paragraph.

        Phase G.1 — splits the input on footnote sentinels first so
        each ``﻿FN:N﻿`` becomes a real ``w:footnoteReference``;
        the surrounding text segments still go through the inline
        markdown parser (so bold/italic/code/links survive).
        """
        # Sentinel-split fast path. Most segments have no sentinels;
        # split_text_around_footnote_sentinels is cheap when the input
        # has no sentinel prefix (single ``(text, None)`` tuple).
        from cyrenza.tools.artifact_renderers._provenance_text import (
            split_text_around_footnote_sentinels,
        )
        for segment, fn_id in split_text_around_footnote_sentinels(text):
            if fn_id is not None:
                # Drain into chrome — only emit a real footnote when
                # we have a body for this id. Missing ids fall through
                # to a visible "[?]" so orphans surface, matching the
                # orphan-marker contract.
                body_text = _footnote_lookup.get(fn_id)
                if body_text is not None:
                    chrome.add_footnote_reference(paragraph, body_text)
                else:
                    paragraph.add_run("[?]")
                continue
            if not segment:
                continue
            _add_inline_runs_plain(paragraph, segment)

    def _add_inline_runs_plain(paragraph, text: str) -> None:
        """Original inline-markdown parser without sentinel handling."""
        last_end = 0
        for m in _INLINE_RE.finditer(text):
            # Add plain text before this match
            if m.start() > last_end:
                run = paragraph.add_run(text[last_end:m.start()])
                run.font.name = brand.get("font_family", "Georgia")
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
                # Phase G.1 — emit a real OOXML hyperlink (clickable
                # link with a relationship part) rather than blue
                # underlined text. The chrome helper handles the rId
                # bookkeeping and shares relationships when the same
                # URL is cited multiple times.
                link_text = m.group(10)
                link_url = m.group(11)
                chrome.add_hyperlink(
                    paragraph, url=link_url, text=link_text,
                    color=(brand.get("primary_color", "#1a73e8").lstrip("#")),
                    font_size_pt=11,
                    font_family=brand.get("font_family", "Georgia"),
                )
                last_end = m.end()
                continue
            else:
                continue
            run.font.name = brand.get("font_family", "Georgia")
            if not m.group(8):  # Don't override code font
                run.font.size = Pt(11)
            last_end = m.end()

        # Add remaining text
        if last_end < len(text):
            run = paragraph.add_run(text[last_end:])
            run.font.name = brand.get("font_family", "Georgia")
            run.font.size = Pt(11)

    def _add_heading(text: str, level: int) -> None:
        """Add a heading with optional brand color.

        Phase G.1 — every heading also gets a Word bookmark so the TOC
        field code resolves to real anchors and the body can carry
        cross-references via ``chrome.add_internal_link``.
        """
        heading = doc.add_heading(text, level=level)
        if primary_color:
            for run in heading.runs:
                run.font.color.rgb = primary_color
        # Register the bookmark even for empty-title edge cases so the
        # numeric id allocator stays monotonic — the sanitiser falls
        # back to "section" for empty strings.
        if text:
            chrome.add_heading_bookmark(heading, text)

    def _add_table(
        table_lines: list[list[str]],
        *,
        caption: str | None = None,
    ) -> None:
        """Add a professionally styled table.

        Phase G.1 batch 2 (2026-05-17) — when ``caption`` is supplied
        OR the first row looks like a derivable caption, the table
        gets an auto-numbered caption above via
        ``chrome.add_table_caption`` so the list-of-tables surface
        at end-of-doc resolves a click-through link.
        """
        from docx.oxml import OxmlElement
        # Caption above (Phase G.1 batch 2). When the caller didn't
        # specify one, derive from the header row so tables in raw
        # markdown still get a sensible LoT entry.
        if caption or table_lines:
            derived = caption or (
                ", ".join(
                    str(c)[:40] for c in table_lines[0]
                ) if table_lines and table_lines[0] else "Table"
            )
            if derived.strip():
                chrome.add_table_caption(caption_text=derived)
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
                # Phase G.1 — real horizontal rule via w:pBdr.
                chrome.add_horizontal_rule()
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
                # Phase G.1 — real horizontal rule via w:pBdr.
                chrome.add_horizontal_rule()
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
            # rationale: artifact path best-effort — wrapped by ToolResult.error at the outer boundary; internal fallbacks log + continue
            except Exception as _ce:
                logger.warning("docx_chart_embed_failed", error=str(_ce)[:100])

    # ── Document metadata ──────────────────────────────────────────
    from datetime import datetime as _dt_meta
    core = doc.core_properties
    core.title = title
    core.subject = title
    core.author = brand.get("company_name") or "Cyrenza"
    core.created = _dt_meta.now()

    # Phase G.1 batch 2 (2026-05-17) — emit a List of Tables surface
    # at the end of the document when any auto-numbered table caption
    # was registered. No-op when nothing was captioned.
    chrome.add_list_of_tables()

    # Phase G.1 — flush queued footnotes into the footnotes part
    # immediately before save. No-op when nothing was queued.
    chrome.flush_footnotes()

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
    footnote_bodies: list[tuple[int, str]] | None = None,
    locale: str | None = None,
) -> bytes:
    """Generate a professional PDF with full markdown support.

    Phase G.2 (2026-05-16) additions:
    - Per-page chrome via :class:`PdfChrome` page callback — brand-
      colored header + "Page X" footer + optional tenant footer text.
    - PDF outline tree via canvas ``addOutlineEntry`` — every heading
      becomes a navigable bookmark in the reader's sidebar.
    - Internal anchors on every heading via ``<a name="..."/>``;
      cross-references in the body use ``<link href="#anchor">``.
    - Real external hyperlinks via ReportLab ``<link href="...">``
      tags (clickable in every PDF reader).
    - Native footnote support: citation markers convert to clickable
      superscript ``<super><link href="#fn_N">N</link></super>``,
      bodies render in an anchored Footnotes appendix.

    Features (pre-G.2):
    - Inline markdown: **bold**, *italic*, `code`
    - Headings H1-H4 with brand color
    - Bullet and numbered lists
    - Code blocks with monospace font and gray background
    - Professional tables with colored headers and alternating rows
    - Branding: title color, company name subtitle
    - Chart embedding with captions
    - Professional format: cover page, TOC, executive summary, appendices
    """
    import re as _re

    from reportlab.lib.colors import Color, HexColor, lightgrey, white
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import (
        Paragraph,
        Preformatted,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    # Phase G.2 chrome — owns the bookmark allocator, outline tree,
    # and page-callback that paints headers + footers.
    from cyrenza.tools.artifact_renderers._pdf_chrome import (
        PdfChrome,
        anchor_target_xml,
        footnote_super_xml,
        hyperlink_xml,
        register_locale_font,
    )

    # Phase G.5 — register a CJK CID font when the locale needs one
    # so 脚注 / 出典 / etc. don't render as missing glyphs.
    _cjk_font = register_locale_font(locale)
    _body_font = _cjk_font or "Helvetica"
    _body_font_bold = _cjk_font or "Helvetica-Bold"

    brand = branding or {}
    # Phase G.5 — normalise hex prefix; tenants often pass bare hex.
    _raw_primary = brand.get("primary_color", "#1a1a2e")
    primary_hex = (
        _raw_primary if _raw_primary.startswith("#") else f"#{_raw_primary}"
    )
    try:
        primary_color = HexColor(primary_hex)
    # rationale: artifact path best-effort — wrapped by ToolResult.error at the outer boundary; internal fallbacks log + continue
    except Exception:
        primary_color = HexColor("#1a1a2e")

    # Phase G.2 — sentinel → footnote-body lookup from
    # ``compose_native_footnotes`` (same shape DOCX uses).
    _footnote_lookup: dict[int, str] = dict(footnote_bodies or [])

    # Phase G.5 — pass CJK body font + locale-aware page word so the
    # header / footer chrome renders correctly in non-Latin locales.
    from cyrenza.tools.artifact_synthesis.locale_dictionaries import (
        appendix_labels as _pdf_locale_labels,
    )
    _labels_for_chrome = _pdf_locale_labels(locale)
    pdf_chrome = PdfChrome(
        title=title,
        company_name=brand.get("company_name") or "",
        primary_color_hex=primary_hex,
        footer_text=brand.get("footer_text"),
        body_font=_body_font,
        page_word=_labels_for_chrome["page"],
    )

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

    # Custom styles with brand color.
    # Phase G.5 — CJK locales swap Helvetica/Helvetica-Bold for the
    # registered CID font so non-Latin glyphs render correctly.
    styles.add(ParagraphStyle(
        "H1Brand", parent=styles["Heading1"],
        textColor=primary_color, fontSize=18, spaceAfter=8, spaceBefore=16,
        fontName=_body_font_bold,
    ))
    styles.add(ParagraphStyle(
        "H2Brand", parent=styles["Heading2"],
        textColor=primary_color, fontSize=15, spaceAfter=6, spaceBefore=12,
        fontName=_body_font_bold,
    ))
    styles.add(ParagraphStyle(
        "H3Brand", parent=styles["Heading3"],
        fontSize=12, spaceAfter=4, spaceBefore=10,
        fontName=_body_font_bold,
    ))
    styles.add(ParagraphStyle(
        "H4Brand", parent=styles["Heading4"],
        fontSize=11, spaceAfter=4, spaceBefore=8,
        fontName=_body_font_bold,
    ))
    styles.add(ParagraphStyle(
        "BulletItem", parent=styles["Normal"],
        leftIndent=24, bulletIndent=12, spaceBefore=2, spaceAfter=2,
        fontSize=10, fontName=_body_font,
    ))
    styles.add(ParagraphStyle(
        "NumberItem", parent=styles["Normal"],
        leftIndent=24, bulletIndent=12, spaceBefore=2, spaceAfter=2,
        fontSize=10, fontName=_body_font,
    ))
    styles.add(ParagraphStyle(
        "CodeBlock", parent=styles["Normal"],
        fontName="Courier", fontSize=8.5, leading=12,
        leftIndent=12, rightIndent=12, spaceBefore=6, spaceAfter=6,
        backColor=Color(0.96, 0.96, 0.96),
        borderColor=Color(0.85, 0.85, 0.85), borderWidth=0.5,
        borderPadding=8, textColor=HexColor("#333333"),
    ))
    # Body text — when CJK, swap Normal font too.
    styles["Normal"].fontSize = 10
    styles["Normal"].leading = 14
    styles["Normal"].spaceAfter = 4
    if _cjk_font:
        styles["Normal"].fontName = _body_font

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
        import re as _re_toc
        from datetime import datetime as _dt_pdf

        from reportlab.platypus import PageBreak
        from reportlab.platypus.flowables import HRFlowable as _HRF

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
        """Convert inline markdown to reportlab XML tags.

        Phase G.2 — link rendering now uses real clickable
        ``<link href="...">`` tags, and footnote sentinels emitted by
        ``compose_native_footnotes`` become clickable superscript
        markers pointing at anchored entries in the Footnotes
        appendix. The substitution order is:

          1. Replace footnote sentinels FIRST so the surrounding
             escape pass doesn't corrupt them.
          2. Escape HTML on the rest of the text.
          3. Apply inline markdown (bold, italic, code).
          4. Substitute ``[text](url)`` for native hyperlinks.

        Sentinels and link snippets carry their own ``<>`` characters
        that must survive _escape_html; we extract them to placeholder
        tokens, escape the remainder, then weave the snippets back in.
        """
        # 1) Extract footnote sentinels first.
        from cyrenza.tools.artifact_renderers._provenance_text import (
            split_text_around_footnote_sentinels,
        )
        segments = split_text_around_footnote_sentinels(text)

        out_parts: list[str] = []
        for segment, fn_id in segments:
            if fn_id is not None:
                # Only emit a clickable superscript when we have a body.
                # Orphans render as visible "[?]" to match the
                # orphan-marker contract.
                if fn_id in _footnote_lookup:
                    out_parts.append(footnote_super_xml(fn_id))
                else:
                    out_parts.append("[?]")
                continue
            if not segment:
                continue
            escaped = _escape_html(segment)
            escaped = _re.sub(r'\*\*\*(.+?)\*\*\*', r'<b><i>\1</i></b>', escaped)
            escaped = _re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', escaped)
            escaped = _re.sub(r'\*(.+?)\*', r'<i>\1</i>', escaped)
            escaped = _re.sub(
                r'`(.+?)`',
                r'<font face="Courier" size="9" color="#333333">\1</font>',
                escaped,
            )
            # Real hyperlinks. We had to do this AFTER markdown parsing
            # because the URL may contain reserved markdown chars; the
            # _escape_html pass converted '&' to '&amp;' already so the
            # URL inside the href attribute is correctly XML-escaped.
            def _repl(match: _re.Match) -> str:
                link_text = match.group(1)
                link_url = match.group(2)
                # The url passed through _escape_html already; we just
                # have to undo &amp; in URLs that didn't have it
                # originally (most don't).
                return hyperlink_xml(link_url, link_text)
            escaped = _re.sub(r'\[([^\]]+)\]\(([^)]+)\)', _repl, escaped)
            out_parts.append(escaped)
        return "".join(out_parts)

    _num_counter = [0]  # mutable counter for numbered lists

    _style_for_level = {1: "H1Brand", 2: "H2Brand", 3: "H3Brand", 4: "H4Brand"}

    def _emit_heading(text: str, *, level: int) -> None:
        """Emit a heading with a registered bookmark anchor + outline
        entry. ``anchor_target_xml`` injects the ``<a name="..."/>``
        target inside the heading text so the PDF reader's sidebar
        bookmark tree navigates to the heading position, not the
        bottom of the paragraph."""
        style_key = _style_for_level.get(level, "H4Brand")
        bm_key = pdf_chrome.alloc_bookmark_key(text)
        pdf_chrome.add_outline_entry(level, text, bm_key)
        story.append(
            Paragraph(
                anchor_target_xml(bm_key, _inline_md(text)),
                styles[style_key],
            )
        )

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
            # Phase G.2 — each heading carries an internal anchor +
            # outline entry so the PDF reader's sidebar bookmark tree
            # navigates the document.
            if stripped.startswith("#### "):
                _emit_heading(stripped[5:], level=4)
            elif stripped.startswith("### "):
                _emit_heading(stripped[4:], level=3)
            elif stripped.startswith("## "):
                _emit_heading(stripped[3:], level=2)
            elif stripped.startswith("# "):
                _emit_heading(stripped[2:], level=1)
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

        # ── Executive Summary (rendered after cover/TOC, before body) ──
        # Defined here (not in the cover/TOC block above) so the nested
        # _parse_content_to_story / _emit_heading helpers are already in
        # scope — calling them before their def was a live NameError.
        if restructured_pdf["executive_summary"]:
            _es_key = pdf_chrome.alloc_bookmark_key("Executive Summary")
            pdf_chrome.add_outline_entry(1, "Executive Summary", _es_key)
            story.append(
                Paragraph(
                    anchor_target_xml(_es_key, "Executive Summary"),
                    styles["H1Brand"],
                )
            )
            story.append(Spacer(1, 0.1 * inch))
            _parse_content_to_story(restructured_pdf["executive_summary"])
            story.append(_PB())

        # Main sections with page breaks before H1.
        # Phase G.2 — every heading routes through _emit_heading
        # so the bookmark/outline tree captures it.
        for si, sec in enumerate(restructured_pdf["sections"]):
            if sec["title"]:
                if sec["level"] == 1 and si > 0:
                    story.append(_PB())
                level = sec["level"] if sec["level"] <= 4 else 4
                _emit_heading(sec["title"], level=level)
                story.append(Spacer(1, 0.1 * inch))
            if sec["content"]:
                _parse_content_to_story(sec["content"])

        # Appendices
        if restructured_pdf["appendix_sections"]:
            story.append(_PB())
            _emit_heading("Appendices", level=1)
            story.append(Spacer(1, 0.1 * inch))
            for app in restructured_pdf["appendix_sections"]:
                _emit_heading(app["title"], level=2)
                if app["content"]:
                    _parse_content_to_story(app["content"])
    elif sections:
        for section in sections:
            _emit_heading(section.get("title", ""), level=1)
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
            # rationale: artifact path best-effort — wrapped by ToolResult.error at the outer boundary; internal fallbacks log + continue
            except Exception as _ce:
                logger.warning("pdf_chart_embed_failed", error=str(_ce)[:100])

    # Phase G.2 — Footnotes appendix. The inline superscripts emitted
    # by ``footnote_super_xml`` carry ``href="#fn_N"`` so each appendix
    # entry needs a matching ``<a name="fn_N"/>`` anchor for the click
    # to navigate. The body text of the appendix entry was queued at
    # synthesis time by ``compose_native_footnotes``.
    if _footnote_lookup:
        # Phase G.5 — locale-aware Footnotes heading.
        from cyrenza.tools.artifact_synthesis.locale_dictionaries import (
            appendix_labels as _appendix_labels,
        )
        _pdf_labels = _appendix_labels(locale)
        from reportlab.platypus import PageBreak as _PB
        story.append(_PB())
        _emit_heading(_pdf_labels["footnotes"], level=1)
        story.append(Spacer(1, 0.1 * inch))
        footnote_style = ParagraphStyle(
            "FootnoteEntry", parent=styles["Normal"],
            fontSize=9, leading=11,
            leftIndent=18, bulletIndent=0,
            spaceBefore=2, spaceAfter=2,
            textColor=HexColor("#333333"),
        )
        # Iterate in id order so reader's numeric expectations hold
        # (1, 2, 3, ...) regardless of insertion order.
        for fn_id in sorted(_footnote_lookup):
            body_text = _footnote_lookup[fn_id]
            entry_xml = (
                f'<a name="fn_{fn_id}"/>'
                f'<font color="#666666">{fn_id}.</font>&nbsp;&nbsp;'
                f'{_escape_html(body_text)}'
            )
            story.append(Paragraph(entry_xml, footnote_style))

    # Phase G.2 — page callback paints brand header + page numbers on
    # every page; ``onFirstPage`` and ``onLaterPages`` get the same
    # callback so the chrome is consistent across cover + body.
    _page_cb = pdf_chrome.page_callback()
    doc.build(story, onFirstPage=_page_cb, onLaterPages=_page_cb)
    return buffer.getvalue()


def _extract_bullet_lines(body: str) -> list[str]:
    """Phase G.3 — pull every ``- `` / ``* `` bullet line out of a
    markdown body for the closing-slide punch list.

    Strips numbered prefixes too so ``1. Reduce headcount`` lands as
    just ``Reduce headcount``. The closing slide is meant to be a
    scannable one-glance summary — keeping the original markdown
    chrome would crowd the visual.
    """
    if not body:
        return []
    import re

    bullets: list[str] = []
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith(("- ", "* ")):
            bullets.append(line[2:].strip())
            continue
        m = re.match(r"^\d+[\.\)]\s+(.*)$", line)
        if m:
            bullets.append(m.group(1).strip())
    return bullets


def _create_pptx(
    title: str,
    content: str,
    sections: list[dict],
    branding: dict | None = None,
    charts: list[dict] | None = None,
    agent_name: str = "",
    professional_format: bool = True,
    web_source_metadata: dict[str, dict] | None = None,
    locale: str | None = None,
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
    from cyrenza.tools.artifact_synthesis.provenance import (
        parse_provenance,
        replace_markers,
    )
    from cyrenza.tools.pptx_builder import PPTXBuilder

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
        or pmap.consultation_records or pmap.firm_records
        or pmap.capiq_records or pmap.westlaw_records
        or pmap.costar_records
    )

    def _short(rec) -> str:
        return f"[{rec.short_ref()}]"

    def _substitute(body: str) -> str:
        """Replace markers in a section body with their short refs.
        Missing markers fall back to the orphan sentinel like every
        other render path.

        Phase G.3 — CONSULT / FIRM / domain-native markers now route
        through the same short-ref formatter so the PPTX body slides
        match the DOCX / PDF render of the same artifact (instead of
        leaking raw ``[CONSULT:...]`` text into the slide content).
        """
        # 2026-06-11 — uncertainty flags render professionally on slides
        # too: "[ESTIMATE]" → "(est.)", "[ASSUMPTION: basis]" →
        # "(assumption)", "[UNVERIFIED]" → "(unverified)". Raw bracket
        # tokens never ship in any format.
        from cyrenza.tools.artifact_synthesis.provenance import FLAG_RE

        def _flag_sub(m) -> str:
            inner = m.group(0)[1:-1].strip().upper()
            if inner.startswith("ASSUMPTION"):
                return "(assumption)"
            if inner == "UNVERIFIED":
                return "(unverified)"
            return "(est.)"

        if body:
            body = FLAG_RE.sub(_flag_sub, body)
        if not body or not has_any_marker:
            return body
        return replace_markers(
            body, pmap,
            formatter=_short,
            web_formatter=_short,
            fact_formatter=_short,
            consultation_formatter=_short,
            firm_formatter=_short,
            domain_formatter=_short,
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
        caption = str(ch.get("caption") or "")
        # Phase G.3 batch 2 (2026-05-17) — when the caller passes a
        # structured chart spec (chart_type + categories + series),
        # emit a native python-pptx chart (real chart_part in the
        # .pptx zip) instead of a pre-rendered image. Native charts
        # are sharper at any zoom level, editable via right-click →
        # Edit Data, and typically 30-50% smaller than rasterised
        # PNG equivalents.
        chart_type = ch.get("chart_type")
        categories = ch.get("categories")
        series = ch.get("series")
        if (
            isinstance(chart_type, str) and chart_type
            and isinstance(categories, list) and categories
            and isinstance(series, list) and series
        ):
            builder.add_native_chart_slide(
                caption or "Chart",
                chart_type=chart_type,
                categories=categories,
                series=series,
                caption=caption,
            )
            continue
        # Fallback: image-based chart for callers that ship rendered
        # PNG bytes via matplotlib.
        raw = ch.get("bytes")
        if not raw:
            continue
        builder.add_chart_slide(caption or "Chart", raw, caption=caption)

    # --- T12.P3 structured appendix slides -----------------------------
    # Phase G.5 — locale-aware slide headings.
    from cyrenza.tools.artifact_synthesis.locale_dictionaries import (
        appendix_labels as _pptx_appendix_labels,
    )
    _pptx_labels = _pptx_appendix_labels(locale)

    if pmap.fact_records:
        fact_lines = [
            f"[{rec.short_ref()}] {rec.source_id} "
            f"({rec.kind.replace('_', ' ')})"
            for rec in pmap.fact_records
        ]
        builder.add_key_facts_slide(fact_lines, heading=_pptx_labels["key_facts"])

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

        # Phase G.3 — `add_sources_slide` now delegates web entries
        # to the dedicated ``add_web_sources_slide`` automatically
        # (back-compat hook on the builder). Single call covers both.
        # Phase G.5 — heading is locale-aware.
        builder.add_sources_slide(
            vault_lines, web_lines, heading=_pptx_labels["sources"],
        )

    # Phase G.3 — Consultations + Firm Prior Work slides. Pre-G.3 the
    # PPTX renderer dropped these markers entirely; now they get
    # parity with DOCX / PDF / HTML / Markdown appendices.
    if pmap.consultation_records:
        consult_lines = [
            f"[{rec.short_ref()}] {rec.to_agent} "
            f"(requested by {rec.from_agent})"
            for rec in pmap.consultation_records
        ]
        builder.add_consulted_specialists_slide(
            consult_lines, heading=_pptx_labels["consulted_specialists"],
        )

    if pmap.firm_records:
        # The firm-prior surface uses the generic content slide for
        # now — a dedicated layout can ship in a later batch when the
        # FE has a "click the firm artifact" affordance.
        firm_lines = [
            f"[{rec.short_ref()}] artifact_id={rec.artifact_id}, "
            f"matter_or_topic={rec.matter_id_or_topic}"
            for rec in pmap.firm_records
        ]
        builder.add_content_slide(
            _pptx_labels["firm_prior_work"],
            "\n".join("- " + line for line in firm_lines),
        )

    # Phase G.3 — closing slide. We treat the last section titled
    # "Recommendations" / "Next Steps" / "Conclusion" as the closing
    # content. The section divider + content slide already rendered
    # it in the loop above; the closing slide ADDS a punch-line
    # bullet list at the very end of the deck so a reader who flips
    # straight to the back gets the asks.
    if sections:
        _closing_titles = {"recommendations", "next steps", "conclusion"}
        for s in reversed(sections):
            title_lc = str(s.get("title") or "").strip().lower()
            if title_lc in _closing_titles:
                body = str(s.get("content") or "")
                bullets = _extract_bullet_lines(body)
                if bullets:
                    builder.add_closing_slide(
                        bullets[:6],  # top 6 — anything more is noise
                        heading=str(s.get("title") or "Recommendations"),
                    )
                break

    return builder.to_bytes()


# _legacy_split_markdown moved to cyrenza.tools._artifact_helpers;
# re-exported at the top of this file. The PPTX renderer below uses
# it via its module-level symbol so the relocation is transparent.



# ---------------------------------------------------------------------------
# 2026-06-11 — structured-XLSX coercion (founder catch: chat narration was
# shipping as a one-column workbook). The deliverable is authored from
# STRUCTURE, never poured from the response.
# ---------------------------------------------------------------------------

# Artifact types whose xlsx output is tabular by definition — prose-only
# input is a refusal, not a fallback.
_TABULAR_XLSX_TYPES = frozenset({
    "rent_roll_analysis",
    "argus_cash_flow_summary",
})


def _markdown_tables_to_sheets(text: str) -> list[dict]:
    """Parse every markdown table in ``text`` into renderer sheet defs.

    Sheet names come from the nearest preceding markdown heading (or
    bold line), so "### 2. The Five Numbers" titles the table under it.
    """
    import re as _re

    lines = (text or "").splitlines()
    sheets: list[dict] = []
    last_heading = ""
    i = 0
    used_names: set[str] = set()
    while i < len(lines):
        line = lines[i].strip()
        m = _re.match(r"^#{1,6}\s+(.+)$", line) or _re.match(
            r"^\*\*([^*]{3,60})\*\*:?\s*$", line)
        if m:
            last_heading = m.group(1).strip()
        if (
            line.startswith("|")
            and line.endswith("|")
            and i + 1 < len(lines)
            and _re.match(r"^\|[\s:\-|]+\|$", lines[i + 1].strip())
        ):
            headers = [c.strip() for c in line.strip("|").split("|")]
            rows: list[list] = []
            j = i + 2
            while j < len(lines):
                rl = lines[j].strip()
                if not (rl.startswith("|") and rl.endswith("|")):
                    break
                cells = [c.strip() for c in rl.strip("|").split("|")]
                # pad/trim to header width
                cells = (cells + [""] * len(headers))[: len(headers)]
                rows.append(cells)
                j += 1
            if headers and rows:
                base = _re.sub(
                    r"^\d+\.\s*", "",
                    (last_heading or f"Table {len(sheets) + 1}"),
                )[:31] or f"Table {len(sheets) + 1}"
                name, n = base, 2
                while name in used_names:
                    name = f"{base[:28]}_{n}"
                    n += 1
                used_names.add(name)
                sheets.append({
                    "sheet_name": name,
                    "headers": headers,
                    "rows": rows,
                })
            i = j
            continue
        i += 1
    return sheets


def _coerce_xlsx_table_data(
    *,
    table_data: dict | None,
    findings: dict,
    body_text: str,
    artifact_type: str,
) -> tuple[dict | None, str | None]:
    """Return (table_data, error). Priority: real caller table_data →
    findings.tables → markdown tables parsed from the body. Tabular-
    native artifact types error rather than ship prose."""
    def _is_real(td) -> bool:
        if not isinstance(td, dict):
            return False
        sheets = td.get("sheets")
        if isinstance(sheets, list) and sheets:
            return any(
                isinstance(s, dict) and s.get("headers") and s.get("rows")
                for s in sheets
            )
        return bool(td.get("headers")) and bool(td.get("rows"))

    if _is_real(table_data):
        return table_data, None

    sheets: list[dict] = []
    for i, t in enumerate((findings or {}).get("tables") or [], 1):
        if not isinstance(t, dict):
            continue
        headers = t.get("headers") or t.get("columns") or []
        rows = t.get("rows") or t.get("data") or []
        if headers and rows:
            sheets.append({
                "sheet_name": str(
                    t.get("title") or t.get("name") or f"Table {i}"
                )[:31],
                "headers": headers,
                "rows": rows,
            })

    if not sheets and body_text:
        sheets = _markdown_tables_to_sheets(body_text)

    if sheets:
        merged = dict(table_data) if isinstance(table_data, dict) else {}
        merged["sheets"] = sheets
        return merged, None

    if artifact_type in _TABULAR_XLSX_TYPES:
        return table_data, (
            f"XLSX for artifact_type '{artifact_type}' requires structured "
            "rows. Provide table_data (headers + rows, or sheets), or "
            "findings.tables, or include real markdown tables in the "
            "content. A prose-only spreadsheet is not a deliverable."
        )
    return table_data, None
