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
      back-compat field, rename `test_phaseN_*` → `test_<subsystem>_*`,
      add `DEPRECATED` markers on any transitional code.
      (`ExecutionPlanRow` / `ExecutionPhaseLogRow` were dropped in
      Phase A via migration 080, 2026-05-15.)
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

### Phase G — Procedure Library (Harvey-parity catalog)

The competitive read: Harvey ships 500+ task-specific agents
(`Draft Markup of Underwriting Agreement`, `Extract Reimbursement Terms
from Payor Contract`, `Compare Final Working Capital against Target`).
Each is one button = one defined deliverable. Lawyers don't ask "do
M&A work" — they ask "draft me a markup of this NDA," and Harvey's
catalog is shaped exactly like that ask. Cyrenza ships broad capability
agents the user has to brief; the procurement comparison loses on the
agent-list page even when our engine is at parity.

The fix is content + presentation, not architecture. A Cyrenza workflow
already IS conceptually a Harvey narrow agent: broad agent + frozen
procedure + frozen output template + golden examples + house rules.
The `WorkflowRow` / `WorkflowRevisionRow` / `WorkflowRunRow` /
`WorkflowOutputEditRow` tables already exist; `routers/workflows.py`
already runs them. What's missing is (1) a pre-shipped library of
workflows curated to match Harvey's catalog surface, (2) a small YAML
schema extension so each workflow self-describes for cataloging, and
(3) FE-facing catalog endpoints that present the library as a
discoverable gallery.

This phase also unlocks three structural advantages Harvey can't match:
per-workflow edit-feedback learning (`WorkflowOutputEditRow` clusters
per workflow, not per agent — the procedure gets sharper per firm),
cross-vertical composition (a workflow can call `delegate_to_agent` to
loop in tax/IP/employment specialists mid-run), and firm-knowledge
grounding from run 1 (every workflow run pulls firm prior artifacts
into context via the existing ingest queue).

- [x] **G1 — Workflow YAML schema extension.** Add a `catalog` block
      to the workflow spec (`vertical`, `practice_area`,
      `deliverable_type`, `jurisdictions`, `required_inputs`,
      `sample_output_url`, `estimated_duration_seconds`,
      `description`); a `procedure` block (the procedure-specific
      overlay injected into the broad agent's system prompt at run
      time); and `is_catalog_entry: bool` so user-saved workflows
      and pre-shipped catalog workflows coexist in the same table.
      Migration adds the new columns to `workflow_revisions`. CI gate
      validates every catalog entry round-trips through the schema.
- [x] **G2 — Catalog endpoints (3, thin wrappers over existing
      runtime).** `GET /v1/catalog/procedures?vertical=&practice_area=
      &search=&jurisdiction=` returns paginated catalog entries
      filtered by the new metadata. `GET /v1/catalog/procedures/{id}`
      returns full detail + sample-output URL + required-inputs
      schema. `POST /v1/catalog/procedures/{id}/run` validates inputs
      against the schema and dispatches into the existing
      `/v1/workflows/{id}/run` handler. No new pipeline code.
- [x] **G3 — Wave 1 library (50 workflows, demo parity).**
      Shipped 2026-05-08 to exact target: 24 legal (m_and_a 7 ·
      capital_markets 4 · litigation 4 · employment 3 · compliance 2
      · governance 2 · real_estate 2), 16 finance (credit 2 ·
      deal_diligence 2 · equity_research 2 · audit_support 2 + 8
      single-procedure practice areas), 10 commercial_real_estate
      (underwriting 3 · acquisition_pipeline 2 · debt_placement 2 +
      3 single-procedure practice areas). Every YAML passes the G7
      Phase 1 quality lint. Golden inputs / outputs are deferred to
      G7 Phase 2 (weekly regeneration cron) — the YAMLs declare
      `sample_output_url: null` until the first run produces a real
      sample.
- [ ] **G4 — FE catalog gallery + run dialog.** Procedures Library
      page with vertical / practice-area / format / jurisdiction
      filters + search. Per-workflow card: name, deliverable type,
      estimated duration, sample-output preview, Run button. Run
      dialog auto-populates inputs from `required_inputs`; vault-file
      inputs pre-fill from auto-detected firm-knowledge matches when
      the workflow flags `auto_detect: true` on an input. Result page
      reuses the existing artifact viewer.
- [x] **G5 — Wave 2 library (100 more workflows, broad coverage).**
      Fill out all 8 verticals to "we have most things you ask for"
      level. Insurance 12, consulting 12, marketing 10, residential
      real estate 10, business operations 10. Plus second-layer legal
      and finance workflows that didn't make Wave 1. Authoring runs
      in parallel with G6/G7; this is a content backlog, not a
      blocking dependency.
- [x] **G6 — Per-workflow learning dashboard.** Surface
      `WorkflowOutputEditRow` clusters per workflow — top edit
      patterns, edit-rate trend, candidate prompt-override
      suggestions. The existing edit-clustering engine
      (`learning/edit_clustering.py`) already produces the data; this
      task wires it to a per-workflow view in the admin UI. The
      structural advantage over Harvey lives here: customers SEE
      their workflows getting sharper.
- [~] **G7 — Sample-output integrity CI.**
      Phase 1 (PR-time lint, [tests/test_catalog_quality_lint.py](tests/test_catalog_quality_lint.py))
      shipped 2026-05-08 — 9 substance + consistency + tool-resolution
      checks running on every PR. Phase 2 (weekly cron, regenerate
      samples against latest model + diff for drift) deferred until
      first catalog procedures have golden samples committed.

      Original spec: every catalog workflow's
      `sample_output_url` is regenerated weekly by a CI job against
      the latest model + prompt + template. Diff the fresh output
      against the committed sample on structural fields (sections,
      provenance count, word count band). Material drift fires a
      `catalog_sample_drift` issue and pins the workflow to a
      `needs_review` status until a human re-blesses the sample.
      Prevents the "demo lies on first use" failure mode.
- [x] **G8 — Authoring tool: conversation → candidate workflow.**
      Admin endpoint `POST /v1/admin/workflows/promote-from-message/
      {message_id}` that constructs a candidate catalog workflow
      from a successful conversation turn (procedure inferred from
      tool calls, output template inferred from artifact format,
      golden example pinned to that turn's input + output).
      Customer-success / domain-expert workflow: review candidate,
      tune YAML, ship. Cuts authoring time from ~2 hours to ~30
      minutes for in-the-wild procedures.
- [ ] **G9 — Wave 3 library (long-tail expansion, ongoing).** Target
      500+ workflows over 6-12 months via G8 authoring tool +
      curated submissions from customer-success team. Coverage
      tracking dashboard: which Harvey-listed agents do we have an
      equivalent for, which we don't, which we cover better. Drives
      content backlog priority by procurement-ask data, not by what's
      easy to write.

**Exit criteria — Wave 1 (G1-G4):** 50 catalog workflows shipped, FE
gallery live, every Wave 1 workflow produces a partner-quality
deliverable end-to-end on its golden input. The demo surface matches
Harvey's most-clicked legal procedures.

**Exit criteria — Wave 2 (G5-G7):** 150 total workflows across 8
verticals, per-workflow learning dashboard live, sample-output CI
green for two consecutive weeks. Catalog passes a "side-by-side with
Harvey" procurement comparison for top-50 asks per vertical.

**Exit criteria — Wave 3 (G8-G9):** 500+ catalog workflows, authoring
tool in active use by customer success, coverage dashboard tracks
parity gap to public Harvey agent list. Per-workflow learning loop
producing measurable edit-rate decline over time on top-20 most-run
workflows (Cyrenza-specific moat — the structural beat that Harvey
templates can't replicate).

## Definition of "production ready"

- Phase A exit criteria met.
- Phase B exit criteria met.
- Phase C1, C2, C3 met.
- Phase D1, D3, D6 met.
- Phase F cadence established (post-mortems on any incidents; at least
  one flag census run).

Phases D (remainder), E, and F continuous happen alongside production,
not before it.

**Phase G is post-production-ready.** It does not gate first-customer
shipment — the engine is at parity with Harvey's underlying capability
without it. G is the catalog / library investment that closes the
*surface-area* gap and turns Cyrenza's structural advantages
(per-workflow learning, cross-vertical composition, firm-knowledge
grounding) into FE-visible features. Sequence G1-G4 once Phase A is
exited and at least one vertical is at C-grade quality, so the catalog
is built on a kernel that already works.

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
| 2026-05-08 | **Phase G added** — Procedure Library (Harvey-parity catalog), 9 tasks across Waves 1-3. Closes the surface-area gap exposed by Harvey's 500+ task-specific agent library; built on existing workflow infrastructure, no engine changes required. |
| 2026-05-08 | **G1 + G2 shipped** — workflow YAML schema extension, migrations 071 + 072, three catalog endpoints (`GET /v1/catalog/procedures`, detail, run). Catalog-loader at startup, idempotent re-seed, dialect-aware admin bypass for cross-tenant platform reads. |
| 2026-05-08 | **G3 Wave 1 closed at exact 50/50 target** — 50 catalog procedures across 25 practice areas in legal (24), finance (16), commercial_real_estate (10). Every procedure passes the G7 Phase 1 quality lint. |
| 2026-05-08 | **G7 Phase 1 shipped** — PR-time catalog quality lint (`tests/test_catalog_quality_lint.py`): 9 substance + consistency + tool-resolution checks. G7 Phase 2 (weekly sample-output regeneration cron) deferred until golden samples exist. |
| 2026-05-08 | **G8 shipped** — `POST /v1/admin/workflows/promote-from-message/{message_id}` admin endpoint converts any successful chat turn into a candidate catalog workflow YAML. Inference layer drafts procedure from tool_calls, deliverable_type from artifact format, vertical from agent industry, required_inputs from message attachments. Returns YAML for human review + structured warnings. Tests: 21 (4 inference helpers + 17 endpoint behaviour). |
| 2026-05-08 | **Procedures + workflows API unified.** Earlier draft exposed `/v1/catalog/procedures*` as a parallel surface; user pushback ("they're the same thing") was correct. Collapsed into the existing `/v1/workflows` namespace with a `source: "platform"\|"user"` field on every entry. Same domain object, same database row, same run path; only difference is provenance. Catalog router deleted; `/v1/workflows` extended with `source` + catalog filters (`vertical`, `practice_area`, `deliverable_type`, `jurisdiction`, `search`); detail + run endpoints handle cross-tenant catalog reads with admin bypass; **new `POST /v1/workflows/{catalog_id}/fork`** clones a catalog procedure into the caller's workspace as an editable user workflow (the structural moat: per-firm forks learn separately from the global catalog). FE docs rewritten — single library page with `By Cyrenza` / `By your firm` tabs and the fork flow. Tests: 18 unified + 38 existing workflow + 8 RLS = 64 passing on the relevant slice. |
| 2026-05-08 | **G6 shipped** — `GET /v1/admin/workflows/{workflow_id}/learning` admin endpoint surfacing per-workflow learning data: total runs, total edits, edit rate, week-by-week trend, edit clusters by classification, trend direction (declining / stable / improving / insufficient_data). Works for both user-saved AND catalog workflows; for catalog workflows the report scopes to the caller's tenant (firm sees its own edit history). Powered by the existing edit-classifier in `learning/edit_clustering.py`. The structural moat over Harvey templates lives here: customers SEE their workflows getting sharper. Tests: 17 (10 pure aggregator + 7 endpoint behaviour). |
| 2026-05-08 | **G5 Wave 2 closed** — 60 new catalog procedures shipped across the 5 previously-unserved verticals + finance second-layer. Total catalog now 110 procedures across all 8 verticals × 48 practice areas. Distribution: legal 24 · finance 16 · consulting 15 · insurance 14 · residential_real_estate 11 · business 10 · commercial_real_estate 10 · marketing 10. Every YAML passes G7 Phase 1 quality lint. |
| 2026-05-08 | **Plan Mode shipped (Phase G).** Auto-detected conversation arc that pauses substantive deliverable work for clarification + structured plan + user approval before execution. No user-facing toggle — system enters the arc when the agent has `plan_mode_policy: always` (62 of 160 specialists), the workflow has `spec.plan_mode_policy: always` (107 of 200 catalog procedures), the workflow's `deliverable_type` is heavy under "auto" policy, OR the intent classifier predicts artifact synthesis. Two phases derived from conversation history: `planning` (read-only tool clamp + emit `## PROPOSED PLAN`, then stop) and `executing` (full toolkit, halt at every `## CHECKPOINT` heading). Escape hatches: `ChatRequest.skip_planning`, per-user `skip_planning_default` preference, `plan_mode_policy: never` pin. SSE protocol extended with `message_start.plan_mode` + `plan_phase` and `message_delta.awaiting_checkpoint_confirmation`. New helper module `cyrenza/pipeline/plan_mode.py`; no DB tables, no migration, single PR. Tests: 55 plan-mode + 147 regression = 202 passing. |
