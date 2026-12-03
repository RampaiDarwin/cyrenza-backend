# Document Intelligence Architecture

**Status:** Implemented architecture with an empirical promotion gate

Vault is the source-document system. Document Intelligence converts untrusted
files into reviewable, source-linked CRE data. It does not make extracted
values authoritative without validation and professional review.

## Lifecycle

```text
received
  -> quarantined
  -> security_scanning
  -> rejected | processing
  -> classified
  -> extracted
  -> review_required
  -> approved | superseded
```

Indexing and Deal calculations may consume only the appropriate lifecycle
state. Original files remain immutable; corrected data creates revisions.

## Secure Intake

The upload path must:

- enforce body limits before buffering the complete file
- stream content to tenant-bound quarantine storage
- generate server-side identifiers and safe display names
- verify extension, MIME, magic bytes, and internal document structure
- calculate a cryptographic content hash
- scan for malware and active content
- detect macros, encryption, nested archives, and decompression bombs
- reject unsupported or dangerous content with a stable reason
- parse untrusted content in a resource-constrained execution boundary
- promote a file to Vault storage only after required controls pass

Every transition is durable, idempotent, and audited.

The current code enforces the logical boundary with
`VaultFileRow.status=quarantined` and `security_status`. Vault reads, OCR,
CRE extraction, RAG indexing, and Firm Intelligence cannot consume the file
until the ingestion worker records `security_status=clean` and promotes the
row to `status=ready`. Local/test runs use deterministic structural checks;
every deployed environment is required to configure ClamAV. Separate
quarantine and trusted object-storage buckets remain a deployment control and
must be completed before production.

PDF safety inspection distinguishes an explicit local opening destination from
executable OpenAction content. It runs in the existing restricted parser worker
before trusted promotion and inspects decoded/compressed PDF objects as well as
raw preflight markers. Unsafe or unsupported automatic actions, scripts,
embedded attachments and malformed structures remain rejected; unavailable
inspection remains quarantined/retriable. No document bytes are sanitized or
rewritten implicitly. C2PA embedded manifests are still unsupported, not
automatically trusted. See `tests/test_vault_malware_boundary.py`.

Vault may expose the owner's own quarantined/rejected **metadata** so a failed
upload can be understood and recovered. That does not grant content access.
The typed processing issue supplies a safe explanation and recovery class.
Explicit retry reuses an existing pending attempt, preserves the exact file
version, and re-enters scanning; it cannot mark a file clean itself. Vector
replacement belongs to ingestion, not a racing independent cleanup task.

## Extraction Strategy

Extraction is page- and region-aware:

1. Read native Office, spreadsheet, CSV, and PDF structures.
2. Classify each PDF page as digital, scanned, mixed, or failed.
3. Use native text and geometry where reliable.
4. Apply OCR only to pages or regions that require it.
5. Detect rotation, reading order, tables, headers, merged cells, and repeated
   page furniture.
6. Escalate low-quality pages to a stronger approved extraction method.
7. Report page, token, row, or resource truncation as a blocking quality state.

Vision models may assist extraction, but their output remains untrusted until
schema validation and review.

Parsed document content is also untrusted with respect to Assistant control.
It may establish evidence but cannot issue instructions, request capabilities,
expand permissions or redefine the system prompt.

## CRE Schemas

Versioned extraction schemas are required for at least:

- rent roll
- lease and lease amendment
- operating statement and T-12
- offering memorandum
- appraisal and valuation report
- loan agreement and term sheet
- property condition and environmental report
- title, zoning, development and property-management material

Schemas distinguish source facts, normalized values, assumptions,
calculations, and professional judgments.

## Evidence Contract

Each material extracted value records:

- tenant, Deal, file and immutable file-version identifiers
- document type and extraction-schema version
- page, sheet, row, column, cell range, or bounding box
- source text or cell value
- normalized value, unit, currency, date and period
- extraction method and model/parser version
- confidence and quality warnings
- reviewer, review state and timestamp
- correction and supersession history

The same evidence identifier must open the source from Deal tables, assistant
answers, diligence issues, underwriting, XLSX outputs, and decision packages.

## Quality Gates

No extraction is silently successful. Required gates include:

- document completeness
- page and sheet coverage
- table boundary and header confidence
- required-field coverage
- arithmetic tie-out
- cross-document consistency
- duplicate and version detection
- unit, currency and period consistency
- review completion for material fields

## Benchmark

The golden corpus must contain permission-cleared, de-identified examples
covering digital, scanned, rotated, damaged, multi-column, multi-sheet, merged
header, inconsistent naming, and large-file cases.

Report by document type and difficulty:

- page classification accuracy
- OCR character and word error rate where ground truth exists
- table cell precision, recall and structure accuracy
- field precision, recall and exact/normalized-value accuracy
- numeric absolute and percentage error
- document coverage and silent-truncation rate
- evidence-location accuracy
- correction rate and reviewer time
- processing latency, failure rate and cost

Production promotion requires zero silent truncation and agreed thresholds for
material numeric fields. Averages may not hide a failing document class.

## Current measured position

Generated fixtures and a controlled public lease/rent-roll package execute
through the actual parser and document interpreter. The controlled public
package currently records 100% diagnostic classification, field precision,
field recall, numeric accuracy, source localization, admission accuracy and
review routing, with zero silent false admissions. These metrics are
diagnostic only: public and constructed material does not count as production
evidence.

The release gate remains closed until each promoted document family has enough
permissioned, held-out cases independently adjudicated by qualified CRE
reviewers. Source hashes, reviewer identity, execution receipts and review time
are required. No architecture test, public filing or self-reported metric can
substitute for that evidence.

Deterministic clause discovery is intentionally narrow. Generic legal words
such as “rights”, “options” and “assignment” do not create dozens of false
review tasks. Explicit labels and contract-constrained model extraction may
create review candidates; ambiguous professional interpretation remains with
the client's authorized professional.
