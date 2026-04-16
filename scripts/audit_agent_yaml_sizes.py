#!/usr/bin/env python3
"""Agent YAML size audit (Tranche 7).

Prints median / p90 / p99 / max lines per industry and flags outliers
that exceed 5x the fleet median. Used by operators to plan YAML
diet rounds and by the hygiene test (``tests/test_agent_yaml_hygiene.py``)
as the regression fence.

Usage:

* ``python scripts/audit_agent_yaml_sizes.py`` — fleet overview
* ``python scripts/audit_agent_yaml_sizes.py --industry marketing`` — single industry
* ``python scripts/audit_agent_yaml_sizes.py --flag-outliers`` — exit 1 if any
  agent >= 5x the fleet median
"""

from __future__ import annotations

import argparse
import statistics
import sys
from collections import defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
AGENT_ROOT = REPO_ROOT / "cyrenza" / "agents" / "definitions"
OUTLIER_MULTIPLE = 5.0


def _count_lines(path: Path) -> int:
    with path.open("r") as f:
        return sum(1 for _ in f)


def collect_sizes() -> dict[Path, int]:
    return {
        p: _count_lines(p)
        for p in sorted(AGENT_ROOT.rglob("*.yaml"))
        if p.is_file()
    }


def _industry(p: Path) -> str:
    return p.parent.name


def _stats(values: list[int]) -> dict[str, float]:
    if not values:
        return {"count": 0, "median": 0, "p90": 0, "p99": 0, "max": 0, "min": 0}
    sv = sorted(values)
    n = len(sv)
    return {
        "count": n,
        "median": statistics.median(sv),
        "p90": sv[int(n * 0.9)] if n >= 10 else sv[-1],
        "p99": sv[int(n * 0.99)] if n >= 100 else sv[-1],
        "max": max(sv),
        "min": min(sv),
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--industry", default=None,
                   help="Restrict output to a single industry.")
    p.add_argument("--flag-outliers", action="store_true",
                   help="Exit 1 if any agent exceeds 5x the fleet median.")
    p.add_argument("--top", type=int, default=10,
                   help="Show top-N largest agents (default 10).")
    args = p.parse_args()

    sizes = collect_sizes()
    if not sizes:
        print("No agent YAMLs found.", file=sys.stderr)
        return 1

    fleet_median = statistics.median(sizes.values())
    outlier_threshold = fleet_median * OUTLIER_MULTIPLE

    # Fleet overview
    fleet = list(sizes.values())
    print("=" * 60)
    print("Fleet-wide")
    print("=" * 60)
    for k, v in _stats(fleet).items():
        print(f"  {k:>8}: {int(v) if k != 'count' else v}")
    print(f"  5x median (outlier threshold): {int(outlier_threshold)}")

    # Per-industry
    by_ind: dict[str, list[int]] = defaultdict(list)
    for path, n in sizes.items():
        by_ind[_industry(path)].append(n)

    print()
    print("Per industry:")
    for ind in sorted(by_ind):
        if args.industry and ind != args.industry:
            continue
        s = _stats(by_ind[ind])
        print(f"  {ind:>30} n={s['count']:>3}  median={int(s['median']):>5}  "
              f"p90={int(s['p90']):>5}  max={int(s['max']):>5}")

    # Top N largest
    print()
    print(f"Top {args.top} largest (fleet-wide):")
    for path, n in sorted(sizes.items(), key=lambda x: -x[1])[: args.top]:
        marker = " !!" if n >= outlier_threshold else ""
        print(f"  {n:>6}  {path.relative_to(REPO_ROOT)}{marker}")

    # Outlier flag
    outliers = [(p, n) for p, n in sizes.items() if n >= outlier_threshold]
    if args.flag_outliers and outliers:
        print()
        print(f"OUTLIERS: {len(outliers)} agent(s) exceed "
              f"{OUTLIER_MULTIPLE}x fleet median "
              f"({int(outlier_threshold)} lines):")
        for p, n in outliers:
            print(f"  {n:>6}  {p.relative_to(REPO_ROOT)}")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
