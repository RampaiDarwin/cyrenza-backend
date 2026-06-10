"""Plan Mode `always` distribution lock.

The user reported in 2026-05 that Plan Mode "leaks" — too many agents
were on ``plan_mode_policy: always`` (34 of 160 pre-Phase-A), which
trained users to skip-planning by default and thereby defeated the
guard for the deliverables that genuinely needed it.

The cut: keep ``always`` ONLY on agents whose typical use is a
substantive, high-stakes deliverable where misframing risk justifies
the planning friction. Everything else moves to ``auto``, which is
now COMPLEXITY-TRIGGERED (Phase C, 2026-05-15) and only fires when
the artifact signal is paired with ≥2 attached files, ≥200-char
message, or routing confidence below the high tier.

Two Phase A→C transitions documented here:

  * Phase A (2026-05-15) re-baselined the curated keeper set at 30
    agents: the original 27 + three additions where misframing was
    confirmed costly (``legal-employment-law``,
    ``cre-development-feasibility``, ``credit-risk``). Four other
    leakers moved to ``auto`` (``audit-support``,
    ``business-program-portfolio``, ``consulting-mbb-slide-builder``,
    ``marketing-creative-brief``).
  * Phase C (2026-05-15) — with the complexity-aware ``auto``
    resolver shipped, the keeper set shrinks to **10 agents**:
    formal regulatory filings + opinions + adversarial work +
    sell-side memos + high-stakes valuations + contract drafting
    where misscoping creates legal exposure. The remaining 20 from
    the Phase A keeper set rely on the smarter ``auto`` resolver
    to catch their high-complexity turns — their low-complexity
    turns no longer pay the planning friction.

This test locks the Phase C keeper set so a future YAML edit that
re-promotes a casual-use agent to ``always`` fails CI with a clear
message about the policy.

If you NEED to add or remove an agent from ``always``, edit
:data:`EXPECTED_ALWAYS_AGENTS` deliberately and document the rationale
in the commit message.
"""
from __future__ import annotations

from pathlib import Path

import yaml

# Curated keeper list — 10 agents (Phase C, 2026-05-15).
#
# Phase C shrank ``always`` from the Phase A 30-agent set to this
# 10-agent set because the complexity-aware ``auto`` resolver now
# catches every high-complexity turn on the agents that moved out.
# The 10 keepers are the agents where misframing is so costly that
# planning friction is justified EVERY time — formal regulatory
# filings, opinion letters, adversarial trial work, sell-side memos,
# high-stakes investment memos, and contract drafting where
# misscoping creates direct legal exposure.
#
# Twenty Phase A keepers moved to ``auto`` in Phase C:
#   credit-risk, finance-lbo-model-narrative, finance-sell-side-advisory,
#   valuation-analysis, legal-class-action, legal-employment-law,
#   legal-ma-due-diligence, insurance-claims-reserve-analysis,
#   insurance-directors-officers, insurance-reinsurance-treaty-review,
#   cre-development-feasibility, cre-underwriting, cre-valuation,
#   residential-property-valuation, residential-appraisal-narrative,
#   consulting-org-redesign, consulting-pe-value-creation,
#   marketing-crisis-comms, business-policy-draft, business-sox-narrative.
EXPECTED_ALWAYS_AGENTS: frozenset[str] = frozenset({
    # Phase 1 (CRE refocus): the 7 non-CRE verticals are archived, so the
    # legal/finance `always` keepers moved out with them. The live `always`
    # set is the two formal-memo agents that remain — the CRE IC investment
    # memo and the retained (proven) finance credit memo. The other CRE
    # agents (underwriting / valuation / feasibility) ride the complexity-
    # aware `auto` resolver. See docs/CYRENZA_NORTH_STAR.md.
    "cre-investment-memo",
    "finance-credit-memo",
    # Tier-1 wedge (2026-06-10): the lender-side credit memo is the same
    # formal-deliverable class as the other two — misframed structure
    # burns a credit-committee cycle.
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
    """Sanity check on the count itself. Phase 1 (CRE refocus) baseline = 2
    (cre-investment-memo + finance-credit-memo); band 1-4. A drift outside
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
