"""CI gate: dormant feature flags.

Runs ``scripts/check_no_dormant_flags.py`` as part of the regular test
suite so new ``bool = False`` settings in ``cyrenza/config.py`` get
flagged the moment they land, not three tranches later when someone
audits and finds 5k LOC of dormant code.

The rule (see CONTRIBUTING.md "How We Ship"):

* New features land default-on.
* Any ``False``-defaulted boolean setting must be on the script's
  allowlist with a category and a real reason.

Failing this test is not a nuisance — it is the repo asking "are you
sure you want to ship this behind a dormant flag?" before the fact,
instead of "why did we ship 80 tranches' worth of dark-matter
features?" after.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "check_no_dormant_flags.py"


def test_no_dormant_flags_in_config():
    """Default check: no bool=False setting lacking an allowlist entry."""
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        capture_output=True, text=True, cwd=REPO_ROOT,
    )
    assert result.returncode == 0, (
        f"Dormant flag(s) detected — see scripts/check_no_dormant_flags.py "
        f"and CONTRIBUTING.md 'How We Ship'.\n\n"
        f"stdout:\n{result.stdout}\n\nstderr:\n{result.stderr}"
    )


def test_allowlist_has_no_stale_entries():
    """Audit mode: allowlist entries must correspond to live settings
    (prevents rot — if a flag is removed, its allowlist entry goes too)."""
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--audit"],
        capture_output=True, text=True, cwd=REPO_ROOT,
    )
    assert result.returncode == 0, (
        f"Stale entries in _ALLOWLIST. Remove them.\n\n"
        f"stderr:\n{result.stderr}"
    )


def test_checker_fails_on_dormant_flag_injection(tmp_path):
    """Prove the checker actually catches a violation. Creates a
    modified copy of config.py with a fake dormant flag and runs
    the AST-parser logic directly against it."""
    import importlib.util

    # Import the checker module by path (it lives outside package root).
    spec = importlib.util.spec_from_file_location(
        "_dormant_flag_check_under_test", str(SCRIPT),
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    # Real config source + a synthetic dormant flag appended to the
    # Settings class.
    original = (REPO_ROOT / "cyrenza" / "config.py").read_text()
    injected = original.replace(
        "    # --- Rate Limiting ---",
        "    synthetic_dormant_feature_enabled: bool = False\n\n"
        "    # --- Rate Limiting ---",
        1,
    )
    assert injected != original, "Injection marker missing from config.py"

    hits = mod._find_bool_false_settings(injected)
    names = {name for name, _ in hits}

    # Checker MUST surface the synthetic flag when parsing the mutated source.
    assert "synthetic_dormant_feature_enabled" in names, (
        "Checker failed to detect injected dormant flag. Likely cause: "
        "AST walker no longer recognizes the Settings class body."
    )
    # And the synthetic flag should NOT be in the allowlist.
    assert "synthetic_dormant_feature_enabled" not in mod._ALLOWLIST
