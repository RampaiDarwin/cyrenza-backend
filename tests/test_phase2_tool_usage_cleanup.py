"""Finishing item 2 — per-agent `tool_usage_guidance` cleanup.

Asserts every one of the 80 YAMLs has a Phase-1-aligned `create_artifact`
block. Parametrised per agent so a failure names the specific YAML that
drifted.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml


DEFINITIONS_ROOT = Path("cyrenza/agents/definitions")
YAMLS = sorted(
    p for p in DEFINITIONS_ROOT.rglob("*.yaml")
    if "_system" not in p.parts   # Tranche 10: skip internal agents
)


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
        """The Phase-1 marker signals that the rewriter ran cleanly."""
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
    def test_second_run_is_noop(self):
        """Running the rewriter twice must leave every file byte-identical."""
        import subprocess
        import sys

        # Capture all YAML contents before.
        before = {p: p.read_bytes() for p in YAMLS}

        # Invoke the rewriter using the current interpreter (sys.executable)
        # — don't assume a ``python`` symlink is on PATH, which is not true on
        # macOS+Homebrew setups where only ``python3`` exists.
        result = subprocess.run(
            [sys.executable, "scripts/refresh_agents.py", "--rewrite-tool-usage"],
            capture_output=True, text=True, cwd=".",
        )
        assert result.returncode == 0, result.stderr

        # Every file must match byte-for-byte.
        drift = [p for p in YAMLS if p.read_bytes() != before[p]]
        assert not drift, (
            f"{len(drift)} YAML(s) changed on a second rewriter invocation — "
            f"the rewriter is not idempotent. First: {drift[0] if drift else None}"
        )


class TestFleetSize:
    def test_eighty_agents(self):
        assert len(YAMLS) == 80
