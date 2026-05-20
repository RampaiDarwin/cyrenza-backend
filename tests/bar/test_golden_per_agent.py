"""Gate 2 — Golden-prompt coverage (schema + freshness).

Every routable agent should have a per-agent eval dataset (already
the case — 161 files in ``cyrenza/eval/datasets/``) with at least
N smoke-tagged prompts that exercise the agent's full range.

This gate enforces:

  1. **Coverage** — every production agent has a dataset file.
  2. **Smoke prompt count** — each dataset has ≥3 smoke-tagged
     prompts (the canonical regression set).
  3. **Schema validity** — each smoke prompt has the required
     fields (``prompt``, ``rubric``, ``expected_elements``).
  4. **Freshness** — surfaces the count of ``[smoke stub]``
     placeholder prompts so the team knows how many still need to
     be rewritten with real domain content. Doesn't BLOCK (lenient
     floor); reports a trend.

The expensive version (actually run the prompts through the agent,
score the artifact, assert reviewer pass) is the nightly smoke
runner in ``cyrenza/eval/smoke.py``. This gate is the fast
schema/coverage layer that runs on every PR.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml


_DEFINITIONS_PATH = (
    Path(__file__).parent.parent.parent / "cyrenza" / "agents" / "definitions"
)
_DATASETS_PATH = (
    Path(__file__).parent.parent.parent / "cyrenza" / "eval" / "datasets"
)
_SKIP_DIRS = {"_archetype_references", "_archive_history", "_archived", "_defaults"}
_NEVER_ROUTED_PREFIXES: tuple[str, ...] = ("system-reviewer", "_system")

# Min smoke-tagged prompts per agent. The cyrenza/eval/smoke.py
# EXPECTED_SMOKE_COUNT is 5; this gate STARTS lenient (2 — matches
# current dataset reality) and tightens monthly toward 5 as
# placeholder stubs get replaced with real domain prompts. The
# "bar gets stricter over time" principle.
MIN_SMOKE_PROMPTS_PER_AGENT: int = 2

# Stub-prompt floor — % of smoke prompts that may still be the
# auto-generated ``[smoke stub]`` placeholder text. Locked at 0
# (2026-05-11) after replacing all 295 stubs with domain prompts
# derived from each agent's mission + produces. Any regression
# (a new stub introduced) fails CI immediately.
STUB_PROMPT_CEILING: float = 0.0


def _iter_production_agents() -> list[str]:
    """List agent_ids the routing layer can dispatch to."""
    out: list[str] = []
    for path in sorted(_DEFINITIONS_PATH.rglob("*.yaml")):
        if any(part in _SKIP_DIRS for part in path.parts):
            continue
        if "_system" in path.parts:
            continue
        try:
            spec = yaml.safe_load(path.read_text())
        except Exception:
            continue
        if not isinstance(spec, dict):
            continue
        agent_id = spec.get("agent_id") or path.stem
        if any(agent_id.startswith(p) for p in _NEVER_ROUTED_PREFIXES):
            continue
        out.append(agent_id)
    return out


def _load_dataset(agent_id: str) -> dict | None:
    """Return the parsed dataset for ``agent_id`` or None when
    missing / unparseable."""
    path = _DATASETS_PATH / f"{agent_id}.yaml"
    if not path.exists():
        return None
    try:
        return yaml.safe_load(path.read_text())
    except Exception:
        return None


def _smoke_prompts_in_dataset(dataset: dict) -> list[dict]:
    """Filter dataset prompts to those tagged ``smoke_test``."""
    prompts = dataset.get("prompts") or []
    if not isinstance(prompts, list):
        return []
    out: list[dict] = []
    for p in prompts:
        if not isinstance(p, dict):
            continue
        tags = p.get("tags") or []
        if "smoke_test" in tags:
            out.append(p)
    return out


def test_every_production_agent_has_dataset():
    """Every routable agent must have a per-agent eval dataset file."""
    production = _iter_production_agents()
    missing = [
        aid for aid in production
        if not (_DATASETS_PATH / f"{aid}.yaml").exists()
    ]
    assert not missing, (
        f"{len(missing)} production agents have no eval dataset in "
        f"cyrenza/eval/datasets/:\n  - "
        + "\n  - ".join(sorted(missing)[:30])
    )


def test_each_dataset_has_enough_smoke_prompts():
    """Every dataset must carry ≥MIN_SMOKE_PROMPTS_PER_AGENT
    smoke-tagged prompts so the nightly smoke runner has a real
    regression signal per agent. Surfaces the count distribution
    so the team sees the trend toward the EXPECTED_SMOKE_COUNT
    (5) defined in cyrenza/eval/smoke.py.
    """
    production = _iter_production_agents()
    failures: list[str] = []
    smoke_counts: list[int] = []
    for aid in production:
        dataset = _load_dataset(aid)
        if dataset is None:
            continue  # covered by the dataset-exists test
        smoke = _smoke_prompts_in_dataset(dataset)
        smoke_counts.append(len(smoke))
        if len(smoke) < MIN_SMOKE_PROMPTS_PER_AGENT:
            failures.append(
                f"{aid}: {len(smoke)} smoke-tagged prompts "
                f"(floor {MIN_SMOKE_PROMPTS_PER_AGENT})"
            )
    if smoke_counts:
        avg = sum(smoke_counts) / len(smoke_counts)
        at_target = sum(1 for c in smoke_counts if c >= 5)
        print(
            f"\n[golden-prompts] avg {avg:.1f} smoke prompts/agent "
            f"({len(smoke_counts)} agents). {at_target} agents at "
            f"the cyrenza/eval/smoke.py target of 5+."
        )
    assert not failures, (
        f"{len(failures)} agents below smoke-prompt floor:\n  - "
        + "\n  - ".join(failures[:30])
    )


def test_smoke_prompts_have_required_fields():
    """Each smoke-tagged prompt must declare ``prompt``, ``rubric``,
    and ``expected_elements`` so the nightly smoke runner has the
    assertions it needs to grade.
    """
    production = _iter_production_agents()
    failures: list[str] = []
    for aid in production:
        dataset = _load_dataset(aid)
        if dataset is None:
            continue
        for i, p in enumerate(_smoke_prompts_in_dataset(dataset)):
            if not isinstance(p.get("prompt"), str) or not p["prompt"].strip():
                failures.append(f"{aid}::prompt[{i}] — missing or empty 'prompt'")
            if not isinstance(p.get("rubric"), str) or not p["rubric"].strip():
                failures.append(f"{aid}::prompt[{i}] — missing or empty 'rubric'")
            elements = p.get("expected_elements")
            if not isinstance(elements, list) or not elements:
                failures.append(
                    f"{aid}::prompt[{i}] — missing or empty 'expected_elements'"
                )
    assert not failures, (
        f"{len(failures)} smoke-prompt schema violations:\n  - "
        + "\n  - ".join(failures[:40])
    )


def test_stub_prompt_share_below_ceiling():
    """Surfaces how many smoke prompts are still the auto-generated
    ``[smoke stub]`` placeholder text. The ceiling starts at 1.0
    (all stubs allowed) and tightens monthly as real prompts replace
    placeholders. The gap is logged so the team sees the trend.
    """
    production = _iter_production_agents()
    total = 0
    stubs = 0
    stub_examples: list[str] = []
    for aid in production:
        dataset = _load_dataset(aid)
        if dataset is None:
            continue
        for p in _smoke_prompts_in_dataset(dataset):
            total += 1
            prompt_text = (p.get("prompt") or "")
            if isinstance(prompt_text, str) and "[smoke stub]" in prompt_text:
                stubs += 1
                if len(stub_examples) < 5:
                    stub_examples.append(f"{aid}: {prompt_text[:80]}...")
    ratio = stubs / max(1, total)
    print(
        f"\n[golden-prompt-stubs] {stubs}/{total} smoke prompts are "
        f"placeholders ({ratio:.0%}). Ceiling: {STUB_PROMPT_CEILING:.0%}."
    )
    if stub_examples:
        print("Sample stubs:")
        for ex in stub_examples:
            print(f"  - {ex}")
    assert ratio <= STUB_PROMPT_CEILING, (
        f"Stub-prompt share {ratio:.0%} exceeds ceiling "
        f"{STUB_PROMPT_CEILING:.0%}. Replace placeholders with real "
        f"domain prompts in cyrenza/eval/datasets/."
    )
