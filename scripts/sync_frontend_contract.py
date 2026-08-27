"""Synchronize the reviewed backend OpenAPI contract into the workspace app."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FRONTEND = ROOT.parent / "Cyrenza-Platform-Vite"
BACKEND_SPEC = ROOT / "docs" / "api" / "openapi.json"


def _run(argv: list[str], cwd: Path) -> None:
    subprocess.run(argv, cwd=cwd, check=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frontend", type=Path, default=DEFAULT_FRONTEND)
    parser.add_argument(
        "--update",
        action="store_true",
        help="Review and write the current backend contract before synchronizing it.",
    )
    args = parser.parse_args()
    frontend = args.frontend.resolve()
    workspace = frontend / "apps" / "workspace"
    if not (workspace / "package.json").is_file():
        raise SystemExit(f"Workspace frontend not found: {workspace}")
    if args.update:
        _run(
            [sys.executable, "tools/openapi_contract_check.py", "--update"],
            ROOT,
        )
    else:
        _run([sys.executable, "tools/openapi_contract_check.py"], ROOT)

    destination = workspace / "openapi" / "cyrenza-openapi.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(BACKEND_SPEC, destination)
    _run(["pnpm", "--filter", "@cyrenza/workspace", "contract:generate"], frontend)
    _run(["pnpm", "--filter", "@cyrenza/workspace", "contract:check"], frontend)
    _run(["pnpm", "--filter", "@cyrenza/workspace", "type-check"], frontend)
    print("Backend and workspace frontend contracts are synchronized.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
