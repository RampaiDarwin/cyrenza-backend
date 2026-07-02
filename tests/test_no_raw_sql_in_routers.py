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
    # Phase H Week 5 — async-work admin endpoints (list/cancel/retry
    # matter background jobs) ship 6 typed SELECT/UPDATE queries.
    "admin/async_work.py": 6,
    "admin/benchmarks.py": 2,
    "admin/connectors.py": 1,
    "admin/corpus_budgets.py": 1,
    # Phase H ops surface added 4 traces/metrics queries on top of the
    # pre-existing 14; ratcheted with notes inline in admin/debug.py.
    "admin/debug.py": 18,
    "admin/embedding_budget.py": 3,
    "admin/feature_flags.py": 3,
    # Phase H.3 — historical-seeding admin endpoint; list_seed_jobs
    # uses one session.execute for the filtered listing.
    "admin/firm_knowledge_seed.py": 1,
    "admin/firm_pov.py": 5,
    "admin/learning.py": 1,
    "admin/quotas.py": 0,
    "admin/routing.py": 1,
    "admin/shadow_tests.py": 3,
    "admin/templates.py": 5,
    "admin/tenants.py": 7,
    "admin/walls.py": 2,
    # Phase G6 — workflow-learning dashboard reads one rollup query.
    "admin/workflow_learning.py": 1,
    # Phase G8 — conversation→catalog workflow promotion (delegates
    # to a typed query helper; no raw SQL in the router itself).
    "admin/workflow_promotion.py": 0,
    "agents.py": 0,
    "api_keys.py": 0,
    "artifacts.py": 4,  # G6 inline membership check refactored to use require_workspace_member helper (Wave 5 / Phase 1)
    # Phase D password-rotation flow added a 2-query session-revoke
    # sweep on top of the pre-existing 2 (refresh-token + user lookup).
    # 2026-05-20 — bumped 4→6 to reflect 2 additional typed queries on
    # this router; pre-existing drift from a prior change that landed
    # without ratcheting.
    "auth.py": 6,
    "batches.py": 0,
    "benchmarks.py": 1,
    "billing.py": 0,
    "chat.py": 0,
    # 2026-05-20 — opaque citation-handle resolver. One typed
    # SELECT against VaultFileRow keyed by (id, tenant_id) for the
    # preview-url endpoint.
    "citations.py": 1,
    "connectors.py": 2,
    # Phase G — share-with-user surface added one membership lookup.
    "conversations.py": 8,
    "daily_brief.py": 3,
    "eval.py": 2,
    "firm_knowledge.py": 16,
    # User-facing read surface over the moat — list live POVs (1) + detail
    # with supporting-artifact resolution (2) + keyword precedent search (1).
    "firm_knowledge_reads.py": 4,
    "gdpr.py": 0,
    # 2026-07-02 — bumped 1→2: the /readyz readiness gate added a second
    # `SELECT 1` Postgres liveness probe alongside the pre-existing /health
    # one. A connectivity ping is not business SQL a typed helper can wrap.
    "health.py": 2,
    # Phase H matter-shares router (new in H Week 3).
    "matter_shares.py": 2,
    # Phase H matter-primitives CRUD (new in H Week 3; 7 typed queries
    # — list, get, create, update, delete, decisions, workplan).
    "matters.py": 7,
    # Phase I — MCP JSON-RPC transport router (delegates to the
    # MCP dispatcher; no raw SQL in the router).
    "mcp.py": 0,
    "org.py": 9,
    # 2026-05-20 — platform/* admin (super-tenant) routers backfilled
    # into the baseline. The folder predates the ratchet but was never
    # enumerated; the baseline test now catches new platform routers
    # the same way it catches new top-level ones.
    "platform/__init__.py": 0,
    "platform/_common.py": 0,
    "platform/agents.py": 0,
    "platform/audit.py": 3,
    "platform/billing.py": 7,
    "platform/compliance.py": 2,
    "platform/customers.py": 17,
    "platform/dashboard.py": 10,
    "platform/features.py": 5,
    "platform/impersonate.py": 3,
    "platform/maintenance.py": 0,
    "platform/models.py": 0,
    "platform/onboarding.py": 9,
    "platform/operators.py": 11,
    "platform/system.py": 1,
    "schedules.py": 1,
    "templates.py": 1,
    "users.py": 1,
    "vault.py": 7,
    "watchers.py": 5,
    "webhooks.py": 1,
    "word_addin.py": 0,
    # Phase G workflow-catalog endpoints added 4 catalog-fork queries.
    # Session 3 (FE revision history) added 6: revision-list, single-
    # revision fetch, restore (2 selects), author-email batch resolve,
    # and the RLS admin-bypass SET LOCAL shared by the read endpoints.
    # 2026-07-02 — bumped 17→18: a 2026-06-14 bug fix re-asserts
    # `SET LOCAL app.is_admin` before the final catalog-run run_count
    # commit (the step-1 SET LOCAL is txn-scoped and died at intermediate
    # commits, so the platform-tenant workflow row became unwritable under
    # the caller's RLS → StaleDataError → 500 after a successful pipeline).
    # SET LOCAL is a session directive with no typed-ORM equivalent.
    "workflows.py": 18,
    "workspaces.py": 4,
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
