"""Run the local Cyrenza service from the repository environment.

Desktop shells and coding tools may inject database variables into child
processes. Pydantic correctly gives those variables precedence over ``.env``,
but that is unsafe for the canonical local Auth0 workflow because it can point
identity lookups at a stale database. This launcher intentionally makes the
repository ``.env`` authoritative for local development only.
"""

from __future__ import annotations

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
    load_repository_environment()
    os.environ["PRECOMPUTE_AGENT_EMBEDDINGS"] = "false"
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
            "8000",
        ],
    )


if __name__ == "__main__":
    main()
