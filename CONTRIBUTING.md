# Contributing to Cyrenza

This document encodes the shipping rules that keep the codebase
honest. It exists because we spent three months shipping features
behind flags that nobody ever turned on — ~5,800 LOC of orchestration
code with zero production traffic, a reviewer agent that never
reviewed, a firm-knowledge loop that never indexed, three prompt
formats the synthesizer could emit depending on settings nobody
touched. That era ended with the "Delete the Dormant" programme in
April 2026. These rules are the tripwire that stops it coming back.

If you're tempted to argue with any rule below, read
[`docs/product/phases.md`](docs/product/phases.md) for what the
dormant-flag graveyard actually looked like. Then come back.

---

## BREADTH FREEZE (2026-06-08 — remediation in progress)

The 2026-06-08 honest audit (`docs/CYRENZA_HONEST_AUDIT.md`) found the
codebase is breadth-first, depth-never: 160 agents, 31 routers, 12
connectors, and many subsystems — almost none proven against real
infrastructure, validated by tests that mock the LLM and use SQLite. We
are fixing that by proving ONE vertical slice end-to-end on real infra,
then re-expanding only what is proven.

**Until the Phase 2 gate passes** (a finance credit-memo slice runs
signup → login → agent → artifact → persist → reload on real Postgres +
Redis + a real model, encoded in a real-infra test):

- **No new agents, document types, connectors, tools, or subsystems.**
- The 160 agents in `cyrenza/agents/definitions/` are **UNPROVEN** until
  their vertical is validated against real infra. Do not treat existing
  breadth as done.
- In-scope only: security fixes, the provider abstraction, the
  SPOF/persistence fixes, the test-harness work, and the proven-slice
  work itself.

Lifting the freeze is a deliberate, per-vertical decision tied to a
passing real-infra test — never a default.

---

## How we ship

### 1. New features land default-on.

If a feature isn't ready to default on, it isn't ready to merge. The
"ship behind a flag, wait for a go-decision, soak, then enable"
pattern is the thing we are actively trying to eliminate.

Concretely: if your PR adds a new `some_feature_enabled: bool = False`
to `cyrenza/config.py`, `tests/test_no_dormant_flags.py` will fail
until you either:

* Flip the default to `True` and delete the gating `if settings.foo:`
  branch, or
* Delete the flag and the feature entirely, or
* Add the flag to the `_ALLOWLIST` in
  `scripts/check_no_dormant_flags.py` with a **category** and a real
  one-sentence reason. Reviewers will push back on hollow reasons.

The only categories that legitimately ship `False`:

* **`kill_switch`** — the feature runs unconditionally at the call
  site; this flag is a rollback fire alarm, not a gate.
* **`env_dependency`** — requires external credentials / services
  that dev environments legitimately lack (SMTP for email, etc.).
* **`cost_gate`** — turning it on incurs per-call money; tenants
  opt in via admin settings.
* **`env_control`** — dev-vs-prod behaviour control, not a feature.

"I want to roll it out carefully" is not a category. That's what
feature flags pretend to be; in practice what happens is nobody
remembers to turn them on. The evidence is the graveyard.

### 2. New code path added → old code path deleted in the same PR.

"Back-compat" is a sunset date committed in the same PR. The sunset
date is ≤ 7 days in the future. After that date, CI fails until the
legacy path is gone. Use the `# TRANCHE-N-SUNSET:` marker convention;
`scripts/scaffolding_sunset.py` enforces it.

Concretely: if you add `new_citation_format`, you delete
`legacy_citation_format` in the same diff. If the two have to coexist
during a data migration, the migration ships in the same PR and the
sunset date is the day the migration completes.

"We'll clean it up later" is how `[source: ...]` stayed in the
synthesis prompt for six months after `[PROV:...]` was the only
format emitted. Later never comes. Delete now.

### 3. Feature flags are kill switches, not gates.

When you write `if settings.foo_enabled:`, stop and ask: is this a
rollback switch (feature runs, flag is the fire alarm) or a "ship
but don't run" gate (feature only runs when someone flips a thing
nobody will flip)?

If it's the second, you have two choices:

* Make the feature run unconditionally and keep the flag as a
  rollback-only kill switch (category: `kill_switch`).
* Don't ship it yet.

Per-tenant feature gates in `tenant_quotas` / `tenant_settings` are
the same anti-pattern wearing a data-model costume. A per-tenant
column is only legitimate when it encodes a real per-tenant
configuration (data residency, SSO provider, retention days, billing
tier). It is NOT legitimate when it encodes "this feature is off by
default and tenants opt in by asking their account manager" — that's
just a flag in a different coat.

### 4. No tranches. No batches. No programmes.

One thing per week, default on, measured.

A "tranche" is a batch of work. Batching invites:

* Flag-gating ("we'll enable it when the tranche is stable")
* Soak periods ("let's not ship until we've soaked 72h")
* Go-decisions that never happen
* Dormant code accumulating between tranches

The replacement: each week, pick the single most valuable thing we
can ship default-on to users. Build it. Delete the thing it
replaces. Ship. Measure. Next week, next thing.

The backlog (formerly "Tranche 11", "Tranche 12", etc.) is now a
list of candidates we pull from, not a roadmap committing us to
batches. See `docs/product/phases.md` for current state.

---

## Verification before merge

Every PR must pass:

* `pytest` — including `tests/test_no_dormant_flags.py` (CI gate for
  this file's rules).
* `python scripts/scaffolding_sunset.py --check` — legacy markers
  past their sunset date fail the build.
* `python scripts/check_no_dormant_flags.py` — the rule encoded here,
  checked directly.
* `python tools/openapi_contract_check.py` — API surface changes
  require a doc update in the same PR.
* `python tools/regen_tool_guidance.py --check` — agent tool guidance
  stays in sync.

If you find yourself wanting to skip a check "just this once," stop
and ask whether the check is wrong or whether your PR is. The checks
were added because their absence caused real problems.

---

## Schema migrations

Additive only. Destructive changes (drop column, drop table) require
a dedicated cleanup migration AFTER a full production soak with the
column unused. Numbering is sequential.

Downgrade path is mandatory. Every migration must round-trip:

```bash
alembic upgrade head
alembic downgrade -1
alembic upgrade head
```

If the round-trip is destructive-on-data, document the restore-from-
backup procedure in the migration's docstring.

---

## Tests

Every PR ships:

* Unit tests for new helpers (≥ 90% line coverage).
* Integration tests for the feature end-to-end.
* A regression test that pins the contract — so the NEXT person
  doesn't quietly break it.

"Tests follow in a follow-up PR" is not acceptable. The follow-up
never comes; the codebase learns that tests are optional.

---

## Observability

Every new code path ships with:

* A Prometheus metric that answers "is this code running, and what's
  its outcome distribution?"
* A structured log event at the decision point (`logger.info(...)`
  with `event=` + keyed context).
* A dashboard query and an alert rule if the path is critical.

No shipping "dark" code. If we can't see it, we can't own it.

---

## Files and modules

One file per capability, not one per concern. Files under 100 LOC
usually inline into their nearest logical neighbour. The
`routing_sanitizer.py` / `routing_hints.py` / `routing_health.py`
split was wrong — three files that only the router imported, all
coordinating the same "is routing healthy and what context does it
have" concern. They are now one file: `routing_pre_and_post.py`.

But: don't merge files just to merge them. `tool_audit.py` and
`artifact_integrity.py` are both in `cyrenza/tools/`; they both have
"compliance" in their purpose; they are NOT the same concern
(DB-audit-row-writer vs post-render-byte-check). Leave them apart.

Rule of thumb: **if two modules only import from each other and from
one common parent, they're probably one module.** If they're imported
independently from different call sites, they're probably two.

---

## The principle behind all of this

The codebase should be, at every commit, a literal description of
what the running system does. Not what we hope it will do someday;
not what we want to preserve the option of doing. Code on `main` is
code that runs, today, for real users, unconditionally.

If that sentence feels restrictive, compare it to the alternative:
three months of engineering work that produced a default-config
production tenant where nothing measurably changed. The rules above
cost a few lines of boilerplate per PR. That cost is trivially
smaller than the cost of shipping ghost features.

---

*Last updated: 2026-04-16 (end of "Delete the Dormant" programme).*
