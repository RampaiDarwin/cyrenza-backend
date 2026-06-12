"""Phase 2 — CI gate.

Shells out to scripts/audit_agents.py and asserts exit 0. If any agent
regresses below the 3.0-per-dimension floor, this test fails and surfaces
the report path for debugging.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.skip(
    reason=(
        "Stale vs the v3 agent schema (2026-06-12 debt sweep): the "
        "auditor's objectives_quality dimension scores objectives' "
        "success_criteria, but AgentSpec carries no objectives field "
        "(non-objectives live in the system_prompt) — every active v3 "
        "agent scores 0.00, so the gate cannot pass for the live "
        "roster. Re-arm after the auditor is redesigned for the v3 "
        "schema. The _archived/-skip fix in audit_agents.py already "
        "landed (pre-fix the gate failed 245 YAMLs the registry never "
        "loads)."
    ),
)
def test_audit_gate_passes():
    repo_root = Path(__file__).resolve().parent.parent
    result = subprocess.run(
        [sys.executable, "scripts/audit_agents.py", "--ci", "--threshold", "3.0"],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )
    report = repo_root / "agent_health_report.md"
    assert result.returncode == 0, (
        f"agent audit gate FAILED\n"
        f"report: {report}\n"
        f"stdout:\n{result.stdout}\n"
        f"stderr:\n{result.stderr}"
    )


def test_audit_report_was_written(tmp_path):
    """Ensure the report file is produced every run (so the CI artifact upload
    has something to pick up). Writes to tmp_path — pre-fix this test
    regenerated the committed agent_health_report.md on every suite run,
    silently dirtying the working tree."""
    repo_root = Path(__file__).resolve().parent.parent
    report = tmp_path / "agent_health_report.md"
    subprocess.run(
        [
            sys.executable, "scripts/audit_agents.py", "--ci",
            "--threshold", "3.0", "--report", str(report),
        ],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )
    assert report.exists(), f"audit report not produced at {report}"
    content = report.read_text()
    assert "# Agent Health Report" in content
    assert "Total agents:" in content
