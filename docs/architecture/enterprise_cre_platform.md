# Enterprise CRE Platform Architecture

**Status:** Target architecture
**Product:** Cyrenza
**Architecture style:** Modular monolith

> **Company-category boundary:** This target defines the product architecture,
> not Cyrenza's company category, commercial promise, or external claims. Those
> are controlled by
> [`../strategy/cyrenza_company_decisions_2026-08-24.md`](../strategy/cyrenza_company_decisions_2026-08-24.md).

## Product Definition

Cyrenza's product is an enterprise CRE production system powered in part by
AI. It brings transaction documents, reviewed data, analysis, decisions, and
firm intelligence into one controlled system.

The four user-facing sections are:

- **Home**: Cyrenza and conversation history.
- **Deals**: the authoritative transaction record and execution surface.
- **Vault**: firm and Deal source documents.
- **Firm Intelligence**: approved reusable institutional knowledge and actual
  outcomes.

These are presentation boundaries, not four backend products.

## Engineering Hierarchy

1. CRE domain state is authoritative.
2. Deterministic services calculate and transition that state.
3. Evidence, authorization, and professional review control every material
   result.
4. AI interprets, retrieves, drafts, and coordinates controlled skills.
5. The interface exposes work and decisions, not internal AI machinery.

## Product Modules

The backend has seven logical modules:

| Module | Owns |
|---|---|
| Identity and access | firms, users, memberships, roles, walls, privileged access |
| Deals | properties, transactions, participants, lifecycle, review and approvals |
| Document intelligence | secure ingestion, OCR, classification, extraction and normalization |
| CRE execution | reconciliation, diligence, underwriting, scenarios, decisions and outcomes |
| Retrieval and intelligence | Vault search, Deal context, precedents and Firm Intelligence |
| Cyrenza assistant | intent, authorized context, CRE skill selection and action coordination |
| Platform operations | audit, privacy, observability, retention, integrations and deployment |

These are code ownership boundaries inside one application. They are not
microservices or internal HTTP services.

## Authoritative Domain

The minimum authoritative model contains:

- Firm, user, identity and membership
- Property, Deal and Deal participant
- Vault file, document version and Deal document
- Extracted fact and source location
- Rent-roll entry, lease record and operating-statement line
- Variance and diligence issue
- Underwriting run, scenario, assumption and calculated result
- Decision package, approval checkpoint and final decision
- Actual outcome and Firm Intelligence record
- Conversation, assistant action and audit event

Generic agent, workflow, memory, corpus, batch, and knowledge records are not
domain primitives. They remain only where a concrete product capability needs
their behavior.

## State Ownership

Models may suggest values and actions. They may not own:

- Deal identifiers or transaction state
- approved extracted facts
- financial calculations
- permissions or ethical-wall decisions
- approval authority
- retention and deletion state
- final investment or credit decisions
- audit history

Those responsibilities belong to deterministic domain services and authorized
professionals.

## Primary Transaction Flow

1. Create a property and Deal.
2. Upload documents into Vault quarantine.
3. scan, classify, parse, OCR, and extract source-linked information.
4. Review and approve normalized Deal tables.
5. Reconcile sources and create material diligence issues.
6. Resolve, waive, or explicitly accept blocking issues.
7. Run deterministic underwriting from approved inputs.
8. Review scenarios, assumptions, calculations, and evidence.
9. Generate the decision package and record approval checkpoints.
10. Record the final decision and eventual actual outcome.
11. Promote approved, reusable knowledge into Firm Intelligence.

Home may initiate these operations, but Deals remains authoritative.

## Skill Execution Contract

Cyrenza exposes one assistant. Internal CRE skills declare:

- required Deal and document context
- required authorization
- input and output schema
- read, draft, mutate, external, or irreversible capability
- deterministic service invoked
- evidence requirements
- confirmation and approval requirements
- idempotency behavior
- audit event

The assistant never asks a model to guess a Deal ID or permission. Consequential
actions require structured confirmation and are persisted through domain
services.

## Architectural Constraints

- Preserve one backend codebase and one data model.
- Prefer PostgreSQL transactions over distributed coordination.
- Use asynchronous jobs only for genuinely long-running work.
- No feature exists only as a prompt, comment, flag, or empty directory.
- No subsystem is retained solely because it was expensive to build.
- Complexity must be justified by measured CRE quality, security, reliability,
  or customer requirements.
