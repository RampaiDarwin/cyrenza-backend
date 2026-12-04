"""Run the local Cyrenza service from the repository environment.

Desktop shells and coding tools may inject database variables into child
processes. Pydantic correctly gives those variables precedence over ``.env``,
but that is unsafe for the canonical local Auth0 workflow because it can point
identity lookups at a stale database. This launcher intentionally makes the
repository ``.env`` authoritative for local development only.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from dotenv import dotenv_values

_ROOT = Path(__file__).resolve().parents[1]


def load_repository_environment(path: Path | None = None) -> Path:
    """Replace inherited values with the non-empty repository environment."""
    env_path = path or (_ROOT / ".env")
    values = dotenv_values(env_path)
    if not values:
        raise RuntimeError(f"Local environment is missing or empty: {env_path}")
    for key, value in values.items():
        if value:
            os.environ[key] = value
    return env_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", help="Explicit local cyrenza_*_test_* database for an isolated rehearsal")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--storage-directory", type=Path)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Use an unprivileged local port")
    load_repository_environment()
    if args.database:
        from sqlalchemy.engine import make_url

        if not args.database.startswith("cyrenza_") or "_test_" not in args.database or args.port == 8000:
            parser.error("An isolated rehearsal requires an explicit test database and a separate port")
        if args.storage_directory is None:
            parser.error("An isolated rehearsal requires its own storage directory")
        for key in ("DATABASE_URL", "WORKER_DATABASE_URL", "IDENTITY_DATABASE_URL", "PLATFORM_DATABASE_URL", "MIGRATION_DATABASE_URL"):
            url = make_url(os.environ[key])
            if url.host not in {"localhost", "127.0.0.1"}:
                parser.error("Rehearsal databases must use the existing local PostgreSQL service")
            os.environ[key] = url.set(database=args.database).render_as_string(hide_password=False)
        args.storage_directory.mkdir(parents=True, exist_ok=True)
        os.environ.update(ENVIRONMENT="development", AUTH_PROVIDER="local", ALLOW_DEV_AUTH="true",
            STORAGE_BACKEND="local", LOCAL_STORAGE_PATH=str(args.storage_directory.resolve()),
            LOCAL_DEVELOPMENT_NAMESPACE=args.database)
    elif args.storage_directory:
        parser.error("Separate storage requires an explicitly isolated test database")
    os.chdir(_ROOT)
    os.execv(
        sys.executable,
        [
            sys.executable,
            "-m",
            "uvicorn",
            "cyrenza.app:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(args.port),
        ],
    )


if __name__ == "__main__":
    main()
