"""Finishing item 2 — per-agent `tool_usage_guidance` cleanup.

Asserts every one of the 80 YAMLs has a Phase-1-aligned `create_artifact`
block. Parametrised per agent so a failure names the specific YAML that
drifted.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

DEFINITIONS_ROOT = Path("cyrenza/agents/definitions")
YAMLS = sorted(
    p for p in DEFINITIONS_ROOT.rglob("*.yaml")
    if "_system" not in p.parts   # Tranche 10: skip internal agents
)

# A hand-tailored guidance block carries a "# MANUAL — ... the regen script must
# not overwrite this block" comment directly above tool_usage_guidance. The
# rewriter (scripts/refresh_agents.py --rewrite-tool-usage) honors it and skips
# the file, so a MANUAL agent legitimately never receives the auto-injected
# "Phase-1 two-part model" marker string. Comments don't survive yaml.safe_load,
# so this must scan the RAW text — same guard the rewriter uses.
_MANUAL_RE = re.compile(r"^#\s*MANUAL\b[^\n]*(?:\n#[^\n]*)*\ntool_usage_guidance:", re.M)


def _is_manual(path: Path) -> bool:
    return bool(_MANUAL_RE.search(path.read_text()))


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text()) or {}


@pytest.mark.parametrize("yaml_path", YAMLS, ids=lambda p: p.stem)
class TestPhase1AlignedToolUsage:
    """One parametrised instance per agent."""

    def test_tool_usage_guidance_present(self, yaml_path: Path):
        spec = _load(yaml_path)
        tug = spec.get("tool_usage_guidance") or ""
        assert tug.strip(), (
            f"{yaml_path}: tool_usage_guidance is empty — every agent needs this block"
        )

    def test_create_artifact_mentioned(self, yaml_path: Path):
        spec = _load(yaml_path)
        tug = spec.get("tool_usage_guidance") or ""
        assert "create_artifact" in tug, (
            f"{yaml_path}: tool_usage_guidance never mentions create_artifact — "
            f"agents that produce deliverables should guide its use"
        )

    def test_carries_phase1_marker(self, yaml_path: Path):
        """The Phase-1 marker signals that the rewriter ran cleanly.

        MANUAL agents (# MANUAL block above tool_usage_guidance) are exempt: the
        rewriter deliberately skips them, so the auto-injected marker string is
        never present by design. Their Phase-1 alignment is still enforced —
        test_create_artifact_mentioned, test_names_all_phase1_parameters, and
        test_no_stale_create_artifact_signatures all run for them — so exempting
        only the machine-marker check loses no real coverage.
        """
        if _is_manual(yaml_path):
            pytest.skip("MANUAL guidance block — rewriter marker not expected")
        spec = _load(yaml_path)
        tug = spec.get("tool_usage_guidance") or ""
        assert "Phase-1 two-part model" in tug, (
            f"{yaml_path}: missing Phase-1 two-part-model marker. "
            f"Run: python scripts/refresh_agents.py --rewrite-tool-usage"
        )

    def test_names_all_phase1_parameters(self, yaml_path: Path):
        """The block must mention findings, narrative, and audience — the
        three Phase-1 parameters that matter most."""
        spec = _load(yaml_path)
        tug = spec.get("tool_usage_guidance") or ""
        for keyword in ("`findings`", "`narrative`", "`audience`"):
            assert keyword in tug, (
                f"{yaml_path}: tool_usage_guidance missing keyword {keyword}"
            )

    def test_no_stale_create_artifact_signatures(self, yaml_path: Path):
        """The old `create_artifact(title=..., format=\"docx\")` example must
        not appear anywhere — conflicts with Phase-1's findings-first model."""
        spec = _load(yaml_path)
        tug = spec.get("tool_usage_guidance") or ""
        # Tolerant regex-free checks.
        bad = (
            'create_artifact(title=' in tug
            or "omit content to use your response text" in tug
        )
        assert not bad, (
            f"{yaml_path}: tool_usage_guidance still references stale "
            f"create_artifact signature — rerun the rewriter"
        )


class TestRewriterIdempotence:
    def test_second_run_is_noop(self, tmp_path):
        """The rewriter must be idempotent: a second pass over ALREADY-rewritten
        files changes nothing.

        2026-07-02 rewrite — this test used to invoke the rewriter in WRITE
        mode against the LIVE repo tree as its own setup. That was the
        long-unreproduced "YAML mutation ghost": any hand-tailored guidance
        (the # MANUAL blocks on the flagship CRE agents) got clobbered — the
        round-trip re-serialization dropped their register: blocks — every
        time the full suite ran. Idempotence is now proven HERMETICALLY on a
        tmp copy via the script's --root flag; the repo is never written.
        """
        import shutil
        import subprocess
        import sys

        copy_root = tmp_path / "definitions"
        shutil.copytree("cyrenza/agents/definitions", copy_root)

        def run():
            return subprocess.run(
                [sys.executable, "scripts/refresh_agents.py",
                 "--rewrite-tool-usage", "--root", str(copy_root)],
                capture_output=True, text=True, cwd=".",
            )

        first = run()
        assert first.returncode == 0, first.stderr
        after_first = {p: p.read_bytes() for p in sorted(copy_root.rglob("*.yaml"))}

        second = run()
        assert second.returncode == 0, second.stderr
        drift = [p for p in sorted(copy_root.rglob("*.yaml"))
                 if p.read_bytes() != after_first[p]]
        assert not drift, (
            f"{len(drift)} YAML(s) changed on a second rewriter invocation — "
            f"the rewriter is not idempotent. First: {drift[0] if drift else None}"
        )


class TestFleetSize:
    def test_live_roster_cre_refocus(self):
        """Re-scoped 2026-07 (was ``test_eighty_agents``: len(YAMLS) == 80).

        Stale expectation: the 2026-06 CRE-only refocus shelved the other
        verticals under ``_archived/`` by design, so the pre-refocus
        80-agent headcount can never hold again. YAMLS also deliberately
        sweeps ``_archived/`` + ``_defaults/`` + ``_archetype_references/``
        for the guidance lint above, so its raw length tracks history, not
        the live fleet. Guard what matters now instead: the LIVE roster
        (non-underscore dirs) must not be accidentally emptied, and must
        stay CRE-dominated per the locked single-vertical strategy.
        """
        live = [
            p for p in YAMLS
            if not any(part.startswith("_") for part in p.parts)
        ]
        assert len(live) >= 15, (
            f"Live agent roster collapsed to {len(live)} YAMLs (expected the "
            f"CRE-refocused fleet, >= 15). Did a refactor move or archive the "
            f"live definitions tree?"
        )
        cre = [p for p in live if "commercial_real_estate" in p.parts]
        assert len(cre) > len(live) / 2, (
            f"commercial_real_estate agents ({len(cre)}) are no longer the "
            f"majority of the live roster ({len(live)}) — violates the locked "
            f"CRE-only refocus"
        )
