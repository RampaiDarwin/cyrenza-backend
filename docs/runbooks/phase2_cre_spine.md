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

- [ ] **1. Catalog fix.** `load_catalog()` raises repo-wide on catalog entries missing the
      `distinct_shape` field (confirmed in `legal.yaml` AND `commercial_real_estate.yaml`).
      Fix the **active** catalogs (CRE + finance), trim `catalog/__init__.py::INDUSTRIES` to the
      active verticals, keep shelved-vertical catalog files on disk (inert). **Pre-existing bug, not
      from the Phase 1 shelve.** *Gate:* `load_catalog()` returns cleanly + catalog tests green.
- [ ] **2. Document-DNA blueprint — credit/IC memo.** Hand-author (from the CRE research dossiers,
      zero LLM) the memo's exact sections, required inputs, and per-section provenance contract. This
      is the fix for "generic output on 295/299 doc types." *Gate:* blueprint loads + a deterministic
      render produces the correct section skeleton.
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

## ► CURRENT ITEM: 2a #1 — catalog fix
