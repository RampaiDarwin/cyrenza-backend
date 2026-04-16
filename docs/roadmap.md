# Cyrenza Roadmap

The agreed plan after the April 2026 audit + three reliability conversations.
Single source of truth for what we're building, why, and in what order.

## Context

Cyrenza is ambitious by design: 80 specialist agents across 8 industries,
artifact synthesis with reviewer + PROV citations, firm-knowledge moat,
watchers, eval harness, batch processing, connectors, and per-tenant
customization — on one FastAPI service with a single agentic loop.

The April 2026 audit found the kernel sound but the feedback loops
incomplete: excellent scaffolding, insufficient signal. Every mechanism
is built; few have the analytics and verification that make them prove
themselves.

This roadmap is the plan for finishing those loops **without cutting scope.**

## Guiding principles

* **Failure is the default state; reliability is what we engineer on top.**
* **Every dependency is optional.** The happy path works; the degraded
  path says which bit broke; the error path is rare and specific.
* **Ship default-on or don't ship.** A flag that nobody enables is
  dormant code; see [`CONTRIBUTING.md`](../CONTRIBUTING.md) "How We Ship"
  and [`scripts/check_no_dormant_flags.py`](../scripts/check_no_dormant_flags.py).
* **Docs describing current state are generated; docs describing rationale
  are hand-written.** Prose drift is a bug.
* **One vertical proves depth. Seven verticals prove breadth. Both matter;
  depth ships first.**

## Phases

### Phase A — Reliability spine (in progress)

Foundation for everything else. The fears this phase addresses are
*real* and *named*: stream cuts short, artifact missing, agent doesn't
use the right tool, unbounded LLM spend.

- [x] **A2 — Request-ID end-to-end trace.** `GET /v1/admin/debug/trace/{stream_id}`,
      `by-message/{id}`, `by-request/{id}`. Returns the full turn
      timeline (routing → messages → tool invocations → artifacts →
      usage events + cost rollup). Migration 031 adds `request_id` to
      `routing_decisions`. `message_start` SSE event now carries
      `request_id` so FE can surface it in bug reports. — Shipped in
      `cdefd79..`.
- [x] **A6 — Quality-beats on PR CI.** `tests/test_pipeline_beats.py`
      with the CLAUDE.md-referenced `test_cma_produces_artifact`
      bellwether, mocked at the provider boundary. Runs on every PR
      via `.github/workflows/ci.yml`. Full real-LLM beats run nightly
      via `nightly-quality-beats.yml`. — Shipped.
- [x] **A4 — PROV resolution validation.** Every
      `[PROV:chunk_id:source_file_id:page]` marker post-synthesis is
      verified against Weaviate (`chunk_id` exists, `source_id`
      matches). Failures surface as `major` review issues so the
      banner fires; per-marker `resolution_status` persisted via
      migration 032. Fails open on Weaviate outage. — Shipped.
- [x] **A5 — Per-tenant spend circuit breaker.** Daily USD cap per
      tenant via `TenantQuotaRow.daily_spend_usd_limit` + global
      default `settings.tenant_daily_spend_usd_default`. 80% → warn +
      metric. 100% → HTTP 402 pre-flight. Admin endpoints:
      `GET /admin/spend/daily` + `PATCH /admin/tenants/{id}/spend-limit`.
      Migration 033. — Shipped.
- [x] **A3 — Intent classifier + forced `tool_choice`.** Pre-turn
      Haiku classifier returns `{intent, required_tools,
      artifact_expected, confidence}`. Regex short-circuits chat acks
      (no LLM). Round-0 `tool_choice="any"` when `required_tools` is
      non-empty — kills "agent talked instead of acted." `tool_choice`
      plumbed through Anthropic / OpenAI / Google providers. Fails
      open. — Shipped.
- [x] **A1 — Stream accumulation + reconnect.** Every SSE event is
      also `XADD`ed to a Redis Stream keyed on `stream_id`. The SSE
      `id:` line is rewritten with the Redis Stream id so the client's
      `Last-Event-ID` on reconnect pivots on a single authoritative
      sequence. `GET /v1/chat/completions/{stream_id}/resume` replays
      events after `Last-Event-ID` when the stream completed, or
      attaches live via `XREAD BLOCK` when still in flight. Keys
      TTL at 1h (`sse_stream_ttl_seconds`), trimmed to 5000 events
      (`sse_stream_max_events`). Fails open on Redis outage — the
      live stream never breaks; only resume becomes unavailable for
      whatever came after the failure. `X-Stream-ID` response header
      surfaces the id the client uses to resume. — Shipped.

**Exit criteria:** stream drops recoverable; artifact-intent always
produces artifact; PROV citations verifiable; per-tenant cost bounded;
CI answers "does Cyrenza basically work?" on every merge.

### Phase B — Observability closure

Turn raw data into analytics. Every system already writes audit rows;
none have dashboards yet.

- [ ] **B1 — Failure-rate dashboard.** Per-agent, per-tool, per-tenant.
      Goal: < 1% failure rate everywhere.
- [ ] **B2 — Per-tenant cost rollup.** Real dashboard showing LLM $ by
      model, artifact count, tool invocation count.
- [ ] **B3 — Agent behavior drift detection.** Statistical drift alerts
      on tool-call mix, visible-to-thinking ratio, retry rate.
- [ ] **B4 — Watcher self-audit.** Per-tenant firing-rate reports;
      prevents alert fatigue.
- [ ] **B5 — Replay corpus + chaos CI.** 50 real requests recorded;
      smoke subset on PR, full corpus nightly. Weekly chaos tests.

**Exit criteria:** one dashboard answers "are tenants happy, agents
working, tools failing, costs bounded."

### Phase C — Content depth on reference vertical

You said we stay ambitious across 8 verticals. We still need ONE
vertical that demonstrably works at unquestionable quality — the
reference point for demos, first customer, eval signal.

- [ ] **C1 — Commit reference vertical.** Write the decision down in
      this doc. Recommendation: residential real estate (CMA bellwether
      already in place) or legal (Harvey-shaped market).
- [ ] **C2 — 50-prompt eval datasets on all 10 reference-vertical
      agents.** Real domain prompts. Content work, not engineering.
- [ ] **C3 — Smoke coverage across remaining 70 agents.** 5 prompts
      each. Asserts agent responds, tools called, artifact types
      correct, PROV resolves. Smoke-tier only.
- [ ] **C4 — One-artifact-per-type nightly smoke test.** All 115
      artifact types generate successfully with synthetic findings.
      Catches rendering cliffs before users do.
- [ ] **C5 — Agent differentiation audit.** Pairwise similarity of YAMLs
      within each vertical. Flag >90% duplicates.

**Exit criteria:** reference vertical at < 5% failure rate with eval
evidence; other verticals at smoke-test quality with documented gaps.

### Phase D — Structural cleanup

Compound-if-ignored debt. Do alongside A/B/C, not before.

- [ ] **D1 — Split `pipeline/stream.py`** (2,000+ LOC) into
      `context_builder.py`, `turn_finalizer.py`, keep core loop in
      `stream.py`.
- [ ] **D2 — Per-industry reviewer prompt overlays.** Unlocks real
      quality gains in reviewer verdicts.
- [ ] **D3 — Weaviate tenant-isolation hard assertion.** Runtime guard
      + test class asserting every `VectorStore.search()` carries a
      `tenant_id` filter.
- [ ] **D4 — Model-tier discipline lint.** Model-ID strings may only
      appear in `llm/registry.py`.
- [ ] **D5 — Clean known debt.** Delete `memory_correction_detection`
      back-compat field, drop `ExecutionPlanRow`/`ExecutionPhaseLogRow`
      via migration 032, rename `test_phaseN_*` → `test_<subsystem>_*`,
      add `DEPRECATED` markers on any transitional code.
- [ ] **D6 — Docs-match-code CI gate.** `tests/test_docs_match_code.py`
      fails on references to flags/modules that don't exist.

### Phase E — Activate feedback loops

Unlocks when real users arrive. **Do not build speculatively.**

- [ ] **E1 — Firm-knowledge boost A/B.** Tune the 1.25x with data.
- [ ] **E2 — PROV in streaming text.** Extend citation rendering from
      artifacts to chat.
- [ ] **E3 — Correction detector meets real data.** Review first 100
      `user_correction` memories, tune classifier.
- [ ] **E4 — Tranche 8 Loop B gets real edit clusters** → real
      override candidates → admin approval traffic.
- [ ] **E5 — Eval harness runs against reference-vertical datasets.**
      Weekly judge scores wire into B1 dashboard.

### Phase F — Engineering habits (continuous)

Not a phase you finish. A cadence you hold.

- [ ] **F1 — Blameless post-mortems** on every production failure in
      `docs/postmortems/`.
- [ ] **F2 — Every PR documents its failure mode.** Template field:
      "What happens when this fails? Who notices? What does the user
      see?" Empty → no merge.
- [ ] **F3 — Monthly flag census.** Every `bool=False` flag reviewed
      for tenant enablement + deletion candidacy.
- [ ] **F4 — Docs-match-code enforcement in CI** (built in D6).
- [ ] **F5 — Per-tranche retrospective** asking: what did we ship,
      what dormant code did we introduce?

## Definition of "production ready"

- Phase A exit criteria met.
- Phase B exit criteria met.
- Phase C1, C2, C3 met.
- Phase D1, D3, D6 met.
- Phase F cadence established (post-mortems on any incidents; at least
  one flag census run).

Phases D (remainder), E, and F continuous happen alongside production,
not before it.

**You do not need all 80 agents at reference-vertical quality to ship.**
You need: one vertical at reference quality, the rest at smoke-test
quality, the reliability and observability spine in place, and the
habits that prevent regression.

## Status log

| Date       | Event                                                         |
| ---------- | ------------------------------------------------------------- |
| 2026-04-16 | Initial commit (`cdefd79`) + GitHub repo created.             |
| 2026-04-16 | Phase 6 dormant learning pipeline deleted (~2,370 LOC).       |
| 2026-04-16 | Doc sync across 9 files; phases.md rewritten.                 |
| 2026-04-16 | **A2 shipped** — trace endpoints + migration 031 + tests.     |
| 2026-04-16 | **A6 shipped** — pipeline beats on PR CI + nightly workflow.  |
| 2026-04-16 | **A4 shipped** — PROV resolution validation + migration 032.  |
| 2026-04-16 | **A5 shipped** — daily-spend circuit breaker + migration 033. |
| 2026-04-16 | **A3 shipped** — intent classifier + `tool_choice` plumbing.  |
| 2026-04-16 | **A1 shipped** — SSE accumulation + Last-Event-ID resume.     |
