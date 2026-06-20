# Routing-Quality Tuning — Scope & Decisions

**Date:** 2026-06-20
**Status:** Scoping complete — awaiting founder sign-off on the decisions table before any code change.
**Branch:** `phase1/cre-focus`
**Method:** 5-workstream ultracode scoping workflow (`routing-tuning-scope`) + direct verification of the root-cause bug. (The adversarial-verify + auto-synthesis phases were cut off by a Claude session limit; this doc was synthesized by hand from the journaled workstream results + a verified import test. A formal adversarial pass can be re-run after the limit resets if desired.)

---

## 1. TL;DR — the uncomfortable truth

"CRE routing is at 58%" was a **misleading frame.** This is **not 30 routing-judgment bugs.** It is, in order of leverage:

1. **The LLM tiebreak is dead code — a one-line import bug.** [CERTAIN] `cyrenza/agents/router.py:566` does `from cyrenza.auth.middleware import check_rate_limit`, but that symbol lives in `cyrenza.app_utils` (middleware only has `_check_user_rate_limit`). The import is the first statement inside the tiebreak's `try`, so it raises `ImportError`, gets swallowed by the broad `except Exception` as `"rate_limited"`, and the tiebreak returns `None` — **always**. Verified directly: `from cyrenza.auth.middleware import check_rate_limit` → `ImportError`; `from cyrenza.app_utils import check_rate_limit` → clean.
2. **A latent bug the refocus exposed.** [CERTAIN] Pre-refocus (8 verticals, ~160 agents) a CRE query's top-2 were in *different* verticals → wide margin → the gate ACCEPTED on embeddings and never called the tiebreak. Post-refocus (~20 routable all-CRE agents) the top-2 are *both* CRE → tight margin → the gate calls the tiebreak → which has been dead the whole time → cascade to `source=fallback`. This is why **29 of 30 failures are `source=fallback`**, and ~13 of those fallbacks still picked the *correct* agent (the fallback's step-2 takes the top embedding candidate).
3. **Provider mismatch underneath.** [CERTAIN] Thresholds + ground truth were calibrated for OpenAI `text-embedding-3-small` (1536d). `.env` runs gemini `gemini-embedding-001` @768d — a different vector space. Measured live: true-match top-1 cosines cluster 0.54–0.78 (median 0.66), so many legitimate matches fall *below* the 0.65 HIGH threshold, pushing even more queries into the (dead) tiebreak.
4. **The test harness hid all of it.** [CERTAIN] `tests/conftest.py:28` hardcodes a fake `OPENAI_API_KEY="test-key"`, which defeats the suite's skip-gate, so the OpenAI-calibrated suite silently runs on gemini vectors instead of skipping. Two coverage tests (`>=100 pairs`, `all 8 verticals`) are also now structurally impossible after the CRE prune (35 pairs, 2 live industries) and fail with zero embeddings involved.

**Fix the import + add graceful degradation and most of the red disappears regardless of provider.** The provider/threshold/ground-truth items are the long-tail polish.

---

## 2. Evidence (file:line grounded)

- `cyrenza/agents/router.py:566` — `from cyrenza.auth.middleware import check_rate_limit` (wrong module).
- `cyrenza/app_utils.py:108` — `async def check_rate_limit(...)` (the real definition).
- `cyrenza/agents/router.py:573-583` — broad `except Exception` records `"rate_limited"` and `return None` for the import failure.
- `cyrenza/agents/router.py:561` — `_route_by_llm` also returns `None` on `routing_llm_enabled=False`, no `google_api_key` (circuit_open), timeout, or malformed JSON. So even after the import fix, a down/429 router LLM still returns `None` → graceful degradation matters.
- `cyrenza/agents/router.py:~784-808` — `_build_fallback_decision` step 2 picks the top embedding candidate but stamps `source=fallback` (why ~13 fallbacks held the correct agent).
- `cyrenza/agents/routing_confidence.py:138-221` — gate: `top>=HIGH(0.65)` with tight margin → LLM tiebreak; `top>=MEDIUM(0.45)` with tight margin → LLM tiebreak; below MEDIUM → LLM. Confidence is **raw cosine** (provider-specific), not rescaled.
- `cyrenza/config.py:709-712` — `routing_high_threshold=0.65`, `routing_medium_threshold=0.45`, `routing_noisy_threshold=0.30`, `routing_relative_margin=0.07`.
- `cyrenza/rag/embeddings.py:57-91` — provider resolves from `settings.embedding_provider`; gemini=768d Matryoshka, openai=1536d. `.env:68` = gemini.
- **Measured live (gemini 768d, 20 routable agents):** true-match top-1 median 0.66 (range 0.54–0.78); correct-top-1 relative margin median 0.039 (min 0.003); wrong-top-1 margin median 0.015 (**max 0.084**) — **the correct and wrong margin distributions overlap**, so no `relative_margin` value cleanly separates them.
- `tests/conftest.py:28` fake `OPENAI_API_KEY`; fixture `real_agent_registry_with_embeddings` (~202) gates on the key's mere presence → never skips → runs on gemini.
- `tests/routing_ground_truth.py` — `ALL_GROUND_TRUTH=35` (CRE 33 + finance 2). Coverage tests assert `>=100` and `all 8 verticals` → impossible now.
- Registry: `get_for_tenant` drops `_system` reviewers from the routable set (so the tiebreak/embedding candidate pool is ~20 CRE agents, correctly).

---

## 3. Per-failure classification (30 failures)

| Bucket | Count | Meaning | Fixed by |
|---|---|---|---|
| **A** | 13 | Correct agent chosen; failed *only* on the `source!=fallback` assertion | Import fix + graceful degradation |
| **B** | 8 | Wrong agent, right industry; a working tiebreak would likely pick correctly | Import fix (live tiebreak) |
| **C** | 3 (+3 optional) | Ground truth genuinely too narrow; chosen agent is a defensible handler | Widen `acceptable_agents` |
| **D** | 4 | Bare generic-archetype queries (`construction-draw`, `tax-abatement`, `waterfall-promote`, `rfp_response`) — inherently ambiguous | Product call (keep/rewrite/drop) |

**Bucket C widenings (concrete):** `strip mall NOI` → add `cre-net-lease`; `tenant_credit_review` → add `cre-tenant-research`; `DSCR LTV refi` → add `cre-debt-placement`. Optional: `capital stack` → `cre-development-feasibility`; `office cap rate` → `cre-acquisition-pipeline`; `disposition_memo` → `cre-portfolio-management`.

**Note:** all `acceptable_agents` resolve to **live** agents — no shelved references to clean (`lease-review` and `finance-credit-memo` are both live). **Do not pre-emptively widen 30 rows;** most failures vanish once the tiebreak runs.

---

## 4. Decisions needed

| # | Decision | Options | Recommendation | Owner |
|---|---|---|---|---|
| D1 | **Router-LLM tiebreak** | (a) fix the import only; (b) fix import + add deterministic graceful-degradation when the LLM is down | **(b)** — fix `router.py:566` → `cyrenza.app_utils`, AND when the gate wants the LLM but it returns `None`, accept `candidates[0]` as `source=embedding` (tier=low, ambiguous=true) if `top1>=MEDIUM` instead of `fallback`. Robust to gemini 429s / Bedrock-not-live. | **Eng** (confirmed bug + clear design) |
| D2 | **Routing embedding provider** | (a) gemini now + recalibrate; (b) OpenAI (calibrated, but key likely credit-dead); (c) Bedrock (charter, not live) | **Decouple routing provider from vault** (add `routing_embedding_provider`, default-able per env) and make thresholds **provider-keyed**. Keep **gemini** as the live routing provider now (it's what runs; OpenAI is credit-dead, Bedrock isn't live) + nudge thresholds for it (D3). The Bedrock flip later is then a one-setting change + a recalibration pass. | **Founder** (charter-adjacent) |
| D3 | **Thresholds / margins** | (a) leave; (b) lower for gemini; (c) per-provider table | **(c)** provider-keyed; for gemini set HIGH 0.65→0.58, MEDIUM 0.45→0.40 (median true-match 0.66). **Do NOT lower `relative_margin`** — measured correct/wrong margins overlap, so it would lock in wrong agents and trade a fallback-failure for a wrong-agent-failure. | **Eng** (measured) |
| D4 | **Ground-truth widening** | the 3 bucket-C rows (+3 optional) | Apply the **3 core** widenings; hold the 3 optional until re-run under a live tiebreak. | **Eng** |
| D5 | **Test harness** | (a) make it skip; (b) fix skip-gate + run calibrated in CI | **(b)** — replace the fake-key skip-gate with a positive signal (`CYRENZA_ROUTING_CALIBRATED=1`, mirroring `real_db`/`real_redis`); pin the provider on the assert-path; **keep the `source!=fallback` assertion** (it is the canary that exposed this); re-scope the 2 coverage tests to CRE counts; add a `real_routing` CI job. Skipping alone would re-hide the signal. | **Eng** |
| D6 | **The 4 generic-archetype rows (bucket D)** | keep / rewrite as concrete queries / drop | **Rewrite** them as realistic CRE phrasings (a bare archetype label is not how a user asks) or drop — they cannot route deterministically. | **Founder/Product** |

---

## 5. Prioritized fix plan (leverage-ordered)

| Step | Change | Effort | Reversible | Clears |
|---|---|---|---|---|
| 1 | **Fix the tiebreak import** — `router.py:566` → `from cyrenza.app_utils import check_rate_limit` | 1 line | yes | unblocks the live tiebreak (most of A+B) |
| 2 | **Graceful degradation** — `router.py` assembly: gate-wanted-LLM + LLM `None` + `top1>=MEDIUM` → accept `candidates[0]` as `source=embedding` | ~15 lines | yes | residual A (LLM-down robustness) |
| 3 | **Test harness** — fix `conftest.py:28`/skip-gate (positive `CYRENZA_ROUTING_CALIBRATED` signal), re-scope the 2 coverage tests to CRE, keep `source!=fallback` | small | yes | the 2 pure-data coverage fails + honest skip |
| 4 | **Provider-keyed thresholds** (D2/D3) — `config.py` + `routing_confidence.py`; gemini HIGH 0.58 / MEDIUM 0.40 | small | yes | absolute-score band recoveries |
| 5 | **GT widenings** — the 3 core bucket-C rows | trivial | yes | bucket C |
| 6 | **Re-run + measure** — under the live tiebreak, re-measure accuracy; apply optional widenings only if still failing; decide bucket D | — | — | validation |
| 7 | **CI job** — `real_routing` marker + a calibrated CI job so this never silently regresses again | small | yes | regression guard |

Routing embedding cost is a **rounding error** at any provider (~20 short agent embeds at boot + one per query): OpenAI 3-small ≈ $0.02/1M tok, Bedrock Titan v2 ≈ $0.02/1M, Cohere v3 ≈ $0.10/1M. Cost is not a factor in D2.

---

## 6. What this is NOT

- **Not 30 routing-judgment fixes.** It's one dead import + an LLM-down degradation path + provider calibration + 3 ground-truth widenings.
- **Not a `relative_margin` tuning problem.** Measured correct/wrong margins overlap; lowering the margin trades one failure class for a worse one.
- **Not a reason to block the CRE refocus.** The refocus is correct; it merely *exposed* a latent import bug by making intra-vertical margins tight. The fix hardens routing for the single-vertical world.
