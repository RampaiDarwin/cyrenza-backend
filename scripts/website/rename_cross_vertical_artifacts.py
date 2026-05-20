#!/usr/bin/env python3
"""
rename_cross_vertical_artifacts.py — strip vertical-specific prefixes
from artifact display names that are produced by agents in OTHER
verticals.

Why: when `market_study_memo` is rendered as "CRE Market Study Memo"
on a residential, consulting, marketing, or business agent's
deliverable list, the page reads wrong. The artifact_id is correct
(it resolves to the same template_spec), but the display name carries
a CRE prefix it shouldn't.

This script renames the offending entries in the catalog YAMLs only.
artifact_ids are unchanged. Agent `produces:` lists are unchanged.
The only effect is that the rendered name becomes vertical-neutral.

Usage:
    python scripts/website/rename_cross_vertical_artifacts.py
    python scripts/website/rename_cross_vertical_artifacts.py --write
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ruamel.yaml import YAML

REPO = Path(__file__).resolve().parents[2]
CAT_ROOT = REPO / "cyrenza" / "tools" / "artifact_synthesis" / "catalog"
VERTICALS = (
    "legal", "finance", "insurance",
    "commercial_real_estate", "residential_real_estate",
    "consulting", "marketing", "business",
)


# (artifact_id) -> new vertical-neutral display name.
# Identified by the audit at scripts/website/audit_catalog_names.py.
RENAMES: dict[str, str] = {
    "closing_checklist":         "Closing Checklist",
    "loan_modification_memo":    "Loan Modification / Workout Memo",
    "market_study_memo":         "Market Study Memo",
    "portfolio_review_memo":     "Portfolio Review Memo",
    "refinance_analysis_memo":   "Refinance Analysis Memo",
    "regulatory_filing_memo":    "Regulatory Filing Memo",
    "value_capture_plan":        "Value Capture Plan",
}


def loadable_yaml() -> YAML:
    y = YAML()
    y.preserve_quotes = True
    y.width = 4096
    y.indent(mapping=2, sequence=2, offset=0)
    return y


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true",
                    help="apply the renames (default: dry-run)")
    args = ap.parse_args()

    yaml_rt = loadable_yaml()
    n_changes = 0
    files_touched: list[str] = []

    for v in VERTICALS:
        path = CAT_ROOT / f"{v}.yaml"
        data = yaml_rt.load(path.read_text())
        changed_here = False

        for section in ("document_types", "cross_vertical_types"):
            entries = data.get(section) or []
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                aid = entry.get("id")
                if aid not in RENAMES:
                    continue
                target = RENAMES[aid]
                current = entry.get("name", "")
                if current == target:
                    continue
                print(f"  [{v}/{section}]  {aid}  ::  "
                      f"'{current}'  →  '{target}'")
                entry["name"] = target
                changed_here = True
                n_changes += 1

        if changed_here:
            files_touched.append(v)
            if args.write:
                with path.open("w") as fh:
                    yaml_rt.dump(data, fh)

    print()
    print(f"files touched: {len(files_touched)}  ({', '.join(files_touched)})")
    print(f"total renames: {n_changes}")
    if not args.write:
        print("\n(dry-run — pass --write to apply)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
