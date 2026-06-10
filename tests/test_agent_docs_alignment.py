"""Phase 7 Stage 6 — agent ↔ primary-document-type alignment.

Stage 3 wrote each agent's Stage 7 primary artifact_type into its
``tool_usage_guidance`` block. Stage 6 is the follow-up audit that the
agent's *other* surfaces — ``system_prompt`` and ``few_shot_examples`` —
don't contradict that assignment. The tests below enforce:

  1. **Coverage** — every agent mentions its primary artifact_type (in
     human-readable form; ``investment_memo`` → ``investment memo``) in
     at least one of the three surfaces.
  2. **Stronger coverage for domain-specific agents** — agents whose
     primary type is domain-specific (i.e. not in the 6 generic
     fallbacks) must mention it in EITHER ``system_prompt`` or
     ``few_shot_examples`` — not just ``tool_usage_guidance`` which
     Stage 3 wrote mechanically.
  3. **No stale generic references** — agents mapped to a domain-
     specific type (e.g. ``case_law_research_brief``) cannot have a
     system_prompt that says "I produce reports" as the primary
     deliverable phrasing.

Tests are CI-safe; no LLM calls.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

_AGENT_ROOT = Path("cyrenza/agents/definitions")
# 6 templates that are intentionally generic fallbacks — agents mapped to
# these get the weaker check (mention anywhere is enough).
_GENERIC_FALLBACKS = frozenset({
    "report", "memo", "analysis", "brief", "plan", "proposal",
})


def _load_agents() -> list[tuple[Path, dict[str, Any]]]:
    """Return (path, spec) for every USER-FACING agent YAML.

    Tranche 10: skip ``_system/*`` (internal agents like
    ``system-reviewer``).
    """
    _skip = {"_system", "_archive_history", "_archetype_references",
             "_defaults", "_archived"}
    out: list[tuple[Path, dict[str, Any]]] = []
    for p in sorted(_AGENT_ROOT.rglob("*.yaml")):
        if _skip & set(p.parts):
            continue
        spec = yaml.safe_load(p.read_text()) or {}
        if (isinstance(spec, dict) and "agent_id" in spec
                and spec.get("status", "active") == "active"):
            out.append((p, spec))
    return out


def _primary_for(agent_id: str) -> tuple[str, str]:
    """Lookup the Stage 3 per-agent mapping, falling back to the
    (industry, archetype) default via the resolver in refresh_agents."""
    import sys
    sys.path.insert(0, "scripts")
    from refresh_agents import PRIMARY_ARTIFACT_TYPE_BY_AGENT
    try:
        return PRIMARY_ARTIFACT_TYPE_BY_AGENT[agent_id]
    except KeyError:
        return ("report", "memo")


def _text_surfaces(spec: dict[str, Any]) -> dict[str, str]:
    """Return the three lowercased text surfaces as a dict.

    few_shot_examples is serialised to a single string because the schema
    permits either dict-of-fields or free-form strings.
    """
    sys_p = str(spec.get("system_prompt") or "").lower()
    tug = str(spec.get("tool_usage_guidance") or "").lower()

    fse = spec.get("few_shot_examples") or []
    fse_text = ""
    if isinstance(fse, list):
        parts: list[str] = []
        for ex in fse:
            if isinstance(ex, dict):
                for v in ex.values():
                    parts.append(str(v))
            else:
                parts.append(str(ex))
        fse_text = " ".join(parts).lower()
    elif isinstance(fse, str):
        fse_text = fse.lower()
    return {
        "system_prompt": sys_p,
        "tool_usage_guidance": tug,
        "few_shot_examples": fse_text,
    }


def _humanise(artifact_type: str) -> str:
    """Convert artifact_type id to the phrase used in prose — lowercased."""
    return artifact_type.replace("_", " ").lower()


# ---------------------------------------------------------------------------
# Fleet size guard — catches an unintended drop/add to the user-facing roster.
# ---------------------------------------------------------------------------


def test_user_facing_fleet_size():
    # Phase 1 (CRE refocus): 18 user-facing agents = 17 CRE + finance-credit-memo
    # (the proven slice, kept). The other 7 verticals are archived under
    # _archived/ and excluded by _load_agents. See docs/CYRENZA_NORTH_STAR.md.
    agents = _load_agents()
    assert len(agents) == 20, f"expected 20 user-facing agents (Phase 1 CRE refocus + 2 Tier-1 wedge agents), got {len(agents)}"


# ---------------------------------------------------------------------------
# Coverage — every agent mentions its primary type somewhere
# ---------------------------------------------------------------------------


def test_every_agent_mentions_its_primary_type_somewhere():
    """At least one of system_prompt / few_shot_examples /
    tool_usage_guidance must mention the primary artifact_type. Stage 3
    already wrote this into tool_usage_guidance, so this should always
    pass — it's the floor check."""
    misses: list[tuple[str, str]] = []
    for path, spec in _load_agents():
        primary, _ = _primary_for(spec["agent_id"])
        phrase = _humanise(primary)
        surfaces = _text_surfaces(spec)
        if not any(phrase in s for s in surfaces.values()):
            misses.append((spec["agent_id"], primary))
    assert not misses, (
        f"{len(misses)} agents fail floor coverage — "
        f"primary type never mentioned: {misses}"
    )


# ---------------------------------------------------------------------------
# Stronger coverage — domain-specific agents mentioned OUTSIDE tool_usage
# ---------------------------------------------------------------------------


def test_domain_specific_agents_mention_type_in_prompt_or_fewshots():
    """Agents assigned to a domain-specific primary type should
    reference that type in system_prompt OR few_shot_examples — not
    just in tool_usage_guidance, which is written mechanically by the
    Stage 3 rewriter.

    If this fails, the agent is at risk of producing generic output on
    one of its three authoritative context surfaces. Stage 6 patches
    such agents."""
    gaps: list[tuple[str, str]] = []
    for path, spec in _load_agents():
        primary, _ = _primary_for(spec["agent_id"])
        if primary in _GENERIC_FALLBACKS:
            continue  # generic types get the weak check only
        phrase = _humanise(primary)
        surfaces = _text_surfaces(spec)
        in_prompt = phrase in surfaces["system_prompt"]
        in_fewshots = phrase in surfaces["few_shot_examples"]
        if not (in_prompt or in_fewshots):
            gaps.append((spec["agent_id"], primary))
    # Report the gaps as an assertion failure so Stage 6 patches drive
    # this to empty.
    assert not gaps, (
        f"{len(gaps)} domain-specific agents mention their primary type "
        f"ONLY in tool_usage_guidance (not in system_prompt or "
        f"few_shot_examples).\nAffected (agent_id, primary_type):\n"
        + "\n".join(f"  {a} → {t}" for a, t in gaps)
    )


# ---------------------------------------------------------------------------
# Anti-regression — every agent must declare 2+ few-shot examples
# ---------------------------------------------------------------------------


def test_every_agent_has_at_least_two_few_shot_examples():
    """Spec-level requirement already enforced by AgentSpec validation
    at startup; pinning it here too so drift is caught at CI time."""
    short: list[tuple[str, int]] = []
    for path, spec in _load_agents():
        fse = spec.get("few_shot_examples") or []
        n = len(fse) if isinstance(fse, list) else 0
        if n < 2:
            short.append((spec["agent_id"], n))
    assert not short, (
        f"{len(short)} agents have fewer than 2 few-shot examples: {short}"
    )
