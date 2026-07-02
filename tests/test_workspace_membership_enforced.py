"""CI gate: every workspace-scoped router endpoint must enforce
membership through ``require_workspace_member`` (or document an explicit
opt-out via the ``_WORKSPACE_MEMBERSHIP_EXEMPT`` allowlist below).

Two detection paths — both must pass:

  1. **Explicit workspace_id parameter** — endpoint takes ``workspace_id``
     as a Query, Path, or body field. The original detection.

  2. **Resource-derived workspace boundary** — endpoint takes a
     ``*_id`` parameter (file_id, artifact_id, conversation_id,
     workflow_id, connector_id, watcher_id, schedule_id, message_id,
     folder_id) and the resource carries a workspace_id foreign key.
     Without enforcement, anyone in the tenant can pass any
     resource_id and operate on it — the exact gap the audit was
     meant to close.

The allowlist is small + explicit so a new endpoint cannot ship a
workspace-scoped surface without a positive engineering decision.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

_ROUTERS_DIR = Path(__file__).resolve().parent.parent / "cyrenza" / "routers"


# Resource-id parameter names that imply a workspace-scoped resource.
# Endpoints taking any of these (without an explicit ``workspace_id``
# parameter) must derive the workspace via the resource's foreign key
# and call ``require_workspace_member``. Fail-closed if missing.
_RESOURCE_ID_PARAMS = frozenset({
    "file_id",
    "folder_id",
    "conversation_id",
    "artifact_id",
    "workflow_id",
    "schedule_id",
    "connector_id",
    "watcher_id",
    "message_id",
    "run_id",
    "revision_id",
})


# Endpoints exempt from membership enforcement, with a one-line rationale
# each. New entries require an honest reason — "it's a tenant admin
# endpoint that doesn't take workspace_id meaningfully" or similar.
_WORKSPACE_MEMBERSHIP_EXEMPT: dict[str, str] = {
    # --- 2026-06-04: verified exemptions (admin-gated / self-scoped) ---
    ("admin/workflow_learning.py", "get_workflow_learning_report"):
        "tenant-admin report; gated by require_admin_role at function entry",
    ("admin/workflow_promotion.py", "promote_from_message"):
        "tenant-admin promotion; gated by require_admin_role at function entry",
    ("admin/firm_knowledge_seed.py", "create_and_stage_seed_job"):
        "tenant-admin seed; gated by require_admin at function entry",
    ("matters.py", "list_user_proactive_messages"):
        "self-scoped to auth.user_id; lists caller's own messages, no workspace data exposed",
    ("workflows.py", "list_workflow_revisions"):
        "membership enforced via _load_workflow_for_revision_read helper (viewer)",
    ("workflows.py", "get_workflow_revision"):
        "membership enforced via _load_workflow_for_revision_read helper (viewer)",
    # Admin-only endpoints — already gated by auth.role check; tenant
    # admins can hit any workspace by design.
    ("admin/debug.py", "admin_reindex"):
        "tenant-admin reindex; gated by auth.role check + helper bypasses tenant admins anyway",
    # Watchers — workspace_id is auth-derived (auth.workspace_id || "");
    # there is no caller-supplied workspace_id to gate.
    ("watchers.py", "create_watcher"):
        "watcher workspace_id sourced from auth context, not request",
    # OAuth callback — workspace_id flows through Redis state,
    # validated against the original authorize call's tenant + workspace.
    ("connectors.py", "oauth_callback"):
        "OAuth callback validates workspace via Redis-stored state",
    # Tenant-admin endpoint — `workspace_id` reference is only the
    # WorkspaceMemberRow.workspace_id column for membership cleanup,
    # not an input param. Already gated by require_org_role admin.
    ("org.py", "remove_user"):
        "tenant-admin user-removal; workspace_id is internal column ref for membership cleanup",
    # Self-action endpoint — user deleting their own account; the
    # `workspace_id` reference is internal cleanup of their own
    # WorkspaceMemberRow rows.
    ("users.py", "delete_own_account"):
        "self-delete; workspace_id is internal column ref for own-membership cleanup",
    # Tenant-admin debug endpoint — message_id resolves to a routing
    # decision; gated by require_admin_role(auth) at the start. Tenant
    # admins inspect any message in their tenant for support.
    ("admin/debug.py", "admin_debug_trace_by_message"):
        "tenant-admin debug; gated by require_admin_role at function entry",
    # NOTE: the ("admin/benchmarks.py", "get_benchmark_run") exemption was
    # removed 2026-07-02 — both cyrenza/routers/admin/benchmarks.py and
    # cyrenza/routers/benchmarks.py no longer exist (only stale .pyc remain),
    # so the exempt entry pointed at a deleted (file, function) pair and
    # tripped test_exempt_list_entries_actually_exist. Nothing to gate.
}


def _router_files() -> list[Path]:
    return sorted(p for p in _ROUTERS_DIR.rglob("*.py") if p.is_file())


def _file_to_key(path: Path) -> str:
    """Relative key matching the rls baseline test convention."""
    return str(path.relative_to(_ROUTERS_DIR))


def _function_takes_workspace_id(node: ast.AsyncFunctionDef) -> bool:
    """True if any of the function's params or the body's
    ``body.workspace_id`` accesses reference workspace_id."""
    # Direct param name
    for arg in (
        list(node.args.args)
        + list(node.args.kwonlyargs)
        + ([node.args.vararg] if node.args.vararg else [])
    ):
        if arg and arg.arg == "workspace_id":
            return True
    # Body referencing body.workspace_id (Pydantic body param)
    for child in ast.walk(node):
        if isinstance(child, ast.Attribute):
            if child.attr == "workspace_id":
                return True
    return False


def _function_takes_resource_id(node: ast.AsyncFunctionDef) -> str | None:
    """Return the first ``*_id`` param name from
    ``_RESOURCE_ID_PARAMS`` if present, else None.

    Used to detect endpoints that operate on a workspace-scoped
    resource via a foreign key (file_id, artifact_id, etc.) instead
    of an explicit ``workspace_id``."""
    for arg in (
        list(node.args.args)
        + list(node.args.kwonlyargs)
    ):
        if arg and arg.arg in _RESOURCE_ID_PARAMS:
            return arg.arg
    return None


def _function_calls_require_member(node: ast.AsyncFunctionDef) -> bool:
    """True if the function body invokes ``require_workspace_member``."""
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            func = child.func
            # require_workspace_member(...)
            if isinstance(func, ast.Name) and func.id == "require_workspace_member":
                return True
            # x.require_workspace_member(...) — defensive
            if isinstance(func, ast.Attribute) and func.attr == "require_workspace_member":
                return True
    return False


def _function_has_router_decorator(node: ast.AsyncFunctionDef) -> bool:
    """True if the function is annotated with a FastAPI route decorator."""
    for dec in node.decorator_list:
        # @router.get / @router.post / @router.put / etc.
        target = dec
        if isinstance(target, ast.Call):
            target = target.func
        if isinstance(target, ast.Attribute) and target.attr in (
            "get", "post", "put", "delete", "patch",
        ):
            # Confirm the parent expr starts with `router.`
            return True
    return False


def _walk_async_functions(tree: ast.Module):
    for node in ast.walk(tree):
        if isinstance(node, ast.AsyncFunctionDef):
            yield node


def test_every_workspace_scoped_endpoint_enforces_membership():
    """Every async router function that takes workspace_id (explicit or
    resource-derived) must call ``require_workspace_member`` (or be on
    the exemption allowlist).

    Detects two patterns:
      * Direct ``workspace_id`` param.
      * Resource-derived ``*_id`` param from ``_RESOURCE_ID_PARAMS``.
    """
    violations: list[str] = []
    for router_path in _router_files():
        if router_path.name == "__init__.py":
            continue
        try:
            tree = ast.parse(router_path.read_text())
        except SyntaxError as e:
            pytest.fail(f"{router_path} parse failed: {e}")
        rel_key = _file_to_key(router_path)
        for fn in _walk_async_functions(tree):
            if not _function_has_router_decorator(fn):
                continue
            takes_explicit = _function_takes_workspace_id(fn)
            resource_id = _function_takes_resource_id(fn)
            if not (takes_explicit or resource_id):
                continue
            if _function_calls_require_member(fn):
                continue
            exempt_key = (rel_key, fn.name)
            if exempt_key in _WORKSPACE_MEMBERSHIP_EXEMPT:
                continue
            via = "workspace_id" if takes_explicit else f"resource id {resource_id!r}"
            violations.append(
                f"{rel_key}::{fn.name} — operates on workspace-scoped data "
                f"(via {via}) but does NOT call require_workspace_member. "
                f"Either wire the helper in (deriving workspace_id from the "
                f"resource for *_id endpoints) or add a (file, function) "
                f"entry to _WORKSPACE_MEMBERSHIP_EXEMPT with a one-line "
                f"rationale."
            )
    assert not violations, "\n".join(violations)


def test_exempt_list_entries_actually_exist():
    """Defensive check — every entry in the exempt list points to a
    real (file, function) pair. Catches stale entries after refactors."""
    found_pairs: set[tuple[str, str]] = set()
    for router_path in _router_files():
        if router_path.name == "__init__.py":
            continue
        try:
            tree = ast.parse(router_path.read_text())
        except SyntaxError:
            continue
        rel_key = _file_to_key(router_path)
        for fn in _walk_async_functions(tree):
            found_pairs.add((rel_key, fn.name))

    stale: list[str] = []
    for entry in _WORKSPACE_MEMBERSHIP_EXEMPT:
        if entry not in found_pairs:
            stale.append(f"{entry[0]}::{entry[1]} no longer exists")
    assert not stale, (
        "Stale entries in _WORKSPACE_MEMBERSHIP_EXEMPT — remove them:\n"
        + "\n".join(stale)
    )
