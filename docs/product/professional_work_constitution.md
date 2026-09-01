# Professional Work constitution

> **Convergence notice — 31 August 2026:** This is no longer the authoritative
> product ownership contract. It records the strongest evidence, versioning,
> review, acceptance, retention and authority invariants implemented by the
> current Professional Work subsystem. Those invariants must survive only once
> beneath the canonical Assistant instruction/result lifecycle defined in
> [`cyrenza_product_constitution.md`](./cyrenza_product_constitution.md).
> `Professional Work` must not be extended as a competing product or ownership
> spine while convergence is underway.

**Status:** Legacy internal authority contract under convergence
**Company:** Cyrenza, Inc.
**Scope:** The durable professional-production record beneath Home and Deals

The current backend uses Professional Work as the bounded CRE assignment and
as a unit of production, review, acceptance and economics. Whether that row
survives as a reduced internal authority record or is merged completely into
the instruction/result lifecycle is now an implementation-convergence
decision. It is not presumed canonical merely because it exists.

This document preserves invariants during migration. `Work` is not a
customer-facing product or navigation label.

## 1. Admission

An interaction becomes authoritative Professional Work only when all of the
following are established:

1. A bounded, professionally meaningful instruction.
2. An assignment type for which Cyrenza has an explicit evidence, method,
   exception and output contract.
3. At least one identified, authorized CRE subject.
4. One or more declared reviewable outputs.
5. A responsibility manifest distinguishing Cyrenza production from client
   evidence, judgment and authority.
6. A durability requirement: the result must be reviewed, versioned, accepted,
   reused, audited or connected to an outcome.

General Q&A, search, navigation, ordinary research, unpreserved drafts,
background processing and proposed actions are not Professional Work. The
assistant may prepare a Work proposal, but only an authenticated consequential
action may create the authoritative record. Creating Work never silently
creates a Deal.

## 2. Subjects

Every Work record belongs to one firm workspace and has one or more typed
subjects. Initially supported subject targets are:

- a Deal;
- a Property;
- a lease record;
- a Vault document or bounded document set.

Property groups and other multi-subject assignments are represented by several
typed subject links, not by an unconstrained polymorphic identifier. A Work
record may contain a Deal context link for compatibility and composition, but
the link is not its owner and is not required for non-transaction Work.

Subject and workspace consistency is validated at admission. Subject links may
not be changed after submission without creating a new Work revision.

## 3. Evidence and entitlement

Vault remains authoritative for source files and versions. Work links directly
to the exact Vault rows it used and snapshots the file version and content hash.
Linking evidence does not widen access to that evidence.

A user may read derived Work content only when the user is authorized for the
Work and every restricted source needed by that representation. Permission is
an intersection, never a union. If the service cannot establish entitlement it
fails closed; hiding the source while revealing the derived fact is forbidden.

## 4. Lifecycle

The lifecycle is:

`scoped -> in_progress -> in_review -> accepted`

With explicit side paths:

- `in_review -> returned -> in_progress` for correction;
- any unaccepted active state -> `cancelled`;
- an accepted version may be superseded by a deliberately opened correction,
  but the accepted version and decision remain immutable;
- archival affects visibility, not authority or retention.

`completed` is not a substitute for acceptance. System execution may finish,
but the Work becomes accepted only through an immutable client decision over
an exact Work revision.

## 5. Versions and correction

Every scope or production change creates an immutable revision containing the
instruction, subjects, scope, exclusions, expected outputs, evidence cutoff,
responsibility manifest and component/output references then in force.

An acceptance points to one exact revision. A later correction creates a new
revision and never rewrites the prior accepted record. The system preserves the
reason, previous accepted version, correction lineage and actor.

Submission pins the actual production, not just its component IDs: current
facts, schedule definitions/cells/sources, analysis inputs and results,
valuation conclusions, resolved findings, and exact artifact/output versions.
Replacing an output or changing production under an unchanged ID cannot inherit
the prior review. Acceptance rechecks this production basis under a Work lock;
a mismatch requires return, correction and resubmission. Scope, evidence and
new output production are closed during review and after acceptance.

## 6. Exceptions

Exceptions are typed by responsibility:

- **system-production:** Cyrenza resolves the failure or fails explicitly;
- **client-evidence:** the client supplies, replaces or confirms evidence;
- **professional-judgment:** the client's authorized professional determines
  the judgmental matter;
- **authority:** the required client decision-maker acts.

Internal Cyrenza CRE experts improve methods and evaluations. They never clear
an individual client's exception or become hidden assignment delivery.

Unresolved blocking exceptions prevent submission or acceptance. Accepted
non-blocking exceptions are listed in the immutable acceptance record.

## 7. Submission, acceptance and authority

Scope and lifecycle state are not evidence that work was produced. Work may be
submitted only when it contains at least one reviewable, source-connected unit
and every attached component has reached its component-specific readiness
gate. An empty assignment, incomplete document interpretation, unaccepted
schedule, unapproved calculation, open material finding or draft output cannot
be presented as completed production.

Four acts remain separate:

1. **Component review:** a schedule, Analysis run, valuation or finding reached
   its own governed review position.
2. **Output acceptance:** a specific XLSX, DOCX, PDF or other output version was
   accepted or returned.
3. **Work acceptance:** the bounded body of production was reviewed as a whole.
4. **Institutional authority:** an authorized person made an investment,
   credit, transaction, operational or governance decision.

Work acceptance records the exact revision, decision, note, unresolved
matters, responsibility manifest, reviewer identity, reviewer role, authority
source and timestamp. Acceptance rows are append-only.

Deal authority requires an immutable Work acceptance covering the exact
decision-materials version and a separate acceptance of that output. An
`accepted` status by itself is insufficient. The shared decision service
enforces this boundary, including callers outside the HTTP router, and rejects
production that changed after acceptance.

## 8. Cancellation, archival, retention and deletion

Cancellation preserves the instruction, evidence basis, versions, cost and
reason. It does not imply successful production.

Archiving a Deal must never delete or invalidate Work. Deleting an empty,
mistaken Deal may remove the compatibility context link, but Work, revisions,
evidence links and acceptance remain. Legal hold and retention apply to Work
independently of the lifecycle of any subject.

Accepted Work cannot be hard-deleted through product APIs. Unaccepted records
may be deleted only under explicit workspace retention policy and an audited
operation; cancellation is the ordinary user action.

## 9. Authorization

Every operation requires active firm membership and active membership in the
Work workspace. Mutation additionally requires the appropriate workspace or
Work role. Reads also require subject visibility and evidence entitlement.
Tenant membership alone never grants entry to another user's personal
workspace.

Every new Work-owned table is tenant-scoped, protected by PostgreSQL RLS and
validated for tenant/workspace consistency in the domain service.

## 10. Economics

Professional Work is the commercial measurement unit. Token usage remains
internal cost telemetry, not the customer promise.

Each assignment records typed, append-only economic and outcome events for:

- assignment eligibility and complexity;
- model, OCR, storage and rendering cost;
- elapsed and active production time;
- system, evidence and judgment exception counts;
- customer review time;
- revisions and first-pass acceptance;
- material corrections and errors;
- accepted outputs;
- repeat delegation; and
- assignment revenue and gross-margin inputs.

## 11. Deals and compatibility

Deals remain authoritative CRE transaction records. Transaction Work composes
back into its Deal. Existing `/deals/{deal_id}/professional-work` APIs remain
available as Deal-filtered compatibility routes while ownership moves beneath
the independent Work spine.

Canonical Professional Work IDs are the public identity on those routes. Any
temporary Deal-owned row ID is labelled explicitly as a compatibility ID.
Versions, lifecycle, revisions and acceptance always come from canonical Work;
the Deal projection may mirror them but never becomes a second authority.

The acquisition journey must continue to function throughout migration.
Non-transaction Work must not fabricate a Deal merely to reach production.

## 12. External references

Cyrenza owns the production record, not every customer operational record.
Typed external references preserve source-system identity, object type and
stable source identifier for future Deal, accounting, lease, project and asset
systems. External references never substitute for authorization or evidence.

## 13. Proof required

The contract is not complete until executable tests prove:

- acquisition Work linked to a Deal;
- Property Work with no Deal;
- lease Work with no fabricated Deal;
- multi-subject Work;
- restricted evidence cannot leak through Work-derived responses;
- immutable acceptance and correction lineage;
- Deal archival and permissible deletion cannot destroy Work;
- assistant proposals cannot silently create Work or Deals;
- assignment economics are measured independently from token telemetry; and
- existing acquisition routes remain compatible.
