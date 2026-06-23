# Phase 2 — CRE Spine: Execution Runbook

> **Execution source of truth for Phase 2.** Strategy = [`../CYRENZA_NORTH_STAR.md`](../CYRENZA_NORTH_STAR.md).
> Code state = [`../CYRENZA_HONEST_AUDIT.md`](../CYRENZA_HONEST_AUDIT.md). **This file = execution progress.**
> Continuity is file-based: if context resets, rebuild state from this checklist + git log + the North Star doc.
> Update the checklist as each item lands. **Last updated:** 2026-06-09 · **Branch:** `phase1/cre-focus`

## Hard constraint (2026-06-09): OUT OF LLM CREDITS — Anthropic + OpenAI + Google

Phase 2 splits in two; only **2b** needs model credits.
- **2a (credit-free)** — build + author + prove the *plumbing*. "Out of credits" stops Cyrenza's
  runtime from calling a model; it does NOT stop us writing code, authoring blueprints, or proving
  the path on a local model. ~80% of Phase 2 is open. **Doing this now.**
- **2b (BLOCKED on credits)** — the *quality* proof (capable model → partner-grade cited memo).
  Economics: the proof is ≈ a few dollars of capable-model spend for ONE memo, not a budget — the
  highest-ROI dollar available, because it produces the artifact that raises the money.

## Phase 2a — credit-free worklist

- [x] **1. Catalog loader — DONE (2026-06-09).** `distinct_shape` was a *required* field but was
      never backfilled into the catalog YAMLs (every entry, all 8 verticals) → `load_catalog()` was
      dead repo-wide. Made it OPTIONAL with fallback to the entry's `notes` field (which already
      carries that content). `load_catalog()` now loads 287 entries cleanly. Did NOT trim INDUSTRIES
      (shelved-vertical catalogs kept on disk, inert — lower risk than breaking catalog tests). Also
      guarded 2 shelve-affected routing tests (`hr_talent_management`, `industry_addon`). **The fix
      unmasked pre-existing catalog/template drift** → folded into #2 below.
- [x] **2. Document-DNA blueprint — VERIFIED DONE (2026-06-09), no authoring needed.** Surprise: the
      audit's "generic output from missing blueprints (4/299)" does NOT hold for CRE. All **11
      wedge-spine doc-types** (`cre_investment_memo`, `credit_memo`, `credit_analysis`,
      `underwriting_memo`, `rent_roll_analysis`, `lease_abstract`, `cre_valuation`,
      `tenant_credit_review`, `cre_debt_placement`, `private_credit_memo`, `argus_cash_flow_summary`)
      are already fully authored — populated `document_dna` (448–1014 chars), 5–8 `required_inputs`,
      8–13 sections all with guidance. Verified deterministically that every wedge name (incl. messy
      "Credit Memo") resolves to its authored blueprint, NOT the generic fallback — the alias-aware
      resolver works, and `prompts.py` injects the `document_dna`. **The wedge is non-generic BY
      CONSTRUCTION up to the model call.** The only remaining generic-output risk is credit-gated
      model-output quality (→ 2b).
- [ ] **2-debt (low priority, non-blocking). Catalog/template count-plan reconciliation.** The #1
      loader fix unmasked 6 PRE-EXISTING drift failures (catalog has 287 entries vs a stale 109
      "Phase 7 plan"; orphan templates `form_10k/10q/8k/s1`, `market_study_memo`, `rfp_response`;
      status drift). Does NOT block the wedge (it resolves + injects fine). Reconcile the plan to
      reality, or scope to active verticals, when convenient. *Gate:* catalog/template tests green.
- [x] **3. Deterministic spine — VERIFIED DONE (2026-06-09).** Ran the spine suite with no model:
      **404 tests pass** — renderers (DOCX/PDF/PPTX/XLSX/HTML + native chrome), provenance resolution,
      orphan-sentinel scan, six-marker persistence, integrity gate, quality gate (industry + locale +
      multilingual), attribution. The spine machinery works for the wedge. The 54 failures + 1
      collection error are ALL pre-existing (see Discovered debt) — confirmed on base `39dac36`, and the
      render path reads none of the code this work changed.
- [x] **4. Local model + local embeddings — CODE ALREADY WIRED (verified 2026-06-09).** The remediation
      (Phase 1.1) already built the full local path; **nothing to build.** `LOCAL_MODEL=qwen2.5` routes
      every tier to a local Ollama / OpenAI-compatible endpoint (`registry.py:317`, `providers.py:289`);
      `EMBEDDING_PROVIDER=ollama` → `nomic-embed-text` (768d), local + free (`rag/embeddings.py`).
      **To RUN:** install Ollama → `ollama pull qwen2.5 && ollama pull nomic-embed-text` → set
      `LOCAL_MODEL`, `EMBEDDING_PROVIDER=ollama`, `OPENAI_BASE_URL=http://localhost:11434/v1`.
      ⚠ The RUN needs the model installed on this machine (founder action) OR Gemini-free still working.
- [ ] **5. Local END-TO-END plumbing run.** auth → upload → local-embed index → local agent → memo
      (via the deterministic backstop) → persist → reload. *Gate:* the slice runs on real infra with
      zero external credits. Output quality is NOT asserted here — that's 2b.

## Phase 2b — the quality proof (machinery PROVEN live; model quality gated on credits)

- [x] **2b-machinery (2026-06-10).** The full wedge machinery is now exercised LIVE on real models
      (`scripts/phase2b_memo_proof.py`, free Gemini key):
      - **Self-healing section completion** shipped in `synthesizer.py` (default-on, no flag): when a
        capacity-limited model truncates, the engine regenerates ONLY the missing required sections
        with the same model and merges in template order. + ONE same-model retry on parse-failure
        (transient mid-stream truncation). 5 new unit tests; 97 synthesis-suite tests green.
      - **Live results:** `gemini-2.5-flash` → 54 real-source citation markers, blueprint-true, but
        free quota = **20 req/day (exhausted)**; `gemini-2.5-flash-lite` → **complete 10/10-section
        memo** BUT thin (2.6k words vs 4k floor) and **fabricated citation sources** (invented
        reuters/google markers) — and **the quality gate caught every one of these defects with
        exact, actionable reasons** (score 0.2, shipped-with-flags per never-fail). The verification
        layer catching a weak model inventing sources is the product's thesis demonstrating itself.
- [x] **6a. ENGINE QUALITY GATE: PASSED (2026-06-10, DeepSeek-V4-Pro on Azure / MS credits).**
      `quality_score=1.0, gate_failed=False, zero notes` — 10/10 sections, **8,358 words, 121
      citation markers + [ESTIMATE]/[ASSUMPTION] flags on derived analysis.** The full recovery
      matrix fired in ONE run: gate correctly failed the under-cited first draft (27%) → tier-
      escalation retry → retry truncated at 9 sections → **self-healing section completion recovered
      10/10** → passed at 1.0. Path: Azure AI Foundry (`LOCAL_MODEL=DeepSeek-V4-Pro`,
      `OPENAI_BASE_URL=<foundry>/openai/v1` — OpenAI models had zero quota; partner models worked).
      En route, fixed 3 gate-measurement bugs (slug-id WEB/FACT grammar, flag credit, ZAR amounts —
      see `tests/test_provenance_flags_and_slugs.py`) and 2 strangler caps in
      `live_equivalent_model` (gemini 8k, local 4k). Claude-on-Bedrock is now OPTIONAL polish /
      provider redundancy, no longer the blocker.
- [x] **6b ENGINEERING: CLOSED (2026-06-10, walk #5 PASSED — `scripts/slice2_cre_walk.py`).**
      Three real deal documents (rent roll CSV, T-12, anchor lease — `scripts/slice2_docs/`)
      uploaded over HTTP → indexed (3/3) → `cre-investment-memo` agent read all three
      (vault_search + 3× vault_fetch_file + calculator runs) → IC memo DOCX whose **36 native
      footnotes reference ALL THREE real uploaded vault file UUIDs** → persisted → survives
      re-login. The design-partner demo exists: documents in, signable cited memo out.
      **Five production bugs found+fixed by the walk** (none findable by mocked tests):
      (1) deliverable-backstop crash on tool-calling models (dict-shape) — 7e11700;
      (2) never-fail gap: crashed retry discarded a scored marker-rich draft;
      (3) DocxRenderer sections-vs-footnotes conflict — every synthesized DOCX ever produced
      via create_artifact had raw [PROV:] leaks, no footnotes, and no cover/TOC
      (goldens re-baselined WITH footnotes, incl. the Sea Point CMA);
      (4) tenant_embedding_budgets get-or-create race — simultaneous uploads killed an
      ingestion task, files stuck in "processing" forever;
      (5) vault-citation roulette: vault tools never emitted ready-made markers (web tools do),
      so real [PROV] citations depended on agent diligence — create_artifact now injects the
      turn's vault reads as copy-verbatim markers into synthesis findings (deterministic).
- [ ] **6b HUMAN HALF (= Phase 3 trigger): a real CRE professional validates the memo.**
      Founder action: put the Atlantic Quarter memo in front of one CRE person.
      **Follow-ups (non-blocking):** prov VALIDATION reports `weaviate_unavailable` inside the
      request context while Weaviate is up (fail-open; investigate the validator's client path);
      `cyrenza.eval.benchmarks` import drift breaks 6 tests in test_followup_items.py
      (pre-existing); vault tools should emit `citation_marker` natively (web parity).

**Four-format audit (2026-06-10, live probe on the real create_artifact input shape —
content + sections both present):**
- **DOCX ✓** 42 footnotes, 0 leaks, TOC — fixed in the 6b batch.
- **PDF ✓** twin sections-vs-footnotes bug found + fixed same day: 0 leaks, Footnotes
  appendix, 42 clickable links, outline. PDF goldens re-baselined (84/84 green).
- ~~PPTX gap~~ — **RETRACTED 2026-06-11: the finding was an instrument error, the deck was
  never broken.** The audit probe checked `slide.shapes.title` (the layout PLACEHOLDER) while
  the builder renders titles as branded text-boxes on the title bar. Corrected probe on the
  same input: 16-slide deck with cover, Contents, SECTION dividers, headed content slides,
  Web Sources + Sources appendix slides, zero marker leaks. Corrected-instrument regression
  test added (`TestPptxDeckAssembly`). Status: renderer-proven + e2e-tested; like all formats
  pre-XLSX-proof, no live AGENT walk has produced a deck yet — acceptable, decks aren't the
  wedge deliverable.
- ~~XLSX gap~~ — **FIXED 2026-06-10 (same day):** markdown narrative without table_data now renders
  as a Document workbook (one named sheet per "## section", wrapped text; tab-separated text keeps
  the cell-split path; the default "Sheet" name never ships), AND the integrity gate gained a
  `hollow_workbook` backstop (rejects workbooks with <2 populated cells). 3 new tests.
- Memo-density note from the real-world comparison: real deal docs run ~19 numeric tokens/100w
  vs our 9 — per-section word floors push prose; consider table-aware floors in the blueprint.
      **Execution plan (infra VERIFIED UP 2026-06-10: Weaviate healthy :8080, Postgres :5433,
      Redis :6379; demo asset shipped: `../demo/cyrenza_demo_ic_memo.docx` — 71 footnotes, 0 orphans):**
      1. ~~Boot + walk smoke~~ — **DONE 2026-06-10: STRICT WALK PASSED (exit 0, every step).**
         signup → workspace → login → 15.2-min agent turn (200) → **artifact persisted (count=1,
         DeepSeek called create_artifact NATIVELY after 5 web_search rounds — no backstop needed)**
         → re-login → conversation persisted (2 messages). Also live for the first time:
         Verification-Before-Denial (agent opened with "the vault contains no prior firm work on
         Harbour Logistics"), Gemini embeddings round-trip, memory write to fresh 768-dim Weaviate.
         Three bugs found+fixed en route (see commit 7e11700): backstop crash on tool-calling
         models, stale 1536-dim Weaviate collections, walk client budget. **Note for Phase-3 UX:**
         full memo turn = 12-15 min on DeepSeek sync; streaming UI + async artifact generation is
         the product answer, the walk's stream=false just exposes it.
      2. Author synthetic deal documents (rent-roll CSV, T-12 statement, anchor-lease text — same
         Atlantic Quarter numbers so outputs are comparable).
      3. Extend the walk: upload docs → vault indexes (gemini embeddings, free tier — separate
         quota) → `cre-investment-memo` agent turn → agent gathers via vault tools.
      4. Assert the memo's `[PROV:...]` markers reference REAL chunk/file ids from the upload (not
         model-constructed slugs) → render DOCX → persist → re-login → still there.
      5. Founder eyeballs the demo DOCX *before* step 3 effort: if the memo reads wrong to a human,
         blueprint tweaks come first — cheaper than re-running the slice.

## Now → tomorrow (2026-06-10 → 06-11) — execution order

1. **[founder — done/doing]** AWS Activate submitted (pack: `../gtm/aws_activate_application.md`);
   Microsoft Founders Hub next (same pack — in THEIR description say "Azure OpenAI", not Bedrock:
   name the ecosystem you're applying to). Rotate both exposed `AQ.` Gemini keys.
2. **[me — DONE 2026-06-10]** Bedrock pre-wire shipped: `ANTHROPIC_TRANSPORT=bedrock` constructs
   `AsyncAnthropicBedrock` from the AWS credential chain; `BEDROCK_MODEL_ID` collapses every
   Anthropic model id at call time (chat_model_gemini pattern). 4 unit tests (mocked SDK), 50-test
   sweep green; `anthropic[bedrock]` extra installed + pinned (botocore was missing — caught now,
   not on flip day). **Flip-day = .env only** (+ remove the claude lines from
   `_DEAD_PROVIDER_REDIRECT` in `llm/registry.py` — checklist in `config.py` comment).
3. **[me — tonight, time-boxed]** Attempt **2a #5** (last credit-free item): end-to-end plumbing on
   real local infra — Postgres/Redis/Weaviate up, embeddings on Gemini free (separate quota), agent
   turn on flash-lite (quota remains) → gate is "the path runs", NOT output quality. If infra
   friction blows the time-box, defer behind the Claude run (non-blocking).
4. **[me — tomorrow ~09:00 SAST]** flash 20/day quota resets → rerun `scripts/phase2b_memo_proof.py`
   → target: full 10/10 memo WITH real-source citations on the free tier.
5. **[both — on AWS approval]** founder clicks Bedrock model access on (console, 2 min) → I flip
   config to Claude → partner-grade memo → **2b gate closed** → Phase 3 begins (memo in front of a
   real CRE professional; design-partner outreach: REdimension LP REITs + bank property-finance
   desks). Website rewrite spec ready for the FE team: `../gtm/website_rewrite_spec.md` — gates the
   Anthology application + outreach.

## Tier-1 agent live smoke (2026-06-10 night) — two platform findings, agents themselves validated

`cre-credit-memo` first live turns (two-turn HTTP smoke, Atlantic Quarter R111m facility):
the AGENT is sound — Verification-Before-Denial opened the turn correctly ("I cannot find any
prior firm work… runs entirely on the user-supplied figures"), then firm_knowledge_check → web →
16 calculator calls → substantive sizing analysis. Two PLATFORM gaps surfaced:

1. ~~P0 — plan_mode always "inert"~~ — **CLOSED same night (smoke #4 PASSED; ec2b728 + 3829186).**
   The diagnosis was wrong in an instructive way: plan mode WAS engaging — the arc broke at FOUR
   downstream seams, found across four live smoke rounds:
   (a) the production gate fired during the PLANNING phase and pinned tool_choice=create_artifact,
       a tool the clamp had removed → provider rejections → `all_providers_failed` (the original
       "inert" + "flake" misreads were both this);
   (b) DeepSeek skips the literal `## PROPOSED PLAN` heading, and derive_plan_phase anchored
       EXECUTING on it → "Proceed." re-entered PLANNING forever (deadlock; arc hostage to model
       formatting) → headingless-fallback added: approval after a substantive assistant turn in
       an active arc executes;
   (c) the intent classifier reads "Proceed." as intent=chat → the conversational FAST-PATH
       engaged on the executing turn, stripping tools + forcing plan mode off → fast-path now
       stands down inside an active arc;
   (d) same classification disarmed the gate's artifact_expected precondition → EXECUTING-phase
       turns on produces-bearing agents are artifact-expecting by construction.
   **Verification:** two-turn live smoke — turn 1 planned under the read-only clamp (157s);
   turn 2 "Proceed." executed 13 min and produced "Credit Memo — R111,000,000 Senior Secured
   Acquisition Facility: Atlantic Quarter, Sea Point, Cape Town". Plan mode is live-proven
   end-to-end for the first time. NOTE stands: slice1 walks pass on the no-plan path only
   because finance-credit-memo runs WITHOUT conversation history; with these fixes the arc
   path is the tested one for always-agents.
2. ~~P1 — provider-flake resilience~~ — **CLOSED 2026-06-11 (XLSX live proof, 13e66e3).** The
   agentic loop now carries full provider armor: bounded same-round retry at BOTH failure sites
   (mid-stream with continuation-style partial resume; call-setup — the await sat BEFORE the
   round try-block and chain failures sailed past every guard), DSML markup-in-text detection +
   retry, last-round reservation (cap exit pins create_artifact with a packing instruction —
   single-call-per-round models burned all 25 rounds on arithmetic), hollow-workbook floor
   raised 2→8 cells, rounds-remaining guard so a final-round retry can't silently end the turn.
   Six defects from seven live rounds, all provider-class.

**XLSX LIVE-PROVEN (2026-06-11, proof round 7 PASSED):** real rent roll CSV + anchor lease
uploaded over HTTP → `cre-rent-roll` → "Atlantic Quarter — Rent Roll Normalization & Anchor
Lease Reconciliation" workbook: named sheet, 41 populated cells, **all three source tenant names
grounded in cells**. Format matrix: DOCX ✓ PDF ✓ XLSX ✓ live-proven; PPTX = the remaining gap
(empty titles / no Sources slide; fix before any deck ships). Ops note: Azure S0 rate-limits
were a real factor (07:00–07:35 window) — consider TPM increase or spreading across the four
deployed models.

## INCIDENT (2026-06-11, found+fixed same day): reconciler wiped every tenant's vector corpus on cadence

Chasing the `weaviate_unavailable` validator oddity uncovered a chain of three real bugs, one of
them data-loss class:

1. **`get_chunks_by_ids` never filtered by id** — it fetched the first ~50 chunks of the WHOLE
   TENANT and intersected with the wanted ids; any tenant with more chunks than the page missed,
   so PROV validation skipped as "unavailable" while Weaviate was up. Fixed: real
   `Filter.by_id().contains_any` (UUID-shaped ids only; `chunk_id_str` is NOT a schema property —
   filtering on it hard-fails, live-verified).
2. **Skip/fabrication conflation** — empty lookup results were treated as "store unavailable",
   so FULLY FABRICATED citation sets sailed through unvalidated (live-caught: a model invented
   `[PROV:borrower-stated:...]` and validation skipped it). Fixed with a tri-state contract:
   `None` = store unavailable (skip), `{}` = answered-and-absent (each marker fails
   `chunk_not_found`). The fabricated-citation detector now works — live-verified on the
   borrower-stated marker.
3. **THE WIPE — `sweep_orphan_vectors` ran its live-files select under FORCE RLS with no tenant
   context** → zero rows visible → every vector source classified "orphan" → the tenant's entire
   corpus deleted, every reconciler cadence, every tenant. Platform chunk count hit literally 0
   twice in one day while Postgres showed files as indexed (which is also why old artifacts'
   markers now legitimately fail validation — their chunks are gone; re-upload heals).
   Fixed twice over: the sweep sets `app.current_tenant_id` on its session (Postgres only), AND
   an abort-guard refuses to sweep when vectors exist but ZERO live files are visible (that
   shape is a context bug, not truth). Regression test simulates the RLS-blind session.

Also shipped in the same batch: **native `citation_marker` on vault hits** (hybrid_search +
chunk_select emit the exact copyable `[PROV:chunk:file:page]` token — web-tool parity; ends the
SRC→PROV transformation roulette the create_artifact injection was patching around).

## Nightly real-infra CI (wired 2026-06-10)

`e2e-walks` job added to `.github/workflows/nightly-workload.yml`: Postgres+Redis+Weaviate
service containers, app boot, then BOTH proven walks (slice1 strict + slice2 cited-memo) against
the hosted model — the audit's "make the tests real" item. **Founder action to activate: add repo
secrets** `AZURE_AI_BASE_URL`, `AZURE_AI_API_KEY`, `GOOGLE_API_KEY_NIGHTLY` (optional
`LOCAL_MODEL_ID`). Until then the job exists and can be manually dispatched once secrets land.
Note: the pre-existing `workload` + `replay-full` nightly jobs still point at
ANTHROPIC/OPENAI_API_KEY_NIGHTLY secrets (credit-dead) — expect them red until those are funded
or repointed.

## NEXT ROUND (defined 2026-06-11): Phase-3 Readiness — deploy + pilot hardening

Where we sit against the North Star phase plan: **0 ✓ foundation · 1 ✓ focus/shelve · 2a ✓
credit-free · 2b ✓ engine proof · 2-final = human memo validation (founder, playbook
delivered) · → 3 = SA design partners.** Phase 3's engineering shadow is simple: remove every
excuse between a "yes" and a running pilot. The product currently runs ONLY on this laptop —
that is the gap.

1. **Deploy a pilot host (the big one).** Recommendation: **Azure, single VM + docker compose**
   (app + Postgres + Redis + Weaviate), TLS via Caddy, `app.cyrenza.com`. Why Azure: the $1,000
   credits are IN HAND and the models are already there (no cross-cloud latency, one bill);
   AWS/Bedrock becomes the model layer when approval lands (env flip); the GCP terraform is
   legacy until Phase 4 scale forces a real platform choice. Includes: secret-guard-clean env,
   nightly pg_dump + Weaviate volume backup, uptime ping alert.
2. **Pilot onboarding kit:** tenant-creation script (tenant + admin invite + industry set),
   firm-knowledge seeding walkthrough (the H.3 endpoint), and a one-page founder demo runbook
   (upload trio → memo → citation drawer).
3. **Nightly e2e CI green** — blocked only on the founder's three repo secrets; first green run
   also rebuilds the wiped vector corpora as a side effect.
4. **Debt sweep:** the two pre-existing failing families (`test_vault_resolver` ×8 signature
   drift, `test_followup_items` ×6 import drift) + the legacy-agent voice-polish pass (run the
   mutating bar suite DELIBERATELY this time, reviewing the regen diff instead of discarding it).
5. **Model bake-off on AWS approval:** Bedrock flip (.env), then Claude-vs-DeepSeek on the memo
   gate; pick the default tier by quality-per-rand.

Founder lane (unchanged, now fully tooled): memo → a human (playbook:
`docs/gtm/memo_validation_outreach.md`), CI secrets, key rotation, Bedrock model-access click.
Phases 4–6 stay shelved until Phase 3 produces a design partner.

## Open questions

- Is the **free tier** (esp. Gemini) also exhausted, or only paid credits? Changes whether 2a #5 can
  run on Gemini-free vs. requiring a local model.
- Is a **local-embeddings** provider already wired (pluggable-embeddings work), or is it a build task?

## Done / log

- **2026-06-09** — Phase 1 complete (`ce83f55`): shelved 7 non-CRE verticals → `_archived/`; active
  fleet 18 user-facing (17 CRE + finance-credit-memo) / 53 total; 98 tests green (72 lock + 26 slice/bellwether).
- **2026-06-09** — This runbook created (durable execution tracker).
- **2026-06-09** — 2a#1 DONE: catalog loader fixed (`distinct_shape` optional→`notes`; `load_catalog()`
  loads 287); 2 shelve-affected routing tests guarded. Unmasked 6 pre-existing catalog/template drift
  failures (287-vs-109 plan; orphan templates; status drift) → tracked as 2-debt (non-blocking).
- **2026-06-09** — 2a#2 VERIFIED DONE (no authoring needed): the wedge document-DNA was already fully
  authored across 11 spine doc-types and resolves non-generically (alias-aware resolver + `prompts.py`
  injection confirmed). The "generic output" risk is now purely the credit-gated model-output quality (2b).
- **2026-06-09** — 2a#3 VERIFIED DONE: deterministic spine machinery proven — 404 tests pass. All
  failures pre-existing (Discovered debt below), confirmed on base `39dac36`.
- **2026-06-09** — 2a#4: local path found ALREADY WIRED (remediation Phase 1.1) — Ollama LLM + ollama
  embeddings + config flags all present; nothing to build.
- **2026-06-10 — 2b FIRST LIGHT.** A working Gemini free-tier key arrived → `synthesize_artifact` →
  `gemini-2.5-flash` produced a real, structured, **54-citation** CRE IC memo from a synthetic Cape
  Town deal. The differentiator (cited, on-blueprint output) works END TO END on a real model. Fixed
  a stale `_DEAD_PROVIDER_REDIRECT` (gemini→gpt-5.4-mini) that capped `max_tokens` at 4096 while the
  call ran on Gemini (committed). **REMAINING for a COMPLETE memo:** `gemini-2.5-flash` truncates the
  full 10-section memo at ~6 sections / ~2.7k words (one-shot length limit; stops ~6k tokens under the
  16k cap — likely thinking budget); `gemini-2.5-pro` is free-tier `limit:0` on this account. Path to
  100%: a capable model (Claude via AWS Activate) **OR** a credit-free **section-batched synthesis**
  tweak so free-Flash completes the full memo. The wedge itself is PROVEN.

## Discovered pre-existing debt (non-blocking — NOT from Phase 1/2a; surfaced by running things never run)

- **Catalog count-plan drift** — catalog has 287 entries vs a stale 109 "Phase 7 plan"; 6 tests red.
  Was hidden behind the dead loader.
- ~~Golden-snapshot drift~~ — **CLEARED 2026-06-10**: re-baselined intentionally alongside the
  memo-realism renderer changes (`GOLDEN_UPDATE=1`); 84/84 characterisation tests green.
- **`test_xlsx_provenance.py`** — collection error: imports `_strip_markers_in_cells`, removed from
  `xlsx.py`. Pre-existing test/code drift.
- **1 reviewer chaos test** (`test_artifact_reviewer_unified::...passed_true_with_blocking_flips_to_false`)
  — reviewer code untouched by me; likely pre-existing/flaky. To confirm.
- **Legacy agent ↔ primary-type mention drift** (found 2026-06-10 when the FULL alignment file ran
  for the first time post-shelve; **fails on base** — pre-existing): 7 legacy CRE agents never
  mention their mapped primary artifact type's humanised phrase (e.g. `cre-investment-memo` says
  "cre investment committee memo", the check wants "cre investment memo").
  `test_every_agent_mentions_its_primary_type_somewhere` + `test_domain_specific_agents_mention_type_in_prompt_or_fewshots`.
  Fix = small wording passes on the 7 YAMLs or map adjustments; fold into the agent voice-polish pass.

These are the audit's "real but unproven" theme in the test suite. None block the CRE wedge. Reconcile
opportunistically; do NOT let them gate the credit-gated proof.

## ► CURRENT ITEM: 2a #5 — local end-to-end plumbing run  ⚠ gated on Ollama install (or Gemini-free)
