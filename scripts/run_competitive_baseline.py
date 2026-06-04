#!/usr/bin/env python3
"""Run the Phase 8 verification gate #3 — competitive baseline.

Usage:
  python scripts/run_competitive_baseline.py legal competitive_legal_5prompt
  python scripts/run_competitive_baseline.py finance competitive_finance_5prompt

Real LLM calls will be made for Cyrenza + every competitor profile that
serves the requested vertical. Costs scale with prompts × competitors.
For the 5-prompt smoke set: ~5 prompts × (1 Cyrenza + 3 competitors) =
~20 frontier-model calls + 20 judge calls = roughly $4-8 on Opus tier.

Outputs:
  - JSON report → docs/architecture/competitive_baselines/{vertical}_{dataset_id}_{ISO_date}.json
  - Console summary
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vertical", help="e.g. legal, finance")
    parser.add_argument("dataset_id", help="e.g. competitive_legal_5prompt")
    parser.add_argument(
        "--competitors", nargs="*",
        help="Subset of competitor_ids; defaults to all for vertical",
    )
    args = parser.parse_args()

    # Initialise registry
    import cyrenza.agents.registry as reg_module
    from cyrenza.agents.registry import AgentRegistry
    reg = AgentRegistry("cyrenza/agents/definitions")
    reg.load()
    reg_module._registry = reg

    from cyrenza.eval.competitive_eval import run_competitive_baseline

    summary = await run_competitive_baseline(
        vertical=args.vertical,
        dataset_id=args.dataset_id,
        competitors=args.competitors,
    )

    # Write report
    out_dir = Path("docs/architecture/competitive_baselines")
    out_dir.mkdir(parents=True, exist_ok=True)
    iso = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    out_file = out_dir / f"{args.vertical}_{args.dataset_id}_{iso}.json"
    out_file.write_text(json.dumps(summary.to_dict(), indent=2))

    # Console summary
    print(f"\nCompetitive Baseline — {args.vertical} ({args.dataset_id})")
    print("=" * 70)
    print(f"Cyrenza agent: {summary.cyrenza_agent_id}")
    print(f"Prompts: {summary.n_prompts}")
    print(f"Cyrenza mean composite: {summary.cyrenza_mean_composite:.3f}")
    print()
    print(f"{'Competitor':<25} {'Mean':<10} {'Cyrenza Win Rate'}")
    print("-" * 70)
    for cid in summary.competitors:
        mean = summary.competitor_mean_composites.get(cid, 0.0)
        wr = summary.per_competitor_win_rate.get(cid, 0.0)
        print(f"{cid:<25} {mean:<10.3f} {wr:.1%}")
    print()
    print(f"Report saved: {out_file}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
