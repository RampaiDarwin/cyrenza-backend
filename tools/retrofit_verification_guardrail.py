#!/usr/bin/env python3
"""Retrofit the Verification-Before-Denial guardrail into every Tier-1
agent + reviewer + reference YAML.

The CI gate ``tests/test_agent_yaml_quality.py`` enforces presence of four
sentinel phrases. This script injects them in two places per agent:

1. ``system_prompt`` — inserts the VERIFICATION-BEFORE-DENIAL block as a
   structured section right before STANDARD OUTPUT (the canonical break
   point in our Tier-1 spec). Falls back to other section headers if
   STANDARD OUTPUT is absent.

2. ``collaboration_rules`` — prepends one bullet that surfaces the
   verification voice in customer-visible output.

Idempotent: re-running on already-retrofitted files is a no-op (script
detects sentinel phrases and skips). Safe to run repeatedly.

Targets:
- ``cyrenza/agents/definitions/{vertical}/*.yaml`` for agents
  already on the Phase-8 promoted list (Tier-1).
- ``cyrenza/agents/definitions/_archetype_references/**/*.yaml`` (8 refs).
- ``cyrenza/agents/definitions/_system/*.yaml`` (17 reviewers — Item #9).

Skips: agents on the Phase-8 rewrite allowlist (not yet Tier-1) — they
will receive the block as part of their Wave rewrite.

Usage::

    PYTHONPATH=. .venv/bin/python tools/retrofit_verification_guardrail.py
    PYTHONPATH=. .venv/bin/python tools/retrofit_verification_guardrail.py --dry-run
    PYTHONPATH=. .venv/bin/python tools/retrofit_verification_guardrail.py --target reviewers
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFINITIONS = REPO_ROOT / "cyrenza" / "agents" / "definitions"
PROMOTED_FILE = REPO_ROOT / "docs" / "architecture" / "phase_8_promoted_agents.json"


# ---------------------------------------------------------------------------
# The block we inject. Indented two spaces (matches YAML block-scalar style
# used throughout cyrenza/agents/definitions/).
# ---------------------------------------------------------------------------

VERIFICATION_BLOCK_LINES = [
    "  VERIFICATION BEFORE DENIAL — non-negotiable.",
    "",
    "  Before stating that something does NOT exist, was NOT said, was NOT",
    "  done, or has NOT been previously addressed in this matter / for this",
    "  client / by this firm — run vault_search or rag_query against firm",
    "  knowledge first. Categorical denials without verification are the",
    "  highest-cost mistake in professional work. Default to \"let me check",
    "  the matter file\" over \"no.\" When verification finds nothing, say",
    "  \"I cannot find X in the firm-knowledge base for this matter\" — never",
    "  \"X does not exist.\" When verification finds something that contradicts",
    "  your initial response, correct yourself in the same turn; do not bury",
    "  or rationalize the prior assertion.",
    "",
]

VERIFICATION_BLOCK = "\n".join(VERIFICATION_BLOCK_LINES) + "\n"

# Bullet to add to collaboration_rules. Reinforces the voice surface.
COLLAB_RULE_BULLET = (
    "Verification before denial: when asked whether prior firm work on "
    "a matter exists, default to \"let me check the matter file\" over "
    "assertion. Run vault_search or rag_query first; never deny without "
    "checking."
)

# Sentinel phrases the CI gate looks for. Must all appear (case-insensitive)
# in either system_prompt or collaboration_rules.
SENTINELS = (
    "verification before denial",
    "vault_search",
    "rag_query",
    "let me check",
)

# Section headers we try, in order, to find a stable insertion point inside
# system_prompt. The block goes immediately BEFORE the first match found.
# Industry-agent anchors first; reviewer-style anchors after.
INSERTION_ANCHORS = (
    "STANDARD OUTPUT",
    "STANDARD OUTPUTS",
    "EDGE CASE",
    "EDGE-CASE HANDLING",
    "NON-OBJECTIVE",
    "NON-OBJECTIVES",
    "VOCABULARY DISCIPLINE",
    # Reviewer-style anchors
    "REVIEW CHECKLIST",
    "SEVERITY VOCABULARY",
    "GRADED SCORES",
    "RESPONSE FORMAT",
    "OUTPUT FORMAT",
)


def has_guardrail(text: str) -> bool:
    """True if all four sentinels already present (case-insensitive)."""
    low = text.lower()
    return all(s in low for s in SENTINELS)


def load_promoted_agents() -> set[str]:
    if not PROMOTED_FILE.exists():
        return set()
    with PROMOTED_FILE.open() as fh:
        data = json.load(fh)
    return {e.get("agent_id") for e in data.get("promoted_agents") or [] if e.get("agent_id")}


def find_system_prompt_block(file_text: str) -> tuple[int, int, str] | None:
    """Locate the ``system_prompt: |`` block scalar in raw YAML text.

    Returns (block_content_start, block_content_end_exclusive, indent_str)
    where the slice [start:end] is the indented block-scalar content. Returns
    None if not found or if system_prompt is not a block scalar.
    """
    m = re.search(r"^(system_prompt:\s*\|)\s*\n", file_text, re.MULTILINE)
    if m is None:
        return None
    content_start = m.end()
    # Block scalar continues while lines are blank or have indent > 0.
    # We assume 2-space indent (standard in this repo). Check first non-blank
    # line to detect indent.
    rest = file_text[content_start:]
    first_line_match = re.search(r"^( +)\S", rest, re.MULTILINE)
    if first_line_match is None:
        return None
    indent = first_line_match.group(1)
    # Walk lines until we hit one less-indented than the block scalar indent.
    pos = content_start
    while pos < len(file_text):
        # Find end of current line
        eol = file_text.find("\n", pos)
        if eol == -1:
            eol = len(file_text)
        line = file_text[pos:eol]
        if line == "":
            # blank line — still part of block
            pos = eol + 1
            continue
        if line.startswith(indent) or line.strip() == "":
            pos = eol + 1
            continue
        # Less-indented line — block ends here
        break
    return content_start, pos, indent


def inject_into_system_prompt(file_text: str) -> tuple[str, str]:
    """Inject the verification block into system_prompt block scalar.

    Returns (new_text, status) where status is one of:
    - "skipped: already present"
    - "skipped: no system_prompt block scalar"
    - "skipped: no insertion anchor found"
    - "ok: inserted before <anchor>"
    """
    if has_guardrail(file_text):
        return file_text, "skipped: already present"

    loc = find_system_prompt_block(file_text)
    if loc is None:
        return file_text, "skipped: no system_prompt block scalar"

    content_start, content_end, indent = loc
    sp_block = file_text[content_start:content_end]

    # Find first anchor in the block content
    anchor_match = None
    chosen_anchor = None
    for anchor in INSERTION_ANCHORS:
        # Anchor must appear at start of line (after the block-scalar indent)
        pat = re.compile(rf"^{re.escape(indent)}{re.escape(anchor)}", re.MULTILINE)
        m = pat.search(sp_block)
        if m is not None:
            anchor_match = m
            chosen_anchor = anchor
            break

    if anchor_match is None:
        return file_text, "skipped: no insertion anchor found"

    # Build the block to inject. Use whatever indent the file uses (likely 2
    # spaces). Re-indent VERIFICATION_BLOCK_LINES if needed.
    if indent == "  ":
        injection = VERIFICATION_BLOCK
    else:
        injection = "\n".join(
            (indent + line[2:]) if line.startswith("  ") else (indent + line.lstrip())
            for line in VERIFICATION_BLOCK_LINES
        ) + "\n"

    # Insert immediately before the anchor line.
    insert_pos = content_start + anchor_match.start()
    new_text = file_text[:insert_pos] + injection + file_text[insert_pos:]
    return new_text, f"ok: inserted before {chosen_anchor}"


def inject_into_collab_rules(file_text: str) -> tuple[str, str]:
    """Prepend one bullet to ``collaboration_rules`` if not already present.

    Detects the rules block via regex and inserts a new ``- ...`` item at the
    top with matching indentation. Idempotent via SENTINELS check.
    """
    # Already covered by sentinel check (system_prompt path) — but we still
    # want the rule visible in the customer-facing collaboration_rules surface,
    # so check for the specific bullet-fingerprint.
    if "Verification before denial:" in file_text:
        return file_text, "skipped: bullet already present"

    # Match ``collaboration_rules:`` line; capture indent of next list item.
    m = re.search(r"^collaboration_rules:\s*\n", file_text, re.MULTILINE)
    if m is None:
        return file_text, "skipped: no collaboration_rules"

    after = file_text[m.end():]
    # First list item indent
    item_match = re.search(r"^( *)-\s", after)
    if item_match is None:
        return file_text, "skipped: no list items in collaboration_rules"

    indent = item_match.group(1)
    insertion_pos = m.end() + item_match.start()
    new_item = f"{indent}- {COLLAB_RULE_BULLET}\n"
    new_text = file_text[:insertion_pos] + new_item + file_text[insertion_pos:]
    return new_text, "ok: bullet prepended"


# ---------------------------------------------------------------------------
# File set selection
# ---------------------------------------------------------------------------

def collect_targets(target: str) -> list[Path]:
    """Returns YAML paths to retrofit.

    target='all'         -> Tier-1 agents + reviewers + archetype refs
    target='agents'      -> Tier-1 production agents only
    target='reviewers'   -> _system reviewers only
    target='references'  -> archetype references only
    """
    promoted = load_promoted_agents()
    paths: list[Path] = []
    verticals = ("legal", "finance", "insurance", "commercial_real_estate",
                 "residential_real_estate", "consulting", "marketing", "business")
    if target in ("all", "agents"):
        for v in verticals:
            d = DEFINITIONS / v
            if not d.is_dir():
                continue
            for p in sorted(d.glob("*.yaml")):
                with p.open() as fh:
                    data = yaml.safe_load(fh)
                aid = (data or {}).get("agent_id")
                if aid in promoted:
                    paths.append(p)
    if target in ("all", "reviewers"):
        sys_dir = DEFINITIONS / "_system"
        if sys_dir.is_dir():
            paths.extend(sorted(sys_dir.glob("*.yaml")))
    if target in ("all", "references"):
        ref_dir = DEFINITIONS / "_archetype_references"
        if ref_dir.is_dir():
            paths.extend(sorted(ref_dir.glob("**/*.yaml")))
    return paths


def process_file(path: Path, dry_run: bool) -> tuple[str, str]:
    """Returns (sp_status, collab_status). On non-dry-run, writes updated file."""
    text = path.read_text()
    text, sp_status = inject_into_system_prompt(text)
    text, collab_status = inject_into_collab_rules(text)
    if not dry_run:
        path.write_text(text)
    return sp_status, collab_status


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--target",
        choices=("all", "agents", "reviewers", "references"),
        default="all",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    paths = collect_targets(args.target)
    print(f"Targeting {len(paths)} files (target={args.target}, dry_run={args.dry_run})")
    print()

    counts = {"ok": 0, "skipped": 0, "error": 0}
    for p in paths:
        try:
            sp, cb = process_file(p, args.dry_run)
            print(f"  {p.relative_to(REPO_ROOT)}")
            print(f"    system_prompt:        {sp}")
            print(f"    collaboration_rules:  {cb}")
            if sp.startswith("ok") or cb.startswith("ok"):
                counts["ok"] += 1
            else:
                counts["skipped"] += 1
        # rationale: best-effort retrofit; any single-file failure isolated
        except Exception as e:  # noqa: BLE001
            counts["error"] += 1
            print(f"  {p}: ERROR {e}", file=sys.stderr)

    print()
    print(f"Done. ok={counts['ok']}, skipped={counts['skipped']}, error={counts['error']}")
    return 0 if counts["error"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
