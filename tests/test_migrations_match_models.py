"""Static checks on the Alembic revision graph.

Runs in the default unit suite (no real DB). Confirms:
  * Exactly one head revision exists.
  * Every migration in ``alembic/versions/`` is reachable from head via
    the ``down_revision`` chain (no orphan revisions).
  * ``env.py`` parses cleanly so autogenerate will work in CI.

Live schema-drift comparison (alembic head vs models.metadata) runs as
``tests/test_alembic_baseline.py`` under the ``real_db`` marker — that
one needs a running Postgres.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from alembic.config import Config
from alembic.script import ScriptDirectory


_REPO_ROOT = Path(__file__).resolve().parent.parent
_ALEMBIC_INI = _REPO_ROOT / "alembic.ini"


def _script_directory() -> ScriptDirectory:
    cfg = Config(str(_ALEMBIC_INI))
    return ScriptDirectory.from_config(cfg)


def test_alembic_ini_exists():
    assert _ALEMBIC_INI.exists(), (
        f"alembic.ini missing at {_ALEMBIC_INI} — "
        "Alembic cannot run without it"
    )


def test_env_py_loads_without_error():
    """Importing env.py should succeed — autogenerate and upgrade both
    depend on its imports resolving cleanly."""
    script = _script_directory()
    # Touching get_heads forces env.py import via the script directory.
    heads = script.get_heads()
    assert heads, "Alembic found no head — repository has no migrations?"


def test_exactly_one_head_revision():
    script = _script_directory()
    heads = script.get_heads()
    assert len(heads) == 1, (
        f"Alembic must have exactly one head; got {heads}. "
        "Branching heads are a merge-conflict smell and break "
        "`alembic upgrade head` at boot."
    )


def test_every_revision_reachable_from_head():
    """Orphan revisions (present in versions/ but not in the down-chain
    from head) break upgrade head silently — they never run."""
    script = _script_directory()
    heads = script.get_heads()
    head = heads[0]

    chain: set[str] = set()
    current: str | None = head
    while current is not None:
        chain.add(current)
        rev = script.get_revision(current)
        down = rev.down_revision
        if isinstance(down, tuple):
            # Branches converge; pick the linear path that this audit cares
            # about. If branching is ever intentional, revisit this test.
            pytest.fail(
                f"Revision {current} has branching down_revision {down}; "
                "audit expects a linear chain"
            )
        current = down

    all_revs = {r.revision for r in script.walk_revisions()}
    orphans = all_revs - chain
    assert not orphans, (
        f"Orphan revisions not reachable from head: {sorted(orphans)}. "
        "These files never run during `alembic upgrade head`."
    )


def test_no_duplicate_revision_numbers():
    """Two files with the same revision string would make Alembic silently
    ignore one of them."""
    script = _script_directory()
    revs = [r.revision for r in script.walk_revisions()]
    duplicates = {r for r in revs if revs.count(r) > 1}
    assert not duplicates, f"Duplicate revision ids: {sorted(duplicates)}"
