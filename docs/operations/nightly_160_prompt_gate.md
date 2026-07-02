# Nightly 160-Prompt Quality Gate — Spec

**Status:** spec only (not implemented). Estimated 3–5 days of work to ship.
**Owns:** the per-agent quality bar across all 160 production specialist agents.
**Closes:** the gap I flagged in the honest read — "the 160 agents have not been individually validated as a CI gate."

## Why

`docs/test_prompts_160_agents.md` already contains 160 production-grade prompts, one per specialist agent. Today they exist as content; nothing runs them on a schedule. That means an agent can silently regress (prompt change, model swap, tool removal) and we won't know until a customer hits it.

The nightly gate runs all 160 prompts against their assigned agents every night, judges the responses on a fixed rubric, and fails the build if any agent regresses against its prior week's median. Output is a leaderboard the team reviews each morning over coffee.

## Architectural shape

```
GitHub Actions (cron) ──▶ pytest -m nightly_quality_gate
                                 │
                                 ▼
                    ┌────────────────────────┐
                    │  prompt × agent matrix │  (160 cells)
                    └────────────────────────┘
                                 │
                       parallel, capacity-limited
                                 ▼
              ┌──────────────────────────────────┐
              │  send_message() — full pipeline  │
              │  (live LLM calls, real tools)    │
              └──────────────────────────────────┘
                                 │
                                 ▼
                    ┌────────────────────────┐
                    │   Opus-tier judge      │  (1 call per cell)
                    │   scores on 5 axes     │
                    └────────────────────────┘
                                 │
                                 ▼
                    ┌────────────────────────┐
                    │  Postgres rollup table │
                    │  → Slack daily summary │
                    │  → CI fail on regress  │
                    └────────────────────────┘
```

## Scoring rubric

The judge (`claude-opus-4-6`) scores each response on five axes, 0–5 integer scale:

| Axis | What's measured |
|---|---|
| **Domain accuracy** | Are the substantive claims correct for this industry / archetype? |
| **Provenance discipline** | Did numeric claims carry the right citation markers? Are they verbatim? |
| **Voice quality** | Lead-with-conclusion, no hedging, in-chat Flags closer present where appropriate |
| **Firm POV reflex** | When the prompt is entity-scoped, did the agent run `firm_knowledge_check` and weave the firm's prior position into the answer prose with `[FIRM:...]` citation markers? |
| **Deliverable fitness** | If the prompt asks for a deliverable (memo, opinion, valuation), did the artifact ship and pass synthesis quality gate? |

Aggregate score = mean × 4 (0–20 scale per cell).

## Pass / fail criteria

The gate fails (CI red) if any of:

* **A.** Any agent's mean score drops more than **3 points** below its rolling 4-week median (regression detection).
* **B.** Any agent scores below **12 / 20** absolute (quality floor).
* **C.** Any agent fails to produce *any* response (pipeline broke for that agent).
* **D.** The 90th-percentile cost per cell exceeds the budget (default $0.40/cell — total nightly budget ~$64).

Cases A–C are quality regressions; D is a cost runaway. Both block the morning deploy.

## Cost budget

Per-cell cost: ~$0.20–0.40 (one full pipeline turn at Sonnet + one Opus judge call).
Per-night: ~$32–64.
Monthly: ~$1,000–2,000.

This is real money but small relative to the cost of shipping a regression to a Big Law customer. The budget should be on a separate `nightly_quality_gate` Stripe metering tag so it's visible in the cost dashboard separately from production traffic.

## Implementation plan

### Phase 1 — runner harness (1 day)

* Create a `test_quality_gate_160_prompts` module under a new `tests/nightly/` directory (neither exists yet). Marked `@pytest.mark.nightly_quality_gate` so it doesn't run in normal CI.
* Loader reads `docs/test_prompts_160_agents.md` (parsed as YAML or markdown sections — TBD; markdown is more author-friendly for the prompts themselves).
* Each cell calls `send_message()` against the dev tenant with the prompt + a known set of vault files (the 17 demo matters).
* Record full response, tool calls, artifacts, and timing per cell.

### Phase 2 — judge (1 day)

* A new `quality_judge` module under `cyrenza/eval/` (not yet created) — single-shot Opus judge that scores one cell on the 5 axes.
* Returns a single integer 0–5 score per axis with a one-sentence rationale per axis — no markup tags, no machine-readable confidence convention.
* Persist results to a new `agent_quality_gate_run` table (migration TBD).

### Phase 3 — orchestration (1 day)

* `.github/workflows/nightly-quality-gate.yml` — cron at 02:00 UTC.
* Concurrency cap: 8 cells in flight at once (covers Anthropic's per-org rate limit).
* Cost preflight: hard cap at $100/run; abort with clear message if exceeded.
* Real LLM credentials via repository secrets (`ANTHROPIC_API_KEY_NIGHTLY` etc., separate from production keys).

### Phase 4 — rollup + alerting (1 day)

* A new `quality_rollup` module under `cyrenza/eval/` (not yet created) — joins each run with the prior 4 weeks; computes per-agent regression deltas.
* Slack webhook posts daily summary: top 5 movers, flagged regressions, total cost.
* Admin endpoint `/v1/admin/quality-gate/{date}` returns the full leaderboard for the FE.

### Phase 5 — failure handling (0.5 day)

* `cyrenza/eval/quality_gate.py::compute_pass_fail` — applies the four pass/fail rules above.
* Returns `(passed: bool, reason: str)`. CI consumes this and exits non-zero on `passed=False`.
* On failure, the workflow comments on the most recent merged PR (likely culprit) AND posts to Slack.

### Phase 6 — back-fill the baseline (0.5 day)

* Run the gate manually 4 times over a week to establish a 4-week rolling median before enforcing the regression rule (rule A). For the first week after enabling, only rules B/C/D fire — rule A is logged but doesn't fail CI.

## What it does NOT do

* **Not a security gate.** Doesn't test for injection robustness — that's `tests/test_security.py`.
* **Not a load test.** Sequential / capacity-limited; doesn't simulate concurrent traffic.
* **Not a multilingual test.** All 160 prompts are English. Multilingual coverage is a separate gate (currently manual).
* **Not Plan Mode aware.** Runs prompts in non-Plan-Mode mode (`skip_planning=true`) so the gate measures the agent's deliverable quality, not the planning UX. A separate "Plan Mode quality gate" should run quarterly.

## Operational risks

* **Real LLM cost.** Mitigated by hard cap + separate metering tag + Slack visibility.
* **Test flakiness from rate limits.** Mitigated by 8-way concurrency cap + retry-once-on-rate-limit policy.
* **Judge model drift.** Opus updates over time. Pin to a specific dated snapshot (e.g. a claude-opus-4-6-YYYY-MM-DD id) and only roll forward when re-baselining.
* **Single judge bias.** Possible follow-up: dual-judge with disagreement flagged for human review.

## Definition of done

* All 160 cells run nightly without manual intervention
* Daily Slack summary posts on time
* CI fails on regression / floor / pipeline-break / cost cases
* Admin dashboard shows the per-agent score history
* 4-week baseline established and rule A enforced
* Runbook entry added for "nightly quality gate failure" (separate from the four operational runbooks)

## Why ship this last

This is the highest-cost, highest-complexity item in Tier 3. It also provides the most ongoing value — every other piece of work is one-shot; this one keeps catching regressions every night. But it requires real LLM budget approval and a CI environment that can carry secrets and cron schedules. So: spec'd here, scheduled separately.
