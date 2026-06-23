# G4 — Workflows Library (Gallery + Run Dialog) — Frontend Brief

**Date:** 2026-05-08 (revised after API unification + naming decision)
**Backend status:** Phase G1, G2, G3, G5, G6, G7 Phase 1, G8 shipped + procedures/workflows unified.
**Frontend stack:** Cyrenza Platform (Next.js).
**Scope:** ~2-3 weeks for Wave 1 of this surface; the catalog underneath continues to grow in parallel and the FE never needs another contract change for that growth.

> **Naming convention.** The page in the app, the sidebar label, and the URL all use **"Workflows"** (the existing terminology — no new nav entry, no route rename). In descriptive copy where the word "procedure" reads more naturally — empty states, marketing language, sales decks, card subtitles — call them **procedures**. Both terms refer to the same domain object: a saved, named, runnable procedure backed by a Cyrenza agent. Use whichever word makes the sentence clearer; never make the user choose between two libraries.

> **Important update from the previous draft of this brief:** the backend originally exposed `/v1/catalog/procedures*` as a separate API surface from `/v1/workflows*`. They've now been unified — same database row, same API, distinguished only by a `source` field. The library page (existing `/workflows` route, enhanced) shows both in one place. The fork flow is new. Read this revision in full; the prior `/v1/catalog/procedures*` references are gone.

---

## 1. What you are building

You are **extending the existing Workflows page** in the Cyrenza Platform app to become the unified library. The page lets a user:

1. Browse a unified library combining **By Cyrenza** (platform-shipped catalog procedures, 110 today) and **By your firm** (workflows the firm saved or forked).
2. Filter and search across both, with a `source` tab/chip to narrow.
3. See procedure detail (description, procedure prose, house rules, required inputs schema, sample output, per-firm learning data).
4. Click Run, drop the inputs into a validated dialog, execute.
5. View the resulting deliverable in the existing artifact viewer.
6. **Fork** a Cyrenza procedure into the firm's workspace at any time (one-click duplicate that becomes editable + learns per-firm).

This is the primary commercial surface for Cyrenza going forward. Visual quality matters here as much as functional correctness.

---

## 2. Why this matters (context for the team)

Harvey ships ~500 task-specific agents. Each is one button = one defined deliverable. Cyrenza now has the same library surface (110 procedures across 8 verticals × 48 practice areas) on the platform side, plus three structural advantages:

1. **Unified library across platform + firm.** A lawyer doesn't care if the procedure is Cyrenza-shipped or firm-saved — they want the right tool. One page; both visible; clearly labelled.
2. **Forking + per-firm learning.** A firm starts with the catalog, runs procedures, edits outputs, and at some point forks a Cyrenza procedure into their library to customize the spec. Their fork learns per-firm separately. Harvey's templates can't fork.
3. **Cross-vertical composition.** A procedure can call other specialists mid-run via `delegate_to_agent`. Surface the consultations appendix when present.

---

## 3. The unified mental model

A single concept: **a procedure** (or "workflow" — pick `procedure` for user-facing copy; it's more intuitive for lawyers). Two sources, distinguished by the `source` field:

| `source: "platform"` | `source: "user"` |
|---|---|
| Shipped by Cyrenza | Saved or forked by your firm |
| Read-only from the FE's POV (lint-gated content) | Editable via PATCH |
| Lives in the platform tenant | Lives in your firm's tenant |
| Globally readable to authenticated users | Workspace-scoped |
| Always carries `vertical` / `practice_area` / `deliverable_type` / `jurisdictions` | Carries them only if forked from a catalog procedure |
| Run lands in the caller's workspace | Run lands in the workflow's own workspace |

**Forking** turns a `platform` procedure into a `user` workflow. The fork inherits the catalog spec verbatim and is freely editable. The original catalog procedure is unaffected.

---

## 4. The user journey

### Entry: enhance the existing "Workflows" sidebar entry — no new nav.

```
┌─────────────────┐
│ Cyrenza         │
├─────────────────┤
│ ▸ Chat          │
│ ▸ Vault         │
│ ▸ Conversations │
│ ▸ Workflows ★   │  ← existing, now enhanced
│ ▸ Workspaces    │
└─────────────────┘
```

The existing `/workflows` page in the app currently lists only chat-saved workflows. After this work, the same page lists **everything**: the Cyrenza-shipped procedure catalog (110 today) plus the firm's saved + forked workflows. Same route, same nav entry — much richer page.

### Screen 1: Workflows gallery (`/workflows`)

Filter sidebar on the left. Card grid on the right. Search bar across the top. **Source tabs at the top of the card grid:**

```
┌──────────────────────────────────────────────────────────────┐
│  Workflows                              🔎 search workflows  │
├──────────────────────────────────────────────────────────────┤
│ Filters              [ All  |  By Cyrenza  |  By your firm ] │
│                      ┌──────────────────────────────────────┐│
│ Vertical             │┌─────────────────┐┌─────────────────┐││
│ ☐ Legal (24)         ││ Draft Markup of ││ Acme NDA Markup │││
│ ☐ Finance (16)       ││ NDA             ││ ─ Forked        │││
│ ☐ Consulting (15)    ││ ─ By Cyrenza    ││ ─ By your firm  │││
│ ☐ Insurance (14)     ││ Legal · M&A     ││ Legal · M&A     │││
│ ☐ ...                ││ ~3 min          ││ ~3 min · 47 runs│││
│                      ││ [Sample] [Run]  ││ [Edit] [Run]    │││
│ Practice area        │└─────────────────┘└─────────────────┘││
│ ...                  │┌─────────────────┐┌─────────────────┐││
│                      ││ Draft Credit    ││ Draft Investment│││
│ Deliverable type     ││ Memo            ││ Memo            │││
│ ☐ Memo (59)          ││ ─ By Cyrenza    ││ ─ By Cyrenza    │││
│ ...                  ││ Finance · Credit││ CRE · UW        │││
│                      ││ ~6 min          ││ ~7 min          │││
│ Jurisdiction         ││ [Sample] [Run]  ││ [Sample] [Run]  │││
│ ☐ US                 │└─────────────────┘└─────────────────┘││
└──────────────────────────────────────────────────────────────┘
```

The card body shows: **source ribbon** ("By Cyrenza" / "By your firm" / "Forked"), name, brief description, practice area chip, deliverable-type badge with icon, estimated-duration badge.

Per-card actions differ by source:
- `source: "platform"` → `[Sample]` `[Run]` (and `[Fork]` on hover or in a kebab menu)
- `source: "user"` → `[Edit]` `[Run]` (`[Fork]` doesn't apply — it's already in your library)

The card icon maps to `deliverable_type` (markup → strikethrough/redline, memo → document, extraction → table, comparative_analysis → chart, draft_agreement → contract, issue_list → bulleted list, impact_assessment → impact, application_filing → form).

### Screen 2: Workflow detail (`/workflows/{workflow_id}`)

Two-column layout. Left: description + procedure overview + house rules. Right: Run button anchored at top, sample-output preview, per-firm learning panel.

For `source: "platform"` entries, the right rail also shows a **"Save your version" Fork button** below the Run button — one click duplicates the procedure into the user's workspace.

For `source: "user"` entries, the right rail shows an **Edit** button instead of Sample (the user can PATCH the spec).

### Screen 3: Run dialog (modal over the workflow detail)

Catalog procedures (`source: "platform"`):
- Workspace picker (caller's workspaces where they have EDITOR role)
- Inputs rendered from `spec.catalog.required_inputs[]` (vault_file → drop zone, vault_folder → folder picker, text → textarea, context_value → JSON field)
- Auto-detect affordance for inputs with `auto_detect: true`

User workflows (`source: "user"`):
- No workspace picker (the workflow has its own workspace)
- Inputs use the workflow's `input_shape` defaults; user can override `vault_file_ids` / `vault_folder_ids` / `message_override`

The run endpoint accepts both shapes; the FE just renders the right form per source.

### Screen 4: Run in progress + Result

Same as before — run completes, redirect to the artifact viewer with a "From procedure: {name}" banner.

### Screen 5: Fork flow (new)

Two trigger points:
1. **From the gallery card** (kebab menu → "Save your version" or hover-reveal `[Fork]` button on platform cards).
2. **From the detail page** (right rail → "Save your version" panel below the Run button).

```
┌─ Save your version of "Draft Markup of NDA" ───────────┐
│                                                         │
│ Save into workspace                                     │
│ [Sea Point Realty (personal) ▾]                         │
│                                                         │
│ Name (optional)                                         │
│ ┌─────────────────────────────────────────────────┐    │
│ │ Acme firm's NDA markup                            │    │
│ └─────────────────────────────────────────────────┘    │
│                                                         │
│ Description (optional — what makes your version       │
│ different)                                              │
│ ┌─────────────────────────────────────────────────┐    │
│ │ Customized for our 2026 indemnity playbook        │    │
│ └─────────────────────────────────────────────────┘    │
│                                                         │
│ Forking creates an editable copy in your library.      │
│ The Cyrenza version stays unchanged. Your version      │
│ learns per-firm separately as your team uses it.       │
│                                                         │
│            [Cancel]   [Fork procedure → Edit]          │
└─────────────────────────────────────────────────────────┘
```

After fork, navigate to the new user workflow's detail page (`/workflows/{new_workflow_id}`) in **edit mode** so the user can immediately customize the procedure prose, house rules, etc.

---

## 5. Endpoint contracts

The full request/response shapes are in [FRONTEND_UPDATE.md §1b](../FRONTEND_UPDATE.md). Quick reference:

```
GET  /v1/workflows                           list (filter by source, vertical, etc.)
GET  /v1/workflows/{id}                      detail (works for both sources)
POST /v1/workflows/{id}/run                  run (catalog → workspace_id + inputs body; user → existing shape)
POST /v1/workflows/{catalog_id}/fork         fork a catalog procedure (NEW)
PATCH /v1/workflows/{id}                     edit user workflow's spec (existing)
GET  /v1/admin/workflows/{id}/learning       per-firm edit-pattern dashboard (G6, admin-only)
```

All require auth. Run requires workspace EDITOR. Fork requires workspace EDITOR in the destination.

After a successful run, fetch the artifact via the existing flow:
```
GET /v1/conversations/{conversation_id}/messages/{output_message_id}
GET /v1/artifacts/{artifact_id}/download   (or preview)
```

---

## 6. Page + route structure (Next.js)

Build inside the existing `/workflows` route — extend it, don't create a parallel route.

```
app/
└─ workflows/
   ├─ page.tsx                          ← gallery (replaces / extends the existing list)
   ├─ layout.tsx                        ← sidebar + filter state container
   └─ [workflow_id]/
      ├─ page.tsx                       ← detail page (works for both sources)
      ├─ run/[run_id]/page.tsx          ← run progress + result
      ├─ edit/page.tsx                  ← edit mode for user workflows (PATCH spec)
      └─ _components/
         ├─ SourceRibbon.tsx            ← "By Cyrenza" / "By your firm" / "Forked"
         ├─ RunDialog.tsx               ← per-source: catalog vs. user shape
         ├─ ForkDialog.tsx              ← NEW
         ├─ RequiredInputControl.tsx
         ├─ AutoDetectAffordance.tsx
         └─ SampleOutputPreview.tsx
```

Deep-linking: `/workflows?source=platform&vertical=legal` should land on a pre-filtered view — share-able URLs are part of the procurement story.

---

## 7. Component breakdown (deltas from prior draft)

### `<ProcedureCard>` — extended with source ribbon
Props add: `source: "platform" | "user"`, `forked_from_workflow_id?: string`. The card renders the source ribbon at the top and per-source actions in the footer.

### `<SourceTabs>` — new
Tabs at the top of the gallery card grid: `[ All | By Cyrenza | By your firm ]`. Sets `?source=` URL param. Default is `All`.

### `<ForkButton>` + `<ForkDialog>` — new
- `<ForkButton>` lives in two places: (1) on platform-source cards (hover-reveal or kebab menu), (2) on the detail page's right rail.
- `<ForkDialog>` is a small modal: workspace picker, name override, description override, info text explaining what forking does. POSTs to `/v1/workflows/{catalog_id}/fork` and on 201 navigates to `/workflows/{new_id}/edit`.

### `<RunDialog>` — extended
Renders different forms based on `procedure.source`:
- `platform`: required `workspace_id` + dynamic form from `required_inputs[]`
- `user`: optional `vault_file_ids` / `vault_folder_ids` overrides (workflow's own workspace is used)

### Everything else is unchanged from the prior brief draft.

---

## 8. Filtering + search UX

### Source filter
- `All` (default) — both
- `By Cyrenza` — `?source=platform`
- `By your firm` — `?source=user`

### Filter facet behavior
Same as before for vertical / practice_area / deliverable_type / jurisdiction. Note: applying a catalog filter (e.g., `vertical=legal`) implicitly narrows to `source=platform` because user workflows don't have these fields populated unless they were forked. Show a small affordance: "Filtered to By Cyrenza — only forks of Cyrenza procedures match this filter."

### Empty states
- No results in `By your firm`: "You haven't forked or saved any procedures yet. Browse [Cyrenza's library](?source=platform)"
- No results in `By Cyrenza` for a filter: "No procedures match these filters. [Clear filters]"

---

## 9. Run flow — the parts that need care

### Per-source request body
- **Catalog (`source: "platform"`)**: include `workspace_id` + `inputs` (validated against `spec.catalog.required_inputs[]`). 422 surfaces per-input errors.
- **User (`source: "user"`)**: existing shape (`message_override`, `vault_file_ids`, `vault_folder_ids`).

### Workspace role check
Run requires EDITOR in the run's workspace. For catalog procedures, the FE must show only workspaces where the user is EDITOR or higher. For user workflows, the workspace is fixed by the workflow row.

### 422 validation shape (unchanged)
```json
{
  "detail": {
    "error": "invalid_run_inputs",
    "missing": ["counterparty_nda"],
    "type_errors": [{"id": "counterparty_nda", "expected": "vault_file"}],
    "unknown_keys": ["definitely_not_a_real_input"]
  }
}
```

Render per-input error messages, not a global toast.

### Long-running runs
Sync today; streaming variant follows in a non-breaking enhancement. Wave 1 ships against sync with a "this can take 2-5 minutes" loading state.

---

## 10. Per-firm learning surface (the structural moat)

On the procedure detail page for both sources, when the firm has run this procedure 3+ times, surface the G6 learning data (`GET /v1/admin/workflows/{id}/learning`):

```
┌─ How this gets sharper for your firm ────────────────────┐
│                                                          │
│ Runs in last 30 days:        47                         │
│ Edits to output:             12 (25.5% edit rate)       │
│ Trend:                       Declining                  │
│                                                          │
│ Edit patterns:                                           │
│ • Additions  ×7  (eligible for prompt-override review)   │
│ • Deletions  ×3                                          │
│                                                          │
│ For Cyrenza-version procedures, your firm's edit         │
│ patterns are private to your firm. Other firms' edits    │
│ don't affect your version.                               │
│                                                          │
│ [View full learning detail (admin)]                      │
└──────────────────────────────────────────────────────────┘
```

For non-admin users, show only the high-level metrics. For admins, the "View full learning detail" button takes them to a per-procedure dashboard (admin-only route, future enhancement; stub for Wave 1).

**For platform-source procedures**, the panel includes a clear note: the firm's edit patterns are private to the firm — they don't affect the global Cyrenza catalog. (This is genuinely true: the catalog spec is read-only from a tenant's POV; the firm's run data is tenant-scoped.)

**For user-source procedures (forks)**, the same panel applies — the firm's fork learns per-firm.

---

## 11. State management

Same caching strategy as before; no per-source nuance:
- List endpoint: cache per query-string for 60 seconds
- Detail endpoint: cache per workflow_id for 5 minutes
- Learning endpoint: cache per workflow_id for 5 minutes

Invalidate the user-source list after a fork (a new user workflow appeared). Invalidate the detail after a PATCH.

---

## 12. Loading and error states

Same as before. Additional cases for fork:
- 400 on /fork (attempting to fork a user workflow): "This is already in your library. Use Edit instead."
- 403 on /fork: "You need EDITOR access to that workspace to save a version there."
- Successful fork (201): toast + navigate to `/workflows/{new_id}/edit`.

---

## 13. Scope and sequencing

### Wave 1 (~2 weeks for FE) — demo-ready

- Gallery page with filters + source tabs + search
- Detail page (without G6 learning surface)
- Run dialog with per-source input handling + validation
- Run progress (synchronous)
- Result viewer hook into existing artifact viewer
- "From procedure" banner on the artifact view
- Sidebar nav entry
- **Fork dialog + flow** (this is critical for the moat narrative)

### Wave 2 (~1 week, ships after Wave 1)

- G6 per-firm learning surface on procedure detail
- Edit mode for user workflows (PATCH spec via existing endpoint)
- Streaming run progress (waits on backend's streaming variant)
- Sample output preview in detail page (waits on G7 Phase 2)
- Filter facet counts (today the FE can compute them client-side)
- Deep-link share URLs

### Wave 3 (post-MVP)

- Per-procedure learning dashboard for admins
- Catalog candidate-promotion UI (the G8 admin endpoint)
- Run history per procedure
- "Compare versions" UI (catalog vs. firm fork side-by-side)

---

## 14. Visual / design notes (unchanged)

- Card grid feels dense, not crowded. 3 columns at 1280px+, 2 at 1024px, 1 at mobile.
- Filters are scannable. Counts next to each facet ("Legal (24)") are signal — show them.
- Cards have visual weight per deliverable type via the icon mapping.
- Source ribbon on every card — never let the user wonder if a procedure is Cyrenza or theirs.
- The Run button is the primary action. Fork is secondary for catalog procedures.
- The detail page should feel like reading a partner-quality work-product spec.

---

## 15. Open questions for the FE team

These are genuinely open:

1. **Fork affordance prominence** — surface the Fork button on hover-reveal (subtle) or always-visible (loud)? Affects the demo narrative — the moat lives here.
2. **Per-firm vs. per-workspace forks** — today fork creates a user workflow in one workspace. Should a firm be able to "promote a fork to all workspaces"? Not Wave 1.
3. **Mobile.** Gallery yes, run no.
4. **Power-user shortcuts.** Cmd-K palette to jump to a workflow by name?
5. **Card-level copy.** When the card subtitle says "A draft markup procedure for M&A NDAs," is "procedure" the right descriptor or should we just say "Markup · M&A · ~3 min"? I lean toward the latter — the deliverable type already communicates what kind of thing it is.

---

## 16. Backend contact

Backend channel for catalog questions, contract amendments, breaking changes. Catalog is on `:8000` locally; full live smoke is documented in [FRONTEND_QUICK_START.md](../FRONTEND_QUICK_START.md). The 110 catalog YAMLs live in `cyrenza/agents/catalog/{vertical}/{practice_area}/*.yaml`. **The FE never touches these files.** New catalog procedures land via either (a) a domain expert hand-authoring a YAML and committing it, or (b) the G8 admin endpoint that promotes a chat turn into a candidate. Either way, the FE picks them up automatically on the next backend deploy.

---

## 17. Definition of done for G4 Wave 1

- [ ] User can browse the unified library (110 catalog + any user-saved) with filters + source tabs.
- [ ] Filters update results in <500ms server-side.
- [ ] Search returns relevant procedures for "NDA," "credit memo," "rent roll," "litigation."
- [ ] Detail page renders correctly for both source types.
- [ ] Run dialog correctly handles vault_file, vault_folder, text, context_value input types for catalog procedures, and the existing override shape for user workflows.
- [ ] Run dialog surfaces 422 validation errors per-input for catalog procedures.
- [ ] Fork dialog creates a user workflow in the destination workspace and navigates to edit mode.
- [ ] Run dispatch completes against the live backend; result artifact appears in the existing viewer.
- [ ] Auth gates work: 401 redirects, 403 surfaces with workspace-role context.
- [ ] All loading + error states render correctly in dark + light mode.
- [ ] Demo on staging: non-engineer runs `Draft Markup of NDA` (Cyrenza) end-to-end, then forks it, edits the house rules, and runs the forked version — all in under 10 minutes.

The last bullet is the bellwether: if a non-engineer can complete the catalog → run → fork → edit → re-run loop, Wave 1 is shippable. That loop is the Cyrenza moat in action.
