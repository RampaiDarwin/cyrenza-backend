"""Phase D tests: every agent's tool_usage_guidance carries the
canonical decision matrix, and the regen script is idempotent."""

from __future__ import annotations

import subprocess
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
AGENT_ROOT = REPO_ROOT / "cyrenza" / "agents" / "definitions"
INDUSTRIES = (
    "business", "commercial_real_estate", "consulting", "finance",
    "insurance", "legal", "marketing", "residential_real_estate",
)


def _yaml_files() -> list[Path]:
    """User-facing agent YAMLs only.

    Tranche 10: agents under ``_system/`` are internal (e.g.
    ``system-reviewer``) and don't share the routing matrix /
    canonical-template requirements.
    """
    return sorted(
        p for p in AGENT_ROOT.rglob("*.yaml")
        if p.is_file()
        and not any(
            part in {
                "_archive_history",
                "_archetype_references",
                "_defaults",
                "_system",
            }
            for part in p.parts
        )
    )


def test_every_agent_has_tool_usage_guidance():
    for f in _yaml_files():
        spec = yaml.safe_load(f.read_text()) or {}
        assert "tool_usage_guidance" in spec, f"missing in {f.relative_to(REPO_ROOT)}"


def test_no_duplicate_tool_usage_guidance_keys():
    """A regen-script bug once produced two ``tool_usage_guidance``
    keys per file. PyYAML silently keeps the last; this check catches
    it explicitly via raw line scan."""
    for f in _yaml_files():
        text = f.read_text()
        count = sum(
            1 for line in text.splitlines()
            if line.startswith("tool_usage_guidance:")
        )
        assert count == 1, f"{f.relative_to(REPO_ROOT)} has {count} keys"


def test_canonical_template_present():
    """Every regenerated guidance carries the routing decision matrix
    keywords. Industry add-ons compose ON TOP — the standard part is
    the floor."""
    for f in _yaml_files():
        spec = yaml.safe_load(f.read_text()) or {}
        guidance = spec.get("tool_usage_guidance", "")
        assert "DECIDING WHICH TOOL TO USE FIRST" in guidance, f
        assert "vault_search" in guidance, f
        # Tranche 7: the three split tools must all be mentioned in
        # the routing matrix.
        assert "vault_fetch_file" in guidance, f
        assert "vault_fetch_chunks" in guidance, f
        assert "vault_fetch_folder" in guidance, f
        assert "batch_process" in guidance, f
        assert "vault_analyze_folder" in guidance, f
        assert "NEVER loop vault_fetch_file" in guidance, f


def test_industry_addon_present_for_known_industries():
    """Each industry-specific add-on appears for at least one agent
    in that industry. Spot-check rather than per-agent assertion to
    keep the test cheap."""
    addon_keywords = {
        "legal": "LEGAL ROUTING",
        "finance": "FINANCE ROUTING",
        "insurance": "INSURANCE ROUTING",
        "consulting": "CONSULTING ROUTING",
        "business": "BUSINESS / HR ROUTING",
        "marketing": "MARKETING ROUTING",
        "residential_real_estate": "RES-RE ROUTING",
        "commercial_real_estate": "CRE ROUTING",
    }
    for industry in INDUSTRIES:
        industry_dir = AGENT_ROOT / industry
        if not industry_dir.exists():
            # Phase 1 (CRE refocus): vertical archived under _archived/; its
            # routing add-on test is N/A until un-archived. See docs/CYRENZA_NORTH_STAR.md.
            continue
        agents = list(industry_dir.glob("*.yaml"))
        assert agents, f"no agents under {industry}"
        spec = yaml.safe_load(agents[0].read_text()) or {}
        guidance = spec.get("tool_usage_guidance", "")
        assert addon_keywords[industry] in guidance, industry


def test_regen_script_is_idempotent():
    """The committed agent guidance must equal what regen_tool_guidance.py
    would produce — i.e. ``--check`` passes — verified WITHOUT writing.

    This test used to run the script in write mode first to "normalise",
    which silently rewrote every agent YAML on disk (and, when the template
    drifted to a stale tool vocabulary, corrupted them). ``--check`` proves
    the same idempotency non-destructively, so a CI run can never mutate the
    working tree.
    """
    result = subprocess.run(
        [".venv/bin/python", "tools/regen_tool_guidance.py", "--check"],
        cwd=str(REPO_ROOT), capture_output=True, text=True,
    )
    assert result.returncode == 0, (
        "regen_tool_guidance.py --check reports drift — committed agent "
        "guidance no longer matches the canonical template. Run "
        "`python tools/regen_tool_guidance.py`, review the diff, and commit.\n"
        f"stdout={result.stdout}\nstderr={result.stderr}"
    )


def test_full_roster_loads_via_registry():
    """The registry loads the active roster with no YAML errors.

    Roster (Phase 1 CRE refocus + 2026-06-15 reviewer chop): 20
    user-facing agents (19 CRE incl. the two Tier-1 wedge agents +
    finance-credit-memo, the proven slice kept) + 5 ``_system`` reviewers
    = 25 loaded. The reviewer set was cut from 35 to 5 (generic +
    CRE-vertical + 3 CRE archetypes: underwriting / debt / asset_mgmt);
    the 30 shelved-vertical reviewers live under
    ``_system/_archived/`` (the loader skips ``_archived``). The other
    7 verticals' agents are archived under ``definitions/_archived/``.
    Production callers filter via ``get_for_tenant`` which excludes
    ``_system`` agents, leaving the 20 user-facing.
    See docs/CYRENZA_NORTH_STAR.md.
    """
    from cyrenza.agents.registry import AgentRegistry
    r = AgentRegistry(definitions_path="cyrenza/agents/definitions")
    r.load()
    user_facing = r.get_for_tenant(enabled_industries=[])
    # 20 = 17 legacy CRE + finance-credit-memo + the two Tier-1 wedge
    # agents added 2026-06-10 (cre-credit-memo, cre-rent-roll).
    assert len(user_facing) == 20, f"expected 20 user-facing, got {len(user_facing)}"
    assert r.count == 25, f"expected 25 loaded (20 user-facing + 5 reviewers), got {r.count}"


def _tool_ids(agent) -> set[str]:
    out: set[str] = set()
    for t in agent.tools:
        if isinstance(t, dict):
            name = t.get("name") or t.get("tool_id") or t.get("id")
            if name:
                out.add(name)
        elif isinstance(t, str):
            out.add(t)
    return out


def test_domain_native_tools_wired_by_industry():
    """The domain-native moat tools must be wired to every agent in their
    vertical. The ~2026-04-28 roster refresh silently dropped them to ZERO
    live agents (CapIQ/Westlaw/CoStar invokable by nobody) — a count test
    can't catch that because the agent count never changed. This does.
    """
    from cyrenza.agents.registry import AgentRegistry
    r = AgentRegistry(definitions_path="cyrenza/agents/definitions")
    r.load()
    required: dict[str, str] = {
        # Phase 1 CRE refocus: the finance + legal verticals are archived, so
        # only the CRE domain-native moat tool remains live to assert against.
        # (Restore finance/legal entries when those verticals are un-archived
        # in a later phase — see docs/CYRENZA_NORTH_STAR.md.)
        "commercial_real_estate": "costar_query",
    }
    missing: list[str] = []
    for industry, tool in required.items():
        agents = r.get_by_industry(industry)
        assert agents, f"no agents loaded for industry {industry!r}"
        for agent in agents:
            if tool not in _tool_ids(agent):
                missing.append(f"{agent.agent_id} ({industry}) missing {tool}")
    assert not missing, (
        "Domain-native moat tools not wired (the 2026-04 regression class):\n  "
        + "\n  ".join(missing)
    )


def test_hr_talent_management_routing_mentions_cv_shortlist():
    spec_path = AGENT_ROOT / "business" / "hr_talent_management_v3.yaml"
    if not spec_path.exists():
        import pytest
        pytest.skip(
            "business vertical archived in Phase 1 (CRE refocus); add-on test "
            "N/A until un-archived — see docs/CYRENZA_NORTH_STAR.md"
        )
    spec = yaml.safe_load(spec_path.read_text()) or {}
    guidance = spec.get("tool_usage_guidance", "")
    # The business industry add-on calls out CV shortlists explicitly.
    assert "CV shortlist" in guidance or "cv_shortlist" in guidance


def test_chain_patterns_present_for_discovery_then_batch():
    """The CHAIN PATTERNS section names vault_search → batch_process
    so agents know multi-file analysis follows discovery."""
    for f in _yaml_files():
        spec = yaml.safe_load(f.read_text()) or {}
        guidance = spec.get("tool_usage_guidance", "")
        assert "CHAIN PATTERNS" in guidance
        assert "vault_search → batch_process" in guidance


def test_legacy_metadata_only_phrasing_removed():
    """The pre-Tranche-6 guidance read 'Returns metadata only.' for
    vault_search. That's misleading post-Tranche-6 (results carry
    snippets) — the regen must have replaced it."""
    bad_phrase = "vault_search: Find internal documents by name/type. Use when user mentions a document"
    for f in _yaml_files():
        text = f.read_text()
        assert bad_phrase not in text, f"legacy phrasing left in {f.relative_to(REPO_ROOT)}"


def test_manual_marker_respected():
    """Agents marked ``# MANUAL`` keep their existing guidance — the
    script skips them. We don't seed any in Tranche 6, but the test
    exercises the skip path."""
    from tools.regen_tool_guidance import _has_manual_marker
    assert _has_manual_marker("# MANUAL\ntool_usage_guidance: |\n  custom\n")
    assert not _has_manual_marker("tool_usage_guidance: |\n  no marker\n")
