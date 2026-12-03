"""CI gate: every workspace-scoped router endpoint must enforce
membership through ``require_workspace_member`` (or document an explicit
opt-out via the ``_WORKSPACE_MEMBERSHIP_EXEMPT`` allowlist below).

Two detection paths — both must pass:

  1. **Explicit workspace_id parameter** — endpoint takes ``workspace_id``
     as a Query, Path, or body field. The original detection.

  2. **Resource-derived workspace boundary** — endpoint takes a
     ``*_id`` parameter (file_id, artifact_id, conversation_id,
     workflow_id, connector_id, schedule_id, message_id,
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
    "message_id",
    "run_id",
    "revision_id",
    "collection_id",
})


# Endpoints exempt from membership enforcement, with a one-line rationale
# each. New entries require an honest reason — "it's a tenant admin
# endpoint that doesn't take workspace_id meaningfully" or similar.
_WORKSPACE_MEMBERSHIP_EXEMPT: dict[str, str] = {
    # --- 2026-06-04: verified exemptions (admin-gated / self-scoped) ---
    # OAuth callback — workspace_id flows through Redis state,
    # validated against the original authorize call's tenant + workspace.
    ("connectors.py", "oauth_callback"):
        "OAuth callback validates workspace via Redis-stored state",
    # Tenant-admin endpoint — `workspace_id` reference is only the
    # WorkspaceMemberRow.workspace_id column for membership cleanup,
    # not an input param. Already gated by require_org_role admin.
    ("org.py", "remove_user"):
        "tenant-admin user-removal; workspace_id is internal column ref for membership cleanup",
}

# These are mandatory narrower guards, not exemptions. They enforce private
# ownership or exact evidence disclosure without inventing workspace membership.
_SCOPED_GUARDS = {
    ("chat.py", "chat_completions"): "admit_instruction",
    ("collections.py", "list_collections"): "visible_collections",
    ("collections.py", "get_collection_selection"): "selected_collection",
    ("collections.py", "update_collection_selection"): "set_selected_collection",
    ("collections.py", "get_collection"): "require_collection",
    ("collections.py", "update_collection"): "require_collection",
    ("collections.py", "archive_collection"): "require_collection",
    ("collections.py", "restore_collection"): "require_collection",
    ("collections.py", "remove_empty_collection"): "require_collection",
    ("collections.py", "add_files"): "require_collection",
    ("collections.py", "list_files"): "require_collection",
    ("collections.py", "list_results"): "require_collection",
    ("cre_tabular.py", "live_tabular_updates"): "require_tabular_access",
    ("deal_sharing.py", "list_deal_sharing"): "require_deal_share_manager",
    ("deal_sharing.py", "share_deal"): "require_deal_share_manager",
    ("deal_sharing.py", "revoke_deal_share"): "require_deal_share_manager",
    ("vault.py", "issue_vault_signed_url"): "authorized_vault_file",
    ("vault.py", "download_vault_file"): "authorized_vault_file",
}


def _calls_scoped_guard(node, guard):
    return any(isinstance(child, ast.Await) and isinstance(child.value, ast.Call)
               and isinstance(child.value.func, ast.Name) and child.value.func.id == guard
               for child in ast.walk(node))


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
            guard = _SCOPED_GUARDS.get((rel_key, fn.name))
            if guard and _calls_scoped_guard(fn, guard):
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


@pytest.mark.parametrize(('key', 'guard'), _SCOPED_GUARDS.items())
def test_scoped_guard_is_mandatory_and_detected_if_removed(key, guard):
    tree = ast.parse((_ROUTERS_DIR / key[0]).read_text())
    fn = next(node for node in _walk_async_functions(tree) if node.name == key[1])
    assert _calls_scoped_guard(fn, guard)
    for node in ast.walk(fn):
        if isinstance(node, ast.Name) and node.id == guard:
            node.id = 'guard_removed'
    assert not _calls_scoped_guard(fn, guard)


def test_chat_json_and_streaming_delegate_to_the_same_mandatory_guard():
    chat_tree = ast.parse((_ROUTERS_DIR / "chat.py").read_text())
    chat = next(fn for fn in _walk_async_functions(chat_tree) if fn.name == "chat_completions")
    assert _calls_scoped_guard(chat, "execute_instruction")
    assert _calls_scoped_guard(chat, "admit_instruction")
    admission_tree = ast.parse((_ROUTERS_DIR.parent / "assistant/instructions.py").read_text())
    admission = next(fn for fn in _walk_async_functions(admission_tree) if fn.name == "admit_instruction")
    execution = next(fn for fn in _walk_async_functions(admission_tree) if fn.name == "execute_instruction")
    assert _calls_scoped_guard(admission, "require_workspace_member")
    assert _calls_scoped_guard(execution, "admit_instruction")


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
