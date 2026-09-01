# Populated workspace review — 28 August 2026

## Outcome

The local workspace now contains persisted, fictional CRE records suitable for
examining the current product instead of judging empty screens. This pass did
not redesign the shell, navigation, UI, or interaction model.

**The underlying system is more capable than the visible experience. Population
has not made the existing interface consistently calm or professionally clear.**
Independent Work is real; making that work accessible, legible and trustworthy
is still unfinished.

Frontend: [Cyrenza workspace](http://localhost:3001/deals).
Backend: `http://127.0.0.1:8000`.
Select **Cyrenza Development — Full Product** if another workspace is active.
Its ID is `5221eb3a-477d-4431-9f67-8f57c5b3f4f0`.

The existing personal workspace and other user records were preserved. The seed
does not clear or rebuild the development database.

## What is populated

- Nine Deals across all eight transaction types: six active, one on hold, one
  completed and one archived. USD, GBP and ZAR examples prevent treating one
  currency or jurisdiction as the product default.
- Eleven bounded Work assignments, including a lender comparison without a Deal.
- Twenty current Vault files in seventeen folders, including nested imported
  folders, linked evidence, two versions of a research note, and a disposable
  file in recoverable Trash.
- A governed acquisition Standard, a composed acquisition Decision Precedent,
  and an Atlas property-performance comparison.
- Four visibly labelled development conversation examples and one genuine live
  assistant test conversation. The API reports five conversations.
- Accepted and incomplete Work, a generated underwriting model, decision
  materials, independent decision authority, unresolved production exceptions,
  and a partial Tabular execution that was deliberately not accepted.

These are representative product states, not exhaustive coverage of every
permission, format, failure, transaction calculation or document family.

## Start here

| Open | What to inspect |
| --- | --- |
| [Atlantic Quarter](http://localhost:3001/deals/97b8e99a-73b6-445c-a690-47d5b47bdb59) | Completed acquisition; source documents, deterministic analysis, accepted Work, output and decision records. Also exposes unresolved readiness contradictions. |
| [Atlantic underwriting Work](http://localhost:3001/deals/97b8e99a-73b6-445c-a690-47d5b47bdb59/work/76781703-bf9b-498f-bde7-ca88701d3434) | The composed workpaper and how little of its actual schedule/model is currently rendered. |
| [Independent lender comparison](http://localhost:3001/work/3cd108b9-e907-403f-a346-d8bb928382d7) | Work without a fabricated Deal. Existing SidePeek opens with the Work conversation. One cell remains unverified. |
| [Atlas asset review](http://localhost:3001/deals/74b30d8c-58a4-4f91-8cf8-0437ff872f07) | An ongoing asset-review matter, distinct from an acquisition. |
| [Vault](http://localhost:3001/vault) | Open Transactions, Operating Assets, Research and Examples. Research contains the versioned note; Trash contains only a disposable restore example. |
| [Firm Intelligence](http://localhost:3001/firm-intelligence) | Open Standards, Deal Precedent and Performance Learning, then their populated detail pages. |

The Deals register also contains Harbor Point refinancing, Eastgate debt
placement, Foundry development, Meridian leasing, Rivergate workout, Park Avenue
disposition and archived Cedar Grove acquisition. Park Avenue is `on_hold` and
does not appear in the default Active view.

## What genuinely ran, and what is a fixture

The seed exercised real local HTTP APIs for workspace membership, invitations,
Deals, assignments, uploads, nested folder ingestion, evidence links, versions,
native CSV processing, deterministic underwriting, Work acceptance, output
acceptance, independent approval and the final decision. The precedent is
composed from those saved records. These lifecycle actions were driven by a test
script, not performed by a CRE professional.

The independent lender comparison ran against three fictional source files.
Seventeen of eighteen material cells verified; one source quotation did not.
The persisted result remains partial with required attention. It was not
relabeled successful or accepted to improve the demonstration.

Four conversations were inserted as **Development example** histories. Their
assistant messages explicitly state that they are seeded, not live responses.
Atlas's historical period and approved baseline are also explicit synthetic
fixtures. Its comparison uses the deterministic performance service. This
exercises display and composition, not source admission or professional review.
No original investment decision was fabricated for Atlas.

The live Home test did retrieve saved active Deals, but did not finish a useful
answer. It is not an assistant-completion success.

No customer evidence, customer adoption, real market research, external OAuth
connector import, or production-readiness proof is asserted by this workspace.

## Observed defects and composition problems

### 1. Deal economics misrepresents units

The Position page renders DSCR as `R1` and cap rate/IRR/debt yield as `R0`.
Every numeric headline metric is being passed through the currency formatter.
This is a correctness defect, not a styling preference.

Code: [DealPosition.tsx](/Users/tumelorampai/Cyrenza-Platform-Vite/apps/workspace/src/components/workspace/DealPosition.tsx:29).

### 2. The composed workpaper mostly displays metadata about work

The lender schedule appears as Records, Reviewed fields, Exceptions and Stale
items rather than the comparison itself. “Reviewed fields” is actually the
column count. Analysis takes the first eight metrics, which can emphasize row
counts over the economics. Expected outputs include raw enum values. Produced
output sections do not expose a usable preview within the inspected workpaper.

The existing `DealTabulars` component has no import/mount in the current
workspace. Consequently a populated schedule does not make its grid available
from these pages. This review cannot claim to have inspected the full Tabular
UI. Existing SidePeek **does** work beside independent Work and should be reused.

Code: [DealWork.tsx](/Users/tumelorampai/Cyrenza-Platform-Vite/apps/workspace/src/components/workspace/DealWork.tsx:445),
[DealTabulars.tsx](/Users/tumelorampai/Cyrenza-Platform-Vite/apps/workspace/src/components/workspace/DealTabulars.tsx:46).

### 3. Home completion and return-to-conversation remain unproven

A live request to list active Deals and their outstanding questions displayed
six actual Deals and named the conversation **Active Deals And Outstanding
Questions Review**. It then ended on intermediate narration instead of a
completed answer. Reloading `/home` returned to an empty composer. The saved
conversation still exists in the backend, so this observation is not proof of
data loss. Its ID is `71f45c65-ce29-4d2f-9646-ac9b5e105ea6`.

The History component exists but is not mounted. Root cause of the incomplete
answer still needs tracing; this pass does not attribute it to transport,
pipeline execution or frontend assembly without that trace.

Code: [History.tsx](/Users/tumelorampai/Cyrenza-Platform-Vite/apps/workspace/src/components/workspace/History.tsx:63).

### 4. Accepted records and unresolved evidence do not tell one clear story

Atlantic has accepted Work and an approved final decision while its Deal
summary still reports four blocking document-production exceptions. The native
CSV path and broader interpretation path need their readiness and accepted
basis reconciled. The UI cannot simply hide those exceptions.

An earlier seed attempt encountered a rent-rate mapping error. Its historical
resolved findings retain the old impacts, while the later underwriting uses the
corrected totals. Those histories were not silently rewritten. They expose a
correction/supersession problem to investigate; they are not reliable professional
conclusions. A footer labelled “Notes” was also ingested as a rent-roll row.

### 5. Vault preserves sources but shows contradictory version labels

The research file's history correctly displays v2 and v1. The list nevertheless
labels it v1 because it reads a metadata fallback instead of the authoritative
version. Evidence inspection opens a long metadata/processing/relationships
inventory before the source preview, with raw identifiers and serialized
records. Source preservation is working here; clear source inspection is not
yet finished.

Code: [Vault.tsx](/Users/tumelorampai/Cyrenza-Platform-Vite/apps/workspace/src/components/workspace/Vault.tsx:856),
[DocPanel.tsx](/Users/tumelorampai/Cyrenza-Platform-Vite/apps/workspace/src/components/workspace/DocPanel.tsx:660).

### 6. Firm Intelligence exposes record serialization

All three families are populated. Precedent detail expands authority snapshots,
identifiers, full analysis objects and nested findings into long text values.
Its Supporting evidence section says “Not established” even though source
references exist inside other composed sections. Performance's largest-variance
cell is a serialized object. Its detail contains a genuine comparison table,
but occupancy is displayed as decimals and financial figures lack visible units.

Code: [FirmIntelligence.tsx](/Users/tumelorampai/Cyrenza-Platform-Vite/apps/workspace/src/components/workspace/FirmIntelligence.tsx:353).

### 7. Registers still obscure the professional position

The Deals register remains wide; Current Work is blank for populated active
assignments, and asset review has a generic “Field” economic label. Owners appear
as `dev` rather than the available member name. These are composition or mapping
issues to trace, not a reason to add more navigation or controls.

## Changes made in this pass

1. Added the repeatable local-only population script:
   [seed_product_workspace.py](/Users/tumelorampai/Cyrenza-Backend-v4/scripts/seed_product_workspace.py).
   It reuses marked seed records, preserves existing workspaces and refuses a
   same-name workspace without the seed marker. Direct fixture persistence is
   restricted to the exact local development database and marked workspace.
2. Fixed rent-roll header recognition so a rent-per-area rate is not treated as
   total monthly rent. The actual fixture then produced annual in-place rent of
   18,544,380 rather than 19,464. Added regression coverage.
3. Widened `deliverable_evaluations.status` from 24 to 40 characters so the valid
   `requires_exception_approval` value can persist. Applied only that narrow
   local schema correction; validated the metadata-based baseline separately.
4. Corrected seed-only broker labels to say development example, not a real
   firm's public broker package. No accepted history was rewritten.

Only a newly created disposable note was moved to Vault Trash to show restore
state. It remains recoverable; its displayed purge date is 27 September 2026.
No pre-existing file or workspace was deleted.

To replay locally, with the development backend running:

```bash
.venv/bin/python -m scripts.seed_product_workspace
```

Repeated completed runs preserved the same 9 Deals, 11 Work assignments and 20
current files. This is not a claim of exhaustive crash-boundary coverage for
every partial seed step.

## Verification

- Python compilation passed.
- Ruff passed for the new seed/guard tests and the targeted parser/test files.
- Thirty-three focused parser, schema-static, underwriting and production tests
  passed; four additional seed-ownership guard tests passed.
- Six baseline tests passed against a fresh, separate PostgreSQL database.
  The populated development database was not rebuilt for those tests.
- Browser inspection covered populated Deals, both kinds of Work, existing
  SidePeek, Vault, version history, Trash, and all three Firm Intelligence
  families. API checks confirmed counts and persistence after reloads.
- The full backend regression run was still in progress at the time this report
  was written. No full-suite green claim is made.

## What this lets us decide next

Start with the populated acquisition and lender comparison. Ask whether the
professional can inspect the actual result, find the source, understand the
one matter needing judgment and return later without reconstructing context.
The current answer is only partial. Fixing those concrete gaps is more useful
than expanding the screen inventory or renaming backend objects again.

## Follow-up source dissection — 29 August 2026

The frontend and backend were restarted after their previous processes ended.
Fresh browser navigation was blocked by Browser's URL policy. It was not
bypassed. The findings below combine the preceding captured UI with a new,
read-only inspection of the current local source and application route registry.
No UI, product code, company definition or navigation was changed in this pass.

### Confirmed integration gaps

1. **Work sections are an index, not yet a complete work surface.** The backend
   returns a summary plus `resource`, but `WorkpaperSection` displays counts and
   a limited metric list without consuming the resource. The output artifact ID
   is also present but is not opened by that renderer. Replacing separate tabs
   with summary sections has not made the actual work available.
2. **Two advertised independent-resource paths have no GET route.** Schedule
   sections point to `/professional-work/{work}/tabular-reviews/{review}`; the
   registered reader is its `/grid` child. Output sections point to
   `/professional-work/{work}/outputs/{output}`; only collection GET, creation,
   submission and acceptance routes exist. Independent analysis sections point
   back to the Work record, not an analysis-specific reader. This is a contract
   issue, confirmed from `app.routes` without making browser or HTTP requests.
3. **The same Work has two different frontend review paths.** The Deal route
   mounts `DealWork` without the canonical lifecycle handler. Its Approve action
   calls a compatibility PATCH with `status: completed`. The backend explicitly
   rejects that transition for authoritative Work. `ProfessionalWorkCanvas`
   correctly uses canonical submit and immutable acceptance endpoints. Both
   entry points need the same authenticated, versioned behaviour.
4. **Displayed action availability and mutation eligibility differ.** Workpaper
   composition offers submission based on lifecycle and edit permission. The
   write service additionally checks unresolved exceptions and component
   readiness. That explains why the incomplete lender comparison can show
   Submit for review while its unaccepted schedule cannot pass submission.
   Availability should reuse the authoritative eligibility calculation and
   explain a blocker before the professional attempts the action.
5. **Exact evidence versions are stored but dropped from the workpaper source
   contract.** `ProfessionalWorkEvidenceRow` records file version and hash. The
   composed source reference retains only the file ID and current file metadata;
   the frontend opens that file ID. A preserved acceptance must make its exact
   source version inspectable, rather than silently presenting the latest file.
6. **Assistant focus differs by entry point.** Deal Work chooses the first
   ordered section as assistant context; independent Work consumes the backend
   Work context. The current selection should determine section/cell focus—not
   the first section merely because it sorts first.

Relevant code:
[workpaper composition](/Users/tumelorampai/Cyrenza-Backend-v4/cyrenza/cre/professional_workpaper.py:400),
[Work submission](/Users/tumelorampai/Cyrenza-Backend-v4/cyrenza/cre/work_authority.py:336),
[legacy completion rejection](/Users/tumelorampai/Cyrenza-Backend-v4/cyrenza/cre/professional_work.py:542),
[canonical frontend review](/Users/tumelorampai/Cyrenza-Platform-Vite/apps/workspace/src/components/workspace/ProfessionalWorkCanvas.tsx:94),
[Deal assistant focus](/Users/tumelorampai/Cyrenza-Platform-Vite/apps/workspace/src/components/workspace/Deals.tsx:280).

### Product implication

The professional should open **Lender comparison** and encounter the lender
comparison—not a report that three rows and six columns exist. The same applies
to a rent roll, underwriting model, memorandum and current-effective lease
terms. Context, sources and review support the result; they are not substitutes
for it. A metadata-only page is not made calm merely by having generous space.

Keep Home, Deals, Vault and Firm Intelligence. Do not introduce a fifth Work
management product. Work remains the preserved, named result that can be opened
from a conversation, its Deal when applicable, or an authorized reference.
Q&A and ordinary drafting still need no Deal or assignment ceremony.

Review acts remain distinct and explicit. A coherent result surface can expose
their exact scope and permitted actions without making the professional navigate
four production applications. Do not silently accept components or outputs, or
collapse institutional decision authority into Work acceptance for convenience.

The next implementation boundary is therefore: truthful resource references,
exact-version source opening and consistent action eligibility; then actual
schedule/analysis/document rendering and conversation continuity. This is a
specific integration correction, not another ownership migration or shell
redesign.

### Verification update

Nineteen Work-authority and immutable-acceptance tests passed in this follow-up.
The previous full regression process and its terminal session no longer exist;
its final result could not be recovered. The full suite must therefore remain
**unverified**, not described as either still running or passed.

## Fresh populated UI review — 29 August 2026

An already-open Meridian page was available in this pass. Normal in-app
navigation and inspection worked. The earlier inability to navigate must not
be presented as the result of this pass.

Live inspection covered Home; active, completed and archived Deal registers;
Meridian's Position and Work; the independent lender comparison and its existing
SidePeek; Atlantic's accepted Work, Decision list/detail and Deal Room; Vault's
folder tree, research-file preview and evidence details; all three Firm
Intelligence indexes and detail records; and assistant/manual creation entry
screens. No creation, acceptance, decision, archive, deletion or upload was
submitted. No product code or UI was changed.

### Corrections to the previous observations

- The current Vault now has a compact expandable folder tree with Name,
  Modified and Size columns. Clicking a file opens **preview first**; Evidence
  details is a separate action. Preserve this improvement. The old v1 list
  fallback is no longer displayed in this current tree.
- The Deal Filter control now opens individual filter choices, not the previous
  giant form. Preserve the improved mechanism; it does not need replacing again.
- The register's New Deal menu offers Create with Cyrenza and Create manually.
  The global sidebar New Deal button goes directly to assistant creation.
  Manual creation still shows Type, Subject, Stage and Owner, with known details
  behind disclosure. No third evidence-upload creation mode is needed.

### Fresh, concrete findings

1. Meridian has nine default Position sections before and around the actual
   task. Its renewal-economics record says "underway" and offers Submit for
   review, but contains no produced work section. The seed creates an
   in-progress assignment; that is not proof of an executing production run.
2. The lender comparison still renders Records 3, Reviewed fields 6, Exceptions
   1 and Stale items 0 instead of a grid. Two attention summaries refer to the
   same unresolved result. The existing SidePeek successfully opens its
   explicitly labelled development conversation and should be reused.
3. Atlantic's accepted workpaper shows the first eight analysis metrics, mostly
   row counts and input coverage, rather than the consequential economics. It
   lists an Output without opening the produced model/document. Previously
   resolved seed findings retain old impacts; they cannot be promoted as current
   professional conclusions or silently rewritten.
4. The approved Decision says Assignments, Deliverables and Supporting evidence
   are "None linked", while its Precedent identifies accepted Work and a
   produced package. The Decision list derives Work IDs only from
   `supporting_deliverable_ids`; the authority service separately resolves the
   package's `production_deliverable_id` and exact accepted material. Compose
   the actual decision basis rather than treating an empty optional attachment
   list as no supporting production. The frontend's Decision question is also
   hardcoded to "Not separately established".
5. Deal Room shows the anchor abstract as Ready while also asking the client to
   resolve a lease-versus-rent-roll classification disagreement. This requires
   scope/version/readiness reconciliation, not cosmetic removal of the warning.
6. The versioned research note's preview fails with a server error. A local
   reproduction using the exact download-header construction raises
   a Unicode encoding failure: the sanitized filename retains an em dash, while
   Starlette encodes the quoted Content-Disposition header as Latin-1. This is
   a reproducible backend download defect, independent of the page layout.
7. Evidence details remains a long inventory of processing, relationships,
   uses, empty states and serialized version records, including raw IDs/hashes.
   The current preview-first default does not make that inspector useful yet.
8. The Standard's clear written requirements are surrounded by internal rule
   paths, operators and authority configuration. Precedent serializes nearly
   the entire underwriting model into one Headline economics cell. Its detail
   still reports Supporting evidence as not established.
9. Atlas contains a genuine deterministic comparison over synthetic baseline
   fixtures, but money has no visible currency and occupancy is rounded to
   decimals. Actual 96.4% and an underwriting baseline of 96.0% both display as
   0.96, alongside a nonzero change. Unit-aware presentation is correctness work.
10. Home remains a composer without a visible conversation-history entry in the
    inspected shell. Returning from Meridian retains its Deal context. Context
    must be deliberate and clear; the earlier incomplete live response was not
    retested in this read-only pass.

### Proposed correction, not a new screen inventory

Keep the four cores, existing shell, sources, independent Work and authority
boundaries. A professional opens the named comparison, analysis or document
itself. A Deal supplies transaction context and access to that work; Vault
supplies the source; Firm Intelligence supplies readable authorized Standards,
recorded decisions and properly labelled performance comparisons. Home and the
existing SidePeek remain ways to ask, inspect and continue the same work.

Repair resource readers, exact-version evidence references, decision-material
composition, action eligibility, filename downloads and metric types before
calling the interface complete. Then replace generic summary/record renderers
with the actual schedules, analysis, documents and knowledge. Necessary review
and institutional decisions remain explicit; routine production machinery does
not become a required set of navigation destinations.

The populated records demonstrate persisted states, not successful autonomous
production across all eight transaction types. Missing outputs must remain
honestly absent until produced; no prose or attractive placeholder should
substitute for them.

Verification for this pass: the 19 focused Work-authority and immutable-basis
tests passed again. The Unicode download-header reproduction failed as
described above and was not fixed during this review. No fresh full regression
or live assistant-execution success is claimed.
