# Cyrenza CRE Operating Model

**Status:** Superseded implementation baseline — do not use as the current
product build instruction. See
[`Cyrenza Product Truth Audit`](../research/cyrenza_product_truth_audit_2026-08-21.md).
It also does not define the company category or external claims; those are
controlled by
[`Cyrenza Company Decisions`](../strategy/cyrenza_company_decisions_2026-08-24.md).
**Audience:** Product, design, frontend, backend, data, and CRE specialists
**Scope:** How Cyrenza understands and executes commercial real estate work

## 1. Definition

This superseded baseline described the product as an AI-powered operating
platform through which commercial real estate firms intake, analyse, diligence,
underwrite, decide, close, and learn from property transactions.

It is not a generic project manager, document chatbot, data room, CRM with
property fields, AI workspace, or browser replacement for Excel.

The product must feel as if it already understands rent rolls, T-12s, lease
amendments, recovery structures, DSCR covenants, title exceptions,
environmental findings, exit cap rates, approval conditions, and the other
objects and judgments used in professional CRE work. Customers must not have
to configure that domain understanding before Cyrenza becomes useful.

The governing design rule is:

> The interface is simple because the CRE model underneath it is deep.

## 2. Four Product Cores

| Core | CRE responsibility |
|---|---|
| Home | Start, direct, and continue CRE work with Cyrenza |
| Deals | Execute and govern a property transaction or financing request |
| Vault | Preserve, classify, version, and verify source evidence |
| Firm Intelligence | Retain the firm's approved judgment, precedent, and outcomes |

These are presentation boundaries over one platform, not independent
products. Home can initiate work in the other cores, but it cannot create a
second copy of Deal, Vault, or Firm Intelligence state.

## 3. The Deal Is an Economic and Evidential Record

A Deal is not a project with a name, owner, tasks, files, and status. It is a
transaction involving:

- a property or portfolio;
- transaction type and counterparties;
- price, financing request, and capital structure;
- source evidence and effective dates;
- leases, tenants, and operating history;
- underwriting assumptions and calculations;
- legal, physical, financial, and market diligence;
- critical dates, conditions, and approvals;
- a final human decision; and
- actual post-decision performance.

The platform must distinguish a property from a Deal. One property can have an
acquisition, subsequent asset reviews, refinancings, and a disposition over
time. The property is the enduring physical asset. Each Deal is a particular
transaction or decision concerning it.

This distinction preserves original assumptions, refinancing history, capital
decisions, disposition results, and the complete investment lifecycle. Firm
Intelligence depends on it.

## 4. One Transaction Spine

Every Deal follows the same durable spine:

```text
intake
  -> source evidence
  -> structured CRE data
  -> reconciliation and diligence
  -> deterministic underwriting
  -> decision package
  -> approval record
  -> actual outcome
  -> firm precedent
```

Deal types use the same spine but different schemas, calculations, checks, and
outputs.

| Deal type | Evidence and review | Underwriting | Decision output |
|---|---|---|---|
| Acquisition | OM, rent roll, T-12, leases, diligence | Price, NOI, cap rate, returns, leverage, scenarios | IC memo |
| Refinance | Existing debt, property performance, covenants, lender requests | Debt sizing, DSCR, LTV, debt yield, proceeds | Refinance approval |
| Debt placement | Borrower package, collateral, leases, financials | Binding constraint, pricing, amortisation, covenants | Credit or lender package |
| Development | Land, zoning, plans, budget, programme, pre-leasing | Cost-to-complete, yield on cost, draws, lease-up | Development approval |
| Disposition | Sale materials, buyer diligence, bids | Pricing, net proceeds, taxes, debt repayment | Sale recommendation |
| Asset review | Budget, actuals, leasing, capex, business plan | Hold/sell/refinance, forecasts, return-to-date | Asset strategy decision |

Do not create six disconnected products. Extend the common transaction spine
with typed CRE services.

## 5. Asset-Class Intelligence

The same Deal workspace adapts its underlying review tables and metrics to the
asset class.

- Office, retail, industrial, logistics, and mixed-use: suites, tenants,
  current-effective leases, rent schedules, recoveries, options, expiry,
  rollover, vacancy, arrears, and concentration.
- Multifamily: units, unit mix, in-place and market rent, loss-to-lease,
  occupancy, concessions, bad debt, renewals, and collections.
- Hospitality: keys, room mix, occupancy, ADR, RevPAR, departmental and
  undistributed expenses, franchise terms, and management agreements.
- Self-storage: unit mix, physical and economic occupancy, in-place versus
  street rates, concessions, delinquency, and customer concentration.
- Development and land: programme, buildable area, zoning, entitlements,
  construction budget, contingency, draw schedule, absorption or lease-up,
  and cost-to-complete.
- Data centres: contracted and available capacity, power agreements,
  customer contracts, utilisation, and operating metrics.

Asset-class depth belongs in typed data and deterministic services. It must not
produce more top-level application areas.

## 6. Source and Lease Intelligence

The original source remains immutable. Every derived field is versioned and
linked to the exact supporting document, page, table, row, or cell.

Lease intelligence must represent the base lease and amendment chain and
produce a current-effective position. It includes commencement, rent
commencement, expiry, break dates, rent schedules, escalations, recoveries,
options, renewal and termination rights, expansion and contraction rights,
exclusivity, co-tenancy, use restrictions, guarantees, deposits, concessions,
assignment and subletting, restoration obligations, and critical notice dates.

Current-effective lease terms are reconciled against the rent roll. Material
differences become reviewable variances and, when appropriate, diligence
issues. Cyrenza does not flatten uncertainty into a single unsupported answer.

## 7. Property Financial Intelligence

Cyrenza must transform reported property performance into a reviewed economic
view:

```text
reported revenue
  - vacancy and credit loss
  + recoveries and other income
  - operating expenses
  +/- normalisation adjustments
  = rebuilt NOI
```

The system distinguishes actual, budget, and pro forma values; recurring and
non-recurring items; capex and opex; owner-specific costs; source facts; user
and firm assumptions; normalisation adjustments; and deterministic
calculations.

Every material adjustment exposes its original value, reviewed value, reason,
evidence, financial effect, reviewer, and approval state. A reviewer must be
able to obtain a precise bridge from reported to rebuilt NOI.

## 8. Deterministic Underwriting

Cyrenza uses a shared deterministic financial foundation with Deal-specific
models.

- Acquisition: going-in cap rate, stabilised yield, levered and unlevered
  returns, equity multiple, exit assumptions, sources and uses, debt sizing,
  and sensitivities.
- Credit and refinance: LTV, DSCR, debt yield, amortisation, interest coverage,
  covenant compliance, balloon exposure, refinance risk, and the binding debt
  constraint.
- Development: total development cost, cost per area/unit/key, yield on cost,
  development spread, draws, interest during construction, cost-to-complete,
  contingency, lease-up, stabilisation, and development IRR.
- Disposition: gross price, unitised pricing, exit cap rate, selling costs,
  debt repayment, net proceeds, realised returns, and underwriting-to-outcome
  variance.

Agents coordinate inputs, explain changes, compare evidence and precedent, and
prepare work products. They are not the source of truth for calculations.

## 9. CRE Diligence and Decision Discipline

A diligence issue is not a generic task. It contains a CRE category, severity,
transaction impact, financial impact, evidence, owner, critical date, required
resolution, decision consequence, and accepted-risk rationale when applicable.

Material reconciliation variances can create diligence issues. Blocking issues
must be resolved or explicitly accepted before the final decision. The final
record preserves the approved underwriting, material assumptions, risks,
conditions, rationale, decision-maker, approval history, and evidence.

AI can recommend, coordinate, and prepare. A human makes the investment,
credit, development, disposition, or asset-strategy decision.

## 10. Vault as CRE Evidence

Vault classifies source material with CRE metadata including property, Deal,
document type, source party, as-of date, effective date, period covered,
lease/tenant relationship, version, primary-source status, extraction status,
review status, and confidentiality.

CRE document types include offering memoranda, rent rolls, T-12s, operating
statements, budgets, leases and amendments, PSAs and term sheets, loan
agreements, appraisals, environmental and condition reports, title, survey,
zoning, tax, insurance, construction budgets, and draw schedules.

Folders remain available for imported data rooms and firm conventions, but
metadata and Deal linkage are the primary organisation. Users manage evidence,
not folder administration.

## 11. Firm Intelligence as Investment Judgment

Firm Intelligence preserves:

- what the firm believes: criteria, assumptions, thresholds, conventions, and
  market-specific rules;
- what the firm decided: approved, conditional, and declined Deals, rationale,
  conditions, risks, and accepted exceptions;
- what the firm experienced: actual NOI, occupancy, capex, lease-up,
  refinance/sale proceeds, realised returns, and underwriting variance; and
- who the firm dealt with: sponsors, borrowers, tenants, lenders, brokers,
  operators, contractors, and other material counterparties.

It is not a wiki or raw cross-Deal search. It must answer decision questions
using approved, tenant-scoped records and preserve source links back to the
originating Deal and work products. Firm precedent informs a current Deal but
never silently overrides Deal-specific evidence.

## 12. Firm Governance

The operating model supports house assumptions, required approval checkpoints,
controlled templates, role-based access, confidential Deals, version history,
source lineage, review states, accepted risks, final decision records, audit
history, and underwriting-to-outcome analysis.

These controls are contextual. Analysts see the work; reviewers see material
exceptions, assumptions, risks, and recommendations; decision-makers see the
decision case; administrators manage firm standards. Every user does not see
every control.

## 13. Product Acceptance Test

Cyrenza is CRE-native when it can reliably perform the following chain:

```text
upload the Deal package
  -> create the property and transaction
  -> classify and preserve the evidence
  -> build asset-class-specific structured data
  -> reconcile contradictions
  -> rebuild property economics
  -> surface material diligence issues
  -> run Deal-specific deterministic underwriting
  -> compare approved firm precedent
  -> prepare the professional decision package
  -> record the human approval
  -> measure the actual outcome
```

The final product equation is:

```text
simple surface
  + deep CRE data model
  + Deal-type-specific execution
  + asset-class-specific analysis
  + deterministic calculations
  + evidence-level traceability
  + human judgment
  + firm precedent and outcomes
```
