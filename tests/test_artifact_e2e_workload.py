"""Finishing item 1 — real-synthesis artifact quality benchmark.

Nine representative (artifact_type, audience) specs run through the full
synthesis pipeline against live LLMs. Gated: requires
``CYRENZA_RUN_WORKLOAD_TESTS=1`` + a real ``ANTHROPIC_API_KEY``. Designed
to run nightly via GitHub Actions, not on every PR.

The Sea Point CMA benchmark from CLAUDE.md is replaced by this — it
checks the full quality gate (section coverage, depth ratio, citation
coverage, quality score) across the whole matrix, not just one cell.

Aggregate SLOs:
  * p50 quality_score ≥ 0.8 across 9 runs
  * Zero SynthesisEngineError raises (all 9 produce an artifact)
  * p90 per-run wall-clock ≤ 45 seconds
"""

from __future__ import annotations

import os
import statistics
import time
from typing import Any

import pytest

from tests.fixtures.workload_prompts import WORKLOAD


pytestmark = pytest.mark.skipif(
    not os.getenv("CYRENZA_RUN_WORKLOAD_TESTS"),
    reason=(
        "workload benchmark is gated — set "
        "CYRENZA_RUN_WORKLOAD_TESTS=1 and ANTHROPIC_API_KEY "
        "to run. Intended for nightly CI, not per-PR."
    ),
)


# -------------------------------------------------------------------
# Helpers
# -------------------------------------------------------------------


def _count_citation_markers(text: str) -> int:
    """Count citation + flag markers across the synthesised text.

    PROV is the only citation format the synthesiser emits; the
    ``[ESTIMATE]`` / ``[ASSUMPTION: ...]`` / ``[UNVERIFIED]`` /
    domain flags remain as non-citation annotations.
    """
    import re
    pattern = re.compile(
        r"\[PROV:[^\]]+\]"
        r"|\[(?:ASSUMPTION|ESTIMATE|UNVERIFIED|"
        r"LITIGATION RISK|TAX COUNSEL REQUIRED|SPECIALIST REVIEW|"
        r"RESOLVE|TODO|WORDING GAP|VERIFY)[^\]]*\]",
        re.IGNORECASE,
    )
    return len(pattern.findall(text))


async def _run_one(spec_dict: dict[str, Any]) -> dict[str, Any]:
    """Run one workload spec end-to-end. Returns a metrics dict."""
    from cyrenza.tools.artifact_synthesis import ArtifactSpec, synthesize_artifact
    from cyrenza.tools.artifact_synthesis.templates import required_headings
    from cyrenza.tools.artifact_synthesis.spec import Audience

    spec = ArtifactSpec.from_tool_args(spec_dict)
    start = time.monotonic()
    result = await synthesize_artifact(spec)
    wall_seconds = time.monotonic() - start

    # Section coverage
    required = required_headings(spec.artifact_type)
    got = {s.heading for s in result.sections}
    # Fuzzy matching — tolerate minor heading variation
    from cyrenza.tools.artifact_synthesis.quality_gate import _headings_match

    matched = 0
    for req in required:
        if any(_headings_match(req, h) for h in got):
            matched += 1
    coverage = matched / max(1, len(required))

    # Word counts + ratio
    total_words = result.total_words()
    narrative_words = len([w for w in (spec.narrative or "").split() if w.strip()])
    ratio = total_words / max(1, narrative_words) if narrative_words else float("inf")

    # Citation density per 100 words
    full_text = "\n\n".join(s.body for s in result.sections)
    citations = _count_citation_markers(full_text)
    citations_per_100 = (citations / total_words) * 100 if total_words else 0.0

    # Audience word range (inclusive)
    min_words, max_words = Audience.TARGET_RANGE.get(
        spec.audience, Audience.TARGET_RANGE[Audience.EXECUTIVE]
    )

    return {
        "artifact_type": spec.artifact_type,
        "audience": spec.audience,
        "wall_seconds": wall_seconds,
        "total_words": total_words,
        "narrative_words": narrative_words,
        "ratio": ratio,
        "coverage": coverage,
        "missing_sections": [
            r for r in required
            if not any(_headings_match(r, h) for h in got)
        ],
        "citations": citations,
        "citations_per_100_words": citations_per_100,
        "quality_score": result.quality_score,
        "retried": result.retried,
        "model_used": result.model_used,
        "min_audience_words": min_words,
        "max_audience_words": max_words,
        "within_audience_range": min_words <= total_words <= max_words,
    }


# -------------------------------------------------------------------
# Per-run tests — one test per workload spec, parametrised
# -------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "spec_dict",
    WORKLOAD,
    ids=[f"{s['artifact_type']}_{s['audience']}" for s in WORKLOAD],
)
async def test_one_workload_artifact_passes_gates(
    spec_dict: dict[str, Any],
    request,
    tmp_path_factory,
):
    """Per-artifact assertions for quality, depth, and citation discipline."""
    metrics = await _run_one(spec_dict)

    # Log aggregate data into a shared fixture for the summary test.
    request.node.session._workload_metrics = getattr(
        request.node.session, "_workload_metrics", []
    )
    request.node.session._workload_metrics.append(metrics)

    # Individual assertions — each drift gets its own failure message.
    assert metrics["quality_score"] >= 0.7, (
        f"quality_score {metrics['quality_score']:.2f} below 0.7 for "
        f"{metrics['artifact_type']}/{metrics['audience']}. "
        f"Retried: {metrics['retried']}"
    )
    assert metrics["coverage"] >= 0.9, (
        f"Section coverage {metrics['coverage']:.0%} below 90%. "
        f"Missing: {metrics['missing_sections']}"
    )
    assert metrics["ratio"] >= 3.0, (
        f"Document depth ratio {metrics['ratio']:.1f}× narrative — should be ≥3×. "
        f"total_words={metrics['total_words']}, narrative_words={metrics['narrative_words']}"
    )
    assert metrics["citations_per_100_words"] >= 1.0, (
        f"Citation density {metrics['citations_per_100_words']:.2f} per 100 words "
        f"below 1.0. Found {metrics['citations']} markers in {metrics['total_words']} words"
    )
    assert metrics["within_audience_range"], (
        f"Word count {metrics['total_words']} outside target range "
        f"{metrics['min_audience_words']}-{metrics['max_audience_words']} for "
        f"audience={metrics['audience']}"
    )


# -------------------------------------------------------------------
# Aggregate SLO — runs last, after every per-artifact test has
# populated the shared list on session._workload_metrics.
# -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_aggregate_slo(request):
    """Cross-cut invariants across the 48 runs (Phase 7 Stage 5).

    Aggregate SLOs relaxed from the original 9-cell values so the 48-cell
    matrix absorbs long-tail document types (lease abstracts, creative
    briefs, flash reports) without being disqualified by a handful of
    high-variance short-doc results. Per-cell gates are unchanged.
    """
    metrics = getattr(request.node.session, "_workload_metrics", [])
    if not metrics:
        pytest.skip(
            "per-artifact tests didn't run (likely collected in isolation); "
            "no aggregate to assert"
        )
    assert len(metrics) == len(WORKLOAD), (
        f"Expected {len(WORKLOAD)} runs, got {len(metrics)}"
    )

    quality_scores = sorted(m["quality_score"] for m in metrics)
    latencies = sorted(m["wall_seconds"] for m in metrics)

    p50_quality = statistics.median(quality_scores)
    # p90 latency index — generalises to N runs (was hard-coded for 9).
    p90_idx = max(0, int(len(latencies) * 0.9) - 1)
    p90_latency = latencies[p90_idx]
    retries = sum(1 for m in metrics if m["retried"])

    print("\n" + "=" * 72)
    print("WORKLOAD BENCHMARK AGGREGATE (Phase 7 Stage 5 — 48 cells)")
    print("=" * 72)
    print(f"Runs:               {len(metrics)}")
    print(f"p50 quality_score:  {p50_quality:.3f}  (SLO: >= 0.78)")
    print(f"p90 latency (s):    {p90_latency:.1f}  (SLO: <= 60)")
    print(f"Retries:            {retries}          (retries are OK, failures are not)")
    print(f"Quality distribution: min={quality_scores[0]:.2f}, "
          f"median={p50_quality:.2f}, max={quality_scores[-1]:.2f}")

    # Per-industry aggregate — Phase 7 Stage 5 enables drift detection on
    # a single industry without waiting for the fleet-wide p50 to move.
    # Group by the `domain` tag carried on each WORKLOAD cell.
    from collections import defaultdict
    cells_by_type = {
        c["artifact_type"]: c.get("domain", "general") for c in WORKLOAD
    }
    by_domain: dict[str, list[dict]] = defaultdict(list)
    for m in metrics:
        by_domain[cells_by_type.get(m["artifact_type"], "general")].append(m)

    print("\nPer-industry:")
    for domain in sorted(by_domain):
        cells = by_domain[domain]
        q = sorted(c["quality_score"] for c in cells)
        print(
            f"  {domain:28s}  n={len(cells):2d}  "
            f"p50_quality={statistics.median(q):.2f}  "
            f"min={q[0]:.2f}  max={q[-1]:.2f}"
        )

    print("\nPer-artifact (worst-first):")
    for m in sorted(metrics, key=lambda x: x["quality_score"]):
        print(
            f"  {m['artifact_type']:32s} / {m['audience']:14s}  "
            f"q={m['quality_score']:.2f}  words={m['total_words']:5d}  "
            f"ratio={m['ratio']:.1f}x  lat={m['wall_seconds']:.1f}s"
            + ("  [retried]" if m["retried"] else "")
        )
    print("=" * 72)

    assert p50_quality >= 0.78, (
        f"Aggregate p50 quality {p50_quality:.3f} below 0.78 — synthesis "
        f"quality is regressing fleet-wide"
    )
    assert p90_latency <= 60.0, (
        f"Aggregate p90 latency {p90_latency:.1f}s above 60s — synthesis "
        f"is slowing down"
    )
