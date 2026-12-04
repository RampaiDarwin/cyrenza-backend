# Lease and rent-roll reconciliation: first production proof

**Status:** locked proof family; not a frontend specification
**Date:** 31 August 2026

## The professional outcome

Cyrenza must produce a current-effective lease schedule reconciled against the
supplied rent roll.

The professional delegates one bounded instruction:

> Establish the current contractual lease terms as of the stated date,
> reconcile them to the rent roll, and show every material difference with its
> exact basis.

This is the first outcome used to converge the product and backend. It is
valuable in acquisition, lending, leasing and asset-management work, requires
repeated source-connected review, and can be tested without assuming that a
Deal is a prerequisite or the product being sold.

## Inputs

The accepted input package is:

- one exact rent-roll file version;
- the base lease, amendments, side letters and other supplied documents that
  may control each tenancy;
- an explicit effective date;
- the required currency and units where the evidence does not establish them;
- optional firm guidance, separately identified as a Firm Standard rather
  than source evidence.

Cyrenza must fail visibly when the supplied package is incomplete, unreadable,
ambiguous or outside the user's authority. It must never silently infer that a
document set is complete.

## Authoritative working set

One row represents one tenancy or premises position, not one document.

The working set must establish at least:

- tenant and premises identity;
- area and the applicable unit;
- rent-roll rent and expiry;
- current-effective contractual rent and expiry;
- the controlling document chain and effective date;
- deterministic rent and expiry variances;
- unresolved identity, authority, completeness or source conflicts;
- exact source support for every material established value.

The source documents remain evidence. They do not become the row ontology merely
because they were uploaded separately.

## Result

The completed result is one reviewable Tabular schedule containing:

- the complete subject set;
- source-backed current-effective terms;
- deterministic reconciliation results;
- material exceptions requiring professional attention;
- explicit not-established states where evidence is insufficient;
- correction and version history;
- a stable export derived from the same accepted basis.

The system may generate a narrative or document from the accepted schedule,
but that output is not a separate product mode and must not replace the
schedule's evidence and calculation basis.

## Context parity

The same instruction and evidence must produce the same professional schedule
whether it begins:

- independently from New instruction or Vault; or
- inside an existing Deal.

A Deal may supply transaction context and preserve the result. It must not
change the table's subject discovery, source authority, calculations, review
standard or output semantics. Attaching accepted work to a Deal must not
recompute it or create a second ownership model.

## Authority boundaries

- Cyrenza may establish source facts and execute deterministic calculations.
- A document relationship that changes controlling authority must be confirmed
  when the evidence does not establish it deterministically.
- User corrections are versioned and attributed; source facts are not silently
  overwritten.
- Schedule review is distinct from accepting a generated document and from any
  investment, credit or transaction decision.
- Accepted work is immutable. Changed evidence makes affected results stale and
  requires a new version.

## Explicit exclusions

This proof does not claim to provide:

- legal advice or a legal opinion;
- universal underwriting;
- a recommendation or transaction decision;
- Deal or workflow management;
- a generic spreadsheet;
- proof that every CRE assignment, asset class or jurisdiction is ready.

## Release evidence

Architecture, generated fixtures and mocked extraction cannot promote this
family to production readiness.

Promotion requires at least ten independent, permissioned, held-out source
packages adjudicated by qualified CRE reviewers. The evidence must include both
independent and Deal-context executions and must prove:

- working-set precision and recall of at least 99%;
- material-cell and source-support accuracy of at least 99.5%;
- authority-resolution accuracy of at least 99%;
- 100% deterministic calculation accuracy;
- no silent false admission;
- at least 80% professional and first-pass acceptance;
- review-time measurement on at least 90% of cases;
- identical professional semantics across independent and Deal contexts;
- durable recovery, exact-source reopening, staleness and correction behavior.

Until those receipts exist, this family is modeled or under empirical
evaluation, not production-proven.

Each persisted execution is measured with
`uv run python scripts/evaluate_tabular_readiness.py --run-id ... --truth ...`.
The resulting independent and Deal observations are compared with
`--compare-independent ... --compare-deal ...`; a context-pair receipt is
issued only when the byte-verified source package, adjudicated truth and
professional result are identical.
