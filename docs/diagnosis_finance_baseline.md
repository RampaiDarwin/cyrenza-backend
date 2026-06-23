# Phase 0 — Finance Baseline Diagnosis (the "before")

Date: 2026-06-07. Method: three Finance requests driven through the **live**
pipeline (`POST /v1/chat/completions`, dev tenant, OpenAI-primary) plus a
deterministic resolution probe and the backend logs. This is the measurable
baseline the document-engine work must beat.

> Bottom line: the artifact problem is not only "generic." Right now the core
> loop is **unreliable** (was fully down; still 3.6–5.4 min per artifact),
> **mis-targeted** (wrong agent, wrong document type), and **ungrounded**
> (zero firm data reaches the prompt — partly a bug). Generic output is the
> *visible* end of a chain of concrete, fixable failures.

---

## The three "before" artifacts

| Request | Routed agent | Conf. | `artifact_type` chosen | Stored type | Review | Q-score | Synth time |
|---|---|---|---|---|---|---|---|
| "Produce a Form 10-K …" | `legal-securities-counsel` (legal) | 0.438 **low**, *ambiguous* | `periodic_securities_report_memo` | same | **failed** | 0.60 | **323 s** |
| "Produce a credit memo …" | `finance-credit-memo` (finance) | medium | `credit_memo` (correct) | same | **failed** | 0.60 | **216 s** |
| 10-K (resolution probe, no LLM) | — | — | every alias → `report` | generic | — | — | — |

Artifacts: `/tmp/phase0/` (raw SSE, parsed summaries, rendered DOCX).

The "10-K" is **not a 10-K.** It rendered a 9-section legal workplan memo
(headings: *Filing Type + Period, Disclosure-Committee Coordination, MD&A
Narrative, Risk Factor Updates, Material Events (8-K), Financial Statements +
Notes, Item-Specific Disclosures, Compliance + Sign-Off*), titled "FY2025 Form
10-K **Drafting Blueprint**," opening: *"This memorandum provides a
client-facing legal workplan for preparing … Form 10-K … no company-specific
source materials were located … [UNVERIFIED]."* A real Form 10-K is Parts I–IV,
Items 1–15. Wrong agent, wrong document, riddled with `[UNVERIFIED]`.

---

## Findings — Reliability (the "it just fails" layer)

**R1 — The live backend was fully down.** Booted 1:05 AM, it returned
`stream_error: "All LLM providers unavailable"` on every request — zero output.
Cause: when Anthropic (billing) and Google (quota) died, their **circuit
breakers latched open** (threshold 5) and the long-running process never
recovered them. A fresh process generates on `gpt-5.4` instantly. **Fixed by
restart** (pid 67091). Recurs whenever providers die — breaker/health recovery
is too weak for a long-lived process.

**R2 — Catastrophic latency: 3.6–5.4 min per artifact.** Every synthesis
sub-call (synthesis → quality-gate retry → reviewer → reviewer retry) walks the
fallback chain, attempting **billing-dead Anthropic** (`credit balance too
low`, request-scoped `primary_provider_failed`) and **dead Google** (429)
*before* OpenAI, with exponential retry-backoff each time. The health
aggregator already marks them `billing_blocked` (ttl 3600 s) — but the
`stream_with_fallback` path does not consult it, so it re-fails + sleeps on
every call. Multiply across ~4–6 sub-calls per artifact and you get 216–323 s.

**R3 — GPT-5.4 fails health probes.** `ContextExceededError: "Could not finish
the message because max_tokens or model output limit was reached"` for
`gpt-5.4`, `gpt-5.4-mini`, `gpt-5.4-nano`; `gpt-4.1-nano` probes succeed. A
max_tokens/compat misconfig for the GPT-5 family that can mis-flag the primary
working model as unhealthy.

**R4 — Firm-context pre-load is broken on every turn.**
`prior_firm_artifacts_summary_failed: ImportError cannot import name
'async_db_session' from 'cyrenza.db'`. The Verification-Before-Denial grounding
(prior firm artifacts pre-loaded into the prompt) silently no-ops. Even when a
tenant *has* firm data, it does not reach the model.

**R5 — Artifact download 500s.** `GET /v1/artifacts/{credit_memo_id}/download`
→ HTTP 500 (21 bytes), while the 10-K downloads fine (200). The artifact-display
breakage, reproduced live. Cause to be pinpointed (likely the inlined-preview /
storage-path resolution path).

---

## Findings — Structural genericness (the "wrong document" layer)

**S1 — Named documents don't exist, so requests degrade to the wrong document.**
No `form_10k` type → the agent reinterpreted the request as the closest
registered type it knew (`periodic_securities_report_memo`) → a generic legal
memo. The system has no concept of "Form 10-K = Parts I–IV, Items 1–15."

**S2 — Resolution is exact-string; near-misses silently fall back.** Proven
deterministically: `credit_memo` resolves but `credit memo` (space) → generic
`report`; `cma` works but `comparative market analysis` → generic; `pitch_book`
works but `pitchbook` → generic. The 8-section generic `report.yaml`
(Executive Summary / Context / Methodology / Findings / Implications /
Recommendations / Risks / Appendix) is what every miss becomes.

**S3 — Coverage + repertoire are thin.** 295 specs vs ~1,829-document universe
(16%). 160 specialists declare `produces:`, but ~2 documents each.

---

## Findings — Routing (the "wrong specialist" layer)

**Rt1 — A canonical Finance filing went to a legal agent.** "Produce a Form
10-K" → `legal-securities-counsel` at **0.438 confidence ("low")**, flagged
**`routing_ambiguous`**. Finance agents (`financial-reporting` 0.413,
`fpa-research` 0.369) scored just below. The LLM tiebreak "produced no valid
candidate" — partly because the router's own LLM call hit the provider outage.

**Rt2 — Direct requests route fine.** "Produce a credit memo" →
`finance-credit-memo` (medium). Routing works when the request maps cleanly to
a covered specialist; it fragments on documents the fleet doesn't really own.

---

## Findings — Contextual genericness (the "doesn't know us" layer)

**C1 — Zero data reached synthesis.** `vault_search` → "0 files found" for both
(empty dev tenant). A $45M credit memo and a 10-K were synthesized with **no
underlying financials** — necessarily generic/fabricated, flagged throughout
with `[UNVERIFIED]`. The synthesis engine can only render what the agent gathers.

**C2 — Even the grounding that exists is broken.** R4 disables the firm-prior
pre-load, so the contextual signal the platform was designed to inject never
arrives.

---

## Findings — Quality gate

**Q1 — Both deliverables failed review.** `review_status=failed`,
`quality_score=0.60`. The user receives failed-review artifacts (shipped with an
issues banner per fail-open policy). The gate measures structure / coverage /
word floors — it cannot measure "is this the right named document, grounded in
this client's facts," so a well-shaped, ungrounded, wrong-type document still
scores 0.60 and ships.

---

## Implication for the build

The original two root causes (structural + contextual) are confirmed — but
**R1–R5 corrupt every measurement and every deliverable** and must be addressed
or they will mask the document-engine work:

- R2/R1/R3 (provider/latency/health) make the platform feel broken regardless of
  document quality, and make iteration on the 10-K painfully slow (5 min/run).
- R4 (broken firm pre-load) means we cannot fairly test contextual grounding
  until it's fixed.
- R5 (download 500) means even a perfect artifact may not reach the user.

Recommended adjustment: insert a short **Phase 0.5 — core-loop reliability
fixes** (run cleanly on one provider by skipping billing-dead providers fast;
fix the `async_db_session` import; fix the download 500; right-size GPT-5.4
max_tokens) *before* Phase 1, so the document-engine work is measured on a loop
that actually runs. Then Phase 1 (upgrade the atom) and Phase 2 (prove the
Form 10-K) proceed on solid ground.
