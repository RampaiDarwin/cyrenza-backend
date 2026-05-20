"""Phase D tests: every agent's tool_usage_guidance carries the
canonical decision matrix, and the regen script is idempotent."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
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
        agents = list((AGENT_ROOT / industry).glob("*.yaml"))
        assert agents, f"no agents under {industry}"
        spec = yaml.safe_load(agents[0].read_text()) or {}
        guidance = spec.get("tool_usage_guidance", "")
        assert addon_keywords[industry] in guidance, industry


def test_regen_script_is_idempotent():
    """Running the regen script twice produces no new diff.

    Other tests in the suite (``test_phase2_tool_usage_cleanup``) may
    invoke ``scripts/refresh_agents.py --rewrite-tool-usage`` which
    could mutate YAMLs via a YAML-dump round-trip. This test verifies
    idempotence by first normalising to the canonical shape, snapshotting,
    running ``--check``, and then verifying no byte-level drift
    post-check."""
    # Normalise first so we don't depend on whatever test-order state
    # left on disk.
    normalise = subprocess.run(
        [".venv/bin/python", "tools/regen_tool_guidance.py"],
        cwd=str(REPO_ROOT), capture_output=True, text=True,
    )
    assert normalise.returncode == 0, normalise.stderr

    snapshot = {f: f.read_text() for f in _yaml_files()}
    result = subprocess.run(
        [".venv/bin/python", "tools/regen_tool_guidance.py", "--check"],
        cwd=str(REPO_ROOT), capture_output=True, text=True,
    )
    assert result.returncode == 0, (
        f"--check failed after normalise:\n"
        f"stdout={result.stdout}\nstderr={result.stderr}"
    )
    for f, content in snapshot.items():
        assert f.read_text() == content


def test_all_80_agents_load_via_registry():
    """Phase D didn't break any agent's YAML structure.

    The total is 80 user-facing + generic ``system-reviewer`` + one
    specialist reviewer per vertical in ``INDUSTRY_REVIEWER_AGENT_IDS``.
    Production callers filter via ``get_for_tenant`` which excludes
    ``_system`` agents.
    """
    from cyrenza.agents.registry import AgentRegistry
    from cyrenza.tools.artifact_synthesis.reviewer import (
        INDUSTRY_REVIEWER_AGENT_IDS,
    )
    r = AgentRegistry(definitions_path="cyrenza/agents/definitions")
    r.load()
    expected_system = 1 + len(INDUSTRY_REVIEWER_AGENT_IDS)
    assert r.count == 80 + expected_system
    user_facing = r.get_for_tenant(enabled_industries=[])
    assert len(user_facing) == 80


def test_hr_talent_management_routing_mentions_cv_shortlist():
    spec_path = AGENT_ROOT / "business" / "hr_talent_management_v3.yaml"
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
