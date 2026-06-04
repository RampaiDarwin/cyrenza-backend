"""Static gate: no undefined-name / unbound-local bugs in live ``cyrenza/`` code.

This is the guard that would have caught the P0 ``NameError`` crash class —
the live, shipping bugs where a name was used without an in-scope binding:

* ``routers/artifacts.py`` — ``require_workspace_member`` imported only inside
  one function but called by nine endpoints (every artifact GET/preview/
  download/provenance/revisions request raised ``NameError``).
* ``scheduler/runner.py`` — ``select`` never imported in the routing-tuner
  aggregation (cron crashed on fire).
* ``tools/create_artifact.py`` — a nested helper called before its ``def``.
* ``pipeline/stream.py`` — ``_metrics`` used outside the function that imported
  it; ``get_model`` shadowed by a later local import; ``conv`` referenced
  before assignment.

ruff F821 (undefined name) + F823 (local referenced before assignment) flag
exactly this class. Gating on it in CI stops the whole class from shipping
again.

Known-safe exceptions: a few PEP 484 *quoted* forward-reference annotations
(string annotations on return types / parameters) name types that are not
imported in module scope. They are never evaluated at runtime, so they are not
bugs. They are allow-listed by symbol name below and tracked for a follow-up
lint cleanup (add ``TYPE_CHECKING`` imports). Everything else must be zero.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent

# Runtime-safe quoted forward-reference annotations. These are the ONLY
# permitted F821/F823 entries. A NEW undefined name (i.e. a real bug like the
# P0 crashes) will not match this set and will fail the gate. Adding a new
# entry here must be a conscious decision that the name is a string annotation,
# not a runtime reference.
_FORWARD_REF_ALLOWLIST = {
    "TenantContext",
    "RouteDecision",
    "AgentBehaviorBaselineRow",
}


def _ruff_undefined_name_findings() -> list[str]:
    """Return concise ruff F821/F823 lines for ``cyrenza/`` (one per finding)."""
    base_cmd = ["ruff", "check", "cyrenza", "--select", "F821,F823",
                "--output-format", "concise", "--no-cache"]
    if shutil.which("ruff") is None:
        base_cmd = [sys.executable, "-m", "ruff", *base_cmd[1:]]

    proc = subprocess.run(
        base_cmd, cwd=_REPO_ROOT, capture_output=True, text=True,
    )
    findings: list[str] = []
    for raw in proc.stdout.splitlines():
        line = raw.strip()
        if not line or line.startswith("warning:") or line.startswith("Found"):
            continue
        if "F821" in line or "F823" in line:
            findings.append(line)
    return findings


def test_no_undefined_names_in_live_code() -> None:
    offenders = [
        finding
        for finding in _ruff_undefined_name_findings()
        if not any(f"`{sym}`" in finding for sym in _FORWARD_REF_ALLOWLIST)
    ]
    assert not offenders, (
        "ruff found undefined-name / unbound-local errors in live code "
        "(the P0 NameError crash class). Fix the underlying bug, or — only "
        "for a runtime-safe quoted forward-ref annotation — add the symbol "
        "to _FORWARD_REF_ALLOWLIST in this file:\n  "
        + "\n  ".join(offenders)
    )
