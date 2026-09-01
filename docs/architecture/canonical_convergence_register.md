# Canonical convergence register

**Authority:** [Cyrenza product constitution](../product/cyrenza_product_constitution.md)
**Started:** 31 August 2026
**Purpose:** contract the current repository into one Assistant lifecycle
without weakening evidence, calculation, review, authority or security.

This is the implementation register, not another product theory. Every current
ownership path receives one disposition: **keep**, **merge**, **internal** or
**remove**. A compatibility path is temporary and must have an exit condition.

## Canonical runtime line

```text
Conversation + instruction
  -> authorized context
  -> Assistant execution
  -> one durable public result
  -> question | correction | acceptance | rejection
  -> exact preservation
  -> optional, deliberate Firm Intelligence publication
```

Deal, Vault, Firm Intelligence and external sources are authorized context.
Answer, document and Tabular are result forms. No other product ownership spine
may sit between the instruction and the result.

## Disposition register

| Responsibility | Canonical owner | Current competing paths | Disposition | Exit condition |
|---|---|---|---|---|
| Assistant execution | `pipeline/stream.py` behind `routers/chat.py` | Tool-specific product flows and Deal/Work preselection | **Keep and narrow** | Every entry uses one execution path; no tool or agent identity appears publicly. |
| Conversation history | `ConversationRow`, `MessageRow`, `routers/conversations.py` | Artifact list separated from message results | **Keep and converge** | Live, recovered and reloaded turns return the same result objects. |
| Public streaming | `pipeline/public_stream.py`, `pipeline/presentation.py`, `pipeline/stream_persistence.py` | Private events and raw tool payloads | **Keep and make authoritative** | Only product events persist/replay; result identity is identical on every read path. |
| Context | One resolver producing an authorized context manifest | `deal_id`, `professional_context`, tool arguments and route-specific resolution | **Merge** | Deal, files, firm knowledge and selection are resolved once and fail closed. |
| Evidence | Vault file/version plus ACL, ethical-wall and exact-source contracts | Deal document scalar scope and Work-specific admission | **Merge** | Every consumer calls one relationship-aware authorization boundary. |
| Tabular | `cre/tabular.py` execution kernel with one table identity | `cre/work_tabular.py`; Work and Deal route families; `DealTabular*` naming | **Merge** | One API family operates a table by table ID; Deal is optional context; public references never expose Work. |
| Durable instruction/result authority | `ProfessionalWork*` as internal evidence/version/review/acceptance records | ~~Deal Work projection, Brief and workpaper~~ | **Converged** | One internal authority spine remains; the duplicate Deal-owned tables and Brief/workpaper code are deleted. |
| Documents/models | Artifact + claim/citation storage | Deliverable components and Brief output composition | **Keep and merge** | A produced object is a result linked to its exact instruction, basis and acceptance. |
| Human authority | User-action requests and decision records | Production acceptance conflated with transaction authority | **Internal** | Review, result acceptance and client decision authority remain separate and explicit. |
| Deals | `DealRow` and relationship records as context | Deal dashboards and Deal-owned production | **Keep context; remove ownership** | Archiving a Deal never destroys results; opening one supplies context to the same Assistant. |
| Vault | Canonical file/folder/version/storage records | Evidence-processing product surfaces | **Keep; machinery internal** | Files remain manageable while processing succeeds quietly and fails explicitly. |
| Firm Intelligence | Governed Standard, published Precedent and published Performance Learning | Generic records, artifact auto-ingest, generic firm corpus | **Keep governed path; remove generic path** | Nothing becomes institutional knowledge without authorized publication. |
| Memory | Private user preference plus bounded conversation/context memory | Generic artifact retrieval and implicit learning | **Merge** | Scope and provenance are explicit; no memory crosses user/workspace/firm authority. |
| Authorization | Authentication, workspace membership, Vault ACL, walls and PostgreSQL RLS | Per-route partial checks and scalar Deal scope | **Merge** | Negative PostgreSQL tests prove denial at API, service and derived-result boundaries. |
| Background execution | One durable lease/recovery convention | Process-local Tabular tasks and subsystem-specific recovery | **Merge** | Process death cannot strand, duplicate or silently lose accepted work. |
| Startup/readiness | One declared runtime dependency graph | Partial `/readyz` and divergent local/test startup | **Merge** | Readiness reflects every required dependency for enabled capabilities. |

## Concrete removals

These remain only long enough to migrate data and callers:

1. Deal-scoped Tabular CRUD and run endpoints duplicated beside Work-scoped
   endpoints.
2. Public `professional_work_id` fields and `/work/...` destinations.
3. ~~The Deal-owned assignment projection and its revision, subject and component tables.~~ Removed.
4. ~~Brief/workpaper product read models and their customer-facing endpoints.~~ Removed.
5. Artifact auto-index settings, queue, drainer, generic firm-artifact retrieval
   and its corpus administration surface.
6. Generic Firm Intelligence records that bypass publication.
7. Compatibility routes after the frontend and persisted links use canonical
   identities.

Removal means deleting code, routes, schema and tests after migration. Renaming
or hiding a duplicate does not complete the item.

## Ordered execution

### 1. Public result boundary

- Strip internal Work identity from Assistant results.
- Make public result identity stable across live SSE, snapshot and reload.
- Persist only the bounded result contract required for restoration.
- Prove one Tabular and one document result through all three paths.

### 2. Tabular convergence

- Establish one table-ID authorization loader.
- Move Work-bound mutations into the core table application service.
- Introduce the canonical table-ID API and migrate callers.
- Remove Deal and Work route duplicates.
- Rename `DealTabular*` storage only in the same clean-baseline migration that
  removes the ownership fork.

### 3. Authority convergence — completed

- Inventory the exact invariants currently carried by both Work families and
  Brief: instruction, evidence basis, versions, review, acceptance, outputs and
  authority.
- Preserve each invariant once under the instruction/result lifecycle.
- References now use the single authority row; Deal Work projections, Brief and workpaper are deleted.

### 4. Context and evidence convergence

- Resolve Deal, Vault, firm knowledge and selected Tabular scope once.
- Apply one ACL/wall/RLS boundary before evidence can influence work.
- Prove that derived results cannot disclose an unauthorized source.

### 5. Governed knowledge only

- Keep explicit Standard, Precedent and Performance publication.
- Delete the now-disabled artifact-ingest queue, generic corpus settings and
  generic retrieval path after any disposable development data is rebuilt.

### 6. Runtime proof

- Recover interrupted Assistant and Tabular work after process death.
- Run the canonical journeys on PostgreSQL, Redis, Weaviate, object storage,
  malware scanning and parser isolation.
- Replace repeated per-test app/schema construction with shared real
  infrastructure plus transactional isolation and sharding.

## Release proof

Convergence is complete only when all of these pass without a compatibility
route:

1. New instruction -> sourced answer -> reload.
2. New instruction -> Tabular -> follow-up mutation -> reconnect -> reload.
3. Open Deal -> correct authorized context -> accepted result.
4. Select Vault files -> result without Deal creation.
5. Published firm knowledge influences work; unpublished material does not.
6. Restricted evidence is denied without direct or derived leakage.
7. Process interruption resumes without loss or duplicate work.
