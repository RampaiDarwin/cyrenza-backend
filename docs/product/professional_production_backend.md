# Cyrenza Professional Production Backend

**Status:** Backend capability baseline. Its assumption that every professional
deliverable is Deal-bound is under correction. See
[`Cyrenza Product Truth Audit`](../research/cyrenza_product_truth_audit_2026-08-21.md).

## Product consequence of the company thesis

Cyrenza remains one product with four user-facing cores: Home, Deals, Vault,
and Firm Intelligence. The professional-production thesis does not create a
fifth core and does not expose backend operations as customer-facing bloat.

It changes the standard a Deal must meet.

Cyrenza is no longer satisfied when it has generated an XLSX, DOCX, or PDF.
The backend must prove which evidence produced the work, which institutional
rules were applied, what material defects were found, how much professional
review was required, which exact version was accepted, and what happened to
the Property after the transaction decision.

The production path is now:

```text
Evidence
→ governed Deal state
→ deterministic CRE Analysis
→ versioned professional deliverable
→ source / structure / calculation / policy evaluation
→ material exceptions and professional corrections
→ measured human review
→ accepted version and responsibility manifest
→ institutional Decision
→ persistent Property performance
→ surveillance
→ linked asset-review / refinance / workout Deal when required
→ actual-versus-underwritten learning
```

## Professional deliverables

A `DealProductionDeliverable` records the bounded work requested, its scope,
exclusions, responsibility boundary, source cut-off, responsible owner, and
acceptance requirements.

Every `ProductionDeliverableVersion` is pinned to:

- a backend-captured Deal evidence snapshot;
- exact canonical Vault file versions and content hashes;
- the output artifact and native Deal-object context;
- the Firm Policy versions applied;
- immutable version metadata.

Analysis runs and Decision packages now retain direct links to their
production deliverable and version. A Property surveillance review creates a
professional deliverable automatically.

## Evaluation and materiality

The supported evaluation layers are:

- `source_integrity`
- `cre_structure`
- `calculation_integrity`
- `policy_compliance`
- `professional_judgment`
- `deliverable_consistency`

Findings use one controlled severity system:

- `T0`: presentation-only; no substantive effect;
- `T1`: immaterial factual or formatting defect;
- `T2`: professional-quality defect requiring rework but not expected to move
  the decision;
- `T3`: economically material or decision-moving defect;
- `T4`: authority, compliance, source-integrity, or fundamental calculation
  failure that makes delivery unacceptable.

Unresolved T3/T4 findings block acceptance. An ordinary exception cannot
override them. Every finding can preserve its affected native object, evidence,
economic effect, detection point, escape status, root cause, and deterministic
prevention candidate.

Production exceptions use the company constitution's three responsibility
routes:

- `system_production`: the product must recover, re-run, or fail explicitly;
  a customer cannot manually mark it resolved;
- `client_evidence`: the customer supplies, corrects, confirms, replaces, or
  withdraws the affected source evidence; and
- `professional_judgment`: the customer's authorized professional decides the
  reserved question and the system records the consequence.

Customer approval cannot override failed OCR, provenance, type, coverage, or
deterministic row validation. Corrected evidence must pass the same admission
controls before it can enter Analysis.

## Customer professional review and HRCAD

Human review sessions preserve the client's active—not merely elapsed—review
time, reviewer role, review layer, result, and escalation. Workspace rate cards
are snapshotted onto the review session so historic customer-review cost
calculations remain reproducible.

Cyrenza system evaluation is automated and is not recorded as human review.
Internal CRE experts work on methods, evidence contracts, evaluation corpora,
and product quality; they do not review, approve, clear exceptions for, or
manually rescue client assignments. Manual system-production intervention is
measured separately from customer professional review and must not be disguised
as automated work.

The backend reports:

- customer review minutes;
- customer role-cost totals by currency;
- senior escalations;
- finding counts and T3/T4 escapes.

Every deliverable also declares its evidence class: `controlled_proof`,
`pilot_evidence`, or `client_evidence`, and whether it was run as a controlled
fixture, blind evaluation, retrospective evaluation, or live assignment.
Controlled proof is excluded from empirical production claims. The workspace
production-readiness report aggregates only pilot and client evidence and
reports sample size, first-pass acceptance, rework, turnaround, review burden,
HRCAD, manual-production intervention, material escapes, and explicitly
recorded customer delegation behavior. Missing measurement remains visible as
coverage; it is never treated as zero.

These are internal production metrics. Normal CRE users should see only the
professional readiness, material exceptions, accepted version, responsibility
scope, and next required action.

## Firm Policy

Firm Intelligence remains the user-facing home of reusable institutional
judgment. Firm Policy is its executable counterpart.

Policy is:

- named and versioned;
- effective-dated;
- scoped by Deal type, asset class, country, region, city, and transaction
  size;
- immutable after activation;
- interpreted by a safe deterministic rule engine, never arbitrary customer
  code and never an LLM policy conclusion.

Supported rules cover required evidence, thresholds, required scenarios,
prohibited conditions, escalation triggers, and required approvals.

Each Analysis run is automatically evaluated against applicable policy before
professional approval. Each Decision is re-evaluated against current package
and approval state before finalization. A failed rule blocks the relevant gate.
A permitted exception requires an explicit request and a separate authorized
approval, and remains visible in every later evaluation.

Activating a Firm Policy version creates an evidence-linked Firm Intelligence
criteria record. Firm Intelligence therefore remains an institutional memory,
while the Deal receives deterministic policy results.

## Persistent Property performance

Original Deal underwriting remains immutable. Actual performance accumulates
on the enduring Property as effective reporting periods containing:

- actual, budget, business-plan, and underwriting-comparable metrics;
- operating-statement state;
- rent-roll summary;
- debt, valuation, and capital-expenditure snapshots;
- canonical evidence links;
- independent approval.

Properties also retain effective-dated covenant definitions, covenant test
results, material asset events, and business-plan milestones.

## Surveillance and lifecycle Deals

Surveillance is governed recurring professional production, not a reminder or
alert engine.

For an approved Property reporting period, Cyrenza:

1. tests effective debt covenants;
2. compares actual performance with original approved underwriting, budget,
   and business plan;
3. identifies adverse material variances;
4. produces a source-linked surveillance deliverable;
5. determines whether re-underwriting is required;
6. can create a linked `asset_review`, `refinance`, or `workout` Deal.

The original acquisition or financing Deal is never rewritten. A typed
lifecycle link connects the original Deal, surveillance review, and new Deal.

## Frontend implication

The frontend should not expose this domain as a new workflow builder or a
dense operations console.

Inside Deals it should consume backend readiness and capability state:

- Analysis shows the exact policy status and produced/accepted model version.
- Decision shows the exact package version, material conditions, policy state,
  and acceptance.
- Deal Room can show material production findings where they affect evidence
  or Tabular work.
- a closed Property context can show current performance, covenant state,
  surveillance conclusions, and linked lifecycle Deals.

Firm Intelligence shows firm standards and learned precedent. Vault remains
the canonical evidence system. Home can invoke these actions without becoming
their source of truth.

## API domains

The typed OpenAPI surface includes:

- `/deals/{deal_id}/production-deliverables/...`
- `/production/contract`
- `/workspaces/{workspace_id}/production-cost-rates`
- `/workspaces/{workspace_id}/production-readiness`
- `/workspaces/{workspace_id}/firm-policy-sets/...`
- `/deals/{deal_id}/policy-evaluations/...`
- `/properties/{property_id}/performance-periods/...`
- `/properties/{property_id}/covenants/...`
- `/properties/{property_id}/asset-events`
- `/properties/{property_id}/business-plan-milestones/...`
- `/properties/{property_id}/surveillance-reviews/...`

All new tenant-owned tables are included in PostgreSQL row-level security and
the clean Alembic baseline through shared SQLAlchemy metadata.
