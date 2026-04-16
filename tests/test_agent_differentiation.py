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


def test_differentiation_audit_has_no_high_overlap_pairs():
    """No pair of agents in the same vertical may exceed the
    HIGH_OVERLAP cosine threshold (default 0.90)."""
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--ci"],
        capture_output=True, text=True, cwd=REPO_ROOT,
    )
    if result.returncode == 2:
        # Embedding provider unavailable — audit skipped by design.
        return
    assert result.returncode == 0, (
        "Agent differentiation audit found HIGH_OVERLAP pairs.\n"
        "See docs/agent_differentiation_audit.md — either merge the "
        "agents or make their differentiation visible in their YAMLs.\n\n"
        f"stdout:\n{result.stdout}\n\nstderr:\n{result.stderr}"
    )
