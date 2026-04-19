"""Phase 2 — CI gate.

Shells out to scripts/audit_agents.py and asserts exit 0. If any agent
regresses below the 3.0-per-dimension floor, this test fails and surfaces
the report path for debugging.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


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


def test_audit_report_was_written():
    """Ensure the report file is produced every run (so the CI artifact upload
    has something to pick up)."""
    repo_root = Path(__file__).resolve().parent.parent
    report = repo_root / "agent_health_report.md"
    # Trigger a run regardless of prior state.
    subprocess.run(
        [sys.executable, "scripts/audit_agents.py", "--ci", "--threshold", "3.0"],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )
    assert report.exists(), f"audit report not produced at {report}"
    content = report.read_text()
    assert "# Agent Health Report" in content
    assert "Total agents:" in content
