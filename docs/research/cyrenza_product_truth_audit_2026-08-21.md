# Cyrenza Product Truth Audit

**Date:** 21 August 2026  
**Status:** Evidence-backed product correction; implementation hold point  
**Scope:** Home, Deals, Vault, Firm Intelligence, professional production, and
the backend domain boundaries that shape the frontend

## 1. Executive conclusion

The concern is valid. Cyrenza's CRE depth and four-core architecture are not
the problem. The specific defect is that one backend production sequence was
being presented as the universal Deal interaction model.

The platform currently treats one `Deal` as all of the following at once:

- the commercial transaction;
- the CRE subject being analysed;
- the workflow;
- the container for every professional assignment;
- the location of every review surface;
- the holder of one final analysis and decision; and
- the bridge to post-close Property performance.

That collapse creates false universal rules: every Deal follows one linear
spine, has one Property, needs the same four environments, runs the same three
scenarios, and ends in one final approval package. It does not establish that
Deals is the wrong core or that Cyrenza needs a Property/Portfolio product.

Those rules are not supported by CRE practice.

The evidence supports a different ontology:

```text
CRE subject
Property, portfolio, loan, lease, development, or transaction

        +

Professional assignment
The bounded work requested, scope, sources, deliverable, and acceptance standard

        +

Institutional authority
The policy, approval gate, decision-maker, exception, and audit record
```

A Deal remains an important CRE object. It should stop pretending to be the
complete interaction model.

### Product-scope boundary

The existence of enduring Property or Portfolio state does **not** establish
that Cyrenza should expose another product core, become an asset-management
suite, or make users navigate a Property workspace after every transaction.
That would be a separate product decision and currently remains unproven.

For the transaction-first product, the visible four-core architecture remains:
Home, Deals, Vault, and Firm Intelligence. Enduring source and outcome state may
exist underneath those cores without creating another customer-facing system.
Backend completeness must not be used as an excuse to expand the interface.

## 2. What the evidence establishes

### Professional work starts with an instruction, not a software module

RICS requires professional work to establish the scope and nature of the
service, limitations, due diligence, assumptions, responsible parties,
timescales, and deliverable expectations. The exact assignment may range from a
single asset to a substantial portfolio.[^rics-engagement][^rics-red-book]

This supports a first-class professional assignment or work product in
Cyrenza. It does not support forcing every request through a universal Deal
workflow.

### Institutional transactions are iterative and have multiple gates

Invesco describes formal screening, preliminary Investment Committee approval
before significant diligence, and final approval after diligence. Brookfield
describes a preliminary committee memo that evolves as confirmatory diligence
is completed. These are not one end-stage Decision screen.[^invesco][^brookfield]

Development is also not a short variation of acquisition. ULI describes a
multi-stage process from idea inception and feasibility through commitments,
construction, opening, and ongoing asset or portfolio management.[^uli]

### CRE workflows differ materially by context

RICS technical due diligence changes according to acquisition, financing,
occupation, disposal, refurbishment, development, asset class, jurisdiction,
and the client's brief.[^rics-tdd]

OCC guidance treats CRE credit as underwriting plus policy, exceptions,
documentation, ongoing monitoring, and risk review. Workout guidance requires
a new analysis of borrower capacity, guarantor support, collateral, alternatives,
and recovery—not merely rerunning origination underwriting.[^occ-cre][^fdic-workout]

### A Deal Room has an established market meaning

In real-estate transactions, a deal room or virtual data room is the controlled
document and evidence environment used for due diligence, access, versions, and
sharing. It is not the umbrella name for structured schedules, reconciliation,
diligence issues, configurable Tabular Reviews, analysis, and governance.[^intralinks]

### Firm standards are governed policy, not observations from one Deal

CalPERS and CalSTRS publish structured, approved investment policies containing
objectives, allocation ranges, benchmarks, risk controls, governance, and
delegated authority. OCC guidance similarly expects clear, measurable lending
standards, approval procedures by size and type, exception controls, and
ongoing policy oversight.[^calpers][^calstrs-policy][^calstrs-delegation][^occ-cre]

One Deal's assumptions, metrics, conditions, and risks are precedent. They do
not automatically become the firm's playbook.

### Tabular is a professional review surface, not the Deal itself

Legora's Tabular Review and Hebbia's Matrix both represent saved, configurable
work over a selected source set, with rows, user-defined questions or columns,
citations, collaboration, and reusable patterns. A single matter can therefore
have several different reviews. Cyrenza's CRE advantage should be native row
subjects—leases, tenants, units, loan terms, bids, draws, covenants—not the
assumption that the whole Deal has one table.[^legora][^hebbia]

## 3. Assumption register

The following register distinguishes CRE truth from Cyrenza product hypothesis.

| Current assumption | Evidence status | Verdict |
|---|---|---|
| Home, Deals, Vault, and Firm Intelligence must be the four permanent cores | Product hypothesis | Coherent for a transaction-first product, but not proven as the permanent full-lifecycle navigation. |
| A Deal is a durable transaction record | Supported | Keep. This is a strong CRE-native object. |
| One Deal concerns exactly one Property | Contradicted | Portfolio and multi-property transactions are normal. Replace the singular ownership boundary with subject links. |
| Every professional assignment in the transaction-first release belongs to a Deal | Supported as product scope | Keep the release narrow. Non-transaction assignments are future scope, not evidence that the current product needs another core. |
| Every Deal follows one linear intake-to-decision spine | Contradicted | Real processes are iterative, Deal-specific, and often have preliminary, conditional, and final gates. |
| Every Deal should always show Brief, Deal Room, Analysis, and Decision | Product hypothesis, weakened by evidence | This mirrors backend stages more than the professional's immediate job. It should not remain locked. |
| Brief must be a separate environment | Unsupported | A live Deal summary is valuable, but it can be the Deal landing state rather than a permanent module. |
| Deal Room should contain Sources, native schedules, Tabular, Reconciliation, and Diligence | Contradicted | Deal Room should mean the Deal's controlled evidence room if the term is retained. |
| One Deal has one Tabular table | Contradicted | A Deal can have many saved reviews with different source sets, row subjects, questions, purposes, and owners. |
| Tabular belongs in Vault | Contradicted | Vault owns evidence. A saved review is professional work linked to its CRE subject and source set. |
| Native CRE schedules can provide governed inputs to calculations | Supported | Keep, with explicit promotion and review controls. |
| Every analysis needs exactly Base, Downside, and Upside | Contradicted | Scenario requirements must come from the assignment, Deal type, and firm policy. Some work compares bids, lenders, remedies, or consent terms instead. |
| Every formal decision requires an approved deterministic analysis run | Contradicted | Some decisions are screening, diligence, consent, policy-exception, lease, closing, or operational decisions. Required evidence and analysis are policy-specific. |
| A Deal has one final Decision package | Contradicted | Transactions commonly have multiple approval gates and evolving decision materials. |
| Every approval requires someone other than the preparer | Contradicted | Human authority is universal; independence is policy-, conflict-, size-, and risk-dependent. |
| The universal Deal stages are intake, screening, underwriting, due diligence, committee, approval, and closing | Partially supported | These are useful acquisition-language defaults, not a universal lifecycle across all eight current Deal types. |
| Uploading a package is the universal start of a Deal | Partially supported | It is a powerful primary path. Deals also begin from sourcing, an email, a term sheet, a request, a manually entered opportunity, or existing Property state. |
| Vault needs real folders plus CRE metadata | Supported | Keep. Imported data-room structure and canonical evidence linkage both matter. |
| A canonical file can support several Deals or professional assignments | Supported | Keep. Evidence should be linked, not copied merely for navigation. |
| Firm Playbook consists of assumptions, benchmarks, and criteria automatically captured from Deals | Contradicted | Firm standards require deliberate authorship, scope, versioning, approval, and effective dates. Deal values are precedent until promoted. |
| Risks and relationships are a primary Precedents family | Unsupported | They are contextual dimensions of a Deal, counterparty, decision, or outcome—not a coherent family by themselves. |
| Every finalized Deal should automatically populate Firm Playbook | Contradicted | Finalization can create precedent and candidate learning. It cannot silently establish firm policy. |
| One eventual `outcome` record represents post-decision learning | Insufficient | Actual performance is time-series Property, loan, lease, and portfolio state with comparisons to original and current plans. |
| Persistent outcome state requires a visible Property/Portfolio workspace now | Unsupported | Preserve state underneath the platform. Do not expose another workspace unless Cyrenza deliberately enters ongoing asset or loan-management scope. |
| The eight current Deal types form one clean taxonomy | Contradicted | They mix transactions (acquisition), financing services (debt placement), ongoing reviews (asset review), and distressed management (workout). Subject, assignment, transaction, and decision types need separate fields. |
| Cyrenza Assistant should be able to start and direct all work | Supported as interaction design | Keep, provided durable professional state remains outside conversation. |

## 4. The corrected product model

### The permanent domain objects

Cyrenza should distinguish six things:

1. **Subject** — Property, portfolio, loan, lease, development, or transaction.
2. **Deal** — a proposed or active CRE transaction affecting one or more subjects.
3. **Professional assignment** — the work requested, scope, sources, due date,
   responsible professional, required output, and acceptance standard.
4. **Evidence** — canonical files and exact source locations in Vault.
5. **Decision gate** — a human authority event governed by the applicable policy.
6. **Firm intelligence** — published standards, approved precedent, and measured
   performance.

This is not a generic workflow engine. Assignment types remain explicitly CRE:

- Deal screening;
- rent-roll and lease review;
- operating-statement normalisation;
- acquisition underwriting;
- credit underwriting and debt sizing;
- development feasibility;
- lender or bid comparison;
- technical, financial, or legal diligence;
- valuation;
- IC, credit, development, lease, disposition, or workout memo;
- covenant and annual review;
- asset surveillance; and
- actual-versus-underwritten review.

### The four cores

The four current cores can remain for the transaction-first release, with
corrected responsibilities:

| Core | Correct responsibility |
|---|---|
| Home | Ask for work, supply context, and continue work already in progress. |
| Deals | Hold live CRE transactions and all professional assignments made in support of them. |
| Vault | Hold the firm's canonical evidence and Deal Room file views. |
| Firm Intelligence | Hold governed Firm Standards, Deal Precedent, and Performance Learning. |

This is an intentional product boundary. No fifth core should be added and the
current backend should remain transaction-first. If a later product deliberately
enters surveillance, loan administration, or portfolio operations, that scope
must be researched and designed independently rather than inferred from the
existence of persistent backend state.

## 5. Correct Deals experience

### What Deals is

Deals is the firm's live transaction book and the place where transaction-bound
professional work is produced.

The Deals list answers:

- What opportunities and transactions exist?
- What is each Deal?
- Where is it in the firm's own process?
- What material matter needs attention?
- What professional output is currently being produced?
- What decision or deadline is next?

It should not force firms into one universal stage template.

### What happens when a Deal opens

The current four permanent tabs should not be treated as locked.

The evidence-backed interaction model is:

```text
Deal
├── live Deal position
├── current professional work
├── decision gates and authority
└── Deal Room / Files
```

The Deal landing state gives the shortest accurate understanding of the
transaction and the next material action. It is the current Deal position,
not a dashboard of every available backend capability.

The primary working area is a small list of named CRE work products. Examples:

```text
Lease Review — Current Effective Terms
T-12 and NOI Reconciliation
Acquisition Underwriting
Technical Diligence Review
Preliminary IC Memo
Final IC Memo
```

Opening a work product opens the correct surface:

- a source-linked Tabular Review;
- a deterministic model;
- an issue or exception review;
- a memo or report;
- a comparison; or
- an acceptance review.

Users should not first decide whether their work belongs in Deal Room,
Analysis, or Decision. They choose or resume the actual CRE work.

### Deal Room

If the name `Deal Room` remains, it should mean the Deal's evidence environment:

- files and folders;
- versions;
- document type and as-of date;
- missing or unreadable evidence;
- source access and permissions; and
- links to the professional work that uses each source.

Native schedules and Tabular Reviews use Deal Room evidence, but they are work
products, not folders within the Deal Room.

### Tabular

A Deal may have zero, one, or many Tabular Reviews. Each review has a
professional purpose and row subject.

```text
Atlantic Quarter Acquisition
├── Lease Review — Current Effective Terms
│   └── one row per lease or tenant; base lease and amendments grouped
├── Rent Roll Reconciliation
│   └── one row per tenancy or unit
├── Environmental Findings Review
│   └── one row per report or finding
└── Bid Comparison
    └── one row per bidder or proposal
```

Some native CRE schedules can remain authoritative inputs. A configurable
Tabular Review remains a professional work product until explicitly approved
and promoted. These are different governance roles using a shared grid
foundation.

### Analysis

Analysis remains deep backend capability and a named CRE work product where
economics are required. It should not be a mandatory top-level environment for
every Deal.

The assignment or applicable Firm Standard determines:

- required evidence;
- inputs and permitted overrides;
- calculation engine;
- scenario or alternative set;
- review standard; and
- required output.

### Decisions

A Deal can have zero or many decision gates:

- screen / pass;
- proceed to diligence;
- submit a bid or term sheet;
- approve diligence expenditure;
- approve, decline, or condition the transaction;
- approve a re-trade;
- approve a policy exception;
- approve closing; or
- select a workout or disposition alternative.

Each gate binds the Deal state and accepted work products that existed at that
time. Authority comes from the effective Decision Authority Policy. Cyrenza
must record exactly what kind of authority was exercised without inflating it
into committee or independent approval.

## 6. Correct Firm Intelligence experience

Firm Intelligence makes sense as a core, but its current record taxonomy does
not yet make sense as a product.

It should expose three distinct professional collections.

### Firm Standards

This should replace the vague primary experience called `Firm Playbook`.

Examples:

- Investment Criteria;
- Credit Policy;
- Underwriting Standards;
- Decision Authority;
- Required Diligence;
- Market and Asset-Class Conventions;
- Valuation and Exit Assumptions;
- Required Stress Cases; and
- Memo and Acceptance Standards.

Each standard has an owner, scope, version, effective date, approval state,
superseded version, and structured rules where deterministic enforcement is
appropriate. The human-readable standard and the executable policy are two
representations of the same governed institutional position—not a raw rule
builder presented to ordinary users.

### Deal Precedent

Precedent contains what the firm actually considered and decided:

- approved, declined, and conditional Deals;
- the exact assumptions and model used;
- decision rationale and conditions;
- accepted exceptions;
- relevant risks and counterparties;
- comparable terms and metrics; and
- originating evidence and deliverables.

A final Deal can create precedent automatically. It cannot create Firm
Standards automatically.

### Performance Learning

Performance connects what the firm believed to what happened:

- original underwriting versus actual performance;
- approved business plan versus current plan;
- forecast versus occupancy, NOI, capex, lease-up, covenants, recovery, sale,
  or refinance;
- recurring sources of variance; and
- findings proposed for adoption into Firm Standards.

An insight becomes a candidate change. A responsible human deliberately
publishes the resulting standard.

### How users see it

Firm Intelligence should never default to a mixed stream of raw `decision`,
`assumption`, `benchmark`, `risk`, `criteria`, `relationship`, and `outcome`
records.

Users enter one of three clear bodies of institutional knowledge, search it,
and open a coherent object. Relationships, risks, markets, Deal types, asset
classes, and dates are context and filters—not equal top-level knowledge
families.

Inside a live Deal, Cyrenza should bring the relevant Standard and comparable
Precedent into context. Users should not need to browse Firm Intelligence to
discover every applicable rule manually.

## 7. Backend corrections required before further frontend expansion

### Immediate correctness changes

Completed in the backend correction:

1. Versioned Decision Authority Policy replaced the universal independent-
   approver check. Packages pin the exact authority version and recorded votes
   are immutable.
2. Finalized Deals no longer publish generic assumptions, risks, metrics, or
   conditions as Firm Standards.
3. Deal decisions create explicit precedent only; policy activation is exposed
   directly through the governed Firm Standards surface rather than duplicated
   into generic intelligence records.
4. Scenario requirements come from Firm Policy. Decision packages and
   underwriting precedent no longer invent an exact three-scenario set.
5. Analysis is optional support for a Decision gate. Screening and other gates
   may instead pin selected Deal documents and professional deliverables. When
   Analysis is selected, it must still be completed and approved.

### Domain corrections

1. Introduce a bounded professional assignment that can concern a Deal,
   Property, loan, lease, or portfolio and can produce several deliverable
   versions.
2. Replace singular `Deal.property_id` as the complete Deal-subject model with
   multi-subject links while retaining a primary Property where useful.
3. Separate transaction type, assignment type, decision type, and enduring
   subject type.
4. Support multiple typed decision gates per Deal.
5. Make required work, evidence, analysis, scenarios, acceptance, and authority
   resolve from the assignment and effective Firm Standards.
6. Preserve ongoing Property, loan, and portfolio performance outside the
   immutable original Deal.
7. Create explicit candidate-learning and governed-promotion paths from
   precedent or outcomes into Firm Standards.

### What not to build

- no generic workflow builder;
- no fifth visible core merely to expose backend objects;
- no universal task manager;
- no single giant Deal page containing every capability;
- no raw policy-rule editor as the normal Firm Intelligence experience;
- no automatic AI-authored firm policy; and
- no forced committee theatre for firms that use delegated individual authority.

## 8. Frontend hold and correction

Frontend engineering should not further polish or expand the fixed
`Brief / Deal Room / Analysis / Decision` shell while this correction is being
implemented.

It may continue work that remains valid regardless of the product correction:

- authentication, routing, workspace context, and BFF access;
- Vault file and folder operations;
- Deal intake streaming;
- reusable source preview and evidence inspection;
- the first-class Tabular grid foundation;
- generated OpenAPI types and structured state handling; and
- accessibility, performance, and error recovery.

The next frontend contract should be based on:

- Deal position;
- professional assignments and work products;
- Deal Room evidence;
- multiple decision gates;
- Firm Standards;
- Deal Precedent; and
- Performance Learning.

## 9. What remains a hypothesis

Desk research can invalidate false universal claims and establish professional
requirements. It cannot prove the final navigation or wording.

The following still require prototype testing with representative CRE users
when access becomes possible:

- whether the user-facing label should be `Work`, `Deal Work`, or no umbrella
  label at all;
- whether Deal Room should be a visible Deal-level destination or simply a
  Deal-filtered Vault view;
- whether the transaction-first release needs three Deal destinations or can
  rely on one live page with contextual work-product routes;
- when Property/Portfolio deserves its own top-level destination; and
- whether `Firm Standards` or `Playbook` is clearer in each launch market.

These are now explicitly labelled product hypotheses. They must not be encoded
as universal CRE doctrine.

## 10. Product verdict

Cyrenza should not be a Deal-management SaaS product with AI features.

It should be the CRE professional-production system in which a firm gives a
bounded instruction, supplies or links evidence, receives governed work,
applies its actual authority, and retains both the decision and what happened
afterward.

The simplest correct interaction is therefore:

```text
Ask for real CRE work
→ confirm its subject and scope
→ Cyrenza produces the work from governed evidence
→ professionals review only material work and judgment
→ the proper human authority decides where a decision is required
→ accepted work and outcomes improve firm precedent and, deliberately, standards
```

That is simpler than the existing four-stage Deal shell because it starts from
what the professional is trying to get done. It is more CRE-native because each
assignment, source, calculation, exception, deliverable, and decision retains
its precise commercial-real-estate meaning.

## Sources

[^rics-engagement]: [RICS, Setting up your initial agreement with clients](https://www.rics.org/profession-standards/rics-standards-and-guidance/conduct-competence/client-relationships-and-handling-data/setting-up-your-initial-agreement-with-clients)
[^rics-red-book]: [RICS, Red Book Global Standards — terms of engagement and portfolios](https://consultations.rics.org/globalredbook2024/viewCompoundDoc?docid=15000468&partId=15003412&sessionid=&voteid=)
[^invesco]: [Invesco Real Estate investment identification and approval process, SEC filing](https://www.sec.gov/Archives/edgar/data/1756761/000175676123000099/inreitsupplement-september.htm)
[^brookfield]: [Brookfield transaction review and approval process, SEC filing](https://www.sec.gov/Archives/edgar/data/1713407/000171340726000036/brookfieldreitposam-april2.htm)
[^uli]: [ULI, The Real Estate Development Process](https://americas.uli.org/wp-content/uploads/2020/12/Chapter-1-Intro-to-the-RE-Development-Process.pdf)
[^rics-tdd]: [RICS, Technical due diligence of commercial property](https://www.rics.org/profession-standards/rics-standards-and-guidance/sector-standards/real-estate-standards/technical-due-diligence-of-commercial-property)
[^occ-cre]: [OCC, Commercial Real Estate Lending, Comptroller's Handbook](https://www.occ.treas.gov/publications-and-resources/publications/comptrollers-handbook/files/commercial-real-estate-lending/pub-ch-commercial-real-estate.pdf)
[^fdic-workout]: [FDIC and other agencies, Interagency Policy Statement on Prudent CRE Loan Accommodations and Workouts](https://www.fdic.gov/news/financial-institution-letters/2023/fil23034.html)
[^intralinks]: [Intralinks, How a virtual data room supports real-estate deals](https://www.intralinks.com/guides/how-can-vdr-help-manage-real-estate-deals)
[^calpers]: [CalPERS Investment Policies](https://www.calpers.ca.gov/investments/about-investment-office/policies)
[^calstrs-policy]: [CalSTRS Real Estate Investment Policy](https://www.calstrs.com/files/c78d9d3b6/j-realestatepolicy.pdf)
[^calstrs-delegation]: [CalSTRS, Annual Review of Delegation within Asset Class Policies](https://www.calstrs.com/files/aa816188e/INV%2B2024-09%2BItem%2B07.01%2B%E2%80%93%2BAnnual%2BReview%2Bof%2BDelegation%2Bwithin%2BAsset%2BClass%2BPolicies.pdf)
[^legora]: [Legora Tabular Review](https://legora.com/product/tabular-review)
[^hebbia]: [Hebbia Matrix product](https://www.hebbia.com/product)
