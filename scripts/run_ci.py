#!/usr/bin/env python3
"""Local CI stopgap — faithfully mirrors the PR-tier jobs in .github/workflows/ci.yml.

GitHub Actions has NEVER succeeded on this repo (every run fails at startup
with `startup_failure`). It is an account/repo-level block — proven NOT a
file bug: actionlint is clean and a valid manual dispatch fails identically.
The fix lives in GitHub billing/verification settings, not in code. Until
Actions is unblocked, this runner enforces the same gates on a developer
machine.

Faithfulness contract
----------------------
Every PR-tier job in ci.yml is wired in here with the SAME command and the
SAME pytest marker exclusions. A gate that currently FAILS locally is STILL
included and reported truthfully — the runner never drops or hides a failing
gate to make itself green. The honest local state lives in
docs/runbooks/local_ci.md.

Stdlib only (argparse, subprocess, time, shutil, sys, os, pathlib). No deps.

Usage
-----
    python scripts/run_ci.py            # --full (default): every PR-tier gate
    python scripts/run_ci.py --fast     # lint + dormant flags + Assistant runtime contract
    python scripts/run_ci.py --list     # print the gate table and exit
    python scripts/run_ci.py --with-infra   # additionally run real_db + real_redis against ephemeral test URLs

Environment toggles
-------------------
    CYRENZA_ROUTING_CALIBRATED=1   include the calibrated routing-quality suite
                                   (mirrors ci.yml's `if: vars.ROUTING_CALIBRATED`)
    CYRENZA_TEST_DB_URL=...        ephemeral Postgres URL for the real_db gate (--with-infra)
    CYRENZA_TEST_REDIS_URL=...     ephemeral Redis URL for the real_redis gate (--with-infra)

Exit code: 1 if ANY selected gate fails, 0 only if all selected gates pass.
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

# The repo root is the parent of scripts/. All gates run from here so the
# commands match ci.yml's working directory (the checkout root) exactly.
REPO_ROOT = Path(__file__).resolve().parent.parent

# Dev-database ports that must NEVER be the target of the destructive infra
# gates. The local dev Postgres lives on :5433 (per the infrastructure notes);
# the default Postgres port :5432 is also guarded so an unset/leftover env var
# pointing at a developer's primary DB can't get truncated by real_db tests.
_FORBIDDEN_DB_PORTS = (":5433", ":5432")


# --------------------------------------------------------------------------- #
# Interpreter + ruff resolution
# --------------------------------------------------------------------------- #
def _resolve_python() -> str:
    """Prefer the repo venv interpreter; fall back to the current one."""
    venv_py = REPO_ROOT / ".venv" / "bin" / "python"
    if venv_py.exists():
        return str(venv_py)
    return sys.executable


def _resolve_ruff() -> str:
    """Prefer the repo venv ruff (>= CI floor); fall back to PATH ruff."""
    venv_ruff = REPO_ROOT / ".venv" / "bin" / "ruff"
    if venv_ruff.exists():
        return str(venv_ruff)
    path_ruff = shutil.which("ruff")
    if path_ruff:
        return path_ruff
    # Last resort: `python -m ruff` so the gate still attempts to run and
    # fails loudly rather than vanishing.
    return ""


PYTHON = _resolve_python()
RUFF = _resolve_ruff()


def _pytest(args: str) -> list[str]:
    """Build a pytest argv that mirrors ci.yml's local-canonical invocation.

    ci.yml uses `--tb=short`; the local-canonical commands tighten that to
    `--tb=line` and pin `-p no:cacheprovider` so runs are reproducible on a
    dev box regardless of a stale .pytest_cache. The marker sets and target
    paths are identical to ci.yml.
    """
    return [
        PYTHON,
        "-m",
        "pytest",
        *shlex.split(args),
        "--tb=line",
        "-p",
        "no:cacheprovider",
    ]


# --------------------------------------------------------------------------- #
# Gate definitions
# --------------------------------------------------------------------------- #
@dataclass
class Gate:
    name: str
    mirrors: str  # the ci.yml job name this gate reproduces
    tier: str  # "fast" | "full" | "infra" | "routing"
    argv: list[str] = field(default_factory=list)
    # When set, the gate is conditionally included and this callable returns
    # (should_run, skip_reason). A skipped gate prints a visible SKIPPED line.
    gate_check: object | None = None


def _ruff_argv() -> list[str]:
    if RUFF:
        return [RUFF, "check", "cyrenza", "scripts", "tests"]
    # No ruff binary anywhere — degrade to `python -m ruff` so the failure is
    # explicit (ModuleNotFoundError) rather than a silently-dropped gate.
    return [PYTHON, "-m", "ruff", "check", "cyrenza", "scripts", "tests"]


def _mypy_argv() -> list[str]:
    """Use the project interpreter so declared stubs and SDKs are visible."""
    return [PYTHON, "-m", "mypy", "cyrenza"]


def _bandit_argv() -> list[str]:
    return [PYTHON, "-m", "bandit", "-r", "cyrenza", "-q", "-ll"]


def _pip_audit_argv() -> list[str]:
    return [
        PYTHON,
        "-m",
        "pip_audit",
        "--local",
        "--skip-editable",
        "--cache-dir",
        str(Path(tempfile.gettempdir()) / "cyrenza-pip-audit"),
        "--progress-spinner",
        "off",
    ]


# Standard PR-tier gates — these always run on --full and the fast subset on
# --fast. Order matches the ci.yml job list (lint first, bellwether last).
STANDARD_GATES: list[Gate] = [
    Gate(
        name="lint",
        mirrors="lint (Lint (ruff))",
        tier="fast",
        argv=_ruff_argv(),
    ),
    Gate(
        name="type-check",
        mirrors="lint (Mypy application type contract)",
        tier="fast",
        argv=_mypy_argv(),
    ),
    Gate(
        name="security-scan",
        mirrors="lint (Bandit medium/high security contract)",
        tier="fast",
        argv=_bandit_argv(),
    ),
    Gate(
        name="dependency-audit",
        mirrors="lint (Dependency vulnerability contract)",
        tier="fast",
        argv=_pip_audit_argv(),
    ),
    Gate(
        name="dormant-flag-gate",
        mirrors="dormant-flag-gate (Dormant-flag CI gate)",
        tier="fast",
        # ci.yml runs two steps (check, then --audit). We chain them in one
        # gate via a tiny shell so a failure in EITHER step fails the gate,
        # matching the job's two-step semantics.
        argv=[
            PYTHON,
            "-c",
            (
                "import subprocess,sys;"
                "rc=subprocess.run([sys.executable,'scripts/check_no_dormant_flags.py']).returncode;"
                "rc=rc or subprocess.run([sys.executable,'scripts/check_no_dormant_flags.py','--audit']).returncode;"
                "sys.exit(rc)"
            ),
        ],
    ),
    Gate(
        name="assistant-runtime-contract",
        mirrors="assistant-runtime-contract (Cyrenza Assistant runtime contract)",
        tier="fast",
        argv=_pytest(
            "tests/test_cyrenza_assistant_contract.py "
            "tests/test_cre_capability_packs.py -q"
        ),
    ),
    Gate(
        name="unit-tests",
        mirrors="unit-tests (Unit tests (mocked LLM))",
        tier="full",
        argv=_pytest(
            'tests/ -m "not integration and not chaos and not real_db '
            'and not real_redis and not e2e" -q'
        ),
    ),
    Gate(
        name="cre-pipeline",
        mirrors="cre-pipeline (CRE pipeline acceptance)",
        tier="full",
        argv=_pytest("tests/test_cre_transaction_e2e.py -q"),
    ),
]


def _check_routing() -> tuple[bool, str]:
    if os.environ.get("CYRENZA_ROUTING_CALIBRATED") == "1":
        return True, ""
    return (
        False,
        "CYRENZA_ROUTING_CALIBRATED != 1 (mirrors ci.yml `if: vars.ROUTING_CALIBRATED`; "
        "calibrated routing needs a paid/rate-limited embedding + Gemini provider)",
    )


def _check_db() -> tuple[bool, str]:
    url = os.environ.get("CYRENZA_TEST_DB_URL", "").strip()
    if not url:
        return False, "CYRENZA_TEST_DB_URL is unset (refusing to guess a DB; point it at an EPHEMERAL test Postgres)"
    bad = next((p for p in _FORBIDDEN_DB_PORTS if p in url), None)
    if bad:
        return (
            False,
            f"CYRENZA_TEST_DB_URL points at dev port {bad} — real_db tests are DESTRUCTIVE; "
            "refusing to run against the dev DB. Use an ephemeral container on a different port.",
        )
    return True, ""


def _check_redis() -> tuple[bool, str]:
    url = os.environ.get("CYRENZA_TEST_REDIS_URL", "").strip()
    if not url:
        return False, "CYRENZA_TEST_REDIS_URL is unset (refusing to guess; point it at an EPHEMERAL test Redis)"
    # Guard against the dev Redis on :6379 db 0. The CI uses db 15 explicitly;
    # require a non-default logical DB so a real_redis flush can't wipe dev keys.
    if ":6379" in url and not url.rstrip("/").endswith(("/15", "/14", "/13", "/12", "/11", "/10")):
        return (
            False,
            "CYRENZA_TEST_REDIS_URL targets :6379 on a low/default logical DB — real_redis tests FLUSH; "
            "use an ephemeral Redis or an explicit high DB index (e.g. redis://localhost:6380/15).",
        )
    return True, ""


# Routing gate — included only when CYRENZA_ROUTING_CALIBRATED=1. Mirrors the
# ci.yml `routing-quality` job (three test files) which is itself gated on the
# repo variable ROUTING_CALIBRATED.
ROUTING_GATE = Gate(
    name="routing-quality",
    mirrors="routing-quality (Routing quality (calibrated))",
    tier="routing",
    argv=_pytest(
        "tests/test_routing_quality.py tests/test_routing_multilingual.py tests/test_routing_ambiguity.py -q"
    ),
    gate_check=_check_routing,
)

# Infra gates — included only with --with-infra AND a valid ephemeral URL.
# These mirror ci.yml's rls-integration (real Postgres) + rate-limit-integration
# (real Redis) service-container jobs.
INFRA_GATES: list[Gate] = [
    Gate(
        name="rls-integration",
        mirrors="rls-integration (RLS integration (real Postgres))",
        tier="infra",
        argv=_pytest("tests/ -m real_db -q"),
        gate_check=_check_db,
    ),
    Gate(
        name="rate-limit-integration",
        mirrors="rate-limit-integration (Rate-limit integration (real Redis))",
        tier="infra",
        argv=_pytest("tests/ -m real_redis -q"),
        gate_check=_check_redis,
    ),
]


# --------------------------------------------------------------------------- #
# Selection
# --------------------------------------------------------------------------- #
def select_gates(mode: str, with_infra: bool) -> tuple[list[Gate], list[tuple[Gate, str]]]:
    """Return (to_run, skipped) where skipped is [(gate, reason), ...].

    Every gate that COULD apply but is being held back appears in `skipped`
    with a reason, so no PR-tier job is ever silently omitted from the report.
    """
    to_run: list[Gate] = []
    skipped: list[tuple[Gate, str]] = []

    if mode == "fast":
        to_run = [g for g in STANDARD_GATES if g.tier == "fast"]
        # The full-only standard gates are intentionally held back in --fast.
        for g in STANDARD_GATES:
            if g.tier != "fast":
                skipped.append((g, "not in --fast subset (run `make ci` for the full PR-tier set)"))
    else:  # full
        to_run = list(STANDARD_GATES)

    # Routing gate: applies in both modes per its env toggle.
    should_run, reason = _check_routing()
    if should_run:
        to_run.append(ROUTING_GATE)
    else:
        skipped.append((ROUTING_GATE, reason))

    # Infra gates: only considered with --with-infra; otherwise listed skipped.
    for g in INFRA_GATES:
        if not with_infra:
            skipped.append((g, "--with-infra not passed"))
            continue
        should_run, reason = g.gate_check()  # type: ignore[operator]
        if should_run:
            to_run.append(g)
        else:
            skipped.append((g, reason))

    return to_run, skipped


# --------------------------------------------------------------------------- #
# Execution + reporting
# --------------------------------------------------------------------------- #
@dataclass
class Result:
    gate: Gate
    passed: bool
    duration_s: float
    returncode: int


def run_gate(gate: Gate) -> Result:
    header = f"  RUN  {gate.name}  (mirrors {gate.mirrors})"
    print("\n" + "=" * len(header))
    print(header)
    print("=" * len(header))
    print(f"  $ {' '.join(gate.argv)}\n", flush=True)
    start = time.monotonic()
    # Stream output live: inherit stdout/stderr, no capture.
    gate_environment = os.environ.copy()
    gate_environment.setdefault(
        "PIP_CACHE_DIR",
        str(Path(tempfile.gettempdir()) / "cyrenza-pip-cache"),
    )
    proc = subprocess.run(
        gate.argv,
        cwd=str(REPO_ROOT),
        env=gate_environment,
    )
    elapsed = time.monotonic() - start
    passed = proc.returncode == 0
    status = "PASS" if passed else "FAIL"
    print(f"\n  {status}  {gate.name}  ({elapsed:.1f}s, exit {proc.returncode})", flush=True)
    return Result(gate=gate, passed=passed, duration_s=elapsed, returncode=proc.returncode)


def _fmt_duration(s: float) -> str:
    return f"{s:.1f}s"


def print_gate_table(to_run: list[Gate], skipped: list[tuple[Gate, str]]) -> None:
    """Print the planned gate table for --list (no execution)."""
    rows = [(g.name, g.mirrors, g.tier, "WILL RUN") for g in to_run]
    rows += [(g.name, g.mirrors, g.tier, "SKIPPED") for g, _ in skipped]
    name_w = max((len(r[0]) for r in rows), default=4)
    mir_w = max((len(r[1]) for r in rows), default=6)
    tier_w = max((len(r[2]) for r in rows), default=4)
    header = f"{'JOB':<{name_w}}  {'MIRRORS (ci.yml)':<{mir_w}}  {'TIER':<{tier_w}}  PLAN"
    print(header)
    print("-" * len(header))
    for name, mirrors, tier, plan in rows:
        print(f"{name:<{name_w}}  {mirrors:<{mir_w}}  {tier:<{tier_w}}  {plan}")
    if skipped:
        print("\nSkip reasons:")
        for g, reason in skipped:
            print(f"  - {g.name}: {reason}")


def print_summary(results: list[Result], skipped: list[tuple[Gate, str]]) -> None:
    print("\n" + "=" * 72)
    print("  LOCAL CI SUMMARY  (mirrors .github/workflows/ci.yml PR-tier jobs)")
    print("=" * 72)

    all_rows = [(r.gate.name, r.gate.mirrors, "PASS" if r.passed else "FAIL", _fmt_duration(r.duration_s)) for r in results]
    all_rows += [(g.name, g.mirrors, "SKIPPED", "-") for g, _ in skipped]

    name_w = max((len(r[0]) for r in all_rows), default=4)
    mir_w = max((len(r[1]) for r in all_rows), default=6)
    res_w = max((len(r[2]) for r in all_rows), default=6)

    header = f"  {'job':<{name_w}}  {'mirrors':<{mir_w}}  {'result':<{res_w}}  time"
    print(header)
    print("  " + "-" * (len(header) - 2))
    for name, mirrors, res, dur in all_rows:
        print(f"  {name:<{name_w}}  {mirrors:<{mir_w}}  {res:<{res_w}}  {dur}")

    if skipped:
        print("\n  Skipped (not run this invocation — reason shown):")
        for g, reason in skipped:
            print(f"    - {g.name}: {reason}")

    failures = [r for r in results if not r.passed]
    print("\n" + "=" * 72)
    if failures:
        names = ", ".join(r.gate.name for r in failures)
        print(f"  RESULT: FAIL — {len(failures)} gate(s) failed: {names}")
    else:
        print(f"  RESULT: PASS — all {len(results)} selected gate(s) passed")
    print("=" * 72, flush=True)


# --------------------------------------------------------------------------- #
# Entrypoint
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="run_ci.py",
        description="Local CI stopgap mirroring the PR-tier jobs in .github/workflows/ci.yml.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--fast",
        action="store_true",
        help="fast pre-push subset: lint, security, dormant flags, and Assistant runtime contract",
    )
    group.add_argument(
        "--full",
        action="store_true",
        help="all PR-tier gates (default)",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="print the planned gate table and exit (no execution)",
    )
    parser.add_argument(
        "--with-infra",
        action="store_true",
        help="additionally run real_db + real_redis gates against ephemeral CYRENZA_TEST_* URLs",
    )
    args = parser.parse_args(argv)

    mode = "fast" if args.fast else "full"
    to_run, skipped = select_gates(mode, with_infra=args.with_infra)

    if args.list:
        print(f"Mode: --{mode}    Interpreter: {PYTHON}    Ruff: {RUFF or '(python -m ruff fallback)'}\n")
        print_gate_table(to_run, skipped)
        return 0

    print(f"Local CI — mode --{mode}")
    print(f"  repo root:   {REPO_ROOT}")
    print(f"  interpreter: {PYTHON}")
    print(f"  ruff:        {RUFF or '(python -m ruff fallback)'}")
    print(f"  gates to run: {len(to_run)}    skipped: {len(skipped)}")

    results: list[Result] = []
    for gate in to_run:
        results.append(run_gate(gate))

    print_summary(results, skipped)
    return 1 if any(not r.passed for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
