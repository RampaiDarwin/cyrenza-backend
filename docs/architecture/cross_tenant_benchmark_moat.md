# Moat #3 — Cross-Tenant CRE Benchmark Network (design brief)

**Status:** DESIGN — *not built.* Code is gated on the privacy model below being
firmed + a tenant-consent surface existing. The substrate (per-deliverable
figure registers, `ArtifactRow.metadata_['figure_register']`) is already
persisted by moat #1, so the build is unblocked the moment this design lands.

## The moat
Data network effects. The more CRE deals the network verifies, the better the
shared benchmark set — cap rates, NOI/sqm, WALT, DSCR, occupancy, by
**asset class × market × period**. A benchmark only Cyrenza can offer (built
from *verified, tied-out* figures, not scraped listings), it travels globally,
and it compounds with every tenant and every deal. That is the classic
network-effect moat Cadastral/Legora can't match without the same accumulated,
verified corpus. Distinct from moat #4 (within-tenant firm-knowledge
compounding): **#3 is cross-tenant.** That is its power and its danger.

## The hard constraint (why this is design-gated, not a build-now)
#3 reaches **across the tenant-isolation boundary** — RLS + ethical walls are
the platform's core security guarantee. A careless aggregation isn't a bug, it's
a cross-tenant data leak. **The privacy/security model IS the design**; code
without it is unacceptable. This is the one moat where "move fast" is wrong.

## Privacy model — the non-negotiables
1. **Aggregate-only, never raw.** A benchmark cell is a statistic
   (median/percentile/count) over many deals — never a value attributable to a
   tenant or a deal.
2. **k-anonymity.** A cell publishes only if it draws from **≥ K distinct deals
   across ≥ M distinct tenants** (start K=10, M=5). Below threshold → the cell
   is suppressed entirely. No small-n leakage.
3. **Explicit opt-in.** A tenant contributes only with `benchmark_contribution_opt_in = true`
   (default **false**) plus a ToS acknowledgment. Opted-out tenants' figures
   never enter aggregation.
4. **Wall-respecting.** Any deal under an MNPI / ethical wall, or flagged
   confidential, is excluded from aggregation regardless of consent.
5. **No identity on output.** Published cells carry only the cell key
   (figure × asset_class × market × period) + the statistic + the
   contributing-deal/tenant counts. No `tenant_id`, no `deal_id`, no source.

## The controlled cross-tenant path
- A dedicated, **audited aggregation job** (scheduler) — NOT the fail-open
  `try/except` the inline gates use. It runs under an explicit, logged
  cross-tenant service scope (a service role, not a tenant session), reads ONLY
  opted-in + non-wall figure registers, computes cells, applies k-anonymity
  suppression, and writes the benchmark store.
- This job is the **only** sanctioned RLS-bypass for benchmarks; everything else
  stays tenant-scoped. Every run is audit-logged (cells, counts, suppressions).

## Safe v1 scope
- **Inputs:** the persisted `figure_register` canon figures (cap_rate, noi,
  occupancy, walt, …), tagged with **asset class + market + period** — Phase 1
  of the build is capturing those dims on the register (extend
  `extract_figure_register`, or derive from the deal entity + the deliverable).
- **Cells:** `(figure × asset_class × market × period) → {p25, p50, p75,
  n_deals, n_tenants}`, published only when `n_deals ≥ K and n_tenants ≥ M`.
- **Surface:** a benchmark lookup the valuation/underwriting agents can cite —
  *"your 5.2% going-in cap sits at the network p60 for Cape Town industrial,
  Q2"* — emitted as a new aggregate source marker (`[BENCH:...]`) routed through
  the existing `MARKER_REGISTRY`, so the benchmark is itself cited and the
  figure is contextualised against the network.
- **Consent:** a tenant setting (`benchmark_contribution_opt_in`, default false)
  + admin surface; the aggregation reads opted-in tenants only.

## Build phases (each gated on the prior; tests at every step)
1. Capture asset class / market / period on the figure register (within-tenant,
   safe — a clean prerequisite that can start independently of the rest).
2. Tenant consent setting + admin/ToS surface (default off).
3. The audited aggregation job — k-anonymity suppression + wall-filter +
   opted-in-only, under a logged service scope.
4. The benchmark store + read API.
5. The agent surface — the `[BENCH:...]` marker / a benchmark tool.
6. Audit + tests: **k-anonymity suppression, wall-exclusion, and
   opt-out-exclusion are the gating tests** — each must prove no leakage.

## Hard NOs
- No raw cross-tenant figure reads outside the audited job.
- No cell below the k-anonymity thresholds.
- No tenant/deal identity on a published benchmark.
- No aggregation of wall-protected or opted-out data.
- Not the fail-open pattern — this path is deliberate, scoped, and audited.

## Sequencing rationale
Moats #1 (connected spine) and #2 (regression corpus) shipped now because they
are self-contained, fail-open, and carry no cross-tenant blast radius. #3 is the
highest-value but highest-blast-radius moat, so it earns a deliberate design +
a privacy review *before* code. The substrate is already in place (figure
registers), so the build starts the moment this design is firmed and Phase 1
(dim capture) + Phase 2 (consent) are wired.
