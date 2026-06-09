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
- [ ] **3. Deterministic spine.** Provenance/citation machinery, variance register, memo renderer,
      quality-gate rules, document-DNA loader — all testable with no model. *Gate:* unit tests green.
- [ ] **4. Local model (Ollama) + local embeddings** wired as the dev default. *Gate:* a local model
      responds + local embeddings index/retrieve, zero external credits. (Wire a local-embeddings
      provider if absent — credit-free build.)
- [ ] **5. Local END-TO-END plumbing run.** auth → upload → local-embed index → local agent → memo
      (via the deterministic backstop) → persist → reload. *Gate:* the slice runs on real infra with
      zero external credits. Output quality is NOT asserted here — that's 2b.

## Phase 2b — the quality proof (BLOCKED on credits)

- [ ] **6.** Swap a capable model into the already-proven plumbing → a partner-grade, cited memo a
      real CRE professional validates. *Gate:* one cited memo signed off by a real CRE pro, real
      infra, capable model. = the design-partner / fundraise trigger (North Star **Phase 3**).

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

## ► CURRENT ITEM: 2a #3 — deterministic spine (provenance / renderer / quality-gate) verification
