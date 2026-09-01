# Work authority verification — 28 August 2026

This records backend implementation and controlled verification, not final UI,
professional reliability, customer proof or hosted production readiness.

## Authority changes

- Workspace-owned Work and Deal compatibility projections coexist.
- Submitted revisions pin facts, schedule definitions/cells/sources,
  calculation inputs/results, finding resolutions and exact output versions.
- Replacement output, changed calculations or a forged `accepted` status cannot
  confer approval on a different production basis.
- Work acceptance and exact output acceptance are checked by the shared
  decision service, not only its HTTP router.
- Work scope, evidence admission and new output production are frozen during
  review. Schedule mutations are also guarded in the API, assistant and worker.
  Review comments remain available.
- PostgreSQL rejects UPDATE and DELETE on Work revisions and acceptances,
  including statements from a privileged database connection.
- Malformed optional model-confidence metadata no longer crashes an otherwise
  evidence-verifiable Tabular cell. Typed-value, quote and location validation
  remain admission requirements.
- Tabular, Analysis, valuation, diligence findings and produced deliverables
  have a required canonical Work owner. Their Deal foreign key is optional
  context and uses `SET NULL`; deleting transaction context cannot
  cascade-delete their production record. PostgreSQL also rejects
  cross-workspace Work owners.
- Document-evidence Work can create and run a source-connected Tabular schedule
  without a fabricated Deal. The same engine supplies durable events and
  Assistant progress, exact cell sources, acceptance, XLSX export and
  stale-source invalidation.
- Home can retain and validate canonical Professional Work context without an
  active Deal. Restricted Work evidence is re-authorized before the context
  reaches the Assistant; Deal compatibility IDs remain supported.

## Observed verification

Reports are written under the local, uncommitted `outputs/` directory.

| Check | Observed result |
| --- | --- |
| Work authority, decision services, document-to-decision and Tabular engine | 69 passed (`work-migration-acceptance.xml`) |
| Schedule lifecycle guards, Work authority and Tabular API | 28 passed (`work-migration-production-locks.xml`) |
| Final acceptance-basis and API/assistant lock regressions | 9 passed (`work-migration-acceptance-basis.xml`) |
| Assistant review compatibility and production locks | 11 passed (`work-migration-assistant-locks.xml`) |
| Decision, production, analysis, valuation and Property-performance compatibility | 35 passed (`work-migration-compatibility.xml`) |
| OpenAPI, registry, membership, RLS coverage, exception discipline and lint gates | 35 passed (`work-migration-gates.xml`) |
| Clean PostgreSQL baseline and tenant RLS | 12 passed (`work-migration-postgres.xml`) |
| Physical Work-history immutability | 1 passed (`work-migration-append-only.xml`) |
| Backend compilation and Ruff | Passed |
| OpenAPI lock, frontend generation, contract check and TypeScript | Passed (`work-migration-contracts.log`) |
| Complete isolated backend regression before the storage-owner tranche | 4,712 passed, 41 intentionally skipped (`work-migration-full.xml`) |
| Independent Work storage and execution path | 20 passed (focused final rerun) |
| Work/Deal production compatibility | 69 passed (focused final rerun) |
| Clean PostgreSQL ownership, retention and baseline gate | 6 passed (`work-storage-postgres-final.xml`) |
| Complete isolated backend regression after the storage-owner tranche | 4,777 passed, 74 intentionally skipped, 0 failures and 0 errors (`work-storage-full-definitive.xml`) |
| Final clean PostgreSQL ownership, retention and baseline gate | 6 passed (`work-storage-postgres-definitive.xml`) |
| Final Ruff, compilation, OpenAPI lock, frontend generation, contract check, TypeScript and diff checks | Passed |

These focused suites overlap; their counts must not be added into one total.

## Live acquisition acceptance

`python -m scripts.cre_acquisition_walk` passed against the running local
FastAPI service and real storage/database/parser/model dependencies. The run
created an isolated acceptance tenant, not records in the founder's firm.

It uploaded three controlled CSV documents and parsed 14 rent-roll rows,
14 operating-statement rows and one lease. The lease schedule executed two
source-supported cells: monthly rent of 592,000 and expiry of 30 June 2030.
These are fixture-specific facts, not claims about an actual client asset.

The walk then completed reconciliation and diligence, deterministic acquisition
analysis and XLSX production, the composed workpaper, immutable Work acceptance,
decision-materials Work acceptance, acceptance of the exact decision output,
an independent approval checkpoint and the final investment decision. Firm
Intelligence returned the active Standard and resulting Deal Precedent.
Performance Learning correctly remained absent without an approved outcome.

Evidence: `outputs/work-migration-live-walk-final.log`, rerun after the final
API/assistant/worker locks. The first run failed on the
model-confidence adapter and is retained separately; it was not counted as a
pass or repaired by injecting values into transaction tables.

## Boundaries still open

- Optional Deal foreign keys remain as transaction context and compatibility,
  not production ownership. Canonical Work ownership does not mean every
  transaction-specific calculation can already execute for an arbitrary
  Property, lease or document set without the inputs its method requires.
- The no-Deal property-output and lease/amendment journeys have automated
  controlled coverage, not a permissioned customer corpus or external acceptance.
- The definitive regression above began after the final implementation change;
  the source tree remained frozen for its complete 23-minute run.
- Real Auth0 identities, external OAuth imports, licensed data, representative
  CRE documents, professional adjudication, production deployment and commercial
  proof remain distinct gates.
- No navigation redesign or final product-experience implementation was done.
