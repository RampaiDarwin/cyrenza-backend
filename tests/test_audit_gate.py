"""Phase 2 — CI gate.

Shells out to scripts/audit_agents.py and asserts exit 0. If any agent
regresses below the 3.0-per-dimension floor, this test fails and surfaces
the report path for debugging.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


# Re-armed 2026-06-20: the auditor's 5th dimension was redesigned for the v3
# schema — objective/outcome clarity scored from `produces` + the
# system_prompt's scope/boundary signposting, replacing the removed
# `objectives` field. All 20 live agents now clear the 3.0-per-dimension floor.
def test_audit_gate_passes(tmp_path):
    repo_root = Path(__file__).resolve().parent.parent
    # Write to tmp (not the committed agent_health_report.md) so re-arming this
    # gate doesn't dirty the working tree on every suite run.
    report = tmp_path / "agent_health_report.md"
    result = subprocess.run(
        [
            sys.executable, "scripts/audit_agents.py", "--ci",
            "--threshold", "3.0", "--report", str(report),
        ],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )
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
