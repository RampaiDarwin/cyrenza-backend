"""Gate 6 — Benchmark coverage.

Cyrenza claims it can be Harvey-class across all 8 verticals. That
claim is only credible if every vertical has at least one named
competitor profile we can run head-to-head against.

This gate enforces the COVERAGE side of the benchmark gate. The
ACTUAL win-rate side runs nightly via
``scripts/run_competitive_baseline.py`` and persists scores to
``BenchmarkRunRow`` (migration 059); this CI gate validates the
infrastructure that makes the nightly run possible.

Specifically:

  * Every Cyrenza vertical (legal, finance, insurance,
    commercial_real_estate, residential_real_estate, consulting,
    marketing, business) is named by at least 2 competitor profiles
    in ``COMPETITOR_PROFILES`` — one specialist proxy AND the
    frontier_baseline.
  * Every competitor profile has a non-empty system prompt.
  * Every profile's ``verticals`` tuple values are from the canonical
    set (no typos).
"""
from __future__ import annotations

import pytest

from cyrenza.eval.competitive_eval import COMPETITOR_PROFILES


CYRENZA_VERTICALS: frozenset[str] = frozenset({
    "legal",
    "finance",
    "insurance",
    "commercial_real_estate",
    "residential_real_estate",
    "consulting",
    "marketing",
    "business",
})


# Minimum number of competitor profiles per vertical. Today's bar:
# at least 2 — a specialist proxy AND the frontier baseline. Raised
# to 3+ once direct competitor APIs land for verticals that have
# them (Harvey direct for legal, etc.).
MIN_COMPETITORS_PER_VERTICAL: int = 2


def test_every_vertical_has_minimum_competitor_coverage():
    """Every Cyrenza vertical must have ≥N competitor profiles in
    COMPETITOR_PROFILES. The nightly benchmark cannot run a real
    head-to-head for a vertical without a comp.
    """
    per_vertical: dict[str, list[str]] = {v: [] for v in CYRENZA_VERTICALS}
    for cid, prof in COMPETITOR_PROFILES.items():
        for v in prof.verticals:
            if v in per_vertical:
                per_vertical[v].append(cid)
    failures: list[str] = []
    for vertical, profiles in per_vertical.items():
        if len(profiles) < MIN_COMPETITORS_PER_VERTICAL:
            failures.append(
                f"{vertical}: {len(profiles)} competitor(s) "
                f"({profiles}) — floor {MIN_COMPETITORS_PER_VERTICAL}"
            )
    print(
        "\n[benchmark-coverage] competitor count per vertical:\n  "
        + "\n  ".join(
            f"{v}: {len(per_vertical[v])} ({per_vertical[v]})"
            for v in sorted(CYRENZA_VERTICALS)
        )
    )
    assert not failures, (
        "Verticals below competitor-coverage floor:\n  - "
        + "\n  - ".join(failures)
    )


def test_every_competitor_has_non_empty_system_prompt():
    """A profile without a system prompt can't produce a competitor
    response — the proxy invocation would fall through to a null
    prompt and bias the head-to-head."""
    failures: list[str] = []
    for cid, prof in COMPETITOR_PROFILES.items():
        if not prof.proxy_system_prompt or len(prof.proxy_system_prompt.strip()) < 100:
            failures.append(
                f"{cid}: proxy_system_prompt is "
                f"{len(prof.proxy_system_prompt or '')} chars (min 100)"
            )
    assert not failures, (
        "Competitor profiles with insufficient system prompts:\n  - "
        + "\n  - ".join(failures)
    )


def test_every_competitor_vertical_is_canonical():
    """No typos in `verticals` tuples — must use Cyrenza's canonical
    vertical names. A typo here means the benchmark runner can't
    join the profile to a Cyrenza agent."""
    failures: list[str] = []
    for cid, prof in COMPETITOR_PROFILES.items():
        for v in prof.verticals:
            if v not in CYRENZA_VERTICALS:
                failures.append(
                    f"{cid}: declares vertical '{v}' which is not "
                    f"in the canonical set {sorted(CYRENZA_VERTICALS)}"
                )
    assert not failures, (
        "Competitor profiles with non-canonical verticals:\n  - "
        + "\n  - ".join(failures)
    )


def test_frontier_baseline_covers_all_verticals():
    """The frontier baseline is the universal reference comp — it
    must list every vertical so the nightly benchmark always has
    SOMETHING to compare each agent against."""
    fb = COMPETITOR_PROFILES.get("frontier_baseline")
    assert fb is not None, "frontier_baseline profile must exist"
    missing = sorted(CYRENZA_VERTICALS - set(fb.verticals))
    assert not missing, (
        f"frontier_baseline missing verticals: {missing}"
    )
