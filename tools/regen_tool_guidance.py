#!/usr/bin/env python3
"""Regenerate ``tool_usage_guidance`` across all 80 agent YAMLs (Tranche 6 Phase D, updated in Tranche 7).

Writes a standard decision matrix to every agent's
``tool_usage_guidance`` block so every agent speaks the same routing
language: vault_search for discovery + filename lookup,
vault_fetch_file for single-file read, vault_fetch_chunks for
query-scoped reads, vault_fetch_folder for quick overviews,
batch_process / vault_analyze_folder for ≥ 10 files.

Respects a ``# MANUAL`` marker on the preceding line — agents with
bespoke guidance keep their existing text. The script adds the
standard matrix to the END of any such manual guidance so the routing
rules still apply.

Usage:

* ``python tools/regen_tool_guidance.py`` — rewrite in-place.
* ``python tools/regen_tool_guidance.py --check`` — exit 1 if any
  agent YAML would change. Used by CI to prove drift is committed.
* ``python tools/regen_tool_guidance.py --dry-run`` — print proposed
  changes, don't write.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
AGENT_ROOT = REPO_ROOT / "cyrenza" / "agents" / "definitions"


STANDARD_TEMPLATE = """\
DECIDING WHICH TOOL TO USE FIRST:

- "Find information about X" / "What do we know about Y" →
  vault_search  (semantic + filename search; returns snippets and relevant passages)

- "Find the file named X" / "Locate CV_007" →
  vault_search  (filename + content hybrid; returns files with snippets)

- "Read file_id abc123" / "Extract all clauses from this contract" →
  vault_fetch_file(file_id=...)  (full content of ONE file; tabular for csv/xlsx)

- "Summarise this file about Y" / query-scoped read of a large PDF →
  vault_fetch_chunks(file_id=..., query=...)  (returns only top-K relevant chunks; file must be indexed)

- "Analyse the top candidates in this folder" / "Summarise every
  contract in the deal room" / ANY task across 10+ files →
  vault_analyze_folder  (shortcut) OR batch_process  (phase-by-phase)
  NEVER loop vault_fetch_file over many files — it's wasteful and
  produces thin analysis.

- "What's in this folder?" / quick overview →
  vault_fetch_folder(folder_id=...)  (fan-out, snippets only — NOT
  analysis; hard limit 100 files)

CHAIN PATTERNS:
- vault_search → vault_fetch_file(file_id)      # found the right file, read it
- vault_search → vault_fetch_file(file_id)   # found by name, read it
- vault_search → vault_fetch_chunks          # large PDF, scope to question
- vault_search → batch_process                  # discovered corpus, analyse all
- folder upload → vault_analyze_folder       # user uploads folder, deliver

CREATING THE FINAL DELIVERABLE — create_artifact (Phase-1 two-part model):

- Pass structured `findings` (key_metrics, tables, risks,
  recommendations, data_sources, assumptions) — that's the data the
  synthesis pass expands into a deep, audience-shaped document.
- Pass `narrative` — your chat analysis, used for tone/voice ONLY,
  never copied into the artifact verbatim.
- Pass `audience` — executive | board | client | internal_peer |
  regulator. Drives section structure + voice.
- Pass `artifact_type` (e.g. cv_shortlist, contract_review,
  diligence_summary) and `format` (docx | pdf | xlsx | pptx).
- Synthesis returns a 3-10× expansion of `findings` with inline
  citations on every numerical claim.

NEVER call create_artifact without `findings` for substantive
deliverables — synthesis fails loudly when there's nothing to expand.
"""


INDUSTRY_ADDONS = {
    "legal": (
        "LEGAL ROUTING:\n"
        "- Contract review across >5 contracts → vault_analyze_folder\n"
        "  (target_artifact_type: 'contract_risk_matrix')\n"
        "- Single-contract read for clause extraction → vault_fetch_file\n"
        "- Query-scoped read of one long contract → vault_fetch_chunks\n"
        "- Precedent / prior filings discovery → vault_search\n"
    ),
    "finance": (
        "FINANCE ROUTING:\n"
        "- Due diligence pack across many files → vault_analyze_folder\n"
        "  (target_artifact_type: 'diligence_summary')\n"
        "- Financial statement extraction → vault_fetch_file (auto-tabular for csv/xlsx)\n"
        "- Benchmarks / methodology lookups → vault_search\n"
    ),
    "insurance": (
        "INSURANCE ROUTING:\n"
        "- Claims file or policy bundle review → vault_analyze_folder\n"
        "- Single-policy clause read → vault_fetch_file\n"
        "- Query-scoped read of long policy PDF → vault_fetch_chunks\n"
        "- Regulatory / industry benchmarks → vault_search / web_search\n"
    ),
    "consulting": (
        "CONSULTING ROUTING:\n"
        "- Research-corpus digest across many sources → vault_analyze_folder\n"
        "- Single-deck / report read → vault_fetch_file\n"
        "- Market sizing + recent trends → web_search\n"
    ),
    "business": (
        "BUSINESS / HR ROUTING:\n"
        "- CV shortlist across a folder of candidates →\n"
        "  vault_analyze_folder(target_artifact_type='cv_shortlist')\n"
        "- Policy / handbook read → vault_fetch_file\n"
        "- Benchmark / best-practice discovery → vault_search\n"
    ),
    "marketing": (
        "MARKETING ROUTING:\n"
        "- Campaign-bundle audit across many assets → vault_analyze_folder\n"
        "- Single-brief or deck read → vault_fetch_file\n"
        "- Market / competitor research → web_search\n"
    ),
    "residential_real_estate": (
        "RES-RE ROUTING:\n"
        "- CMA across a folder of comparables → vault_analyze_folder\n"
        "- Single-listing / mandate read → vault_fetch_file\n"
        "- Suburb / market data → web_search\n"
    ),
    "commercial_real_estate": (
        "CRE ROUTING:\n"
        "- Deal-room diligence across many docs → vault_analyze_folder\n"
        "- Single-lease / OM read → vault_fetch_file\n"
        "- Market / comp research → vault_search + web_search\n"
    ),
}


def _industry_of(agent_file: Path) -> str:
    return agent_file.parent.name


def _has_manual_marker(content: str) -> bool:
    """True if the agent's YAML carries a ``# MANUAL`` comment next to
    its ``tool_usage_guidance`` block — operator opt-out marker."""
    return "# MANUAL" in content and "tool_usage_guidance" in content[
        max(0, content.find("# MANUAL") - 200):content.find("# MANUAL") + 200
    ]


def _compose_guidance(industry: str) -> str:
    addon = INDUSTRY_ADDONS.get(industry, "")
    body = STANDARD_TEMPLATE
    if addon:
        body = body + "\n" + addon
    # Indent every line by 2 spaces (YAML block-scalar child of the key).
    indented = "\n".join("  " + line for line in body.rstrip().splitlines())
    return f"tool_usage_guidance: |\n{indented}\n"


def _strip_existing_blocks(content: str) -> str:
    """Remove every ``tool_usage_guidance:`` block from the YAML.

    Handles all common shapes: ``|`` / ``>`` block scalars,
    double-quoted ``"..."`` (possibly multi-line with YAML's line-
    folding backslashes), single-quoted ``'...'``, and plain scalars.

    Strategy: find each line starting with ``tool_usage_guidance:`` at
    column 0, then consume everything up to the next top-level key
    (a line matching ``^\\w+:``) or end of file.
    """
    lines = content.splitlines(keepends=True)
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if re.match(r"^tool_usage_guidance:", line):
            # Consume the whole block.
            i += 1
            while i < len(lines):
                nxt = lines[i]
                # Stop at another top-level key (line starts with a
                # non-whitespace char and contains ':').
                if re.match(r"^[A-Za-z_][A-Za-z0-9_]*:", nxt):
                    break
                # Stop at end-of-document marker.
                if nxt.rstrip() in ("---", "..."):
                    break
                i += 1
            continue
        out.append(line)
        i += 1
    return "".join(out)


def _rewrite(content: str, industry: str) -> str:
    stripped = _strip_existing_blocks(content)
    if not stripped.endswith("\n"):
        stripped += "\n"
    # Trim any double blank lines created by the removal.
    while "\n\n\n" in stripped:
        stripped = stripped.replace("\n\n\n", "\n\n")
    return stripped.rstrip("\n") + "\n\n" + _compose_guidance(industry)


def _collect_agent_files() -> list[Path]:
    # Match the registry's scope: never touch archived / authoring-only
    # YAMLs. Regenerating those rewrites stale history and dirties the
    # working tree during test runs.
    skip = {"_archive_history", "_archetype_references", "_defaults", "_archived"}
    return sorted(
        p for p in AGENT_ROOT.rglob("*.yaml")
        if p.is_file() and not (skip & set(p.parts))
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="Exit non-zero if any file would change.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print proposed changes; don't write.")
    args = parser.parse_args()

    files = _collect_agent_files()
    changed: list[Path] = []
    skipped_manual: list[Path] = []

    for f in files:
        content = f.read_text()
        if _has_manual_marker(content):
            skipped_manual.append(f)
            continue
        industry = _industry_of(f)
        new = _rewrite(content, industry)
        if new != content:
            changed.append(f)
            if not args.check and not args.dry_run:
                f.write_text(new)

    if args.check:
        if changed:
            print(f"DRIFT: {len(changed)} agent YAML(s) differ from canonical:")
            for f in changed:
                print(f"  {f.relative_to(REPO_ROOT)}")
            return 1
        print(f"OK: {len(files)} agent YAMLs match canonical "
              f"(skipped {len(skipped_manual)} with # MANUAL marker)")
        return 0

    if args.dry_run:
        print(f"Would rewrite {len(changed)} of {len(files)} agent YAMLs "
              f"(skipped {len(skipped_manual)} with # MANUAL marker)")
        return 0

    print(f"Rewrote {len(changed)} of {len(files)} agent YAMLs "
          f"(skipped {len(skipped_manual)} with # MANUAL marker)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
