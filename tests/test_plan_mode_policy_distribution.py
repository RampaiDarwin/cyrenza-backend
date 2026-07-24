"""Lock the CRE agents that always require plan confirmation."""
from __future__ import annotations

from pathlib import Path

import yaml

EXPECTED_ALWAYS_AGENTS: frozenset[str] = frozenset({
    "cre-investment-memo",
    "cre-credit-memo",
})


def _load_agent_specs() -> dict[str, str]:
    """Map agent_id → resolved plan_mode_policy across all production
    agent YAMLs (excluding archived / archetype-reference / defaults)."""
    root = Path(__file__).parent.parent / "cyrenza" / "agents" / "definitions"
    out: dict[str, str] = {}
    for yaml_path in root.rglob("*.yaml"):
        if any(part in {"_archive_history", "_archived", "_archetype_references", "_defaults", "_system"}
               for part in yaml_path.parts):
            continue
        with yaml_path.open() as f:
            spec = yaml.safe_load(f)
        if not isinstance(spec, dict):
            continue
        agent_id = spec.get("agent_id")
        if not agent_id:
            continue
        out[agent_id] = spec.get("plan_mode_policy", "auto")
    return out


def test_plan_mode_always_set_matches_curated_keepers() -> None:
    specs = _load_agent_specs()
    actual_always = {
        aid for aid, policy in specs.items() if policy == "always"
    }

    extras = actual_always - EXPECTED_ALWAYS_AGENTS
    missing = EXPECTED_ALWAYS_AGENTS - actual_always

    assert not extras and not missing, (
        "Plan Mode `always` distribution drifted from the curated set. "
        "If you intend to change it, edit "
        "tests/test_plan_mode_policy_distribution.py::EXPECTED_ALWAYS_AGENTS "
        "and explain the policy reason in your commit message.\n\n"
        f"Unexpectedly on `always`: {sorted(extras) or 'none'}\n"
        f"Missing from `always`: {sorted(missing) or 'none'}"
    )


def test_plan_mode_always_count_in_target_band() -> None:
    """Sanity check on the count itself. Pure CRE baseline = 2
    (cre-investment-memo + cre-credit-memo); band 1-4. A drift outside
    this means the policy taxonomy changed without updating
    EXPECTED_ALWAYS_AGENTS, the policy artifact this test locks."""
    specs = _load_agent_specs()
    count = sum(1 for p in specs.values() if p == "always")
    assert 1 <= count <= 4, (
        f"Plan Mode `always` count = {count}, outside the Phase-1 CRE-refocus "
        "band of 1-4 (baseline = 2). Either re-tune the policy or update "
        "EXPECTED_ALWAYS_AGENTS."
    )


def test_plan_mode_policy_value_is_valid() -> None:
    """Every policy value across the production agent set must be one of
    the documented enum values: auto / always / never."""
    specs = _load_agent_specs()
    valid = {"auto", "always", "never"}
    invalid = {aid: p for aid, p in specs.items() if p not in valid}
    assert not invalid, (
        f"Invalid plan_mode_policy values found: {invalid}. "
        "Valid values are: auto, always, never."
    )
