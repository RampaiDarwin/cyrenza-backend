# Cyrenza product constitution

**Status:** Canonical product and engineering authority
**Effective:** 31 August 2026
**Company and product:** Cyrenza, Inc. / Cyrenza

This document supersedes any earlier product or architecture statement where
the two conflict. It is intentionally short. Cyrenza must have one product
truth and one straight operational line.

## 1. Identity

Cyrenza is the business and the complete product. Cyrenza is not the name of an
agent, assistant component, tool, workflow or backend service.

The **Assistant** is the continuous way a professional interacts with the
product. It is not separated from Deals, Vault, Firm Intelligence or Tabular.
Its authorized context changes; the interaction does not.

## 2. The product

The visible product has four entries:

- **New instruction** is a fresh Assistant interaction.
- **Deals** lets an authorized professional find a named commercial matter.
  Opening one continues the Assistant with that matter already understood.
- **Vault** is the professional's file and folder environment. It is the one
  everyday product area professionals explicitly organize and manage.
- **Firm Intelligence** is the readable, governed account of what the firm has
  deliberately established, decided and learned.

There is no separate Home product, Work product, Brief product, Deal Room,
Analysis application, Diligence application, Deliverables application or
Decisions dashboard.

## 3. One interaction

Every professional journey follows the same line:

```text
professional instruction
  -> Assistant resolves authorized context
  -> Assistant obtains what is missing when it may do so safely
  -> Assistant performs and validates the work
  -> Assistant presents the result in the clearest form
  -> professional questions, corrects, accepts or rejects it
  -> the product preserves the resulting record and exact basis
  -> only deliberately governed knowledge enters Firm Intelligence
```

The Assistant may use one Deal, several Deals, Vault material, governed Firm
Intelligence, external research, licensed data, or an authorized combination.
The professional does not configure the orchestration or select an agent,
skill, execution strategy, evidence pipeline or workflow.

The Assistant may ask for a missing fact or judgment when it cannot safely
establish it. It must not ask the professional to operate internal machinery.

## 4. Results

An Assistant result may be:

- a direct answer;
- source-backed prose;
- a document or model;
- Tabular;
- a request for genuinely missing evidence or judgment;
- a confirmation for a consequential action; or
- an explicit failure.

These are forms of one Assistant interaction, not product modes.

Live streaming, interruption recovery, full reload and later reopening must
produce the same public result contract. Tool calls, agent routing, execution
graphs, internal record IDs and compatibility objects are never the result.

## 5. Tabular

Tabular is a global structured form in which the Assistant performs or
presents work when rows and columns make that work clearer than prose.

Tabular may appear in a fresh instruction, a Deal interaction, or work begun
from selected Vault material. It does not represent a Deal and a Deal does not
automatically become Tabular.

The Assistant constructs, populates, reconciles and changes Tabular. A
professional may instruct it to add material, questions, rows, columns,
calculations, comparisons or corrections. The professional is not expected to
manage schemas, prompts, dependencies, runs, cell pipelines or table workflow.

Tabular is not a peer to the Assistant, a fifth navigation section, a generic
spreadsheet or a manual database interface. It is one possible expression of
the Assistant's work.

There must be one Tabular engine and one durable Tabular identity. Deal-owned,
Work-owned and independent compatibility implementations may not remain as
competing authorities. Deal context is optional context, never an ownership
fork.

## 6. Deals

A Deal is a durable named commercial matter. It exists so the product can
retain the correct transaction context across instructions and time.

Deals is not Deal-management software. Professionals do not reproduce the
real-world transaction in stages, component dashboards, status grids,
assignments or production modules.

Opening a Deal means continuing the Assistant with the correct matter already
understood. The professional should feel the context through accurate
retrieval, reasoning and work—not through a dashboard that displays the
backend ontology.

Deal creation, correction, archival and other consequential mutations occur
through an authenticated Assistant confirmation or a deliberately minimal
fallback where required. Uploading or discussing a document never silently
creates a Deal.

## 7. Vault

Vault presents files and folders. Professionals may add, organize, move,
rename, preview, download, archive, restore and remove them, subject to policy.

OCR, parsing, classification, extraction, provenance, indexing, document
authority, relationship resolution, retries and storage mechanics remain
underneath. A material processing failure is expressed plainly and
recoverably; successful machinery stays quiet.

Selecting Vault material supplies authorized context to the same Assistant.
It does not start a second assistant or force Deal creation.

## 8. Firm Intelligence

Firm Intelligence is the firm's governed institutional book, not a dashboard,
generic knowledge database or transcript of user opinions. Its visible record
should explain what the firm has deliberately established, decided, observed
and learned over time.

The Assistant applies relevant Firm Intelligence automatically. Visibility
exists for trust, inspection and authorized governance.

Learning has separate authority boundaries:

- private user preferences remain private memory;
- source facts remain bound to their evidence and matter;
- professional corrections affect the work they correct;
- accepted decisions may become precedent only through deliberate publication;
- reviewed outcomes may become performance learning only through deliberate
  publication; and
- only authorized firm governance may create or change a Firm Standard.

Completed work, artifacts, conversations, corrections and observed behavior do
not silently become Firm Intelligence or training material.

## 9. Internal authority

The backend may retain the minimum internal records required to bind an
instruction and result to exact evidence, calculations, versions, review,
acceptance, security and human authority. Those responsibilities do not justify
a separate customer-facing product or a competing ownership spine.

`Professional Work`, `Brief`, workpaper, component and compatibility records
are not presumed canonical merely because they exist. During convergence each
must be merged into the instruction/result lifecycle, reduced to a necessary
internal authority record, or removed.

The Assistant can prepare work and consequential actions. It cannot exercise
the client's investment, credit, transaction, operational or governance
authority.

## 10. Platform straight lines

The implementation must converge to one canonical path for each responsibility:

- Assistant execution;
- public result and streaming persistence;
- context resolution;
- evidence admission and retrieval;
- Tabular;
- memory;
- Firm Intelligence publication;
- authorization and ethical walls;
- PostgreSQL RLS;
- background execution and recovery; and
- local, test and production startup.

Technical depth is expected. Parallel truths, duplicated authorities,
compatibility architectures and operational guesswork are not.

## 11. Proof before breadth

The product is not proven by route count or mocked test volume. It must first
prove, end to end:

1. a fresh instruction producing and revising a sourced result, including
   Tabular when appropriate;
2. a Deal interaction retrieving the correct authorized context and preserving
   accepted work;
3. Vault material becoming Assistant context without a fabricated Deal;
4. governed firm knowledge influencing work without unauthorized learning;
5. identical live, recovered and reloaded results; and
6. denial without leakage when any evidence or context is unauthorized.

Only after these paths are canonical may the implementation add professional
breadth.
