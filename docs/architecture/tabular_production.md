# Tabular Production Boundary

**Observed:** 31 August 2026

> **Convergence notice:** The product and ownership statements in this document
> are superseded by
> [`../product/cyrenza_product_constitution.md`](../product/cyrenza_product_constitution.md).
> The semantic evidence, calculation, provenance and empirical-readiness
> requirements remain valid. Tabular is not a peer working surface and is not
> permanently owned by Professional Work. One global Tabular identity and
> engine must replace the current Deal/Work compatibility ownership.

Tabular is a global structured form of the Assistant's work across a governed
collection of CRE subjects. It may appear in any Assistant interaction and may
carry optional Deal context. It is not a separate working surface, generic
spreadsheet, workflow product, or software the professional is expected to
manage.

## Authoritative path

1. The current implementation routes Tabular authority through Professional
   Work. This is a compatibility state to be converged into one global Tabular
   identity beneath the Assistant instruction/result lifecycle. A Deal remains
   optional context, never an ownership fork.
2. The working set composes from the Work's admitted Vault evidence. Where the
   Work concerns a Deal, it can additionally use authoritative Deal documents,
   confirmed document relationships, admitted native CRE records, or verified
   context.
3. Verified context may come from Vault, another authorized Deal or Property,
   governed Firm Intelligence, Deal Precedent, approved Performance Learning,
   current web research, or licensed CoStar results.
4. Canonical CRE extraction questions bind to versioned evidence contracts and
   admitted fields, with subject identity, declared units/currency, as-of date,
   current source-node hashes and field-specific authority. This path returns
   the effective field without asking an LLM to choose a controlling term.
   Unbound extraction still requires a finite typed value, an exact admitted
   quotation and literal value support; that narrower path proves membership,
   **not general semantic entailment**. Analysis and classification
   cells retain the narrower `quoted_context` support state. Narrative boolean
   clauses, ambiguous numeric dates and timezones cannot be inferred by the
   literal validator. A model cannot declare a cell `not_applicable`; only the
   deterministic condition gate can do that.
5. Complete-source execution cannot silently truncate evidence. Conflicting
   values either resolve through a confirmed, effective full-document
   replacement, reconcile within a configured comparison tolerance, or create
   a durable variance and diligence issue. An `amends` relationship groups
   evidence; it does not grant document-wide authority over unchanged terms.
   Each candidate is validated against its own source batch before comparison.
   Stored role labels do not authorize replacement, and cycles fail explicitly.
6. Deterministic columns execute only registered CRE operations. Active,
   versioned Firm Standards evaluate explicitly mapped values.
7. Corrections, review, independent verification, locking, schedule acceptance
   and controlled promotion remain attributable and separate.
8. An accepted, current and exception-free schedule can feed a governed
   professional deliverable and produce source-bearing XLSX, DOCX or PDF work.
   Acceptance and production use the same exception projection. Empty,
   incomplete, rejected or stale cells cannot bypass it. Changes to source
   versions, replacement authority, retained context or mapped Standard
   versions block reuse of the old acceptance. Production rechecks schedules
   after rendering. The default accepted-schedule workbook bypasses model
   synthesis, suppresses inferred totals, preserves values and evidence, and
   treats untrusted formula-like strings as literal data.
   Its exact-value rendering mode also preserves text identifiers (including
   leading zeros) and date-looking strings without automatic type conversion.

## Semantic fields and partial amendments

An extraction column can use an exact canonical key as its column key or bind
explicitly through the existing `format_config` contract:

```json
{
  "evidence_contract": {
    "canonical_key": "lease.base_rent",
    "scope_type": "lease",
    "scope_id": "<resolved evidence subject ID>",
    "currency": "USD",
    "as_of": "2026-08-27"
  }
}
```

Keys and data types must match code-owned evidence contracts. Subject IDs come
from resolved evidence, not guessed Deal or lease IDs. If the documents have
not established the field, the assistant uses document interpretation first;
changing the column to analysis is not an admission workaround.

Document admission now checks the label/header-value relationship as well as
the quote. It preserves signs and punctuation, collects competing labeled
values instead of accepting the first match, rejects ambiguous subject identity,
and checks declared currency/unit consistency. Defined labels using `means` or
`shall be` are recognized. Complex legal meaning, cross-reference conditions,
or unsupported layouts are not silently converted into facts.

Effective-term resolution follows `supersedes_field_id` only within the same
canonical key and evidence subject. Each link requires confirmed document
authority and an effective date. Future changes do not replace historical
terms; branching, missing, reversed or cyclic chains fail explicitly. A rent
amendment leaves an unchanged expiry in the base lease. Confirming a document
relationship no longer retires whole lease records or all their fields.

Resolution checks the complete field chain in the Deal, including successors
omitted from a row's selected files. A missing controlling source is an explicit
failure, not permission to use an obsolete predecessor. Receipt fingerprints
are rechecked before acceptance and production. Revoked authority, changed
fields and lost sources invalidate the captured result. Column edits also mark
locked cells and transitive dependents stale without altering their values.

## Documents from accepted work

`professional_production.produce` accepts `tabular_ids` and an optional
`tabular_output`. The default remains an exact-value workbook. A document request
can select `format: docx | pdf` and `kind: schedule | comparison | issue_register |
recommendation`; optional per-Review selections name rows and columns.

The document builder preserves values without model synthesis and stores a
claim manifest containing each cell/revision, source, value kind, calculation
definition and evidence reference. The existing artifact provenance API exposes
those references. Interpretations, professional inputs, calculations, source
facts and firm/external records remain distinguishable. The evidence register
is included in the rendered document, not only in backend metadata.

A recommendation requires an explicit accepted ranking criterion. It retains
ties and rejects incompatible units/currencies; it is a recommendation on that
criterion, not an overall investment or credit decision. The issue-register
output describes actual recorded schedule checks and does not assert that the
entire Deal has no unexamined risks. General model generation and unrestricted
narrative conclusions are not implied by this bounded document-production path.

## Context boundaries

Raw Deals, Properties and Vault files remain workspace-scoped. Firm Standards,
canonical Deal Precedent, approved Performance Learning and deliberately
governed Firm Intelligence may be used across the firm without broadening
access to their underlying workspace sources. Web and CoStar context must come
from a verified market-data result in the current Assistant turn.

The model supplies instructions and identifiers. Server-owned services reload
the authorized source and attach the actual excerpt. The model cannot provide
an invented passage, permanently map a source, accept a schedule, promote a
cell or exercise Deal authority.

Whole-file Vault context uses canonical nodes and their actual locators, not a
fabricated vector-chunk citation. Query retrieval is explicitly query-scoped,
not complete-file coverage. Oversized context fails with an explicit scope
error; it is not silently truncated. Reattachment of changed context updates
its existing snapshot and invalidates affected cells and dependencies, including
locked cells, without overwriting their accepted values.

Vault and Deal references to the same file share one subject row. Incremental
composition appends after position zero without duplicating rows. Stream
notifications are delivered only after durable events are committed; failed or
stalled consumers cannot make event delivery a prerequisite for production.

Institutional record IDs are retained as typed source references; they must
not be emitted as `[FIRM:artifact_id:...]` markers unless an actual artifact
supports that claim.

## Empirical promotion

Run:

```bash
.venv/bin/python scripts/evaluate_tabular_readiness.py path/to/manifest.json
```

The `tabular-readiness-v1` manifest separates generated or synthetic fixtures
from `real_permissioned` cases. A real case requires:

- an explicit permission reference;
- distinct held-out source packages with immutable SHA-256 hashes;
- an identified CRE ground-truth reviewer and adjudication timestamp;
- a unique claimed `tabular-production-v1` durable run identifier; and
- observed working-set, cell, source, authority, calculation, Standard, output,
  acceptance, review-time and false-admission results.

The proposed family measurement floor is ten permissioned real cases; it is
not a statistical guarantee. Working-set precision and recall are separate.
Missing measurements, inflated counts, duplicate packages/runs, invalid numbers
and inconsistent acceptance results cannot become passing observations.

The manifest command validates submitted measurements. It does **not** verify
permission documents, ground truth, source bytes or runtime receipts. Even a
perfect submitted manifest returns `thresholds_met_unverified`, never production
readiness. Independent evidence verification and broader held-out coverage are
still required. The checked-in examples are generated fixtures, not real cases.

For actual run measurement, use the read-only mode against a deliberately
selected workspace:

```bash
.venv/bin/python scripts/evaluate_tabular_readiness.py \
  --tenant-id TENANT --workspace-id WORKSPACE --run-id RUN \
  --truth path/to/adjudicated-cell-truth.json
```

`tabular-run-truth-v1` supplies `source_kind`, exact input files with SHA-256
hashes, and expected cells keyed by `record_key`/`column_key`, with expected
value/status and source quote/locator. Real cases also require a permission
reference, adjudicator and timestamp. The reader verifies actual bytes from the
file's pinned storage backend, the complete input set, durable start/completion
events, cell revisions and result fingerprints. It measures correct cells,
source locations and silent false admissions; it refuses altered or incomplete
receipts. Older runs without fingerprints must be rerun.

The measured `tabular-run-observation-v1` is execution evidence, not independent
proof of document rights or ground-truth expertise. It never self-promotes a
family. A successful measurement exits zero; that is not production readiness.

## Remaining proof and capability limits

- Contract-bound semantic field and amendment paths are executable. General
  semantic entailment, arbitrary legal cross-reference interpretation and
  automatic unit/period/definition alignment remain bounded by evidence
  contracts and explicit failure states, not assumed from an LLM's confidence.
- Working sets are assembled from existing admitted records and explicitly
  attached context. This is not proof of arbitrary-package subject discovery.
- Firm Standards apply to explicitly mapped paths; this is not automatic
  interpretation of every firm policy. Calculation methods have declared,
  conservative input boundaries; ambiguous IRR series fail rather than select
  an unexplained root.
- Exact schedule workbooks, selected document extracts, comparisons, recorded
  issue registers and criterion-based recommendation documents are implemented.
  Arbitrary native model assembly and unrestricted professional conclusions
  still require their own domain integration and evidence.
- Real permissioned documents, independent adjudication, live licensed sources,
  broader authorization-revocation testing and held-out empirical execution are
  still needed. Generated-document regression tests do not establish production quality.

No product UI or interaction design is implemented by this work.

## Verification checkpoint — 31 August 2026

- The complete mocked/in-process repository suite passes: **4,930 passed and
  39 intentionally skipped** in 148 seconds with 66.49% branch coverage.
  Compilation, Ruff, Mypy, contract, security and RLS checks pass.
- The clean PostgreSQL baseline was rebuilt and now contains the Tabular and
  durable Vault-import schema with RLS enabled and verified.
- The reviewed OpenAPI lock, backend snapshot, generated frontend types and
  frontend type contract are synchronized.
- The live public-API acquisition walk passes against the rebuilt database. It
  proves real fixture ingestion, native schedule review, Tabular working-set
  composition, reconciliation, diligence, deterministic Analysis, an XLSX
  output, the backend-composed Professional Work workpaper, independent Deal
  authority and Firm Intelligence persistence.
- Live provider contracts, licensed data and independently permissioned CRE
  corpus acceptance remain external proof. Generated and controlled fixtures
  do not earn empirical production-readiness claims.
