# FE Work Package — Phase 3 (2026-06-10)

> ## TL;DR for the team (updated 2026-06-11)
> Build order: **P1 website rewrite first** (copy-only, days — it gates a $25K grant
> application and all outreach; spec + 2 addenda in `WEBSITE_REWRITE_SPEC.md`, incl. the new
> "What Cyrenza produces" deliverables grid — NO agent counts, NO agents nav). Then **P2 the
> citation drawer** (the endpoint is live; the status chips are real data — including the red
> "fabricated citation caught" chip, which is the single best demo moment we own). Then **P3
> streaming + plan-mode UI** (planning turn + a one-click Proceed button — the arc is live on
> the backend), then P4 deal-room flow, P5 trust badges. Backend is DONE on its side of every
> contract in this file; every endpoint named here exists and is tested. Questions → the
> backend repo's `docs/runbooks/phase2_cre_spine.md` is current truth.

> For the frontend monorepo (`Cyrenza-Platform-Vite`: `dev:marketing` + `dev:workspace`).
> Strategy: [`../CYRENZA_NORTH_STAR.md`](../CYRENZA_NORTH_STAR.md). Backend state:
> [`../runbooks/phase2_cre_spine.md`](../runbooks/phase2_cre_spine.md) — the end-to-end slice is
> PROVEN (upload deal docs → agent reads them → DOCX memo whose 36 footnotes cite the real files).
> The FE's job is to make that loop visible, trustworthy, and demoable.

## Priority 1 — Website rewrite (marketing app) — GATES the $25K Anthology application + all outreach

Full spec: [`../gtm/website_rewrite_spec.md`](../gtm/website_rewrite_spec.md). Phase A is copy-only
(hero, kill the 8-vertical/160-agent claims, the 4-stage deal-lifecycle section, nav/footer, two
legal-honesty fixes). **Acceptance:** cyrenza.com shows "The AI platform for commercial real
estate," zero references to 8 verticals/160 agents anywhere (incl. og: tags), the
data/training claim corrected per spec §9.

## Priority 2 — The citation viewer (workspace app) — THE demo moment

When an artifact card renders, the user must be able to see *why the memo is trustworthy*.

- **Artifact bytes:** `GET /v1/artifacts/{id}/view` (inline DOCX/PDF) and `/download`.
- **NEW endpoint (shipped 2026-06-10): `GET /v1/artifacts/{id}/provenance`** → ordered citation
  register:
  ```json
  [{
    "marker_id": "1848cc44f72e", "ordinal": 0, "source_type": "vault",
    "chunk_id": "be761e6d", "source_file_id": "c3f3...", "page": 1,
    "line_range": null, "quoted_text": "...", 
    "resolution_status": "resolved | chunk_not_found | source_mismatch | validation_skipped",
    "detail": { }
  }]
  ```
- **UI:** a "Citations (N)" drawer on the artifact card: each row = source file name (join
  `source_file_id` → `GET /v1/vault/files`), page, quoted text, and a status chip
  (`resolved` green / `validation_skipped` neutral / `chunk_not_found|source_mismatch` red —
  red means a fabricated citation was caught; show it proudly, that's the product).
- **Acceptance:** for the Atlantic Quarter demo artifact, the drawer lists the three uploaded
  deal documents with pages.

## Priority 3 — Streaming turn UX (workspace app)

A full memo turn on the current model runs **10–15 minutes**. In streaming mode this is invisible
*if* the FE performs the work: SSE protocol is the 9-event Anthropic content-block model (see
CLAUDE.md "SSE Event Protocol"; `docs/frontend/plan-mode-brief.md` for plan-mode flags on
`message_start`).

- Render `tool_use` blocks with their `display_label` narration ("Reading the rent roll…",
  "Producing the credit memo now…") — the labels already stream from the BE.
- Elapsed-time indicator + keepalive handling (`ping` events); never a dead spinner.
- **Inline flag styling in chat text:** the *artifact* now renders `[ESTIMATE]` /
  `[ASSUMPTION: basis]` / `[UNVERIFIED]` as footnotes (BE, 2026-06-10), but **streamed chat
  prose still carries them raw** — style them as small amber chips ("estimate",
  "assumption: …", tooltip with the basis). Regex: `\[(ESTIMATE|UNVERIFIED|ASSUMPTION(:[^\]]*)?)\]`.
- **Acceptance:** a 12-minute memo turn feels alive end-to-end; no raw bracket tokens visible.

## Priority 4 — Deal-room golden path (workspace app)

The proven loop as a first-class flow:
1. Upload deal docs → `POST /v1/vault/upload?workspace_id=` (multipart `file`).
2. Indexing progress → poll `GET /v1/vault/files?workspace_id=` →
   `indexing_status: pending|processing|indexed|failed` per file (chip per doc).
3. Ask for the memo (agent `cre-investment-memo`) → streaming turn (Priority 3).
4. Artifact card + citation drawer (Priority 2).
- **Acceptance:** a new user can complete upload→memo without docs or hand-holding.

## Priority 5 — Trust surfaces

- `review_status` on the artifact (`reviewed` / `not_reviewed` / `failed`) as a badge;
  `quality_notes` (gate caveats) in a collapsible "Quality notes" list when present.
- These are honesty features: surfaced, not hidden.

## Sequence + sizing (suggested)

P1 (days, copy-only) → P2+P5 together (the artifact card grows a drawer + badges) →
P3 (streaming polish) → P4 (the flow wrapper). P2 is the highest product-value item:
it is the hover that sells the company.

---

## Addendum (2026-06-11) — three backend changes since delivery

1. **The citation drawer's status chips are now REAL (P2 upgrade).** `resolution_status` on
   `GET /v1/artifacts/{id}/provenance` is live-verified: `resolved` (chunk exists and matches),
   `chunk_not_found` / `source_mismatch` (**fabricated citation, caught** — render red and
   proud: we caught a model inventing `[PROV:borrower-stated:...]` in live testing; that red
   chip IS the product demo), `validation_skipped` (store unavailable at synthesis time only —
   rare now).
2. **Plan-mode arc is LIVE and needs UI (new P3 item).** `plan_mode_policy: always` agents
   (`cre-credit-memo`, `cre-investment-memo`, `finance-credit-memo`) now genuinely run the
   two-turn arc: turn 1 returns a plan/approach and STOPS (`message_start.plan_phase:
   "planning"`); the user's approval ("Proceed", "go ahead", "lgtm"…) triggers the full
   deliverable turn (`plan_phase: "executing"`). FE: render the planning turn distinctly +
   show a one-click **Proceed** button that sends the approval message. Contract details:
   `docs/frontend/plan-mode-brief.md`.
3. **Artifact-side flag styling is handled — chat-side still yours.** `[ESTIMATE]` /
   `[ASSUMPTION: basis]` / `[UNVERIFIED]` render as footnotes/professional parentheticals in
   every artifact format now; the P3 note about styling raw flags in STREAMED CHAT TEXT stands
   unchanged (amber chips).
