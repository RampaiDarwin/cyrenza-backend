# Cyrenza Backend — FE Quick Start

**Last updated:** 2026-05-07

## Local backend

```
URL:        http://localhost:8000
OpenAPI:    http://localhost:8000/docs
ReDoc:      http://localhost:8000/redoc
Health:     http://localhost:8000/health
Metrics:    http://localhost:8000/metrics  (Prometheus exposition)
```

## Login → Token

```http
POST /v1/auth/login
Content-Type: application/json

{"email": "dev@cyrenza.com", "password": "CyrenzaDev2026!"}
```

Returns `{"access_token": "...", "refresh_token": "...", "expires_in": 3600}`. Send `Authorization: Bearer <access_token>` on every authed request.

## Dev seeded data

| Resource | Value |
|---|---|
| Tenant ID | `dev-tenant-001` |
| User | `dev@cyrenza.com` (admin role) |
| Workspace | personal workspace auto-created on first login |
| Industries | all 8 enabled (160 customer-facing agents visible) |

## Token refresh

```http
POST /v1/auth/refresh
Authorization: Bearer <refresh_token>
```

## Three things to know

### 1. Workspace membership is now enforced

Every endpoint that takes a `workspace_id` (explicit or via `file_id`/`artifact_id`/`conversation_id`/`workflow_id`) checks workspace membership.

| Status | When | FE handling |
|---|---|---|
| `401` | No / invalid / expired JWT | Refresh token; on failure redirect to login |
| `403` | Not a workspace member, OR insufficient role | Show "you need {role} access" message; the detail body includes the role gap |
| `404` | Workspace doesn't exist (or in another tenant) | Show "workspace not found" — don't reveal whether it exists in another tenant |

Tenant admins (`UserRole.ADMIN` / `UserRole.SUPER_ADMIN` on the JWT) bypass workspace membership.

### 2. Per-workspace agent allowlist is live

Pass `workspace_id` to `/v1/agents` and `/v1/agents/{id}`:

```
GET /v1/agents?workspace_id=ws_xyz
```

The result is filtered by both tenant-level `tenant.settings.disabled_agents` AND workspace-level `workspace.settings.disabled_agents`.

For workspace admins, expose UI to edit `workspace.settings.disabled_agents` via:

```http
PUT /v1/workspaces/{id}/settings
{"disabled_agents": ["finance-lbo-model-narrative"]}
```

### 3. New endpoint: workspace-level artifact discovery

```
GET /v1/workspaces/{workspace_id}/artifacts
   ?artifact_type=...
   &audience=...
   &format=...
   &created_after=...
   &created_before=...
   &limit=50
   &offset=0
```

For "show me all CMAs we did this quarter" UX. See FRONTEND_UPDATE.md §1 for full spec.

### 4. NEW (revised): Unified Workflows API (procedure library + saved workflows in one page)

**Naming.** The page in the app, the sidebar entry, and the URL all stay as **Workflows** (the existing `/workflows` route — extend it; don't create a new one). In descriptive copy ("a procedure for drafting NDA markups", "Cyrenza's procedure library"), call them **procedures** when it reads more naturally. Same domain object either way.

**Important update:** an earlier draft described `/v1/catalog/procedures*` as a separate API surface. **It has been collapsed into `/v1/workflows`** — same database row, same API, distinguished only by a `source` field.

```
GET  /v1/workflows?source=user|platform|all&vertical=&practice_area=&deliverable_type=&jurisdiction=&search=
GET  /v1/workflows/{id}                  (full detail; spec.catalog.required_inputs drives the run dialog)
POST /v1/workflows/{id}/run              (run; platform-source workflows need workspace_id + inputs body)
POST /v1/workflows/{catalog_id}/fork     (NEW — clone a Cyrenza-shipped workflow into your workspace, customize freely)
GET  /v1/admin/workflows/{id}/learning   (admin per-firm edit-pattern dashboard, Phase G6)
```

The Workflows page shows BOTH user-saved workflows (`source: "user"`) and Cyrenza-shipped procedures (`source: "platform"`) in one list. Filter facets: `source` (user / platform / all), `vertical`, `practice_area`, `deliverable_type`, `jurisdiction`. **110 Cyrenza-shipped procedures live across all 8 verticals × 48 practice areas as of G5.** A user can fork a Cyrenza-shipped workflow into their library at any time and customize the spec — that's the structural moat over Harvey templates. See FRONTEND_UPDATE.md §1b for the full endpoint spec and **[docs/frontend/g4-procedure-gallery-brief.md](frontend/g4-procedure-gallery-brief.md)** for the FE implementation brief.

## Citation markers in chat responses

```
[PROV:chunk_id:source_file_id:page]      # vault → renders as [1]
[WEB:url_hash:domain:YYYY-MM-DD]         # web   → renders as [W1]
[FACT:fact_id:source_id:kind]            # KG    → renders as [F1]
[CONSULT:consultation_id:from:to]        # agent → renders as [C1]
[FIRM:artifact_id:matter_or_topic]       # firm prior work → raw text (no compact form yet)
```

Renderer collapses inline markers to `[1]` / `[W1]` / `[F1]` / `[C1]` and appends four named appendix sections (Sources / Web Sources / Key Facts / Consulted Specialists) at the end of artifacts.

## Common probe checklist

```bash
# Health (no auth)
curl http://localhost:8000/health

# Login
curl -X POST http://localhost:8000/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"dev@cyrenza.com","password":"CyrenzaDev2026!"}'

# Authed (replace TOKEN)
curl http://localhost:8000/v1/agents -H "Authorization: Bearer TOKEN"
curl http://localhost:8000/v1/workspaces -H "Authorization: Bearer TOKEN"
```

## Where to look in the docs

- **Full change log:** `docs/FRONTEND_UPDATE.md`
- **Agent catalog:** `docs/AGENTS.md`
- **OpenAPI live:** http://localhost:8000/docs (Swagger UI)
- **Architecture:** `CLAUDE.md` (project root)

## Backend team contact

Questions / breaking changes / contract amendments — ping the backend channel.
