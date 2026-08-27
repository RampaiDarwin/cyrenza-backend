# Cyrenza CRE Product Direction

**Status:** Locked product direction
**Scope:** Pure commercial real estate
**Purpose:** Source of truth for the next product and engineering phases

> **Company-position note (24 August 2026):** This document remains a technical
> product-direction record. It is not the authority for Cyrenza's company
> constitution, internal CRE-expert model, initial client, first design-partner
> assignment, or external claims. Those decisions are controlled by
> [`cyrenza_company_decisions_2026-08-24.md`](./cyrenza_company_decisions_2026-08-24.md).

## Product Definition

Cyrenza's product direction is an end-to-end CRE deal execution and
decision-support system.

It turns a messy deal package into verified, reconciled and decision-ready
work. The core loop is:

`deal intake -> evidence vault -> structured data -> reconciliation -> underwriting -> decision package -> approval record`

Cyrenza is not a generic multi-industry AI platform, a property-management
system, a document chatbot, or a replacement for Excel, ARGUS, Yardi or MRI.

## Product Surface

Every user works inside a deal-centered workspace containing:

- Concierge: the primary conversational entry point.
- Vault: source documents, versions, metadata and evidence lineage.
- Tables: structured CRE data and exception review.
- Workflows: stateful multi-step execution with human checkpoints.
- Artifacts: generated and approved work products.
- Firm knowledge: tenant-scoped underwriting intelligence and precedent.

The product must preserve state across these surfaces. A chat response is not
the final product unless it creates or updates durable structured work.

## Agents And Skills

There is one visible assistant: **Cyrenza Concierge**.

Specialist agents become internal skills. They are not separate user-facing
personalities or an industry marketplace. Initial skills include:

- Deal intake and document classification
- Rent-roll normalization
- Lease abstraction and amendment reconciliation
- T-12 and operating-statement normalization
- Variance and exception analysis
- NOI rebuilding
- Underwriting and scenario analysis
- Debt sizing and credit analysis
- IC memo drafting
- Due-diligence coordination
- CRE market and comparable-property research
- Artifact review and quality control

Each skill has a strict contract:

`inputs -> structured outputs -> validations -> citations -> next step`

The Concierge selects and sequences skills. Workflow state, deterministic
financial functions and approval rules remain outside the language model.

Internal CRE experts develop and validate these contracts, deterministic
methods, evaluation corpora, materiality rules, and capability-readiness gates.
They work on Cyrenza, not on client Deals. They do not perform, review, approve,
clear exceptions for, or manually rescue customer assignments. Unsupported
production must fail explicitly until the product capability is deliberately
improved and re-evaluated.

## Canonical Data Objects

The CRE data model should be organized around:

- Portfolio
- Property and asset
- Deal or financing request
- Source document and document version
- Tenant, lease and amendment chain
- Rent-roll row
- Operating statement and expense line
- Extracted field and source location
- Assumption and scenario
- Underwriting model value
- Variance or exception
- Workflow step and approval
- Artifact and decision record

The source document remains immutable. Derived values are versioned and linked
back to the exact document, page, table, row or cell that supports them.

## Artifacts

Artifacts become structured, versioned CRE work products rather than generic
generated documents.

Core artifact types:

- Deal intake summary
- Document inventory and source map
- Normalized rent roll
- Lease abstract and current-effective lease schedule
- T-12 or operating-statement normalization
- Reconciliation and variance register
- Property operating summary and rebuilt NOI
- Underwriting model
- Sources and uses
- Debt sizing and credit analysis
- Sensitivity and downside analysis
- Investment Committee memo
- Credit memo
- Due-diligence report
- Lender package
- Approval or decision record

Primary outputs are XLSX for models and schedules, DOCX/PDF for decision
memos, and CSV for controlled data export. Interactive tables are first-class
work products, not merely previews of documents.

Every artifact must expose source links, assumptions, unresolved exceptions,
version history and review or approval status.

## Vault

The Vault becomes a CRE evidence system organized as:

`portfolio -> property -> deal -> data room -> documents -> derived work`

The existing storage, access-control and retention foundations remain useful.
The domain layer changes materially:

- CRE metadata is required on documents and derived records.
- Original files are preserved immutably.
- PDF, OCR and spreadsheet extraction are table-aware.
- Lease amendments and versions form an effective-date chain.
- Source locations support page, table, row and cell precision.
- Structured retrieval complements semantic chunk search.
- Document status, extraction status and review status are explicit.

The Vault is the evidence layer for every CRE decision, not just a file shelf.

## Firm Knowledge

Firm knowledge becomes **firm underwriting intelligence**. It includes:

- House underwriting assumptions and buy-box rules
- Preferred memo structures and approval language
- Risk and mitigant taxonomies
- Expense, vacancy and market conventions
- Historical deal precedents
- Prior committee decisions and rationale
- Senior-reviewer corrections
- Approved comparable transactions

Retrieval must remain tenant-, deal- and permission-scoped. Firm knowledge
is a retention and consistency advantage; it must never silently override
deal-specific evidence or become uncontrolled cross-deal memory.

## End-To-End Workflows

### 1. Acquisition Underwriting

Import broker package, create deal workspace, classify documents, extract
rent roll/T-12/leases, normalize data, reconcile conflicts, consolidate
effective lease terms, rebuild NOI, run underwriting and sensitivities, export
the model, generate the IC memo, surface unresolved issues and record the
decision.

### 2. Lease And Rent-Roll Tie-Out

Ingest leases and amendments, produce current-effective abstracts, match them
to rent-roll rows, flag financial and legal variances, quantify impact and
publish a reviewed register.

### 3. Lender Credit Package

Ingest borrower and property materials, rebuild cash flow, size debt to the
binding constraint, stress DSCR/LTV/debt yield, identify collateral and
repayment risks, generate the credit memo and produce a lender-ready package.

### 4. Due Diligence

Create the diligence checklist, map requests to source documents, track missing
items and exceptions, assign review steps, summarize material findings and
produce a decision-ready diligence report.

### 5. Development And Asset Review

Support development feasibility, construction budget review and post-close
asset analysis after the acquisition spine is proven.

End-to-end means Cyrenza carries state and outputs across multiple stages. It
does not mean autonomous legal, valuation or investment judgment. Critical
decisions require explicit human review and approval.

## Integrations

Initial connectors remain deliberately narrow:

- Gmail
- Outlook
- Google Drive
- OneDrive

These cover deal intake and data-room access. File interoperability must cover
Excel, PDF, Word, CSV and ARGUS exports.

Later integrations may include Yardi, MRI, Dealpath, ARGUS workflow support,
licensed market-data providers and property-tax or valuation data. Cyrenza
should integrate with existing CRE systems before attempting to replace them.

## Tabular View

A spreadsheet-like table experience is mandatory. It is required for:

- Rent rolls
- Lease abstracts
- T-12s
- Variance registers
- Underwriting assumptions
- Sources and uses
- Sensitivities
- Diligence checklists

Tables need filtering, sorting, grouping, inline review, source citations,
confidence indicators, exception states and side-by-side source viewing.

## Chat

Chat remains the primary command and reasoning surface, but it is not the
whole product.

The Concierge should turn requests into durable work. For example, a request
to reconcile a rent roll should open the reconciliation workflow and table,
not return an untracked paragraph. Chat explains results, requests missing
inputs and routes approvals; tables, workflows and artifacts perform and
preserve the work.

## Build Order

### Phase 1: Deal Room To Verified Data

Build the deal-centered workspace, CRE Vault metadata, spreadsheet/table
ingestion, typed extraction records, source lineage and the first table views.

### Phase 2: Verified Data To Underwriting

Build deterministic CRE financial functions, rent-roll/T-12/lease tie-out,
variance registers, NOI rebuilding, debt sizing, scenarios and an Excel-native
underwriting output.

### Phase 3: Underwriting To Decision

Build IC and credit memo generation, approval checkpoints, diligence state,
review banners and decision records.

### Phase 4: Firm Intelligence And Integrations

Harden firm knowledge, precedent retrieval, email/drive sync, exports and
customer-specific templates. Add deeper system integrations only where live
customer workflows justify them.

The first complete product slice is **broker package to verified acquisition
underwriting and IC package**. Other workflows expand from this shared spine.

## Non-Goals

Do not build a generic agent marketplace, broad industry support, autonomous
investment decisions, a property-management replacement, a full CRM, or a
large connector catalog before the CRE deal spine is reliable.

## Product Acceptance Bar

Cyrenza is not ready to call a workflow complete until it can:

1. Preserve the original source files and their versions.
2. Produce structured CRE data with field-level source references.
3. Identify and quantify conflicts instead of hiding them.
4. Calculate financial outputs deterministically.
5. Carry state across skills, tables and artifacts.
6. Show unresolved issues and required human approvals.
7. Produce a usable Excel or memo deliverable.
8. Record the final decision and its evidence.
