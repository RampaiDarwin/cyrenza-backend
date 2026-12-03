"""T12.P7 — content-driven format suggestion + optional-section picker.

Two helpers consumed by ``create_artifact.execute``:

  * :func:`suggest_better_format` looks at the artifact request
    (format + findings + table_data + charts) and returns a
    ``{from, to, reason}`` tuple when a different format would
    render the content better than the one the caller chose.
    The suggestion surfaces via ``ToolResult.data.format_suggestion``;
    the FE offers a one-click re-render, no silent format swap.

  * :func:`pick_optional_sections` filters a resolved template's
    optional (``required=False``) sections down to the set whose
    heuristic keywords match the findings content. Required
    sections always render; the optional set shrinks when the
    findings don't warrant them.

Both helpers are deterministic — no LLM call. Per D6, the heuristic
is the shipping answer; LLM promotion waits on measured data
showing the heuristic's false-negative rate is unacceptably high.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


@dataclass
class FormatSuggestion:
    from_format: str
    to_format: str
    reason: str

    def as_dict(self) -> dict[str, str]:
        return {
            "from": self.from_format,
            "to": self.to_format,
            "reason": self.reason,
        }


# Thresholds tuned so the suggestion fires on content shapes that
# really warrant a different renderer. Loose thresholds produce
# chatty suggestions the FE would train users to ignore; tight
# thresholds miss the real mismatches. These three cover the
# overwhelming majority of misfits without flooding the FE.
_TABLE_ROWS_THRESHOLD_FOR_XLSX = 20
_CHART_COUNT_THRESHOLD_FOR_PPTX = 3


def suggest_better_format(
    *,
    current_format: str,
    findings: dict[str, Any] | None,
    table_data: dict[str, Any] | None,
    charts: list[dict[str, Any]] | None,
) -> FormatSuggestion | None:
    """Return a format suggestion or None if the current format is
    fine. Three rules, deliberately few so the FE banner stays rare.

      1. Table-heavy content → xlsx. If table_data has > 20 rows and
         the caller asked for a text format, the table won't page
         well in DOCX/PDF; xlsx is the right output.
      2. Chart-heavy content → pptx companion. ≥ 3 charts on a
         DOCX or PDF usually read as disjointed figures; pptx
         spreads them across slides cleanly.
      3. Text-only findings → xlsx is wrong. No tables AND the
         caller chose xlsx → suggest docx.
    """
    current = (current_format or "").lower()
    findings = findings or {}
    charts = charts or []

    # Rule 1 — table-heavy → xlsx.
    if table_data:
        rows = table_data.get("rows") or []
        if (
            len(rows) > _TABLE_ROWS_THRESHOLD_FOR_XLSX
            and current in {"docx", "pdf", "markdown", "html", "txt"}
        ):
            return FormatSuggestion(
                from_format=current,
                to_format="xlsx",
                reason=(
                    f"{len(rows)} table rows don't page well in "
                    f"{current}; xlsx handles the volume cleanly."
                ),
            )

    # Rule 2 — chart-heavy → pptx companion.
    if (
        len(charts) >= _CHART_COUNT_THRESHOLD_FOR_PPTX
        and current in {"docx", "pdf"}
    ):
        return FormatSuggestion(
            from_format=current,
            to_format="pptx",
            reason=(
                f"{len(charts)} charts render as disjointed figures "
                f"in {current}; pptx lays one chart per slide."
            ),
        )

    # Rule 3 — empty table_data + xlsx → text format.
    if current == "xlsx":
        has_tables = bool(
            (table_data or {}).get("rows")
            or findings.get("tables")
        )
        has_text = bool(
            findings.get("key_metrics")
            or findings.get("risks")
            or findings.get("recommendations")
        )
        if not has_tables and has_text:
            return FormatSuggestion(
                from_format=current,
                to_format="docx",
                reason=(
                    "The findings are narrative (metrics / risks / "
                    "recommendations) without tabular data — docx "
                    "fits better than a blank spreadsheet."
                ),
            )
    return None


# ---------------------------------------------------------------------------
# Optional-section selection
# ---------------------------------------------------------------------------


# Heading-keyword → findings-bucket map. When a findings bucket is
# non-empty, optional sections whose normalised heading contains any
# of the mapped keywords get included. Keywords are substring-matched
# against the lowered heading so the map stays short.
_OPTIONAL_KEYWORD_TO_BUCKET: dict[str, tuple[str, ...]] = {
    "risk": ("risks", "risk_assessment"),
    "mitig": ("risks", "risk_assessment"),
    "recommend": ("recommendations",),
    "action": ("recommendations",),
    "next step": ("recommendations",),
    "assumption": ("assumptions",),
    "table": ("tables",),
    "compar": ("comparisons",),
    "benchmark": ("comparisons", "key_metrics"),
    "methodology": ("data_sources", "assumptions"),
    "appendix": ("extras",),
    "regulat": ("extras", "assumptions"),
}


def pick_optional_sections(
    template_sections: list,
    findings: dict[str, Any] | None,
) -> list:
    """Filter a template's optional sections based on findings
    content. Returns a new list containing all required sections +
    the subset of optional sections whose heading keywords match a
    non-empty findings bucket.

    ``template_sections`` is a list of SectionSpec-like objects
    (each with ``heading: str`` and ``required: bool``). The
    filter is non-destructive — the input list is unmodified.

    When no optional sections are present in the template, returns
    the list unchanged. When findings is None/empty, returns only
    the required sections (no optional content without source data
    to back it).
    """
    if not template_sections:
        return list(template_sections)
    findings = findings or {}

    required = [
        s for s in template_sections
        if getattr(s, "required", True)
    ]
    optional = [
        s for s in template_sections
        if not getattr(s, "required", True)
    ]
    if not optional:
        return list(template_sections)

    present_buckets: set[str] = {
        k for k, v in findings.items() if v
    }

    selected_optional = []
    for sec in optional:
        heading_low = (getattr(sec, "heading", "") or "").lower()
        matched = False
        for keyword, buckets in _OPTIONAL_KEYWORD_TO_BUCKET.items():
            if keyword not in heading_low:
                continue
            if any(b in present_buckets for b in buckets):
                matched = True
                break
        if matched:
            selected_optional.append(sec)

    # Preserve the original order so the resolver's ordering
    # intent is respected.
    selected_set = set(id(s) for s in (required + selected_optional))
    return [s for s in template_sections if id(s) in selected_set]


async def pick_optional_sections_llm(
    template_sections: list,
    findings: dict[str, Any] | None,
    *,
    narrative: str = "",
    model_tier: str = "standard",
) -> list:
    """LLM-driven optional-section picker. Falls back to the
    deterministic :func:`pick_optional_sections` on any error so the
    synthesiser always has a template to work with.

    The LLM reads each optional section's heading + guidance plus a
    brief findings digest, and returns a JSON list of headings to
    include. ~300ms at the ``standard`` tier (Haiku) — cheap enough
    to run on every artifact without gating.

    Preserves original section ordering. Required sections always
    survive regardless of the LLM verdict.
    """
    if not template_sections:
        return []
    findings = findings or {}

    required = [
        s for s in template_sections
        if getattr(s, "required", True)
    ]
    optional = [
        s for s in template_sections
        if not getattr(s, "required", True)
    ]
    if not optional:
        return list(template_sections)

    try:
        include_headings = await _llm_pick_headings(
            optional_sections=optional,
            findings=findings,
            narrative=narrative,
            model_tier=model_tier,
        )
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as exc:
        logger.debug(
            "optional_section_llm_failed_fallback_heuristic",
            error=str(exc)[:200],
        )
        return pick_optional_sections(template_sections, findings)

    if include_headings is None:
        # LLM returned nothing usable — fall back.
        return pick_optional_sections(template_sections, findings)

    include_norm = {h.strip().lower() for h in include_headings}
    selected_optional = [
        s for s in optional
        if (getattr(s, "heading", "") or "").strip().lower() in include_norm
    ]
    selected_set = set(id(s) for s in (required + selected_optional))
    return [s for s in template_sections if id(s) in selected_set]


async def _llm_pick_headings(
    *,
    optional_sections: list,
    findings: dict[str, Any],
    narrative: str,
    model_tier: str,
) -> list[str] | None:
    """Single LLM call — standard (Haiku-class) tier. Returns the
    optional-section headings the model wants included, or None on
    any parse/call failure (caller falls back to heuristic).

    Uses the streaming provider interface the artifact synthesizer
    already relies on, so this helper runs on the same provider
    registry + fallback chain as every other LLM call in the
    pipeline.
    """
    import json
    import time

    from cyrenza.llm.providers import BlockDelta, MessageEnd, get_provider, stream_model
    from cyrenza.llm.registry import (
        get_fallback_models,
        live_equivalent_model,
        resolve_model,
    )

    opt_payload = [
        {
            "heading": getattr(s, "heading", ""),
            "guidance": (getattr(s, "guidance", "") or "")[:300],
            "min_words": getattr(s, "min_words", 100),
        }
        for s in optional_sections
    ]
    findings_keys = [k for k, v in findings.items() if v]
    digest = {
        "findings_buckets_present": findings_keys,
        "narrative_excerpt": (narrative or "")[:800],
    }
    prompt = (
        "You are selecting which OPTIONAL sections to include in an "
        "enterprise artifact. Return STRICT JSON: "
        "{\"include\": [\"<heading>\", ...]}. Include a heading "
        "only when the findings genuinely support the section "
        "content — do NOT pad. An empty list is valid.\n\n"
        f"Optional sections:\n{json.dumps(opt_payload, indent=2)}\n\n"
        f"Findings digest:\n{json.dumps(digest, indent=2)}\n\n"
        "JSON response:"
    )

    primary = resolve_model(model_tier)
    models_to_try = [primary] + get_fallback_models(primary.provider)

    raw_text: str | None = None
    for model in models_to_try:
        try:
            # Redirect the billing-dead model id to the live equivalent so the
            # direct provider.stream() call never hits a dead provider (the
            # all-Bedrock config maps OpenAI tier models to Claude on Bedrock).
            # stream_with_fallback does this for the main loop.
            model = live_equivalent_model(model)
            provider = get_provider(model.provider)
            text_parts: list[str] = []
            started = time.monotonic()
            events = await stream_model(
                provider=provider,
                model=model,
                system_prompt="",
                messages=[{"role": "user", "content": prompt}],
                tools=None,
                temperature=0.0,
                max_tokens=min(400, model.max_output_tokens),
                egress_purpose="document_section_selection",
            )
            async for event in events:
                if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                    text_parts.append(event.text)
                elif isinstance(event, MessageEnd):
                    pass
            _ = time.monotonic() - started
            raw_text = "".join(text_parts).strip()
            if raw_text:
                break
        # rationale: defensive guard; failure is logged at this site, user path unaffected
        except Exception as exc:
            logger.debug(
                "optional_section_llm_provider_error",
                model=getattr(model, "model_id", "?"),
                error=str(exc)[:200],
            )
            continue
    if not raw_text:
        return None

    if raw_text.startswith("```"):
        parts = raw_text.split("```", 2)
        if len(parts) >= 2:
            raw_text = parts[1].strip()
        if raw_text.startswith("json"):
            raw_text = raw_text[4:].strip()
    try:
        parsed = json.loads(raw_text)
        include = parsed.get("include")
        if not isinstance(include, list):
            return None
        return [str(h) for h in include if h]
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception:
        return None


__all__ = [
    "FormatSuggestion",
    "pick_optional_sections",
    "pick_optional_sections_llm",
    "suggest_better_format",
]
