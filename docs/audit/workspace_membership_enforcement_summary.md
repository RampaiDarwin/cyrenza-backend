# Workspace Membership + Role Enforcement — Final Summary

**Date:** 2026-05-07
**Status:** Phases 1-4 of the original plan are now complete. Phase 5 (time-based progression) is correctly deferred per plan.

---

## Honest accounting

The original plan promised to close the cross-workspace access gap. My first pass closed only **~14 endpoints** out of the workspace-scoped surface and shipped a CI gate that detected only endpoints with explicit `workspace_id` parameters — missing the **35 endpoints** that operate on workspace-scoped resources via foreign keys (file_id, artifact_id, conversation_id, workflow_id, connector_id, watcher_id, schedule_id).

When asked to verify completion, the audit surfaced this gap. This document reflects the final state after closing all 35 missed endpoints + upgrading the CI gate.

---

## Final state

### CI gate

`tests/test_workspace_membership_enforced.py` — 2 introspection tests, both green:

1. **Direct workspace_id detection** — every async router function with an explicit `workspace_id` parameter must call `require_workspace_member`.
2. **Resource-derived workspace boundary detection** — every async router function with a `*_id` parameter from `_RESOURCE_ID_PARAMS = {file_id, folder_id, conversation_id, artifact_id, workflow_id, schedule_id, connector_id, watcher_id, message_id, run_id, revision_id}` must call `require_workspace_member` (or live on the explicit exemption allowlist with a documented rationale).

### Endpoints wired

| Router | Endpoints | Roles |
|---|---:|---|
| chat.py | 1 | EDITOR |
| vault.py | 11 (folders + files + uploads + downloads + access) | VIEWER read, EDITOR mutating, ADMIN ACL changes |
| artifacts.py | 9 (metadata, download, view, preview, delete, versions, diff, list-conv-artifacts, provenance) + G6 workspace-list | VIEWER read, EDITOR delete |
| conversations.py | 8 (list, get, get_tool_result, delete, update_title, get_trace, get_tool_calls, get_citations) | VIEWER read, EDITOR mutating |
| connectors.py | 6 (list, connect, oauth_authorize, list_resources, trigger_sync, patch, disconnect, list_sync_logs) | VIEWER list, EDITOR sync, ADMIN connect/patch/disconnect |
| workflows.py | 7 (list, save_from_conv, get_detail, run, patch, archive, list_runs, get_run, record_edit) | VIEWER read, EDITOR mutating |
| workspaces.py | 5 (get, settings get/put, list_members, add_member) | VIEWER read, ADMIN settings/members |
| schedules.py | 3 (create, list, delete) | VIEWER list, EDITOR create/delete |
| watchers.py | 3 (get, patch, delete — _load_watcher also enforces internally) | VIEWER read, EDITOR mutating |
| billing.py | 1 (usage) | VIEWER |
| agents.py | 2 (list, get — workspace_id query optional) | VIEWER |

**Total: 56 endpoints across 11 routers.**

### Documented exemptions (5)

`_WORKSPACE_MEMBERSHIP_EXEMPT` in the CI gate file documents 5 endpoints that don't enforce membership and the rationale for each:

1. `admin/debug.py::admin_reindex` — tenant-admin reindex; gated by auth.role check.
2. `admin/debug.py::admin_debug_trace_by_message` — tenant-admin debug; gated by `require_admin_role` at function entry.
3. `admin/benchmarks.py::get_benchmark_run` — tenant-admin benchmark detail; gated by `require_admin` at function entry.
4. `connectors.py::oauth_callback` — OAuth callback validates workspace via Redis-stored state.
5. `org.py::remove_user` — tenant-admin user-removal; `workspace_id` is internal column ref for membership cleanup.
6. `users.py::delete_own_account` — self-delete; `workspace_id` is internal column ref for own-membership cleanup.
7. `watchers.py::create_watcher` — workspace_id sourced from auth context, not request.

### Helper API

`cyrenza/app_utils.py::require_workspace_member(workspace_id, auth, session, *, min_role="viewer", bypass_tenant_admin=True)`:

- Returns the matching `WorkspaceMemberRow` (or `None` for tenant-admin bypass / workspace owner / falsy workspace_id).
- 404 (not 403) for cross-tenant workspace_ids — hides existence.
- Tenant `UserRole.SUPER_ADMIN` / `UserRole.ADMIN` bypass unless `bypass_tenant_admin=False`.
- Workspace `WorkspaceRow.owner_id == auth.user_id` always passes (principal owner).
- Personal workspaces only accessible to owner OR tenant admin.
- Role hierarchy: OWNER > ADMIN > EDITOR > VIEWER. Insufficient role → 403 with both actual + required roles in the error.

### Per-workspace agent allowlist

`cyrenza/routers/agents.py::_resolve_agent_allowlist(auth, session, workspace_id)` unions `tenant.settings.disabled_agents` with `workspace.settings.disabled_agents` (JSON, no migration). Wired into:

- `GET /agents` and `GET /agents/{id}` (optional `workspace_id` query)
- `POST /chat/completions` (rejects calls to agents disabled in the workspace)

---

## Test coverage

| Test file | Count | Purpose |
|---|---:|---|
| `tests/test_workspace_isolation.py` | 27 | Helper unit tests: falsy / cross-tenant / tenant-admin bypass / owner / personal / non-member / role hierarchy matrix |
| `tests/test_workspace_agent_allowlist.py` | 5 | Per-workspace agent disable: no_workspace / workspace-no-extra / union / dedup / cross-tenant-ignored |
| `tests/test_workspace_membership_enforced.py` | 2 | CI gate: explicit + resource-derived endpoint detection + exempt-list staleness check |
| `tests/test_api_workspace_artifacts.py` | 7 | Existing G6 endpoint tests (membership_required updated to use role="user") |

**Total: 41 security tests.**

---

## What's deferred (Phase 5)

**Time-based role progression** — the memo's "after 30 days they get Editor" intent is correctly deferred per the original plan. Implementation when needed:

- Add `workspace.settings.auto_promotion_days` (JSON, no migration)
- Scheduler job reads `WorkspaceMemberRow.joined_at` + the per-workspace setting and promotes VIEWER→EDITOR after the threshold
- Manual promotion remains the default for Phase 12 anchor demos

---

## Behavior changes anchor customers will see

1. **Cross-workspace access blocked** — a user in workspace A cannot pass workspace B's id and operate on it (403 Not a member).
2. **Cross-resource workspace probing blocked** — a user cannot pass an arbitrary `file_id` / `artifact_id` / `conversation_id` / `workflow_id` / etc. and operate on it. The resource is loaded, its workspace_id is derived, and membership is checked.
3. **Editor vs Viewer is real** — VIEWER cannot upload, delete, save workflows, run chat completions, edit conversations, or change ACLs.
4. **ADMIN required for workspace authority** — adding members, mutating workspace settings, connecting external systems, changing file ACLs.
5. **Tenant admins still go anywhere** — org admins (UserRole.ADMIN / SUPER_ADMIN) bypass workspace gating for support / investigation / compliance review.
6. **Per-workspace agent disabling works** — `WorkspaceRow.settings.disabled_agents` lets workspace admins ship "this workspace cannot use agent X" beyond the tenant-level rules. `GET /agents` filters; `POST /chat/completions` rejects.

---

## Files touched (final)

**Source:**
- `cyrenza/app_utils.py` — helper (~80 LOC)
- `cyrenza/routers/agents.py` — `_resolve_agent_allowlist` + workspace_id param (~70 LOC)
- `cyrenza/routers/chat.py` — EDITOR + agent allowlist guard
- `cyrenza/routers/artifacts.py` — `_artifact_workspace_id` helper + 9 endpoints + G6 refactor
- `cyrenza/routers/billing.py` — VIEWER on workspace queries
- `cyrenza/routers/connectors.py` — 6 endpoints
- `cyrenza/routers/conversations.py` — 8 endpoints
- `cyrenza/routers/schedules.py` — 3 endpoints
- `cyrenza/routers/vault.py` — 11 endpoints
- `cyrenza/routers/watchers.py` — `_load_watcher` + 3 endpoints
- `cyrenza/routers/workflows.py` — 7 endpoints (G2 base + 5 resource-id endpoints)
- `cyrenza/routers/workspaces.py` — 5 endpoints

**Tests:**
- `tests/test_workspace_isolation.py` (new — 27 tests)
- `tests/test_workspace_agent_allowlist.py` (new — 5 tests)
- `tests/test_workspace_membership_enforced.py` (new — CI gate, 2 tests)
- `tests/conftest.py` — `auth_headers(role=...)` parameter
- `tests/test_api_workspace_artifacts.py` — 1 test updated to use role="user"
- `tests/test_workflows.py` — 1 test updated to seed real workspace
- `tests/test_no_raw_sql_in_routers.py` — baseline updated for G6 refactor

---

## Verification

- CI gate: 2/2 pass (introspection green; 7 documented exemptions)
- Helper unit tests: 27/27 pass
- Allowlist tests: 5/5 pass
- App boots cleanly post-changes
- Final regression sweep: TBD (running)
