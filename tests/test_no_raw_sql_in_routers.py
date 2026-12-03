"""CI gate: prevent new raw SQL in ``cyrenza/routers/``.

Routers should delegate to typed query helpers (see the
``cyrenza/vault/queries.py`` pattern). This test records the current
count of ``session.execute(`` occurrences per router file and fails
when any file's count goes UP — a cheap regression gate that doesn't
force the full migration today.

When you legitimately reduce a count by moving SQL into a helper, the
test will remind you to update the baseline here. That's intentional —
the baseline should decay to zero over time.
"""

from __future__ import annotations

from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_ROUTERS_DIR = _REPO_ROOT / "cyrenza" / "routers"


# Current baseline (2026-04-18). Every entry is the MAXIMUM acceptable
# count for that file. Additions fail CI; reductions are rewarded by
# updating the baseline to the new lower value.
# Keyed on paths relative to ``cyrenza/routers/`` so sub-packages (e.g.
# ``admin/debug.py``) can be tracked individually.
_RAW_SQL_BASELINE: dict[str, int] = {
    "__init__.py": 0,
    "_vault_upload_schema.py": 0,
    "admin/__init__.py": 0,
    "admin/_common.py": 0,
    "admin/embedding_budget.py": 3,
    "admin/quotas.py": 2,
    "admin/templates.py": 5,
    "admin/tenants.py": 1,
    "admin/walls.py": 2,
    "api_keys.py": 3,
    "artifacts.py": 3,  # Workspace artifact catalog moved into typed workspace queries.
    # Phase D password-rotation flow added a 2-query session-revoke
    # sweep on top of the pre-existing 2 (refresh-token + user lookup).
    # 2026-05-20 — bumped 4→6 to reflect 2 additional typed queries on
    # this router; pre-existing drift from a prior change that landed
    # without ratcheting.
    "auth.py": 0,
    "batches.py": 0,
    "billing.py": 0,
    "chat.py": 0,
    "collections.py": 0,
    # Citation preview delegates to the canonical Vault authorization helper;
    # no direct SQL remains in the router.
    "citations.py": 0,
    "connectors.py": 2,
    "conversations.py": 3,
    "cre_intake.py": 0,
    "cre_decisions.py": 0,
    "cre_deals.py": 0,
    "cre_document_intelligence.py": 0,
    "cre_policy.py": 0,
    "cre_precedents.py": 0,
    "cre_professional_work.py": 0,
    "cre_production.py": 0,
    "cre_property_performance.py": 0,
    "cre_tabular.py": 0,
    "cre_tables.py": 0,
    "cre_underwriting.py": 0,
    "cre_valuation.py": 0,
    "deal_sharing.py": 0,
    "email.py": 0,
    "native.py": 0,
    "firm_knowledge.py": 4,
    # User-facing read surface over the moat — list live POVs (1) + detail
    # with supporting-artifact resolution (2) + keyword precedent search (1).
    "firm_knowledge_reads.py": 4,
    "gdpr.py": 0,
    # 2026-07-02 — bumped 1→2: the /readyz readiness gate added a second
    # `SELECT 1` Postgres liveness probe alongside the pre-existing /health
    # one. A connectivity ping is not business SQL a typed helper can wrap.
    "health.py": 1,
    "org.py": 9,
    "platform/__init__.py": 0,
    "platform/_common.py": 1,
    "platform/connectors.py": 1,
    "platform/tenants.py": 4,
    "templates.py": 1,
    "users.py": 0,
    "vault.py": 4,
    "word_addin.py": 0,
    "workspaces.py": 0,
}


def _count_raw_sql(path: Path) -> int:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return 0
    return text.count("session.execute(")


def _router_files() -> list[Path]:
    """All .py files under ``cyrenza/routers/``, including sub-packages."""
    return sorted(
        p for p in _ROUTERS_DIR.rglob("*.py") if p.is_file()
    )


def _relative_key(path: Path) -> str:
    return str(path.relative_to(_ROUTERS_DIR))


def test_baseline_covers_every_router_file():
    """Every .py file in routers/ must have a baseline entry — otherwise
    a new router could ship with arbitrary raw SQL undetected."""
    found = {_relative_key(p) for p in _router_files()}
    missing = found - _RAW_SQL_BASELINE.keys()
    assert not missing, (
        f"New router(s) without baseline entry: {sorted(missing)}. "
        f"Add to _RAW_SQL_BASELINE with the current session.execute count, "
        f"or (preferably) start at 0 by using a query helper."
    )


def test_no_router_exceeds_raw_sql_baseline():
    """No file may have MORE session.execute() calls than its baseline."""
    violations: list[str] = []
    for path in _router_files():
        key = _relative_key(path)
        current = _count_raw_sql(path)
        allowed = _RAW_SQL_BASELINE.get(key, 0)
        if current > allowed:
            violations.append(
                f"{key}: {current} session.execute( calls "
                f"(baseline allows {allowed}). New raw SQL in a router — "
                f"move it into a typed query helper instead."
            )
    assert not violations, "\n".join(violations)


def test_baseline_is_not_stale():
    """If a router's current count is BELOW its baseline, someone moved
    SQL out — update the baseline to the lower value so regressions
    can't creep back in."""
    stale: list[str] = []
    for path in _router_files():
        key = _relative_key(path)
        current = _count_raw_sql(path)
        allowed = _RAW_SQL_BASELINE.get(key, 0)
        if current < allowed:
            stale.append(
                f"{key}: now {current}, baseline {allowed} — "
                f"update _RAW_SQL_BASELINE to reflect the reduction."
            )
    assert not stale, "\n".join(stale)
