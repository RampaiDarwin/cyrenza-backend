"""Cross-document intelligence — statistical, comparative, and insight layers."""

from __future__ import annotations

import hashlib
import json
from statistics import mean, median, stdev
from typing import Any

import structlog

from cyrenza.tools.batch.models import (
    EXTRACTED_META_FIELDS,
    ComparisonMatrix,
    CrossDocumentIntelligence,
    DocumentResult,
    ExtractionPlan,
    StatisticalSummary,
)

logger = structlog.get_logger(__name__)

MIN_DOCS_FOR_ANALYSIS = 5


def statistical_analysis(
    results: list[DocumentResult],
    plan: ExtractionPlan,
) -> StatisticalSummary:
    """Compute field distributions, frequencies, completeness, and flags."""
    successful = [r for r in results if r.extracted_data]
    if len(successful) < MIN_DOCS_FOR_ANALYSIS:
        return StatisticalSummary({}, {}, {}, [])

    all_fields: set[str] = set()
    for r in successful:
        data = (r.extracted_data or {}).get("extracted_fields", r.extracted_data or {})
        if isinstance(data, dict):
            all_fields.update(k for k in data if k not in EXTRACTED_META_FIELDS)

    flags: list[dict[str, Any]] = []
    field_distributions: dict[str, dict[str, float]] = {}
    categorical_frequencies: dict[str, dict[str, int]] = {}

    for fname in all_fields:
        numeric_values: list[tuple[DocumentResult, float]] = []
        string_values: list[str] = []
        docs_with_field = 0
        for r in successful:
            data = (r.extracted_data or {}).get("extracted_fields", r.extracted_data or {})
            if not isinstance(data, dict):
                continue
            v = data.get(fname)
            if v is not None:
                docs_with_field += 1
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    numeric_values.append((r, float(v)))
                elif isinstance(v, str) and v.strip():
                    string_values.append(v.strip())

        coverage = docs_with_field / len(successful) if successful else 0
        if coverage > 0.8:
            for r in successful:
                data = (r.extracted_data or {}).get("extracted_fields", r.extracted_data or {})
                if isinstance(data, dict) and data.get(fname) is None:
                    flags.append({"type": "missing_field", "file_id": r.file_id,
                        "filename": r.filename, "field": fname,
                        "message": f"'{fname}' present in {coverage:.0%} of docs but missing"})

        if len(numeric_values) >= 3:
            nums = [v for _, v in numeric_values]
            med = median(nums)
            field_distributions[fname] = {
                "min": min(nums), "max": max(nums), "mean": round(mean(nums), 2),
                "median": round(med, 2), "count": len(nums),
                "stddev": round(stdev(nums), 2) if len(nums) >= 2 else 0.0}
            if med != 0:
                for r, v in numeric_values:
                    if v > med * 10 or (med > 0 and v < med / 10):
                        flags.append({"type": "outlier_value", "file_id": r.file_id,
                            "filename": r.filename, "field": fname, "value": v,
                            "median": med, "message": f"{v} far from median {med}"})
        if string_values:
            freq: dict[str, int] = {}
            for sv in string_values:
                key = sv[:100].lower()
                freq[key] = freq.get(key, 0) + 1
            categorical_frequencies[fname] = freq

    # Duplicate detection
    seen_hashes: dict[str, str] = {}
    for r in successful:
        data = (r.extracted_data or {}).get("extracted_fields", r.extracted_data or {})
        if not isinstance(data, dict):
            continue
        kf = sorted(
            (k, str(v)) for k, v in data.items()
            if k not in EXTRACTED_META_FIELDS and v is not None
        )
        if not kf:
            continue
        # MD5 is used only as a fast, stable deduplication fingerprint. It is
        # not a signature, credential, or integrity boundary.
        h = hashlib.md5(
            str(kf).encode(), usedforsecurity=False,
        ).hexdigest()
        if h in seen_hashes:
            flags.append({"type": "potential_duplicate", "file_id": r.file_id,
                "filename": r.filename, "duplicate_of": seen_hashes[h],
                "message": f"Identical extraction to {seen_hashes[h]}"})
        else:
            seen_hashes[h] = r.file_id

    completeness_by_doc = {
        r.file_id: r.completeness_score
        for r in successful
        if r.completeness_score is not None
    }

    # Confidence aggregation
    conf_agg: dict[str, list[float]] = {}
    for r in successful:
        for fn, score in r.confidence.items():
            conf_agg.setdefault(fn, []).append(score)
    for fn, scores in conf_agg.items():
        field_distributions[f"{fn}_confidence"] = {
            "mean": round(mean(scores), 2), "min": round(min(scores), 2),
            "count": len(scores)}

    if flags:
        logger.info("statistical_flags", count=len(flags),
                     documents=len({f["file_id"] for f in flags}))
    return StatisticalSummary(field_distributions, categorical_frequencies,
                              completeness_by_doc, flags)


def comparative_matrix(
    results: list[DocumentResult], plan: ExtractionPlan,
) -> ComparisonMatrix:
    """Build a document-vs-field comparison grid with rankings."""
    successful = [r for r in results if r.extracted_data]
    if len(successful) < MIN_DOCS_FOR_ANALYSIS:
        return ComparisonMatrix(fields=[], documents=[], grid=[])

    field_set: set[str] = set()
    for r in successful:
        data = (r.extracted_data or {}).get("extracted_fields", r.extracted_data or {})
        if isinstance(data, dict):
            for k, v in data.items():
                if (
                    k not in EXTRACTED_META_FIELDS
                    and isinstance(v, (int, float, str))
                    and not isinstance(v, bool)
                ):
                    field_set.add(k)

    fields = sorted(field_set)
    documents = [{"file_id": r.file_id, "filename": r.filename} for r in successful]
    grid: list[list[Any]] = []
    for r in successful:
        data = (r.extracted_data or {}).get("extracted_fields", r.extracted_data or {})
        row: list[Any] = []
        for f in fields:
            v = data.get(f) if isinstance(data, dict) else None
            if isinstance(v, (list, dict)):
                v = str(v)[:100]
            row.append(v)
        grid.append(row)

    rankings: dict[str, list[str]] = {}
    for ci, f in enumerate(fields):
        scored = [(successful[ri].file_id, float(grid[ri][ci]))
                  for ri in range(len(successful))
                  if isinstance(grid[ri][ci], (int, float))]
        if len(scored) >= 3:
            scored.sort(key=lambda x: -x[1])
            rankings[f] = [fid for fid, _ in scored]
    return ComparisonMatrix(fields=fields, documents=documents, grid=grid, rankings=rankings)


async def insight_synthesis(
    results: list[DocumentResult], plan: ExtractionPlan,
    statistical: StatisticalSummary, comparative: ComparisonMatrix,
    agent_prompt: str = "",
) -> dict[str, list[str]]:
    """Generate cross-document insights via a single LLM call."""
    successful = [r for r in results if r.extracted_data]
    if len(successful) < MIN_DOCS_FOR_ANALYSIS:
        return {"patterns": [], "anomalies": [], "recommendations": []}

    from cyrenza.tools.batch.prompts import build_insight_prompt, strip_json_fences
    completeness_values = [
        v for v in statistical.completeness_by_document.values() if v is not None
    ]
    stat_highlights = json.dumps({
        "distributions": {k: v for k, v in statistical.field_distributions.items()
                          if not k.endswith("_confidence")},
        "top_flags": statistical.consistency_flags[:10],
        "avg_completeness": round(mean(completeness_values), 2)
            if completeness_values else None,
    }, default=str, indent=1)
    comp_highlights = json.dumps({
        "fields_compared": comparative.fields[:20],
        "top_rankings": {k: v[:5] for k, v in comparative.rankings.items()},
        "document_count": len(comparative.documents),
    }, default=str, indent=1)
    sample_data = json.dumps([{"filename": r.filename, "data": r.extracted_data}
        for r in successful[:3]], default=str, indent=1)[:5000]

    system_prompt, user_prompt = build_insight_prompt(
        stat_highlights, comp_highlights, sample_data, agent_prompt)

    try:
        from cyrenza.llm.providers import BlockDelta, get_provider
        from cyrenza.llm.registry import live_equivalent_model, resolve_model
        # Redirect the billing-dead model id to the live equivalent so the
        # direct provider.stream() call never hits a dead provider (the
        # all-Bedrock config maps the OpenAI standard-tier model to Claude on
        # Bedrock). stream_with_fallback does this for the main loop.
        model = live_equivalent_model(resolve_model("standard"))
        provider = get_provider(model.provider)
        # Tier F1 — cache the insight-synthesis system prompt. In the
        # pyramid reduce (E2) this runs once per cluster, so every
        # cluster after the first hits the Anthropic cache.
        cacheable_system: str | list[dict[str, Any]] = system_prompt
        if getattr(model, "supports_prompt_cache", False):
            from cyrenza.llm.cache_control import (
                build_cacheable_system_prompt,
            )
            cacheable_system = build_cacheable_system_prompt(
                cached_prefix=system_prompt,
            )
        response_text = ""
        async for event in provider.stream(
            model=model, system_prompt=cacheable_system,
            messages=[{"role": "user", "content": user_prompt}],
            tools=None, temperature=0.2, max_tokens=2048,
        ):
            if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                response_text += event.text
        parsed = json.loads(strip_json_fences(response_text))
        return {"patterns": parsed.get("patterns", [])[:15],
                "anomalies": parsed.get("anomalies", [])[:15],
                "recommendations": parsed.get("recommendations", [])[:15]}
    # rationale: cross-intel layer best-effort; statistical layer always ships even if insight layer fails
    except Exception as e:
        logger.warning("insight_synthesis_failed", error=str(e))
        return {"patterns": [], "anomalies": [], "recommendations": []}


async def run_cross_document_intelligence(
    results: list[DocumentResult], plan: ExtractionPlan, agent_prompt: str = "",
) -> CrossDocumentIntelligence:
    """Run all 3 intelligence layers. Partial results on failure."""
    if sum(1 for r in results if r.extracted_data) < MIN_DOCS_FOR_ANALYSIS:
        return CrossDocumentIntelligence()

    stat: StatisticalSummary | None = None
    try:
        stat = statistical_analysis(results, plan)
    # rationale: cross-intel layer best-effort; statistical layer always ships even if insight layer fails
    except Exception as e:
        logger.warning("statistical_analysis_failed", error=str(e))

    comp: ComparisonMatrix | None = None
    try:
        comp = comparative_matrix(results, plan)
    # rationale: cross-intel layer best-effort; statistical layer always ships even if insight layer fails
    except Exception as e:
        logger.warning("comparative_matrix_failed", error=str(e))

    insights: dict[str, list[str]] | None = None
    if stat and comp:
        try:
            insights = await insight_synthesis(results, plan, stat, comp, agent_prompt)
        # rationale: cross-intel layer best-effort; statistical layer always ships even if insight layer fails
        except Exception as e:
            logger.warning("insight_synthesis_failed", error=str(e))
    return CrossDocumentIntelligence(statistical=stat, comparative=comp, insights=insights)
