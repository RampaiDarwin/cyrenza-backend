# Cyrenza Product-Model Reconciliation

**Date:** 27 August 2026
**Company:** Cyrenza, Inc.
**Status:** Qualified by the red-team pressure test below
**Scope:** The role of Deals, the fourth product core, and the authoritative
backend boundary for professional work
**Does not authorize:** A frontend redesign, a schema migration, the removal of
transaction capability, or new public claims

> **Pressure-test qualification:**
> [`cyrenza_work_deals_pressure_test_2026-08-27.md`](./cyrenza_work_deals_pressure_test_2026-08-27.md)
> confirms that Professional Work must become an independent backend authority
> object and that a Deal must not be its universal parent. It does **not** yet
> conclude that the visible launch navigation must immediately replace Deals
> with a link labelled Work. Backend authority, permanent product
> responsibility and acquisition-wedge navigation are separate decisions.

## Executive decision

Cyrenza's permanent fourth **product responsibility** should be professional
production, not transaction management. Professional Work must therefore be an
independent authoritative backend object. Whether the first acquisition-focused
navigation should label that responsibility `Work` or remain Deal-forward is a
separate, unproven launch decision.

This is not a change from a CRE product to a generic work product. It is the
opposite. Professional Work is the durable home of a bounded CRE instruction
and the source-connected production Cyrenza undertakes to fulfil it.

`Deals` remains a first-class CRE domain object. A Deal represents a proposed,
active, completed, or abandoned transaction or capital episode that changes
rights, money, occupation, security, or control. A Deal can be the subject of
several bodies of Work. It does not contain all CRE, own all professional work,
or deserve to be the platform's universal interaction model.

The four product responsibilities become:

| Core | Permanent responsibility |
| --- | --- |
| **Home** | Speak to Cyrenza: ask, instruct, investigate, continue, and direct work. |
| **Work** | Return to consequential CRE work that Cyrenza is producing or has produced. |
| **Vault** | Preserve and inspect the firm's canonical evidence. |
| **Firm Intelligence** | Govern the firm's Standards, Precedent, and Performance Learning. |

The authoritative loop is:

```text
Instruction
    -> Professional Work
        -> one or more CRE subjects
        -> evidence and effective facts
        -> reconciliation, calculation and findings
        -> reviewable work products
        -> professional review and acceptance
        -> human authority where a decision is required
        -> retained decision basis and later outcome
```

A Deal appears in this loop only when the instruction concerns an actual
transaction or capital episode.

## 1. What went wrong

The company thesis was clear: Cyrenza should perform and preserve professional
production between a client's instruction and its professional judgment and
authority.

The first commercial wedge was also reasonable: single-asset acquisition
underwriting reconstruction for principal CRE investors.

The mistake was allowing that first transaction-bound assignment to become the
universal product ontology.

The sequence was:

1. The initial offer concerned an acquisition Deal.
2. Evidence, analysis, diligence, outputs and decisions were built around the
   Deal because that was correct for the wedge.
3. Professional Work was introduced as a conceptually separate axis.
4. The database nevertheless made every authoritative Work record a mandatory
   child of a Deal.
5. Other CRE work was then made to resemble a Deal so it could use the same
   production machinery.
6. The frontend exposed the resulting hierarchy as Deals, Position, Work, Deal
   Room and Decisions.

This made the implementation internally coherent while making the product
thesis increasingly unclear.

The result is exactly the failure the founder identified: software placed over
the existing CRE process. The user is shown the transaction record, workflow
position, document room, component state and decision machinery before the
system has made the work itself feel primary.

## 2. The real-world distinction

Commercial real estate is not synonymous with Deals.

CRE concerns the creation, use, operation, financing, ownership, adaptation
and transfer of legally defined interests in land and buildings. Some of that
activity occurs through transactions. Much of it occurs between transactions.

### Property

An enduring physical, legal and economic subject. It survives multiple owners,
loans, leases, projects and transactions.

### Deal

A bounded episode that changes a CRE position. Examples include an acquisition,
sale, financing, recapitalisation, lease execution or other negotiated transfer
of rights, money, occupation, security or control.

### Project

A coordinated change to the physical asset. Development, repositioning, major
capex and fit-out have programme, cost, commitments, changes and completion
state that can outlive or operate independently of one transaction.

### Lease or loan position

An enduring body of rights and obligations. Execution may occur in a Deal, but
administration, amendments, notices, covenants, payment, compliance and expiry
continue after that Deal closes.

### Professional Work

A bounded instruction to establish, reconcile, analyse, find, produce and
preserve something professionally useful. It can concern a Deal, Property,
lease, loan, project, vehicle, collection of subjects, document set, market, or
other CRE question.

Professional Work is the common production object. A Deal is one possible
subject of that work.

## 3. Representative-instruction test

The correct product object is revealed by starting with what the professional
needs accomplished, not by starting with the records Cyrenza already stores.

| Professional instruction | Primary authoritative subject | Is a Deal inherently required? | What Cyrenza should produce | What remains with the professional or firm |
| --- | --- | --- | --- | --- |
| Screen an acquisition opportunity | proposed transaction, Property or property group | Yes, once the opportunity is confirmed as a transaction | identity, evidence position, screening economics, criteria result and material gaps | strategic fit and decision to advance or pass |
| Reconstruct acquisition underwriting | acquisition Deal and Properties | Yes | reconciled source facts, deterministic underwriting, exceptions, model and memo | assumptions, risk appetite, negotiation and capital authority |
| Compare lender terms for a live financing | financing transaction, Properties and proposed loan terms | Usually | term comparison, proceeds, all-in cost, covenants and recommendation basis | relationship, structure, exceptions and lender selection |
| Test quarterly loan covenants | existing loan, collateral Property and reporting period | No new Deal | evidence-bound covenant calculations, headroom and exceptions | waiver, cure, certification and lender communication |
| Establish current-effective lease terms | lease, premises, Property and amendment chain | No | controlling terms, exact sources, conflicts and abstract | ambiguous intent, legal interpretation and reliance decision |
| Compare proposals for a new lease or renewal | lease transaction and alternatives | Yes | economic comparison, controlling assumptions, obligations and draft recommendation | operational suitability, negotiation and execution authority |
| Reconcile recoverable operating expenses | leases, Property, expense period and accounting evidence | No | lease-specific inclusions, exclusions, caps, allocation and reconciliation | disputed interpretation, tenant communication and settlement |
| Explain monthly or quarterly operating variance | Property and reporting period | No | reconciled actual-versus-budget/plan position, causes and material exceptions | operational cause, intervention and spend authority |
| Reforecast an asset business plan | Property, ownership strategy and forecast horizon | No | current position, scenarios, capex/leasing alternatives and forecast | strategy, risk appetite and allocation of capital |
| Review a development draw | project, budget, commitments, loan and draw period | No new Deal per draw | progress, changes, eligible costs, cost-to-complete, funding and exceptions | certification, change approval and release of funds |
| Evaluate development feasibility | site, project and proposed capital structure | A related acquisition/financing Deal may exist, but is not the project itself | sources and uses, programme, lease-up, scenarios, return and risk | design, delivery, entitlement and capital decisions |
| Perform a valuation | Property or interest, valuation date and purpose | No | evidence, comparable adjustments, cash-flow basis, assumptions and value indications | valuation judgment and regulated sign-off where applicable |
| Decide hold, sell, refinance or redevelop | Property, ownership position and strategy horizon | No at the start | current position, alternatives, consequences and recommendation basis | strategic choice and authority; the choice may create a new Deal |
| Compare disposition bids | disposition Deal and bidder proposals | Yes | net proceeds, conditions, certainty, timing and execution-risk comparison | counterparty judgment, negotiation and buyer selection |
| Assess a distressed loan | loan/security position, borrower, collateral and remedies | Not necessarily a new transaction | current position, recovery alternatives, time, cost and loss scenarios | legal strategy, conduct, negotiation and enforcement authority |
| Prepare investor or lender reporting | vehicle, portfolio/property set and reporting period | No | reconciled metrics, variance, narrative, evidence and disclosure checks | materiality, certification and release |
| Compare performance across a property group | Properties, periods and governing definitions | No | comparable metrics, definition alignment, outliers and explanations | portfolio interpretation and allocation decisions |
| Research a market and draft a note | market/topic, purpose and cited sources | No | cited research, analysis and draft work product | reliance, interpretation and external release |

The matrix disproves two universal rules:

1. authoritative CRE work does not always belong to a Deal; and
2. work that later leads to a Deal should not require that Deal to exist first.

It also proves why `Work` is not generic. Every row has CRE-specific subjects,
evidence contracts, definitions, calculations, exception logic, outputs and
authority boundaries.

## 4. What Cyrenza is solving

The problem is not that CRE firms lack databases, document stores, accounting
systems, Deal trackers, valuation models or task tools.

The problem is that professionals still have to convert fragmented evidence
into a current, defensible position and a reviewable work product for a specific
instruction.

Cyrenza should take responsibility for the supported production acts:

1. **Frame** — establish purpose, subject, scope, exclusions, cutoff and output.
2. **Establish** — determine source facts, controlling terms and relationships.
3. **Reconcile** — resolve definitions, timing, authority and conflicts.
4. **Analyse** — execute deterministic calculations, assumptions and scenarios.
5. **Find** — identify material implications, gaps, risks and choices.
6. **Produce** — prepare schedules, models, comparisons, reports and decision
   materials.
7. **Preserve** — retain the evidence, corrections, accepted work, authority and
   later outcome necessary for continuity.

The professional should not operate extraction pipelines, component graphs,
model confidence scores, background jobs or row-by-row successful production.

The professional remains responsible for:

- commercial purpose and desired outcome;
- supplied or approved assumptions;
- genuinely ambiguous commercial intent;
- experience, negotiation and institutional risk appetite;
- materiality and requested correction;
- communication with counterparties and authorities;
- work acceptance; and
- legal, credit, investment and governance authority.

## 5. Why Work is the correct fourth core

The company constitution says the unit of value and sale is completed,
reviewable professional work and production capacity. The product should make
that unit first-class.

Work earns a permanent home because it is:

- consequential and durable beyond one conversation;
- the thing the customer delegates and pays Cyrenza to produce;
- the common object across transaction and holding-period activity;
- where evidence, calculations, findings and outputs become one reviewable
  professional body of work;
- the boundary at which Cyrenza's production responsibility can be defined and
  measured; and
- what the professional must be able to return to, challenge, accept, reuse and
  explain afterward.

`Work` must not become:

- a task manager;
- a generic project board;
- an employee-utilisation system;
- a list of agents or tools;
- a workflow builder;
- a container of empty component tabs; or
- a queue the customer must manually orchestrate.

A Work record exists because Cyrenza is producing a defined professional
outcome. The visible object is the workpaper and its result, not Cyrenza's
internal execution plan.

The name `Work` remains a user-language hypothesis that should be tested, but
the architectural responsibility is no longer a hypothesis. Whether the final
label is Work, Assignments, Workpapers or another plain term, the fourth core
must own professional production rather than transactions.

### 5.1 Alternatives pressure test

| Candidate fourth core | What it gets right | Where it fails as the permanent core | Verdict |
| --- | --- | --- | --- |
| **Deals** | CRE-native transaction identity; useful origination, commercial stage, counterparties and authority | excludes or distorts holding-period, reporting, lease-administration, valuation, research and recurring production; encourages pipeline management | Keep as a domain object, not the universal core |
| **Properties / Assets** | enduring anchor across transactions and performance | excludes pre-Property mandates, loans, leases, vehicles, development projects, multi-subject work and research; risks becoming property/asset-management software | Keep as subjects, not the fourth core |
| **Positions** | expresses the current legal, economic, capital and institutional state | abstract client language; tends toward a database/read-model; does not itself represent the work Cyrenza was asked to deliver | Use as a composed result inside Work |
| **Matters** | broad enough for transactions and non-transaction engagements | professional-services/case-management language; can become an administrative folder around work rather than the work product itself | Possible label only if customer research strongly supports it |
| **Projects** | handles coordinated change and long-running production | conflicts with development-project meaning and invites task/project-management behaviour | Keep for physical-development subjects where needed |
| **Work** | matches the unit of sale, company promise and the thing the professional delegates, reviews and reuses; supports any valid CRE subject | can sound generic if assignment types, evidence, calculations and outputs are not deeply CRE-native | Correct architectural responsibility; protect it with CRE contracts |

### 5.2 Why Home cannot absorb Work

Conversation is an interaction medium, not the authoritative professional
record. A chat turn can answer a question or help shape an instruction, but
consequential Work needs independent identity, scope, sources, versions,
corrections, review, acceptance and later reuse.

Therefore:

```text
Not every conversation becomes Work.
Not every Work record has a Deal.
Every consequential assignment that Cyrenza undertakes becomes durable Work.
```

## 6. The proper role of Deals

Deals should remain real, deep and unmistakably CRE.

A Deal owns only transaction-specific position:

- transaction type and commercial status;
- participating Properties, interests and counterparties;
- origination context;
- proposed consideration or capital terms;
- transaction-specific dates and conditions;
- evidence and Work related to the transaction;
- transaction authority gates and decisions; and
- close, lapse, withdrawal or other outcome.

A Deal does not own:

- every instruction concerning a related Property;
- all later reporting and performance work;
- every lease or loan obligation after execution;
- a development project's entire life merely because land was acquired;
- the firm's canonical evidence;
- the user's conversation;
- all professional outputs; or
- the universal lifecycle of CRE.

Deals can therefore be created, searched, inspected and referenced without
requiring a permanent top-level Deal-management product. They can appear:

- as Work subjects;
- in assistant answers and comparisons;
- in a transaction-focused view within Work;
- from a Property, lease, loan or project context;
- in Vault relationships;
- as Deal Precedent in Firm Intelligence; and
- through direct durable links.

Removing Deals from top-level navigation would not delete Deals. It would stop
making transaction management the public definition of Cyrenza.

## 7. What the current implementation proves

The current implementation contains substantial, valuable production machinery.
The problem is its ownership boundary.

### 7.1 The database makes Work subordinate to Deals

`PropertyRow` correctly represents an asset that may participate in many Deals.
`DealRow` correctly describes itself as a transaction or financing record.

At the time of this research, the now-removed Deal-owned assignment projection
described a bounded instruction "inside a Deal" and required a non-null
`deal_id` with cascading deletion. Its revision, subject and component records
repeated the mandatory Deal ownership.

Consequences:

- deleting a Deal can delete the authoritative Work that depended on it;
- a Property, lease or document can be the declared Work subject only after a
  Deal already owns the Work;
- workspace-wide Work cannot be queried authoritatively without traversing
  Deals; and
- a Deal is not merely context—it is the database parent of production.

### 7.2 The taxonomy mixes different kinds of things

The current eight `deal_type` values combine:

- transactions: acquisition, refinance, lease transaction and disposition;
- a capital-advisory mandate: debt placement;
- a project lifecycle: development;
- a distressed position and strategy: workout; and
- a professional instruction: asset review.

The implementation then gives every value a commercial Deal stage sequence,
default assignment, default analysis and default decision label.

This is not merely imperfect naming. It causes subject, work, process and
authority to collapse into the Deal axis.

### 7.3 The assistant requires an active Deal for authoritative work

The `professional_work` assistant tool refuses to operate without an active
Deal. The Property surveillance tool also begins by resolving a Property
through the active Deal. Tabular uses Deal-scoped routes and Deal documents.

The assistant can produce conversation-level working material outside a Deal,
but promotion to authoritative Professional Work re-enters the mandatory Deal
hierarchy.

This creates an artificial threshold:

```text
Outside a Deal: conversational or draft material
Inside a Deal: governed professional work
```

Professional authority does not depend on whether the instruction happens to
be transactional. A quarterly covenant test can require more governance than
an early opportunity screen.

### 7.4 Holding-period production is forced back through Deals

Property performance periods correctly persist on the Property, but each
period requires a Deal-bound `professional_work_id`. A surveillance review also
requires that Work plus a baseline Deal and analysis run. When it identifies a
new need, it can create an `asset_review`, `refinance` or `workout` Deal.

The result is a circular model:

```text
Property performance
    -> Deal-owned Work
        -> surveillance
            -> another Deal
```

The correct model is:

```text
Property performance
    -> Property-scoped Work
        -> surveillance result
            -> human-authorized transaction Deal only when action requires one
```

### 7.5 The APIs and frontend expose the database hierarchy

Professional Work, Tabular, analysis, diligence, evidence intelligence,
deliverables and decisions are overwhelmingly routed under `/deals/{deal_id}`.
The frontend has hundreds of Deal-scoped API references and permanent paths for
Deal position, Work, Deal Room and Decisions.

The Deal landing then composes:

- transaction identity;
- headline economics;
- properties and subjects;
- origination;
- participants;
- critical dates;
- current Work;
- material attention;
- decision position; and
- recent activity.

The individual Work screen is already closer to the correct product. It exposes
the instruction, scope, source cutoff, attention, professional sections, sources
and authority boundaries. But it is reachable only as a child of a Deal and
still renders internal assignment and review state too prominently.

## 8. The corrected authoritative model

### 8.1 Professional Work becomes independent

The base record should become `ProfessionalWorkRow`, owned by tenant and
workspace—not by a Deal.

It should retain:

- assignment type;
- title, purpose and instruction;
- scope, exclusions and expected output;
- evidence cutoff and due date where relevant;
- production status and material attention;
- client owner/reviewer where applicable;
- versioned scope;
- work acceptance; and
- measured production/evaluation state.

### 8.2 Subjects become first-class links

Every Work record has one or more typed subject links. Initial subject families
should cover the records already materially supported or required:

- Deal/transaction;
- Property;
- Property group;
- lease;
- Deal or Vault document set;
- loan/security position;
- development/project;
- entity or vehicle;
- reporting period; and
- market/topic where the work is research rather than authoritative Deal work.

Subject support should be added only when Cyrenza has evidence, calculations
and outputs appropriate to that subject. A generic polymorphic link is not
itself product depth.

### 8.3 Native production components belong to Work

The following records should be owned primarily by Professional Work:

- document interpretation performed for the instruction;
- Tabular Reviews;
- native CRE schedules;
- reconciliation and variances;
- deterministic analysis and valuation;
- diligence/material findings; and
- produced deliverables and their acceptance.

`deal_id` may remain as an optional denormalized or relational context during
migration, but it must no longer be the authority boundary for these records.

### 8.4 Evidence stays canonical in Vault

Vault files remain canonical. Work links to the exact file versions and source
locations it used. A Deal may have a filtered evidence view, but `DealDocument`
must not be the only route through which a file can become governed CRE
evidence.

The required relationship is:

```text
Vault file/version
    -> interpreted evidence
        -> one or more Work evidence links
        -> optional subject links, including Deal
```

### 8.5 Authority remains independent

Work review, output acceptance and institutional authority remain separate.

A Decision gate should bind:

- the subject and decision being requested;
- the Work and output versions considered;
- effective Firm Standards and authority policy;
- recorded approvals, conditions and exceptions; and
- the final human decision.

Transaction authority can reference a Deal. Operational, policy, reporting,
lease, project and other authority should not require manufacturing a Deal.

### 8.6 Conversations gain composable context

A conversation should not have only one optional active `deal_id` as its
professional context. It needs durable, authorized context links capable of
referencing:

- Work;
- Deal;
- Property or Property group;
- lease;
- Vault files;
- Firm Standards and Precedent; and
- other supported subjects.

The user should not have to configure these links manually when the instruction
is unambiguous. Cyrenza resolves them, exposes the context it is using, and asks
only one material clarification when necessary.

## 9. Corrected product behaviour

### Home

Home remains the universal Cyrenza assistant. The user can ask a CRE question,
research, inspect firm information, analyse files, draft working material, or
delegate consequential Work.

Cyrenza promotes a conversation into authoritative Work only when the user has
asked for bounded professional production or deliberately saves/promotes the
result.

### Work

Work is the durable professional-production environment. It contains the named
instruction and one coherent workpaper. It is not pre-populated with Tabular,
Analysis, Diligence and Deliverables tabs.

The workpaper contains only the professional sections required by the
instruction, named for the actual CRE work. A lender comparison appears as a
lender comparison. A rent-roll reconciliation appears as a rent-roll
reconciliation. Component names remain backend implementation details.

### Vault

Vault remains the evidence environment. Files can exist before a Deal or Work
record and can support many subjects and bodies of Work without copying.

### Firm Intelligence

Firm Intelligence remains the governed institutional layer. Accepted Work and
human decisions can create Precedent or candidate learning. They never silently
create a Firm Standard.

### Deals

Deals remain inspectable transaction records and rich assistant context. A
transaction-focused collection may exist inside Work or through a direct view,
but the customer is not asked to manage Deals as the main product in order to
receive production capacity.

## 10. What must not be lost

This correction does not discard the strongest parts of the existing system.
Keep and deepen:

- automatic and manual Deal creation for real transactions;
- Property and multi-Property links;
- CRE document classification and evidence contracts;
- exact provenance and admission gates;
- governed Tabular;
- deterministic transaction calculations;
- material findings and exception ownership;
- native XLSX, DOCX and PDF production;
- work scope, revisions, review and acceptance;
- human Decision authority;
- Firm Standards, Precedent and Performance Learning;
- tenant isolation, RLS, audit and durable execution; and
- the current acquisition design-partner wedge.

The correction changes ownership and composition. It does not replace CRE
depth with generic abstraction.

## 11. Implementation order

No final frontend should be implemented against the current Deal-owned
production contract.

### Phase 0 — lock the constitution

1. Mark this decision against the superseded transaction-first product docs.
2. Keep the first commercial offer unchanged: acquisition underwriting
   reconstruction remains a valid Deal-bound Work type.
3. Define `Work` as the unit of product value and `Deal` as one subject family.
4. Freeze new Deal-owned production models until the ownership migration is
   complete.

### Phase 1 — separate the backend authority boundary

1. Introduce workspace-owned `ProfessionalWorkRow` and versioned Work state.
2. Replace mandatory Deal ownership with typed Work subject links.
3. Add workspace-wide Work list, create, inspect, update and workpaper APIs.
4. Make the assistant's `professional_work` tool resolve subjects without an
   active Deal.
5. Add composable conversation context links.

### Phase 2 — move production under Work

1. Make Tabular Work-owned and allow Deal, Property, lease, document-set and
   research sources where supported.
2. Make analysis and valuation Work-owned with an explicit method and subject,
   not only a `deal_type` switch.
3. Make diligence findings and deliverables Work-owned.
4. Add Work evidence links directly to canonical Vault files and versions.
5. Retain Deal-filtered aliases only for compatibility and transaction views.

### Phase 3 — correct continuing CRE work

1. Attach performance periods and surveillance to Property-scoped Work.
2. Treat loans, leases and projects as enduring subjects where current
   capability requires them.
3. Use accepted baseline Work/analysis as the comparison source; do not require
   every baseline to be a Deal merely for relational access.
4. Create a new Deal only after a human authorizes an actual transaction or
   capital episode.

### Phase 4 — generalize authority and learning

1. Bind Decision gates to subject plus exact Work/output versions.
2. Keep optional Deal linkage for transaction authority.
3. Allow accepted non-transaction Work and outcomes to contribute governed
   Performance Learning and candidate Standards.

### Phase 5 — regenerate and prove contracts

1. Rebuild the clean baseline database required by the repository policy.
2. Regenerate OpenAPI and frontend types.
3. Create a populated acceptance workspace through authoritative APIs.
4. Prove both Deal-bound and non-Deal Work end to end.
5. Only then implement the final product experience.

## 12. Required end-to-end proof

The corrected model is not complete until all of the following work without
frontend assembly of professional truth:

### Transaction-bound proof

```text
Acquisition instruction
-> confirmed Deal and Properties
-> Vault evidence
-> Work
-> source-linked schedules
-> deterministic underwriting
-> material findings
-> native work product
-> work acceptance
-> human investment decision
-> Deal Precedent
```

### Non-transaction Property proof

```text
Quarterly reporting package
-> existing Property and loan context
-> Property-scoped Work, no new Deal
-> evidence interpretation
-> actual-versus-budget and covenant tests
-> material exceptions
-> reviewed report
-> human certification or action
-> Performance Learning
-> optional human-authorized refinance/workout Deal
```

### Lease proof

```text
Base lease and amendments
-> lease-scoped Work, no Deal required
-> current-effective terms with exact sources
-> professional review
-> accepted lease abstract
-> later renewal instruction
-> new lease transaction Deal only when negotiation begins
```

### Cross-subject Tabular proof

```text
Compare lender terms / leases / Properties / reports
-> Work with an explicit collection of subjects
-> Vault, Firm Intelligence and permitted external evidence
-> source-verified cells and deterministic calculations
-> exception-first review
-> accepted comparison and governed output
```

## 13. Acceptance gates

The product-model migration is accepted only when:

- Professional Work can exist without a Deal.
- A real Deal can still contain and surface all transaction-related Work.
- No user must create a fake `asset_review` Deal to perform operating or
  surveillance work.
- Tabular, analysis, findings and outputs attach authoritatively to Work.
- Vault evidence can support Work without first becoming a Deal document.
- The assistant can scope and continue Work from Home without an active Deal.
- Work review and output acceptance remain distinct from human authority.
- A Deal is created only through an authenticated action for a real transaction
  or capital episode.
- The acquisition end-to-end journey remains intact.
- At least one holding-period and one lease instruction complete without a Deal.
- Accepted Work and outcomes remain source-connected and tenant-isolated.
- No frontend screen must understand component ownership or assemble the
  authoritative workpaper itself.

## 14. What still requires field validation

The architectural conclusion is grounded in the company constitution, the CRE
industry anatomy, and the current implementation trace. It does not replace
customer discovery.

The following must be tested with real CRE professionals and completed work:

- whether `Work` is the clearest visible label;
- which Work collection views matter enough to expose;
- which subject language differs by investor, lender, developer, occupier and
  adviser;
- where a professional expects to enter or return to a transaction record;
- the first non-transaction assignment customers will delegate;
- acceptable residual review effort and exception rates;
- how firms distinguish preparer review, work acceptance and formal authority;
- which outputs must remain native Excel, Word or PDF;
- willingness to pay for completed Work rather than seats; and
- what responsibility customers expect Cyrenza to assume contractually.

These questions should affect vocabulary, commercial scope and maturity. They
should not reverse the fundamental separation between Work and Deal.

## 15. Final product statement

Cyrenza is not a Deal database with AI placed over it.

Cyrenza is the CRE professional-production system through which a firm can give
an instruction, provide or connect the evidence, receive reviewable work,
exercise professional judgment and authority, and preserve a reliable basis
for what happens next.

Deals are vital when the work concerns a transaction. Work is vital every time
Cyrenza fulfils the company promise.

That is why Work—not Deals—must own the fourth core.

## Evidence base

This decision reconciles:

- `docs/strategy/cyrenza_company_decisions_2026-08-24.md` — the locked company
  definition, unit of value, responsibility and first offer;
- `docs/research/cre_industry_study_2026-08-27/` — the 55-source CRE industry
  anatomy and its explicit fourth-core test;
- `docs/research/cyrenza_product_truth_audit_2026-08-21.md` — the earlier audit
  that identified subject/assignment/authority collapse but retained Deals as a
  transaction-first release hypothesis;
- `docs/product/deals_product_composition_2026-08-22.md` — the later
  transaction-first composition that hardened the hypothesis into a product
  contract;
- `cyrenza/models.py` — the mandatory Deal ownership of Professional Work and
  most native production records;
- `cyrenza/cre/taxonomy.py` — the mixed Deal taxonomy and Deal-derived assignment
  defaults;
- the former model-facing Work tool and the Property surveillance capability —
  the active-Deal requirement then present in the assistant capability layer;
- `cyrenza/routers/cre_professional_work.py` and the other `cre_*` routers — the
  Deal-scoped API ownership boundary; and
- the frontend product routes, Deals experience loaders and Deal components in
  `/Users/tumelorampai/Cyrenza-Platform-Vite/apps/workspace/src/` — the visible
  transaction hierarchy produced by that backend model.
