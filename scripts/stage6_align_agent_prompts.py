"""Phase 7 Stage 6 — align drifted agents' prompts to their primary type.

For every agent whose Stage 3-assigned primary artifact_type does NOT
appear in its ``system_prompt`` or ``few_shot_examples``, append a
single sentence to the system_prompt that names the primary type. The
sentence is marked with a sentinel so reruns are idempotent.

This is a one-off Stage 6 patch — run once; subsequent runs are a no-op.

Usage:
    python scripts/stage6_align_agent_prompts.py [--dry-run]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

# Reuse the exact same mapping refresh_agents.py uses, and the same
# re-ordered YAML dump so diffs stay clean.
sys.path.insert(0, str(Path(__file__).parent))
from refresh_agents import (  # noqa: E402
    PRIMARY_ARTIFACT_TYPE_BY_AGENT,
    _ordered_dump,
    _reorder_keys_for_readability,
)


_STAGE6_MARKER = "Phase-7 primary deliverable"
_GENERIC_FALLBACKS = frozenset({
    "report", "memo", "analysis", "brief", "plan", "proposal",
})


def _humanise(artifact_type: str) -> str:
    return artifact_type.replace("_", " ").lower()


def _surfaces(spec: dict) -> tuple[str, str]:
    """Return (system_prompt_lower, few_shot_text_lower)."""
    sys_p = str(spec.get("system_prompt") or "").lower()
    fse = spec.get("few_shot_examples") or []
    fse_text = ""
    if isinstance(fse, list):
        for ex in fse:
            if isinstance(ex, dict):
                for v in ex.values():
                    fse_text += " " + str(v)
            else:
                fse_text += " " + str(ex)
    fse_text = fse_text.lower()
    return sys_p, fse_text


def _build_sentence(primary: str, alt: str) -> str:
    """Single trailing sentence that names both primary and alt types.
    Includes a sentinel so the rerun check is reliable even after
    light manual edits."""
    primary_h = _humanise(primary)
    alt_h = _humanise(alt)
    return (
        f"\n\n{_STAGE6_MARKER}: your primary deliverable is a "
        f"board-ready {primary_h} "
        f"(fall back to {alt_h} when scope dictates). "
        f"Pass structured findings to `create_artifact` with "
        f"`artifact_type='{primary}'`; the synthesis engine builds "
        f"the document while your chat response narrates."
    )


def patch_one(path: Path, dry_run: bool = False) -> bool:
    raw = path.read_text()
    spec = yaml.safe_load(raw) or {}
    if not isinstance(spec, dict) or "agent_id" not in spec:
        return False
    agent_id = spec["agent_id"]
    if agent_id not in PRIMARY_ARTIFACT_TYPE_BY_AGENT:
        return False
    primary, alt = PRIMARY_ARTIFACT_TYPE_BY_AGENT[agent_id]
    # Generic-fallback agents don't need stronger alignment.
    if primary in _GENERIC_FALLBACKS:
        return False

    sys_p_lower, fse_lower = _surfaces(spec)
    phrase = _humanise(primary)
    if phrase in sys_p_lower or phrase in fse_lower:
        return False  # already aligned somewhere

    # Idempotence — if the sentinel is already present we rewrote this
    # agent previously on a different primary mapping; update rather
    # than append. Strip any prior sentinel block, then re-append.
    sys_p = str(spec.get("system_prompt") or "").rstrip()
    if _STAGE6_MARKER in sys_p:
        # Remove everything from the sentinel to the end of the prompt.
        sys_p = sys_p.split(_STAGE6_MARKER, 1)[0].rstrip()
    sys_p = sys_p + _build_sentence(primary, alt)
    spec["system_prompt"] = sys_p

    if dry_run:
        return True
    reordered = _reorder_keys_for_readability(spec)
    path.write_text(_ordered_dump(reordered))
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="cyrenza/agents/definitions")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    files = sorted(Path(args.root).rglob("*.yaml"))
    updated = 0
    for f in files:
        if patch_one(f, dry_run=args.dry_run):
            updated += 1
            action = "would update" if args.dry_run else "updated"
            print(f"{action}: {f}")
    print(f"\n{updated} file(s) updated out of {len(files)} scanned.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
