"""Tape-scaffolder script — 2026-05-12.

Generates skeleton LLM tapes (under tests/bar/tapes/) from agent
YAML definitions. The skeleton is NOT a final tape — it's a
starting point that a human can fill in with realistic recorded
events. Saves the boilerplate work of authoring the YAML structure
+ filling in `expected_outcome` defaults.

Usage:
    python scripts/scaffold_tapes.py --agents finance-credit legal-ip
    python scripts/scaffold_tapes.py --all-finance      # all finance agents
    python scripts/scaffold_tapes.py --top-n 15         # 15 highest-priority

The scaffolder reads each agent's first ``few_shot_examples`` entry
and uses that as the canonical user_message + a placeholder
text_delta. Author then replaces the placeholder with the recorded
events for the specific scenario.

Why this exists: the audit's 160-agent tape coverage goal at
60-100 lines/tape = 10K-16K lines of YAML. Hand-writing them all
is real work; scaffolding the structure saves the boilerplate so
the authoring focus is on the tape CONTENT (events that exercise
the intercepts).
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFINITIONS_DIR = REPO_ROOT / "cyrenza" / "agents" / "definitions"
TAPES_DIR = REPO_ROOT / "tests" / "bar" / "tapes"
SKIP_DIRS = {"_archived", "_archetype_references", "_defaults", "_system"}


@dataclass
class AgentSpec:
    agent_id: str
    industry: str
    archetype: str
    produces: list[str]
    first_example_prompt: str
    first_example_response: str


def _load_agent(path: Path) -> AgentSpec | None:
    """Return AgentSpec or None if YAML is malformed / lacks required
    fields. The scaffolder skips these silently rather than crashing
    the whole batch."""
    try:
        raw = yaml.safe_load(path.read_text())
    except (yaml.YAMLError, OSError):
        return None
    if not isinstance(raw, dict):
        return None
    agent_id = raw.get("agent_id")
    if not agent_id or str(agent_id).startswith("system-"):
        return None
    examples = raw.get("few_shot_examples") or []
    first_prompt = ""
    first_response = ""
    if examples and isinstance(examples[0], dict):
        first_prompt = str(examples[0].get("user") or "")
        first_response = str(examples[0].get("response") or "")
    return AgentSpec(
        agent_id=str(agent_id),
        industry=str(raw.get("industry") or "unknown"),
        archetype=str(raw.get("archetype") or "hybrid"),
        produces=list(raw.get("produces") or []),
        first_example_prompt=first_prompt,
        first_example_response=first_response,
    )


def _all_agents() -> list[AgentSpec]:
    out: list[AgentSpec] = []
    for path in DEFINITIONS_DIR.rglob("*.yaml"):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        spec = _load_agent(path)
        if spec is not None:
            out.append(spec)
    return out


def _sanitize_for_block_scalar(text: str, max_len: int = 400) -> str:
    """Strip characters that break YAML block-scalar parsing inside a
    `|` literal. Carriage returns get normalized, embedded YAML
    indicators (:, ?, -) at line starts get neutralized by leading
    whitespace via the dumper.

    Returns a short, single-line summary that's safe to embed. The
    point of the scaffold is the STRUCTURE; the author will rewrite
    the prompt with real content before recording.
    """
    if not text:
        return ""
    # Collapse to single line, strip control chars, truncate.
    cleaned = " ".join(text.split())
    return cleaned[:max_len]


def _scaffold_tape_yaml(spec: AgentSpec) -> str:
    """Render the tape YAML body via yaml.safe_dump so the dumper
    handles escaping. Hand-rolling block scalars from raw few-shot
    text breaks when the text contains colons, leading dashes, or
    YAML reserved characters."""
    primary_produces = spec.produces[0] if spec.produces else "report"
    prompt = _sanitize_for_block_scalar(spec.first_example_prompt) or (
        f"Sample prompt for {spec.agent_id}. Edit before recording."
    )
    response = _sanitize_for_block_scalar(
        spec.first_example_response, max_len=200,
    ) or (
        f"Sample response from {spec.agent_id}. Replace with recorded text."
    )

    tape_dict: dict = {
        "agent_id": spec.agent_id,
        "user_message": prompt,
        "events": [
            {"type": "text_delta", "text": response},
            {
                "type": "tool_use",
                "tool_name": "create_artifact",
                "tool_input": {"artifact_type": primary_produces},
            },
            {
                "type": "tool_result",
                "tool_name": "create_artifact",
                "output": {"artifact_id": "placeholder", "success": True},
            },
            {"type": "text_block_end"},
            {
                "type": "text_delta",
                "text": (
                    "Flags: placeholder note; replace with an honest "
                    "flag describing a real assumption or limitation."
                ),
            },
        ],
        "expected_outcome": {
            "artifact_emitted": bool(spec.produces),
            "artifact_type": primary_produces if spec.produces else "",
            "no_duplicate_flags": True,
            "no_tool_status_narration": True,
            "no_announce_without_tool": True,
            "no_past_tense_fabrication": True,
            "min_text_chars": 100,
        },
    }

    header = (
        f"# Auto-generated tape skeleton for {spec.agent_id}.\n"
        f"# REPLACE BEFORE COMMITTING:\n"
        f"#   * `events` placeholders with the actual recorded sequence.\n"
        f"#   * `expected_outcome` thresholds tuned to the archetype.\n"
        f"# Industry: {spec.industry} · Archetype: {spec.archetype}\n"
        f"# Produces: {', '.join(spec.produces) or '(none)'}\n"
    )
    body = yaml.safe_dump(tape_dict, sort_keys=False, default_flow_style=False)
    return header + "\n" + body


def _existing_tape_agent_ids() -> set[str]:
    """Don't overwrite existing tapes. Read the agent_id from every
    YAML in the tapes dir and skip those."""
    out: set[str] = set()
    if not TAPES_DIR.exists():
        return out
    for path in TAPES_DIR.glob("*.yaml"):
        try:
            raw = yaml.safe_load(path.read_text())
            if isinstance(raw, dict) and raw.get("agent_id"):
                out.add(str(raw["agent_id"]))
        except (yaml.YAMLError, OSError):
            continue
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--agents", nargs="+", default=None,
        help="Specific agent_ids to scaffold. If omitted with no other "
             "filter, scaffolds the first 15 production agents.",
    )
    parser.add_argument(
        "--all-finance", action="store_true",
        help="Scaffold every finance agent.",
    )
    parser.add_argument(
        "--all-legal", action="store_true",
        help="Scaffold every legal agent.",
    )
    parser.add_argument(
        "--top-n", type=int, default=15,
        help="When no agent filter, scaffold the first N agents "
             "alphabetically that don't already have a tape.",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Print what would be written; don't touch disk.",
    )
    args = parser.parse_args()

    all_agents = _all_agents()
    existing = _existing_tape_agent_ids()

    targets: list[AgentSpec] = []
    if args.agents:
        wanted = set(args.agents)
        targets = [a for a in all_agents if a.agent_id in wanted]
    elif args.all_finance:
        targets = [a for a in all_agents if a.industry == "finance"]
    elif args.all_legal:
        targets = [a for a in all_agents if a.industry == "legal"]
    else:
        # Default: top N alphabetically that lack a tape.
        candidates = [a for a in all_agents if a.agent_id not in existing]
        candidates.sort(key=lambda a: a.agent_id)
        targets = candidates[: args.top_n]

    skipped: list[str] = []
    written: list[str] = []
    for spec in targets:
        if spec.agent_id in existing:
            skipped.append(spec.agent_id)
            continue
        tape_filename = f"{spec.agent_id}_scaffold.yaml"
        tape_path = TAPES_DIR / tape_filename
        body = _scaffold_tape_yaml(spec)
        if args.dry_run:
            print(f"[dry-run] would write {tape_path}")
            print(body)
            print("---")
        else:
            TAPES_DIR.mkdir(parents=True, exist_ok=True)
            tape_path.write_text(body)
            written.append(str(tape_path.relative_to(REPO_ROOT)))

    print(f"\nScaffolder summary:")
    print(f"  Wrote: {len(written)}")
    print(f"  Skipped (already have tape): {len(skipped)}")
    if written:
        print("\nWritten:")
        for p in written:
            print(f"  + {p}")
    if skipped:
        print("\nSkipped:")
        for s in skipped[:20]:
            print(f"  - {s}")
        if len(skipped) > 20:
            print(f"  ... and {len(skipped) - 20} more")
    return 0


if __name__ == "__main__":
    sys.exit(main())
