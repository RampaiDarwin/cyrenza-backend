"""Fail-closed checks for a Cyrenza engineering workstation.

The doctor is deliberately read-only. It verifies the repository, toolchain,
database identity contract and sibling frontend contract without installing,
starting, migrating or deleting anything.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FRONTEND = ROOT.parent / "Cyrenza-Platform-Vite"
EXPECTED_DATABASE = "cyrenza_cre_enterprise"
ROLE_URLS = {
    "DATABASE_URL": "cyrenza_runtime",
    "MIGRATION_DATABASE_URL": "cyrenza_migration",
    "IDENTITY_DATABASE_URL": "cyrenza_identity",
    "WORKER_DATABASE_URL": "cyrenza_worker",
    "PLATFORM_DATABASE_URL": "cyrenza_platform",
}


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str
    required: bool = True


def _command_version(command: str, *args: str) -> tuple[bool, str]:
    executable = shutil.which(command)
    if executable is None:
        return False, "not found"
    result = subprocess.run(
        [executable, *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    output = (result.stdout or result.stderr).strip().splitlines()
    return result.returncode == 0, output[0] if output else executable


def _database_contract(environment: dict[str, str | None]) -> list[Check]:
    checks: list[Check] = []
    locations: set[tuple[str, int | None, str | None]] = set()
    for variable, expected_role in ROLE_URLS.items():
        value = str(environment.get(variable) or "")
        if not value:
            checks.append(Check(variable, False, "missing from .env"))
            continue
        try:
            url = make_url(value)
        except Exception:
            checks.append(Check(variable, False, "is not a valid database URL"))
            continue
        safe_location = f"{url.host or 'localhost'}:{url.port or 5432}/{url.database}"
        correct = (
            url.drivername.startswith("postgresql")
            and url.username == expected_role
            and url.database == EXPECTED_DATABASE
            and (url.host or "localhost") in {"localhost", "127.0.0.1", "::1"}
        )
        checks.append(Check(
            variable,
            correct,
            f"{expected_role} at {safe_location}" if correct else (
                f"expected local {expected_role} on database {EXPECTED_DATABASE}; "
                f"found {url.username or 'no role'} at {safe_location}"
            ),
        ))
        locations.add((url.host or "localhost", url.port, url.database))
    checks.append(Check(
        "database identity convergence",
        len(locations) == 1,
        "all five identities target one database" if len(locations) == 1 else (
            "database identities point at different databases"
        ),
    ))
    return checks


def _jwt_secret_contract(environment: dict[str, str | None]) -> Check:
    """Require an HMAC key that does not trigger PyJWT's SHA-256 warning."""
    value = str(environment.get("JWT_SECRET") or "")
    return Check(
        "local JWT signing key",
        len(value.encode("utf-8")) >= 32,
        "32 bytes or longer" if len(value.encode("utf-8")) >= 32 else (
            "must be at least 32 bytes; the value is never printed"
        ),
    )


def collect_checks(frontend: Path = DEFAULT_FRONTEND) -> list[Check]:
    checks: list[Check] = []
    checks.append(Check(
        "Python",
        sys.version_info >= (3, 12),
        sys.version.split()[0] + " (3.12+ required for the canonical toolchain)",
    ))
    for command, args, required in (
        ("uv", ("--version",), True),
        ("psql", ("--version",), True),
        ("docker", ("--version",), True),
        ("node", ("--version",), True),
        ("pnpm", ("--version",), True),
    ):
        ok, detail = _command_version(command, *args)
        checks.append(Check(command, ok, detail, required=required))

    environment_path = ROOT / ".env"
    checks.append(Check(
        "backend .env",
        environment_path.is_file(),
        str(environment_path),
    ))
    if environment_path.is_file():
        environment = dotenv_values(environment_path)
        checks.extend(_database_contract(environment))
        checks.append(_jwt_secret_contract(environment))
        auth_provider = str(environment.get("AUTH_PROVIDER") or "local")
        checks.append(Check(
            "authentication mode",
            auth_provider in {"local", "auth0"},
            auth_provider,
        ))

    baseline_files = sorted((ROOT / "alembic" / "versions").glob("*.py"))
    checks.append(Check(
        "database baseline",
        [path.name for path in baseline_files] == ["001_cre_baseline.py"],
        ", ".join(path.name for path in baseline_files) or "missing",
    ))

    checks.append(Check(
        "frontend sibling",
        (frontend / "apps" / "workspace" / "package.json").is_file(),
        str(frontend),
    ))
    backend_contract = ROOT / "docs" / "api" / "openapi.json"
    frontend_contract = (
        frontend / "apps" / "workspace" / "openapi" / "cyrenza-openapi.json"
    )
    contracts_match = (
        backend_contract.is_file()
        and frontend_contract.is_file()
        and backend_contract.read_bytes() == frontend_contract.read_bytes()
    )
    checks.append(Check(
        "backend/frontend API snapshot",
        contracts_match,
        "identical" if contracts_match else "run `make contracts-update`",
    ))
    return checks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frontend", type=Path, default=DEFAULT_FRONTEND)
    args = parser.parse_args()
    checks = collect_checks(args.frontend.resolve())
    for check in checks:
        marker = "PASS" if check.ok else ("FAIL" if check.required else "WARN")
        print(f"[{marker}] {check.name}: {check.detail}")
    failures = [check for check in checks if check.required and not check.ok]
    if failures:
        print(f"\nDevelopment doctor failed: {len(failures)} required check(s).")
        return 1
    print("\nDevelopment workstation contract is satisfied.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
