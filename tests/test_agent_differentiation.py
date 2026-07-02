"""CI gate: agent differentiation audit.

Invokes ``scripts/audit_agent_differentiation.py`` via subprocess.
Exit codes {0, 2} pass; exit code 1 (HIGH_OVERLAP found) fails the build.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "audit_agent_differentiation.py"


def test_differentiation_audit_has_no_high_overlap_pairs(tmp_path):
    """No pair of agents in the same vertical may exceed the
    HIGH_OVERLAP cosine threshold (default 0.90).

    Report output is routed to ``tmp_path`` so the pytest run never
    rewrites ``docs/agent_differentiation_audit.{md,json}`` (the
    checked-in copies are regenerated manually by running the script
    with its defaults).
    """
    report_md = tmp_path / "agent_differentiation_audit.md"
    report_json = tmp_path / "agent_differentiation_audit.json"
    result = subprocess.run(
        [
            sys.executable, str(SCRIPT), "--ci",
            "--report", str(report_md),
            "--json-out", str(report_json),
        ],
        capture_output=True, text=True, cwd=REPO_ROOT,
    )
    if result.returncode == 2:
        # Embedding provider unavailable — audit skipped by design.
        return
    report_tail = report_md.read_text()[-4000:] if report_md.exists() else "(no report written)"
    assert result.returncode == 0, (
        "Agent differentiation audit found HIGH_OVERLAP pairs.\n"
        "Either merge the agents or make their differentiation visible "
        "in their YAMLs. Regenerate the checked-in report with:\n"
        "  python scripts/audit_agent_differentiation.py\n\n"
        f"report tail:\n{report_tail}\n\n"
        f"stdout:\n{result.stdout}\n\nstderr:\n{result.stderr}"
    )
